"""A fake OpenAI-compatible server for end-to-end tests without a GPU or a model.

It recognises each Ignis question from the prompt and answers with the question's reference answer (mode "good"),
or a known wrong answer when one exists (mode "bad"). Tool questions are replayed turn by turn from the reference
episode. Everything the pipeline does after the HTTP call (grading, stats, comparison, report) is then exercised
for real."""

from __future__ import annotations

import json
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

from ignis import tasks


def _episode_turns(t: dict, wrong: bool) -> list[dict]:
    if wrong and t.get("wrong"):
        return t["wrong"][0]["turns"]
    return t.get("reference_episode", {}).get("turns", [])


class FakeModel:
    def __init__(self, mode: str = "good", decide=None, tokens=None, tok_s: float = 50.0, latency: float = 0.0):
        self.mode, self.decide, self.tokens, self.tok_s, self.latency = mode, decide, tokens, tok_s, latency
        self.by_prompt = {}
        for t in tasks.load_all():
            if "prompt" in t:
                self.by_prompt[tasks.full_prompt(t)] = t

    def reply(self, body: dict) -> dict:
        msgs = body.get("messages", [])
        users = [m for m in msgs if m.get("role") == "user"]
        t = self.by_prompt.get(users[-1]["content"]) if users else None
        wrong = self.mode == "bad" if self.decide is None or t is None else not self.decide(t)
        if t is not None and self.latency:
            time.sleep(self.latency(t) if callable(self.latency) else self.latency)
        if t is None:  # speed test or unknown prompt
            return {"content": "A refrigerator moves heat from inside to outside. " * 5, "tool_calls": []}
        if t["check"]["type"] == "tools":
            prior = sum(1 for m in t.get("messages", []) if m.get("role") == "assistant")  # given history
            turn_index = sum(1 for m in msgs if m.get("role") == "assistant") - prior
            turns = _episode_turns(t, wrong)
            turn = turns[turn_index] if turn_index < len(turns) else {"content": "Done."}
            calls = [{"id": f"call_{turn_index}_{i}", "type": "function",
                      "function": {"name": c["name"], "arguments": json.dumps(c.get("args", {}))}}
                     for i, c in enumerate(turn.get("calls", []))]
            return {"content": turn.get("content", ""), "tool_calls": calls}
        if t["check"]["type"] == "judge":
            return {"content": "A short, polite and complete answer.", "tool_calls": []}
        if wrong and t.get("wrong"):
            return {"content": t["wrong"][0], "tool_calls": []}
        return {"content": t["reference"], "tool_calls": []}


def serve(mode: str = "good", app: str | None = None, ctx: int = 16384, reasoning: str = "",
          **kw) -> tuple[ThreadingHTTPServer, str]:
    """app="ollama" answers Ollama's /api/version and /api/ps (loaded with `ctx`); `reasoning` is returned with
    every answer (a server that ignores the thinking switch). Request bodies are kept in srv.bodies."""
    model = FakeModel(mode, **kw)
    bodies = []

    class H(BaseHTTPRequestHandler):
        def log_message(self, *a):
            pass

        def _send(self, obj, code=200):
            data = json.dumps(obj).encode()
            self.send_response(code)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(data)))
            self.end_headers()
            self.wfile.write(data)

        def do_GET(self):
            if app == "ollama" and self.path == "/api/version":
                return self._send({"version": "0.0-fake"})
            if app == "ollama" and self.path == "/api/ps":
                return self._send({"models": [{"name": "fake-model:latest", "model": "fake-model:latest",
                                               "size": 1000, "size_vram": 1000, "context_length": ctx}]})
            if self.path.startswith("/api/"):
                return self._send({"error": "not found"}, 404)
            self._send({"status": "ok"})

        def do_POST(self):
            body = json.loads(self.rfile.read(int(self.headers.get("Content-Length", 0))))
            bodies.append(body)
            r = model.reply(body)
            msg = {"role": "assistant", "content": r["content"]}
            if reasoning:
                msg["reasoning"] = reasoning
            if r["tool_calls"]:
                msg["tool_calls"] = r["tool_calls"]
            n = max(1, len(r["content"]) // 4)
            t = model.by_prompt.get(next((m["content"] for m in reversed(body.get("messages", []))
                                          if m.get("role") == "user"), ""))
            if t is not None and model.tokens:
                n = model.tokens(t)
            self._send({"choices": [{"message": msg, "finish_reason": "tool_calls" if r["tool_calls"] else "stop"}],
                        "usage": {"completion_tokens": n, "prompt_tokens": 100},
                        "timings": {"predicted_per_second": model.tok_s, "prompt_per_second": model.tok_s * 20}})

    srv = ThreadingHTTPServer(("127.0.0.1", 0), H)
    srv.bodies = bodies
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    return srv, f"http://127.0.0.1:{srv.server_address[1]}"
