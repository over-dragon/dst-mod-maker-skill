#!/usr/bin/env python3
"""Locate installed DST and a fallback source snapshot. Read-only."""
import argparse
import json
import os
import re
import sys
import zipfile
from pathlib import Path

GAME = "Don't Starve Together"
CORE = ("modutil.lua", "mods.lua", "entityscript.lua")


def configure_stdio():
    """Keep redirected JSON and filenames readable on Windows as well."""
    for stream in (sys.stdout, sys.stderr):
        if hasattr(stream, "reconfigure"):
            stream.reconfigure(encoding="utf-8", errors="backslashreplace")


def steam_roots(explicit=None):
    home = Path.home()
    candidates = [explicit, os.environ.get("STEAM_ROOT"),
                  home / ".steam/steam", home / ".local/share/Steam",
                  home / ".var/app/com.valvesoftware.Steam/data/Steam",
                  home / "Library/Application Support/Steam"]
    if os.name == "nt":
        for var in ("ProgramFiles(x86)", "ProgramFiles"):
            if os.environ.get(var):
                candidates.append(Path(os.environ[var]) / "Steam")
        try:
            import winreg
            with winreg.OpenKey(winreg.HKEY_CURRENT_USER, r"Software\Valve\Steam") as key:
                candidates.append(winreg.QueryValueEx(key, "SteamPath")[0])
        except OSError:
            pass
        for drive in ("C:", "D:", "E:", "F:"):
            candidates.extend(Path(drive + "/") / name for name in ("Steam", "SteamLibrary"))
    seen = set()
    for candidate in candidates:
        if not candidate:
            continue
        root = Path(candidate).expanduser()
        if not root.is_dir() or root.resolve() in seen:
            continue
        seen.add(root.resolve())
        yield root
        vdf = root / "steamapps/libraryfolders.vdf"
        if vdf.is_file():
            try:
                contents = vdf.read_text(encoding="utf-8", errors="replace")
            except OSError:
                continue
            for value in re.findall(r'"(?:path|\d+)"\s+"([^"\n]+)"', contents):
                library = Path(value.replace("\\\\", "\\"))
                if library.is_dir() and library.resolve() not in seen:
                    seen.add(library.resolve())
                    yield library


def game_bundle(root):
    if root is None:
        return None
    for path in (root / "data/databundles/scripts.zip",
                 root / "Contents/data/databundles/scripts.zip",
                 root / "dontstarve_steam.app/Contents/data/databundles/scripts.zip"):
        if path.is_file():
            return path
    return None


def find_game_root(explicit=None, steam_root=None):
    requested = explicit or os.environ.get("DST_GAME_ROOT")
    if requested:
        root = Path(requested).expanduser()
        return root if root.is_dir() else None
    for steam in steam_roots(steam_root):
        root = steam / "steamapps/common" / GAME
        if game_bundle(root):
            return root
    return None


def valid_scripts_dir(path):
    if not path:
        return None
    root = Path(path).expanduser()
    for candidate in (root, root / "scripts"):
        if all((candidate / name).is_file() for name in CORE) and (candidate / "prefabs").is_dir():
            return candidate
    return None


def derive_steam_root(game_root):
    for p in [game_root] + list(game_root.parents):
        if p.name.lower() == "steamapps":
            return p.parent
    return None


def source_prefix(archive):
    names = set(archive.namelist())
    for prefix in ("scripts/", ""):
        if all(prefix + name in names for name in CORE):
            return prefix
    raise ValueError("ZIP lacks the expected DST source layout (modutil, mods, entityscript)")


def resolve_source(game_root=None, scripts_zip=None, scripts_dir=None, snapshot=False, steam_root=None):
    """One source per query. A separately supplied ZIP never inherits a game's build."""
    root = find_game_root(game_root, steam_root)
    if game_root and root is None:
        raise ValueError("invalid --game-root")
    installed = game_bundle(root)
    directory = valid_scripts_dir(scripts_dir or os.environ.get("DST_SCRIPTS_DIR"))
    if scripts_dir and directory is None:
        raise ValueError("invalid --scripts-dir (expected unpacked DST scripts)")
    if snapshot and (directory is None or scripts_zip):
        raise ValueError("--snapshot requires --scripts-dir or DST_SCRIPTS_DIR and excludes --scripts-zip")
    bundle = None if snapshot else installed
    if scripts_zip:
        bundle = Path(scripts_zip).expanduser()
    if game_root and not installed and not (directory or scripts_zip):
        raise ValueError("--game-root contains no scripts.zip; supply a source ZIP or unpacked directory")
    if bundle:
        try:
            with zipfile.ZipFile(bundle) as archive:
                source_prefix(archive)
        except (OSError, zipfile.BadZipFile, ValueError) as exc:
            raise ValueError(f"invalid DST source ZIP {bundle}: {exc}") from exc
    ver = root / "version.txt" if root else None
    version = ver.read_text(encoding="utf-8-sig", errors="replace").strip() if ver and ver.is_file() else None
    from_install = bundle and installed and bundle.resolve() == installed.resolve()
    return {
        "game_root": root, "version": version, "source_version": version if from_install else None,
        "scripts_zip": bundle, "scripts_dir": directory,
        "source_kind": "explicit_zip" if scripts_zip else "installed_zip" if bundle else
                       "unverified_snapshot" if directory else "none",
    }


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--game-root")
    ap.add_argument("--steam-root")
    ap.add_argument("--scripts-dir", help="unpacked fallback snapshot")
    ap.add_argument("--scripts-zip", help="explicit official source bundle")
    ap.add_argument("--snapshot", action="store_true", help="choose the supplied unpacked snapshot")
    ap.add_argument("--json", action="store_true")
    args = ap.parse_args()
    try:
        source = resolve_source(args.game_root, args.scripts_zip, args.scripts_dir, args.snapshot, args.steam_root)
    except (ValueError, OSError) as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        return 2
    root, bundle = source["game_root"], source["scripts_zip"]
    steam = derive_steam_root(root) if root else None
    workshop = steam / "steamapps/workshop/content/322330" if steam else None
    result = {k: str(v) if isinstance(v, Path) else v for k, v in source.items()}
    result.update(
        scripts_zip_size=bundle.stat().st_size if bundle else None,
        mods_dir=str(root / "mods") if root and (root / "mods").is_dir() else None,
        workshop_dir=str(workshop) if workshop and workshop.is_dir() else None,
    )
    if args.json:
        print(json.dumps(result, ensure_ascii=False, indent=2))
    else:
        for k, v in result.items():
            print(f"{k}: {v}")
    if not bundle:
        print("HINT: unverified snapshot" if source["scripts_dir"] else "HINT: no Lua source available", file=sys.stderr)
    return 0


if __name__ == "__main__":
    configure_stdio()
    raise SystemExit(main())
