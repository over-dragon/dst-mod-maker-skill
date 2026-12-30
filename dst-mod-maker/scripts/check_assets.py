#!/usr/bin/env python3
"""Read-only DST resource integrity checks and conservative Lua literal matching."""
import argparse
from collections import Counter, defaultdict
import json
from pathlib import Path, PurePosixPath, PureWindowsPath
import re
import struct
import zipfile

from anim_codec import decode_anim, strhash
from asset_io import cli, read_zip
from build_codec import decode_build, unresolved_refs
from check_mod import PATH_ASSET_TYPES, iter_files, read_lua, lex, call_args, literal
from locate_scripts import find_game_root
from pack_audio import inspect_fev, inspect_fsb
from texture_codec import MAX_BYTES, MAX_XML, inspect_tex, parse_atlas, pixel_box

ANIM_CALLS = {"SetBank", "SetBuild", "PlayAnimation", "PushAnimation", "OverrideSymbol"}
CALLS = ANIM_CALLS | {"Asset", "RegisterInventoryItemAtlas", "AddMinimapAtlas", "PlaySound"}
BOUNDARIES = {"function", "if", "then", "elseif", "else", "do", "repeat", "until", "end"}
EXTENSIONS = {"IMAGE": ".tex", "ATLAS": ".xml", "ATLAS_BUILD": ".xml",
              "ANIM": ".zip", "SOUNDPACKAGE": ".fev"}


def _argument(tokens, wrapper):
    # Recognise one whole resolvefilepath("...") or hash("..."), never partial expressions.
    if (len(tokens) == 4 and tokens[0][:2] == ("word", wrapper)
            and tokens[1][:2] == ("symbol", "(") and tokens[3][:2] == ("symbol", ")")):
        return literal(tokens[2:3])
    return literal(tokens)


def _receiver(tokens, end):
    start = end
    while start >= 2 and tokens[start-1][:2] == ("symbol", ".") and tokens[start-2][0] == "word":
        start -= 2
    return start, "".join(t[1] for t in tokens[start:end + 1])


def calls(tokens):
    """Track only a straight-line receiver's most recent literal SetBank."""
    banks = {}
    for i, (kind, name, line) in enumerate(tokens[:-1]):
        if kind != "word":
            continue
        if name in BOUNDARIES:
            banks.clear()
        if banks and tokens[i+1][:2] == ("symbol", "=") and (
                i+2 >= len(tokens) or tokens[i+2][:2] != ("symbol", "=")):
            # A reassigned receiver (or parent) may now refer to a different entity.
            _, target = _receiver(tokens, i)
            banks = {k: v for k, v in banks.items() if k != target and not k.startswith(target + ".")}
        if name not in CALLS or tokens[i + 1][:2] != ("symbol", "("):
            continue
        if i and tokens[i - 1][:2] == ("word", "function"):
            continue
        receiver = None
        if name in ANIM_CALLS or name == "PlaySound":
            if i < 2 or tokens[i - 1][:2] != ("symbol", ":"):
                continue
            j = i - 2
            if tokens[j][0] == "word":
                j, receiver = _receiver(tokens, j)
                if j and tokens[j-1][:2] == ("word", "function"):
                    continue
        elif i and tokens[i-1][:2] in (("symbol", "."), ("symbol", ":")):
            # Avoid treating unrelated table methods named Asset as DST registrations.
            start, target = _receiver(tokens, i)
            if target not in ("GLOBAL." + name, "env." + name) or (
                    start and tokens[start-1][:2] == ("word", "function")):
                continue
        args = call_args(tokens, i) or []
        values = [literal(arg) for arg in args[:3]] + [None] * 3
        if name == "RegisterInventoryItemAtlas" and len(args) >= 2:
            values[:2] = _argument(args[0], "resolvefilepath"), _argument(args[1], "hash")
        if name == "SetBank" and receiver:
            banks[receiver] = values[0]
        yield line, name, values[:3], banks.get(receiver)


def limited_read(path, limit=MAX_BYTES):
    if path.stat().st_size > limit:
        raise ValueError(f"exceeds {limit} byte inspection limit")
    return path.read_bytes()


class Audit:
    def __init__(self, root, game):
        self.root = root.resolve()
        self.data = game / "data" if game and (game / "data").is_dir() else None
        self.files, self.bundles = {}, {}
        self.counts = dict.fromkeys(("lua", "atlases", "textures", "animations", "fev", "fsb"), 0)
        self.findings, self.refs = [], []
        self.atlases, self.tex = {}, {}
        self.banks, self.builds, self.projects = defaultdict(set), defaultdict(set), defaultdict(set)
        self.declared = defaultdict(set)
        self.registered = set()

    def note(self, where, level, kind, detail):
        file, line = where if isinstance(where, tuple) else (where, 0)
        self.findings.append(dict(file=file, line=line, level=level, kind=kind, detail=detail))

    def index(self):
        for path in iter_files(self.root, "*"):
            if not path.is_file():
                continue
            rel = path.relative_to(self.root).as_posix()
            if not path.resolve().is_relative_to(self.root):
                self.note(rel, "warning", "EXTERNAL_LINK", "skipped file outside mod directory")
                continue
            old = self.files.setdefault(rel.casefold(), rel)
            if old != rel:
                self.note(rel, "error", "CASE_COLLISION", f"conflicts with {old}")
            if path.suffix.lower() != ".lua":
                continue
            self.counts["lua"] += 1
            try:
                text, encoding = read_lua(path)
                if encoding in ("fallback", "bytecode"):
                    self.note(rel, "warning", "LUA_ENCODING", encoding)
                if text is not None:
                    tokens, suspects = lex(text)
                    for line, detail in suspects:
                        self.note((rel, line), "warning", "LUA_PARTIAL", detail)
                    self.refs.extend(((rel, line), method, args, bank)
                                     for line, method, args, bank in calls(tokens))
            except (OSError, ValueError) as exc:
                self.note(rel, "warning", "LUA_UNREADABLE", str(exc))

    def official(self, rel):
        if not self.data:
            return False
        if (self.data / rel).is_file():
            return True
        folder = "anim_dynamic" if rel.startswith("anim/dynamic/") else rel.partition("/")[0]
        if folder not in {"anim_dynamic", "images", "bigportraits", "shaders", "fonts", "scripts"}:
            return False
        if folder not in self.bundles:
            self.bundles[folder] = set()
            path = self.data / "databundles" / (folder + ".zip")
            if path.is_file():
                try:
                    with zipfile.ZipFile(path) as archive:
                        self.bundles[folder].update(archive.namelist())
                except (OSError, zipfile.BadZipFile) as exc:
                    self.note(str(path), "warning", "BUNDLE_UNREADABLE", str(exc))
        return rel in self.bundles[folder]

    def lookup(self, where, value, *, local=False):
        path = PurePosixPath(value)
        if (not path.parts or path.anchor or PureWindowsPath(value).anchor or ".." in path.parts
                or ":" in value or "\0" in value):
            self.note(where, "warning", "UNCHECKED_PATH", repr(value))
            return None
        rel = path.as_posix()
        found = self.files.get(rel.casefold())
        if found:
            if found != rel:
                self.note(where, "error", "PATH_CASE", f"{rel} -> {found}")
            return found
        if not local and self.official(rel):
            self.note(where, "info", "GAME_ASSET", rel)
        elif local or self.data:
            self.note(where, "error", "MISSING_FILE", rel)
        else:
            self.note(where, "warning", "UNRESOLVED_PATH", f"{rel} absent locally, game data unavailable")
        return None

    def declarations(self):
        for where, method, (kind, value, _), bank in self.refs:
            if method != "Asset":
                continue
            if not kind or value is None:
                self.note(where, "warning", "DYNAMIC", f"Asset({kind or '?'}, ...)")
            elif kind not in PATH_ASSET_TYPES:
                self.note(where, "warning", "NON_PATH_ASSET", f"{kind} {value}")
            elif not value:
                self.note(where, "error", "EMPTY_PATH", kind)
            else:
                found = self.lookup(where, value)
                if found:
                    self.declared[found].add(kind)
                    ext = EXTENSIONS.get(kind)
                    if ext and not found.lower().endswith(ext):
                        self.note(where, "error", "ASSET_TYPE", f"{kind} expects {ext}, got {value}")

    def animation(self, rel, path):
        files = read_zip(path)
        if "anim.bin" not in files and "build.bin" not in files:
            raise ValueError("expected anim.bin or build.bin in the root of a runtime animation ZIP")
        clips = None
        if "anim.bin" in files:
            clips = decode_anim(files["anim.bin"], allow_aliases=True)
            for anim in clips["animations"]:
                self.banks[anim["bank_hash"]].add(anim["name"])
                if self.declared.get(rel, set()) & {"ANIM", "DYNAMIC_ANIM"}:
                    self.registered.add(("bank", anim["bank_hash"]))
        if "build.bin" in files:
            build = decode_build(files["build.bin"])
            for page in build["atlas_pages"]:
                if page not in files:
                    level = "warning" if "DYNAMIC_ANIM" in self.declared.get(rel, ()) else "error"
                    self.note(rel, level, "MISSING_PAGE", page)
                else:
                    inspect_tex(files[page])
            self.builds[strhash(build["build"])].update(s["symbol_hash"] for s in build["symbols"])
            if self.declared.get(rel, set()) & {"ANIM", "DYNAMIC_ANIM"}:
                self.registered.add(("build", strhash(build["build"])))
            if clips:
                missing = unresolved_refs(clips, build)
                if missing:
                    examples = ", ".join(f"{name}:{number}" + (" (number gap)" if exists else "")
                                         for name, number, exists in missing[:6])
                    self.note(rel, "warning", "UNRESOLVED_SYMBOLS",
                              f"{len(missing)} unresolved locally: {examples}. Check external builds or overrides.")
        self.counts["animations"] += 1

    def resource(self, rel):
        path = self.root / rel
        ext = path.suffix.lower()
        kinds = self.declared.get(rel, set())
        if ext == ".tex":
            self.tex[rel] = inspect_tex(limited_read(path))
            self.counts["textures"] += 1
        elif ext == ".xml":
            with path.open("rb") as stream:
                prefix = stream.read(65536)
            if not (kinds & {"ATLAS", "ATLAS_BUILD", "DYNAMIC_ATLAS"}
                    or re.search(rb"<Atlas[\s>]", prefix)):
                return
            filename, entries = parse_atlas(limited_read(path, MAX_XML))
            self.atlases[rel] = entries
            self.counts["atlases"] += 1
            target = self.lookup(rel, path.with_name(filename).relative_to(self.root).as_posix(), local=True)
            if target in self.tex:
                tex = self.tex[target]
                for uv in entries.values():
                    pixel_box(uv, tex["width"], tex["height"])
        elif ext == ".zip" and (rel.lower().startswith("anim/") or kinds & {"ANIM", "DYNAMIC_ANIM"}):
            self.animation(rel, path)
        elif ext == ".fev":
            info = inspect_fev(limited_read(path))
            self.projects[info["project"]].update(info["strings"])
            if "SOUNDPACKAGE" in kinds:
                self.registered.add(("project", info["project"]))
            self.counts["fev"] += 1
        elif ext == ".fsb":
            inspect_fsb(limited_read(path))
            self.counts["fsb"] += 1
            if not kinds.intersection({"FILE", "SOUND"}):
                self.note(rel, "warning", "NO_LITERAL_FSB_ASSET", "check the FSB file registration")

    def reference(self, where, method, args, bank):
        first, second, third = args
        if method == "Asset":
            return
        count = {"RegisterInventoryItemAtlas": 2, "OverrideSymbol": 3}.get(method, 1)
        if not all(args[:count]):
            self.note(where, "warning", "DYNAMIC", method)
            return
        if method in ("RegisterInventoryItemAtlas", "AddMinimapAtlas"):
            atlas = self.lookup(where, first)
            if atlas and atlas not in self.atlases:
                self.note(where, "error", "NOT_ATLAS", first)
            elif atlas:
                if method == "RegisterInventoryItemAtlas" and second not in self.atlases[atlas]:
                    self.note(where, "error", "MISSING_ELEMENT", f"{atlas} lacks {second}")
                if "ATLAS" not in self.declared.get(atlas, ()):
                    self.note(where, "warning", "NO_LITERAL_ATLAS_ASSET", atlas)
        elif method in ("SetBuild", "SetBank", "OverrideSymbol"):
            source = second if method == "OverrideSymbol" else first
            registry = self.banks if method == "SetBank" else self.builds
            key = strhash(source)
            if key not in registry:
                self.note(where, "warning", "EXTERNAL_OR_UNKNOWN", f"{method} {source}")
            else:
                if ("bank" if method == "SetBank" else "build", key) not in self.registered:
                    self.note(where, "warning", "NO_LITERAL_ANIM_ASSET", f"{method} {source}")
                if method == "OverrideSymbol" and strhash(third) not in registry[key]:
                    self.note(where, "error", "MISSING_SOURCE_SYMBOL", f"{source} lacks {third}")
        elif method in ("PlayAnimation", "PushAnimation"):
            names = self.banks.get(strhash(bank)) if bank else None
            if names is None:
                self.note(where, "warning", "UNKNOWN_BANK", f"{method} {first}, bank={bank or '?'}")
            elif first not in names:
                self.note(where, "error", "MISSING_ANIMATION", f"bank {bank} lacks {first}")
        elif method == "PlaySound":
            project, *parts = first.split("/")
            if project in self.projects and ("project", project) not in self.registered:
                self.note(where, "warning", "NO_LITERAL_SOUND_ASSET", project)
            if project not in self.projects:
                self.note(where, "warning", "EXTERNAL_OR_UNKNOWN", f"PlaySound {first}")
            elif not parts or not all(p and p in self.projects[project] for p in parts):
                self.note(where, "warning", "UNVERIFIED_EVENT", first)
            else:
                self.note(where, "info", "EVENT_FRAGMENTS_ONLY",
                          f"{first} matched FEV strings only, event hierarchy not verified")

    def run(self):
        self.index()
        self.declarations()
        # Validate all TEX files first so multiple XMLs can share the same metadata.
        for rel in sorted(self.files.values(), key=lambda p: p.lower().endswith(".xml")):
            try:
                self.resource(rel)
            except (ValueError, OSError, RuntimeError, struct.error, zipfile.BadZipFile, OverflowError) as exc:
                self.note(rel, "error", "INVALID_RESOURCE", str(exc))
        if self.projects and not self.counts["fsb"]:
            self.note("sound", "warning", "NO_LOCAL_FSB", "no local FSB verified for FEV project(s)")
        for ref in self.refs:
            self.reference(*ref)
        levels = Counter(f["level"] for f in self.findings)
        summary = dict(self.counts, errors=levels["error"], warnings=levels["warning"], info=levels["info"])
        return dict(mod_dir=str(self.root), summary=summary, findings=self.findings)


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("mod", type=Path)
    parser.add_argument("--game-root", type=Path, help="optional DST installation for external Asset paths")
    parser.add_argument("--json", action="store_true")
    parser.add_argument("--strict", action="store_true", help="return 1 on warnings too")
    args = parser.parse_args(argv)
    if not args.mod.is_dir():
        parser.error("mod directory not found")
    if args.game_root and not (args.game_root / "data").is_dir():
        parser.error("--game-root must contain a data directory")
    report = Audit(args.mod, find_game_root(args.game_root)).run()
    summary = report["summary"]
    if args.json:
        print(json.dumps(report, ensure_ascii=False, indent=2))
    else:
        for f in report["findings"]:
            print("{level} {file}:{line} {kind} {detail}".format(**f))
        print(" ".join(f"{k}={v}" for k, v in summary.items()))
    return int(bool(summary["errors"] or (args.strict and summary["warnings"])))


if __name__ == "__main__":
    cli(main)
