"""Isolated learner-code worker.

Run as:  python -I <path>/sandbox_worker.py
A JSON job arrives on stdin, a JSON result leaves on stdout. Self-contained
(standard library only): it never imports the application, so it can run under
`-I` (isolated mode) outside the API process.

Controls: minimal env from the parent, fresh working directory, POSIX rlimits
(CPU, address space, file size, processes), import allow-list for learner
frames only, truncated output capture, wall-clock timeout enforced by parent.
"""
from __future__ import annotations

import builtins
import io
import json
import sys
import time
import traceback

ALLOWED_MODULES = {
    "math", "statistics", "json", "csv", "random", "datetime", "collections",
    "itertools", "functools", "decimal", "fractions", "re", "textwrap", "string",
    "operator", "heapq", "bisect", "typing", "dataclasses", "enum", "copy", "time",
    "numpy", "pandas",
}
USER_FILENAME = "<user_code>"


def _apply_rlimits(memory_mb: int, timeout_seconds: float) -> None:
    try:
        import resource  # POSIX only
    except ImportError:
        return
    limits = [
        (resource.RLIMIT_CPU, int(max(timeout_seconds, 1)) + 1),
        (resource.RLIMIT_AS, memory_mb * 1024 * 1024),
        (resource.RLIMIT_FSIZE, 16 * 1024 * 1024),
        (resource.RLIMIT_NPROC, 8),
    ]
    for limit, value in limits:
        try:
            _, hard = resource.getrlimit(limit)
            resource.setrlimit(limit, (value, hard))
        except (ValueError, OSError):
            pass


class _LimitedBuffer(io.StringIO):
    def __init__(self, cap: int) -> None:
        super().__init__()
        self._cap = cap
        self.truncated = False

    def write(self, value: str) -> int:
        if self.tell() + len(value) > self._cap:
            remaining = max(self._cap - self.tell(), 0)
            if remaining:
                super().write(value[:remaining])
            self.truncated = True
            return len(value)
        return super().write(value)


def _guarded_import(real_import, allowed: set[str]):
    def _import(name, globals=None, locals=None, fromlist=(), level=0):  # noqa: A002
        frame = sys._getframe(1)
        if frame.f_code.co_filename == USER_FILENAME:
            root = name.split(".")[0]
            if root not in allowed:
                raise ImportError(
                    f"Module '{root}' is not available in the SFD code lab sandbox. "
                    "Use the allow-listed training modules."
                )
        return real_import(name, globals, locals, fromlist, level)

    return _import


def _safe_input(prompt: str = "") -> str:
    print(prompt, end="")
    return sys.stdin.readline().rstrip("\n")


def run_job(job: dict) -> dict:
    code = job.get("code") or ""
    timeout_seconds = float(job.get("timeout_seconds") or 5)
    _apply_rlimits(int(job.get("memory_mb") or 512), timeout_seconds)

    max_output = int(job.get("max_output_chars") or 20000)
    real_stdout, real_stderr, real_stdin = sys.stdout, sys.stderr, sys.stdin
    out_buffer, err_buffer = _LimitedBuffer(max_output), _LimitedBuffer(max_output)
    sys.stdout, sys.stderr = out_buffer, err_buffer
    sys.stdin = io.StringIO(job.get("stdin") or "")

    status, exit_code = "succeeded", 0
    started = time.perf_counter()
    try:
        safe_builtins = dict(vars(builtins))
        safe_builtins["__import__"] = _guarded_import(builtins.__import__, ALLOWED_MODULES)
        safe_builtins["input"] = _safe_input
        namespace = {"__name__": "__main__", "__builtins__": safe_builtins}
        exec(compile(code, USER_FILENAME, "exec"), namespace)  # noqa: S102 - sandboxed by design
    except SyntaxError as exc:
        status, exit_code = "syntax_error", 1
        err_buffer.write(f"SyntaxError: {exc.msg} (line {exc.lineno})\n")
    except ImportError as exc:
        status, exit_code = "rejected", 1
        err_buffer.write(f"ImportError: {exc}\n")
    except SystemExit as exc:  # learner called exit()
        exit_code = exc.code if isinstance(exc.code, int) else 0
        status = "succeeded" if not exit_code else "runtime_error"
    except MemoryError:
        status, exit_code = "runtime_error", 1
        err_buffer.write("MemoryError: the program exceeded the sandbox memory limit.\n")
    except BaseException as exc:  # noqa: BLE001 - report any learner failure
        status, exit_code = "runtime_error", 1
        summary = "".join(traceback.format_exception_only(type(exc), exc))
        err_buffer.write(f"{summary}Raised by learner code in the SFD sandbox.\n")
    finally:
        duration_ms = int((time.perf_counter() - started) * 1000)
        sys.stdout, sys.stderr, sys.stdin = real_stdout, real_stderr, real_stdin

    return {
        "status": status,
        "stdout": out_buffer.getvalue(),
        "stderr": err_buffer.getvalue(),
        "exit_code": exit_code,
        "duration_ms": duration_ms,
        "stdout_truncated": out_buffer.truncated,
        "stderr_truncated": err_buffer.truncated,
    }


def main() -> None:
    try:
        job = json.loads(sys.stdin.read() or "{}")
    except json.JSONDecodeError:
        job = {}
    if not job.get("code"):
        result = {
            "status": "rejected",
            "stdout": "",
            "stderr": "No code was supplied.",
            "exit_code": 1,
            "duration_ms": 0,
            "stdout_truncated": False,
            "stderr_truncated": False,
        }
    else:
        result = run_job(job)
    sys.stdout.write(json.dumps(result))
    sys.stdout.flush()


if __name__ == "__main__":
    main()
