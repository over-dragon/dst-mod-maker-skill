#!/usr/bin/env python3
"""Locate the first likely DST load/runtime failure in one log. Read-only."""
import argparse
from collections import deque
import json
from pathlib import Path
import re
import sys

from locate_scripts import configure_stdio

# Prefer an earlier explicit failure to a downstream traceback. Don't rely on
# matching a mod name on the same line as the traceback.
MARKERS = (
    ("modinfo", re.compile(r"Error loading mod:|Old API!\s*\(mod:", re.I)),
    ("modimport", re.compile(r"Error in modimport:", re.I)),
    ("mod_load", re.compile(r"Error loading mod!|error calling (?:mod|prefab|component)\w* in mod ", re.I)),
    ("runtime", re.compile(r"\bLUA ERROR(?:\s+stack traceback:|\s*:)|\bLUA ERROR\s*$", re.I)),
    ("server", re.compile(r"\[Error\]\s*Server failed to start!", re.I)),
    ("test", re.compile(r"^(?:\[[^\]]*\]:?\s*)*QA_FAIL\b")),
)


def first_issue(lines, start, before, after):
    context = deque(maxlen=before)
    records = []
    finding = None
    for number, line in enumerate(lines, 1):
        if number < start:
            continue
        record = {"line": number, "text": line.rstrip("\r\n")}
        if finding:
            if number > finding["line"] + after:
                finding["more_lines"] = True
                break
            records.append(record)
            continue
        kind = next((name for name, rx in MARKERS if rx.search(line)), None)
        if kind:
            records = [*context, record]
            finding = {"kind": kind, "line": number, "context": records, "more_lines": False}
        else:
            context.append(record)
    return finding


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("log", type=Path)
    ap.add_argument("--start", type=int, default=1, help="first line of the run to inspect (1-based)")
    ap.add_argument("--before", type=int, default=6)
    ap.add_argument("--after", type=int, default=45)
    ap.add_argument("--json", action="store_true")
    args = ap.parse_args()
    if args.start < 1 or min(args.before, args.after) < 0:
        ap.error("invalid start or context length")
    try:
        with args.log.open(encoding="utf-8-sig", errors="replace") as lines:
            issue = first_issue(lines, args.start, args.before, args.after)
    except OSError as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        return 2
    if args.json:
        print(json.dumps({"log": str(args.log), "start": args.start, "first_issue": issue}, ensure_ascii=False))
    elif issue:
        print(f"{args.log}:{issue['line']} [{issue['kind']}]")
        for row in issue["context"]:
            print(f"{row['line']}: {row['text']}")
        if issue["more_lines"]:
            print("# More lines follow. Increase --after for longer stacks.")
    else:
        print("No recognized marker in this range. This does not prove the run passed.")
    return 1 if issue else 0


if __name__ == "__main__":
    configure_stdio()
    raise SystemExit(main())
