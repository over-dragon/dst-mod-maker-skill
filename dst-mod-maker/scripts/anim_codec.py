"""ANIM v4 读写。字典字段与 unpack_anim.parse_anim_bin 一致，帧数等统计写出时重算。"""
import math
import struct
from functools import lru_cache

from unpack_anim import parse_anim_bin


@lru_cache(maxsize=8192)
def strhash(name):
    """Klei 的大小写不敏感 32 位 SDBM，按 UTF-8 字节折叠 ASCII 大写。"""
    result = 0
    for value in name.encode("utf-8").lower():
        result = (65599 * result + value) & 0xFFFFFFFF
    return result


def _uint(n, field):
    if type(n) is not int or not 0 <= n <= 0xFFFFFFFF:
        raise ValueError(f"{field} must be uint32, got {n!r}")
    return n


def _text(name, field, empty_ok=False):
    if not isinstance(name, str) or (not empty_ok and not name) or "\x00" in name:
        raise ValueError(f"invalid {field}: {name!r}")
    return name


def _string(name):
    data = name.encode("utf-8")
    return struct.pack("<i", len(data)) + data


def _float(value):
    if type(value) not in (float, int) or not math.isfinite(value):
        raise ValueError(f"invalid float: {value!r}")
    return value


def encode_anim(anim):
    """名称优先，None 时保留原始 *_hash。新事件只需提供 event_names。"""
    if anim.get("version", 4) != 4 or not anim["animations"]:
        raise ValueError("expected non-empty ANIM v4")
    names = {}

    def intern(name, raw, field):
        if name is None:
            return _uint(raw, field)
        h = strhash(_text(name, field, empty_ok=field in ("layer", "hash_names")))
        previous = names.setdefault(h, name)
        if previous != name and previous.encode().lower() != name.encode().lower():
            raise ValueError(f"hash collision: {previous!r} and {name!r}")
        return h

    for key, name in anim.get("hash_names", {}).items():
        if name is None or intern(name, None, "hash_names") != int(key):
            raise ValueError(f"invalid hash_names entry {key!r}: {name!r}")

    data = bytearray(24)
    nframes = nevents = nelements = 0
    used = set()
    for clip in anim["animations"]:
        bank = intern(clip.get("bank"), clip.get("bank_hash"), "bank")
        name = _text(clip["name"], "animation name")
        face = _uint(clip["facing"], "facing")
        fps = _float(clip["fps"])
        frames = clip["frames"]
        if not (0 < face <= 255 and fps > 0 and frames):
            raise ValueError(f"bad facing/fps/frame count: {name!r}")
        identity = (bank, name, face)
        if identity in used:
            raise ValueError(f"duplicate animation (bank, name, facing): {identity!r}")
        used.add(identity)
        data += _string(name) + struct.pack("<BIfI", face, bank, fps, len(frames))
        nframes += len(frames)
        for frame in frames:
            x, y, w, h = (_float(frame[k]) for k in ("x", "y", "w", "h"))
            if w < 0 or h < 0:
                raise ValueError(f"negative frame size: {name!r}")
            raw = frame.get("events", [])
            events = frame.get("event_names", [None] * len(raw))
            if raw and len(raw) != len(events):
                raise ValueError("events and event_names counts differ")
            data += struct.pack("<4fI", x, y, w, h, len(events))
            nevents += len(events)
            for i, event in enumerate(events):
                value = intern(event, raw[i] if raw else None, "event")
                data += struct.pack("<I", value)
            elements = frame["elements"]
            nelements += len(elements)
            data += struct.pack("<I", len(elements))
            for e in elements:
                symbol = intern(e.get("symbol"), e.get("symbol_hash"), "symbol")
                layer = intern(e.get("layer"), e.get("layer_hash"), "layer")
                matrix = (_float(e[k]) for k in ("a", "b", "c", "d", "tx", "ty", "zIndex"))
                data += struct.pack("<III7f", symbol, _uint(e["number"], "number"), layer, *matrix)
    struct.pack_into("<4s5I", data, 0, b"ANIM", 4, nelements, nframes, nevents, len(used))
    data += struct.pack("<I", len(names))
    for key, name in names.items():
        data += struct.pack("<I", key) + _string(name)
    return bytes(data)


def _same_name_table(data, encoded, names):
    """Some editors store both a layer name and a symbol differing only by case."""
    start = len(encoded) - 4 - sum(8 + len(v.encode("utf-8")) for v in names.values())
    if data[:start] != encoded[:start] or start + 4 > len(data):
        return False
    count, = struct.unpack_from("<I", data, start)
    pos = start + 4
    if count <= len(names) or count > (len(data)-pos)//8:
        return False
    for _ in range(count):
        if pos + 8 > len(data):
            return False
        key, length = struct.unpack_from("<II", data, pos)
        pos += 8
        canonical = names.get(str(key))
        if canonical is None or pos + length > len(data):
            return False
        if data[pos:pos+length].lower() != canonical.encode("utf-8").lower():
            return False
        pos += length
    return pos == len(data)


def decode_anim(data, *, allow_aliases=False):
    """编辑前验证未截断、字符串无损、hash 一致、统计与实际长度一致。"""
    try:
        anim = parse_anim_bin(data)
        encoded = encode_anim(anim)
    except (struct.error, IndexError) as exc:
        raise ValueError("malformed or truncated ANIM v4") from exc
    # 部分老动画没有末尾的空表。保留未知 hash 的整数值。
    if data != encoded and (anim["hash_names"] or data != encoded[:-4]):
        if not (allow_aliases and _same_name_table(data, encoded, anim["hash_names"])):
            raise ValueError("ANIM does not round-trip; check hash table, names or trailing data")
    return anim
