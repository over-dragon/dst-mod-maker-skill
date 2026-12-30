#!/usr/bin/env python3
"""Render a compiled DST clip to a PNG sheet, numbered PNGs, animated GIF or MP4."""
import argparse
import io
import math
import sys
import tempfile
from pathlib import Path

from anim_codec import decode_anim
from asset_io import cli, publish_files, read_zip
from locate_tools import find_tools, run_tool
from symbol_image import Sprites, png, size
from texture_codec import pillow


def select(files, name=None, bank=None, facing=None):
    choices = [c for c in decode_anim(files["anim.bin"], allow_aliases=True)["animations"]
               if (name is None or name == c["name"]) and (bank is None or bank == c["bank"])
               and (facing is None or facing == c["facing"])]
    if len(choices) != 1:
        raise ValueError(f"matched {len(choices)} clips, specify --name, --bank and/or --facing")
    return choices[0]


def render(clip, sources, scale=1., hide=(), allow_missing=False):
    Image = pillow()
    if not (0 < scale <= 16 and 0 < len(clip["frames"]) <= 3600):
        raise ValueError("scale must be in (0,16], 1..3600 frames per preview")
    layers, missing = [], set()
    min_x = min_y = math.inf
    max_x = max_y = -math.inf
    for frame in clip["frames"]:
        parts = []
        for el in reversed(frame["elements"]):
            if el["layer"] in hide:
                continue
            for src in sources:
                fr = src.find(el["symbol_hash"], el["number"])
                if fr is not None:
                    break
            else:
                missing.add((el["symbol"] or str(el["symbol_hash"]), el["number"]))
                continue
            if not fr["count"]:
                continue
            w, h = size(fr)
            a, b, c, d, x, y = (scale * el[k] for k in ("a", "b", "c", "d", "tx", "ty"))
            dx, dy = fr["x"]-w/2, fr["y"]-h/2
            x, y = x+a*dx+c*dy, y+b*dx+d*dy
            det = a*d-b*c
            if abs(det) < 1e-10:
                continue
            left = math.floor(x+min(0, a*w)+min(0, c*h))
            top = math.floor(y+min(0, b*w)+min(0, d*h))
            right = math.ceil(x+max(0, a*w)+max(0, c*h))
            bottom = math.ceil(y+max(0, b*w)+max(0, d*h))
            min_x, min_y = min(left, min_x), min(top, min_y)
            max_x, max_y = max(right, max_x), max(bottom, max_y)
            # Pillow expects the inverse map, from the destination rectangle to source pixels.
            inv = (d/det, -c/det, (d*(left-x)-c*(top-y))/det,
                   -b/det, a/det, (a*(top-y)-b*(left-x))/det)
            parts.append((src, fr, inv, left, top, (right-left, bottom-top)))
        layers.append(parts)
    if missing:
        detail = f"unresolved symbol:number {sorted(missing)[:16]}, supply --build"
        if not allow_missing:
            raise ValueError(detail)
        print(f"WARNING: {detail}", file=sys.stderr)
    if min_x == math.inf:
        raise ValueError("no visible sprite geometry in selection")
    dims = max_x-min_x+8, max_y-min_y+8
    if max(dims) > 8192 or math.prod(dims)*len(layers) > 64_000_000:
        raise ValueError("preview exceeds 8192px or 64 megapixels, lower --scale or select --range")
    output = []
    for parts in layers:
        canvas = Image.new("RGBA", dims)
        for src, fr, inv, x, y, bounds in parts:
            patch = src.render(fr).transform(bounds, Image.Transform.AFFINE, inv, Image.Resampling.BICUBIC)
            canvas.alpha_composite(patch, (x-min_x+4, y-min_y+4))
        output.append(canvas)
    return output


def _opaque(image, bg):
    result = pillow().new("RGB", image.size, bg)
    result.paste(image, mask=image.getchannel("A"))
    return result


def export(frames, fps, path, columns=0, background="#E8EDF1", numbered=False):
    Image = pillow()
    if numbered:
        return {path / f"frame_{i:04d}.png": png(f) for i, f in enumerate(frames)}
    ext = path.suffix.lower()
    if ext == ".png":
        columns = columns or math.ceil(math.sqrt(len(frames)))
        if not 1 <= columns <= len(frames):
            raise ValueError("invalid sheet column count")
        w, h = frames[0].size
        dims = w * columns, h * math.ceil(len(frames)/columns)
        if max(dims) > 32768 or math.prod(dims) > 80_000_000:
            raise ValueError("sheet too large, lower --scale or use --frames")
        sheet = Image.new("RGBA", dims)
        for i, image in enumerate(frames):
            sheet.paste(image, (w*(i%columns), h*(i//columns)))
        data = png(sheet)
    elif ext == ".gif":
        if not 0.1 <= fps <= 100:
            raise ValueError("GIF preview requires 0.1..100 fps")
        images = [_opaque(f, background) for f in frames]
        buf = io.BytesIO()
        times = [10*(round((i+1)*100/fps)-round(i*100/fps)) for i in range(len(frames))]
        images[0].save(buf, "GIF", save_all=True, append_images=images[1:], loop=0, duration=times)
        data = buf.getvalue()
    elif ext == ".mp4":
        ffmpeg = find_tools()["ffmpeg"]
        if not ffmpeg:
            raise ValueError("MP4 needs FFmpeg on PATH, imageio-ffmpeg, or absolute FFMPEG_BINARY")
        with tempfile.TemporaryDirectory(prefix="dst_video_") as tmp:
            work = Path(tmp)
            for i, image in enumerate(frames):
                _opaque(image, background).save(work / f"{i:04d}.png")
            run_tool([ffmpeg, "-v", "error", "-nostdin", "-framerate", str(fps),
                      "-i", "%04d.png", "-vf", "pad=ceil(iw/2)*2:ceil(ih/2)*2",
                      "-c:v", "libx264", "-pix_fmt", "yuv420p", "preview.mp4"], work)
            data = (work / "preview.mp4").read_bytes()
            if data[4:8] != b"ftyp" or b"mdat" not in data:
                raise ValueError("invalid FFmpeg result")
    else:
        raise ValueError("use .png, .gif, .mp4 or --frames")
    return {path: data}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("source", type=Path)
    parser.add_argument("-o", "--output", type=Path, required=True)
    parser.add_argument("--build", action="append", type=Path, default=[],
                        help="additional build ZIP (repeatable, first has priority)")
    parser.add_argument("--name")
    parser.add_argument("--bank")
    parser.add_argument("--facing", type=int)
    parser.add_argument("--hide", action="append", default=[])
    parser.add_argument("--range", nargs=2, metavar=("START", "STOP"), type=int)
    parser.add_argument("--scale", type=float, default=1)
    parser.add_argument("--columns", type=int, default=0)
    parser.add_argument("--background", default="#E8EDF1")
    parser.add_argument("--allow-missing", action="store_true")
    parser.add_argument("--frames", action="store_true", help="output directory with numbered PNGs")
    args = parser.parse_args()
    files = read_zip(args.source)
    clip = select(files, args.name, args.bank, args.facing)
    if args.range:
        start, stop = args.range
        if not 0 <= start < stop <= len(clip["frames"]):
            parser.error("invalid half-open frame range")
        clip["frames"] = clip["frames"][start:stop]
    sources = [Sprites(read_zip(p)) for p in args.build]
    if "build.bin" in files:
        sources.append(Sprites(files))
    frames = render(clip, sources, args.scale, args.hide, args.allow_missing)
    publish_files(export(frames, clip["fps"], args.output, args.columns, args.background, args.frames))
    print(f"{clip['bank']}/{clip['name']}: {len(frames)} frames, {clip['fps']:g} fps, "
          f"cell {frames[0].size}, {args.output}")


if __name__ == "__main__":
    cli(main)
