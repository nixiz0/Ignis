"""OpenAI-compatible chat client (llama-server, Ollama, LM Studio, vLLM...). Standard library only."""

from __future__ import annotations

import json
import time
import urllib.error
import urllib.request

from ignis.util import USER_AGENT


class Client:
    def __init__(self, base_url: str, model: str = "local", api_key: str = "sk-local", timeout: float = 3600):
        self.base = base_url.rstrip("/")
        if not self.base.endswith("/v1"):
            self.base += "/v1"
        self.model, self.key, self.timeout = model, api_key, timeout

    def chat(self, messages: list[dict], max_tokens: int, tools: list | None = None, **extra) -> dict:
        """Returns {content, reasoning, tool_calls, finish_reason, completion_tokens, prompt_tokens, seconds,
        gen_tok_s?}. Never raises for model-side problems: errors come back in `error`."""
        body = {"model": self.model, "messages": messages, "max_tokens": max_tokens, "stream": False}
        if tools:
            body["tools"] = tools
        body.update({k: v for k, v in extra.items() if v is not None})
        req = urllib.request.Request(self.base + "/chat/completions", data=json.dumps(body).encode(),
                                     headers={"Content-Type": "application/json", "User-Agent": USER_AGENT,
                                              "Authorization": f"Bearer {self.key}"})
        t0 = time.time()
        try:
            with urllib.request.urlopen(req, timeout=self.timeout) as r:
                data = json.loads(r.read())
        except urllib.error.HTTPError as e:
            return {"error": f"HTTP {e.code}: {e.read().decode(errors='replace')[:1000]}", "seconds": time.time() - t0}
        except Exception as e:
            return {"error": repr(e), "seconds": time.time() - t0}
        dt = time.time() - t0
        ch = (data.get("choices") or [{}])[0]
        msg = ch.get("message") or {}
        usage = data.get("usage") or {}
        timings = data.get("timings") or {}
        return {
            "content": msg.get("content") or "",
            "reasoning": msg.get("reasoning_content") or msg.get("reasoning") or "",
            "tool_calls": msg.get("tool_calls") or [],
            "finish_reason": ch.get("finish_reason"),
            "completion_tokens": usage.get("completion_tokens", 0),
            "prompt_tokens": usage.get("prompt_tokens", 0),
            "seconds": round(dt, 2),
            "gen_tok_s": timings.get("predicted_per_second"),
            "prompt_tok_s": timings.get("prompt_per_second"),
        }
