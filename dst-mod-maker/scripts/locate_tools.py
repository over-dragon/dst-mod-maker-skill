#!/usr/bin/env python3
"""Locate local Don't Starve Mod Tools and optional asset dependencies without launching them."""
import argparse
import importlib.util
import json
import os
import shutil
import subprocess
import sys
import tempfile
from contextlib import contextmanager
from pathlib import Path

from asset_io import cli
from locate_scripts import steam_roots, find_game_root

TOOLS = {
    "designer": "FMOD_Designer/fmod_designercl.exe",
    "texture": "tools/bin/TextureConverter.exe",
    "python27": "buildtools/windows/Python27/python.exe",
    "image_build": "compiler_scripts/image_build.py",
    "buildanimation": "tools/scripts/buildanimation.py",
    "scml": "scml.exe",
    "shader": "tools/bin/ShaderCompiler.exe",
}


def find_tools(root=None):
    explicit = root or os.environ.get("DST_MOD_TOOLS")
    if explicit:
        candidates = [Path(explicit).expanduser()]
    else:
        folder = "Don't Starve Mod Tools"
        game = find_game_root()
        candidates = ([game.parent / folder] if game else []) + [
            path / "steamapps/common" / folder for path in steam_roots()]
    best = dict.fromkeys(["root", *TOOLS])
    for directory in candidates:
        for base in (directory / "mod_tools", directory):
            if not base.is_dir():
                continue
            found = {k: (base / v).resolve() for k, v in TOOLS.items() if (base / v).is_file()}
            if len(found) > sum(bool(best[k]) for k in TOOLS):
                best.update(dict.fromkeys(TOOLS))
                best.update(found, root=base.resolve())
    if explicit and not best["root"]:
        raise ValueError(f"no known Mod Tools found at {explicit}")
    ffmpeg = os.environ.get("FFMPEG_BINARY") or shutil.which("ffmpeg")
    if not ffmpeg:
        spec = importlib.util.find_spec("imageio_ffmpeg")
        if spec and spec.origin:
            folder = Path(spec.origin).parent / "binaries"
            ffmpeg = next((f for f in sorted(folder.glob("ffmpeg-*"))
                           if f.is_file() and os.access(f, os.X_OK)), None)
    best["ffmpeg"] = Path(ffmpeg).resolve() if ffmpeg and Path(ffmpeg).is_file() else None
    return best


@contextmanager
def _child_error_mode():
    # The child inherits the Windows error mode at process creation.
    if os.name != "nt":
        yield
        return
    import ctypes
    kernel = ctypes.WinDLL("kernel32")
    original = kernel.GetErrorMode()
    kernel.SetErrorMode(original | 0x0001 | 0x0002 | 0x8000)
    try:
        yield
    finally:
        kernel.SetErrorMode(original)


def run_tool(command, cwd, timeout=120):
    argv = [str(arg) for arg in command]
    exe = Path(argv[0])
    if not exe.is_absolute() or not exe.is_file():
        raise ValueError(f"missing executable or non-absolute path: {exe}")
    cwd = Path(cwd).resolve()
    with tempfile.TemporaryDirectory(dir=cwd, prefix="tmp_") as scratch:
        env = {k: v for k, v in os.environ.items() if not k.upper().startswith("PYTHON")}
        env.update(TEMP=scratch, TMP=scratch, TMPDIR=scratch, PYTHONDONTWRITEBYTECODE="1",
                   PYTHONNOUSERSITE="1")
        with _child_error_mode():
            proc = subprocess.Popen(argv, cwd=cwd, env=env, stdin=subprocess.DEVNULL,
                                    stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                                    creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
        with proc:
            try:
                output = proc.communicate(timeout=timeout)[0].decode("utf-8", "replace")
            except subprocess.TimeoutExpired:
                proc.kill()
                proc.communicate()
                raise ValueError(f"{exe.name} timed out after {timeout}s")
        if proc.returncode:
            status = proc.returncode & 0xffffffff
            detail = " (access violation)" if status == 0xc0000005 else ""
            raise ValueError(f"{exe.name} failed 0x{status:08X}{detail}\n{output[-2000:]}")
        return output


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--tools-root")
    parser.add_argument("--json", action="store_true")
    args = parser.parse_args()
    result = find_tools(args.tools_root)
    version = result["root"] and result["root"].parent / "version.txt"
    result.update(version=version.read_text(encoding="utf-8-sig").strip()
                  if version and version.is_file() else None,
                  python=sys.version.split()[0], pillow=bool(importlib.util.find_spec("PIL")))
    if args.json:
        print(json.dumps(result, ensure_ascii=False, indent=2, default=str))
    else:
        for key, value in result.items():
            print(f"{key}: {value if value is not None else 'missing'}")


if __name__ == "__main__":
    cli(main)
