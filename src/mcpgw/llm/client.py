"""One client for Gemini (Google AI Studio), OpenRouter and Groq through their OpenAI-compatible
chat endpoints. Implements the ``LLMClient`` contract.

Every response is cached on disk with the provider, model and date (ADR 0003, rule 1), so
reruns cost nothing and results stay reproducible if a free model is withdrawn.
"""

from __future__ import annotations

import datetime as dt
import hashlib
import json
import os
import re
import time
import urllib.error
import urllib.request
from collections.abc import Callable, Mapping, Sequence
from pathlib import Path
from typing import Any

from mcpgw.config import LLMConfig, LLMRoleConfig
from mcpgw.contracts.llm import LLMResponse, Message, ToolCall, Usage
from mcpgw.contracts.selector import ToolDefinition
from mcpgw.llm.limits import DailyLimitReached, RateLimiter

BASE_URLS: dict[str, str] = {
    "gemini": "https://generativelanguage.googleapis.com/v1beta/openai",
    "openrouter": "https://openrouter.ai/api/v1",
    "groq": "https://api.groq.com/openai/v1",
}

Transport = Callable[[str, dict[str, str], dict[str, Any], float], dict[str, Any]]

__all__ = ["DailyLimitReached", "LLMError", "OpenAICompatClient", "client_for_role"]


class LLMError(RuntimeError):
    pass


def http_post(
    url: str, headers: dict[str, str], body: dict[str, Any], timeout: float
) -> dict[str, Any]:
    req = urllib.request.Request(
        url, data=json.dumps(body).encode("utf-8"), headers=headers, method="POST"
    )
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            data: dict[str, Any] = json.loads(resp.read().decode("utf-8"))
            return data
    except urllib.error.HTTPError as e:
        detail = e.read().decode("utf-8", errors="replace")[:500]
        raise LLMError(f"HTTP {e.code}: {detail}") from e


def function_name(qualified: str) -> str:
    """A name every provider accepts: starts with a letter, [A-Za-z0-9_-], at most 64 chars."""
    name = re.sub(r"[^A-Za-z0-9_-]", "_", qualified)
    if not name[:1].isalpha():
        name = "t_" + name
    if len(name) > 64:
        digest = hashlib.sha256(qualified.encode()).hexdigest()[:8]
        name = name[:55] + "_" + digest
    return name


class OpenAICompatClient:
    def __init__(
        self,
        role: LLMRoleConfig,
        cache_dir: Path,
        *,
        api_key: str | None = None,
        transport: Transport = http_post,
        limiter: RateLimiter | None = None,
        timeout_s: float = 120.0,
        retries: int = 3,
        sleep: Callable[[float], None] = time.sleep,
    ) -> None:
        self.role = role
        self.provider = role.provider
        self.model = role.model
        self.cache_dir = cache_dir / role.provider / re.sub(r"[^A-Za-z0-9._-]+", "_", role.model)
        self.api_key = api_key
        self.transport = transport
        self.limiter = limiter or RateLimiter(
            cache_dir,
            f"{role.provider}-{re.sub(r'[^A-Za-z0-9._-]+', '_', role.model)}",
            rpm=role.max_rpm,
            rpd=role.max_rpd,
            tpm=role.max_tpm,
            tpd=role.max_tpd,
        )
        self.timeout_s = timeout_s
        self.retries = retries
        self._sleep = sleep
        self.cache_hits = 0
        self.requests = 0

    # request building ---------------------------------------------------------------------

    def _body(
        self,
        messages: Sequence[Message],
        tools: Sequence[ToolDefinition],
        system: str | None,
        temperature: float,
        max_tokens: int,
    ) -> tuple[dict[str, Any], dict[str, str]]:
        names = {function_name(t.name): t.name for t in tools}
        to_wire = {v: k for k, v in names.items()}
        msgs: list[dict[str, Any]] = []
        if system:
            msgs.append({"role": "system", "content": system})
        for m in messages:
            entry: dict[str, Any] = {"role": m.role, "content": m.content}
            if m.role == "tool":
                entry["tool_call_id"] = m.tool_call_id
            if m.tool_calls:
                entry["tool_calls"] = [
                    {
                        "id": c.id,
                        "type": "function",
                        "function": {
                            "name": to_wire.get(c.name, function_name(c.name)),
                            "arguments": json.dumps(c.arguments),
                        },
                    }
                    for c in m.tool_calls
                ]
            msgs.append(entry)
        body: dict[str, Any] = {
            "model": self.model,
            "messages": msgs,
            "temperature": temperature,
            "max_tokens": max_tokens,
        }
        if tools:
            body["tools"] = [
                {
                    "type": "function",
                    "function": {
                        "name": to_wire[t.name],
                        "description": t.description[:1024],
                        "parameters": t.input_schema or {"type": "object", "properties": {}},
                    },
                }
                for t in tools
            ]
        return body, names

    # cache --------------------------------------------------------------------------------

    def _cache_path(self, body: dict[str, Any]) -> Path:
        key = hashlib.sha256(
            json.dumps({"provider": self.provider, **body}, sort_keys=True).encode()
        ).hexdigest()
        return self.cache_dir / f"{key}.json"

    def _send(self, body: dict[str, Any]) -> dict[str, Any]:
        path = self._cache_path(body)
        if path.is_file():
            self.cache_hits += 1
            cached: dict[str, Any] = json.loads(path.read_text(encoding="utf-8"))["response"]
            return cached
        key = self.api_key or os.environ.get(self.role.key_env)
        if not key:
            raise LLMError(f"set {self.role.key_env} for {self.provider}")
        headers = {"Authorization": f"Bearer {key}", "Content-Type": "application/json"}
        url = f"{BASE_URLS[self.provider]}/chat/completions"
        expected = len(json.dumps(body)) // 4
        last: Exception | None = None
        for attempt in range(self.retries):
            self.limiter.acquire(expected)
            self.requests += 1
            try:
                data = self.transport(url, headers, body, self.timeout_s)
            except (LLMError, OSError) as e:
                last = e
                retryable = not isinstance(e, LLMError) or re.search(r"HTTP (429|5\d\d)", str(e))
                if not retryable:
                    raise
                self._sleep(min(60.0, 5.0 * 2**attempt))
                continue
            usage = data.get("usage") or {}
            self.limiter.record_tokens(int(usage.get("total_tokens") or expected))
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(
                json.dumps(
                    {
                        "provider": self.provider,
                        "model": self.model,
                        "served_model": data.get("model"),
                        "date": dt.datetime.now(dt.UTC).isoformat(timespec="seconds"),
                        "request": body,
                        "response": data,
                    }
                ),
                encoding="utf-8",
            )
            return data
        raise LLMError(f"{self.provider} failed after {self.retries} attempts: {last}")

    # LLMClient contract ------------------------------------------------------------------

    def complete(
        self,
        messages: Sequence[Message],
        tools: Sequence[ToolDefinition] = (),
        system: str | None = None,
        temperature: float = 0.0,
        max_tokens: int = 1024,
    ) -> LLMResponse:
        body, names = self._body(messages, tools, system, temperature, max_tokens)
        data = self._send(body)
        try:
            message = data["choices"][0]["message"]
        except (KeyError, IndexError, TypeError) as e:
            raise LLMError(f"unexpected response: {str(data)[:300]}") from e
        calls = []
        for i, c in enumerate(message.get("tool_calls") or []):
            fn = c.get("function", {})
            raw = fn.get("arguments") or "{}"
            try:
                args = json.loads(raw) if isinstance(raw, str) else dict(raw)
            except json.JSONDecodeError:
                args = {"__unparsed__": raw}
            wire = fn.get("name", "")
            calls.append(
                ToolCall(id=c.get("id") or f"call_{i}", name=names.get(wire, wire), arguments=args)
            )
        usage = data.get("usage") or {}
        return LLMResponse(
            text=message.get("content") or "",
            tool_calls=calls,
            usage=Usage(
                input_tokens=int(usage.get("prompt_tokens") or 0),
                output_tokens=int(usage.get("completion_tokens") or 0),
            ),
        )

    def generate(self, prompt: str) -> str:
        return self.complete([Message(role="user", content=prompt)], max_tokens=4096).text


def client_for_role(
    llm: LLMConfig, role: str, env: Mapping[str, str] | None = None
) -> OpenAICompatClient:
    cfg = llm.role(role)  # type: ignore[arg-type]
    environ = os.environ if env is None else env
    return OpenAICompatClient(cfg, llm.cache_dir, api_key=environ.get(cfg.key_env))
