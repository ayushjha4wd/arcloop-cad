"""L3 runtimes (swappable). Every runtime implements:

    plan(prompt, tool_schemas, context) -> Workflow | None
    chat(messages, tool_schemas, invoke) -> str     # native tool-calling loop

`invoke(name, args) -> ToolResult` is supplied by L1, so a runtime can never
bypass the envelope, caps or ledger."""
from __future__ import annotations

import json
import os
import re
from typing import Callable

from ..workflow import ToolStep, Workflow

SYSTEM_PROMPT = """You are the Arcloop CAD agent — an expert mechanical design engineer operating a parametric CAD
application exclusively through tools. Rules:
1. Every engineering number you state must come from a tool result; cite it with its ref, e.g. [[CALC:c7]].
2. Prefer complete workflows: model → simulate → DFM → drawing (GD&T) → route → G-code when the user asks for a
   manufacturable result. Re-run tools after changing geometry.
3. If a required input is missing and cannot be assumed safely, ask (tools return NEEDS_USER_INPUT).
4. State assumptions explicitly. Never claim a check passed unless a tool returned it.
Tool categories: model, library, intent, simulate, dfm, draft, cam, workflow."""


class LLMRuntime:
    name = "base"

    def available(self) -> bool:
        return False

    def plan(self, prompt: str, tool_schemas: list[dict], context: dict) -> Workflow | None:
        """Ask the model for a JSON workflow; L1 validates and executes it."""
        if not self.available():
            return None
        names = [t["name"] for t in tool_schemas]
        ask = (f"{SYSTEM_PROMPT}\n\nCurrent model: {json.dumps(context)[:3000]}\n\nAvailable tools:\n"
               + "\n".join(f"- {t['name']}: {t['description'][:160]} args={list(t['input_schema'].get('properties', {}))}"
                           for t in tool_schemas)
               + f"\n\nUser request: {prompt}\n\nReturn ONLY JSON: {{\"name\":..., \"steps\":[{{\"id\":\"s1\",\"tool\":...,"
                 "\"args\":{...},\"why\":...}}]}}. Use \"$s1.data.field\" to bind earlier outputs.")
        txt = self.complete(ask)
        m = re.search(r"\{.*\}", txt, re.S)
        if not m:
            return None
        try:
            d = json.loads(m.group(0))
            wf = Workflow(d.get("name", "llm_plan"), [ToolStep(**{k: v for k, v in s.items() if k in ("id", "tool", "args", "why", "optional")})
                                                     for s in d["steps"] if s.get("tool") in names], goal=prompt)
            return wf if wf.steps else None
        except Exception:
            return None

    def complete(self, prompt: str) -> str:
        raise NotImplementedError

    def chat(self, messages: list[dict], tool_schemas: list[dict], invoke: Callable, max_turns: int = 12) -> str:
        raise NotImplementedError


class AnthropicRuntime(LLMRuntime):
    name = "anthropic"

    def __init__(self, model: str | None = None) -> None:
        self.key = os.environ.get("ANTHROPIC_API_KEY")
        self.model = model or os.environ.get("ARCLOOP_ANTHROPIC_MODEL", "claude-sonnet-5-5")

    def available(self) -> bool:
        return bool(self.key)

    def _post(self, body: dict) -> dict:
        import httpx
        r = httpx.post("https://api.anthropic.com/v1/messages", json=body, timeout=120,
                       headers={"x-api-key": self.key, "anthropic-version": "2023-06-01"})
        r.raise_for_status()
        return r.json()

    def complete(self, prompt: str) -> str:
        d = self._post({"model": self.model, "max_tokens": 4000, "messages": [{"role": "user", "content": prompt}]})
        return "".join(b.get("text", "") for b in d["content"])

    def chat(self, messages, tool_schemas, invoke, max_turns=12) -> str:
        msgs = list(messages)
        for _ in range(max_turns):
            d = self._post({"model": self.model, "max_tokens": 4000, "system": SYSTEM_PROMPT,
                            "tools": tool_schemas, "messages": msgs})
            msgs.append({"role": "assistant", "content": d["content"]})
            uses = [b for b in d["content"] if b["type"] == "tool_use"]
            if not uses:
                return "".join(b.get("text", "") for b in d["content"])
            results = []
            for u in uses:
                r = invoke(u["name"], u["input"])
                results.append({"type": "tool_result", "tool_use_id": u["id"],
                                "content": json.dumps(r.model_dump(exclude={"artifact"}), default=str)[:12000],
                                "is_error": not r.ok})
            msgs.append({"role": "user", "content": results})
        return "Stopped: tool-turn limit reached."


class OpenAICompatRuntime(LLMRuntime):
    """OpenAI / Groq / OpenRouter / local (Ollama, LM Studio) chat-completions with tools."""
    name = "openai"

    def __init__(self) -> None:
        self.key = os.environ.get("OPENAI_API_KEY") or os.environ.get("GROQ_API_KEY") or os.environ.get("OPENROUTER_API_KEY")
        self.base = os.environ.get("ARCLOOP_OPENAI_BASE", "https://api.openai.com/v1")
        self.model = os.environ.get("ARCLOOP_OPENAI_MODEL", "gpt-4.1")

    def available(self) -> bool:
        return bool(self.key) or "localhost" in self.base

    def _post(self, body):
        import httpx
        r = httpx.post(f"{self.base}/chat/completions", json=body, timeout=120,
                       headers={"Authorization": f"Bearer {self.key or 'local'}"})
        r.raise_for_status()
        return r.json()

    def complete(self, prompt):
        return self._post({"model": self.model, "messages": [{"role": "user", "content": prompt}]})["choices"][0]["message"]["content"]

    def chat(self, messages, tool_schemas, invoke, max_turns=12):
        tools = [{"type": "function", "function": {"name": t["name"], "description": t["description"],
                                                   "parameters": t["input_schema"]}} for t in tool_schemas]
        msgs = [{"role": "system", "content": SYSTEM_PROMPT}] + list(messages)
        for _ in range(max_turns):
            m = self._post({"model": self.model, "messages": msgs, "tools": tools})["choices"][0]["message"]
            msgs.append(m)
            if not m.get("tool_calls"):
                return m.get("content") or ""
            for c in m["tool_calls"]:
                r = invoke(c["function"]["name"], json.loads(c["function"]["arguments"] or "{}"))
                msgs.append({"role": "tool", "tool_call_id": c["id"],
                             "content": json.dumps(r.model_dump(exclude={"artifact"}), default=str)[:12000]})
        return "Stopped: tool-turn limit reached."


class GeminiRuntime(LLMRuntime):
    name = "gemini"

    def __init__(self) -> None:
        self.key = os.environ.get("GEMINI_API_KEY")
        self.model = os.environ.get("ARCLOOP_GEMINI_MODEL", "gemini-2.5-pro")

    def available(self) -> bool:
        return bool(self.key)

    def complete(self, prompt):
        import httpx
        r = httpx.post(f"https://generativelanguage.googleapis.com/v1beta/models/{self.model}:generateContent",
                       params={"key": self.key}, json={"contents": [{"parts": [{"text": prompt}]}]}, timeout=120)
        r.raise_for_status()
        return r.json()["candidates"][0]["content"]["parts"][0]["text"]

    def chat(self, messages, tool_schemas, invoke, max_turns=12):
        # Gemini path uses plan() + L1 execution (function-calling schema subset differs); see agent.py
        raise NotImplementedError


def pick_runtime(pref: str | None = None) -> LLMRuntime | None:
    pref = pref or os.environ.get("ARCLOOP_RUNTIME", "auto")
    order = {"anthropic": [AnthropicRuntime], "openai": [OpenAICompatRuntime], "gemini": [GeminiRuntime],
             "stub": [], "auto": [AnthropicRuntime, OpenAICompatRuntime, GeminiRuntime]}[pref]
    for cls in order:
        rt = cls()
        if rt.available():
            return rt
    return None
