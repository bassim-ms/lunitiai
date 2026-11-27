"""AI calls: recording, timeline events, retries and failures (ported MVP behaviour)."""


def kinds(call):
    return [e["kind"] for e in call["events"]]


def test_success_is_recorded_with_metadata_and_timeline(client):
    r = client.post("/api/quick-tasks", json={"prompt": "Say hello", "client_request_id": "a1"})
    assert r.status_code == 200
    c = r.json()
    assert c["status"] == "success"
    assert c["response"] == "Echo: Say hello"
    assert c["model_requested"] == "auto:reliable"            # default model from config
    assert (c["upstream_provider"], c["model_used"]) == ("fakeprovider", "fake-model")
    assert (c["input_tokens"], c["output_tokens"], c["total_tokens"]) == (20, 10, 30)
    assert kinds(c) == ["request_received", "validation_completed", "ai_request_started",
                        "ai_response_received", "execution_stored"]
    assert all(e["message"] for e in c["events"])            # every event has plain language


def test_temporary_error_is_retried_once(client, fake_ai):
    fake_ai.script = [503, "Recovered answer"]
    c = client.post("/api/quick-tasks", json={"prompt": "x"}).json()
    assert c["status"] == "success" and c["response"] == "Recovered answer"
    assert "ai_request_retry" in kinds(c)
    assert len(fake_ai.requests) == 2


def test_two_temporary_errors_fail_with_plain_explanation(client, fake_ai):
    fake_ai.script = [503, 503]
    c = client.post("/api/quick-tasks", json={"prompt": "x"}).json()
    assert c["status"] == "failed" and c["error_type"] == "provider_error"
    assert c["plain_error"] == "The AI service had a problem on its side."
    assert kinds(c)[-2:] == ["ai_request_failed", "execution_stored"]


def test_permanent_error_is_not_retried(client, fake_ai):
    fake_ai.script = [404]
    c = client.post("/api/quick-tasks", json={"prompt": "x"}).json()
    assert c["status"] == "failed" and c["error_type"] == "bad_request"
    assert len(fake_ai.requests) == 1


def test_missing_key_is_recorded_as_configuration_failure(client, monkeypatch):
    monkeypatch.setenv("LUNITI_AI_API_KEY", "")
    c = client.post("/api/quick-tasks", json={"prompt": "x"}).json()
    assert c["status"] == "failed" and c["error_type"] == "configuration"


def test_duplicate_and_blank_requests_are_rejected(client):
    assert client.post("/api/quick-tasks", json={"prompt": "x", "client_request_id": "dup"}).status_code == 200
    assert client.post("/api/quick-tasks", json={"prompt": "x", "client_request_id": "dup"}).status_code == 409
    assert client.post("/api/quick-tasks", json={"prompt": "   "}).status_code == 422


def test_listing_filters_and_detail(client, fake_ai):
    client.post("/api/quick-tasks", json={"prompt": "first"})
    fake_ai.script = [404]
    client.post("/api/quick-tasks", json={"prompt": "second"})
    assert client.get("/api/ai-calls").json()["total"] == 2
    failed = client.get("/api/ai-calls", params={"status": "failed"}).json()
    assert failed["total"] == 1 and failed["items"][0]["prompt"] == "second"
    assert client.get("/api/ai-calls", params={"q": "first"}).json()["total"] == 1
    assert client.get("/api/ai-calls/nope").status_code == 404


def test_models_and_connection_test(client):
    ids = [m["id"] for m in client.get("/api/models").json()["models"]]
    assert "fake-model" in ids and "no-key-model" not in ids
    t = client.post("/api/settings/test").json()
    assert t["ok"] and t["models_ready"] == 1


def test_default_model_setting_is_used(client, fake_ai):
    assert client.put("/api/settings", json={"default_model": "fake-model"}).json()["default_model"] == "fake-model"
    client.post("/api/quick-tasks", json={"prompt": "x"})
    assert fake_ai.requests[-1]["model"] == "fake-model"


def test_key_is_never_returned(client):
    s = client.get("/api/settings").json()
    assert s["key_configured"] is True
    assert "test-key" not in str(s)
