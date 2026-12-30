"""Offline asset audits using small structural fixtures, no Lua or vendor executables."""
from contextlib import redirect_stdout
import io
import json
from pathlib import Path
import struct
import tempfile
import unittest

from anim_codec import encode_anim
from asset_io import zip_bytes
from check_assets import Audit, main
from test_edit_anim import fixture, tex, clip


ATLAS = b"""<Atlas><Texture filename="icons.tex"/><Elements>
<Element name="dot.tex" u1="0" v1="0" u2="1" v2="1"/></Elements></Atlas>"""


def audio():
    """Minimal containers for header and string matching only, no playable samples."""
    def chunk(kind, payload):
        return kind + struct.pack("<I", len(payload)) + payload + b"\0" * (len(payload) % 2)

    prop = chunk(b"PROP", struct.pack("<I", 5) + b"test\0")
    names = chunk(b"STRR", struct.pack("<3I", 2, 0, 4) + b"sfx\0tap\0")
    project = chunk(b"LIST", b"PROJ" + prop + names + chunk(b"LGCY", b"x"))
    fsb = struct.pack("<4s5I", b"FSB5", 1, 1, 8, 0, 4) + bytes(48)
    return chunk(b"RIFF", b"FEV " + project), fsb


class TestAssets(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.game = Path(folder.name) / "game"
        self.mod = Path(folder.name) / "mod"
        (self.game / "data/databundles").mkdir(parents=True)
        self.mod.mkdir()

    def put(self, name, data):
        path = self.mod / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(data if isinstance(data, bytes) else data.encode("utf-8"))
        return path

    def audit(self, lua, game=None):
        self.put("modmain.lua", lua)
        self.report = Audit(self.mod, game).run()
        return [item["kind"] for item in self.report["findings"]]

    def test_literal_registration_with_hash_and_resolve(self):
        self.put("images/icons.tex", tex())
        self.put("images/icons.xml", ATLAS)
        code = """Assets = {GLOBAL.Asset("ATLAS", "images/icons.xml"), Asset("IMAGE", "images/icons.tex")}
RegisterInventoryItemAtlas(resolvefilepath("images/icons.xml"), hash("dot.tex"))
AddMinimapAtlas("images/icons.xml")"""
        self.assertEqual(self.audit(code), [])
        self.assertEqual(self.report["summary"]["atlases"], 1)
        self.assertEqual(self.audit(code.replace("dot.tex", "icons.tex")), ["MISSING_ELEMENT"])
        self.assertEqual(self.report["findings"][0]["line"], 2)
        self.assertIn("PATH_CASE", self.audit(code.replace("images/icons.tex", "Images/Icons.tex")))
        self.assertIn("NO_LITERAL_ATLAS_ASSET", self.audit('AddMinimapAtlas("images/icons.xml")'))

    def test_broken_atlas_tex_and_missing_local_page(self):
        self.put("icons.xml", ATLAS)
        self.assertEqual(self.audit(""), ["MISSING_FILE"])
        self.put("icons.xml", ATLAS.replace(b'u2="1"', b'u2="2"'))
        self.put("icons.tex", tex()[:-1])
        self.assertEqual(self.audit(""), ["INVALID_RESOURCE", "INVALID_RESOURCE"])
        self.assertEqual(self.report["summary"]["errors"], 2)

    def test_paths_external_dynamic_and_unrelated_methods(self):
        code = """-- Asset("IMAGE", "missing.tex")
local label = [[Asset("IMAGE", "missing.tex")]]
function helper:Asset(a,b) end
function helper.Asset(a,b) end
helper:Asset("IMAGE", "missing.tex")
helper.Asset("IMAGE", "missing.tex")
Asset("IMAGE", "images/dot.tex")
Asset("IMAGE", "images/"..key)
Asset("FILE", "../external")
inst.SoundEmitter:PlaySound(sound)"""
        self.assertCountEqual(self.audit(code), ["DYNAMIC", "DYNAMIC", "UNCHECKED_PATH", "UNRESOLVED_PATH"])
        self.assertIn("MISSING_FILE", self.audit(code, self.game))
        archive = self.game / "data/databundles/images.zip"
        archive.write_bytes(zip_bytes({"images/dot.tex": tex()}))
        self.assertIn("GAME_ASSET", self.audit(code, self.game))
        self.assertEqual(self.report["summary"]["errors"], 0)

    def test_anim_bank_build_and_overrides(self):
        self.put("anim/parts.zip", zip_bytes(fixture()))
        code = """Asset("ANIM","anim/parts.zip")
inst.AnimState:SetBank("dots")
inst.AnimState:SetBuild("two")
inst.AnimState:OverrideSymbol("hand","two","dot")
inst.AnimState:PlayAnimation("idle")
inst.AnimState:PushAnimation("idle",true)"""
        self.assertEqual(self.audit(code), [])
        self.assertEqual(self.audit(code.replace('"dot"', '"bad"')), ["MISSING_SOURCE_SYMBOL"])
        self.assertEqual(self.audit(code.replace('"idle"', '"run"')), ["MISSING_ANIMATION"]*2)
        self.assertIn("NO_LITERAL_ANIM_ASSET", self.audit('inst.AnimState:SetBuild("two")'))
        self.assertIn("EXTERNAL_OR_UNKNOWN", self.audit('inst.AnimState:SetBuild("external")'))

    def test_no_bank_inference_across_receiver_reassignment_or_branch(self):
        self.put("anim/parts.zip", zip_bytes({"anim.bin": fixture()["anim.bin"]}))
        code = """Asset("ANIM", "anim/parts.zip")
a.AnimState:SetBank("dots")
b.AnimState:PlayAnimation("run")
a = b
a.AnimState:PlayAnimation("run")
a.AnimState:SetBank("dots")
if other then a.AnimState:SetBank("new") end
a.AnimState:PlayAnimation("run")"""
        self.assertEqual(self.audit(code), ["UNKNOWN_BANK", "UNKNOWN_BANK", "EXTERNAL_OR_UNKNOWN", "UNKNOWN_BANK"])
        self.assertEqual(self.report["summary"]["errors"], 0)

    def test_unresolved_symbol_numbers_and_missing_pages(self):
        files = fixture()
        anim = clip()
        anim["frames"][0]["elements"][0]["number"] = 2  # [0, 2) excludes 2
        files["anim.bin"] = encode_anim({"animations": [anim]})
        self.put("anim/x.zip", zip_bytes(files))
        self.assertEqual(self.audit(""), ["UNRESOLVED_SYMBOLS"])
        self.assertEqual(self.report["summary"]["errors"], 0)
        del files["atlas-0.tex"]
        self.put("anim/x.zip", zip_bytes(files))
        self.assertIn("MISSING_PAGE", self.audit(""))
        self.assertEqual(self.report["summary"]["errors"], 1)
        self.audit('Asset("DYNAMIC_ANIM", "anim/x.zip")')
        self.assertEqual(self.report["summary"]["errors"], 0)

    def test_bank_without_literal_registration(self):
        _, fsb = audio()
        self.put("sound/bank.fsb", fsb)
        self.assertEqual(self.audit(""), ["NO_LITERAL_FSB_ASSET"])
        self.assertEqual(self.report["summary"]["errors"], 0)

    def test_sound_paths_remain_partial_and_truncation_fails(self):
        fev, fsb = audio()
        self.put("sound/project.fev", fev)
        play = 'inst.SoundEmitter:PlaySound("test/sfx/tap")'
        self.assertCountEqual(self.audit(play), ["NO_LOCAL_FSB", "NO_LITERAL_SOUND_ASSET", "EVENT_FRAGMENTS_ONLY"])
        self.put("sound/bank.fsb", fsb)
        code = 'Asset("SOUNDPACKAGE","sound/project.fev")\nAsset("FILE","sound/bank.fsb")\n' + play
        self.assertEqual(self.audit(code), ["EVENT_FRAGMENTS_ONLY"])
        self.assertEqual(self.audit(code.replace("sfx/tap", "sfx/other")), ["UNVERIFIED_EVENT"])
        self.put("sound/project.fev", fev[:-1])
        self.put("sound/bank.fsb", fsb[:-1])
        self.assertEqual(self.audit(""), ["INVALID_RESOURCE"] * 2)

    def test_cli_strict_exit_codes_json_and_read_only(self):
        args = [str(self.mod), "--game-root", str(self.game), "--json"]
        path = self.put("modmain.lua", 'Asset("IMAGE", icon)')
        before = path.read_bytes()
        for flags, expected in [([], 0), (["--strict"], 1)]:
            with redirect_stdout(io.StringIO()) as output:
                self.assertEqual(main(args + flags), expected)
            report = json.loads(output.getvalue())
            self.assertEqual(report["summary"]["warnings"], 1)
            self.assertEqual(report["findings"][0]["file"], "modmain.lua")
        self.assertEqual(path.read_bytes(), before)
        self.assertEqual(list(self.mod.iterdir()), [path])
        self.put("anim/bad.zip", b"broken")
        with redirect_stdout(io.StringIO()):
            self.assertEqual(main(args), 1)


if __name__ == "__main__":
    unittest.main()
