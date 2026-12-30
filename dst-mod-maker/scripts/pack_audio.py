#!/usr/bin/env python3
"""Inspect PCM WAVs, author FMOD Designer 4 projects, or build DST sound packs."""
import argparse
import json
import re
import struct
import tempfile
import xml.etree.ElementTree as ET
from pathlib import Path

from asset_io import cli, publish_files
from locate_tools import find_tools, run_tool


def wave_parts(data, name):
    """Read integer PCM directly, including 24-bit audio on Python without audioop."""
    if (len(data) < 12 or data[:4] != b"RIFF" or data[8:12] != b"WAVE"
            or struct.unpack_from("<I", data, 4)[0] + 8 != len(data)):
        raise ValueError(f"{name}: invalid or truncated RIFF/WAVE")
    chunks = {}
    pos = 12
    while pos < len(data):
        if pos + 8 > len(data):
            raise ValueError(f"{name}: truncated WAV chunk header")
        kind, length = struct.unpack_from("<4sI", data, pos)
        pos += 8
        if pos + length > len(data):
            raise ValueError(f"{name}: truncated WAV chunk")
        if kind in (b"fmt ", b"data"):
            if kind in chunks:
                raise ValueError(f"{name}: duplicate WAV chunk {kind!r}")
            chunks[kind] = memoryview(data)[pos:pos + length]
        pos += length + (length & 1)
    fmt, pcm = chunks.get(b"fmt ", b""), chunks.get(b"data", b"")
    if len(fmt) < 16 or not pcm:
        raise ValueError(f"{name}: missing format or empty audio")
    codec, channels, rate, byte_rate, align, bits = struct.unpack_from("<HHIIHH", fmt)
    if codec == 0xfffe and len(fmt) >= 40:  # WAVE_FORMAT_EXTENSIBLE
        if fmt[24:40] == bytes.fromhex("0100000000001000800000aa00389b71"):
            codec = 1
    if codec != 1 or channels not in (1, 2) or bits not in (8, 16, 24, 32):
        raise ValueError(f"{name}: expected mono/stereo 8/16/24/32-bit integer PCM")
    if (not rate or align != channels * (bits // 8) or byte_rate != rate * align
            or len(pcm) % align):
        raise ValueError(f"{name}: invalid sample rate, alignment or partial sample")
    return channels, rate, bits, pcm


def inspect_wav(data, name):
    channels, rate, bits, pcm = wave_parts(data, name)
    if bits == 8:
        peak = max(128 - min(pcm), max(pcm) - 128)
    elif bits == 24:
        peak = max(abs(int.from_bytes(chunk, "little", signed=True))
                   for chunk, in struct.iter_unpack("<3s", pcm))
    else:
        fmt_code = "<h" if bits == 16 else "<i"
        peak = max(abs(value) for value, in struct.iter_unpack(fmt_code, pcm))
    frames = len(pcm) // (channels * (bits // 8))
    return dict(file=str(name), channels=channels, rate_hz=rate, bits=bits,
                frames=frames, seconds=frames / rate, peak=peak / (1 << (bits - 1)))


def as_pcm16(data, name):
    """Make a fresh PCM16 copy without resampling, gain changes or auxiliary chunks."""
    channels, rate, bits, pcm = wave_parts(data, name)
    width = bits // 8
    output = bytearray(len(pcm) // width * 2)
    if bits == 8:  # WAV 8-bit samples are unsigned
        output[1::2] = bytes(sample ^ 128 for sample in pcm)
    else:
        output[0::2] = pcm[width - 2::width].tobytes()
        output[1::2] = pcm[width - 1::width].tobytes()
    align = channels * 2
    header = struct.pack("<4sI8sIHHIIHH4sI", b"RIFF", 36 + len(output), b"WAVEfmt ",
                         16, 1, channels, rate, rate * align, align, 16, b"data", len(output))
    return header + output


def identifier(value):
    if (not re.fullmatch(r"[A-Za-z0-9_][A-Za-z0-9_-]{0,62}", value or "")
            or re.fullmatch(r"CON|PRN|AUX|NUL|COM[1-9]|LPT[1-9]", value, re.I)):
        raise ValueError(f"invalid audio identifier: {value!r} (use ASCII letters, digits, _ or -)")
    return value


def read_waves(paths):
    files, metadata, names = {}, [], set()
    for path in paths:
        if path.suffix.lower() != ".wav":
            raise ValueError(f"expected a .wav file: {path}")
        stem = identifier(path.stem)
        if stem.casefold() in names:
            raise ValueError(f"duplicate event: {stem}")
        names.add(stem.casefold())
        data = path.read_bytes()
        metadata.append(inspect_wav(data, path))
        files[stem + ".wav"] = data
    return files, metadata


def make_project(name, group, filenames):
    root = ET.Element("project", version="4.44.07")
    ET.SubElement(root, "name").text = identifier(name)
    bank = ET.SubElement(root, "soundbank")
    ET.SubElement(bank, "name").text = name
    events = ET.Element("eventgroup")
    ET.SubElement(events, "name").text = identifier(group)
    for filename in filenames:
        stem = Path(filename).stem
        wave = ET.SubElement(bank, "waveform")
        ET.SubElement(wave, "filename").text = filename
        definition = ET.SubElement(root, "sounddef")
        ET.SubElement(definition, "name").text = stem
        wave = ET.SubElement(definition, "waveform")
        ET.SubElement(wave, "filename").text = filename
        ET.SubElement(wave, "soundbankname").text = name
        event = ET.SubElement(events, "event")
        ET.SubElement(event, "name").text = stem
        layer = ET.SubElement(event, "layer")
        ET.SubElement(layer, "name").text = "layer00"
        ET.SubElement(ET.SubElement(layer, "sound"), "name").text = stem
    root.append(events)
    return root


def wav_path(value):
    parts = value.replace("\\", "/").split("/")
    if not parts[-1].lower().endswith(".wav"):
        raise ValueError(f"expected relative .wav path: {value!r}")
    for segment in [*parts[:-1], parts[-1][:-4]]:
        identifier(segment)
    return "/".join(parts)


def read_project(path, source):
    """Stage only local WAVs for a trusted, self-contained Designer 4 project."""
    text = path.read_bytes().decode("utf-8-sig")
    if "<!" in text or "\0" in text:
        raise ValueError("expected plain Designer XML without DTD, entities or declarations")
    root = ET.fromstring(text)
    if root.tag != "project":
        raise ValueError("expected an FMOD Designer <project>")
    files, metadata = {}, []
    source = (source or path.parent).resolve(strict=True)
    for elem in root.iter():
        tag = elem.tag.lower()
        if "command" in tag or tag in ("simpleevent", "include", "plugin", "templatefile"):
            raise ValueError(f"unsupported Designer project tag: {tag}")
        if any(re.search(r'[:/\\]|[.][.]', value) for value in elem.attrib.values()):
            raise ValueError(f"unsupported path in attributes of {tag}")
        value = (elem.text or "").strip()
        if tag == "filename":
            filename = wav_path(value)
            elem.text = filename
            if filename in files:
                continue
            p = (source / filename).resolve(strict=True)
            if source not in p.parents:
                raise ValueError(f"source escapes WAV root: {filename}")
            data = p.read_bytes()
            metadata.append(inspect_wav(data, p))
            files[filename] = data
        elif tag in ("sourcedirectory", "audiosourcedirectory", "builddirectory"):
            elem.text = "."
        elif re.search(r'[:/\\]|[.][.]', value):
            raise ValueError(f"unsupported path or reference in {tag}: {value!r}")
    return root, files, metadata


def manifest(root, files):
    project = identifier(root.findtext("name"))
    banks, events = {}, []

    def collect(node, prefix):
        for group in node.findall("eventgroup"):
            collect(group, prefix + "/" + identifier(group.findtext("name")))
        for event in node.findall("event"):
            if event.find("layer/sound/name") is None:
                raise ValueError("expected a waveform-backed event with a sound layer")
            events.append(prefix + "/" + identifier(event.findtext("name")))

    collect(root, project)
    for bank in root.findall("soundbank"):
        name = identifier(bank.findtext("name"))
        keys = [wave.findtext("filename") for wave in bank.findall("waveform")]
        if name in banks or not keys or any(key not in files for key in keys):
            raise ValueError(f"duplicate, empty or incomplete bank: {name}")
        banks[name] = keys
    for group in (banks, events, files):
        if not group or len(set(k.casefold() for k in group)) != len(group):
            raise ValueError("missing or duplicate bank, event or WAV")
    for wave in root.findall(".//sounddef/waveform"):
        if wave.findtext("filename") not in banks.get(wave.findtext("soundbankname"), []):
            raise ValueError("sound definition references an unknown bank or waveform")
    return project, banks, events


def string_table(data, count, relative=False):
    base = count * 4
    if count < 1 or base >= len(data):
        raise ValueError("invalid string table")
    result = []
    for offset, in struct.iter_unpack("<I", data[:base]):
        if relative:
            offset += base
        end = data.find(b"\0", offset)
        if offset < base or end < 0:
            raise ValueError("truncated string table")
        result.append(data[offset:end].decode("utf-8", errors="replace"))
    return result


def inspect_fsb(data):
    if data[:4] != b"FSB5" or len(data) < 60:
        raise ValueError("expected FMOD Designer FSB5")
    version, count, headers, names, payload = struct.unpack_from("<5I", data, 4)
    start = (60 if version == 1 else 64) + headers
    if (version not in (0, 1) or not count or headers < count * 8 or not payload
            or start + names + payload != len(data)):
        raise ValueError("empty or truncated FSB5")
    bank_names = string_table(data[start:start + names], count) if names else []
    return dict(samples=count, names=bank_names)


def chunks(data):
    pos = 0
    while pos < len(data):
        if pos + 8 > len(data):
            raise ValueError("truncated FEV chunk header")
        key, length = struct.unpack_from("<4sI", data, pos)
        pos += 8
        if pos + length > len(data):
            raise ValueError("truncated FEV chunk")
        yield key, data[pos:pos + length]
        pos += length + (length & 1)


def inspect_fev(data):
    if (data[:4] != b"RIFF" or data[8:12] != b"FEV "
            or struct.unpack_from("<I", data, 4)[0] + 8 != len(data)):
        raise ValueError("invalid RIFF/FEV")
    project = next((v[4:] for k, v in chunks(data[12:]) if k == b"LIST" and v[:4] == b"PROJ"), b"")
    fields = dict(chunks(project))
    prop, table = fields.get(b"PROP", b""), fields.get(b"STRR", b"")
    if len(prop) < 6 or len(table) < 4 or not fields.get(b"LGCY"):
        raise ValueError("missing FEV project or strings")
    length = struct.unpack_from("<I", prop)[0]
    if length < 2 or length > len(prop) - 4 or prop[3 + length] != 0:
        raise ValueError("invalid FEV project name")
    name = prop[4:3 + length].decode("utf-8")
    count = struct.unpack_from("<I", table)[0]
    # FEV offsets are relative to the first character, FSB offsets to the index.
    return dict(project=name, strings=string_table(table[4:], count, relative=True))


def validated_outputs(directory, project, banks, events):
    report = (directory / (project + ".txt")).read_text("utf-8-sig", errors="replace")
    event_part = report.partition("# Events")[2].partition("# Groups")[0]
    paths = [project + suffix.rstrip() for suffix in re.findall(
        r"^Name[ \t]*:[ \t]*(/[^\r\n]+)", event_part, re.M)]
    if sorted(paths) != sorted(events):
        raise ValueError(f"Designer event report mismatch: {paths!r}, expected {events!r}")
    fev = (directory / (project + ".fev")).read_bytes()
    info = inspect_fev(fev)
    if (info["project"] != project or
            any(part not in info["strings"] for path in paths for part in path.split("/")[1:])):
        raise ValueError("FEV project or event strings do not match the report")
    result = {project + ".fev": fev}
    for bank, files in banks.items():
        fsb = (directory / (bank + ".fsb")).read_bytes()
        meta = inspect_fsb(fsb)
        if (bank.encode() + b"\0" not in fev or meta["samples"] != len(files)
                or sorted(meta["names"]) != sorted(Path(f).stem for f in files)):
            raise ValueError(f"bank {bank}: wrong sample list or missing FEV reference")
        result[bank + ".fsb"] = fsb
    return result


def compile_project(exe, project, xml, files, banks, events, generated):
    with tempfile.TemporaryDirectory(prefix="dst_audio_") as tmp:
        cwd = Path(tmp)
        for filename, data in files.items():
            dst = cwd / "audio" / filename
            dst.parent.mkdir(parents=True, exist_ok=True)
            dst.write_bytes(data)
        out = cwd / "out"
        out.mkdir()
        (cwd / "input.fdp").write_bytes(xml)
        args = [exe, "-pc", "-k", "-K", "-p", "-a", "audio", "-b", "out"]
        if generated:
            args += ["-c", "pcm"]
        log = run_tool([*args, "input.fdp"], cwd)
        if re.search(r"^(?:FAIL|Error|Critical)\b|Build failed", log, re.I | re.M):
            raise ValueError(f"Designer build failed\n{log[-1500:]}")
        try:
            return validated_outputs(out, project, banks, events)
        except (ValueError, OSError) as exc:
            raise ValueError(f"incomplete Designer build: {exc}\n{log[-1500:]}") from exc


def lua_lines(pack, events):
    lines = []
    for filename in pack:
        kind = "SOUNDPACKAGE" if filename.endswith(".fev") else "FILE"
        lines.append(f'Asset("{kind}", "sound/{filename}"),')
    return lines + [f'inst.SoundEmitter:PlaySound("{event}")' for event in events]


def execute(args):
    paths = args.inputs
    if args.action == "inspect":
        return dict(waves=[inspect_wav(p.read_bytes(), p) for p in paths])
    existing = len(paths) == 1 and paths[0].suffix.lower() == ".fdp"
    if existing:
        if args.action != "build" or not args.trust_project:
            raise ValueError("use build --trust-project only with a trusted .fdp")
        if args.name or args.group:
            raise ValueError("an existing .fdp supplies its own name and groups")
        root, files, waves = read_project(paths[0], args.wav_root)
    else:
        if not args.name:
            raise ValueError("--name is required when creating events from WAVs")
        if args.action == "build" and (args.trust_project or args.wav_root):
            raise ValueError("--trust-project and --wav-root require one .fdp")
        files, waves = read_waves(paths)
        root = make_project(args.name, args.group or "sfx", files)
    project, banks, events = manifest(root, files)
    if args.pcm16:
        files = {key: as_pcm16(data, key) for key, data in files.items()}
    elif not existing and (len(set(w["bits"] for w in waves)) > 1 or waves[0]["bits"] == 32):
        raise ValueError("Designer PCM banks need one bit depth (8, 16 or 24); "
                         "pass --pcm16 to convert copies of these WAVs")
    if hasattr(ET, "indent"):
        ET.indent(root)
    xml = ET.tostring(root, encoding="utf-8")
    result = dict(project=project, events=events, waves=waves, pcm16=args.pcm16)
    if args.action == "project":
        output = args.output
        pack = {project + ".fdp": xml, **files}
    else:
        exe = find_tools(args.tools_root)["designer"]
        if not exe:
            raise ValueError("missing fmod_designercl.exe; use --tools-root or create a project offline")
        output = args.output / "sound"
        if output.resolve().parent != args.output.resolve():
            raise ValueError("sound directory escapes output root")
        pack = compile_project(exe, project, xml, files, banks, events, not existing)
        result.update(designer=str(exe), lua=lua_lines(pack, events))
    targets = {output / key: data for key, data in pack.items()}
    publish_files(targets)
    result["outputs"] = [str(p) for p in targets]
    return result


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="action", required=True)
    for action, description in (
            ("inspect", "inspect integer PCM WAVs"),
            ("project", "author a self-contained FDP and copy WAVs"),
            ("build", "compile WAVs or a trusted FDP into a mod's sound directory")):
        p = commands.add_parser(action, help=description, description=description)
        p.add_argument("inputs", type=Path, nargs="+")
        p.add_argument("--json", action="store_true")
        if action != "inspect":
            p.add_argument("--pcm16", action="store_true",
                           help="convert copies to 16-bit PCM, dropping cue and loop metadata")
            p.add_argument("--name", help="project and bank name (required for WAV inputs)")
            p.add_argument("--group", help="event group (default: sfx)")
            p.add_argument("-o", "--output", type=Path, required=True,
                           help="project directory" if action == "project" else "mod root directory")
        if action == "build":
            p.add_argument("--tools-root", type=Path)
            p.add_argument("--trust-project", action="store_true", help="allow a trusted Designer 4 FDP")
            p.add_argument("--wav-root", type=Path, help="optional WAV root for that FDP")
    args = parser.parse_args(argv)
    result = execute(args)
    if args.json:
        print(json.dumps(result, indent=2, ensure_ascii=False))
        return
    for w in result["waves"]:
        print("{file}: {rate_hz} Hz, {channels} ch, {bits} bit, {seconds:.3f} s, peak {peak:.4f}".format(**w))
    if result.get("pcm16"):
        print("Used PCM16 copies without cue/loop metadata")
    for key in ("outputs", "events", "lua"):
        for line in result.get(key, []):
            print(line)


if __name__ == "__main__":
    cli(main)
