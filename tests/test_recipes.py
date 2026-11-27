"""Recipes: step runner, pausing for approval, resuming, failures, validation, persistence."""
from fastapi.testclient import TestClient

from conftest import wait_run

NEGATIVE = "My order arrived broken and nobody replied."


def start(client, aid, text=NEGATIVE, **kw):
    return client.post(f"/api/automations/{aid}/run", json={"input": text, **kw})


def run(client, aid, text=NEGATIVE, **kw):
    r = start(client, aid, text, **kw)
    assert r.status_code == 200, r.text
    return wait_run(client, r.json()["id"])


def decide(client, approval_id, decision="approve", **kw):
    r = client.post(f"/api/approvals/{approval_id}/decision", json={"decision": decision, **kw})
    assert r.status_code == 200, r.text
    return wait_run(client, r.json()["id"])


def test_runs_start_in_the_background(client, sample_id):
    r = start(client, sample_id).json()
    assert r["status"] == "running"                     # returned immediately
    assert wait_run(client, r["id"])["status"] == "waiting_for_you"


def test_sample_automation_pauses_for_approval(client, sample_id):
    r = run(client, sample_id)
    assert r["status"] == "waiting_for_you"
    assert r["current_step"] == 2
    [ap] = r["approvals"]
    assert ap["status"] == "pending" and ap["kind"] == "ask" and "negative" in ap["preview"].lower()
    home = client.get("/api/home").json()
    assert [a["id"] for a in home["needs_you"]] == [ap["id"]]
    assert home["running"] == [] and home["paused"] is False


def test_approving_resumes_and_finishes_the_run(client, sample_id):
    ap = run(client, sample_id)["approvals"][0]["id"]
    done = decide(client, ap, note="Looks right")
    assert done["status"] == "completed" and done["summary"] == "Finished all 4 steps."
    messages = [e["message"] for e in done["events"]]
    assert any(m.startswith("You said yes") for m in messages)
    assert any("recorded inside lunitiAI only" in m for m in messages)
    assert client.get("/api/home").json()["done_today"][0]["id"] == done["id"]
    assert client.post(f"/api/approvals/{ap}/decision", json={"decision": "decline"}).status_code == 409


def test_declining_stops_the_run(client, sample_id):
    ap = run(client, sample_id)["approvals"][0]["id"]
    r = client.post(f"/api/approvals/{ap}/decision", json={"decision": "decline"}).json()
    assert r["status"] == "declined" and "Nothing else was done" in r["summary"]


def test_failed_check_stops_before_asking(client, sample_id, fake_ai):
    fake_ai.script = ["I'm not sure what this is."]
    r = run(client, sample_id)
    assert r["status"] == "failed"
    assert r["summary"].startswith("Stopped at “Make sure the answer contains a valid classification”")
    assert r["approvals"] == []
    assert [x["status"] for x in r["step_results"]] == ["done", "failed"]


def test_ai_failure_stops_the_run_in_plain_language(client, sample_id, fake_ai):
    fake_ai.script = [503, 503]
    r = run(client, sample_id)
    assert r["status"] == "failed"
    assert "The AI service had a problem on its side." in r["summary"]
    assert len(r["step_results"]) == 1 and r["step_results"][0]["status"] == "failed"


def test_multi_step_recipe_passes_outputs_forward(client, fake_ai):
    recipe = {"steps": [
        {"type": "ai", "label": "Summarise", "prompt": "Summarise: {{input}}", "save_as": "summary"},
        {"type": "ai", "label": "Title it", "prompt": "Give a title for: {{summary}}", "save_as": "title"},
        {"type": "check", "label": "Has a title", "target": "title", "checks": [{"type": "not_empty"}]},
        {"type": "note", "label": "Record", "text": "Saved the title."}]}
    a = client.post("/api/automations", json={"name": "Two AI steps", "recipe": recipe}).json()
    r = run(client, a["id"], "Quarterly report text")
    assert r["status"] == "completed"
    assert fake_ai.requests[1]["messages"][-1]["content"] == "Give a title for: Echo: Summarise: Quarterly report text"
    assert {"input", "summary", "title", "date", "time"} <= set(r["outputs"])


def test_recipe_validation(client):
    bad = {"name": "Bad", "recipe": {"steps": [{"type": "check", "label": "x", "target": "nothing",
                                                 "checks": [{"type": "not_empty"}]}]}}
    r = client.post("/api/automations", json=bad)
    assert r.status_code == 422 and "no earlier step creates" in r.text
    assert client.post("/api/automations", json={"name": "Empty", "recipe": {"steps": []}}).status_code == 422
    unknown = {"name": "U", "recipe": {"steps": [{"type": "click_screen", "label": "x"}]}}
    assert client.post("/api/automations", json=unknown).status_code == 422


def test_draft_cannot_run_and_duplicates_are_refused(client, sample_id):
    a = client.get(f"/api/automations/{sample_id}").json()
    body = {"name": a["name"], "description": a["description"], "status": "draft", "recipe": a["recipe"]}
    client.put(f"/api/automations/{sample_id}", json=body)
    assert start(client, sample_id).status_code == 409
    body["status"] = "active"
    client.put(f"/api/automations/{sample_id}", json=body)
    first = start(client, sample_id, client_request_id="same")
    assert first.status_code == 200
    wait_run(client, first.json()["id"])
    assert start(client, sample_id, client_request_id="same").status_code == 409


def test_editing_an_automation_does_not_change_a_waiting_run(client, sample_id):
    r = run(client, sample_id)
    a = client.get(f"/api/automations/{sample_id}").json()
    new_recipe = {"steps": [{"type": "note", "label": "Only step", "text": "Changed recipe."}]}
    client.put(f"/api/automations/{sample_id}", json={"name": a["name"], "status": "active", "recipe": new_recipe})
    done = decide(client, r["approvals"][0]["id"])
    assert done["summary"] == "Finished all 4 steps."


def test_activity_feed_is_plain_language(client, sample_id):
    run(client, sample_id)
    messages = [e["message"] for e in client.get("/api/activity").json()]
    assert "Started “Customer feedback sorter” by you." in messages
    assert any(m.startswith("Waiting for your OK") for m in messages)


def test_data_survives_restart_and_interrupted_runs_are_marked(client, sample_id, env):
    waiting = run(client, sample_id)
    from agent import db
    with db.connect() as conn:
        conn.execute("INSERT INTO runs(id, automation_id, status, recipe, input, created_at) VALUES"
                     " ('run_crashed', ?, 'running', '{\"steps\": []}', 'x', ?)", (sample_id, db.now()))
    from agent.main import app
    with TestClient(app) as again:
        assert again.get(f"/api/runs/{waiting['id']}").json()["status"] == "waiting_for_you"
        crashed = again.get("/api/runs/run_crashed").json()
        assert crashed["status"] == "failed" and "restarted" in crashed["summary"]


def test_deleting_an_automation_keeps_ai_call_records(client, sample_id):
    run(client, sample_id)
    assert client.get("/api/ai-calls").json()["total"] == 1
    assert client.delete(f"/api/automations/{sample_id}").status_code == 200
    assert client.get("/api/ai-calls").json()["total"] == 1


def test_technical_stats(client, sample_id, fake_ai):
    run(client, sample_id)
    fake_ai.script = [404]
    client.post("/api/quick-tasks", json={"prompt": "x"})
    s = client.get("/api/stats").json()
    assert (s["ai_calls"], s["success"], s["failed"]) == (2, 1, 1)
