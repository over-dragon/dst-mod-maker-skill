#!/usr/bin/env python3
"""Export an ANIM v4 runtime ZIP or anim.bin as a DST Mod Tool Bank JSON."""
import argparse
import json
import sys
from pathlib import Path

from anim_codec import decode_anim
from asset_io import cli, publish_files, read_zip

# Match the suffixes recognized by the Klei animation compiler.
FACING = dict(right=1, up=2, left=4, down=8, side=5, upright=16, upleft=32,
              downright=64, downleft=128, upside=48, downside=192, **{"45s": 240, "90s": 15})
SUFFIX = {value: "_" + key for key, value in FACING.items()}
SUFFIX[255] = ""


def bank_json(raw):
    """The editor uses frame indices and ordinal z values, not engine depth."""
    anim = decode_anim(raw, allow_aliases=True)
    groups, used = {}, set()
    for clip in anim["animations"]:
        bank, face = clip["bank"], clip["facing"]
        if not bank or face not in SUFFIX:
            raise ValueError(f"unknown bank or unsupported facing {face} in {clip['name']}")
        name = clip["name"] + SUFFIX[face]
        if (bank, name) in used:
            raise ValueError(f"ambiguous direction in {bank}/{name}")
        used.add((bank, name))
        frames = []
        for index, frame in enumerate(clip["frames"]):
            elements = []
            for z, el in enumerate(frame["elements"]):
                if not el["symbol"] or el["layer"] is None:
                    raise ValueError(f"unknown symbol or layer at {bank}/{name} frame {index}")
                elements.append(dict(symbol=el["symbol"], frameNum=el["number"],
                                     layerName=el["layer"], zIndex=float(z),
                                     **{k: el[k] for k in ("a", "b", "c", "d", "tx", "ty")}))
            frames.append(dict(idx=index, x=frame["x"], y=frame["y"], width=frame["w"],
                               height=frame["h"], elements=elements))
        groups.setdefault(bank, []).append(dict(name=name, frameRate=clip["fps"], frames=frames))
    banks = [dict(name=key, animations=clips) for key, clips in groups.items()]
    if anim["declared"]["events"]:
        print("WARNING: Bank JSON omits frame events. Keep the original rig and runtime ZIP.", file=sys.stderr)
    return json.dumps(dict(type="Anim", version=4, banks=banks), ensure_ascii=False,
                      allow_nan=False, separators=(",", ":")).encode("utf-8") + b"\n"


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("source", type=Path)
    parser.add_argument("-o", "--output", type=Path, required=True)
    args = parser.parse_args()
    if args.output.suffix.lower() != ".json":
        parser.error("expected a .json output")
    if args.source.suffix.lower() == ".zip":
        raw = read_zip(args.source).get("anim.bin")
        if not raw:
            parser.error("no anim.bin in ZIP root; supply a compiled animation ZIP")
    else:
        raw = args.source.read_bytes()
    publish_files({args.output: bank_json(raw)})
    print(f"Bank JSON: {args.output} (load the matching Build for textures)")


if __name__ == "__main__":
    cli(main)
