#!/usr/bin/env python3
"""Create a drill only from an intact, successfully verified problem package."""

from __future__ import annotations

import argparse
import json
import re
import shutil
from datetime import datetime
from pathlib import Path

from common import infer_project_root, sha256_file


def render_prompt(problem: dict, session_id: str) -> str:
    lines = [
        f"# {problem['title']}",
        "",
        f"- Session: `{session_id}`",
        f"- Difficulty: `{problem['difficulty']}`",
        f"- Time limit: `{problem['time_limit_minutes']} minutes`",
        f"- Language standard: `{problem['standard']}`",
        "- Environment: no IDE completion, AI help, compiler, linter, or test run before submission lock",
        "",
        "## 题目",
        "",
        str(problem["prompt"]).strip(),
        "",
        "## 约束",
        "",
    ]
    lines.extend(f"- {item}" for item in problem["constraints"])
    lines.extend(["", "## 示例", ""])
    for index, example in enumerate(problem["examples"], start=1):
        lines.extend(
            [
                f"### 示例 {index}",
                "",
                "输入：",
                "",
                "```text",
                str(example["input"]).rstrip("\n"),
                "```",
                "",
                "输出：",
                "",
                "```text",
                str(example["output"]).rstrip("\n"),
                "```",
            ]
        )
        if example.get("explanation"):
            lines.extend(["", str(example["explanation"]).strip()])
        lines.append("")
    lines.extend(
        [
            "## 提交前白板自检",
            "",
            "- [ ] 接口、输入输出和返回类型一致",
            "- [ ] 数据表示在读取、计算、写回时一致",
            "- [ ] 空输入、最小输入和边界输入走查过",
            "- [ ] 所有控制流都有明确结果",
            "- [ ] 写出时间复杂度和空间复杂度",
            "",
        ]
    )
    return "\n".join(lines)


def verify_package(package: Path) -> dict:
    verification_path = package / "verification.json"
    if not verification_path.is_file():
        raise ValueError("verified package has no verification.json")
    verification = json.loads(verification_path.read_text(encoding="utf-8"))
    if verification.get("status") != "PASS":
        raise ValueError("problem verification status is not PASS")
    artifacts = verification.get("artifacts")
    if not isinstance(artifacts, dict) or not artifacts:
        raise ValueError("verification has no artifact hashes")
    for relative, expected in artifacts.items():
        path = package / relative
        if not path.is_file():
            raise ValueError(f"verified artifact is missing: {relative}")
        actual = sha256_file(path)
        if actual != expected:
            raise ValueError(f"verified artifact changed after verification: {relative}")
    return verification


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("package", type=Path)
    parser.add_argument("--project-root", type=Path, default=infer_project_root())
    parser.add_argument("--session-id")
    args = parser.parse_args()

    package = args.package.resolve()
    verification = verify_package(package)
    problem = json.loads((package / "problem.json").read_text(encoding="utf-8"))
    stamp = datetime.now().strftime("%Y%m%d-%H%M%S")
    session_id = args.session_id or f"{stamp}-{problem['id']}"
    if not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9._-]*", session_id):
        raise ValueError("invalid session id")

    root = args.project_root.resolve()
    session_dir = root / ".whiteboard" / "sessions" / session_id
    session_dir.mkdir(parents=True, exist_ok=False)
    shutil.copy2(package / "problem.json", session_dir / "problem.json")
    shutil.copy2(package / "test-manifest.json", session_dir / "test-manifest.json")
    shutil.copytree(package / "tests", session_dir / "tests")
    (session_dir / "source-verification.json").write_text(
        json.dumps(
            {
                "check_id": verification["check_id"],
                "created_at": verification["created_at"],
                "problem_id": verification["problem_id"],
                "simple_count": verification["simple_count"],
                "extreme_count": verification["extreme_count"],
            },
            ensure_ascii=False,
            indent=2,
        )
        + "\n",
        encoding="utf-8",
    )
    (session_dir / "prompt.md").write_text(
        render_prompt(problem, session_id), encoding="utf-8"
    )
    (session_dir / "answer.cpp").write_text(
        "// Transcribe the locked whiteboard answer here without pre-evaluation repairs.\n",
        encoding="utf-8",
    )
    print(session_dir)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
