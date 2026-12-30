#!/usr/bin/env python3
"""Pack PNGs into one DST atlas. Encoding uses Pillow or the local Klei converter."""
import argparse
from pathlib import Path
import struct
import tempfile
from xml.etree import ElementTree as ET

from texture_codec import (LEVEL, MAX_ELEMENTS, MAX_SIDE, inspect_tex, layout,
                           parse_atlas, pillow, pixel_box, texture_name)


def _validate(image, fmt):
    if fmt not in ("rgba", "bc3"):
        raise ValueError(f"不支持的输出格式 {fmt}")
    if not (0 < image.width <= MAX_SIDE and 0 < image.height <= MAX_SIDE):
        raise ValueError(f"图片宽高应在 1 到 {MAX_SIDE} 之间")


class _MissingBC3(ValueError):
    pass


def encode_tex(image, fmt="rgba", *, mips=True):
    """Encode a top-down straight-alpha Pillow image, without resizing its base level."""
    _validate(image, fmt)
    Image = pillow()
    if image.mode != "RGBA":
        image = image.convert("RGBA")
    level = image.convert("RGBa").transpose(Image.Transpose.FLIP_TOP_BOTTOM)
    count = max(level.size).bit_length() if mips else 1
    # OpenGL, 2D, little endian. KTEX stores all level records before any data.
    header = 0xFFFC0200 | ((4 if fmt == "rgba" else 2) << 4) | (count << 13)
    table, blocks = [struct.pack("<4sI", b"KTEX", header)], []
    for i in range(count):
        if i:
            level = level.resize(tuple(max(1, n // 2) for n in level.size), Image.Resampling.BOX)
        pitch, length = layout(fmt, *level.size)
        table.append(LEVEL.pack(*level.size, pitch, length))
        data = level.tobytes()
        if fmt == "bc3":
            # Reinterpret the premultiplied channels, preserving their values.
            try:
                data = Image.frombytes("RGBA", level.size, data).tobytes("bcn", 3)
            except (OSError, ValueError, NotImplementedError) as exc:
                raise _MissingBC3("当前 Pillow 缺少 BC3 编码器，请升级 Pillow 或使用 --format rgba") from exc
        if len(data) != length:
            raise ValueError(f"{fmt} mip {i} 数据长度异常")
        blocks.append(data)
    return b"".join(table + blocks)


def compile_tex(image, fmt="bc3", backend="auto", tools_root=None, mips=True):
    """Return (KTEX bytes, backend). Never pass source paths to external tools."""
    _validate(image, fmt)
    if backend not in ("auto", "builtin", "official"):
        raise ValueError(f"未知的编码后端 {backend}")
    if backend != "official":
        try:
            return encode_tex(image, fmt, mips=mips), "builtin"
        except _MissingBC3:
            if backend == "builtin":
                raise
    from locate_tools import find_tools, run_tool

    converter = find_tools(tools_root)["texture"]
    if not converter:
        raise ValueError("未找到 TextureConverter.exe，请指定 --tools-root 或用 --backend builtin --format rgba")
    with tempfile.TemporaryDirectory(prefix="dst_tex_") as tmp:
        work = Path(tmp)
        image.convert("RGBA").save(work / "input.png")
        arg = "argb" if fmt == "rgba" else "bc3"
        command = [converter, "--swizzle", "--format " + arg, "--platform opengl",
                   "-i input.png", "-o output.tex", "--premultiply"]
        if mips:
            command.append("--mipmap")
        log = run_tool(command, work)
        output = work / "output.tex"
        if not output.is_file():
            raise ValueError(f"TextureConverter 未生成 output.tex。{log[-500:]}")
        data = output.read_bytes()
    expected = dict(width=image.width, height=image.height, format=fmt,
                    mips=max(image.size).bit_length() if mips else 1)
    if inspect_tex(data) != expected:
        raise ValueError("TextureConverter 输出的尺寸、格式或 mip 数不符合预期")
    return data, "official"


def _power2(n):
    return max(4, 1 << (n - 1).bit_length())


def _plan(images, padding):
    """Try shelf layouts at every viable power-of-two width, aligning BC blocks."""
    entries = []
    for name, image in images.items():
        w, h = (((n + padding * 2 + 3) // 4) * 4 for n in image.size)
        entries.append((w, h, name))
    entries.sort(key=lambda item: (-item[1], -item[0], item[2]))
    width = _power2(max(w for w, h, name in entries))
    choices = []
    while width <= MAX_SIDE:
        x = y = shelf = 0
        positions = {}
        for w, h, name in entries:
            if x + w > width:
                y += shelf
                x = shelf = 0
            positions[name] = x + padding, y + padding
            x += w
            shelf = max(shelf, h)
        height = _power2(y + shelf)
        if height <= MAX_SIDE:
            choices.append(((width * height, max(width, height)), (width, height), positions))
        width *= 2
    if not choices:
        raise ValueError(f"单页图集放不下，最大 {MAX_SIDE}×{MAX_SIDE}，请拆分输入")
    return min(choices, key=lambda c: c[0])[1:]


def _extrude(canvas, image, x, y, pad):
    """Fill the gutter with nearest edge pixels, including all four corners."""
    canvas.paste(image, (x, y))
    if not pad:
        return
    w, h = image.size
    for source, target in ((0, x - pad), (w - 1, x + w)):
        strip = image.crop((source, 0, source + 1, h)).resize((pad, h))
        canvas.paste(strip, (target, y))
    for source, target in ((y, y - pad), (y + h - 1, y + h)):
        strip = canvas.crop((x - pad, source, x + w + pad, source + 1))
        canvas.paste(strip.resize((w + pad * 2, pad)), (x - pad, target))


def make_atlas(images, filename, padding=None):
    """Pack {element.tex: image} into an RGBA image and a one-page XML file."""
    Image = pillow()
    texture_name(filename)
    if not 1 <= len(images) <= MAX_ELEMENTS:
        raise ValueError(f"需要 1 到 {MAX_ELEMENTS} 张图片")
    if padding is None:
        padding = 0 if len(images) == 1 else 2
    if not 0 <= padding <= 32:
        raise ValueError("padding 应在 0 到 32 之间")
    for name, image in images.items():
        texture_name(name)
        _validate(image, "rgba")
    size, positions = _plan(images, padding)
    width, height = size
    canvas = Image.new("RGBA", size)
    root = ET.Element("Atlas")
    ET.SubElement(root, "Texture", filename=filename)
    elements = ET.SubElement(root, "Elements")
    for name, (x, y) in positions.items():
        image = images[name].convert("RGBA")
        w, h = image.size
        _extrude(canvas, image, x, y, padding)
        # A one-pixel dimension needs a smaller inset to keep the UV span positive.
        du, dv = min(.5, w / 4), min(.5, h / 4)
        ET.SubElement(elements, "Element", name=name,
                      u1=str((x + du) / width), v1=str(1 - (y + h - dv) / height),
                      u2=str((x + w - du) / width), v2=str(1 - (y + dv) / height))
    xml = ET.tostring(root, encoding="utf-8")
    _, elements = parse_atlas(xml)
    for name, uv in elements.items():
        x, y = positions[name]
        w, h = images[name].size
        if pixel_box(uv, width, height) != (x, y, x + w, y + h):
            raise ValueError(f"图集元素 {name} 的 UV 回读失败")
    return canvas, xml


def main(argv=None):
    from asset_io import publish_files

    parser = argparse.ArgumentParser(description="将一张或多张 PNG 打包为同名 .xml + .tex 图集")
    parser.add_argument("inputs", nargs="+", type=Path)
    parser.add_argument("-o", "--output", required=True, type=Path, help="新建的图集 .xml 路径")
    parser.add_argument("--name", help="覆盖单张图片的元素名，例如 modicon.tex")
    parser.add_argument("--format", choices=["bc3", "rgba"], default="bc3")
    parser.add_argument("--padding", type=int, help="每边扩展的像素数，默认单图 0，多图 2")
    parser.add_argument("--no-mips", action="store_true")
    parser.add_argument("--backend", choices=["auto", "builtin", "official"], default="auto")
    parser.add_argument("--tools-root", type=Path)
    args = parser.parse_args(argv)
    if args.output.suffix.lower() != ".xml":
        parser.error("-o 需要 .xml 文件名")
    if args.name is not None and len(args.inputs) != 1:
        parser.error("--name 只用于单图")
    Image = pillow()
    tex_path = args.output.with_suffix(".tex")
    images, seen, pixels = {}, set(), 0
    for path in args.inputs:
        name = texture_name(args.name if args.name is not None else path.stem + ".tex")
        if name.casefold() in seen:
            raise ValueError(f"图集元素重名 {name}")
        seen.add(name.casefold())
        with Image.open(path, formats=("PNG",)) as im:
            _validate(im, args.format)
            if im.is_animated:
                raise ValueError(f"请先把 APNG 拆为单帧 PNG。{path}")
            pixels += im.width * im.height
            if pixels > MAX_SIDE ** 2 or len(seen) > MAX_ELEMENTS:
                raise ValueError("图片总量超出单页图集限制，请拆分")
            images[name] = im.convert("RGBA")
    canvas, xml = make_atlas(images, tex_path.name, args.padding)
    data, used = compile_tex(canvas, args.format, args.backend, args.tools_root, not args.no_mips)
    info = inspect_tex(data)
    publish_files({tex_path: data, args.output: xml})
    print(f"{used} {info['format']} {canvas.width}×{canvas.height} mips={info['mips']} "
          f"elements={len(images)}\n{tex_path}\n{args.output}")


if __name__ == "__main__":
    from asset_io import cli
    cli(main)
