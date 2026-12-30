#!/usr/bin/env python3
"""Search one selected DST Lua archive or unpacked game snapshot."""
import argparse
import fnmatch
import re
import sys
import zipfile

from locate_scripts import configure_stdio, resolve_source, source_prefix

# Limit unpacked snapshots to known game trees. Prefer the installed ZIP.
SOURCE_DIRS = {"behaviours", "brains", "cameras", "components", "languages",
               "map", "nis", "prefabs", "scenarios", "screens", "stategraphs",
               "tools", "util", "widgets"}
EXCLUDED = {"mods", "ai_skill", "references", "backup", "third_party"}


def safe_snapshot_files(base):
    for path in sorted(base.iterdir()):
        if path.is_symlink():
            continue
        if path.is_file() and path.suffix == ".lua":
            yield path
        elif path.is_dir() and path.name in SOURCE_DIRS:
            for sub in sorted(path.rglob("*.lua")):
                parts = sub.relative_to(base).parts
                if not any(p.startswith((".", "_backup")) or p.lower() in EXCLUDED for p in parts) and not sub.is_symlink():
                    try:
                        sub.resolve().relative_to(base.resolve())
                    except ValueError:
                        continue
                    yield sub


def source_files(bundle, snapshot):
    if bundle:
        with zipfile.ZipFile(bundle) as zf:
            prefix = source_prefix(zf)
            for name in sorted(zf.namelist()):
                # Official archives normally use scripts/; permit root-level Lua
                # in a separately supplied archive with a flat layout.
                if name.startswith(prefix) and name.endswith(".lua"):
                    rel = name[len(prefix):]
                    parts = rel.split("/")
                    if not any(p.startswith(".") or p.lower() in EXCLUDED for p in parts):
                        yield "scripts/" + rel, lambda name=name: zf.read(name).decode("utf-8", errors="replace")
    else:
        for p in safe_snapshot_files(snapshot):
            yield "scripts/" + p.relative_to(snapshot).as_posix(), lambda p=p: p.read_text(encoding="utf-8", errors="replace")


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("pattern", help="regular expression; use --literal for exact text")
    ap.add_argument("--game-root")
    ap.add_argument("--scripts-dir", help="unpacked fallback; use --snapshot to explicitly select it")
    ap.add_argument("--scripts-zip")
    ap.add_argument("--snapshot", action="store_true", help="explicitly prefer the supplied unpacked snapshot")
    ap.add_argument("--file", action="append", default=[], help="path glob e.g. components/*.lua or scripts/modutil.lua")
    ap.add_argument("-C", "--context", type=int, default=0)
    ap.add_argument("--limit", type=int, default=40, help="maximum matching lines (not context lines)")
    ap.add_argument("-i", "--ignore-case", action="store_true")
    ap.add_argument("--literal", action="store_true")
    args = ap.parse_args()
    if args.limit < 1 or args.context < 0:
        ap.error("limit must be positive and context non-negative")
    try:
        rx = re.compile(re.escape(args.pattern) if args.literal else args.pattern,
                        re.IGNORECASE if args.ignore_case else 0)
    except re.error as exc:
        ap.error(str(exc))
    try:
        source = resolve_source(args.game_root, args.scripts_zip, args.scripts_dir, args.snapshot)
    except (ValueError, OSError) as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        return 2
    bundle, snapshot = source["scripts_zip"], source["scripts_dir"]
    if not bundle and not snapshot:
        print("ERROR: no Lua source. Supply --game-root, --scripts-zip or --scripts-dir.", file=sys.stderr)
        return 2
    print(f"# source: {bundle or snapshot}", file=sys.stderr)
    if source["source_version"]:
        print(f"# source version: {source['source_version']}", file=sys.stderr)
    else:
        print("# WARNING: version and freshness unverified", file=sys.stderr)
    hits = 0
    try:
        for name, read_text in source_files(bundle, snapshot):
            if args.file and not any(fnmatch.fnmatch(name, g) or fnmatch.fnmatch(name[8:], g) for g in args.file):
                continue
            lines = read_text().splitlines()
            emitted = set()
            for i, line in enumerate(lines):
                if not rx.search(line):
                    continue
                hits += 1
                if hits > args.limit:
                    print(f"# truncated at {args.limit}; narrow --file or pattern", file=sys.stderr)
                    return 0
                for j in range(max(0, i - args.context), min(len(lines), i + args.context + 1)):
                    if j not in emitted:
                        print(f"{name}:{j+1}:{lines[j].rstrip()}")
                        emitted.add(j)
    except (OSError, zipfile.BadZipFile, RuntimeError, ValueError) as exc:
        print(f"ERROR: failed to read source: {exc}", file=sys.stderr)
        return 2
    if hits == 0:
        print("# no hits; check spelling and source scope before assuming absence", file=sys.stderr)
    return 0


if __name__ == "__main__":
    configure_stdio()
    raise SystemExit(main())
