#!/usr/bin/env python3
"""Extract BILD sprite PNGs or replace one symbol frame without changing shared atlas pixels."""
import argparse
import io
from pathlib import Path

from anim_codec import strhash
from asset_io import cli, publish_files, read_zip, zip_bytes
from build_codec import decode_build, encode_build
from texture_codec import pillow
from unpack_texture import decode_tex


def png(image):
    out = io.BytesIO()
    image.save(out, "PNG")
    return out.getvalue()


def size(frame):
    w, h = round(frame["w"]), round(frame["h"])
    if not 0 < w <= 8192 or not 0 < h <= 8192:
        raise ValueError("sprite dimensions outside 1..8192")
    return w, h


class Sprites:
    def __init__(self, files):
        self.files = files
        self.data = decode_build(files["build.bin"])
        self.symbols = {s["symbol_hash"]: s["frames"] for s in self.data["symbols"]}
        self.pages = {}
        self.images = {}
        self.pixels = 0

    def find(self, key, number):
        return next((fr for fr in self.symbols.get(key, [])
                     if fr["number"] <= number < fr["number"] + fr["duration"]), None)

    def render(self, frame):
        """Reassemble Klei alpha/opaque rectangular tiles around their original pivot."""
        if id(frame) in self.images:
            return self.images[id(frame)]
        Image = pillow()
        w, h = size(frame)
        self.pixels += w*h
        if self.pixels > 64_000_000:
            raise ValueError("decoded sprites exceed 64 megapixels")
        out = Image.new("RGBA", (w, h))
        left, top = frame["x"] - w/2, frame["y"] - h/2
        start = frame["start"]
        if frame["count"] % 6:
            raise ValueError("unsupported non-rectangular mesh")
        for i in range(start, start+frame["count"], 6):
            vertices = self.data["vertices"][i:i+6]
            page = int(vertices[0][5])
            if page not in self.pages:
                self.pages[page] = decode_tex(self.files[self.data["atlas_pages"][page]])
            atlas = self.pages[page]
            points = {(round(x-left), round(y-top), round(u*atlas.width),
                       round((1-v)*atlas.height), p) for x, y, _, u, v, p in vertices}
            x, y, u, v, _ = map(min, zip(*points))
            r, b, ur, vb, _ = map(max, zip(*points))
            if points != {(px, py, pu, pv, page) for px, pu in ((x, u), (r, ur))
                          for py, pv in ((y, v), (b, vb))} or min(r-x, b-y, ur-u, vb-v) <= 0:
                raise ValueError("unsupported rotated, non-rectangular or degenerate BILD tile")
            if not 0 <= x < r <= w or not 0 <= y < b <= h:
                raise ValueError("BILD tile exceeds sprite bounds")
            patch = atlas.crop((u, v, ur, vb))
            if patch.size != (r-x, b-y):
                patch = patch.resize((r-x, b-y), Image.Resampling.BILINEAR)
            out.paste(patch, (x, y))
        self.images[id(frame)] = out
        return out


def replace(files, symbol, number, image):
    """Redirect only this record to a new page, also for optimized or aliased source meshes."""
    from pack_anim import _atlas
    src = Sprites(files)
    data = src.data
    frame = src.find(strhash(symbol), number)
    if frame is None or image.size != size(frame) or max(image.size) > 2048:
        raise ValueError("unknown symbol:number or wrong PNG size (match original, max 2048)")
    pages, boxes = _atlas({"replacement": image.convert("RGBA")}, "rgba")
    idx = len(data["atlas_pages"])
    name = f"atlas-{idx}.tex"
    if name in files or idx >= 256:
        raise ValueError("no free atlas page, rebuild from sources")
    data["atlas_pages"].append(name)
    _, u, v, ur, vb = boxes["replacement"]
    x, y = frame["x"]-image.width/2, frame["y"]-image.height/2
    r, b = x+image.width, y+image.height
    frame.update(start=len(data["vertices"]), count=6)
    tl, tr = (x, y, 0, u, v, idx), (r, y, 0, ur, v, idx)
    bl, br = (x, b, 0, u, vb, idx), (r, b, 0, ur, vb, idx)
    data["vertices"].extend([tl, tr, bl, tr, br, bl])
    updated = {**files, "build.bin": encode_build(data), name: pages["atlas-0.tex"]}
    check = Sprites(updated)
    check.render(check.find(strhash(symbol), number))
    return updated


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("source", type=Path)
    parser.add_argument("--symbol")
    parser.add_argument("--number", type=int, default=0)
    parser.add_argument("--replace", type=Path, metavar="PNG")
    parser.add_argument("-o", "--output", type=Path, required=True)
    args = parser.parse_args()
    files = read_zip(args.source)
    if args.replace:
        if not args.symbol:
            parser.error("--replace requires --symbol")
        with pillow().open(args.replace, formats=["PNG"]) as image:
            if image.is_animated:
                parser.error("expected a single PNG")
            result = replace(files, args.symbol, args.number, image)
        outputs = {args.output: zip_bytes(result)}
    else:
        sprites = Sprites(files)
        if args.symbol:
            frame = sprites.find(strhash(args.symbol), args.number)
            if frame is None:
                parser.error("symbol:number not found")
            outputs = {args.output: png(sprites.render(frame))}
        else:
            outputs = {}
            for item in sprites.data["symbols"]:
                # Avoid using untrusted build names as paths.
                for frame in item["frames"]:
                    name = f"s_{item['symbol_hash']:08x}_{frame['number']}.png"
                    outputs[args.output / name] = png(sprites.render(frame))
                    print(name, item["name"], frame["number"], frame["duration"])
    if not outputs:
        raise ValueError("no sprites found")
    publish_files(outputs)
    print(f"{len(outputs)} output(s): {args.output}")


if __name__ == "__main__":
    cli(main)
