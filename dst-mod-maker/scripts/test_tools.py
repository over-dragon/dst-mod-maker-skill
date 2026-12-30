#!/usr/bin/env python3
"""Regression tests for the bundled read-only tools (no installed game needed)."""
import contextlib
import io
import json
import os
import subprocess
import sys
import tempfile
import unittest
import zipfile
from pathlib import Path
from unittest.mock import patch

import check_mod
import grep_source
import locate_scripts


def run_tool(module, args):
    stdout, stderr = io.StringIO(), io.StringIO()
    with patch.object(sys, "argv", [module.__file__, *map(str, args)]), contextlib.redirect_stdout(stdout), contextlib.redirect_stderr(stderr):
        code = module.main()
    return code, stdout.getvalue(), stderr.getvalue()


class SourceTests(unittest.TestCase):
    def test_zip_preferred_and_snapshot_scoped(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            game = root / "game"
            bundle = game / "data/databundles/scripts.zip"
            bundle.parent.mkdir(parents=True)
            with zipfile.ZipFile(bundle, "w") as zf:
                zf.writestr("scripts/modutil.lua", "function TestSymbol() end -- current\n")
                zf.writestr("scripts/mods.lua", "")
                zf.writestr("scripts/entityscript.lua", "")
            snapshot = root / "snapshot"
            for name in ("modutil.lua", "mods.lua", "entityscript.lua", "prefabs/sample.lua", "ai_skill/examples/demo.lua", ".hidden/file.lua"):
                p = snapshot / name
                p.parent.mkdir(parents=True, exist_ok=True)
                p.write_text("function TestSymbol() end -- stale\n", encoding="utf-8")
            args = ["TestSymbol", "--game-root", game, "--scripts-dir", snapshot]
            code, out, err = run_tool(grep_source, args)
            self.assertEqual(code, 0)
            self.assertIn("current", out)
            self.assertNotIn("stale", out)
            code, out, err = run_tool(grep_source, args + ["--snapshot"])
            self.assertEqual(code, 0)
            self.assertIn("stale", out)
            self.assertNotIn("ai_skill", out)
            self.assertNotIn(".hidden", out)
            self.assertIn("unverified", err)

    def test_unavailable_source_has_no_assumed_version(self):
        with patch.object(locate_scripts, "find_game_root", return_value=None), \
             patch.dict(os.environ, {"DST_SCRIPTS_DIR": ""}):
            code, out, err = run_tool(locate_scripts, ["--json"])
        result = json.loads(out)
        self.assertEqual(code, 0)
        self.assertEqual(result["source_kind"], "none")
        for key in ("scripts_dir", "scripts_zip", "source_version", "game_root"):
            self.assertIsNone(result[key])
        self.assertIn("no Lua source", err)

    def test_steam_libraryfolders(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            steam = root / "main"
            library = root / "external library"
            (steam / "steamapps").mkdir(parents=True)
            bundle = library / "steamapps/common" / locate_scripts.GAME / "data/databundles/scripts.zip"
            bundle.parent.mkdir(parents=True)
            bundle.touch()
            value = str(library).replace("\\", "\\\\")
            (steam / "steamapps/libraryfolders.vdf").write_text(f'"libraryfolders" {{ "1" {{ "path" "{value}" }} }}', encoding="utf-8")
            with patch.dict(os.environ, {"DST_GAME_ROOT": ""}):
                self.assertEqual(locate_scripts.find_game_root(steam_root=steam), bundle.parents[2])


class CheckTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.mod = self.root / "mod"
        self.mod.mkdir()
        self.game = self.root / "game"
        self.bundle = self.game / "data/databundles/scripts.zip"
        self.bundle.parent.mkdir(parents=True)
        (self.game / "version.txt").write_text("123456", encoding="utf-8")
        with zipfile.ZipFile(self.bundle, "w") as zf:
            for name in ("modutil.lua", "mods.lua", "entityscript.lua"):
                zf.writestr("scripts/" + name, "")
            zf.writestr("scripts/recipes.lua", '''
                -- Ingredient("commented", 1)
                local example = [[Ingredient("quoted", 1)]]
                local items = { Ingredient("twigs", 1), Ingredient("goldnugget", 1),
                                Ingredient("coolant", 1), Ingredient("vault_key", 1) }''')
            zf.writestr("scripts/prefablist.lua", 'PREFABFILES = { "armor_wood" }')
            zf.writestr("scripts/prefabs/armor_wood.lua", '''
                -- Prefab("commented", fn)
                local sample = [[Prefab("quoted", fn)]]
                return Prefab("armorwood", fn), Prefab("prefix" .. suffix, fn)''')
        env = patch.dict(os.environ, {"DST_GAME_ROOT": str(self.game), "DST_SCRIPTS_DIR": ""})
        env.start()
        self.addCleanup(env.stop)

    def check(self, text, *extra):
        (self.mod / "modmain.lua").write_text(text, encoding="utf-8")
        code, out, _ = run_tool(check_mod, [self.mod, "--new-mod", "--no-luac", "--json", *extra])
        self.assertEqual(code, 3)
        return json.loads(out)

    def test_lexical_scan(self):
        valid = ['-- comment (', 'local x = "("', 'local x = [=[function (]=]',
                 '--[=[ if ( ]=]\nlocal function f() if true then return 1 end end',
                 'for i = 1, 3 do repeat print(i) until true end']
        invalid = ['local function f()', 'local x = )', 'local x = "', 'if true then', '--[[unfinished']
        for source in valid:
            with self.subTest(source=source):
                self.assertEqual(check_mod.scan(*check_mod.lex(source)), [])
        for source in invalid:
            with self.subTest(source=source):
                self.assertTrue(check_mod.scan(*check_mod.lex(source)))

    def test_incomplete_scan_and_error_exit(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            path = root / "modmain.lua"
            path.write_text('local x = "("', encoding="utf-8")
            self.assertEqual(run_tool(check_mod, [root, "--no-luac", "--json"])[0], 3)
            path.write_text("local function f()", encoding="utf-8")
            self.assertEqual(run_tool(check_mod, [root, "--no-luac", "--json"])[0], 1)

    def test_resource_paths_comments_and_dynamics(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            (root / "images").mkdir()
            (root / "images/icon.tex").touch()
            tokens, _ = check_mod.lex('''-- Asset("IMAGE", "missing.tex")
Asset('IMAGE', 'images/icon.tex')
Asset("IMAGE", "icon.tex")
Asset("IMAGE", geticon())''')
            kinds = [f["kind"] for f in check_mod.asset_findings(tokens, root, root / "modmain.lua")]
            self.assertEqual(kinds, ["ASSET_OK", "ASSET_UNRESOLVED", "ASSET_UNCHECKED"])

    def test_asset_type_and_path_coverage(self):
        path_types = ("SOUNDPACKAGE", "DYNAMIC_ANIM", "DYNAMIC_ATLAS", "PKGREF", "FONT", "FILE", "SCRIPT")
        calls = [f'Asset("{kind}", "missing.file")' for kind in path_types]
        calls += ['Asset("SOUNDPACK", "bad.fev")', 'Asset("INV_IMAGE", "icon")',
                  'Asset("MINIMAP_IMAGE", "icon")', 'Asset("IMAGE")', 'Asset(kind, "file")',
                  'Asset("IMAGE", "some" .. file)', 'Asset("IMAGE", "../outside")']
        report = self.check("\n".join(calls))
        self.assertEqual(report["summary"]["assets_unresolved"], len(path_types))
        self.assertEqual(report["summary"]["assets_unchecked"], 7)
        self.assertIn("unknown asset type", report["assets"][len(path_types)]["detail"])

    def test_case_mismatch_in_asset_atlas_and_modimport(self):
        (self.mod / "images").mkdir()
        (self.mod / "images/Icon.tex").touch()
        (self.mod / "images/icon.xml").write_text('<Atlas><Texture filename="icon.tex"/></Atlas>', encoding="utf-8")
        (self.mod / "Main.lua").touch()
        report = self.check('Asset("IMAGE", "Images/Icon.tex")\nmodimport("main")')
        findings = report["assets"] + report["new_mod"]
        self.assertEqual([f["kind"] for f in findings],
                         ["ASSET_UNRESOLVED", "ATLAS_TEXTURE_UNRESOLVED", "MODIMPORT_MISSING"])
        self.assertTrue(all("case mismatch" in f["detail"] for f in findings))

    def test_non_utf8_and_bytecode(self):
        (self.mod / "legacy.lua").write_bytes(
            b'-- \xa9\r\nAsset("IMAGE", "missing.tex")\r\nAsset("IMAGE", "\xff.tex")')
        (self.mod / "binary.lua").write_bytes(b"\x1bLuaQ\0")
        report = self.check("-- ok")
        self.assertEqual({f["kind"] for f in report["syntax"]},
                         {"ENCODING_FALLBACK", "LUA_BYTECODE_UNSUPPORTED"})
        self.assertEqual(report["summary"]["unreadable_files"], 1)
        self.assertEqual(report["summary"]["encoding_fallbacks"], 1)
        self.assertEqual([(f["line"], f["kind"]) for f in report["assets"]],
                         [(2, "ASSET_UNRESOLVED"), (3, "ASSET_UNCHECKED")])

    def test_parser_dispatch_preserves_original_bytes_and_exit_codes(self):
        path = self.mod / "modmain.lua"
        original = b'-- \xa9\nIngredient("unknown_id", 1)'
        path.write_bytes(original)
        parser = ("fake-luac", "luac", "Lua 5.1 (mock)")
        with patch.object(check_mod, "choose_parser", return_value=parser), \
                patch.object(check_mod, "parse_file") as parse:
            parse.return_value = subprocess.CompletedProcess([], 0, "", "")
            code, out, _ = run_tool(check_mod, [self.mod, "--new-mod", "--json"])
            self.assertEqual(code, 0)
            parse.assert_called_once_with(parser, path)
            self.assertEqual(path.read_bytes(), original)
            report = json.loads(out)
            self.assertEqual(report["new_mod"][0]["kind"], "INGREDIENT_UNVERIFIED")
            self.assertEqual(report["summary"]["parsed_files"], 1)
            parse.return_value = subprocess.CompletedProcess([], 1, "", "syntax error")
            self.assertEqual(run_tool(check_mod, [self.mod, "--json"])[0], 1)
            parse.side_effect = subprocess.TimeoutExpired("fake-luac", 20)
            self.assertEqual(run_tool(check_mod, [self.mod, "--json"])[0], 3)

    def test_cli_utf8_json_with_gbk_stdout(self):
        path = self.mod / "中文🧪.lua"
        path.write_text('Ingredient("twigs", 1)', encoding="utf-8")
        proc = subprocess.run([sys.executable, "-B", check_mod.__file__, str(self.mod),
                               "--new-mod", "--no-luac", "--json"], capture_output=True,
                              env=dict(os.environ, PYTHONIOENCODING="gbk"), timeout=20)
        self.assertEqual(proc.returncode, 3, proc.stderr)
        report = json.loads(proc.stdout.decode("utf-8"))
        self.assertEqual(report["file_checks"][0]["file"], str(path))
        self.assertEqual(report["new_mod"], [])

    def test_atlas_texture_paths_and_element_aliases(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            (root / "images/avatars").mkdir(parents=True)
            (root / "images/icon.tex").touch()
            (root / "images/avatars/local.tex").touch()
            (root / "modmain.lua").write_text("return", encoding="utf-8")
            files = {
                "images/avatars/valid.xml": '<Atlas><Texture filename="local.tex"/><Elements><Element name="other.tex"/></Elements></Atlas>',
                "images/avatars/missing.xml": '<Atlas><Texture filename="icon.tex"/></Atlas>',
                "images/avatars/parent.xml": '<Atlas><Texture filename="../icon.tex"/></Atlas>',
                "images/avatars/external.xml": '<Atlas><Texture filename="../../../outside.tex"/></Atlas>',
                "images/avatars/absolute.xml": '<Atlas><Texture filename="D:/game/texture.tex"/></Atlas>',
                "images/avatars/invalid.xml": '<Atlas><Texture',
                "images/avatars/namespaced.xml": '<Atlas xmlns="urn:example"><Texture filename="icon.tex"/></Atlas>',
                "images/avatars/encoding.xml": '<?xml version="1.0" encoding="unknown-test-codec"?><Atlas/>',
                "images/avatars/no_texture.xml": '<Atlas><Elements/></Atlas>',
                "images/unrelated.xml": '<Config><Texture filename="unrelated.tex"/></Config>',
            }
            for rel, source in files.items():
                (root / rel).write_text(source, encoding="utf-8")
            code, out, _ = run_tool(check_mod, [root, "--no-luac", "--json"])
            self.assertEqual(code, 3)
            report = json.loads(out)
            self.assertEqual({Path(f["file"]).name: f["kind"] for f in report["assets"]}, {
                "valid.xml": "ATLAS_TEXTURE_OK",
                "missing.xml": "ATLAS_TEXTURE_UNRESOLVED",
                "parent.xml": "ATLAS_TEXTURE_OK",
                "external.xml": "ATLAS_TEXTURE_UNCHECKED",
                "absolute.xml": "ATLAS_TEXTURE_UNCHECKED",
                "invalid.xml": "XML_UNCHECKED",
                "namespaced.xml": "XML_UNCHECKED",
                "encoding.xml": "XML_UNCHECKED",
                "no_texture.xml": "ATLAS_TEXTURE_UNCHECKED",
            })
            self.assertEqual(report["summary"]["atlas_textures_unresolved"], 1)
            self.assertEqual(report["summary"]["atlas_textures_unchecked"], 3)
            self.assertEqual(report["summary"]["xml_unchecked"], 3)

    def test_new_mod_findings_from_literal_code(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            sources = {
                "modmain.lua": 'modimport("main/init")\nmodimport("postinit/components/pickable")',
                "postinit/components/pickable.lua": "-- fixture",
                "main/init.lua": 'Assets = { Asset("ANIM", "anim/hammer.zip") }',
                "main/prefabs.lua": 'PrefabFiles = {"my_item"}\nAddPrefabPostInit("my_item", fn)\nGLOBAL.RegisterSinglePrefab(p)',
                "main/recipe.lua": '''-- Ingredient("not_real", 1)
AddRecipe2("my_item", { Ingredient("gold", 1), Ingredient("twigs", 2) }, TECH.SCIENCE_ONE, { image="hammer.tex" })''',
                "scripts/prefabs/my_item.lua": 'local assets = { Asset("ANIM", "anim/hammer.zip") }; return Prefab("my_item", fn, assets)',
            }
            for rel, source in sources.items():
                p = root / rel
                p.parent.mkdir(parents=True, exist_ok=True)
                p.write_text(source, encoding="utf-8")
            code, out, _ = run_tool(check_mod, [root, "--no-luac", "--new-mod", "--json"])
            self.assertEqual(code, 3)  # diagnostic hints do not override syntax evidence
            findings = json.loads(out)["new_mod"]
            self.assertEqual({f["kind"] for f in findings}, {"DIRECT_POSTINIT_IMPORT", "GLOBAL_DECL_OUTSIDE_INIT", "RECIPE_FILTER_UNSPECIFIED", "INGREDIENT_UNVERIFIED", "DUPLICATE_PREFAB_ASSET", "HOOK_IN_ASSEMBLY", "MANUAL_PREFAB_REGISTRATION"})
            materials = [f["detail"] for f in findings if f["kind"] == "INGREDIENT_UNVERIFIED"]
            self.assertEqual(len(materials), 1)
            self.assertIn("'gold'", materials[0])

    def test_ingredient_ids_come_from_literal_calls_only(self):
        source = '''Ingredient("coolant", 1)
Ingredient("vault_key", 1)
Ingredient("armorwood", 1)
Ingredient("armor_wood", 1)
Ingredient("commented", 1)
Ingredient("quoted", 1)
Ingredient("prefix", 1)
Ingredient("prefix" .. suffix, 1)
Ingredient("my_item", 1)
return Prefab("my_item", fn)'''
        report = self.check(source, "--game-root", self.game)
        info = report["ingredient_source"]
        self.assertEqual(info["source_kind"], "installed_zip")
        self.assertEqual(info["source_version"], "123456")
        self.assertEqual(info["status"], "available")
        self.assertEqual(set(info["matches"]), {"coolant", "vault_key", "armorwood", "my_item"})
        self.assertIn("recipes.lua:", info["matches"]["coolant"])
        self.assertIn("armor_wood.lua:", info["matches"]["armorwood"])
        self.assertIn("local Prefab", info["matches"]["my_item"])
        self.assertEqual([(f["line"], f["kind"]) for f in report["new_mod"]],
                         [(i, "INGREDIENT_UNVERIFIED") for i in (4, 5, 6, 7)] + [(8, "INGREDIENT_UNCHECKED")])

    def test_ingredient_lookup_never_mixes_sources(self):
        snap = self.root / "snapshot"
        (snap / "prefabs").mkdir(parents=True)
        for name in ("modutil.lua", "mods.lua", "entityscript.lua"):
            (snap / name).touch()
        (snap / "recipes.lua").write_text('Ingredient("legacy", 1)', encoding="utf-8")
        text = 'Ingredient("legacy", 1)\nIngredient("coolant", 1)'
        current = self.check(text, "--scripts-dir", snap)
        self.assertEqual(set(current["ingredient_source"]["matches"]), {"coolant"})
        old = self.check(text, "--scripts-dir", snap, "--snapshot")
        self.assertEqual(set(old["ingredient_source"]["matches"]), {"legacy"})
        self.assertEqual(old["ingredient_source"]["source_kind"], "unverified_snapshot")
        self.assertIsNone(old["ingredient_source"]["source_version"])
        explicit = self.root / "other.zip"
        explicit.write_bytes(self.bundle.read_bytes())
        other = self.check(text, "--scripts-zip", explicit)
        self.assertEqual(set(other["ingredient_source"]["matches"]), {"coolant"})
        self.assertEqual(other["ingredient_source"]["source_kind"], "explicit_zip")
        self.assertIsNone(other["ingredient_source"]["source_version"])

    def test_no_source_reports_unchecked_and_keeps_local_evidence(self):
        with patch.object(locate_scripts, "find_game_root", return_value=None):
            report = self.check('Ingredient("twigs", 1)\nIngredient("local_id", 1)\nreturn Prefab("local_id", fn)')
            self.assertEqual(report["ingredient_source"]["status"], "unavailable")
            self.assertEqual([f["kind"] for f in report["new_mod"]], ["INGREDIENT_UNCHECKED"])
            self.assertIn("twigs", report["new_mod"][0]["detail"])
            local = self.check('Ingredient("local_id", 1)\nreturn Prefab("local_id", fn)')
            self.assertEqual(local["ingredient_source"]["status"], "not_needed")
            self.assertEqual(local["new_mod"], [])

    def test_bad_explicit_source_rejected_but_auto_lookup_degrades(self):
        self.bundle.write_bytes(b"invalid archive")
        report = self.check('Ingredient("twigs", 1)')
        self.assertEqual(report["ingredient_source"]["status"], "unavailable")
        self.assertEqual(report["new_mod"][0]["kind"], "INGREDIENT_UNCHECKED")
        with self.assertRaises(SystemExit) as exc:
            run_tool(check_mod, [self.mod, "--new-mod", "--no-luac", "--scripts-zip", self.bundle])
        self.assertEqual(exc.exception.code, 2)

    def test_modimport_targets_from_nested_file(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            (root / "main").mkdir()
            (root / "main/language.lua").touch()
            (root / "main/init.lua").write_text(
                'modimport("main/language")\nenv.modimport("main/language.lua")\n'
                'modimport "main/languag"\nmodimport("main/" .. name)\n'
                'modimport("../external")\nother.modimport("ignored")\n'
                '-- modimport("example")\n', encoding="utf-8")
            code, out, _ = run_tool(check_mod, [root, "--no-luac", "--new-mod", "--json"])
            self.assertEqual(code, 3)
            findings = json.loads(out)["new_mod"]
            self.assertEqual([(f["line"], f["kind"]) for f in findings],
                             [(3, "MODIMPORT_MISSING"), (4, "MODIMPORT_UNCHECKED"),
                              (5, "MODIMPORT_UNCHECKED")])
            self.assertIn("main/languag.lua", findings[0]["detail"])

    def test_new_mod_conventions_allow_valid_custom_prefabs_and_filters(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            sources = {
                "modmain.lua": 'modimport("main/init")\nmodimport("main/recipe")\nmodimport("main/components")',
                "main/init.lua": 'PrefabFiles = {"custom_material"}',
                "main/components.lua": 'modimport("postinit/components/pickable")',
                "postinit/components/pickable.lua": 'AddComponentPostInit("pickable", fn)',
                "main/recipe.lua": 'AddRecipe2("product", { Ingredient("goldnugget", 1), Ingredient("custom_material", 1) }, TECH.SCIENCE_ONE, { image="hammer.tex" }, {"TOOLS", "LIGHT"})',
                "scripts/prefabs/custom_material.lua": 'return Prefab("custom_material", fn)',
            }
            for rel, source in sources.items():
                p = root / rel
                p.parent.mkdir(parents=True, exist_ok=True)
                p.write_text(source, encoding="utf-8")
            _, out, _ = run_tool(check_mod, [root, "--no-luac", "--new-mod", "--json"])
            self.assertEqual(json.loads(out)["new_mod"], [])


if __name__ == "__main__":
    unittest.main(verbosity=2)
