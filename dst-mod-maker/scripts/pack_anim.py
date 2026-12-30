#!/usr/bin/env python3
"""Pack a Klei XML+PNG source ZIP, Spriter SCML or rig JSON into a DST animation ZIP."""
import argparse
import io
import sys
import tempfile
import xml.etree.ElementTree as ET
from pathlib import Path

from anim_codec import decode_anim, encode_anim
from asset_io import cli, publish_files, read_zip, zip_bytes
from build_codec import decode_build, encode_build, unresolved_refs
from export_bank import FACING, bank_json
from locate_tools import find_tools, run_tool

MATRIX = ("a", "b", "c", "d", "tx", "ty")


def _xml(data, tag):
    if len(data) > 64 * 1024**2 or b"<!" in data.replace(b"\0", b""):
        raise ValueError(f"{tag}: oversize XML or forbidden declarations")
    root = ET.fromstring(data)
    if root.tag != tag:
        raise ValueError(f"expected <{tag}>, got <{root.tag}>")
    allowed = {"Build": ("Symbol",), "Symbol": ("Frame",), "Anims": ("anim",),
               "anim": ("frame",), "frame": ("element", "event")}
    for node in root.iter():
        if node.tag in ("Build", "Symbol", "Anims", "anim") and len(node) == 0:
            raise ValueError(f"empty <{node.tag}>")
        for child in node:
            if child.tag not in allowed.get(node.tag, ()):
                raise ValueError(f"unexpected <{child.tag}> under <{node.tag}>")
    return root


def rect(node):
    return {k: float(node.attrib[k]) for k in ("x", "y", "w", "h")}


def animations(data):
    result = []
    for node in _xml(data, "Anims").findall("anim"):
        name = node.attrib["name"]
        prefix, sep, suffix = name.rpartition("_")
        facing = 255
        if sep and suffix in FACING:
            name, facing = prefix, FACING[suffix]
        clip = dict(name=name, bank=node.attrib["root"], facing=facing,
                    fps=int(node.attrib["framerate"]), frames=[])
        for fr in node.findall("frame"):
            parts = sorted(fr.findall("element"), key=lambda x: int(x.get("z_index", "0")))
            elements = []
            for i, el in enumerate(parts):
                matrix = {k: float(el.attrib["m_" + k]) for k in MATRIX}
                elements.append(dict(symbol=el.attrib["name"], number=int(el.attrib["frame"]),
                                     layer=el.attrib["layername"].split("/")[-1],
                                     zIndex=10*i/len(parts)-5, **matrix))
            clip["frames"].append(dict(**rect(fr), elements=elements,
                                       event_names=[e.attrib["name"] for e in fr.findall("event")]))
        result.append(clip)
    return dict(animations=result)


def _layout(images):
    # Pack tall sprites first. Keep a transparent margin around each sprite.
    pages = []
    x = y = row = 0
    for name, image in sorted(images.items(), key=lambda it: (-it[1].height, it[0])):
        w, h = image.size
        padding = min(2, (2048 - max(w, h)) // 2)
        w, h = w + 2*padding, h + 2*padding
        if x + w > 2048:
            x, y, row = 0, y + row, 0
        if not pages or y + h > 2048:
            pages.append([])
            x = y = row = 0
        pages[-1].append((name, x+padding, y+padding, x+w, y+h))
        x += w
        row = max(row, h)
    return pages


def _power(n):
    return 1 << (max(4, n) - 1).bit_length()


def _atlas(images, fmt):
    from PIL import Image
    from pack_texture import encode_tex
    pages, boxes = {}, {}
    for index, layout in enumerate(_layout(images)):
        width = _power(max(item[3] for item in layout))
        height = _power(max(item[4] for item in layout))
        sheet = Image.new("RGBA", (width, height))
        for name, x, y, _, _ in layout:
            image = images[name]
            sheet.paste(image, (x, y))
            boxes[name] = (index, x/width, 1-y/height,
                           (x+image.width)/width, 1-(y+image.height)/height)
        pages[f"atlas-{index}.tex"] = encode_tex(sheet, fmt=fmt)
    return pages, boxes


def _build(root, images, fmt):
    pages, boxes = _atlas(images, fmt)
    verts, symbols = [], []
    for symbol in root.findall("Symbol"):
        frames = []
        for frame in symbol.findall("Frame"):
            page, u0, v0, u1, v1 = boxes[frame.attrib["image"]]
            box = rect(frame)
            x, y = box["x"] - box["w"]/2, box["y"] - box["h"]/2
            r, b = x + box["w"], y + box["h"]
            frames.append(dict(number=int(frame.attrib["framenum"]), duration=int(frame.attrib["duration"]),
                               start=len(verts), count=6, **box))
            tl, tr = (x, y, 0, u0, v0, page), (r, y, 0, u1, v0, page)
            bl, br = (x, b, 0, u0, v1, page), (r, b, 0, u1, v1, page)
            verts.extend((tl, tr, bl, tr, br, bl))
        symbols.append(dict(name=symbol.attrib["name"], frames=frames))
    pages["build.bin"] = encode_build(dict(build=Path(root.attrib["name"]).stem,
        atlas_pages=list(pages), vertices=verts, symbols=symbols))
    return pages


def _official(files, tools_root):
    tools = find_tools(tools_root)
    missing = [k for k in ("python27", "buildanimation", "texture") if not tools[k]]
    if missing:
        raise ValueError("Mod Tools missing: " + ", ".join(missing))
    with tempfile.TemporaryDirectory(prefix="dst_anim_") as tmp:
        work = Path(tmp).resolve()
        source = work / "source.zip"
        source.write_bytes(zip_bytes(files))
        target = work / "out"
        log = run_tool([tools["python27"], "-B", tools["buildanimation"], source,
                        f"--outputdir={target}", "--force"], work)
        out = target / "anim/source.zip"
        if not out.is_file():
            raise ValueError(f"official compiler produced no ZIP: {log[-1000:]}")
        return read_zip(out)


def compile_source(files, backend="auto", tools_root=None, fmt=None):
    """Validate before invoking any legacy programs. Send only reserialized XML and PNGs."""
    from texture_codec import inspect_tex
    selected, images, result = {}, {}, {}
    if "animation.xml" in files:
        raw = files["animation.xml"]
        result["anim.bin"] = encode_anim(animations(raw))
        selected["animation.xml"] = ET.tostring(_xml(raw, "Anims"))
    if "build.xml" in files:
        from PIL import Image
        root = _xml(files["build.xml"], "Build")
        name = root.attrib["name"]
        if not name or "/" in name or "\\" in name or name in (".", ".."):
            raise ValueError("expected a build name, not a path")
        total = 0
        for frame in root.iter("Frame"):
            name = frame.attrib["image"]
            if name not in images:
                src = files.get(name + ".png")
                if not src:
                    raise ValueError(f"missing {name}.png")
                with Image.open(io.BytesIO(src), formats=["PNG"]) as image:
                    total += image.width * image.height
                    if max(image.size) > 2048 or total > 32_000_000 or image.is_animated:
                        raise ValueError(f"source PNG too large or animated: {name}")
                    images[name] = image.convert("RGBA")
            if (float(frame.attrib["w"]), float(frame.attrib["h"])) != images[name].size:
                raise ValueError(f"build.xml size differs from PNG: {name}")
        if not images:
            raise ValueError("build.xml has no images")
        selected["build.xml"] = ET.tostring(root)
    if not selected:
        raise ValueError("expected source build.xml and/or animation.xml at ZIP root")
    official = backend == "official"
    if official and fmt and fmt != "bc3":
        raise ValueError("official backend uses BC3, use builtin for RGBA")
    if images and not official:
        from pack_texture import _MissingBC3
        try:
            result.update(_build(root, images, fmt or "rgba"))
        except (ImportError, NotImplementedError, _MissingBC3):
            if backend != "auto" or fmt == "rgba":
                raise
            official = True
    if official:
        for name, image in images.items():
            buf = io.BytesIO()
            image.save(buf, "PNG")
            selected[name + ".png"] = buf.getvalue()
        compiled = _official(selected, tools_root)
        if "anim.bin" in result and decode_anim(compiled["anim.bin"])["animations"] != decode_anim(result["anim.bin"])["animations"]:
            raise ValueError("official animation differs from input")
        result = compiled
    clip_data = decode_anim(result["anim.bin"]) if "animation.xml" in selected else None
    if images:
        build = decode_build(result["build.bin"])
        if len(build["symbols"]) != len(root.findall("Symbol")) or not build["atlas_pages"]:
            raise ValueError("missing symbols or atlas pages")
        if clip_data:
            missing = unresolved_refs(clip_data, build)
            wrong = [(s, n) for s, n, known in missing if known]
            if wrong:
                raise ValueError(f"numbers outside local symbol ranges: {wrong[:6]}")
            if missing:
                print(f"WARNING: {len(missing)} symbol references need external builds: "
                      f"{[(s, n) for s, n, _ in missing[:6]]}", file=sys.stderr)
        for page in build["atlas_pages"]:
            inspect_tex(result[page])
    return zip_bytes(result), "official" if official else "builtin"


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("source", type=Path)
    parser.add_argument("-o", "--output", type=Path, required=True)
    parser.add_argument("--backend", choices=["builtin", "auto", "official"], default="auto")
    parser.add_argument("--format", choices=["rgba", "bc3"])
    parser.add_argument("--tools-root")
    parser.add_argument("--fps", type=int, help="SCML sample rate, default 30")
    parser.add_argument("--bank-out", type=Path, help="also export a DST Mod Tool Bank JSON (no events or textures)")
    parser.add_argument("--source-out", type=Path, help="also write the editable intermediate ZIP")
    args = parser.parse_args()
    suffix = args.source.suffix.lower()
    if args.fps is not None and suffix != ".scml":
        parser.error("--fps applies only to SCML")
    if suffix == ".json":
        from create_anim import read_rig
        files = read_rig(args.source)
    elif suffix == ".scml":
        from import_scml import read_scml
        files = read_scml(args.source, 30 if args.fps is None else args.fps)
    elif suffix == ".zip":
        files = read_zip(args.source)
    else:
        parser.error("expected .json, .scml or .zip")
    if args.source_out == args.output:
        parser.error("source and runtime ZIP outputs must differ")
    if args.bank_out and (args.bank_out in (args.output, args.source_out)
                          or args.bank_out.suffix.lower() != ".json"):
        parser.error("--bank-out needs a separate .json file")
    packed, backend = compile_source(files, args.backend, args.tools_root, args.format)
    outputs = {args.output: packed}
    if args.source_out:
        outputs[args.source_out] = zip_bytes(files)
    if args.bank_out:
        anim = read_zip(io.BytesIO(packed)).get("anim.bin")
        if not anim:
            parser.error("--bank-out requires a source containing animations")
        outputs[args.bank_out] = bank_json(anim)
    publish_files(outputs)
    if args.bank_out:
        print(f"Bank JSON: {args.bank_out} (load the matching Build for textures)")
    print(f"{backend}: {args.output} ({len(packed)} bytes)")


if __name__ == "__main__":
    cli(main)
