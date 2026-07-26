#!/usr/bin/env python3
"""Compile a locked answer and run verified simple and upper-bound test groups."""

from __future__ import annotations

import argparse
import difflib
import json
import shlex
import shutil
from datetime import datetime
from pathlib import Path

from common import (
    compile_cpp,
    compiler_command,
    fence,
    find_compiler,
    infer_project_root,
    outputs_equal,
    run_program,
    sha256_bytes,
    sha256_file,
)


def next_attempt(directory: Path) -> int:
    values = []
    if directory.exists():
        for path in directory.glob("attempt-*.json"):
            try:
                values.append(int(path.stem.split("-")[1]))
            except (IndexError, ValueError):
                continue
    return max(values, default=0) + 1


def sanitizer_clean(stderr: str) -> bool:
    markers = ("runtime error:", "AddressSanitizer", "UndefinedBehaviorSanitizer")
    return not any(marker in stderr for marker in markers)


def verify_test_artifacts(session_dir: Path, manifest: dict) -> None:
    cases = manifest.get("cases")
    if not isinstance(cases, list) or not cases:
        raise ValueError("test manifest has no cases")
    for case in cases:
        for field, hash_field in (("input", "input_sha256"), ("output", "output_sha256")):
            path = session_dir / case[field]
            if not path.is_file():
                raise ValueError(f"test artifact is missing: {case[field]}")
            if sha256_file(path) != case[hash_field]:
                raise ValueError(f"test artifact changed after verification: {case[field]}")


def compile_answer(
    compiler: str,
    source: Path,
    output: Path,
    standard: str,
    sanitized: bool,
) -> dict:
    command = compiler_command(compiler, source, output, standard, sanitized=sanitized)
    return compile_cpp(command)


def run_case(
    case: dict,
    session_dir: Path,
    sanitized_exe: Path,
    optimized_exe: Path,
    problem: dict,
) -> dict:
    input_text = (session_dir / case["input"]).read_text(encoding="utf-8")
    expected = (session_dir / case["output"]).read_text(encoding="utf-8")
    sanitized = run_program(
        [str(sanitized_exe)], input_text, int(problem["verification_timeout_ms"])
    )
    optimized = run_program(
        [str(optimized_exe)], input_text, int(problem["timeout_ms"])
    )
    sanitized_ok = (
        not sanitized["timed_out"]
        and sanitized["returncode"] == 0
        and sanitizer_clean(sanitized["stderr"])
        and outputs_equal(sanitized["stdout"], expected, problem["output_mode"])
    )
    optimized_ok = (
        not optimized["timed_out"]
        and optimized["returncode"] == 0
        and outputs_equal(optimized["stdout"], expected, problem["output_mode"])
    )
    result = {
        "category": case["category"],
        "name": case["name"],
        "passed": sanitized_ok and optimized_ok,
        "input": case["input"],
        "output": case["output"],
        "input_sha256": case["input_sha256"],
        "expected_sha256": case["output_sha256"],
        "actual_sha256": sha256_bytes(optimized["stdout"].encode()),
        "metrics": case.get("metrics", {}),
        "sanitized": {
            "passed": sanitized_ok,
            "returncode": sanitized["returncode"],
            "timed_out": sanitized["timed_out"],
            "elapsed_ms": sanitized["elapsed_ms"],
            "stderr": sanitized["stderr"],
        },
        "optimized": {
            "passed": optimized_ok,
            "returncode": optimized["returncode"],
            "timed_out": optimized["timed_out"],
            "elapsed_ms": optimized["elapsed_ms"],
            "stderr": optimized["stderr"],
        },
    }
    if not result["passed"]:
        result["failure_preview"] = {
            "input": input_text[:12000],
            "expected": expected[:12000],
            "sanitized_stdout": sanitized["stdout"][:12000],
            "optimized_stdout": optimized["stdout"][:12000],
        }
    return result


def markdown_report(record: dict) -> str:
    problem = record["problem_title"]
    repaired = record["variant"] == "syntax-repaired"
    title_suffix = "（语法修正后估分）" if repaired else ""
    simple_display = (
        f"{record['summary']['simple']['passed']}/{record['summary']['simple']['total']}"
        if record["compilation_succeeded"]
        else "未运行（编译失败）"
    )
    extreme_display = (
        f"{record['summary']['extreme']['passed']}/{record['summary']['extreme']['total']}"
        if record["compilation_succeeded"]
        else "未运行（编译失败）"
    )
    lines = [
        f"# {problem} — Attempt {record['attempt']}{title_suffix}",
        "",
        f"- Session: `{record['session']}`",
        f"- Time: `{record['created_at']}`",
        f"- Status: `{record['status']}`",
        f"- Evaluation: `{'syntax-repaired estimate' if repaired else 'original frozen answer'}`",
        f"- Submission snapshot: `{record['submission']}`",
        f"- Compiler: `{record['compiler']}`",
        f"- Simple: `{simple_display}`",
        f"- Extreme: `{extreme_display}`",
    ]
    if repaired:
        lines.extend(
            [
                f"- Diagnostic score: `{'不可用' if record['diagnostic_score'] is None else str(record['diagnostic_score']) + '/100'}`",
                f"- Confidence: `{record['repair']['confidence']}`",
                "- Formula: `simple pass ratio × 60 + extreme pass ratio × 40`",
                "",
                "> 该分数只回答“保留原算法、去掉记录中的编译阻塞后能通过多少测试”，不覆盖原始编译失败，也不用于跨题排名。",
                "",
                "## 语法修正审计",
                "",
            ]
        )
        for change in record["repair"]["changes"]:
            lines.append(
                f"- `{change['grade']}` `{change['location']}` `{change['category']}`：{change['reason']}"
            )
        assumptions = record["repair"].get("assumptions") or []
        lines.extend(["", "Assumptions:", ""])
        if assumptions:
            lines.extend(f"- {item}" for item in assumptions)
        else:
            lines.append("- 无。")
        lines.extend(["", "```diff", record["repair"]["diff"].rstrip(), "```", ""])
    else:
        lines.append("")
    lines.extend(["## 编译结果", ""])
    for name in ("sanitized", "optimized"):
        compilation = record["compilations"][name]
        lines.extend(
            [
                f"### {name}",
                "",
                f"Command: `{shlex.join(compilation['command'])}`",
                "",
                f"Return code: `{compilation['returncode']}`",
                "",
                fence(compilation["stdout"] + compilation["stderr"] or "<no compiler output>"),
                "",
            ]
        )
    if record["cases"]:
        lines.extend(
            [
                "## 测试结果",
                "",
                "| Group | Case | Result | Sanitized | Optimized |",
                "| --- | --- | --- | ---: | ---: |",
            ]
        )
        for case in record["cases"]:
            result = "PASS" if case["passed"] else "FAIL"
            lines.append(
                f"| {case['category']} | {case['name']} | {result} | "
                f"{case['sanitized']['elapsed_ms']} ms | {case['optimized']['elapsed_ms']} ms |"
            )
        lines.append("")
        failures = [case for case in record["cases"] if not case["passed"]]
        if failures:
            lines.extend(["## 失败证据", ""])
            for case in failures:
                preview = case["failure_preview"]
                lines.extend(
                    [
                        f"### {case['category']}/{case['name']}",
                        "",
                        f"- Sanitized exit/timeout: `{case['sanitized']['returncode']}` / `{case['sanitized']['timed_out']}`",
                        f"- Optimized exit/timeout: `{case['optimized']['returncode']}` / `{case['optimized']['timed_out']}`",
                        "",
                        "Input:",
                        "",
                        fence(preview["input"]),
                        "",
                        "Expected:",
                        "",
                        fence(preview["expected"]),
                        "",
                        "Optimized stdout:",
                        "",
                        fence(preview["optimized_stdout"]),
                    ]
                )
                sanitizer_stderr = case["sanitized"]["stderr"]
                if sanitizer_stderr:
                    lines.extend(["", "Sanitizer stderr:", "", fence(sanitizer_stderr)])
                lines.append("")
    if record["status"] == "COMPILE_ERROR" and not repaired:
        lines.extend(
            [
                "## 语法修正后评估",
                "",
                "原始白板答案保持不变。可创建派生副本，只做可审计的最小编译修正后重新测试：",
                "",
                "```bash",
                f"python3 .agents/skills/cpp-whiteboard-coach/scripts/prepare_syntax_repair.py --session {record['session']} --attempt {record['attempt']}",
                "```",
                "",
            ]
        )
    lines.extend(
        [
            "## 人工审查",
            "",
            "待教练审查。",
            "",
            "## 根因归类",
            "",
            "待教练归类。",
            "",
            "## 修正顺序",
            "",
            "待教练给出。",
            "",
            "## 下一题建议",
            "",
            "待教练给出。",
            "",
        ]
    )
    return "\n".join(lines)


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--session", required=True)
    parser.add_argument("--project-root", type=Path, default=infer_project_root())
    parser.add_argument("--compiler")
    parser.add_argument("--syntax-repair-of", type=int)
    args = parser.parse_args()

    root = args.project_root.resolve()
    session_dir = root / ".whiteboard" / "sessions" / args.session
    problem = json.loads((session_dir / "problem.json").read_text(encoding="utf-8"))
    manifest = json.loads((session_dir / "test-manifest.json").read_text(encoding="utf-8"))
    verify_test_artifacts(session_dir, manifest)
    reports_dir = root / ".whiteboard" / "reports" / args.session
    submissions_dir = root / ".whiteboard" / "submissions" / args.session
    reports_dir.mkdir(parents=True, exist_ok=True)
    submissions_dir.mkdir(parents=True, exist_ok=True)
    repair = None
    if args.syntax_repair_of is None:
        variant = "original"
        attempt = next_attempt(reports_dir)
        answer_path = session_dir / "answer.cpp"
        if not answer_path.is_file():
            raise FileNotFoundError(f"missing locked answer: {answer_path}")
        report_stem = f"attempt-{attempt}"
        submission_path = submissions_dir / f"{report_stem}.cpp"
        shutil.copy2(answer_path, submission_path)
    else:
        variant = "syntax-repaired"
        attempt = args.syntax_repair_of
        if attempt < 1:
            raise ValueError("--syntax-repair-of must be positive")
        original_report_path = reports_dir / f"attempt-{attempt}.json"
        original_path = submissions_dir / f"attempt-{attempt}.cpp"
        repair_dir = root / ".whiteboard" / "repairs" / args.session
        repaired_path = repair_dir / f"attempt-{attempt}-syntax-repaired.cpp"
        metadata_path = repair_dir / f"attempt-{attempt}-repair.json"
        for path in (original_report_path, original_path, repaired_path, metadata_path):
            if not path.is_file():
                raise FileNotFoundError(f"syntax-repair artifact is missing: {path}")
        original_report = json.loads(original_report_path.read_text(encoding="utf-8"))
        if original_report.get("status") != "COMPILE_ERROR":
            raise ValueError("parent attempt is not COMPILE_ERROR")
        metadata = json.loads(metadata_path.read_text(encoding="utf-8"))
        if metadata.get("status") != "ready" or metadata.get("parent_attempt") != attempt:
            raise ValueError("repair metadata must be ready and match the parent attempt")
        if sha256_file(original_path) != metadata.get("original_sha256"):
            raise ValueError("original submission changed after repair workspace creation")
        changes = metadata.get("changes")
        if not isinstance(changes, list) or not changes:
            raise ValueError("repair metadata must list every change")
        required_change_fields = {"grade", "location", "category", "before", "after", "reason"}
        for index, change in enumerate(changes, start=1):
            if not required_change_fields <= change.keys():
                raise ValueError(f"repair change {index} is incomplete")
            if change["grade"] not in {"A", "B"}:
                raise ValueError(f"repair change {index} has invalid grade")
        original_text = original_path.read_text(encoding="utf-8")
        repaired_text = repaired_path.read_text(encoding="utf-8")
        difference = "".join(
            difflib.unified_diff(
                original_text.splitlines(keepends=True),
                repaired_text.splitlines(keepends=True),
                fromfile=f"attempt-{attempt}.cpp",
                tofile=f"attempt-{attempt}-syntax-repaired.cpp",
            )
        )
        if not difference:
            raise ValueError("syntax-repaired source is identical to the original")
        confidence = "高置信度" if all(change["grade"] == "A" for change in changes) else "低置信度"
        repair = {
            "metadata": str(metadata_path.relative_to(root)),
            "changes": changes,
            "assumptions": metadata.get("assumptions", []),
            "confidence": confidence,
            "diff": difference,
        }
        report_stem = f"attempt-{attempt}-syntax-repaired"
        submission_path = submissions_dir / f"{report_stem}.cpp"
        if submission_path.exists():
            raise FileExistsError("syntax-repaired evaluation already exists")
        shutil.copy2(repaired_path, submission_path)

    compiler = find_compiler(args.compiler)
    build_dir = root / ".whiteboard" / "build" / args.session / report_stem
    build_dir.mkdir(parents=True, exist_ok=True)
    sanitized_exe = build_dir / "answer-sanitized"
    optimized_exe = build_dir / "answer-optimized"
    compilations = {
        "sanitized": compile_answer(
            compiler, submission_path, sanitized_exe, problem["standard"], True
        ),
        "optimized": compile_answer(
            compiler, submission_path, optimized_exe, problem["standard"], False
        ),
    }

    cases = []
    compile_ok = all(item["returncode"] == 0 for item in compilations.values())
    if compile_ok:
        for case in manifest["cases"]:
            cases.append(
                run_case(case, session_dir, sanitized_exe, optimized_exe, problem)
            )

    summary = {}
    for category in ("simple", "extreme"):
        category_cases = [case for case in cases if case["category"] == category]
        expected_total = sum(
            1 for case in manifest["cases"] if case["category"] == category
        )
        summary[category] = {
            "passed": sum(case["passed"] for case in category_cases),
            "total": expected_total,
            "executed": compile_ok,
        }
    status = "COMPILE_ERROR"
    if compile_ok:
        status = "PASS" if all(case["passed"] for case in cases) else "TEST_FAILURE"

    simple = summary["simple"]
    extreme = summary["extreme"]
    diagnostic_score = None
    if variant == "syntax-repaired" and compile_ok:
        simple_ratio = simple["passed"] / simple["total"] if simple["total"] else 0.0
        extreme_ratio = extreme["passed"] / extreme["total"] if extreme["total"] else 0.0
        diagnostic_score = round(simple_ratio * 60.0 + extreme_ratio * 40.0, 1)
    record = {
        "session": args.session,
        "attempt": attempt,
        "created_at": datetime.now().astimezone().isoformat(timespec="seconds"),
        "problem_id": problem["id"],
        "problem_title": problem["title"],
        "status": status,
        "compilation_succeeded": compile_ok,
        "variant": variant,
        "diagnostic_score": diagnostic_score,
        "repair": repair,
        "compiler": compiler,
        "compilations": compilations,
        "summary": summary,
        "cases": cases,
        "submission": str(submission_path.relative_to(root)),
    }
    json_path = reports_dir / f"{report_stem}.json"
    markdown_path = reports_dir / f"{report_stem}.md"
    json_path.write_text(
        json.dumps(record, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
    )
    markdown_path.write_text(markdown_report(record), encoding="utf-8")
    print(markdown_path)
    return 0 if status == "PASS" else 1


if __name__ == "__main__":
    raise SystemExit(main())
