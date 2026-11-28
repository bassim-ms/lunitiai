"""Test setup: a temporary database and a fake OpenAI-compatible AI provider (no real AI is called)."""
import asyncio
import json
import time

import httpx
import pytest
from fastapi.testclient import TestClient


class FakeAI:
    """Pretends to be FreeLLMAPI. `script` holds queued responses: an int is an HTTP error status,
    a str is a successful answer. When the script is empty it answers sensibly by itself."""

    def __init__(self):
        self.script: list = []
        self.requests: list[dict] = []
        self.delay = 0.0          # seconds the fake AI "thinks" (used to test Stop)

    async def handler(self, request: httpx.Request) -> httpx.Response:
        if self.delay and not request.url.path.endswith("/models"):
            await asyncio.sleep(self.delay)
        return self._respond(request)

    def _respond(self, request: httpx.Request) -> httpx.Response:
        if request.headers.get("authorization") != "Bearer test-key":
            return httpx.Response(401, json={"error": {"message": "Invalid API key"}})
        if request.url.path.endswith("/models"):
            return httpx.Response(200, json={"data": [
                {"id": "auto", "owned_by": "router"}, {"id": "auto:reliable", "owned_by": "router"},
                {"id": "fake-model", "owned_by": "fake", "execution_status": "ready"},
                {"id": "no-key-model", "owned_by": "x", "execution_status": "needsKey"}]})
        body = json.loads(request.content)
        self.requests.append(body)
        if self.script:
            item = self.script.pop(0)
            if isinstance(item, int):
                return httpx.Response(item, json={"error": {"message": f"fake error {item}"}})
            return self._ok(item, body)
        text = body["messages"][-1]["content"]
        if "classify" in text.lower():
            answer = ("CLASSIFICATION: negative\nREASON: The product arrived broken." if "broken" in text
                      else "CLASSIFICATION: positive\nREASON: The customer is happy.")
        else:
            answer = f"Echo: {text[:60]}"
        return self._ok(answer, body)

    @staticmethod
    def _ok(answer: str, body: dict) -> httpx.Response:
        model = "fake-model" if body["model"].startswith("auto") else body["model"]
        return httpx.Response(200, headers={"X-Routed-Via": f"fakeprovider/{model}"}, json={
            "id": "x", "object": "chat.completion", "model": model,
            "choices": [{"index": 0, "message": {"role": "assistant", "content": answer}, "finish_reason": "stop"}],
            "usage": {"prompt_tokens": 20, "completion_tokens": 10, "total_tokens": 30}})


@pytest.fixture
def fake_ai():
    return FakeAI()


@pytest.fixture
def env(tmp_path, monkeypatch, fake_ai):
    monkeypatch.setenv("LUNITI_DB_PATH", str(tmp_path / "test.db"))
    monkeypatch.setenv("LUNITI_AI_API_KEY", "test-key")
    monkeypatch.setenv("LUNITI_AI_BASE_URL", "http://fake-ai.local/v1")
    monkeypatch.setenv("LUNITI_AI_DEFAULT_MODEL", "auto:reliable")
    from agent import activity, ai, files, main, permissions, secrets_store
    monkeypatch.setattr(secrets_store, "USE_KEYRING", False)         # never touch the real Credential Manager
    secrets_store._memory.clear()
    monkeypatch.setattr(main, "ALLOWED_HOSTS", {"127.0.0.1", "localhost", "testserver"})
    monkeypatch.setattr(activity, "RETRY_DELAY_S", 0)
    from agent import agent as agent_mod
    monkeypatch.setattr(agent_mod, "AI_RETRY_DELAYS", (0, 0, 0))
    monkeypatch.setattr(agent_mod, "AI_MIN_GAP_S", 0)
    monkeypatch.setattr(files, "SETTLE_SECONDS", 0)                 # test files are brand new
    monkeypatch.setattr(permissions, "blocked_roots", lambda: [])   # pytest's tmp folders live under AppData
    monkeypatch.setattr(main, "RUN_TRIGGERS", False)                # tests call triggers.tick() themselves
    ai.set_transport(httpx.MockTransport(fake_ai.handler))
    yield tmp_path
    ai.set_transport(None)


@pytest.fixture
def client(env):
    from agent.main import app
    with TestClient(app) as c:
        yield c


def wait_run(client, run_id, timeout=5.0):
    """Runs happen in the background now: poll until the run is no longer 'running'."""
    deadline = time.time() + timeout
    while True:
        r = client.get(f"/api/runs/{run_id}").json()
        if r["status"] != "running":
            return r
        if time.time() > deadline:
            raise AssertionError(f"run {run_id} still running: {r.get('progress')}")
        time.sleep(0.02)


@pytest.fixture
def sample_id(client):
    return next(a["id"] for a in client.get("/api/automations").json() if a["name"] == "Customer feedback sorter")
