"""Standard-library validation shared by KTEX readers, writers and asset checks."""
import math
import re
import struct
from xml.etree import ElementTree as ET

MAX_SIDE = 8192
MAX_BYTES = 384 * 1024 * 1024
MAX_XML = 4 * 1024 * 1024
MAX_ELEMENTS = 8192
FORMATS = {0: "bc1", 1: "bc2", 2: "bc3", 4: "rgba", 5: "rgb"}
LEVEL = struct.Struct("<HHHI")


def pillow():
    try:
        from PIL import Image
    except ImportError as exc:
        raise ValueError("读写图片需要 Pillow，请用当前 Python 安装 Pillow") from exc
    return Image


def layout(fmt, width, height):
    if fmt in ("rgb", "rgba"):
        pitch = width * len(fmt)
        return pitch, pitch * height
    pitch = ((width + 3) // 4) * (8 if fmt == "bc1" else 16)
    return pitch, pitch * ((height + 3) // 4)


def inspect_tex(data):
    """Validate a complete little-endian KTEX 2D texture, including every mip."""
    if len(data) < 8 or data[:4] != b"KTEX":
        raise ValueError("缺少 KTEX 文件头")
    header, = struct.unpack_from("<I", data, 4)
    platform, pixel = header & 15, (header >> 4) & 31
    kind, count = (header >> 9) & 15, (header >> 13) & 31
    if platform != 0 or kind != 1 or pixel not in FORMATS:
        raise ValueError(f"不支持的 KTEX 平台 {platform}、类型 {kind} 或格式 {pixel}")
    fmt = FORMATS[pixel]
    start = 8 + count * LEVEL.size
    if not count or len(data) < start or len(data) > MAX_BYTES:
        raise ValueError("KTEX 层表或文件大小异常")
    w, h = struct.unpack_from("<HH", data, 8)
    if not (0 < w <= MAX_SIDE and 0 < h <= MAX_SIDE and count <= max(w, h).bit_length()):
        raise ValueError(f"KTEX 尺寸或 mip 数异常 {w}×{h} / {count}")
    size = start
    for i in range(count):
        width, height, pitch, length = LEVEL.unpack_from(data, 8 + i * LEVEL.size)
        if ((width, height) != (max(1, w >> i), max(1, h >> i))
                or (pitch, length) != layout(fmt, width, height)):
            raise ValueError(f"KTEX mip {i} 的尺寸、行距或数据长度异常")
        size += length
    if size != len(data):
        raise ValueError(f"KTEX 总长度不匹配，预期 {size}，实际 {len(data)}")
    return {"width": w, "height": h, "format": fmt, "mips": count}


def texture_name(name):
    """Allow one local filename only. Names also become PNG paths on export."""
    if (not re.fullmatch(r"[\w-][\w. -]*\.tex", name, re.IGNORECASE)
            or re.fullmatch(r"CON|PRN|AUX|NUL|COM[0-9¹²³]|LPT[0-9¹²³]",
                            name.split(".")[0].rstrip(), re.IGNORECASE)):
        raise ValueError(f"不安全或无效的 .tex 文件名 {name!r}")
    return name


def parse_atlas(xml):
    """Read a one-page atlas into (texture_filename, name -> (u1,v1,u2,v2))."""
    if len(xml) > MAX_XML or b"\x00" in xml or b"<!DOCTYPE" in xml.upper():
        raise ValueError("图集 XML 过大或含不支持的声明")
    try:
        root = ET.fromstring(xml.decode("utf-8-sig"))
    except (ET.ParseError, UnicodeError) as exc:
        raise ValueError(f"无效的图集 XML，需 UTF-8 编码。{exc}") from exc
    if root.tag != "Atlas" or len(root.findall("Texture")) != 1 or len(root.findall("Elements")) != 1:
        raise ValueError("需要单页 Atlas，含一个 Texture 和一个 Elements")
    filename = texture_name(root.find("Texture").get("filename", ""))
    elements = root.find("Elements")
    if not 1 <= len(elements) <= MAX_ELEMENTS:
        raise ValueError(f"图集需包含 1 到 {MAX_ELEMENTS} 个元素")
    seen, result = set(), {}
    for element in elements:
        name = texture_name(element.get("name", ""))
        if element.tag != "Element" or name.casefold() in seen:
            raise ValueError(f"重复或非法的图集元素 {name}")
        seen.add(name.casefold())
        try:
            u1, v1, u2, v2 = (float(element.attrib[k]) for k in ("u1", "v1", "u2", "v2"))
        except (KeyError, ValueError) as exc:
            raise ValueError(f"{name} 的 UV 缺失或无效") from exc
        if not (0 <= u1 < u2 <= 1 and 0 <= v1 < v2 <= 1):
            raise ValueError(f"{name} 的 UV 越界或反向")
        result[name] = u1, v1, u2, v2
    return filename, result


def pixel_box(uv, width, height):
    """XML uses bottom-left UVs, either pixel boundaries or half-texel insets."""
    u1, v1, u2, v2 = uv
    # Snap small float errors from six-decimal atlas exports before rounding out.
    def snap(value):
        return round(value) if abs(value - round(value)) < .005 else value
    box = (math.floor(snap(u1 * width)), math.floor(snap((1 - v2) * height)),
           math.ceil(snap(u2 * width)), math.ceil(snap((1 - v1) * height)))
    if box[2] <= box[0] or box[3] <= box[1]:
        raise ValueError(f"空的 UV 裁剪范围 {uv}")
    return box
