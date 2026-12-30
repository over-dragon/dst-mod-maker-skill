"""Bank-only editor JSON and the bundled compiled example, using original geometric fixtures."""
from contextlib import redirect_stderr
import io
import json
from pathlib import Path
import struct
import subprocess
import sys
import tempfile
import unittest

from anim_codec import encode_anim, decode_anim
from asset_io import read_zip
from build_codec import decode_build, unresolved_refs
from export_bank import bank_json
from test_edit_anim import clip
from texture_codec import inspect_tex

ROOT = Path(__file__).resolve().parents[1]
DEMO = ROOT / "assets/templates/animation"


class BankExportTests(unittest.TestCase):
    def test_bank_groups_directions_and_event_warning(self):
        clips = [clip(), clip(), clip(bank="other")]
        clips[1]["facing"] = 8
        stream = io.StringIO()
        with redirect_stderr(stream):
            editor = json.loads(bank_json(encode_anim({"animations": clips})))
        self.assertIn("omits frame events", stream.getvalue())
        self.assertEqual(editor["type"], "Anim")
        self.assertEqual(editor["version"], 4)
        a, b = editor["banks"]
        self.assertEqual((a["name"], b["name"]), ("dots", "other"))
        self.assertEqual([c["name"] for c in a["animations"]], ["idle", "idle_down"])
        first, second = a["animations"][0]["frames"]
        self.assertEqual([first["idx"], second["idx"]], [0, 1])
        self.assertEqual((first["width"], first["height"]), (14, 2))
        parts = first["elements"]
        self.assertEqual([e["zIndex"] for e in parts], [0., 1.])
        self.assertEqual(parts[0]["frameNum"], 1)
        self.assertEqual(parts[0]["layerName"], "front")
        self.assertEqual(set(parts[0]), {"symbol", "frameNum", "layerName", "zIndex",
                                         "a", "b", "c", "d", "tx", "ty"})

    def test_editor_case_aliases_are_read_only(self):
        raw = encode_anim({"animations": [clip()]})
        info = decode_anim(raw)
        names = info["hash_names"]
        offset = len(raw) - 4 - sum(8 + len(s.encode()) for s in names.values())
        key = next(int(k) for k, value in names.items() if value == "front")
        head = raw[:offset] + struct.pack("<I", len(names)+1) + struct.pack("<II", key, 5)
        tail = raw[offset+4:]
        alias = head + b"FRONT" + tail
        with redirect_stderr(io.StringIO()):
            self.assertEqual(bank_json(alias), bank_json(raw))
        with self.assertRaises(ValueError):
            decode_anim(alias)
        for bad in (head+b"WRONG"+tail, alias+b"x", alias[:-1]):
            with self.assertRaises(ValueError):
                bank_json(bad)

    def test_unknown_and_ambiguous_directions(self):
        a = clip()
        a["facing"] = 3
        with self.assertRaises(ValueError):
            bank_json(encode_anim({"animations": [a]}))
        a["facing"] = 5
        with self.assertRaises(ValueError):
            bank_json(encode_anim({"animations": [a, clip("idle_side")]}))

    def test_ready_example_has_textures_and_event(self):
        files = read_zip(DEMO / "test_linkage.zip")
        build = decode_build(files["build.bin"])
        self.assertEqual(build["build"], "test_linkage")
        self.assertEqual(len(build["symbols"]), 5)
        self.assertEqual(len(build["atlas_pages"]), 1)
        for name in build["atlas_pages"]:
            inspect_tex(files[name])
        anim = decode_anim(files["anim.bin"])
        self.assertEqual(unresolved_refs(anim, build), [])
        self.assertEqual(anim["animations"][0]["frames"][12]["event_names"], ["contact"])
        with redirect_stderr(io.StringIO()):
            self.assertEqual(bank_json(files["anim.bin"]), (DEMO / "test_linkage.bank.json").read_bytes())
        bank = json.loads((DEMO / "test_linkage.bank.json").read_bytes())["banks"][0]
        track = bank["animations"][0]
        self.assertEqual((bank["name"], track["name"], track["frameRate"], len(track["frames"])),
                         ("test_linkage", "reach", 24., 25))

    def test_cli_and_existing_file_protection(self):
        with tempfile.TemporaryDirectory() as tmp:
            out = Path(tmp) / "sample.json"
            cmd = [sys.executable, "-B", str(ROOT / "scripts/export_bank.py"),
                   str(DEMO / "test_linkage.zip"), "-o", str(out)]
            result = subprocess.run(cmd, capture_output=True)
            self.assertEqual(result.returncode, 0, result.stderr)
            self.assertEqual(out.read_bytes(), (DEMO / "test_linkage.bank.json").read_bytes())
            out.write_bytes(b"original")
            self.assertNotEqual(subprocess.run(cmd, capture_output=True).returncode, 0)
            self.assertEqual(out.read_bytes(), b"original")
