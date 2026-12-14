"""Authenticated OpenAI + Anthropic compatible API gateway for local Ollama."""

from contextlib import asynccontextmanager
import hmac
import json
import os
from pathlib import Path
import secrets
import time
from typing import AsyncIterator

from fastapi import FastAPI, HTTPException, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse, StreamingResponse
import httpx

BASE_DIR = Path(__file__).resolve().parent
OLLAMA_BASE = os.environ.get("OLLAMA_BASE_URL", "http://127.0.0.1:11434")
DEFAULT_MODEL = os.environ.get("QWEN_MODEL", "qwen2.5-coder:7b")
KEY_FILE = Path(os.environ.get("QWEN_API_KEY_FILE", str(BASE_DIR / ".qwen_api_key")))

HOP_BY_HOP = {
    "connection",
    "keep-alive",
    "proxy-authenticate",
    "proxy-authorization",
    "te",
    "trailers",
    "transfer-encoding",
    "upgrade",
    "content-length",
    "content-encoding",
}


def load_or_create_api_key() -> str:
    """Load persistent API key from disk or generate a new one."""
    if KEY_FILE.exists():
        key = KEY_FILE.read_text(encoding="utf-8").strip()
        if key:
            return key
    key = "sk-qwen-" + secrets.token_urlsafe(24)
    KEY_FILE.write_text(key + "\n", encoding="utf-8")
    os.chmod(KEY_FILE, 0o600)
    return key


API_KEY = load_or_create_api_key()
_cached_models: set[str] = {DEFAULT_MODEL}
_cache_ts: float = 0.0


@asynccontextmanager
async def lifespan(app: FastAPI):
    app.state.client = httpx.AsyncClient(
        base_url=OLLAMA_BASE,
        timeout=httpx.Timeout(300.0, connect=10.0),
    )
    try:
        yield
    finally:
        await app.state.client.aclose()


app = FastAPI(title="Colab Qwen2.5-Coder API", lifespan=lifespan)

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)


def extract_token(request: Request) -> str:
    """Extract Bearer or Anthropic x-api-key token from request headers."""
    auth = request.headers.get("authorization", "")
    if auth.lower().startswith("bearer "):
        return auth[7:].strip()
    return request.headers.get("x-api-key", "").strip()


def verify_auth(request: Request) -> None:
    """Reject requests missing a valid API key."""
    token = extract_token(request)
    if not token or not hmac.compare_digest(token, API_KEY):
        raise HTTPException(
            status_code=401,
            detail={
                "type": "error",
                "error": {
                    "type": "authentication_error",
                    "message": "Invalid or missing API key. Use Authorization: Bearer <key> or x-api-key: <key>.",
                },
            },
        )


async def get_installed_models(client: httpx.AsyncClient) -> set[str]:
    """Return installed Ollama model names with a 30s cache."""
    global _cached_models, _cache_ts
    now = time.monotonic()
    if now - _cache_ts < 30.0:
        return _cached_models
    try:
        resp = await client.get("/api/tags", timeout=5.0)
        if resp.status_code == 200:
            models = {m["name"] for m in resp.json().get("models", []) if "name" in m}
            if models:
                _cached_models = models
                _cache_ts = now
    except Exception:
        pass
    return _cached_models


def filter_headers(headers: httpx.Headers) -> dict[str, str]:
    """Strip hop-by-hop headers before returning upstream response."""
    return {k: v for k, v in headers.items() if k.lower() not in HOP_BY_HOP}


@app.get("/health")
async def health():
    return {"status": "ok", "default_model": DEFAULT_MODEL}


@app.post("/v1/messages/count_tokens")
async def count_tokens(request: Request):
    """Support Anthropic token counting endpoint with local fallback estimation."""
    verify_auth(request)
    raw = await request.body()
    client: httpx.AsyncClient = request.app.state.client
    try:
        resp = await client.post(
            "/v1/messages/count_tokens",
            content=raw,
            headers={"Content-Type": "application/json"},
            timeout=10.0,
        )
        if resp.status_code != 404:
            return StreamingResponse(
                iter([resp.content]),
                status_code=resp.status_code,
                headers=filter_headers(resp.headers),
                media_type=resp.headers.get("content-type", "application/json"),
            )
    except Exception:
        pass
    return JSONResponse({"input_tokens": max(1, len(raw) // 4)})


@app.api_route("/{full_path:path}", methods=["GET", "POST", "PUT", "DELETE", "PATCH"])
async def proxy(full_path: str, request: Request):
    """Forward authenticated OpenAI/Anthropic/Ollama requests to local Ollama."""
    verify_auth(request)
    client: httpx.AsyncClient = request.app.state.client
    raw_body = await request.body()

    content_type = request.headers.get("content-type", "")
    if raw_body and "application/json" in content_type.lower():
        try:
            payload = json.loads(raw_body)
            if isinstance(payload, dict) and "model" in payload:
                installed = await get_installed_models(client)
                if str(payload.get("model") or "") not in installed:
                    payload["model"] = DEFAULT_MODEL
                raw_body = json.dumps(payload).encode("utf-8")
        except json.JSONDecodeError:
            pass

    fwd_headers = {
        k: v
        for k, v in request.headers.items()
        if k.lower() not in (HOP_BY_HOP | {"host", "authorization", "x-api-key", "accept-encoding"})
    }

    target_path = "/" + full_path
    if request.url.query:
        target_path = f"{target_path}?{request.url.query}"

    upstream_req = client.build_request(
        method=request.method,
        url=target_path,
        headers=fwd_headers,
        content=raw_body,
    )
    upstream_resp = await client.send(upstream_req, stream=True)

    async def body_stream() -> AsyncIterator[bytes]:
        try:
            async for chunk in upstream_resp.aiter_bytes():
                yield chunk
        finally:
            await upstream_resp.aclose()

    return StreamingResponse(
        body_stream(),
        status_code=upstream_resp.status_code,
        headers=filter_headers(upstream_resp.headers),
        media_type=upstream_resp.headers.get("content-type"),
    )
