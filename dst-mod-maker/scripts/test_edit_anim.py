"""Synthetic ANIM/BILD/KTEX tests; no external assets or game installation."""
import json
import math
import struct
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

from anim_codec import decode_anim, encode_anim, strhash
from asset_io import read_zip, zip_bytes
from build_codec import decode_build, encode_build
from edit_anim import edit


def clip(name="idle", bank="dots"):
    front = dict(symbol="dot", layer="front", number=1, a=1, b=0, c=0, d=1, tx=0, ty=0, zIndex=-5)
    back = dict(front, symbol="tile", layer="back", number=0, tx=10, zIndex=0)
    frame = dict(x=5, y=0, w=14, h=2, elements=[front, back])
    return dict(name=name, bank=bank, facing=255, fps=30,
                frames=[dict(frame, event_names=["step"]), frame])


def tex(color=1, width=4):
    return struct.pack("<4sI3HI", b"KTEX", 4*16 + 512 + 8192, width, 2, width*4, 8*width) + \
        bytes([color]) * (8 * width)


def fixture():
    rect = dict(number=0, duration=2, x=0, y=0, w=4, h=2, start=0, count=6)
    points = [(-2, -1, 0, 0, 1, 0), (2, -1, 0, 1, 1, 0), (-2, 1, 0, 0, 0, 0),
              (2, -1, 0, 1, 1, 0), (2, 1, 0, 1, 0, 0), (-2, 1, 0, 0, 0, 0)]
    build = dict(build="two", symbols=[dict(name=name, frames=[rect]) for name in ("dot", "tile")],
                 vertices=points, atlas_pages=["atlas-0.tex"])
    return {"anim.bin": encode_anim(dict(animations=[clip()])), "build.bin": encode_build(build),
            "atlas-0.tex": tex(), "note.txt": b"keep"}


class TestCodec(unittest.TestCase):
    def test_hash_and_roundtrip(self):
        self.assertEqual(strhash("Flower1"), 4129981014)
        data = fixture()["anim.bin"]
        self.assertEqual(encode_anim(decode_anim(data)), data)
        for bad in (data[:-1], data+b"x", data.replace(b"ANIM", b"BAD!"), data[:-1]+b"Q"):
            with self.assertRaises(ValueError):
                decode_anim(bad)

    def test_opaque_hashes_and_events(self):
        a = clip()
        a.update(bank=None, bank_hash=111)
        a["frames"][0].update(events=[222, 333], event_names=[None, "step"])
        anim = decode_anim(encode_anim(dict(animations=[a])))
        self.assertEqual(anim["animations"][0]["bank_hash"], 111)
        self.assertEqual(anim["animations"][0]["frames"][0]["events"], [222, strhash("step")])

    def test_reject_bad_animation(self):
        for kw in (dict(fps=0), dict(facing=256), dict(frames=[]), dict(fps=math.nan)):
            with self.assertRaises(ValueError):
                encode_anim(dict(animations=[dict(clip(), **kw)]))


class TestEditor(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.base = Path(folder.name)
        self.src = self.base/"dots.zip"
        self.out = self.base/"out.zip"
        self.files = fixture()
        self.src.write_bytes(zip_bytes(self.files))

    def apply(self, plan):
        edit(self.src, plan, self.base, out=self.out)
        self.assertEqual(read_zip(self.src), self.files)
        result = read_zip(self.out)
        self.assertEqual(result["note.txt"], b"keep")
        return result, decode_anim(result["anim.bin"])["animations"]

    def test_rename_and_reorder(self):
        plan = {"rename": {"banks": {"dots": "marbles"}, "layers": {"front": "lead"},
                           "symbols": {"dot": "ball"}, "build": "renamed"},
                "operations": [dict(op="rename", name="idle", new_name="spin"),
                               dict(op="order", name="spin", layer="lead", position={"after": "back"})]}
        result, clips = self.apply(plan)
        a = clips[0]
        self.assertEqual((a["bank"], a["name"]), ("marbles", "spin"))
        first, second = a["frames"][0]["elements"]
        self.assertEqual((first["layer"], second["symbol"], second["layer"]), ("back", "ball", "lead"))
        self.assertEqual((first["zIndex"], second["zIndex"]), (-5, 0))
        b = decode_build(result["build.bin"])
        self.assertEqual(b["build"], "renamed")
        self.assertEqual({s["name"] for s in b["symbols"]}, {"ball", "tile"})
        self.assertEqual(b["vertices"], decode_build(self.files["build.bin"])["vertices"])
        self.assertEqual(result["atlas-0.tex"], tex())

    def test_bounds_and_replace(self):
        result, clips = self.apply({"operations": [
            dict(op="transform", name="idle", frames=[0, 1], symbol="dot", rotate=90, scale=2, translate=[3, 1]),
            dict(op="replace", name="idle", frames=[1, 2], layer="back", to="dot", to_number=1)]})
        self.assertEqual(result["build.bin"], self.files["build.bin"])
        first, last = clips[0]["frames"]
        self.assertEqual(tuple(first[k] for k in ("x", "y", "w", "h")), (6.5, 1, 11, 8))
        self.assertAlmostEqual(first["elements"][0]["b"], 2)
        self.assertEqual(last["elements"][1]["symbol"], "dot")
        self.assertEqual(last["elements"][1]["number"], 1)
        self.assertEqual(last["elements"][0]["tx"], 0)

    def test_edit_timeline(self):
        more = self.base/"more.zip"
        more.write_bytes(zip_bytes({"anim.bin": encode_anim(dict(animations=[clip("wave")]))}))
        _, clips = self.apply({"merge": [more.name], "operations": [
            dict(op="duplicate", name="idle", new_name="alt"),
            dict(op="copy", name="alt", frames=[0, 1], at=0, times=2),
            dict(op="delete", name="alt", frames=[2, 3]),
            dict(op="insert", name="alt", source="wave", frames=[0, 2]),
            dict(op="slice", name="alt", frames=[0, 4]),
            dict(op="timing", name="alt", seconds=.5)], "keep": ["alt"]})
        self.assertEqual(len(clips), 1)
        self.assertEqual(clips[0]["fps"], 8)
        self.assertEqual([len(f["events"]) for f in clips[0]["frames"]], [1, 1, 0, 1])

    def test_failure_is_atomic(self):
        (self.base/"wrong.tex").write_bytes(tex(width=2))
        for plan in [
            {"operations": [dict(op="replace", name="idle", layer="back", to="dot", to_number=2)]},
            {"operations": [dict(op="delete", name="idle", frames=[0, 2])]},
            {"operations": [dict(op="copy", name="idle", frames=[0, 1], at=4)]},
            {"operations": [dict(op="transform", name="idle", layer="mistake", rotate=45)]},
            {"operations": [dict(op="timing", name="idle", fps=24, typo=0)]},
            {"merge": [self.src.name]}, {"rename": {"symbols": {"dot": "tile"}}},
            {"replace_pages": {"atlas-0.tex": "wrong.tex"}}]:
            with self.subTest(plan=plan), self.assertRaises(ValueError):
                edit(self.src, plan, self.base, out=self.out)
            self.assertFalse(self.out.exists())
        with self.assertRaises(FileExistsError):
            edit(self.src, {}, self.base, out=self.src)
        self.assertEqual(read_zip(self.src), self.files)

    def test_replace_and_split(self):
        (self.base/"ok.tex").write_bytes(tex(4))
        outputs = edit(self.src, {"replace_pages": {"atlas-0.tex": "ok.tex"},
                                  "operations": [dict(op="duplicate", name="idle", new_name="alt")]},
                       self.base, split=self.base/"split")
        self.assertEqual(len(outputs), 3)
        shared = read_zip(outputs[0])
        self.assertNotIn("anim.bin", shared)
        self.assertEqual(shared["atlas-0.tex"], tex(4))
        self.assertEqual(shared["build.bin"], self.files["build.bin"])
        for i, name in enumerate(("idle", "alt"), 1):
            self.assertEqual(decode_anim(read_zip(outputs[i])["anim.bin"])["animations"][0]["name"], name)

    def test_cli_and_build_only(self):
        source = self.base/"build.zip"
        source.write_bytes(zip_bytes({k:v for k, v in self.files.items() if k != "anim.bin"}))
        plan = self.base/"plan.json"
        plan.write_text(json.dumps({"rename": {"build": "three"}}), encoding="utf-8-sig")
        args = [sys.executable, "-B", str(Path(__file__).with_name("edit_anim.py")),
                str(source), "--plan", str(plan), "-o", str(self.out)]
        subprocess.run(args, check=True, capture_output=True)
        self.assertEqual(decode_build(read_zip(self.out)["build.bin"])["build"], "three")
        self.assertNotEqual(subprocess.run(args, capture_output=True).returncode, 0)


if __name__ == "__main__":
    unittest.main()
