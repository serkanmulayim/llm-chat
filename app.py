"""Minimal chat UI for a local OpenAI-compatible server (oMLX) with speed metrics.

Also has a Decision view for oMLX's decision APIs (/v1/systemone, /v1/decisions).

Run:  uv run app.py          then open http://localhost:8090
Env:  LLM_URL (default http://localhost:1234/v1), OMLX_API_KEY, PORT (default 8090),
      HOST (default 127.0.0.1; 0.0.0.0 makes it reachable from other machines).
The API key stays on the server side; the browser never sees it.
"""

import json
import os
import re
import time
from pathlib import Path

import httpx
import uvicorn
from fastapi import FastAPI, HTTPException, Request
from fastapi.responses import HTMLResponse, JSONResponse, StreamingResponse

LLM_URL = os.getenv("LLM_URL", "http://localhost:1234/v1")  # OpenAI-compatible base URL
API_KEY = os.getenv("OMLX_API_KEY", "")  # bearer key for oMLX (any text for LM Studio)
PORT = int(os.getenv("PORT", "8090"))  # port of this chat app
# Bind address: 127.0.0.1 = this Mac only; 0.0.0.0 = reachable from the LAN (no login, so trusted networks only).
HOST = os.getenv("HOST", "127.0.0.1")
INDEX_HTML = Path(__file__).with_name("index.html")  # single-page UI
OMLX_DIR = Path.home() / ".omlx"  # oMLX config folder (per-model and global defaults)
# Saved chats, one JSON file per chat.
CHAT_DIR = Path(os.getenv("CHAT_DIR", Path(__file__).with_name("chats")))
CHAT_ID = re.compile(r"^[0-9a-f]{32}$")  # chat ids are uuid4 hex (also blocks path tricks)
# Decoding fields the UI may override per request.
PARAM_KEYS = ("temperature", "top_p", "top_k", "min_p", "presence_penalty", "repetition_penalty", "max_tokens")
# Decision APIs of oMLX the UI may call, by name -> path under LLM_URL.
DECISION_PATHS = {"systemone": "/systemone", "decisions": "/decisions"}

app = FastAPI(title="llm-chat")


def _headers() -> dict:
    """Returns the auth header for the LLM server."""
    return {"Authorization": f"Bearer {API_KEY}"} if API_KEY else {}


@app.get("/", response_class=HTMLResponse)
async def index() -> HTMLResponse:
    """Serves the chat page (never cached, so a reload always gets the newest version)."""
    return HTMLResponse(INDEX_HTML.read_text(), headers={"Cache-Control": "no-store"})


@app.get("/api/models")
async def models() -> JSONResponse:
    """Lists the model ids the LLM server offers."""
    async with httpx.AsyncClient(timeout=10) as client:
        r = await client.get(f"{LLM_URL}/models", headers=_headers())
        r.raise_for_status()
        return JSONResponse([m["id"] for m in r.json().get("data", [])])


def _read_json(path: Path) -> dict:
    """Reads a JSON file; returns {} if it is missing or invalid."""
    try:
        return json.loads(path.read_text())
    except (OSError, ValueError):
        return {}


def _chat_path(chat_id: str) -> Path:
    """Returns the file of one chat; rejects malformed ids."""
    if not CHAT_ID.match(chat_id):
        raise HTTPException(400, "bad chat id")
    return CHAT_DIR / f"{chat_id}.json"


@app.get("/api/chats")
async def list_chats() -> JSONResponse:
    """Lists saved chats, newest first: id, title, updated time."""
    chats = []
    for f in CHAT_DIR.glob("*.json"):
        c = _read_json(f)
        if c:
            chats.append({"id": f.stem, "title": c.get("title", ""), "updated": c.get("updated", 0)})
    return JSONResponse(sorted(chats, key=lambda c: c["updated"], reverse=True))


@app.get("/api/chats/{chat_id}")
async def get_chat(chat_id: str) -> JSONResponse:
    """Returns one saved chat."""
    c = _read_json(_chat_path(chat_id))
    if not c:
        raise HTTPException(404, "chat not found")
    return JSONResponse(c)


@app.put("/api/chats/{chat_id}")
async def save_chat(chat_id: str, request: Request) -> JSONResponse:
    """Saves one chat (whole object) to disk; write-then-rename so a crash never leaves half a file."""
    path = _chat_path(chat_id)
    chat = await request.json()
    chat["updated"] = time.time()
    CHAT_DIR.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(".tmp")
    tmp.write_text(json.dumps(chat, ensure_ascii=False, indent=1))
    tmp.replace(path)
    return JSONResponse({"ok": True, "updated": chat["updated"]})


@app.delete("/api/chats/{chat_id}")
async def delete_chat(chat_id: str) -> JSONResponse:
    """Deletes one saved chat."""
    _chat_path(chat_id).unlink(missing_ok=True)
    return JSONResponse({"ok": True})


@app.get("/api/config")
async def config(model: str) -> JSONResponse:
    """Returns the decoding settings the server applies to `model` when a request omits them."""
    # Precedence in oMLX: request > per-model settings > global `sampling` > built-in defaults.
    per_model = _read_json(OMLX_DIR / "model_settings.json").get("models", {}).get(model, {})
    sampling = _read_json(OMLX_DIR / "settings.json").get("sampling", {})
    builtin = {"min_p": 0.0, "presence_penalty": 0.0}
    out = {k: per_model.get(k, sampling.get(k, builtin.get(k))) for k in PARAM_KEYS}
    out["reasoning_effort"] = (per_model.get("chat_template_kwargs") or {}).get("reasoning_effort")
    out["mtp_enabled"] = per_model.get("mtp_enabled")
    out["llm_url"] = LLM_URL  # shown in the Decision view's curl example
    # Live limits (context window, output cap) from the running server.
    try:
        async with httpx.AsyncClient(timeout=5) as client:
            r = await client.get(f"{LLM_URL}/models/status", headers=_headers())
            status = r.json()
        for m in status.get("models", status if isinstance(status, list) else []):
            if m.get("id") == model:
                out["max_context_window"] = m.get("max_context_window")
                out["max_tokens"] = m.get("max_tokens") or out["max_tokens"]
                out["loaded"] = m.get("loaded")
    except (httpx.HTTPError, ValueError, AttributeError):
        pass  # not oMLX, or server down: show the file values only
    return JSONResponse(out)


@app.post("/api/chat")
async def chat(request: Request) -> StreamingResponse:
    """Streams one reply as JSON lines: reasoning/content deltas, then a metrics line."""
    body = await request.json()
    payload = {
        "model": body["model"],
        "messages": body["messages"],
        "stream": True,
        "stream_options": {"include_usage": True},
    }
    if body.get("reasoning_effort"):
        payload["reasoning_effort"] = body["reasoning_effort"]
    # Only overrides the user typed are sent; the rest stay at the server's defaults.
    for k, v in (body.get("params") or {}).items():
        if k in PARAM_KEYS and v is not None:
            payload[k] = v

    async def generate():
        """Relays the server's SSE stream as simplified JSON lines."""
        start = time.perf_counter()
        first = None  # time of the first visible token (client-side fallback for TTFT)
        n_chunks = 0  # streamed text chunks (fallback when the server sends no usage)
        usage = None
        try:
            async with httpx.AsyncClient(timeout=None) as client:
                async with client.stream("POST", f"{LLM_URL}/chat/completions",
                                         headers=_headers(), json=payload) as r:
                    if r.status_code != 200:
                        err = (await r.aread()).decode()[:500]
                        yield json.dumps({"type": "error", "text": f"HTTP {r.status_code}: {err}"}) + "\n"
                        return
                    async for line in r.aiter_lines():
                        if not line.startswith("data: ") or line == "data: [DONE]":
                            continue
                        chunk = json.loads(line[6:])
                        if chunk.get("usage"):
                            usage = chunk["usage"]
                        for choice in chunk.get("choices") or []:
                            delta = choice.get("delta") or {}
                            # Reasoning comes as reasoning_content (oMLX) or reasoning (others).
                            reasoning = delta.get("reasoning_content") or delta.get("reasoning")
                            for kind, text in (("reasoning", reasoning), ("content", delta.get("content"))):
                                if text:
                                    first = first or time.perf_counter()
                                    n_chunks += 1
                                    yield json.dumps({"type": kind, "text": text}) + "\n"
        except httpx.HTTPError as e:
            yield json.dumps({"type": "error", "text": f"connection error: {e}"}) + "\n"
            return
        total = time.perf_counter() - start
        # Prefer the server's own timings (oMLX extension); fall back to client-side estimates.
        u = usage or {}
        metrics = {
            "prompt_tokens": u.get("prompt_tokens"),
            "cached_tokens": (u.get("prompt_tokens_details") or {}).get("cached_tokens"),
            "prefill_s": u.get("prompt_eval_duration", u.get("time_to_first_token")),
            "prefill_tps": u.get("prompt_tokens_per_second"),
            "completion_tokens": u.get("completion_tokens", n_chunks),
            "reasoning_tokens": (u.get("completion_tokens_details") or {}).get("reasoning_tokens"),
            "generation_s": u.get("generation_duration"),
            "generation_tps": u.get("generation_tokens_per_second"),
            "ttft_s": u.get("time_to_first_token", round(first - start, 2) if first else None),
            "total_s": u.get("total_time", round(total, 2)),
            "server_timings": bool(u.get("generation_tokens_per_second")),
        }
        yield json.dumps({"type": "metrics", **metrics}) + "\n"

    return StreamingResponse(generate(), media_type="application/x-ndjson")


@app.post("/api/decide")
async def decide(request: Request) -> JSONResponse:
    """Forwards one decision request (System One or OpenAI Decisions) and returns the reply with its round-trip time."""
    body = await request.json()
    path = DECISION_PATHS.get(body.get("api"))
    if path is None:
        raise HTTPException(400, "unknown decision api")
    start = time.perf_counter()
    try:
        async with httpx.AsyncClient(timeout=600) as client:
            r = await client.post(f"{LLM_URL}{path}", headers=_headers(), json=body["payload"])
    except httpx.HTTPError as e:
        return JSONResponse({"status": 502, "elapsed_s": None, "response": {"error": f"connection error: {e}"}})
    elapsed = time.perf_counter() - start
    try:
        data = r.json()
    except ValueError:
        data = {"error": r.text[:2000]}
    return JSONResponse({"status": r.status_code, "elapsed_s": round(elapsed, 3), "response": data})


if __name__ == "__main__":
    uvicorn.run(app, host=HOST, port=PORT)
