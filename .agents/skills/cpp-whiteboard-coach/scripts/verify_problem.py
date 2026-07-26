#!/usr/bin/env python3
"""Verify a generated OJ problem package before it can become a drill."""

from __future__ import annotations

import argparse
import json
import re
import shutil
import tempfile
from datetime import datetime
from pathlib import Path

from common import (
    clipped,
    compile_cpp,
    compiler_command,
    find_compiler,
    generate_input,
    infer_project_root,
    outputs_equal,
    run_program,
    sha256_file,
    validate_input,
)


REQUIRED_FIELDS = {
    "id",
    "title",
    "difficulty",
    "time_limit_minutes",
    "standard",
    "timeout_ms",
    "verification_timeout_ms",
    "output_mode",
    "prompt",
    "constraints",
    "examples",
    "generation",
}
REQUIRED_FILES = ("problem.json", "reference.cpp", "brute.cpp", "generator.py", "validator.py")


class VerificationError(RuntimeError):
    def __init__(self, stage: str, message: str, evidence: dict | None = None):
        super().__init__(message)
        self.stage = stage
        self.evidence = evidence or {}


def validate_schema(problem: dict) -> None:
    missing = REQUIRED_FIELDS - problem.keys()
    if missing:
        raise VerificationError("schema", f"missing fields: {', '.join(sorted(missing))}")
    if not re.fullmatch(r"[a-z0-9]+(?:-[a-z0-9]+)*", str(problem["id"])):
        raise VerificationError("schema", "id must be lowercase hyphen-case")
    if problem["difficulty"] not in {"easy", "medium", "hard"}:
        raise VerificationError("schema", "difficulty must be easy, medium, or hard")
    if problem["output_mode"] not in {"tokens", "lines", "exact"}:
        raise VerificationError("schema", "invalid output_mode")
    if not isinstance(problem["examples"], list) or not problem["examples"]:
        raise VerificationError("schema", "at least one example is required")
    for index, example in enumerate(problem["examples"], start=1):
        if not {"input", "output"} <= example.keys():
            raise VerificationError("schema", f"example {index} needs input and output")
    generation = problem["generation"]
    if not {"seed", "simple_count", "extreme_count"} <= generation.keys():
        raise VerificationError("schema", "generation needs seed, simple_count, extreme_count")
    if not 10 <= int(generation["simple_count"]) <= 500:
        raise VerificationError("schema", "simple_count must be between 10 and 500")
    if not 2 <= int(generation["extreme_count"]) <= 50:
        raise VerificationError("schema", "extreme_count must be between 2 and 50")
    if int(problem["timeout_ms"]) <= 0 or int(problem["verification_timeout_ms"]) <= 0:
        raise VerificationError("schema", "timeouts must be positive")


def ensure_run_ok(stage: str, result: dict, label: str) -> None:
    if result["timed_out"]:
        raise VerificationError(stage, f"{label} timed out", {"result": result})
    if result["returncode"] != 0:
        raise VerificationError(
            stage, f"{label} exited with {result['returncode']}", {"result": result}
        )


def compile_target(
    compiler: str,
    source: Path,
    output: Path,
    standard: str,
    sanitized: bool,
) -> dict:
    command = compiler_command(
        compiler, source, output, standard, sanitized=sanitized
    )
    command.insert(-2, "-Werror")
    result = compile_cpp(command)
    if result["returncode"] != 0:
        mode = "sanitized" if sanitized else "optimized"
        raise VerificationError(
            "compile",
            f"{source.name} failed to compile in {mode} mode",
            {"compile": result},
        )
    return result


def run_solution(executable: Path, input_text: str, timeout_ms: int, label: str) -> dict:
    result = run_program([str(executable)], input_text, timeout_ms)
    ensure_run_ok("execute", result, label)
    return result


def write_case(
    package: Path,
    category: str,
    name: str,
    input_text: str,
    output_text: str,
) -> tuple[Path, Path]:
    directory = package / "tests" / category
    directory.mkdir(parents=True, exist_ok=True)
    input_path = directory / f"{name}.in"
    output_path = directory / f"{name}.out"
    input_path.write_text(input_text, encoding="utf-8")
    output_path.write_text(output_text, encoding="utf-8")
    return input_path, output_path


def markdown_report(record: dict) -> str:
    lines = [
        f"# 题目自检：{record['title']}",
        "",
        f"- Check: `{record['check_id']}`",
        f"- Status: `{record['status']}`",
        f"- Time: `{record['created_at']}`",
        f"- Stage: `{record.get('stage', 'complete')}`",
        f"- Simple cases: `{record.get('simple_count', 0)}`",
        f"- Extreme cases: `{record.get('extreme_count', 0)}`",
        f"- Alternative reference: `{'yes' if record.get('alternative_reference') else 'no'}`",
        "",
    ]
    if record.get("error"):
        lines.extend(["## 失败原因", "", record["error"], ""])
        evidence = record.get("evidence") or {}
        if evidence:
            lines.extend(
                [
                    "## 证据",
                    "",
                    "```json",
                    clipped(json.dumps(evidence, ensure_ascii=False, indent=2)),
                    "```",
                    "",
                ]
            )
    else:
        lines.extend(
            [
                "## 已通过的门禁",
                "",
                "- [x] 题目包结构与 schema",
                "- [x] 标准解和暴力解严格编译",
                "- [x] 样例与声明输出一致",
                "- [x] 简单数据确定生成、合法，并由标准解与暴力解对拍",
                "- [x] 极限数据确定生成、合法、达到上限，并通过 sanitizer 与优化版标准解",
            ]
        )
        if record.get("alternative_reference"):
            lines.append("- [x] 极限数据通过第二份高效解对拍")
        lines.extend(["", "## 极限数据指标", ""])
        for case in record.get("extreme_metrics", []):
            lines.append(f"- `{case['name']}`: `{json.dumps(case['metrics'], ensure_ascii=False)}`")
        lines.append("")
    return "\n".join(lines)


def verify(args: argparse.Namespace) -> tuple[dict, Path | None]:
    root = args.project_root.resolve()
    draft = args.draft.resolve()
    for filename in REQUIRED_FILES:
        if not (draft / filename).is_file():
            raise VerificationError("package", f"missing required file: {filename}")
    problem = json.loads((draft / "problem.json").read_text(encoding="utf-8"))
    validate_schema(problem)

    created_at = datetime.now().astimezone().isoformat(timespec="seconds")
    stamp = datetime.now().strftime("%Y%m%d-%H%M%S")
    check_id = args.check_id or f"{stamp}-{problem['id']}"
    if not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9._-]*", check_id):
        raise VerificationError("schema", "invalid check id")

    compiler = find_compiler(args.compiler)
    timeout = int(problem["verification_timeout_ms"])
    output_mode = problem["output_mode"]
    alt_source = draft / "reference_alt.cpp"
    has_alt = alt_source.is_file()
    record = {
        "check_id": check_id,
        "created_at": created_at,
        "status": "RUNNING",
        "stage": "start",
        "title": problem["title"],
        "problem_id": problem["id"],
        "draft": str(draft),
        "compiler": compiler,
        "alternative_reference": has_alt,
        "compilations": {},
        "cases": [],
    }

    with tempfile.TemporaryDirectory(prefix="cpp-whiteboard-verify-") as temporary:
        work = Path(temporary)
        executables = {
            "reference_san": work / "reference-san",
            "reference_opt": work / "reference-opt",
            "brute_san": work / "brute-san",
        }
        record["stage"] = "compile"
        record["compilations"]["reference_san"] = compile_target(
            compiler, draft / "reference.cpp", executables["reference_san"], problem["standard"], True
        )
        record["compilations"]["reference_opt"] = compile_target(
            compiler, draft / "reference.cpp", executables["reference_opt"], problem["standard"], False
        )
        record["compilations"]["brute_san"] = compile_target(
            compiler, draft / "brute.cpp", executables["brute_san"], problem["standard"], True
        )
        if has_alt:
            executables["alt_san"] = work / "alt-san"
            record["compilations"]["alt_san"] = compile_target(
                compiler, alt_source, executables["alt_san"], problem["standard"], True
            )

        package = work / "package"
        package.mkdir()
        for filename in REQUIRED_FILES:
            shutil.copy2(draft / filename, package / filename)
        if has_alt:
            shutil.copy2(alt_source, package / "reference_alt.cpp")

        manifest_cases = []
        validator = draft / "validator.py"
        generator = draft / "generator.py"

        record["stage"] = "examples"
        for index, example in enumerate(problem["examples"], start=1):
            name = f"example-{index:03d}"
            input_text = str(example["input"])
            expected = str(example["output"])
            validation = validate_input(validator, "simple", input_text, timeout)
            ensure_run_ok("examples", validation, f"validator for {name}")
            if not isinstance(validation["metrics"], dict) or not validation["metrics"].get("brute_safe"):
                raise VerificationError("examples", f"{name} lacks brute_safe validator evidence")
            reference = run_solution(executables["reference_san"], input_text, timeout, f"reference on {name}")
            brute = run_solution(executables["brute_san"], input_text, timeout, f"brute on {name}")
            if not outputs_equal(reference["stdout"], expected, output_mode):
                raise VerificationError(
                    "examples",
                    f"reference disagrees with declared output on {name}",
                    {"input": input_text, "expected": expected, "actual": reference["stdout"]},
                )
            if not outputs_equal(brute["stdout"], expected, output_mode):
                raise VerificationError(
                    "examples",
                    f"brute disagrees with declared output on {name}",
                    {"input": input_text, "expected": expected, "actual": brute["stdout"]},
                )
            input_path, output_path = write_case(package, "simple", name, input_text, expected)
            manifest_cases.append(
                {
                    "category": "simple",
                    "name": name,
                    "input": str(input_path.relative_to(package)),
                    "output": str(output_path.relative_to(package)),
                    "metrics": validation["metrics"],
                    "reference_ms": reference["elapsed_ms"],
                    "brute_ms": brute["elapsed_ms"],
                }
            )

        seed = int(problem["generation"]["seed"])
        simple_count = int(problem["generation"]["simple_count"])
        extreme_count = int(problem["generation"]["extreme_count"])
        record["stage"] = "simple-differential"
        for index in range(simple_count):
            name = f"generated-{index + 1:03d}"
            generated = generate_input(generator, "simple", seed, index, timeout)
            if not generated["deterministic"]:
                raise VerificationError("simple-differential", f"generator is not deterministic for {name}")
            input_text = generated["first"]["stdout"]
            validation = validate_input(validator, "simple", input_text, timeout)
            ensure_run_ok("simple-differential", validation, f"validator for {name}")
            if not isinstance(validation["metrics"], dict) or not validation["metrics"].get("brute_safe"):
                raise VerificationError("simple-differential", f"{name} lacks brute_safe evidence")
            reference = run_solution(executables["reference_san"], input_text, timeout, f"reference on {name}")
            brute = run_solution(executables["brute_san"], input_text, timeout, f"brute on {name}")
            if not outputs_equal(reference["stdout"], brute["stdout"], output_mode):
                raise VerificationError(
                    "simple-differential",
                    f"reference and brute disagree on {name}",
                    {"input": clipped(input_text), "reference": reference, "brute": brute},
                )
            input_path, output_path = write_case(
                package, "simple", name, input_text, reference["stdout"]
            )
            manifest_cases.append(
                {
                    "category": "simple",
                    "name": name,
                    "input": str(input_path.relative_to(package)),
                    "output": str(output_path.relative_to(package)),
                    "metrics": validation["metrics"],
                    "reference_ms": reference["elapsed_ms"],
                    "brute_ms": brute["elapsed_ms"],
                }
            )

        record["stage"] = "extreme-stress"
        extreme_metrics = []
        for index in range(extreme_count):
            name = f"generated-{index + 1:03d}"
            generated = generate_input(generator, "extreme", seed, index, timeout)
            if not generated["deterministic"]:
                raise VerificationError("extreme-stress", f"generator is not deterministic for {name}")
            input_text = generated["first"]["stdout"]
            validation = validate_input(validator, "extreme", input_text, timeout)
            ensure_run_ok("extreme-stress", validation, f"validator for {name}")
            if not isinstance(validation["metrics"], dict) or validation["metrics"].get("near_limit") is not True:
                raise VerificationError("extreme-stress", f"{name} lacks near_limit validator evidence")
            reference_san = run_solution(
                executables["reference_san"], input_text, timeout, f"sanitized reference on {name}"
            )
            reference_opt = run_solution(
                executables["reference_opt"], input_text, timeout, f"optimized reference on {name}"
            )
            if not outputs_equal(reference_san["stdout"], reference_opt["stdout"], output_mode):
                raise VerificationError("extreme-stress", f"sanitized and optimized reference disagree on {name}")
            alt = None
            if has_alt:
                alt = run_solution(executables["alt_san"], input_text, timeout, f"alternative reference on {name}")
                if not outputs_equal(reference_san["stdout"], alt["stdout"], output_mode):
                    raise VerificationError("extreme-stress", f"references disagree on {name}")
            input_path, output_path = write_case(
                package, "extreme", name, input_text, reference_opt["stdout"]
            )
            case_record = {
                "category": "extreme",
                "name": name,
                "input": str(input_path.relative_to(package)),
                "output": str(output_path.relative_to(package)),
                "metrics": validation["metrics"],
                "reference_sanitized_ms": reference_san["elapsed_ms"],
                "reference_optimized_ms": reference_opt["elapsed_ms"],
            }
            if alt:
                case_record["alternative_reference_ms"] = alt["elapsed_ms"]
            manifest_cases.append(case_record)
            extreme_metrics.append({"name": name, "metrics": validation["metrics"]})

        for case in manifest_cases:
            case["input_sha256"] = sha256_file(package / case["input"])
            case["output_sha256"] = sha256_file(package / case["output"])
        (package / "test-manifest.json").write_text(
            json.dumps({"cases": manifest_cases}, ensure_ascii=False, indent=2) + "\n",
            encoding="utf-8",
        )
        artifacts = {}
        for path in sorted(package.rglob("*")):
            if path.is_file():
                artifacts[str(path.relative_to(package))] = sha256_file(path)

        record.update(
            {
                "status": "PASS",
                "stage": "complete",
                "simple_count": len(problem["examples"]) + simple_count,
                "extreme_count": extreme_count,
                "extreme_metrics": extreme_metrics,
                "cases": manifest_cases,
                "artifacts": artifacts,
            }
        )
        verification = {
            "status": "PASS",
            "check_id": check_id,
            "created_at": created_at,
            "problem_id": problem["id"],
            "simple_count": record["simple_count"],
            "extreme_count": extreme_count,
            "alternative_reference": has_alt,
            "artifacts": artifacts,
        }
        (package / "verification.json").write_text(
            json.dumps(verification, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
        )
        (package / "verification.md").write_text(markdown_report(record), encoding="utf-8")
        verified_root = root / ".whiteboard" / "verified"
        verified_root.mkdir(parents=True, exist_ok=True)
        destination = verified_root / check_id
        if destination.exists():
            raise VerificationError("publish", f"verified package already exists: {destination}")
        shutil.copytree(package, destination)
        return record, destination


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--draft", type=Path, required=True)
    parser.add_argument("--project-root", type=Path, default=infer_project_root())
    parser.add_argument("--compiler")
    parser.add_argument("--check-id")
    args = parser.parse_args()

    checks = args.project_root.resolve() / ".whiteboard" / "problem-checks"
    checks.mkdir(parents=True, exist_ok=True)
    fallback_id = args.check_id or f"{datetime.now().strftime('%Y%m%d-%H%M%S')}-{args.draft.name}"
    record = {
        "check_id": fallback_id,
        "created_at": datetime.now().astimezone().isoformat(timespec="seconds"),
        "status": "FAIL",
        "stage": "startup",
        "title": args.draft.name,
    }
    problem_path = args.draft / "problem.json"
    if problem_path.is_file():
        try:
            record["title"] = json.loads(problem_path.read_text(encoding="utf-8")).get(
                "title", record["title"]
            )
        except (OSError, json.JSONDecodeError):
            pass
    destination = None
    try:
        record, destination = verify(args)
    except VerificationError as error:
        record.update(
            {
                "status": "FAIL",
                "stage": error.stage,
                "error": str(error),
                "evidence": error.evidence,
            }
        )
    except Exception as error:  # Preserve unexpected infrastructure failures as evidence.
        record.update(
            {"status": "FAIL", "stage": "infrastructure", "error": repr(error)}
        )

    check_id = record.get("check_id", fallback_id)
    json_path = checks / f"{check_id}.json"
    md_path = checks / f"{check_id}.md"
    json_path.write_text(
        json.dumps(record, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
    )
    md_path.write_text(markdown_report(record), encoding="utf-8")
    print(md_path)
    if destination:
        print(destination)
    return 0 if record["status"] == "PASS" else 1


if __name__ == "__main__":
    raise SystemExit(main())
