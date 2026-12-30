"""Generated fixtures only. Set DST_TEST_OFFICIAL=1 to enable actual Klei/FMOD builds."""
import importlib.util
import io
import json
import math
import os
import subprocess
import sys
import tempfile
import unittest
import zipfile
from pathlib import Path

from asset_io import publish_files, read_zip
from build_codec import decode_build, unresolved_refs
from create_anim import read_rig, track
from locate_tools import find_tools, run_tool
from pack_anim import compile_source
from preview_anim import export, render, select
from symbol_image import Sprites, replace
from anim_codec import strhash, decode_anim
from test_audio import tone

ROOT = Path(__file__).resolve().parents[1]
RIG = ROOT / "assets/templates/animation/linkage.json"
OFFICIAL = os.environ.get("DST_TEST_OFFICIAL") == "1"


class ResourceTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.base = Path(tmp.name)

    def test_tools_override_and_child(self):
        with self.assertRaises(ValueError):
            find_tools(self.base)
        exe = self.base / "mod_tools/tools/bin/TextureConverter.exe"
        exe.parent.mkdir(parents=True)
        exe.touch()
        for explicit in [self.base, self.base / "mod_tools"]:
            tools = find_tools(explicit)
            self.assertEqual(tools["texture"], exe.resolve())
            self.assertIsNone(tools["designer"])
        script = "import os; print(os.environ['TEMP']);print(os.environ['PYTHONDONTWRITEBYTECODE'])"
        lines = run_tool([sys.executable, "-c", script], self.base).splitlines()
        self.assertEqual(Path(lines[0]).parent.resolve(), self.base.resolve())
        self.assertFalse(Path(lines[0]).exists())
        self.assertEqual(lines[1], "1")
        with self.assertRaisesRegex(ValueError, "0x00000005"):
            run_tool([sys.executable, "-c", "raise SystemExit(5)"], self.base)
        if os.name == "nt":
            code = "import ctypes;print(ctypes.windll.kernel32.GetErrorMode())"
            self.assertEqual(int(run_tool([sys.executable, "-c", code], self.base)) & 0x8003, 0x8003)

    def test_archive_paths_and_publish_rollback(self):
        for items in ({"x": b"", "X": b""}, {"../out": b""}, {"C:/temp/file": b""}):
            buf = io.BytesIO()
            with zipfile.ZipFile(buf, "w") as archive:
                for name, content in items.items():
                    archive.writestr(name, content)
            with self.assertRaises(ValueError):
                read_zip(buf)
        old, new = self.base / "old", self.base / "new"
        old.write_bytes(b"original")
        with self.assertRaises(FileExistsError):
            publish_files({new: b"a", old: b"b"})
        self.assertFalse(new.exists())
        with self.assertRaises(OSError):
            publish_files({new: b"a", old / "blocked": b"b"})
        self.assertFalse(new.exists())
        self.assertEqual(old.read_bytes(), b"original")

    def test_track_interpolation(self):
        keys = [{"frame": 0, "x": 2, "y": 1, "ease": "hold"},
                {"frame": 2, "x": 8, "ease": "in"}, {"frame": 4, "x": 12, "y": -2}]
        frames = track(keys, {"x": 0, "y": 0}, 5)
        self.assertEqual([f["x"] for f in frames], [2, 2, 8, 9, 12])
        self.assertEqual([f["y"] for f in frames], [1, 1, 1, 1, -2])
        with self.assertRaises(ValueError):
            track(keys[::-1], {"x": 0, "y": 0}, 5)

    @unittest.skipUnless(importlib.util.find_spec("PIL"), "requires Pillow")
    def test_rig_fk_ik_and_event(self):
        files = read_rig(RIG)
        encoded, used = compile_source(files)
        self.assertEqual(used, "builtin")
        self.assertEqual(encoded, compile_source(files)[0])
        packed = read_zip(io.BytesIO(encoded))
        clip = select(packed, "reach", "test_linkage", 255)
        self.assertEqual(clip["fps"], 24)
        self.assertEqual(len(clip["frames"]), 25)
        self.assertEqual(clip["frames"][12]["event_names"], ["contact"])
        for i, target in [(0, (42, -32)), (12, (90, 10)), (24, (42, -32))]:
            parts = {e["symbol"]: (e["tx"], e["ty"]) for e in clip["frames"][i]["elements"]}
            self.assertLess(math.dist(parts["tip"], target), 1e-4)
            self.assertAlmostEqual(math.dist(parts["hub"], parts["pin"]), 56, places=4)
            self.assertAlmostEqual(math.dist(parts["tip"], parts["pin"]), 42, places=4)
        b = decode_build(packed["build.bin"])
        self.assertEqual(unresolved_refs(decode_anim(packed["anim.bin"]), b), [])
        with self.assertRaises(ValueError):
            decode_build(packed["build.bin"][:-1])

    @unittest.skipUnless(importlib.util.find_spec("PIL"), "requires Pillow")
    def test_source_invalid(self):
        files = read_rig(RIG)
        for before, after in [(b'frame="0"', b'frame="9"'), (b'<element ', b'<invalid ')]:
            with self.assertRaises(ValueError):
                compile_source({**files, "animation.xml": files["animation.xml"].replace(before, after)})
        with self.assertRaises(ValueError):
            compile_source({**files, "build.xml": b'<Build name="x"><Symbols/></Build>'})
        spec = json.loads(RIG.read_bytes())
        spec["bones"][0]["parent"] = "end"
        path = self.base / "rig.json"
        path.write_text(json.dumps(spec), encoding="utf-8")
        with self.assertRaises(ValueError):
            read_rig(path)

    @unittest.skipUnless(importlib.util.find_spec("PIL"), "requires Pillow")
    def test_symbol_swap_and_preview(self):
        from PIL import Image
        files = read_zip(io.BytesIO(compile_source(read_rig(RIG))[0]))
        image = Image.new("RGBA", (14, 14), "#0000ff")
        new = replace(files, "tip", 0, image)
        for key in ("anim.bin", "atlas-0.tex"):
            self.assertEqual(new[key], files[key])
        sprites = Sprites(new)
        self.assertEqual(sprites.render(sprites.find(strhash("tip"), 0)).tobytes(), image.tobytes())
        with self.assertRaises(ValueError):
            replace(files, "unknown", 0, image)
        clip = select(new)
        frames = render(clip, [sprites])
        self.assertEqual(len({f.size for f in frames}), 1)
        self.assertNotEqual(frames[0].tobytes(), frames[12].tobytes())
        for name, expected in [("out.png", 1), ("out.gif", 25)]:
            path = self.base / name
            with Image.open(io.BytesIO(export(frames, 24, path)[path])) as out:
                self.assertEqual(out.n_frames, expected)
        self.assertEqual(len(export(frames, 24, self.base, numbered=True)), 25)
        with self.assertRaises(ValueError):
            render(clip, [])

    def invoke(self, tool, *args, status=0):
        result = subprocess.run([sys.executable, "-B", str(ROOT / "scripts" / (tool + ".py")),
                                 *map(str, args)], cwd=self.base, capture_output=True, timeout=150)
        self.assertEqual(result.returncode, status, (result.stderr + result.stdout).decode("utf-8", "replace"))
        return result.stdout

    @unittest.skipUnless(importlib.util.find_spec("PIL"), "requires Pillow")
    def test_cli_local_mod(self):
        mod = self.base / "示例"
        runtime = mod / "anim/test_linkage.zip"
        icon = self.base / "test_tip.png"
        bank = self.base / "test.bank.json"
        self.invoke("pack_anim", RIG, "-o", runtime, "--source-out", self.base / "source.zip",
                    "--bank-out", bank)
        self.assertEqual(json.loads(bank.read_bytes()), json.loads(
            RIG.with_name("test_linkage.bank.json").read_bytes()))
        self.invoke("symbol_image", runtime, "--symbol", "tip", "-o", icon)
        self.invoke("pack_texture", icon, "-o", mod / "images/icons.xml", "--format", "rgba")
        self.invoke("preview_anim", runtime, "-o", self.base / "review.gif")
        lua = '''Assets = {
    Asset("ANIM", "anim/test_linkage.zip"),
    Asset("ATLAS", "images/icons.xml"),
    Asset("IMAGE", "images/icons.tex"),
}
RegisterInventoryItemAtlas(resolvefilepath("images/icons.xml"), "test_tip.tex")
RegisterInventoryItemAtlas(resolvefilepath("images/icons.xml"), hash("test_tip.tex"))
local function pose(inst)
    inst.AnimState:SetBank("test_linkage")
    inst.AnimState:SetBuild("test_linkage")
    inst.AnimState:PlayAnimation("reach")
end
'''
        if OFFICIAL:
            wav = self.base / "tap.wav"
            wav.write_bytes(tone(440, 2205))
            result = json.loads(self.invoke("pack_audio", "build", wav, "--name", "demo_linkage",
                                            "-o", mod, "--json"))
            lua = lua.replace("Assets = {", "Assets = {\n    " + "\n    ".join(result["lua"][:2]))
            lua = lua.replace("    inst.AnimState:SetBank", "    "+result["lua"][-1]+"\n    inst.AnimState:SetBank")
        entry = mod / "modmain.lua"
        entry.write_text(lua, encoding="utf-8")
        ok = json.loads(self.invoke("check_assets", mod, "--json", "--strict"))
        self.assertEqual(ok["summary"]["errors"], 0)
        if OFFICIAL:
            self.assertEqual(ok["summary"]["fsb"], 1)
            self.assertEqual(ok["summary"]["fev"], 1)
        entry.write_text(lua.replace("reach", "misspelled").replace("test_tip.tex", "wrong.tex"), encoding="utf-8")
        bad = json.loads(self.invoke("check_assets", mod, "--json", status=1))
        self.assertTrue({"MISSING_ELEMENT", "MISSING_ANIMATION"} <= {f["kind"] for f in bad["findings"]})

    @unittest.skipUnless(OFFICIAL, "requires Klei Mod Tools")
    def test_official_compiler(self):
        source = read_rig(RIG)
        local = read_zip(io.BytesIO(compile_source(source)[0]))
        data, used = compile_source(source, backend="official")
        self.assertEqual(used, "official")
        files = read_zip(io.BytesIO(data))
        self.assertEqual(select(files), select(local))
        actual = render(select(files), [Sprites(files)])
        expected = render(select(local), [Sprites(local)])
        for a, b in zip(actual, expected):
            self.assertEqual(a.getbbox(), b.getbbox())


if __name__ == "__main__":
    unittest.main()
