"""LLM adapters. Both options (4) are called through their OpenAI-compatible chat endpoints with tool calling.

ScriptedLLM replays tool calls written in a scenario file, so the code paths can be tested without any API key.
"""
from __future__ import annotations

import json
import os
import time
import uuid
from dataclasses import dataclass, field
from typing import Awaitable, Callable

import config


@dataclass
class ToolCall:
    id: str
    name: str
    args: dict


@dataclass
class LLMResponse:
    text: str = ""
    tool_calls: list[ToolCall] = field(default_factory=list)
    assistant_message: dict = field(default_factory=dict)
    first_token_ms: float | None = None
    total_ms: float | None = None
    usage: dict = field(default_factory=dict)


TextCallback = Callable[[str], Awaitable[None]] | None


class OpenAICompatLLM:
    def __init__(self, option: str):
        from openai import AsyncOpenAI
        cfg = config.LLM_OPTIONS[option]
        key = os.getenv(cfg["key_env"])
        if not key:
            raise RuntimeError(f"Set {cfg['key_env']} to use the {option} LLM")
        self.name = option
        self.model = cfg["model"]
        self.extra = cfg["extra"]
        headers = {"api-subscription-key": key} if option == "sarvam" else None   # Sarvam accepts either header
        self.client = AsyncOpenAI(api_key=key, base_url=cfg["base_url"], max_retries=0, timeout=20, default_headers=headers)

    async def respond(self, system: str, messages: list[dict], tools: list[dict], on_text: TextCallback = None) -> LLMResponse:
        t0 = time.perf_counter()
        kwargs = dict(model=self.model, messages=[{"role": "system", "content": system}] + messages, tools=tools,
                      stream=True, temperature=0.2)
        for k, v in self.extra.items():
            kwargs[k] = v
        stream = await self.client.chat.completions.create(**kwargs)
        text, calls, first, usage = "", {}, None, {}
        async for chunk in stream:
            if getattr(chunk, "usage", None):
                usage = chunk.usage.model_dump() if hasattr(chunk.usage, "model_dump") else dict(chunk.usage)
            if not chunk.choices:
                continue
            d = chunk.choices[0].delta
            if d.content:
                first = first or (time.perf_counter() - t0) * 1000
                text += d.content
                if on_text:
                    await on_text(d.content)
            for tc in d.tool_calls or []:
                first = first or (time.perf_counter() - t0) * 1000
                slot = calls.setdefault(tc.index if tc.index is not None else len(calls),
                                        {"id": None, "name": "", "args": "", "extra": {}})
                if tc.id:
                    slot["id"] = tc.id
                if tc.function and tc.function.name:
                    slot["name"] += tc.function.name
                if tc.function and tc.function.arguments:
                    slot["args"] += tc.function.arguments
                if getattr(tc, "model_extra", None):
                    slot["extra"].update(tc.model_extra)      # e.g. Gemini thought signatures, echoed back as-is
        out = LLMResponse(text=text, first_token_ms=first, total_ms=(time.perf_counter() - t0) * 1000, usage=usage)
        raw_calls = []
        for i in sorted(calls):
            c = calls[i]
            cid = c["id"] or f"call_{uuid.uuid4().hex[:8]}"
            try:
                args = json.loads(c["args"] or "{}")
            except json.JSONDecodeError:
                args = {}
            out.tool_calls.append(ToolCall(cid, c["name"], args))
            raw = {"id": cid, "type": "function", "function": {"name": c["name"], "arguments": c["args"] or "{}"}}
            raw.update({k: v for k, v in c["extra"].items() if k not in raw})
            raw_calls.append(raw)
        out.assistant_message = {"role": "assistant", "content": text or None}
        if raw_calls:
            out.assistant_message["tool_calls"] = raw_calls
        return out


class ScriptedLLM:
    """Replays a scenario's scripted LLM decisions, one entry per retailer turn.

    turn = {"user": ..., "calls": [[name, args], ...], "text": "...", "then_calls": [...]}
    Round 1 returns `calls` (or `text` if there are no calls). If the code asks the LLM again after
    LLM-spoken tool results, round 2 returns `then_calls`, else `text`.
    """

    name = "scripted"

    def __init__(self, turns: list[dict]):
        self.turns = turns

    async def respond(self, system, messages, tools, on_text: TextCallback = None) -> LLMResponse:
        n_user = sum(1 for m in messages if m["role"] == "user")
        turns = [t for t in self.turns if "user" in t]
        turn = turns[n_user - 1] if 0 < n_user <= len(turns) else {}
        if turn.get("llm_error"):
            raise TimeoutError("scripted LLM failure")
        last_user = max(i for i, m in enumerate(messages) if m["role"] == "user")
        rounds_done = sum(1 for m in messages[last_user:] if m["role"] == "assistant" and m.get("tool_calls"))
        if rounds_done == 0:
            calls, text = turn.get("calls") or [], turn.get("pre_text", "") if turn.get("calls") else turn.get("text", "")
        elif rounds_done == 1 and turn.get("then_calls"):
            calls, text = turn["then_calls"], ""
        else:
            calls, text = [], turn.get("text", "")
        if text and on_text:
            await on_text(text)
        resp = LLMResponse(text=text, first_token_ms=0.0, total_ms=0.0)
        raw = []
        for name, args in calls:
            cid = f"call_{uuid.uuid4().hex[:8]}"
            resp.tool_calls.append(ToolCall(cid, name, dict(args or {})))
            raw.append({"id": cid, "type": "function", "function": {"name": name, "arguments": json.dumps(args or {})}})
        resp.assistant_message = {"role": "assistant", "content": text or None}
        if raw:
            resp.assistant_message["tool_calls"] = raw
        return resp


def make(option: str):
    return OpenAICompatLLM(option)
