"""Spriter SCML 1.0 子集 → Klei build.xml、animation.xml 和 PNG 的中间 ZIP。"""
import argparse
import io
import math
import re
from bisect import bisect_right
from pathlib import Path, PureWindowsPath
from xml.etree import ElementTree as ET

from anim_codec import strhash
from asset_io import cli, publish_files, zip_bytes


def _children(node, *allowed):
    for el in node:
        if el.tag not in allowed:
            raise ValueError(f"unsupported SCML <{el.tag}> in <{node.tag}>")


def _id(el, field="id"):
    value = int(el.attrib[field])
    if not 0 <= value < 2**32:
        raise ValueError(f"invalid {el.tag}.{field}")
    return value


def _index(parent, tag):
    result = {}
    for el in parent.findall(tag):
        key = _id(el)
        if key in result:
            raise ValueError(f"duplicate {tag} id={key}")
        result[key] = el
    return result


def _float(el, field, default):
    value = float(el.get(field, default))
    if not math.isfinite(value):
        raise ValueError(f"invalid {el.tag}.{field}")
    return value


def _named(el):
    name = el.attrib["name"].strip()
    if not name:
        raise ValueError(f"empty {el.tag} name")
    return name


def _png(base, el, budget):
    from PIL import Image
    name = _named(el).replace("\\", "/")
    if (PureWindowsPath(name).anchor or ":" in name or ".." in name.split("/")
            or not name.lower().endswith(".png") or el.get("type", "image") != "image"):
        raise ValueError(f"expected a relative PNG path: {name!r}")
    path = (base/name).resolve()
    if not path.is_relative_to(base) or not path.is_file() or path.stat().st_size > budget:
        raise ValueError(f"missing, oversized or external PNG: {name}")
    raw = path.read_bytes()
    with Image.open(io.BytesIO(raw), formats=["PNG"]) as img:
        w, h = img.size
        if (max(w, h) > 2048 or img.is_animated or
                (int(el.get("width", w)), int(el.get("height", h))) != (w, h)):
            raise ValueError(f"oversized, animated or wrong PNG dimensions: {name}")
        img.verify()
    return raw, w, h


def _build(root, path, files):
    sprites = {}
    build = ET.Element("Build", name=path.name)
    budget, pixels, symbols = 256 * 1024**2, 0, set()
    for folder_id, folder in _index(root, "folder").items():
        _children(folder, "file")
        name = _named(folder)
        if strhash(name) in symbols:
            raise ValueError(f"duplicate symbol: {name}")
        symbols.add(strhash(name))
        frames = {}
        for file_id, f in _index(folder, "file").items():
            _children(f)
            raw, w, h = _png(path.parent, f, budget)
            pixels += w*h
            budget -= len(raw)
            if pixels > 32_000_000:
                raise ValueError("SCML images exceed 32 megapixels")
            match = re.search(r"-(\d+)\.png$", f.attrib["name"], re.I)
            number = int(match[1]) if match else file_id
            if number in frames or number >= 2**32:
                raise ValueError(f"duplicate or invalid frame {name}:{number}")
            px, py = _float(f, "pivot_x", 0), _float(f, "pivot_y", 1)
            stem = f"sprite_{folder_id}_{file_id}"
            files[stem + ".png"] = raw
            sprites[folder_id, file_id] = (name, number, w, h, px, py)
            frames[number] = dict(framenum=str(number), duration="1", image=stem,
                                  w=str(w), h=str(h), x=str((.5-px)*w), y=str((py-.5)*h))
        if frames:
            symbol = ET.SubElement(build, "Symbol", name=name)
            for index in sorted(frames):
                ET.SubElement(symbol, "Frame", frames[index])
    if not sprites:
        raise ValueError("no sprite PNGs")
    files["build.xml"] = ET.tostring(build, encoding="utf-8")
    return sprites


def _keys(node, length):
    keys = _index(node, "key")
    times = []
    for key in keys.values():
        time = int(key.get("time", 0))
        if not 0 <= time <= length or (times and time <= times[-1]):
            raise ValueError(f"invalid or unordered {node.tag} keys at {time}ms")
        if key.get("curve_type", "linear") not in ("linear", "instant"):
            raise ValueError(f"unsupported SCML curve: {key.get('curve_type')}")
        times.append(time)
    if not times:
        raise ValueError(f"empty {node.tag}")
    return keys, times


def _timeline(node, sprites, length, loop):
    _children(node, "key")
    kind = node.get("object_type", "sprite")
    if kind not in ("sprite", "bone"):
        raise ValueError(f"unsupported timeline type: {kind}")
    tag = "bone" if kind == "bone" else "object"
    keys, times = _keys(node, length)
    poses = []
    for key in keys.values():
        if len(key) != 1 or key[0].tag != tag:
            raise ValueError(f"expected one <{tag}> per key")
        obj = key[0]
        _children(obj)
        if _float(obj, "a", 1) != 1:
            raise ValueError("SCML alpha curves cannot be stored in ANIM v4")
        spin = int(key.get("spin", 1))
        if spin not in (-1, 0, 1):
            raise ValueError("spin must be -1, 0 or 1")
        sprite = None
        if tag == "object":
            sprite = sprites[_id(obj, "folder"), _id(obj, "file")]
        px, py = sprite[-2:] if sprite else (0, 0)
        pose = [_float(obj, k, v) for k, v in (("x", 0), ("y", 0), ("angle", 0),
                ("scale_x", 1), ("scale_y", 1), ("pivot_x", px), ("pivot_y", py))]
        poses.append((pose, sprite, spin, key.get("curve_type") == "instant"))
    lookup = {key: i for i, key in enumerate(keys)}

    def sample(key_id, time):
        i = lookup[key_id]
        pose, sprite, spin, instant = poses[i]
        j = (i+1) % len(poses)
        first, last = times[i], times[j] + (length if not j else 0)
        if time < first or (j and time > last):
            raise ValueError(f"mainline key does not match timeline {_named(node)} at {time}ms")
        if instant or i == j or (not j and not loop) or first == last:
            return pose, sprite
        alpha = (time-first) / (last-first)
        target = poses[j][0]
        values = [x + alpha*(y-x) for x, y in zip(pose, target)]
        delta = target[2]-pose[2]
        if spin * delta < 0:
            delta += 360 * spin
        values[2] = pose[2] + (alpha*delta if spin else 0)
        return values, sprite

    return kind, _named(node), sample


def _compose(parent, pose):
    """Spriter 骨骼继承父级缩放，镜像下子级的角度方向反转。"""
    if parent is None:
        return pose
    x, y, angle, sx, sy, px, py = pose
    ox, oy, rot, ax, ay = parent[:5]
    co, si = math.cos(math.radians(rot)), math.sin(math.radians(rot))
    return (ox + co*ax*x - si*ay*y, oy + si*ax*x + co*ay*y,
            rot + (-angle if ax*ay < 0 else angle), ax*sx, ay*sy, px, py)


def _frame(anim, main, tracks, time):
    _children(main, "object_ref", "bone_ref")
    bones = _index(main, "bone_ref")
    done, active = {}, set()

    def resolve(ref):
        kind, layer, sample = tracks[_id(ref, "timeline")]
        if (kind == "bone") != (ref.tag == "bone_ref"):
            raise ValueError("timeline kind differs from mainline reference")
        parent = bone(_id(ref, "parent")) if "parent" in ref.attrib else None
        local, sprite = sample(_id(ref, "key"), time)
        return _compose(parent, local), sprite, layer

    def bone(index):
        if index in active or len(active) > 128:
            raise ValueError("cyclic or excessively deep bone hierarchy")
        if index not in done:
            active.add(index)
            done[index] = resolve(bones[index])[0]
            active.remove(index)
        return done[index]

    for key in bones:
        bone(key)
    frame = ET.SubElement(anim, "frame")
    points = []
    refs = list(_index(main, "object_ref").values())
    refs.sort(key=lambda r: int(r.get("z_index", 0)), reverse=True)
    for z, ref in enumerate(refs):
        pose, sprite, layer = resolve(ref)
        x, y, angle, sx, sy, px, py = pose
        symbol, number, w, h, fx, fy = sprite
        # Spriter 的 Y 朝上。BILD 保存文件默认轴心，逐帧轴心差量折算到平移中。
        co, si = math.cos(math.radians(angle)), math.sin(math.radians(angle))
        a, b, c, d = co*sx, -si*sx, si*sy, co*sy
        tx = x + a*(fx-px)*w + c*(py-fy)*h
        ty = -y + b*(fx-px)*w + d*(py-fy)*h
        for u in (-fx*w, (1-fx)*w):
            for v in ((fy-1)*h, fy*h):
                points.append((a*u+c*v+tx, b*u+d*v+ty))
        ET.SubElement(frame, "element", name=symbol, layername=layer, frame=str(number), z_index=str(z),
                      m_a=str(a), m_b=str(b), m_c=str(c), m_d=str(d), m_tx=str(tx), m_ty=str(ty))
    xs, ys = zip(*(points or [(0, 0)]))
    frame.attrib.update(x=str((min(xs)+max(xs))/2), y=str((min(ys)+max(ys))/2),
                        w=str(max(xs)-min(xs)), h=str(max(ys)-min(ys)))


def read_scml(path: Path, fps: int = 30) -> dict:
    """仅从 SCML 所在目录树读取源图，返回可交给 pack_anim.compile_source 的字典。"""
    path = Path(path).resolve()
    if type(fps) is not int or not 1 <= fps <= 240:
        raise ValueError("SCML fps must be an integer in 1..240")
    if path.stat().st_size > 16*1024**2:
        raise ValueError("oversize SCML")
    data = path.read_bytes()
    if b"<!DOCTYPE" in data.upper() or b"\0" in data:
        raise ValueError("expected UTF-8 SCML without DOCTYPE")
    root = ET.fromstring(data.decode("utf-8-sig"))
    if root.tag != "spriter_data" or root.get("scml_version", "1.0") != "1.0":
        raise ValueError("expected Spriter SCML 1.0")
    _children(root, "folder", "entity")
    files = {}
    sprites = _build(root, path, files)
    anims = ET.Element("Anims")
    budget, frames = 250000, 0
    for entity in _index(root, "entity").values():
        _children(entity, "animation", "obj_info")
        for node in _index(entity, "animation").values():
            _children(node, "mainline", "timeline")
            if len(node.findall("mainline")) != 1:
                raise ValueError("expected one mainline")
            length = int(node.attrib["length"])
            loop = node.get("looping", "true")
            if length <= 0 or loop not in ("true", "false") or int(node.get("loop_to", 0)) != 0:
                raise ValueError("invalid length or unsupported looping mode")
            count = (length*fps+999)//1000
            frames += count
            if frames > 100000:
                raise ValueError("SCML exceeds 100000 sampled frames")
            tracks = {i: _timeline(t, sprites, length, loop == "true")
                      for i, t in _index(node, "timeline").items()}
            main = node.find("mainline")
            _children(main, "key")
            keys, times = _keys(main, length)
            if times[0]:
                raise ValueError("mainline must start at time zero")
            keys = list(keys.values())
            anim = ET.SubElement(anims, "anim", root=_named(entity), name=_named(node), framerate=str(fps))
            for i in range(count):
                t = 1000*i / fps
                index = bisect_right(times, t)-1
                key = keys[index]
                budget -= len(key)
                if budget < 0:
                    raise ValueError("SCML exceeds 250000 sampled objects and bones")
                _frame(anim, key, tracks, times[index] if key.get("curve_type") == "instant" else t)
    if len(anims):
        files["animation.xml"] = ET.tostring(anims, encoding="utf-8")
    return files


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("input", type=Path)
    p.add_argument("-o", "--out", type=Path, required=True)
    p.add_argument("--fps", type=int, default=30)
    args = p.parse_args()
    files = read_scml(args.input, args.fps)
    publish_files({args.out: zip_bytes(files)})
    print(f"wrote source {args.out}")


if __name__ == "__main__":
    cli(main)
