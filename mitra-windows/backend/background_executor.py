"""MITRA 7 Centralized Background Execution Engine.

- Runs independent authorized tasks concurrently using bounded ThreadPoolExecutor queues.
- Enforces per-resource locks so two tasks never mutate the same file/account unsafely.
- Supports priorities, dependencies, cooperative CancellationToken, timeouts, retries,
  and live progress snapshots.
- Provides `run_hidden_subprocess()` using CREATE_NO_WINDOW + SW_HIDE on Windows so
  background developer commands never flash console windows or steal focus.
"""
from __future__ import annotations

import os
import subprocess
import threading
import time
import uuid
from concurrent.futures import Future, ThreadPoolExecutor
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Callable

from .contracts import CancellationToken
from .core import MitraProblem
from .security_engine import redact_secrets, validate_command

CREATE_NO_WINDOW = 0x08000000


def run_hidden_subprocess(
    argv: list[str],
    cwd: Path | str | None = None,
    timeout: float = 60.0,
    env: dict[str, str] | None = None,
) -> dict[str, Any]:
    """Run a validated command internally with zero visible console windows on Windows."""
    if not argv or not isinstance(argv, list):
        raise MitraProblem("Subprocess argv must be a non-empty list.")
    startupinfo = None
    creationflags = 0
    if os.name == "nt":
        creationflags = CREATE_NO_WINDOW
        startupinfo = subprocess.STARTUPINFO()
        startupinfo.dwFlags |= subprocess.STARTF_USESHOWWINDOW
        startupinfo.wShowWindow = 0  # SW_HIDE

    try:
        proc = subprocess.run(
            [str(a) for a in argv],
            cwd=str(cwd) if cwd else None,
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=timeout,
            shell=False,
            env=env,
            startupinfo=startupinfo,
            creationflags=creationflags,
        )
        return {
            "ok": proc.returncode == 0,
            "returncode": proc.returncode,
            "stdout": redact_secrets(proc.stdout[-8000:]),
            "stderr": redact_secrets(proc.stderr[-4000:]),
        }
    except subprocess.TimeoutExpired:
        return {"ok": False, "returncode": -1, "stdout": "", "stderr": f"Timed out after {timeout}s."}
    except OSError as exc:
        return {"ok": False, "returncode": -1, "stdout": "", "stderr": redact_secrets(str(exc))}


def run_validated_dev_command(command: str, cwd: Path | str, timeout: float = 60.0) -> dict[str, Any]:
    """Validate against security_engine allowlist before running silently in background."""
    from .contracts import PermissionLevel

    lvl, reason, argv = validate_command(command)
    if lvl != PermissionLevel.READ_ONLY:
        raise MitraProblem(f"Command requires approval or is blocked: {reason}")
    return run_hidden_subprocess(argv, cwd=cwd, timeout=timeout)


@dataclass
class BackgroundJob:
    job_id: str
    title: str
    category: str
    priority: int = 5  # lower = higher priority
    resource_key: str = ""
    depends_on: list[str] = field(default_factory=list)
    status: str = "queued"  # queued | running | completed | failed | cancelled | timed_out
    progress: float = 0.0
    result: Any = None
    error: str = ""
    attempts: int = 0
    max_retries: int = 1
    timeout_seconds: float = 120.0
    created_at: float = field(default_factory=time.time)
    started_at: float = 0.0
    finished_at: float = 0.0
    cancel_token: CancellationToken = field(default_factory=CancellationToken)

    def to_dict(self) -> dict[str, Any]:
        return {
            "id": self.job_id,
            "title": self.title,
            "category": self.category,
            "priority": self.priority,
            "resourceKey": self.resource_key,
            "status": self.status,
            "progress": round(self.progress, 2),
            "result": redact_secrets(str(self.result))[:400] if self.result is not None else "",
            "error": redact_secrets(self.error)[:300],
            "attempts": self.attempts,
            "createdAt": round(self.created_at, 3),
            "finishedAt": round(self.finished_at, 3),
        }


class BackgroundExecutor:
    """Bounded concurrent background worker pool with per-resource mutual exclusion."""

    def __init__(
        self,
        max_workers: int = 4,
        max_queue: int = 32,
        on_update: Callable[[dict[str, Any]], None] | None = None,
    ) -> None:
        self._pool = ThreadPoolExecutor(max_workers=max(1, max_workers), thread_name_prefix="mitra-bg")
        self._max_queue = max(4, max_queue)
        self._on_update = on_update
        self._lock = threading.RLock()
        self._jobs: dict[str, BackgroundJob] = {}
        self._futures: dict[str, Future[Any]] = {}
        self._resource_locks: dict[str, threading.Lock] = {}
        self._closed = False

    def _get_resource_lock(self, key: str) -> threading.Lock:
        with self._lock:
            if key not in self._resource_locks:
                self._resource_locks[key] = threading.Lock()
            return self._resource_locks[key]

    def _notify(self, job: BackgroundJob) -> None:
        if not self._on_update:
            return
        try:
            self._on_update(job.to_dict())
        except Exception:
            pass

    def submit(
        self,
        title: str,
        fn: Callable[[CancellationToken], Any],
        category: str = "background",
        priority: int = 5,
        resource_key: str = "",
        depends_on: list[str] | None = None,
        timeout_seconds: float = 120.0,
        max_retries: int = 0,
    ) -> BackgroundJob:
        with self._lock:
            if self._closed:
                raise MitraProblem("BackgroundExecutor is shutting down.")
            active_count = sum(1 for j in self._jobs.values() if j.status in ("queued", "running"))
            if active_count >= self._max_queue:
                raise MitraProblem("Background task queue is full. Wait for active jobs to finish.")
            job = BackgroundJob(
                job_id=str(uuid.uuid4())[:12],
                title=title,
                category=category,
                priority=priority,
                resource_key=resource_key,
                depends_on=list(depends_on or []),
                timeout_seconds=max(1.0, float(timeout_seconds)),
                max_retries=max(0, int(max_retries)),
            )
            self._jobs[job.job_id] = job
            # Bound retained history
            if len(self._jobs) > 100:
                done_ids = [jid for jid, j in self._jobs.items() if j.status in ("completed", "failed", "cancelled", "timed_out")]
                for old_id in done_ids[:25]:
                    self._jobs.pop(old_id, None)
                    self._futures.pop(old_id, None)

        fut = self._pool.submit(self._run_job, job, fn)
        with self._lock:
            self._futures[job.job_id] = fut
        self._notify(job)
        return job

    def _wait_dependencies(self, job: BackgroundJob, deadline: float) -> bool:
        for dep_id in job.depends_on:
            while time.time() < deadline:
                if job.cancel_token.cancelled:
                    return False
                with self._lock:
                    dep = self._jobs.get(dep_id)
                if not dep or dep.status == "completed":
                    break
                if dep.status in ("failed", "cancelled", "timed_out"):
                    job.error = f"Dependency {dep_id} ended with status '{dep.status}'."
                    return False
                time.sleep(0.05)
            else:
                job.error = f"Timed out waiting for dependency {dep_id}."
                return False
        return True

    def _run_job(self, job: BackgroundJob, fn: Callable[[CancellationToken], Any]) -> None:
        deadline = time.time() + job.timeout_seconds
        if not self._wait_dependencies(job, deadline):
            job.status = "cancelled" if job.cancel_token.cancelled else "failed"
            job.finished_at = time.time()
            self._notify(job)
            return

        res_lock = self._get_resource_lock(job.resource_key) if job.resource_key else None
        acquired = False
        try:
            if res_lock:
                rem = max(0.1, deadline - time.time())
                acquired = res_lock.acquire(timeout=rem)
                if not acquired:
                    job.status = "timed_out"
                    job.error = f"Resource '{job.resource_key}' remained busy past timeout."
                    job.finished_at = time.time()
                    self._notify(job)
                    return

            if job.cancel_token.cancelled:
                job.status = "cancelled"
                job.finished_at = time.time()
                self._notify(job)
                return

            job.status = "running"
            job.started_at = time.time()
            self._notify(job)

            for attempt in range(job.max_retries + 1):
                job.attempts = attempt + 1
                if job.cancel_token.cancelled:
                    job.status = "cancelled"
                    break
                if time.time() > deadline:
                    job.status = "timed_out"
                    job.error = f"Exceeded timeout of {job.timeout_seconds}s."
                    break
                try:
                    out = fn(job.cancel_token)
                    if job.cancel_token.cancelled:
                        job.status = "cancelled"
                    else:
                        job.result = out
                        job.progress = 1.0
                        job.status = "completed"
                    break
                except Exception as exc:
                    job.error = redact_secrets(str(exc))
                    if attempt >= job.max_retries:
                        job.status = "failed"
                    else:
                        time.sleep(min(1.0, 0.25 * (attempt + 1)))
        finally:
            if res_lock and acquired:
                res_lock.release()
            job.finished_at = time.time()
            self._notify(job)

    def wait(self, job_id: str, timeout: float = 10.0) -> BackgroundJob | None:
        with self._lock:
            fut = self._futures.get(job_id)
            job = self._jobs.get(job_id)
        if fut:
            try:
                fut.result(timeout=timeout)
            except Exception:
                pass
        return job

    def cancel(self, job_id: str) -> bool:
        with self._lock:
            job = self._jobs.get(job_id)
            if not job:
                return False
            job.cancel_token.cancel("Cancelled by user.")
            if job.status in ("queued", "running"):
                job.status = "cancelled"
                job.finished_at = time.time()
                self._notify(job)
            return True

    def cancel_all(self) -> int:
        count = 0
        with self._lock:
            for j in self._jobs.values():
                if j.status in ("queued", "running"):
                    j.cancel_token.cancel("Emergency stop.")
                    j.status = "cancelled"
                    j.finished_at = time.time()
                    count += 1
        return count

    def list_jobs(self, limit: int = 25) -> list[dict[str, Any]]:
        with self._lock:
            ordered = sorted(self._jobs.values(), key=lambda j: j.created_at, reverse=True)
            return [j.to_dict() for j in ordered[: max(1, limit)]]

    def shutdown(self) -> None:
        with self._lock:
            self._closed = True
        self.cancel_all()
        self._pool.shutdown(wait=False, cancel_futures=True)
