#!/usr/bin/env python3
"""Create an auditable derived source for minimal AI syntax repair."""

from __future__ import annotations

import argparse
import json
import shutil
from datetime import datetime
from pathlib import Path

from common import infer_project_root, sha256_file


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--session", required=True)
    parser.add_argument("--attempt", type=int, required=True)
    parser.add_argument("--project-root", type=Path, default=infer_project_root())
    args = parser.parse_args()
    if args.attempt < 1:
        raise ValueError("attempt must be positive")

    root = args.project_root.resolve()
    report_path = root / ".whiteboard" / "reports" / args.session / f"attempt-{args.attempt}.json"
    source_path = root / ".whiteboard" / "submissions" / args.session / f"attempt-{args.attempt}.cpp"
    if not report_path.is_file() or not source_path.is_file():
        raise FileNotFoundError("original report or frozen submission is missing")
    report = json.loads(report_path.read_text(encoding="utf-8"))
    if report.get("status") != "COMPILE_ERROR":
        raise ValueError("syntax repair is only available for a COMPILE_ERROR attempt")

    repair_dir = root / ".whiteboard" / "repairs" / args.session
    repair_dir.mkdir(parents=True, exist_ok=True)
    repaired_path = repair_dir / f"attempt-{args.attempt}-syntax-repaired.cpp"
    metadata_path = repair_dir / f"attempt-{args.attempt}-repair.json"
    if repaired_path.exists() or metadata_path.exists():
        raise FileExistsError("repair workspace already exists; preserve the existing audit trail")
    shutil.copy2(source_path, repaired_path)
    metadata = {
        "status": "draft",
        "created_at": datetime.now().astimezone().isoformat(timespec="seconds"),
        "session": args.session,
        "parent_attempt": args.attempt,
        "original_submission": str(source_path.relative_to(root)),
        "original_sha256": sha256_file(source_path),
        "repaired_source": str(repaired_path.relative_to(root)),
        "changes": [],
        "assumptions": [],
    }
    metadata_path.write_text(
        json.dumps(metadata, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
    )
    print(repaired_path)
    print(metadata_path)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
