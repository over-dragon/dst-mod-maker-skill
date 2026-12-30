"""Regression tests for CLI output, source selection, logs and animation input."""
import json
import os
from pathlib import Path
import struct
import subprocess
import sys
import tempfile
import unittest
import zipfile

import unpack_anim

SCRIPTS = Path(__file__).resolve().parent
EMPTY_ANIM = struct.pack("<4s6I", b"ANIM", 4, 0, 0, 0, 0, 0)


def cli(tool, *args, code=0):
    run = subprocess.run([sys.executable, "-B", str(SCRIPTS / (tool + ".py")), *map(str, args)],
                         capture_output=True, encoding="utf-8", timeout=20,
                         env=dict(os.environ, PYTHONIOENCODING="gbk", DST_GAME_ROOT="", DST_SCRIPTS_DIR=""))
    if run.returncode != code or "Traceback (most recent call last)" in run.stderr:
        raise AssertionError((run.returncode, run.stdout, run.stderr))
    return run.stdout, run.stderr


class CliTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name) / "测试_🌲"
        self.root.mkdir()

    def test_source_version_and_redirected_utf8(self):
        bundle = self.root / "data/databundles/scripts.zip"
        bundle.parent.mkdir(parents=True)
        (self.root / "version.txt").write_text("123", encoding="utf-8")
        with zipfile.ZipFile(bundle, "w") as z:
            for name in ("modutil", "mods", "entityscript"):
                z.writestr("scripts/" + name + ".lua", "")
            z.writestr("scripts/easing.lua", b"-- Copyright \xa9\n")
        args = ["--game-root", self.root, "--json"]
        report = json.loads(cli("locate_scripts", *args)[0])
        self.assertEqual(report["source_version"], "123")
        self.assertEqual(report["source_kind"], "installed_zip")
        self.assertEqual(Path(report["scripts_zip"]), bundle)
        other = self.root / "other.zip"
        other.write_bytes(bundle.read_bytes())
        report = json.loads(cli("locate_scripts", *args, "--scripts-zip", other)[0])
        self.assertIsNone(report["source_version"])
        self.assertEqual(report["source_kind"], "explicit_zip")
        self.assertEqual(Path(report["scripts_zip"]), other)
        out, err = cli("grep_source", "Copyright", "--file", "easing.lua", "--game-root", self.root)
        self.assertIn("Copyright \ufffd", out)
        self.assertIn(self.root.name, err)

    def test_invalid_source(self):
        cli("locate_scripts", "--game-root", self.root, code=2)
        archive = self.root / "bad.zip"
        archive.write_bytes(b"bad")
        cli("locate_scripts", "--scripts-zip", archive, code=2)
        with zipfile.ZipFile(archive, "w") as z:
            z.writestr("scripts/mods.lua", "test")
        cli("grep_source", "test", "--scripts-zip", archive, code=2)
        cli("locate_scripts", "--scripts-zip", archive, code=2)

    def test_log_first_error_and_range(self):
        log = self.root / "server_log.txt"
        log.write_text("old\n[00:00]: Error loading mod: test!\nmodinfo.lua:1\n"
                       "[00:02]: LUA ERROR stack traceback:\n回调失败\nend\n", encoding="utf-8-sig")
        first = json.loads(cli("parse_log", log, "--json", "--after", 1, code=1)[0])["first_issue"]
        self.assertEqual((first["line"], first["kind"]), (2, "modinfo"))
        self.assertTrue(first["more_lines"])
        again = json.loads(cli("parse_log", log, "--start", 4, "--json", code=1)[0])["first_issue"]
        self.assertEqual(again["context"][1], {"line": 5, "text": "回调失败"})
        self.assertIsNone(json.loads(cli("parse_log", log, "--start", 6, "--json")[0])["first_issue"])
        cli("parse_log", log, "--start", 0, code=2)

    def test_unpack_safe_output(self):
        src = self.root / "source.zip"
        with zipfile.ZipFile(src, "w") as z:
            z.writestr("folder/anim.bin", EMPTY_ANIM)
        saved = src.read_bytes()
        cli("unpack_anim", src, "-o", src, code=1)
        self.assertEqual(src.read_bytes(), saved)
        dest = self.root / "result.json"
        cli("unpack_anim", src, "--summary", "-o", dest, code=2)
        self.assertFalse(dest.exists())
        cli("unpack_anim", src, "-o", dest)
        self.assertEqual(json.loads(dest.read_text(encoding="utf-8"))["anim"]["version"], 4)
        dest.write_bytes(b"keep")
        cli("unpack_anim", src, "-o", dest, code=1)
        self.assertEqual(dest.read_bytes(), b"keep")
        cli("unpack_anim", src, "-o", self.root / "missing/test.json", code=1)
        self.assertIn("frames=0", cli("unpack_anim", src, "--summary")[0])

    def test_hard_link_to_source(self):
        src = self.root / "anim.bin"
        src.write_bytes(EMPTY_ANIM)
        dst = self.root / "alias.json"
        try:
            os.link(src, dst)
        except OSError:
            self.skipTest("filesystem lacks hard links")
        cli("unpack_anim", src, "-o", dst, code=1)
        self.assertEqual(src.read_bytes(), EMPTY_ANIM)

    def test_malformed_animation(self):
        src = self.root / "broken.bin"
        for raw in (b"ANIM", b"BAD!", struct.pack("<4s6I", b"ANIM", 5, 0, 0, 0, 0, 0),
                    struct.pack("<4s6I", b"ANIM", 4, 0, 7, 0, 0, 0),
                    struct.pack("<4s6I", b"BILD", 6, 0, 0, 0, 0, 1)):
            src.write_bytes(raw)
            self.assertIn("ERROR", cli("unpack_anim", src, "--summary", code=1)[1])
        with self.assertRaises(ValueError):
            unpack_anim.parse_anim_bin(EMPTY_ANIM[:-4] + struct.pack("<I", 200))
        bundle = self.root / "mixed.zip"
        with zipfile.ZipFile(bundle, "w") as z:
            z.writestr("a/anim.bin", EMPTY_ANIM)
            z.writestr("b/build.bin", b"BILD")
        self.assertIn("multiple animation sources", cli("unpack_anim", bundle, code=1)[1])


if __name__ == "__main__":
    unittest.main(verbosity=2)
