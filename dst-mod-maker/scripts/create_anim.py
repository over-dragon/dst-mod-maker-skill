#!/usr/bin/env python3
"""Bake a 2D rig JSON to an editable Klei XML + PNG ZIP. See animation_creation.md."""
import argparse
import io
import json
import math
import re
import xml.etree.ElementTree as ET
from pathlib import Path

from asset_io import cli, publish_files, zip_bytes
from texture_codec import pillow

EASE = {"linear": lambda t: t, "hold": lambda t: 0, "in": lambda t: t*t,
        "out": lambda t: t*(2-t), "smooth": lambda t: t*t*(3-2*t)}
INITIAL = {"x": 0., "y": 0., "angle": 0., "scale": 1.}


def _keys(obj, allowed):
    extra = set(obj) - set(allowed)
    if extra:
        raise ValueError(f"unknown fields: {sorted(extra)}")


def _name(name):
    if not isinstance(name, str) or not re.fullmatch(r"[A-Za-z0-9_-]+", name):
        raise ValueError(f"expected ASCII identifier, got {name!r}")
    return name


def _num(value):
    if type(value) not in (float, int) or not math.isfinite(value) or abs(value) > 1e6:
        raise ValueError(f"bad numeric value: {value!r}")
    return value


def _frame(i, count):
    if type(i) != int or not 0 <= i < count:
        raise ValueError(f"frame {i} not within 0..{count-1}")
    return i


def track(keys, base, count):
    """Interpolate only keys that explicitly set each channel. Angles are unwrapped."""
    curves = {k: [] for k in base}
    last = -1
    for key in keys:
        _keys(key, [*base, "frame", "ease"])
        f = _frame(key["frame"], count)
        ease = key.get("ease", "linear")
        if f <= last or ease not in EASE or not set(key).intersection(base):
            raise ValueError(f"unsorted, empty or invalid keyframe: {key}")
        last = f
        for k in curves:
            if k in key:
                curves[k].append((f, _num(key[k]), EASE[ease]))
    result = [dict(base) for _ in range(count)]
    for channel, curve in curves.items():
        if not curve:
            continue
        if curve[0][0] > 0:
            curve.insert(0, (0, base[channel], EASE["linear"]))
        curve.append((count, curve[-1][1], None))
        for (start, a, ease), (end, b, _) in zip(curve, curve[1:]):
            for i in range(start, end):
                result[i][channel] = a + (b-a)*ease((i-start)/(end-start))
    return result


def _child(parent, local):
    px, py, angle, scale = parent
    x, y = local["x"]*scale, local["y"]*scale
    c, s = math.cos(angle), math.sin(angle)
    combined = scale * local["scale"]
    if not 1e-5 < combined < 1e4:
        raise ValueError("bone scale must be positive and within range")
    return px+c*x-s*y, py+s*x+c*y, angle+math.radians(local["angle"]), combined


def _solve(root, target, first, second, bend):
    """Two-link analytic IK. Clamp out-of-reach targets to the nearest valid radius."""
    x, y = target["x"]-root[0], target["y"]-root[1]
    cosine = (x*x+y*y-first*first-second*second)/(2*first*second)
    delta = bend*math.acos(max(-1., min(1., cosine)))
    angle = math.atan2(y, x) - math.atan2(second*math.sin(delta), first+second*math.cos(delta))
    return angle, delta


def poses(bones, clip):
    count = clip["frames"]
    if type(count) != int or not 1 <= count <= 3600:
        raise ValueError("frames must be in 1..3600")
    tracks = clip.get("tracks", {})
    _keys(tracks, bones)
    curves = {}
    for name, bone in bones.items():
        _keys(bone, [*INITIAL, "parent", "length"])
        base = {k: _num(bone.get(k, val)) for k, val in INITIAL.items()}
        curves[name] = track(tracks.get(name, []), base, count)
    chains, ends = {}, set()
    for chain in clip.get("ik", []):
        _keys(chain, ["upper", "lower", "bend", "target"])
        a, b = chain["upper"], chain["lower"]
        bend = chain.get("bend", 1)
        if (a not in bones or b not in bones or bones[b].get("parent") != a or
                {a, b}.intersection(set(chains) | ends) or bend not in (1, -1)):
            raise ValueError("IK needs distinct parent-child pairs and bend 1 or -1")
        first, second = _num(bones[a]["length"]), _num(bones[b]["length"])
        keys = chain["target"]
        if min(first, second) <= 0 or not keys or not {"x", "y"}.issubset(keys[0]):
            raise ValueError("IK needs positive lengths and a target starting with x and y")
        if any(k in ("angle", "x", "y") for key in tracks.get(b, []) for k in key) or any(
                "angle" in key for key in tracks.get(a, [])):
            raise ValueError("IK owns both angles and the lower joint position")
        if bones[b].get("x", first) != first or bones[b].get("y", 0):
            raise ValueError("lower bone must start at the end of upper bone")
        chains[a] = (b, first, second, bend, track(keys, {"x": 0., "y": 0.}, count))
        ends.add(b)
    for i in range(count):
        world = {}
        for name, bone in bones.items():
            parent = bone.get("parent")
            if parent is not None and parent not in world:
                raise ValueError(f"parent {parent!r} must precede {name!r}")
            if name in ends:
                continue
            pose = _child(world.get(parent, (0, 0, 0, 1)), curves[name][i])
            if name in chains:
                child, a, b, bend, targets = chains[name]
                local = curves[child][i]
                if local["scale"] <= 0:
                    raise ValueError("invalid IK scale")
                theta, delta = _solve(pose, targets[i], a*pose[3], b*pose[3]*local["scale"], bend)
                pose = pose[0], pose[1], theta, pose[3]
                world[child] = _child(pose, dict(local, x=a, y=0, angle=math.degrees(delta)))
            world[name] = pose
        yield world


def _sprite(folder, item):
    Image = pillow()
    if ("png" in item) == ("solid" in item):
        raise ValueError("supply exactly one of png or solid")
    if "solid" in item:
        w, h, color = item["solid"]
        if not (type(w) == type(h) == int and 0 < w <= 2048 and 0 < h <= 2048):
            raise ValueError("invalid solid size")
        return Image.new("RGBA", (w, h), color)
    path = (folder / item["png"]).resolve()
    if not path.is_relative_to(folder):
        raise ValueError("rig PNG must be inside the project directory")
    with Image.open(path, formats=["PNG"]) as src:
        if max(src.size) > 2048 or src.is_animated:
            raise ValueError(f"invalid sprite size or APNG: {path}")
        return src.convert("RGBA")


def _attrs(**values):
    return {k: format(v, ".9g") if isinstance(v, float) else str(v) for k, v in values.items()}


def read_rig(path):
    spec = json.loads(path.read_text(encoding="utf-8-sig"))
    _keys(spec, ["build", "bank", "bones", "sprites", "clips", "fps"])
    build = ET.Element("Build", name=_name(spec["build"]))
    anims, files, sprites, bones = ET.Element("Anims"), {}, [], {}
    for bone in spec["bones"]:
        name = _name(bone.pop("name"))
        if name in bones:
            raise ValueError(f"duplicate bone {name}")
        bones[name] = bone
    if not (0 < len(bones) <= 256 and 0 < len(spec["sprites"]) <= 256 and spec["clips"]):
        raise ValueError("expected 1..256 bones, 1..256 sprites and at least one clip")
    pixels = 0
    for index, sprite in enumerate(spec["sprites"]):
        _keys(sprite, ["name", "bone", "layer", "png", "solid", "pivot", *INITIAL])
        name = _name(sprite["name"])
        stem = f"part_{index}"
        if any(s[0].lower() == name.lower() for s in sprites) or sprite["bone"] not in bones:
            raise ValueError(f"duplicate sprite or unknown bone: {name}")
        image = _sprite(path.resolve().parent, sprite)
        w, h = image.size
        pixels += w*h
        if pixels > 32_000_000:
            raise ValueError("sprite pixel budget exceeded")
        buf = io.BytesIO()
        image.save(buf, "PNG")
        files[stem + ".png"] = buf.getvalue()
        px, py = map(_num, sprite.get("pivot", [w/2, h/2]))
        symbol = ET.SubElement(build, "Symbol", name=name)
        ET.SubElement(symbol, "Frame", _attrs(framenum=0, duration=1, image=stem,
                                              x=w/2-px, y=h/2-py, w=w, h=h))
        local = {k: _num(sprite.get(k, val)) for k, val in INITIAL.items()}
        sprites.append((name, sprite["bone"], _name(sprite.get("layer", name)), local,
                        [(x-px, y-py) for x in (0, w) for y in (0, h)]))
    budget = 0
    for clip in spec["clips"]:
        _keys(clip, ["name", "fps", "frames", "tracks", "events", "ik"])
        fps = clip.get("fps", spec.get("fps", 30))
        budget += clip["frames"] * len(sprites)
        if type(fps) != int or not 1 <= fps <= 240 or budget > 200000:
            raise ValueError("fps must be 1..240, max 200000 sprite frames per project")
        node = ET.SubElement(anims, "anim", name=_name(clip["name"]),
                             root=_name(spec["bank"]), framerate=str(fps))
        events = {}
        for event in clip.get("events", []):
            _keys(event, ["frame", "name"])
            events.setdefault(_frame(event["frame"], clip["frames"]), []).append(_name(event["name"]))
        for i, world in enumerate(poses(bones, clip)):
            frame = ET.SubElement(node, "frame")
            for event in events.get(i, []):
                ET.SubElement(frame, "event", name=event)
            points = []
            for z, (name, bone, layer, local, corners) in enumerate(sprites):
                x, y, angle, scale = _child(world[bone], local)
                a, b = scale*math.cos(angle), scale*math.sin(angle)
                points.extend((x+a*u-b*v, y+b*u+a*v) for u, v in corners)
                ET.SubElement(frame, "element", _attrs(name=name, frame=0, layername=layer,
                              z_index=z, m_a=a, m_b=b, m_c=-b, m_d=a, m_tx=x, m_ty=y))
            xs, ys = zip(*points)
            frame.attrib.update(_attrs(x=(min(xs)+max(xs))/2, y=(min(ys)+max(ys))/2,
                                       w=max(xs)-min(xs), h=max(ys)-min(ys)))
    files.update({"build.xml": ET.tostring(build), "animation.xml": ET.tostring(anims)})
    return files


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("rig", type=Path)
    parser.add_argument("-o", "--output", type=Path, required=True)
    args = parser.parse_args()
    publish_files({args.output: zip_bytes(read_rig(args.rig))})
    print(f"source ZIP: {args.output}")


if __name__ == "__main__":
    cli(main)
