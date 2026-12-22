"""Parent-side executor: spawns the sandbox worker process and enforces timeouts."""
from __future__ import annotations

import json
import os
import subprocess
import sys
import tempfile
import time
from dataclasses import dataclass
from pathlib import Path

from app.core.config import Settings, get_settings

WORKER_PATH = Path(__file__).with_name("sandbox_worker.py")


@dataclass
class ExecutionResult:
    status: str
    stdout: str = ""
    stderr: str = ""
    exit_code: int | None = None
    duration_ms: int = 0
    timed_out: bool = False


def _child_env() -> dict[str, str]:
    """Minimal environment: no SFD_* secrets, no AI keys, no database URL."""
    keep = ("PATH", "SYSTEMROOT", "WINDIR", "TEMP", "TMP", "HOME", "LANG", "LC_ALL")
    env = {key: os.environ[key] for key in keep if key in os.environ}
    env["PYTHONIOENCODING"] = "utf-8"
    env["PYTHONDONTWRITEBYTECODE"] = "1"
    return env


def execute_python(
    code: str, *, stdin: str = "", settings: Settings | None = None
) -> ExecutionResult:
    settings = settings or get_settings()
    python = settings.sandbox_python or sys.executable
    job = json.dumps(
        {
            "code": code,
            "stdin": stdin,
            "timeout_seconds": settings.sandbox_timeout_seconds,
            "memory_mb": settings.sandbox_memory_mb,
            "max_output_chars": settings.sandbox_max_output_chars,
        }
    )
    started = time.perf_counter()
    with tempfile.TemporaryDirectory(prefix="sfd_sandbox_") as workdir:
        try:
            proc = subprocess.run(
                [python, "-I", str(WORKER_PATH)],
                input=job,
                capture_output=True,
                text=True,
                encoding="utf-8",
                errors="replace",
                timeout=settings.sandbox_timeout_seconds + 2,
                cwd=workdir,
                env=_child_env(),
                check=False,
            )
        except subprocess.TimeoutExpired:
            return ExecutionResult(
                status="timeout",
                stderr="Execution exceeded the time limit and was stopped.",
                timed_out=True,
                duration_ms=int((time.perf_counter() - started) * 1000),
            )
        except OSError as exc:
            return ExecutionResult(
                status="error",
                stderr=f"The sandbox could not be started: {exc}",
                exit_code=1,
                duration_ms=int((time.perf_counter() - started) * 1000),
            )

    duration_ms = int((time.perf_counter() - started) * 1000)
    raw = (proc.stdout or "").strip()
    try:
        payload = json.loads(raw)
    except json.JSONDecodeError:
        return ExecutionResult(
            status="error",
            stdout=(proc.stdout or "")[: settings.sandbox_max_output_chars],
            stderr=((proc.stderr or "") or "The sandbox returned an unexpected payload.")[
                : settings.sandbox_max_output_chars
            ],
            exit_code=proc.returncode,
            duration_ms=duration_ms,
        )
    return ExecutionResult(
        status=str(payload.get("status", "error")),
        stdout=str(payload.get("stdout", "")),
        stderr=str(payload.get("stderr", "")),
        exit_code=payload.get("exit_code"),
        duration_ms=int(payload.get("duration_ms") or duration_ms),
        timed_out=False,
    )
