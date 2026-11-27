"""Shareable-app features: local-only safety checks and connecting your own AI service in the app."""


def test_requests_for_other_hosts_are_refused(client):
    assert client.get("/api/health").status_code == 200
    r = client.get("/api/health", headers={"host": "attacker.example"})       # DNS-rebinding style request
    assert r.status_code == 403 and "this computer" in r.json()["detail"]


def test_other_websites_cannot_send_commands(client):
    r = client.post("/api/stop-everything", headers={"origin": "https://evil.example"})
    assert r.status_code == 403
    assert client.get("/api/health").json()["paused"] is False                 # nothing happened
    assert client.post("/api/stop-everything", headers={"origin": "http://127.0.0.1:8100"}).status_code == 200
    client.post("/api/resume", headers={"origin": "http://localhost:8100"})


def test_presets_are_offered(client):
    names = [p["name"] for p in client.get("/api/connection/presets").json()]
    assert names[:4] == ["FreeLLMAPI", "Groq", "OpenRouter", "OpenAI"]


def test_connecting_your_own_ai_in_the_app(client, fake_ai):
    r = client.put("/api/connection", json={"provider_name": "Groq", "base_url": "https://api.groq.com/openai/v1/",
                                            "api_key": "gsk_person_secret_key_123456", "default_model": "fake-model"})
    assert r.status_code == 200, r.text
    s = r.json()
    assert s["provider"] == "Groq" and s["base_url"] == "https://api.groq.com/openai/v1" and s["key_configured"]
    assert "gsk_person_secret_key_123456" not in str(s)                     # never shown in full
    call = client.post("/api/quick-tasks", json={"prompt": "hi"}).json()
    assert call["status"] == "failed" and call["error_type"] == "authentication"   # the new key really is used
    assert call["provider"] == "Groq" and fake_ai.requests == []
    from agent import secrets_store
    assert secrets_store.get("ai_api_key") == "gsk_person_secret_key_123456"
    from agent import db
    with db.connect() as conn:                                                 # not stored in the database
        dump = "\n".join(str(tuple(row)) for row in conn.execute("SELECT * FROM settings"))
    assert "gsk_person_secret_key_123456" not in dump


def test_forgetting_the_key(client):
    client.put("/api/connection", json={"provider_name": "X", "base_url": "https://x.example/v1", "api_key": "k-123"})
    from agent import secrets_store
    assert secrets_store.get("ai_api_key") == "k-123"
    client.delete("/api/connection/key")
    assert secrets_store.get("ai_api_key") is None


def test_connection_input_is_validated(client):
    assert client.put("/api/connection", json={"provider_name": "X", "base_url": "file:///C:/x"}).status_code == 422
    assert client.put("/api/connection", json={"provider_name": "", "base_url": "https://x.example/v1"}).status_code == 422
