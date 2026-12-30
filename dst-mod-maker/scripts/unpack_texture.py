#!/usr/bin/env python3
"""Read KTEX mip levels or export individual PNGs from a one-page DST atlas."""
import argparse
from io import BytesIO
import json
from pathlib import Path

from texture_codec import (LEVEL, MAX_BYTES, MAX_SIDE, MAX_XML, inspect_tex,
                           parse_atlas, pillow, pixel_box)


def decode_tex(data, *, mip=0, premultiplied=True):
    """Return a top-down, straight-alpha Pillow RGBA image from KTEX bytes."""
    info = inspect_tex(data)
    if not 0 <= mip < info["mips"]:
        raise ValueError(f"mip 索引应在 0 到 {info['mips'] - 1} 之间")
    Image = pillow()
    start = 8 + LEVEL.size * info["mips"]
    for i in range(mip + 1):
        w, h, pitch, length = LEVEL.unpack_from(data, 8 + i * LEVEL.size)
        start += length
    payload = data[start - length:start]
    fmt = info["format"]
    if fmt.startswith("bc"):
        level = Image.frombytes("RGBA", (w, h), payload, "bcn", int(fmt[-1]))
        payload = level.tobytes()
    mode = "RGB" if fmt == "rgb" else ("RGBa" if premultiplied else "RGBA")
    image = Image.frombytes(mode, (w, h), payload).convert("RGBA")
    if premultiplied and fmt.startswith("bc"):
        # BC3 may leave nonzero color channels on pixels decoded with alpha zero.
        image.paste((0, 0, 0, 0), mask=image.getchannel("A").point([255] + [0] * 255))
    return image.transpose(Image.Transpose.FLIP_TOP_BOTTOM)


def _read(path, limit):
    if path.stat().st_size > limit:
        raise ValueError(f"文件过大 {path}")
    return path.read_bytes()


def _png(image):
    buf = BytesIO()
    image.save(buf, format="PNG")
    return buf.getvalue()


def main(argv=None):
    from asset_io import publish_files

    parser = argparse.ArgumentParser(description="KTEX 转 PNG，或按图集 XML 中的 UV 拆图")
    parser.add_argument("input", type=Path)
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("-o", "--output", type=Path, help="TEX 输入填新 .png 路径，XML 输入填输出目录")
    mode.add_argument("--summary", action="store_true", help="只检查结构并打印 JSON")
    parser.add_argument("--mip", type=int, default=0, help="仅适用于 TEX，0 为原始大小")
    parser.add_argument("--straight", action="store_true", help="源文件已用直通 Alpha，跳过反预乘")
    args = parser.parse_args(argv)
    path = args.input
    elements = {}
    if path.suffix.lower() == ".xml":
        if args.mip:
            parser.error("按图集拆图只支持 mip 0")
        filename, elements = parse_atlas(_read(path, MAX_XML))
        path = path.with_name(filename)
        if path.resolve().parent != args.input.parent.resolve():
            raise ValueError("XML 引用的纹理必须在图集同目录下")
    elif path.suffix.lower() != ".tex":
        parser.error("输入必须为 .tex 或 .xml")
    elif args.output and args.output.suffix.lower() != ".png":
        parser.error("TEX 输出须为 .png 文件")
    data = _read(path, MAX_BYTES)
    info = inspect_tex(data)
    boxes = {name: pixel_box(uv, info["width"], info["height"]) for name, uv in elements.items()}
    if args.summary:
        if args.mip or args.straight:
            parser.error("--summary 检查全部层的结构，不接受像素转换参数")
        print(json.dumps(dict(info, texture=path.name, elements=boxes), ensure_ascii=False))
        return
    if sum((r - l) * (b - t) for l, t, r, b in boxes.values()) > MAX_SIDE ** 2:
        raise ValueError("图集的裁剪像素总量超限，请检查重复或重叠区域")
    image = decode_tex(data, mip=args.mip, premultiplied=not args.straight)
    if boxes:
        files = {args.output / (name[:-4] + ".png"): _png(image.crop(box))
                 for name, box in boxes.items()}
    else:
        files = {args.output: _png(image)}
    publish_files(files)
    print(f"{info['format']} {image.width}×{image.height} PNG={len(files)}\n{args.output}")


if __name__ == "__main__":
    from asset_io import cli
    cli(main)
