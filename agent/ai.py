"""Client for any OpenAI-compatible AI endpoint (default: the FreeLLMAPI desktop app).

Ported from the MVP's llm.py. Uses only documented FreeLLMAPI behaviour:
  POST /chat/completions, GET /models?available=true,
  X-Routed-Via (<platform>/<model>), X-Fallback-Attempts / X-Fallback-Trail headers.
The API key never leaves this process and is never logged or stored.
"""
import asyncio
import time
from dataclasses import dataclass
from urllib.parse import unquote

import httpx

from . import config

# Tests replace this with an httpx.MockTransport so no real AI is called.
_transport: httpx.AsyncBaseTransport | None = None


def set_transport(transport: httpx.AsyncBaseTransport | None) -> None:
    global _transport
    _transport = transport


def key_configured() -> bool:
    return bool(config.ai_api_key())


def masked_key() -> str | None:
    k = config.ai_api_key()
    if not k:
        return None
    return f"{k[:10]}…{k[-4:]}" if len(k) > 18 else "configured (hidden)"


class AIError(Exception):
    def __init__(self, error_type: str, message: str, http_status: int | None = None):
        super().__init__(message)
        self.error_type = error_type
        self.message = message
        self.http_status = http_status


@dataclass
class AIResult:
    content: str
    model_used: str | None
    upstream_provider: str | None
    latency_ms: int
    input_tokens: int | None
    output_tokens: int | None
    total_tokens: int | None
    fallback_attempts: int | None
    fallback_trail: str | None
    finish_reason: str | None


def _client(timeout: httpx.Timeout) -> httpx.AsyncClient:
    return httpx.AsyncClient(timeout=timeout, transport=_transport)


def _headers() -> dict:
    if not key_configured():
        raise AIError("configuration", "No AI key is set. Add LUNITI_AI_API_KEY to the .env file and restart lunitiAI.")
    return {"Authorization": f"Bearer {config.ai_api_key()}", "Content-Type": "application/json"}


def _error_message(resp: httpx.Response) -> str:
    try:
        data = resp.json()
        err = data.get("error", data)
        return str(err.get("message") or err)[:1000] if isinstance(err, dict) else str(err)[:1000]
    except Exception:
        return (resp.text or resp.reason_phrase or "")[:1000]


def _classify_status(code: int) -> str:
    if code in (401, 403):
        return "authentication"
    if code == 429:
        return "rate_limited"
    if 400 <= code < 500:
        return "bad_request"
    return "provider_error"


def _connection_error() -> AIError:
    return AIError("connection", f"Could not reach {config.ai_provider_name()} at {config.ai_base_url()}. Is it running?")


async def chat(prompt: str, model: str, system_prompt: str | None = None,
               temperature: float | None = None) -> AIResult:
    messages = ([{"role": "system", "content": system_prompt}] if system_prompt else []) + \
               [{"role": "user", "content": prompt}]
    body: dict = {"model": model, "messages": messages, "stream": False}
    if temperature is not None:
        body["temperature"] = temperature
    headers = _headers()
    start = time.perf_counter()
    limit = config.ai_timeout_seconds()
    try:
        async with _client(httpx.Timeout(limit, connect=10)) as client:
            # httpx's timeout only covers the gap between bytes, so a server that trickles data could keep
            # a request open forever (seen live: an hour). This is a hard deadline for the whole answer.
            resp = await asyncio.wait_for(
                client.post(f"{config.ai_base_url()}/chat/completions", json=body, headers=headers), limit + min(5.0, limit))
    except httpx.ConnectError:
        raise _connection_error()
    except (httpx.TimeoutException, asyncio.TimeoutError):
        raise AIError("timeout", f"The AI did not answer within {limit:.0f} seconds.")
    except httpx.HTTPError as e:
        raise AIError("network", f"Network problem while talking to {config.ai_provider_name()}: {type(e).__name__}")
    latency_ms = int((time.perf_counter() - start) * 1000)

    if resp.status_code >= 400:
        raise AIError(_classify_status(resp.status_code),
                      f"{config.ai_provider_name()} returned HTTP {resp.status_code}: {_error_message(resp)}",
                      resp.status_code)
    try:
        data = resp.json()
        choice = data["choices"][0]
        content = choice.get("message", {}).get("content") or ""
    except Exception:
        raise AIError("invalid_response", f"{config.ai_provider_name()} sent a reply that is not valid chat JSON.")

    routed = unquote(resp.headers.get("x-routed-via", "")) or None
    upstream, routed_model = (routed.split("/", 1) if routed and "/" in routed else (None, routed))
    usage = data.get("usage") or {}
    fa = resp.headers.get("x-fallback-attempts")
    return AIResult(
        content=content,
        model_used=routed_model or data.get("model"),
        upstream_provider=upstream,
        latency_ms=latency_ms,
        input_tokens=usage.get("prompt_tokens"),
        output_tokens=usage.get("completion_tokens"),
        total_tokens=usage.get("total_tokens"),
        fallback_attempts=int(fa) if fa and fa.isdigit() else None,
        fallback_trail=unquote(resp.headers.get("x-fallback-trail", "")) or None,
        finish_reason=choice.get("finish_reason"),
    )


async def list_models() -> dict:
    headers = _headers()
    start = time.perf_counter()
    try:
        async with _client(httpx.Timeout(20, connect=10)) as client:
            resp = await client.get(f"{config.ai_base_url()}/models", params={"available": "true"}, headers=headers)
    except httpx.ConnectError:
        raise _connection_error()
    except httpx.TimeoutException:
        raise AIError("timeout", "Listing AI models timed out.")
    latency_ms = int((time.perf_counter() - start) * 1000)
    if resp.status_code >= 400:
        raise AIError(_classify_status(resp.status_code),
                      f"{config.ai_provider_name()} returned HTTP {resp.status_code}: {_error_message(resp)}", resp.status_code)
    data = resp.json()
    models = []
    for m in (data.get("data", []) if isinstance(data, dict) else []):
        mid = m.get("id")
        if not mid:
            continue
        status = m.get("execution_status")
        if status and status != "ready" and not str(mid).startswith(("auto", "fusion")):
            continue
        models.append({"id": mid, "owned_by": m.get("owned_by"), "execution_status": status})
    return {"models": models, "latency_ms": latency_ms}
