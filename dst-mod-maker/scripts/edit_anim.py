"""用 JSON 计划编辑已编译的 DST 动画 ZIP。只写新包，说明见 references/animation_editing.md。"""
import argparse
import copy
import json
import math
from pathlib import Path

from anim_codec import decode_anim, encode_anim, strhash
from asset_io import cli, publish_files, read_zip, zip_bytes
from build_codec import decode_build, encode_build
from texture_codec import inspect_tex


def _keys(obj, allowed):
    if not isinstance(obj, dict) or set(obj) - set(allowed):
        raise ValueError(f"expected object with keys {sorted(allowed)}, got {obj!r}")


def _list(values):
    if not isinstance(values, list):
        raise ValueError(f"expected list, got {values!r}")
    return values


def _name(value):
    if not isinstance(value, str) or not value.strip() or "\x00" in value:
        raise ValueError(f"invalid name {value!r}")
    return value


def _number(value):
    if type(value) not in (int, float) or not math.isfinite(value):
        raise ValueError(f"expected finite number, got {value!r}")
    return value


def _index(value, maximum):
    if type(value) is not int or not 0 <= value <= maximum:
        raise ValueError(f"index {value!r} outside 0..{maximum}")
    return value


def _range(clip, op):
    size = len(clip["frames"])
    start, end = _list(op.get("frames", [0, size]))
    if _index(start, size) >= _index(end, size):
        raise ValueError("empty frame range")
    return start, end


def _select(clips, selector):
    """选中同名的所有方向，或指定单个 bank / facing。"""
    if isinstance(selector, str):
        selector = {"name": selector}
    _keys(selector, ("name", "bank", "facing"))
    name = _name(selector["name"])
    bank = strhash(_name(selector["bank"])) if "bank" in selector else None
    face = _index(selector["facing"], 255) if "facing" in selector else None
    result = [a for a in clips if a["name"] == name and
              (bank is None or a["bank_hash"] == bank) and (face is None or a["facing"] == face)]
    if not result:
        raise ValueError(f"animation not found: {selector!r}")
    return result


def _read(path):
    files = read_zip(path)
    for key in files:
        if key.split("/")[-1].lower() in ("anim.bin", "build.bin") and key not in ("anim.bin", "build.bin"):
            raise ValueError(f"expected one package with lowercase bin entries at root: {key}")
    anim = decode_anim(files["anim.bin"]) if "anim.bin" in files else None
    build = decode_build(files["build.bin"]) if "build.bin" in files else None
    if not (anim or build):
        raise ValueError(f"no anim.bin or build.bin: {path}")
    if build:
        for page in build["atlas_pages"]:
            if page not in files:
                raise ValueError(f"missing atlas {page} in {path}")
            inspect_tex(files[page])
    return files, anim, build


def _rename(items, field, changes):
    """只在同一命名空间内检查冲突，允许交换两个名字。"""
    if not isinstance(changes, dict) or not changes:
        raise ValueError("expected a non-empty rename map")
    mapping = {strhash(_name(k)): _name(v) for k, v in changes.items()}
    if len(mapping) != len(changes):
        raise ValueError(f"ambiguous source names in {changes!r}")
    seen, targets = set(), {}
    for item, key in items:
        old = item[field]
        if old in mapping:
            item[key] = mapping[old]
            item[field] = strhash(item[key])
            seen.add(old)
        if targets.setdefault(item[field], old) != old:
            raise ValueError(f"rename conflict in {field}: {item[key]}")
    if mapping.keys() != seen:
        raise ValueError(f"unmatched name in {changes!r}")


def _rename_all(anim, build, changes):
    _keys(changes, ("banks", "build", "symbols", "layers"))
    clips = anim["animations"] if anim else []

    def elements():
        return (e for a in clips for f in a["frames"] for e in f["elements"])

    if "banks" in changes:
        _rename(((a, "bank") for a in clips), "bank_hash", changes["banks"])
    if "layers" in changes:
        _rename(((e, "layer") for e in elements()), "layer_hash", changes["layers"])
    if "symbols" in changes:
        def symbols():
            if build:
                yield from ((s, "name") for s in build["symbols"])
            yield from ((e, "symbol") for e in elements())
        _rename(symbols(), "symbol_hash", changes["symbols"])
        if build:
            build["symbols"].sort(key=lambda s: s["symbol_hash"])
            build.pop("hash_names", None)
    if "build" in changes:
        if not build:
            raise ValueError("build rename requires build.bin")
        build["build"] = _name(changes["build"])


def _frame_for(symbols, element):
    n = element["number"]
    for frame in symbols.get(element["symbol_hash"], ()):
        if frame["number"] <= n < frame["number"] + frame["duration"]:
            return frame
    return None


def _check_refs(anim, symbols, external, have_build):
    unresolved = set()
    for clip in anim["animations"]:
        for i, frame in enumerate(clip["frames"]):
            for e in frame["elements"]:
                if _frame_for(symbols, e) is None:
                    ref = (e["symbol"] or e["symbol_hash"], e["number"])
                    if have_build and (e["symbol_hash"] not in external or e["symbol_hash"] in symbols):
                        raise ValueError(f"{clip['name']} frame {i}: unresolved symbol/number {ref}")
                    unresolved.add(ref)
    if unresolved:
        print(f"WARNING: {len(unresolved)} external symbol/number pairs unverified; "
              f"example {next(iter(unresolved))!r}")


def _pair(value):
    x, y = _list(value)
    return _number(x), _number(y)


def _transform(e, op):
    """对世界坐标左乘 R*S，以原点或给定的舞台坐标为中心。"""
    dx, dy = _pair(op.get("translate", [0, 0]))
    angle = math.radians(_number(op.get("rotate", 0)))
    scale = op.get("scale", 1)
    sx, sy = _pair(scale) if isinstance(scale, list) else (_number(scale), scale)
    if not sx or not sy:
        raise ValueError("scale cannot be zero")
    co, si = math.cos(angle), math.sin(angle)
    ox, oy = _pair(op.get("pivot", [e["tx"], e["ty"]]))

    def linear(x, y):
        return co * sx * x - si * sy * y, si * sx * x + co * sy * y

    def transform(x, y):
        x, y = linear(x - ox, y - oy)
        return x + ox + dx, y + oy + dy

    e["a"], e["b"] = linear(e["a"], e["b"])
    e["c"], e["d"] = linear(e["c"], e["d"])
    e["tx"], e["ty"] = transform(e["tx"], e["ty"])
    return transform


def _corners(frame):
    for sx in (-.5, .5):
        for sy in (-.5, .5):
            yield frame["x"] + sx * frame["w"], frame["y"] + sy * frame["h"]


def _bounds(frame, symbols, moved):
    """按各贴图矩形重算。外部符号无几何时用原整帧包围盒做保守估计。"""
    points = []
    for e in frame["elements"]:
        box = _frame_for(symbols, e)
        if box:
            points.extend((e["a"]*x + e["c"]*y + e["tx"], e["b"]*x + e["d"]*y + e["ty"])
                          for x, y in _corners(box))
        elif id(e) in moved:
            points.extend(moved[id(e)](x, y) for x, y in _corners(frame))
        else:
            points.extend(_corners(frame))
    xs, ys = zip(*points)
    frame.update(x=(min(xs)+max(xs))/2, y=(min(ys)+max(ys))/2,
                 w=max(xs)-min(xs), h=max(ys)-min(ys))


def _move(frame, selection, position):
    elements = frame["elements"]
    ids = {id(e) for e in selection}
    rest = [e for e in elements if id(e) not in ids]
    if position in ("front", "back"):
        at = 0 if position == "front" else len(rest)
    else:
        _keys(position, ("before", "after"))
        key, = position
        target = strhash(_name(position[key]))
        indexes = [i for i, e in enumerate(rest) if e["layer_hash"] == target]
        if not indexes:
            raise ValueError(f"no remaining layer matching {position}")
        at = indexes[0] if key == "before" else indexes[-1] + 1
    rest[at:at] = selection
    for i, e in enumerate(rest):
        e["zIndex"] = 10 * i / len(rest) - 5
    frame["elements"] = rest


def _edit_elements(clip, op, symbols):
    start, end = _range(clip, op)
    where = {k+"_hash": strhash(_name(op[k])) for k in ("symbol", "layer") if k in op}
    if "number" in op:
        where["number"] = _index(op["number"], 0xFFFFFFFF)
    action = op["op"]
    if action == "transform" and not (op.keys() & {"rotate", "translate", "scale"}):
        raise ValueError("transform requires rotate, translate or scale")
    if action != "transform" and not where:
        raise ValueError(f"{action} requires symbol, layer or number")
    matched = False
    for f in clip["frames"][start:end]:
        selected = [e for e in f["elements"] if all(e[k] == v for k, v in where.items())]
        if not selected:
            continue
        matched = True
        if action == "order":
            _move(f, selected, op["position"])
            continue
        moved = {}
        for e in selected:
            if action == "transform":
                moved[id(e)] = _transform(e, op)
            else:
                e["symbol"] = _name(op["to"])
                e["symbol_hash"] = strhash(e["symbol"])
                e["number"] = _index(op.get("to_number", e["number"]), 0xFFFFFFFF)
                if not _frame_for(symbols, e):
                    raise ValueError("replace requires a matching build frame; supply builds if external")
        _bounds(f, symbols, moved)
    if not matched:
        raise ValueError(f"no matching elements in {clip['name']}: {op!r}")


_FILTER = {"frames", "symbol", "layer", "number"}
_ARGS = {
    "transform": _FILTER | {"translate", "rotate", "scale", "pivot"},
    "order": _FILTER | {"position"},
    "replace": _FILTER | {"to", "to_number"},
    "timing": {"fps", "seconds"},
    "rename": {"new_name"},
    "duplicate": {"new_name"},
    "copy": {"frames", "at", "times"},
    "insert": {"source", "frames", "at", "times"},
    "delete": {"frames"},
    "slice": {"frames"},
}


def _operation(clips, op, symbols):
    action = op["op"]
    if action not in _ARGS:
        raise ValueError(f"unknown operation: {action}")
    _keys(op, {"op", "name", "bank", "facing"} | _ARGS[action])
    selected = _select(clips, {k: op[k] for k in ("name", "bank", "facing") if k in op})
    for clip in selected:
        frames = clip["frames"]
        if action in ("rename", "duplicate"):
            if action == "duplicate":
                clip = copy.deepcopy(clip)
                clips.append(clip)
            clip["name"] = _name(op["new_name"])
        elif action == "timing":
            if ("fps" in op) == ("seconds" in op):
                raise ValueError("choose exactly one of fps or seconds")
            value = _number(op.get("fps", op.get("seconds")))
            if value <= 0:
                raise ValueError("fps/seconds must be positive")
            clip["fps"] = value if "fps" in op else len(frames)/value
        elif action in ("delete", "slice"):
            start, end = _range(clip, op)
            if action == "delete":
                del frames[start:end]
                if not frames:
                    raise ValueError("cannot delete all frames")
            else:
                clip["frames"] = frames[start:end]
        elif action in ("copy", "insert"):
            src = clip
            if action == "insert":
                sources = _select(clips, op["source"])
                if len(sources) != 1:
                    raise ValueError("insert requires one source clip; specify bank and facing")
                src = sources[0]
            start, end = _range(src, op)
            at = _index(op.get("at", end if action == "copy" else len(frames)), len(frames))
            times = _index(op.get("times", 1), 100000)
            block = src["frames"][start:end]
            if not times or len(frames) + len(block)*times > 100000 or \
                    times * sum(len(f["elements"]) for f in block) > 1000000:
                raise ValueError("invalid or excessive frame repetition")
            frames[at:at] = [copy.deepcopy(f) for _ in range(times) for f in block]
        else:
            _edit_elements(clip, op, symbols)


def edit(source, plan, base, out=None, split=None):
    """先完整校验再一次性发布。base 为计划文件目录。"""
    _keys(plan, ("merge", "builds", "external_symbols", "rename", "operations", "keep", "replace_pages"))
    files, anim, build = _read(source)
    clips = anim["animations"] if anim else []
    if not anim and plan.keys() & {"merge", "operations", "keep", "builds", "external_symbols"}:
        raise ValueError("animation edits require anim.bin")
    for path in _list(plan.get("merge", [])):
        other_files, other, other_build = _read(base / _name(path))
        if not other:
            raise ValueError(f"missing anim.bin in {path}")
        if other_build and any(files.get(k) != other_files[k] for k in ["build.bin", *other_build["atlas_pages"]]):
            raise ValueError("merge requires identical local build/atlases or an ANIM-only source")
        clips.extend(other["animations"])
    changes = plan.get("rename", {})
    _rename_all(anim, build, changes)
    symbols = {s["symbol_hash"]: s["frames"] for s in build["symbols"]} if build else {}
    for path in _list(plan.get("builds", [])):
        _, _, extra = _read(base / _name(path))
        if not extra:
            raise ValueError(f"missing build.bin in {path}")
        for s in extra["symbols"]:
            symbols.setdefault(s["symbol_hash"], s["frames"])
    for i, op in enumerate(_list(plan.get("operations", []))):
        try:
            _operation(clips, op, symbols)
        except (ValueError, KeyError, TypeError) as exc:
            raise ValueError(f"operations[{i}]: {exc}") from exc
    if "keep" in plan:
        ids = {id(c) for selector in _list(plan["keep"]) for c in _select(clips, selector)}
        if not ids:
            raise ValueError("keep requires at least one animation")
        clips[:] = [c for c in clips if id(c) in ids]
    if anim:
        external = {strhash(_name(s)) for s in _list(plan.get("external_symbols", []))}
        _check_refs(anim, symbols, external, bool(build or plan.get("builds")))
        if plan.get("merge") or plan.get("operations") or "keep" in plan or changes.keys() - {"build"}:
            anim.pop("hash_names", None)
            files["anim.bin"] = encode_anim(anim)
            decode_anim(files["anim.bin"])
    if build and changes.keys() & {"symbols", "build"}:
        files["build.bin"] = encode_build(build)
        decode_build(files["build.bin"])
    pages = plan.get("replace_pages", {})
    _keys(pages, build["atlas_pages"] if build else [])
    for key, path in pages.items():
        data = (base / _name(path)).read_bytes()
        if inspect_tex(data) != inspect_tex(files[key]):
            raise ValueError(f"replacement size, format or mip count mismatch: {key}")
        files[key] = data
    if split is not None:
        if not clips or out is not None:
            raise ValueError("split requires anim.bin and no -o")
        # 图集和 BILD 只保留一份，避免每个动画重复注册同名 build。
        files.pop("anim.bin")
        shared = "shared.zip" if build else "attachments.zip"
        outputs = {split / shared: zip_bytes(files)} if files else {}
        for i, clip in enumerate(clips):
            path = split / f"clip_{i:04d}.zip"
            outputs[path] = zip_bytes({"anim.bin": encode_anim({"animations": [clip]})})
    else:
        if out is None or out.suffix.lower() != ".zip":
            raise ValueError("output must be a new .zip file")
        outputs = {out: zip_bytes(files)}
    publish_files(outputs)
    return list(outputs)


def _unique(pairs):
    values = dict(pairs)
    if len(values) != len(pairs):
        raise ValueError("duplicate JSON key in plan")
    return values


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("input", type=Path)
    p.add_argument("--plan", type=Path, help="UTF-8 JSON 计划，省略时仅拆分")
    mode = p.add_mutually_exclusive_group(required=True)
    mode.add_argument("-o", "--out", type=Path, help="输出新的动画 ZIP")
    mode.add_argument("--split", type=Path, help="目录内分动作写出，共享 build 放入 shared.zip，纯附件放入 attachments.zip")
    args = p.parse_args()
    if not args.plan and not args.split:
        p.error("--plan is required with -o")
    plan, base = {}, Path.cwd()
    if args.plan:
        base = args.plan.parent
        plan = json.loads(args.plan.read_text(encoding="utf-8-sig"), object_pairs_hook=_unique)
    for path in edit(args.input, plan, base, args.out, args.split):
        print(f"wrote {path}")


if __name__ == "__main__":
    cli(main)
