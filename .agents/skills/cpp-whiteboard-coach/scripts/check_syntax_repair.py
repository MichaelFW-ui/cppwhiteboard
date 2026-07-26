#!/usr/bin/env python3
"""Run compiler syntax checking on a derived repair without executing hidden tests."""

from __future__ import annotations

import argparse
import json
import subprocess
from pathlib import Path

from common import find_compiler, infer_project_root


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--session", required=True)
    parser.add_argument("--attempt", type=int, required=True)
    parser.add_argument("--project-root", type=Path, default=infer_project_root())
    parser.add_argument("--compiler")
    args = parser.parse_args()

    root = args.project_root.resolve()
    session_dir = root / ".whiteboard" / "sessions" / args.session
    repair_dir = root / ".whiteboard" / "repairs" / args.session
    source = repair_dir / f"attempt-{args.attempt}-syntax-repaired.cpp"
    problem = json.loads((session_dir / "problem.json").read_text(encoding="utf-8"))
    if not source.is_file():
        raise FileNotFoundError(source)
    compiler = find_compiler(args.compiler)
    command = [
        compiler,
        f"-std={problem['standard']}",
        "-Wall",
        "-Wextra",
        "-Wpedantic",
        "-Wconversion",
        "-Wshadow",
        "-Werror=return-type",
        "-fsyntax-only",
        str(source),
    ]
    result = subprocess.run(command, text=True, capture_output=True, check=False)
    print(" ".join(command))
    if result.stdout:
        print(result.stdout, end="")
    if result.stderr:
        print(result.stderr, end="")
    return result.returncode


if __name__ == "__main__":
    raise SystemExit(main())
