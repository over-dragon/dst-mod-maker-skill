"""BILD v6 with geometry. Frame start/count index six-float vertices, not bytes."""
from bisect import bisect_right
import math
import struct

from anim_codec import strhash
from unpack_anim import parse_build_bin


def _string(name):
    if not name or "\0" in name:
        raise ValueError("empty or invalid BILD name")
    raw = name.encode("utf-8")
    return struct.pack("<I", len(raw)) + raw


def encode_build(build):
    pages, verts = build["atlas_pages"], build["vertices"]
    symbols = {}
    names = {int(k): v for k, v in build.get("hash_names", {}).items()}
    if build.get("version", 6) != 6 or len(set(pages)) != len(pages):
        raise ValueError("bad version or duplicate atlas pages")
    for item in build["symbols"]:
        name = item.get("name")
        key = item["symbol_hash"] if name is None else strhash(name)
        if key in symbols:
            raise ValueError(f"duplicate symbol hash: {name} ({key})")
        if name is not None:
            names[key] = name
        symbols[key] = item["frames"]
    out = bytearray(struct.pack("<4sIII", b"BILD", 6, len(symbols), sum(map(len, symbols.values()))))
    out += _string(build["build"]) + struct.pack("<I", len(pages))
    for page in pages:
        out += _string(page)
    for key, frames in sorted(symbols.items()):
        out += struct.pack("<II", key, len(frames))
        end = 0
        for fr in frames:
            n, d, start, size = (fr[k] for k in ("number", "duration", "start", "count"))
            rect = [fr[k] for k in ("x", "y", "w", "h")]
            if (n < end or d <= 0 or size % 3 or start + size > len(verts) or
                    not all(map(math.isfinite, rect)) or min(rect[2:]) < 0):
                raise ValueError(f"invalid interval, bounds or vertex range for {names.get(key, key)}:{n}")
            end = n + d
            out += struct.pack("<II4fII", n, d, *rect, start, size)
    out += struct.pack("<I", len(verts))
    for vertex in verts:
        u, v, page = vertex[3:]
        if (not all(map(math.isfinite, vertex)) or not (0 <= u <= 1 and 0 <= v <= 1)
                or int(page) != page or not 0 <= page < len(pages)):
            raise ValueError(f"invalid BILD vertex {vertex}")
        out += struct.pack("<6f", *vertex)
    out += struct.pack("<I", len(names))
    for k, v in names.items():
        if strhash(v) != k:
            raise ValueError(f"bad BILD hash table entry {v!r}")
        out += struct.pack("<I", k) + _string(v)
    return bytes(out)


def decode_build(raw):
    try:
        build = parse_build_bin(raw, geometry=True)
        encoded = encode_build(build)
    except (IndexError, struct.error) as exc:
        raise ValueError("truncated BILD v6") from exc
    if raw != encoded and (build["hash_names"] or raw != encoded[:-4]):
        raise ValueError("BILD does not round-trip, check symbol order, names or trailing data")
    return build


def unresolved_refs(anim, build):
    """Return unique missing (name/hash, number, same-symbol-present) references."""
    symbols = {}
    for symbol in build["symbols"]:
        frames = symbol["frames"]
        symbols[symbol["symbol_hash"]] = ([fr["number"] for fr in frames], frames)
    seen, missing = set(), []
    for clip in anim["animations"]:
        for frame in clip["frames"]:
            for el in frame["elements"]:
                key, number = el["symbol_hash"], el["number"]
                if (key, number) in seen:
                    continue
                seen.add((key, number))
                if key in symbols:
                    starts, frames = symbols[key]
                    index = bisect_right(starts, number) - 1
                    if index >= 0 and number < starts[index] + frames[index]["duration"]:
                        continue
                missing.append((el["symbol"] or str(key), number, key in symbols))
    return missing
