#!/usr/bin/env python3
"""Shared deterministic helpers for whiteboard problem verification and evaluation."""

from __future__ import annotations

import hashlib
import json
import os
import shutil
import subprocess
import time
from pathlib import Path


def infer_project_root() -> Path:
    return Path(__file__).resolve().parents[4]


def find_compiler(requested: str | None = None) -> str:
    for candidate in (requested, os.environ.get("CXX"), "clang++", "g++"):
        if candidate and shutil.which(candidate):
            return shutil.which(candidate) or candidate
    raise RuntimeError("no C++ compiler found (tried --compiler, CXX, clang++, g++)")


def compiler_command(
    compiler: str,
    source: Path,
    output: Path,
    standard: str,
    *,
    sanitized: bool,
) -> list[str]:
    command = [
        compiler,
        f"-std={standard}",
        "-Wall",
        "-Wextra",
        "-Wpedantic",
        "-Wconversion",
        "-Wshadow",
        "-Werror=return-type",
    ]
    if sanitized:
        command.extend(
            ["-O1", "-g3", "-fsanitize=address,undefined", "-fno-omit-frame-pointer"]
        )
    else:
        command.extend(["-O2", "-DNDEBUG"])
    command.extend([str(source), "-o", str(output)])
    return command


def compile_cpp(command: list[str]) -> dict:
    result = subprocess.run(command, text=True, capture_output=True, check=False)
    return {
        "command": command,
        "returncode": result.returncode,
        "stdout": result.stdout,
        "stderr": result.stderr,
    }


def run_program(command: list[str], input_text: str, timeout_ms: int) -> dict:
    started = time.monotonic()
    try:
        result = subprocess.run(
            command,
            input=input_text,
            text=True,
            capture_output=True,
            timeout=timeout_ms / 1000.0,
            check=False,
        )
        return {
            "returncode": result.returncode,
            "timed_out": False,
            "stdout": result.stdout,
            "stderr": result.stderr,
            "elapsed_ms": round((time.monotonic() - started) * 1000, 2),
        }
    except subprocess.TimeoutExpired as error:
        stdout = error.stdout or ""
        stderr = error.stderr or ""
        if isinstance(stdout, bytes):
            stdout = stdout.decode(errors="replace")
        if isinstance(stderr, bytes):
            stderr = stderr.decode(errors="replace")
        return {
            "returncode": None,
            "timed_out": True,
            "stdout": stdout,
            "stderr": stderr,
            "elapsed_ms": round((time.monotonic() - started) * 1000, 2),
        }


def normalize(value: str, mode: str):
    if mode == "tokens":
        return value.split()
    if mode == "lines":
        return [line.rstrip() for line in value.strip().splitlines()]
    return value


def outputs_equal(left: str, right: str, mode: str) -> bool:
    return normalize(left, mode) == normalize(right, mode)


def sha256_bytes(value: bytes) -> str:
    return hashlib.sha256(value).hexdigest()


def sha256_file(path: Path) -> str:
    return sha256_bytes(path.read_bytes())


def validate_input(validator: Path, mode: str, input_text: str, timeout_ms: int) -> dict:
    result = run_program(
        ["python3", str(validator), "--mode", mode], input_text, timeout_ms
    )
    metrics = None
    if result["returncode"] == 0 and not result["timed_out"]:
        try:
            metrics = json.loads(result["stdout"])
        except json.JSONDecodeError:
            result["returncode"] = -1
            result["stderr"] += "\nvalidator stdout is not one JSON object"
    result["metrics"] = metrics
    return result


def generate_input(
    generator: Path, mode: str, seed: int, index: int, timeout_ms: int
) -> dict:
    command = [
        "python3",
        str(generator),
        "--mode",
        mode,
        "--seed",
        str(seed),
        "--index",
        str(index),
    ]
    first = run_program(command, "", timeout_ms)
    second = run_program(command, "", timeout_ms)
    deterministic = (
        first["returncode"] == 0
        and second["returncode"] == 0
        and not first["timed_out"]
        and not second["timed_out"]
        and first["stdout"] == second["stdout"]
    )
    return {
        "command": command,
        "first": first,
        "second": second,
        "deterministic": deterministic,
    }


def clipped(value: str, limit: int = 12000) -> str:
    if len(value) <= limit:
        return value
    return value[:limit] + f"\n... <clipped {len(value) - limit} chars>"


def fence(value: str) -> str:
    return f"```text\n{clipped(value).rstrip()}\n```"
