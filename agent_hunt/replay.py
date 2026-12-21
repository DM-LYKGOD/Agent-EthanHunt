"""Sandboxed historical replay of generated replacements."""

from __future__ import annotations

import json
import os
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path
from typing import Any

from .traces import Span

RUNNER = '''
import json, sys, time, socket
def _network_disabled(*args, **kwargs):
    raise PermissionError("network access disabled during replay")
socket.socket = _network_disabled
socket.create_connection = _network_disabled
sys.path.insert(0, sys.argv[1])
import replacement
cases = json.load(open(sys.argv[2], encoding="utf-8"))
results = []
for case in cases:
    started = time.perf_counter()
    try:
        output = replacement.transform(case["input"])
        results.append({"input": case["input"], "expected": case["expected"], "output": output, "latency_ms": (time.perf_counter() - started) * 1000})
    except Exception as exc:
        results.append({"input": case["input"], "expected": case["expected"], "error": f"{type(exc).__name__}: {exc}", "latency_ms": (time.perf_counter() - started) * 1000})
print(json.dumps(results))
'''

RUNNER_JS = '''
"use strict";
const fs = require("fs");
const path = require("path");
const replacement = require(path.join(path.resolve(process.argv[2]), "replacement.js"));
const cases = JSON.parse(fs.readFileSync(process.argv[3], "utf8"));
const results = [];
for (const c of cases) {
  const started = process.hrtime.bigint();
  try {
    const output = replacement.transform(c.input);
    const latency = Number(process.hrtime.bigint() - started) / 1e6;
    results.push({ input: c.input, expected: c.expected, output: output === undefined ? null : output, latency_ms: latency });
  } catch (error) {
    const latency = Number(process.hrtime.bigint() - started) / 1e6;
    results.push({ input: c.input, expected: c.expected, error: String(error && error.stack || error), latency_ms: latency });
  }
}
process.stdout.write(JSON.stringify(results));
'''


def replay(
    replacement_dir: str | Path,
    cases: list[dict[str, Any]],
    timeout: float = 30.0,
    language: str = "python",
) -> list[dict[str, Any]]:
    """Run replacement code in a subprocess with a hard timeout and minimal environment."""
    if language not in {"python", "node"}:
        raise ValueError("language must be 'python' or 'node'")
    with tempfile.TemporaryDirectory() as tmp:
        cases_path = Path(tmp) / "cases.json"
        cases_path.write_text(json.dumps(cases, default=str), encoding="utf-8")
        env = {
            "PATH": os.environ.get("PATH", ""),
            "SystemRoot": os.environ.get("SystemRoot", ""),
            "PYTHONHASHSEED": "0",
            "PYTHONDONTWRITEBYTECODE": "1",
        }
        if language == "node":
            node = shutil.which("node")
            if not node:
                raise RuntimeError("node executable not found; install Node.js to validate JavaScript replacements")
            runner = Path(tmp) / "runner.js"
            runner.write_text(RUNNER_JS, encoding="utf-8")
            completed = subprocess.run(
                [node, str(runner), str(Path(replacement_dir).resolve()), str(cases_path)],
                capture_output=True,
                text=True,
                encoding="utf-8",
                errors="replace",
                timeout=timeout,
                env=env,
                cwd=tmp,
                check=False,
            )
        else:
            runner = Path(tmp) / "runner.py"
            runner.write_text(RUNNER, encoding="utf-8")
            completed = subprocess.run(
                [sys.executable, "-I", str(runner), str(Path(replacement_dir).resolve()), str(cases_path)],
                capture_output=True,
                text=True,
                encoding="utf-8",
                errors="replace",
                timeout=timeout,
                env=env,
                cwd=tmp,
                check=False,
            )
    if completed.returncode != 0:
        raise RuntimeError(completed.stderr.strip() or f"replay exited {completed.returncode}")
    return json.loads(completed.stdout)


def cases_for_finding(spans: list[Span], finding: dict[str, Any]) -> list[dict[str, Any]]:
    evidence = set(finding.get("evidence", []))
    cases = []
    for span in spans:
        if f"{span.trace_id}:{span.span_id}" in evidence:
            cases.append({"input": span.input, "expected": span.output})
    return cases
