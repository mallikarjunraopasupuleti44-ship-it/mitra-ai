"""Background Task Queue Worker & Cron Scheduler backed by SQLite tasks/task_steps."""
from __future__ import annotations

import threading
import time
from datetime import datetime
from typing import Any, Callable

from . import automation
from .agent_engine import AgentEngine
from .store import Store


def cron_matches(expr: str, dt: datetime) -> bool:
    """Simple 5-field cron matcher: 'minute hour dom month dow' (supports *, ints, */step)."""
    parts = (expr or "").strip().split()
    if len(parts) != 5:
        return False
    values = [dt.minute, dt.hour, dt.day, dt.month, (dt.weekday() + 1) % 7]  # 0=Sun..6=Sat
    for field, val in zip(parts, values):
        if field == "*":
            continue
        if field.startswith("*/"):
            try:
                step = int(field[2:])
                if step > 0 and val % step == 0:
                    continue
                return False
            except ValueError:
                return False
        matched = False
        for token in field.split(","):
            try:
                if int(token) == val:
                    matched = True
                    break
            except ValueError:
                return False
        if not matched:
            return False
    return True


class TaskRunner:
    def __init__(
        self,
        store: Store,
        agent: AgentEngine,
        context_factory: Callable[[], dict[str, Any]],
        on_update: Callable[[], None],
        request_approval: Callable[[str, str, str, dict[str, Any]], bool],
        get_llm_config: Callable[[], tuple[str, str, str]],
    ) -> None:
        self.store = store
        self.agent = agent
        self.context_factory = context_factory
        self.on_update = on_update
        self.request_approval = request_approval
        self.get_llm_config = get_llm_config

        self._lock = threading.RLock()
        self._pause_flags: dict[int, bool] = {}
        self._cancel_flags: dict[int, bool] = {}
        self._active_ids: set[int] = set()
        self._stop = False
        self._last_cron_minute = ""
        self._worker = threading.Thread(target=self._loop, daemon=True)
        self._worker.start()

    def shutdown(self) -> None:
        self._stop = True
        with self._lock:
            for tid in list(self._active_ids):
                self._cancel_flags[tid] = True

    def enqueue(self, title: str, goal: str, schedule_cron: str = "") -> dict[str, Any]:
        task = self.store.create_task(title=title, goal=goal, schedule_cron=schedule_cron, status="queued")
        self.on_update()
        return task

    def pause(self, task_id: int) -> dict[str, Any] | None:
        with self._lock:
            self._pause_flags[task_id] = True
        t = self.store.update_task(task_id, status="paused")
        self.on_update()
        return t

    def pause_all(self) -> None:
        with self._lock:
            for tid in list(self._active_ids):
                self._pause_flags[tid] = True
        for t in self.store.list_tasks(50):
            if t["status"] in ("running", "queued"):
                self.store.update_task(t["id"], status="paused")
        self.on_update()

    def resume(self, task_id: int) -> dict[str, Any] | None:
        with self._lock:
            self._pause_flags[task_id] = False
            self._cancel_flags[task_id] = False
        t = self.store.update_task(task_id, status="queued")
        self.on_update()
        return t

    def cancel(self, task_id: int) -> dict[str, Any] | None:
        with self._lock:
            self._cancel_flags[task_id] = True
            self._pause_flags[task_id] = False
        t = self.store.update_task(task_id, status="failed", result_summary="Cancelled by user.")
        self.on_update()
        return t

    def retry(self, task_id: int) -> dict[str, Any] | None:
        return self.resume(task_id)

    def _loop(self) -> None:
        while not self._stop:
            try:
                self._check_cron_schedules()
                queued = [t for t in self.store.list_tasks(40) if t["status"] == "queued" and t["id"] not in self._active_ids]
                if queued:
                    task = queued[-1]  # FIFO oldest queued first
                    self._launch_task(task)
            except Exception:
                pass
            time.sleep(1.0)

    def _check_cron_schedules(self) -> None:
        now = datetime.now()
        stamp = now.strftime("%Y-%m-%d %H:%M")
        if stamp == self._last_cron_minute:
            return
        self._last_cron_minute = stamp
        for t in self.store.list_tasks(40):
            cron = (t.get("scheduleCron") or "").strip()
            if cron and t["status"] in ("completed", "failed") and cron_matches(cron, now):
                self.store.update_task(t["id"], status="queued")
                self.on_update()

    def _launch_task(self, task: dict[str, Any]) -> None:
        tid = int(task["id"])
        with self._lock:
            if tid in self._active_ids:
                return
            self._active_ids.add(tid)
            self._pause_flags[tid] = False
            self._cancel_flags[tid] = False

        def worker() -> None:
            try:
                self.store.update_task(tid, status="running")
                self.on_update()
                provider, model, lang = self.get_llm_config()
                ctx = self.context_factory()

                def on_step(idx: int, title: str, tool_name: str, args: dict[str, Any], risk: str, status: str, output: str) -> None:
                    self.store.upsert_task_step(tid, idx, title, tool_name, args, risk, status, output)
                    if status == "waiting_approval":
                        self.store.update_task(tid, status="waiting_approval")
                        automation.notify_windows("MITRA Approval Needed", f"{task['title']}: {title}")
                    elif status == "running":
                        self.store.update_task(tid, status="running")
                    self.on_update()

                result = self.agent.run_goal(
                    goal=task["goal"],
                    context=ctx,
                    provider=provider,
                    model=model,
                    language=lang,
                    should_pause=lambda: self._pause_flags.get(tid, False),
                    should_cancel=lambda: self._cancel_flags.get(tid, False),
                    on_step=on_step,
                    request_approval=self.request_approval,
                    on_audit=lambda msg: self.store.audit(msg),
                )
                final_status = result["status"] if result["status"] in ("completed", "failed", "paused") else "failed"
                self.store.update_task(tid, status=final_status, result_summary=result["summary"], steps=result["steps"])
                self.on_update()
                if final_status == "completed":
                    automation.notify_windows("MITRA Task Completed", f"{task['title']}: {result['summary'][:120]}")
                elif final_status == "failed":
                    automation.notify_windows("MITRA Task Stopped", f"{task['title']}: {result['summary'][:120]}")
            except Exception as exc:
                self.store.update_task(tid, status="failed", result_summary=str(exc))
                self.on_update()
            finally:
                with self._lock:
                    self._active_ids.discard(tid)

        threading.Thread(target=worker, daemon=True).start()
