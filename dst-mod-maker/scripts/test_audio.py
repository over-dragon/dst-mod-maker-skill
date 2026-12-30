"""Offline audio tests. Set DST_TEST_OFFICIAL=1 to also invoke FMOD Designer."""
import contextlib
import io
import json
import math
import os
from pathlib import Path
import struct
import tempfile
import unittest
from unittest.mock import patch
import wave
import xml.etree.ElementTree as ET

import pack_audio as audio


def pcm(data, width=2, channels=1):
    buf = io.BytesIO()
    with wave.open(buf, "wb") as f:
        f.setparams((channels, width, 22050, 0, "NONE", ""))
        f.writeframes(data)
    return buf.getvalue()


def tone(hz, frames):
    return pcm(b"".join(struct.pack("<h", int(10000 * math.sin(2 * math.pi * hz * i / 22050)))
                        for i in range(frames)))


def command(*args):
    out = io.StringIO()
    with contextlib.redirect_stdout(out):
        audio.main([*map(str, args), "--json"])
    return json.loads(out.getvalue())


class AudioTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name) / "测试 包"
        self.root.mkdir()
        self.a = self.root / "beep.wav"
        self.b = self.root / "bop.wav"
        self.a.write_bytes(tone(400, 2205))
        self.b.write_bytes(tone(600, 6615))
        self.src = self.root / "src"
        self.mod = self.root / "out"

    def project(self):
        return command("project", self.a, self.b, "--name", "tiny", "-o", self.src)

    def test_pcm(self):
        for width in (1, 2, 3, 4):
            low = b"\0" if width == 1 else b"\0" * (width - 1) + b"\x80"
            stats = audio.inspect_wav(pcm(low * 4, width, 2), "a")
            self.assertEqual((stats["bits"], stats["frames"], stats["peak"]), (8 * width, 2, 1))
        self.assertEqual(audio.inspect_wav(pcm(b"\x80", 1), "a")["peak"], 0)
        a, b = command("inspect", self.a, self.b)["waves"]
        self.assertEqual((a["rate_hz"], a["seconds"], b["seconds"]), (22050, .1, .3))
        self.assertAlmostEqual(b["peak"], 10000 / 32768, places=4)

    def test_reject_invalid_audio(self):
        data = self.a.read_bytes()
        for bad in (data[:21], data[:-1], data[:20] + b"\x03" + data[21:], pcm(b""), pcm(b"X")):
            with self.assertRaises(ValueError):
                audio.inspect_wav(bad, "bad")
        for reader in (audio.inspect_fev, audio.inspect_fsb):
            with self.assertRaises(ValueError):
                reader(data)

    def test_explicit_pcm16_conversion(self):
        for raw in (b"\x00\x80\xff", struct.pack("<iii", -(2**31), 0, 2**31 - 1)):
            width = len(raw) // 3
            path = self.root / f"width{width}.wav"
            data = pcm(raw, width)
            path.write_bytes(data)
            dest = self.src / str(width)
            args = ("project", self.a, path, "--name", "tiny", "-o", dest)
            with self.assertRaisesRegex(ValueError, "pcm16"):
                command(*args)
            self.assertTrue(command(*args, "--pcm16")["pcm16"])
            copy = (dest / path.name).read_bytes()
            self.assertEqual(audio.inspect_wav(copy, path)["bits"], 16)
            self.assertEqual(struct.unpack("<hhh", copy[44:]), (-32768, 0, 32512 if width == 1 else 32767))
            self.assertEqual(path.read_bytes(), data)

    def test_make_self_contained_project_without_tools(self):
        with patch.object(audio, "find_tools", side_effect=AssertionError):
            result = self.project()
        self.assertEqual(result["events"], ["tiny/sfx/beep", "tiny/sfx/bop"])
        self.assertEqual((self.src / "beep.wav").read_bytes(), self.a.read_bytes())
        path = self.src / "tiny.fdp"
        root, files, _ = audio.read_project(path, None)
        self.assertEqual(audio.manifest(root, files)[2], result["events"])
        self.assertEqual(root.findall("sounddef")[1].findtext("waveform/soundbankname"), "tiny")
        with self.assertRaises(FileExistsError):
            self.project()
        with self.assertRaises(FileExistsError):
            command("project", self.a, "--name", "same", "-o", self.root)
        self.assertFalse((self.root / "same.fdp").exists())

    def test_reject_bad_identifiers_and_duplicates(self):
        for args in (("../out", self.a), ("nul", self.a), ("test", self.a, self.a)):
            with self.assertRaises(ValueError):
                command("project", *args[1:], "--name", args[0], "-o", self.src)
        self.assertFalse(self.src.exists())

    def test_existing_requires_trust_and_safe_sources(self):
        self.project()
        path = self.src / "tiny.fdp"
        original = path.read_text("utf-8")
        with patch.object(audio, "find_tools", side_effect=AssertionError):
            with self.assertRaisesRegex(ValueError, "trust-project"):
                command("build", path, "-o", self.mod)
            for invalid in (original.replace("beep.wav", "../beep.wav"),
                            original.replace("beep.wav", r"C:\other.wav"),
                            original.replace("beep.wav", r"..\other.wav"),
                            original.replace("</project>", "<prebuildcommand>foo</prebuildcommand></project>"),
                            original.replace("<event>", "<simpleevent>").replace("</event>", "</simpleevent>"),
                            "<!DOCTYPE project>" + original):
                path.write_text(invalid, encoding="utf-8")
                with self.assertRaises(ValueError):
                    command("build", path, "--trust-project", "-o", self.mod)
        self.assertFalse(self.mod.exists())

    def test_no_publish_on_missing_tool_or_false_success(self):
        args = ("build", self.a, "--name", "tiny", "-o", self.mod)
        with patch.object(audio, "find_tools", return_value={"designer": None}):
            with self.assertRaisesRegex(ValueError, "missing"):
                command(*args)
        with patch.object(audio, "find_tools", return_value={"designer": "mock"}):
            with patch.object(audio, "run_tool", return_value="SUCCESS: tiny.fev") as invoke:
                with self.assertRaisesRegex(ValueError, "incomplete"):
                    command(*args)
                argv, cwd = invoke.call_args[0]
                self.assertEqual(argv[1:4], ["-pc", "-k", "-K"])
                self.assertFalse(cwd.exists())
        self.assertFalse(self.mod.exists())

    @unittest.skipUnless(os.environ.get("DST_TEST_OFFICIAL") == "1", "requires FMOD Designer 4")
    def test_real_designer_wavs_and_trusted_project(self):
        result = command("build", self.a, self.b, "--name", "tiny", "-o", self.mod)
        self.assertEqual(result["events"], self.project()["events"])
        self.assertIn('Asset("SOUNDPACKAGE", "sound/tiny.fev"),', result["lua"])
        self.assertIn('Asset("FILE", "sound/tiny.fsb"),', result["lua"])
        self.assertIn('inst.SoundEmitter:PlaySound("tiny/sfx/bop")', result["lua"])
        fev, fsb = [Path(p).read_bytes() for p in result["outputs"]]
        self.assertEqual(audio.inspect_fev(fev)["project"], "tiny")
        self.assertCountEqual(audio.inspect_fsb(fsb)["names"], ["beep", "bop"])
        for reader, data in ((audio.inspect_fev, fev), (audio.inspect_fsb, fsb)):
            with self.assertRaises(ValueError):
                reader(data[:-1])
        fdp = self.src / "tiny.fdp"
        root = ET.parse(fdp)
        root.find("eventgroup/name").text = "impact"
        root.write(fdp, encoding="utf-8")
        before = fdp.read_bytes()
        other = command("build", fdp, "--trust-project", "--wav-root", self.root, "-o", self.root / "second")
        self.assertEqual(other["events"], ["tiny/impact/beep", "tiny/impact/bop"])
        self.assertEqual(fdp.read_bytes(), before)
        with self.assertRaises(FileExistsError):
            command("build", self.a, "--name", "tiny", "-o", self.mod)
        self.assertEqual((self.mod / "sound/tiny.fev").read_bytes(), fev)
        self.assertEqual((self.mod / "sound/tiny.fsb").read_bytes(), fsb)


if __name__ == "__main__":
    unittest.main()
