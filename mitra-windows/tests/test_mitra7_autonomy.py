"""MITRA 7 Autonomous Execution, Verification, Cancellation & Crash Recovery tests."""
from __future__ import annotations

import json
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from backend.action_executor import SafeActionExecutor, validate_tool_args, verify_execution  # noqa: E402
from backend.agent_engine import AgentEngine  # noqa: E402
from backend.contracts import CancellationToken  # noqa: E402
from backend.store import Store  # noqa: E402
from backend.task_runner import TaskRunner  # noqa: E402
from backend.tools.registry import build_registry  # noqa: E402


class AutonomyTests(unittest.TestCase):
    def test_schema_validation_and_independent_verification(self) -> None:
        reg = build_registry()
        ok, _ = validate_tool_args(reg["write_document"], {"path": "x.md", "content": "hi"})
        self.assertTrue(ok)
        ok_bad, err = validate_tool_args(reg["write_document"], {"path": "x.md", "bogus_arg": 1})
        self.assertFalse(ok_bad)
        self.assertIn("bogus_arg", err)

        with tempfile.TemporaryDirectory() as td:
            missing = Path(td) / "nope.md"
            v_miss = verify_execution("write_document", {"path": str(missing)}, "Saved ok")
            self.assertFalse(v_miss.ok)

            real = Path(td) / "ok.md"
            real.write_text("hello", encoding="utf-8")
            v_ok = verify_execution("write_document", {"path": str(real)}, "Saved ok")
            self.assertTrue(v_ok.ok)
            self.assertIn("5 bytes", v_ok.evidence)

            # delete_file fails verification if file still exists
            v_del = verify_execution("delete_file", {"path": str(real)}, "Deleted")
            self.assertFalse(v_del.ok)

    def test_agent_cancellation_and_invalid_json_retry_limit(self) -> None:
        tok = CancellationToken()
        tok.cancel("Emergency stop")
        agent = AgentEngine(llm_fn=lambda *_a: json.dumps({"action": "finish", "summary": "should not run"}))
        res = agent.run_goal("Do something", context={}, cancel_token=tok)
        self.assertEqual(res["status"], "cancelled")

        # Repeated invalid JSON hits bounded retry limit instead of infinite loop
        calls = {"n": 0}

        def bad_llm(*_a):
            calls["n"] += 1
            return "not valid json"

        agent2 = AgentEngine(llm_fn=bad_llm)
        res2 = agent2.run_goal("Broken loop test", context={}, max_invalid_retries=2)
        self.assertEqual(res2["status"], "failed")
        self.assertLessEqual(calls["n"], 3)

    def test_executor_blocks_level3_without_calling_handler(self) -> None:
        ex = SafeActionExecutor(build_registry())
        res = ex.execute("run_shell", {"command": "powershell -ExecutionPolicy Bypass -Command whoami"}, {})
        self.assertEqual(res["status"], "blocked")

    def test_task_runner_crash_recovery_pauses_never_replays(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            store = Store(Path(td))
            runner = None
            try:
                t = store.create_task("Interrupted Job", "Do risky thing")
                store.update_task(t["id"], status="running")
                t2 = store.create_task("Pending Approval", "Delete file")
                store.update_task(t2["id"], status="waiting_approval")

                runner = TaskRunner(
                    store=store,
                    agent=AgentEngine(),
                    context_factory=lambda: {},
                    on_update=lambda: None,
                    request_approval=lambda *_a: False,
                    get_llm_config=lambda: ("ollama", "", "English"),
                )
                self.assertEqual(store.get_task(t["id"])["status"], "paused")
                self.assertEqual(store.get_task(t2["id"])["status"], "paused")
            finally:
                if runner:
                    runner.shutdown()
                store.close()


if __name__ == "__main__":
    unittest.main()
