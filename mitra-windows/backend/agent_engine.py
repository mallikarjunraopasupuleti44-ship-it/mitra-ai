"""Autonomous Multi-Step ReAct Agent Engine (Plan → Execute → Verify → Recover).

Supports pluggable LLM backends:
- Local Ollama (default, zero API keys)
- Optional Gemini / OpenAI (keys loaded securely from Windows Credential Manager via keyring)
Enforces strict 3-tier risk policy via tools/registry.py.
"""
from __future__ import annotations

import json
import re
import urllib.request
from typing import Any, Callable

from . import ollama_client, secrets_store
from .core import MitraProblem, RiskLevel
from .tools.registry import ToolSpec, build_registry, describe_tools_for_prompt, tool_risk


def _extract_json_object(raw: str) -> dict[str, Any] | None:
    text = (raw or "").strip()
    # Strip markdown code fences if present
    fence = re.search(r"```(?:json)?\s*(\{.*?\})\s*```", text, re.DOTALL)
    if fence:
        text = fence.group(1)
    start = text.find("{")
    end = text.rfind("}")
    if start == -1 or end <= start:
        return None
    snippet = text[start : end + 1]
    try:
        obj = json.loads(snippet)
        return obj if isinstance(obj, dict) else None
    except Exception:
        return None


def call_llm(
    messages: list[dict[str, str]],
    provider: str = "ollama",
    model: str = "",
    timeout: float = 60.0,
) -> str:
    prov = (provider or "ollama").strip().lower()

    if prov == "gemini":
        key = secrets_store.get_api_key("gemini")
        if not key:
            raise MitraProblem("Gemini API key is not configured in Windows Credential Manager.")
        g_model = model or "gemini-2.0-flash"
        url = f"https://generativelanguage.googleapis.com/v1beta/models/{g_model}:generateContent?key={key}"
        system_parts = [m["content"] for m in messages if m["role"] == "system"]
        contents = [
            {
                "role": "model" if m["role"] == "assistant" else "user",
                "parts": [{"text": m["content"]}],
            }
            for m in messages
            if m["role"] != "system"
        ]
        body: dict[str, Any] = {"contents": contents, "generationConfig": {"temperature": 0.2}}
        if system_parts:
            body["systemInstruction"] = {"parts": [{"text": "\n".join(system_parts)}]}
        req = urllib.request.Request(
            url,
            data=json.dumps(body).encode("utf-8"),
            headers={"Content-Type": "application/json"},
            method="POST",
        )
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            data = json.loads(resp.read().decode("utf-8"))
        return data["candidates"][0]["content"]["parts"][0]["text"].strip()

    if prov == "openai":
        key = secrets_store.get_api_key("openai")
        if not key:
            raise MitraProblem("OpenAI API key is not configured in Windows Credential Manager.")
        o_model = model or "gpt-4o-mini"
        req = urllib.request.Request(
            "https://api.openai.com/v1/chat/completions",
            data=json.dumps({"model": o_model, "messages": messages, "temperature": 0.2}).encode("utf-8"),
            headers={"Content-Type": "application/json", "Authorization": f"Bearer {key}"},
            method="POST",
        )
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            data = json.loads(resp.read().decode("utf-8"))
        return data["choices"][0]["message"]["content"].strip()

    # Default: Local Ollama
    chosen = model
    if not chosen:
        info = ollama_client.list_models(timeout=2.0)
        if not info.get("available") or not info.get("models"):
            raise MitraProblem("Local Ollama is not running. Start Ollama or configure a Gemini/OpenAI key in Settings.")
        chosen = next(
            (m for m in info["models"] if "qwen" in m.lower() or "llama" in m.lower()),
            info["models"][0],
        )
    req = urllib.request.Request(
        f"{ollama_client.OLLAMA_BASE}/api/chat",
        data=json.dumps({"model": chosen, "stream": False, "messages": messages, "options": {"temperature": 0.2}}).encode("utf-8"),
        headers={"Content-Type": "application/json"},
        method="POST",
    )
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        data = json.loads(resp.read().decode("utf-8"))
    return (data.get("message") or {}).get("content", "").strip()


class AgentEngine:
    def __init__(
        self,
        llm_fn: Callable[[list[dict[str, str]], str, str], str] | None = None,
        registry: dict[str, ToolSpec] | None = None,
    ) -> None:
        self.registry = registry or build_registry()
        self.llm_fn = llm_fn or (lambda msgs, prov, mdl: call_llm(msgs, prov, mdl))

    def build_system_prompt(self, language: str = "English") -> str:
        tool_doc = describe_tools_for_prompt(self.registry)
        return (
            "You are MITRA 6, an autonomous Windows desktop task agent. "
            "Follow a strict Plan -> Execute -> Verify -> Recover loop.\n"
            f"Reply language preference: {language}.\n\n"
            "Available tools:\n"
            f"{tool_doc}\n\n"
            "At EACH turn, respond with ONLY ONE valid JSON object (no prose outside JSON):\n"
            "1) To call a tool:\n"
            '{"thought":"brief reason","action":"tool_name","args":{...},"step_title":"short label"}\n'
            "2) When the goal is fully accomplished and verified:\n"
            '{"thought":"why complete","action":"finish","summary":"concise user-facing result"}\n'
            "3) If blocked or impossible:\n"
            '{"thought":"why blocked","action":"fail","summary":"clear explanation"}'
        )

    def run_goal(
        self,
        goal: str,
        context: dict[str, Any],
        provider: str = "ollama",
        model: str = "",
        language: str = "English",
        max_steps: int = 8,
        should_pause: Callable[[], bool] | None = None,
        should_cancel: Callable[[], bool] | None = None,
        on_step: Callable[[int, str, str, dict[str, Any], str, str, str], None] | None = None,
        request_approval: Callable[[str, str, str, dict[str, Any]], bool] | None = None,
        on_audit: Callable[[str], None] | None = None,
    ) -> dict[str, Any]:
        """Run up to max_steps of ReAct tool execution.

        Returns {"status": "completed"|"failed"|"paused"|"cancelled", "summary": str, "steps": list}.
        """
        messages: list[dict[str, str]] = [
            {"role": "system", "content": self.build_system_prompt(language)},
            {"role": "user", "content": f"Goal: {goal}"},
        ]
        executed_steps: list[dict[str, Any]] = []

        for step_idx in range(max_steps):
            if should_cancel and should_cancel():
                return {"status": "cancelled", "summary": "Task cancelled by user.", "steps": executed_steps}
            if should_pause and should_pause():
                return {"status": "paused", "summary": "Task paused by user.", "steps": executed_steps}

            try:
                raw = self.llm_fn(messages, provider, model)
            except Exception as exc:
                return {"status": "failed", "summary": f"Agent LLM error: {exc}", "steps": executed_steps}

            parsed = _extract_json_object(raw)
            if not parsed:
                # Recover once by reminding the model to output JSON
                messages.append({"role": "assistant", "content": raw[:1500]})
                messages.append({"role": "user", "content": "Respond with ONLY a valid JSON object matching the schema."})
                continue

            action = str(parsed.get("action") or "").strip()
            thought = str(parsed.get("thought") or "").strip()
            step_title = str(parsed.get("step_title") or action).strip()
            args = parsed.get("args") if isinstance(parsed.get("args"), dict) else {}

            if action == "finish":
                summary = str(parsed.get("summary") or thought or "Task completed.").strip()
                if on_step:
                    on_step(step_idx, step_title or "Complete", "finish", {}, "low", "completed", summary)
                return {"status": "completed", "summary": summary, "steps": executed_steps}

            if action == "fail":
                summary = str(parsed.get("summary") or thought or "Task could not be completed.").strip()
                if on_step:
                    on_step(step_idx, step_title or "Stopped", "fail", {}, "low", "failed", summary)
                return {"status": "failed", "summary": summary, "steps": executed_steps}

            spec = self.registry.get(action)
            if spec is None:
                obs = f"ERROR: Unknown tool '{action}'. Available: {', '.join(self.registry.keys())}"
                messages.append({"role": "assistant", "content": json.dumps(parsed)})
                messages.append({"role": "user", "content": obs})
                continue

            risk = tool_risk(spec, args, context)
            if on_step:
                on_step(step_idx, step_title, action, args, risk.label, "running", thought)

            # Enforce strict 3-tier risk policy
            if risk == RiskLevel.HIGH:
                if on_step:
                    on_step(step_idx, step_title, action, args, risk.label, "waiting_approval", f"Approval required for {action}")
                if not request_approval:
                    return {"status": "failed", "summary": f"High-risk tool '{action}' blocked (no approval handler).", "steps": executed_steps}
                approved = request_approval(
                    f"Approve Agent Action: {step_title}",
                    f"Tool: {action}\nRisk: HIGH\nArguments:\n{json.dumps(args, indent=2, ensure_ascii=False)}\n\nReason: {thought}",
                    action,
                    args,
                )
                if not approved:
                    obs = f"USER_DECLINED: User declined approval for {action}."
                    executed_steps.append({"title": step_title, "tool": action, "risk": risk.label, "status": "declined", "output": obs})
                    if on_step:
                        on_step(step_idx, step_title, action, args, risk.label, "failed", obs)
                    if on_audit:
                        on_audit(f"DECLINED  agent:{action} — {step_title}")
                    messages.append({"role": "assistant", "content": json.dumps(parsed)})
                    messages.append({"role": "user", "content": f"Observation: {obs} Choose a safe alternative or finish/fail."})
                    continue

            try:
                output = spec.handler(args, context)
                status = "completed"
                if on_audit:
                    prefix = "MED " if risk == RiskLevel.MEDIUM else "OK  "
                    on_audit(f"{prefix}agent:{action} — {step_title}")
            except Exception as exc:
                output = f"ERROR: {exc}"
                status = "failed"
                if on_audit:
                    on_audit(f"ERR agent:{action} — {str(exc)[:120]}")

            obs = str(output)[:4000]
            executed_steps.append({"title": step_title, "tool": action, "risk": risk.label, "status": status, "output": obs})
            if on_step:
                on_step(step_idx, step_title, action, args, risk.label, status, obs[:1200])

            messages.append({"role": "assistant", "content": json.dumps(parsed)})
            messages.append({"role": "user", "content": f"Observation ({status}): {obs}"})

        return {
            "status": "failed",
            "summary": f"Reached max step limit ({max_steps}) before finishing.",
            "steps": executed_steps,
        }
