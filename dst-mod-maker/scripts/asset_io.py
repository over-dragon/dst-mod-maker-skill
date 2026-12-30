"""Shared I/O for resource commands. Never extract arbitrary ZIPs to disk."""
import io
import os
import sys
import zipfile
from pathlib import Path, PureWindowsPath

from locate_scripts import configure_stdio


def cli(main):
    configure_stdio()
    try:
        raise SystemExit(main())
    except Exception as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        raise SystemExit(1)


def publish_files(files):
    paths = [Path(p) for p in files]
    if len({str(p.resolve()).casefold() for p in paths}) != len(paths):
        raise ValueError("duplicate output paths")
    for path in paths:
        if os.path.lexists(path):
            raise FileExistsError(f"output already exists: {path}")
    written = []
    try:
        for path, data in zip(paths, files.values()):
            path.parent.mkdir(parents=True, exist_ok=True)
            with path.open("xb") as out:
                written.append(path)
                out.write(data)
    except BaseException:
        for path in written:
            path.unlink(missing_ok=True)
        raise


def _validate(name, seen):
    if (not name or "\\" in name or ":" in name or "\0" in name or
            PureWindowsPath(name).anchor or any(x in ("", ".", "..") for x in name.split("/"))
            or name.casefold() in seen):
        raise ValueError(f"unsafe or duplicate ZIP member: {name!r}")
    seen.add(name.casefold())


def read_zip(path):
    result, seen = {}, set()
    with zipfile.ZipFile(path) as z:
        entries = z.infolist()
        if len(entries) > 16384 or sum(i.file_size for i in entries) > 512 * 1024**2:
            raise ValueError("ZIP exceeds 16K entries or 512 MiB expanded")
        for i in entries:
            if not i.is_dir():
                _validate(i.filename, seen)
                result[i.filename] = z.read(i)
    return result


def zip_bytes(files):
    buf, seen = io.BytesIO(), set()
    with zipfile.ZipFile(buf, "w") as z:
        for name, data in sorted(files.items()):
            _validate(name, seen)
            z.writestr(zipfile.ZipInfo(name), data, compress_type=zipfile.ZIP_DEFLATED)
    return buf.getvalue()
