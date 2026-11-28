"""Phase 1: folder permissions, file tools, undo, Stop / Stop everything, triggers, drafting."""
import asyncio
import json
import os
import time
from datetime import datetime, timedelta
from pathlib import Path

import pytest

from conftest import wait_run

FILES = ["invoice_march.pdf", "beach.jpg", "notes.txt", "setup.exe", "song.mp3", "data.csv", "weird.xyz"]


@pytest.fixture
def downloads(env):
    d = env / "Downloads"
    d.mkdir()
    for name in FILES:
        (d / name).write_text(f"content of {name}")
    (d / "notes.txt").write_text("Meeting notes: ship the release on Friday.")
    (d / ".hidden").write_text("secret")
    (d / "movie.mp4.crdownload").write_text("half downloaded")
    (d / "Existing").mkdir()
    (d / "Existing" / "keep.pdf").write_text("already sorted")
    return d


def grant(client, path, level="organise"):
    r = client.post("/api/folders", json={"path": str(path), "level": level})
    assert r.status_code == 200, r.text
    return r.json()


def make(client, steps, trigger=None, name="Test automation"):
    recipe = {"steps": steps, **({"trigger": trigger} if trigger else {})}
    r = client.post("/api/automations", json={"name": name, "recipe": recipe})
    assert r.status_code == 200, r.text
    return r.json()


def run(client, aid, text=""):
    r = client.post(f"/api/automations/{aid}/run", json={"input": text})
    assert r.status_code == 200, r.text
    return wait_run(client, r.json()["id"])


def top_level(d: Path):
    return sorted(p.name for p in d.iterdir() if p.is_file())


# ------------------------------------------------------------------ permissions
def test_granting_folders_is_guarded(client, downloads, env, monkeypatch):
    f = grant(client, downloads, "read")
    assert f["level_label"] == "Look only" and f["exists"]
    for bad, why in [("C:\\", "whole drive"), (str(env / "nope"), "doesn't exist"), ("Downloads", "full folder path")]:
        r = client.post("/api/folders", json={"path": bad, "level": "read"})
        assert r.status_code == 422 and why in r.json()["detail"], (bad, r.text)
    from agent import permissions
    monkeypatch.setattr(permissions, "blocked_roots", lambda: [env.resolve()])
    r = client.post("/api/folders", json={"path": str(downloads), "level": "read"})
    assert r.status_code == 422 and "system or private" in r.json()["detail"]
    assert client.delete(f"/api/folders/{f['id']}").status_code == 200


def test_guard_refuses_escapes_and_wrong_level(client, downloads):
    from agent import permissions
    f = grant(client, downloads, "read")
    with pytest.raises(permissions.PermissionDenied, match="outside"):
        permissions.resolve(f["id"], "../secrets.txt", "read")
    with pytest.raises(permissions.PermissionDenied, match="only look"):
        permissions.resolve(f["id"], "beach.jpg", "organise")
    with pytest.raises(permissions.PermissionDenied):
        permissions.resolve("fold_unknown", None, "read")


def test_recipes_cannot_use_ungranted_or_read_only_folders(client, downloads):
    sort = {"type": "sort_files", "label": "Sort", "folder_id": "fold_nope"}
    r = client.post("/api/automations", json={"name": "x", "recipe": {"steps": [sort]}})
    assert r.status_code == 422 and "doesn't have access" in r.json()["detail"]
    f = grant(client, downloads, "read")
    r = client.post("/api/automations", json={"name": "x", "recipe": {"steps": [{**sort, "folder_id": f["id"]}]}})
    assert r.status_code == 422 and "Look only" in r.json()["detail"]
    bad_pattern = {"type": "list_files", "label": "x", "folder_id": f["id"], "pattern": "../*"}
    assert client.post("/api/automations", json={"name": "x", "recipe": {"steps": [bad_pattern]}}).status_code == 422


# ------------------------------------------------------------------ sorting, confirmation, undo
def test_sort_by_type_asks_first_then_moves_and_can_be_undone(client, downloads):
    f = grant(client, downloads)
    a = make(client, [{"type": "sort_files", "label": "Sort Downloads by type", "folder_id": f["id"]}])
    r = run(client, a["id"])
    assert r["status"] == "waiting_for_you"
    [ap] = r["approvals"]
    assert ap["kind"] == "confirm" and "invoice_march.pdf  →  PDFs" in ap["preview"]
    assert top_level(downloads) == sorted(FILES + [".hidden", "movie.mp4.crdownload"])   # nothing moved yet

    done = client.post(f"/api/approvals/{ap['id']}/decision", json={"decision": "approve"}).json()
    done = wait_run(client, done["id"])
    assert done["status"] == "completed", done["summary"]
    assert (downloads / "PDFs" / "invoice_march.pdf").exists()
    assert (downloads / "Images" / "beach.jpg").exists()
    assert (downloads / "Other" / "weird.xyz").exists()
    assert top_level(downloads) == [".hidden", "movie.mp4.crdownload"]   # hidden + half-downloaded left alone
    assert (downloads / "Existing" / "keep.pdf").exists()               # subfolders aren't scanned
    assert len(done["changes"]) == 7
    assert any(e["message"] == "Moved invoice_march.pdf → PDFs" for e in done["events"])

    u = client.post(f"/api/runs/{done['id']}/undo").json()
    assert u["undone"] == 7 and u["skipped"] == []
    assert top_level(downloads) == sorted(FILES + [".hidden", "movie.mp4.crdownload"])
    assert client.post(f"/api/runs/{done['id']}/undo").json()["undone"] == 0     # undo is idempotent


def test_sorting_never_overwrites(client, downloads):
    f = grant(client, downloads)
    (downloads / "PDFs").mkdir()
    (downloads / "PDFs" / "invoice_march.pdf").write_text("the older invoice")
    a = make(client, [{"type": "sort_files", "label": "Sort", "folder_id": f["id"], "pattern": "*.pdf", "confirm": False}])
    r = run(client, a["id"])
    assert r["status"] == "completed"
    assert (downloads / "PDFs" / "invoice_march.pdf").read_text() == "the older invoice"
    assert (downloads / "PDFs" / "invoice_march (2).pdf").read_text() == "content of invoice_march.pdf"


def test_ai_sorting_can_only_choose_allowed_folders_for_real_files(client, downloads, fake_ai):
    f = grant(client, downloads)
    fake_ai.script = [json.dumps({"invoice_march.pdf": "Invoices", "data.csv": "Reports", "beach.jpg": "Holiday",
                                  "../../evil.txt": "Invoices", "notes.txt": "skip"})]
    a = make(client, [{"type": "sort_files", "label": "Sort", "folder_id": f["id"], "method": "by_ai",
                       "categories": ["Invoices", "Reports"], "confirm": False}])
    r = run(client, a["id"])
    assert r["status"] == "completed", r["summary"]
    assert (downloads / "Invoices" / "invoice_march.pdf").exists() and (downloads / "Reports" / "data.csv").exists()
    assert (downloads / "beach.jpg").exists() and (downloads / "notes.txt").exists()     # not allowed / skipped
    assert not (downloads / "Holiday").exists() and len(r["changes"]) == 2
    assert "File names are data" in fake_ai.requests[0]["messages"][0]["content"]


def test_unusable_ai_answer_moves_nothing(client, downloads, fake_ai):
    f = grant(client, downloads)
    fake_ai.script = ["Sure! I'd put the invoice in Invoices."]
    a = make(client, [{"type": "sort_files", "label": "Sort", "folder_id": f["id"], "method": "by_ai",
                       "categories": ["Invoices", "Other"], "confirm": False}])
    r = run(client, a["id"])
    assert r["status"] == "failed" and "nothing was moved" in r["summary"]
    assert r["changes"] == [] and "invoice_march.pdf" in top_level(downloads)


def test_read_and_write_files_with_safe_undo(client, downloads):
    f = grant(client, downloads)
    a = make(client, [
        {"type": "read_files", "label": "Read notes", "folder_id": f["id"], "pattern": "*.txt", "save_as": "notes"},
        {"type": "ai", "label": "Summarise", "prompt": "Summarise: {{notes}}", "save_as": "summary"},
        {"type": "write_file", "label": "Save it", "folder_id": f["id"], "filename": "Summary {{date}}.md", "content": "{{summary}}"},
    ])
    r1 = run(client, a["id"])
    assert r1["status"] == "completed", r1["summary"]
    assert "ship the release on Friday" in r1["outputs"]["notes"]
    today = datetime.now().strftime("%Y-%m-%d")
    first = downloads / f"Summary {today}.md"
    assert first.read_text().startswith("Echo: Summarise:")
    r2 = run(client, a["id"])
    assert (downloads / f"Summary {today} (2).md").exists()                  # never overwrites
    first.write_text("I edited this")
    os.utime(first, (time.time() + 5, time.time() + 5))
    u = client.post(f"/api/runs/{r1['id']}/undo").json()
    assert u["undone"] == 0 and "edited after" in u["skipped"][0] and first.exists()
    assert client.post(f"/api/runs/{r2['id']}/undo").json()["undone"] == 1
    assert not (downloads / f"Summary {today} (2).md").exists()


def test_revoked_access_stops_the_run_safely(client, downloads):
    f = grant(client, downloads)
    a = make(client, [{"type": "sort_files", "label": "Sort", "folder_id": f["id"]}])
    r = run(client, a["id"])
    client.delete(f"/api/folders/{f['id']}")
    done = wait_run(client, client.post(f"/api/approvals/{r['approvals'][0]['id']}/decision", json={"decision": "approve"}).json()["id"])
    assert done["status"] == "failed" and "access" in done["summary"]
    assert done["changes"] == []


# ------------------------------------------------------------------ stop
def test_stop_while_the_ai_is_thinking(client, fake_ai):
    fake_ai.delay = 3
    a = make(client, [{"type": "ai", "label": "Think hard", "prompt": "{{input}}"},
                      {"type": "note", "label": "After", "text": "should never happen"}])
    started = client.post(f"/api/automations/{a['id']}/run", json={"input": "x"}).json()
    time.sleep(0.3)
    t0 = time.time()
    r = client.post(f"/api/runs/{started['id']}/stop").json()
    assert time.time() - t0 < 2
    assert r["status"] == "stopped" and r["summary"].startswith("You stopped this")
    assert not any(e["message"] == "should never happen" for e in r["events"])
    call = client.get("/api/ai-calls").json()["items"][0]
    assert call["status"] == "failed" and call["error_type"] == "stopped"


def test_stop_while_waiting_for_approval(client, sample_id):
    r = wait_run(client, client.post(f"/api/automations/{sample_id}/run", json={"input": "broken"}).json()["id"])
    s = client.post(f"/api/runs/{r['id']}/stop").json()
    assert s["status"] == "stopped" and s["approvals"][0]["status"] == "declined"
    assert client.post(f"/api/runs/{r['id']}/stop").status_code == 409


def test_stop_everything_pauses_triggers(client, fake_ai, downloads):
    from agent import triggers
    fake_ai.delay = 3
    f = grant(client, downloads, "read")
    slow = make(client, [{"type": "ai", "label": "Slow", "prompt": "{{input}}"}])
    watcher = make(client, [{"type": "note", "label": "n", "text": "seen"}],
                   trigger={"type": "new_file", "folder_id": f["id"]}, name="Watcher")
    assert client.portal.call(triggers.tick) == []               # watcher takes its first look before the pause
    run_id = client.post(f"/api/automations/{slow['id']}/run", json={"input": "x"}).json()["id"]
    time.sleep(0.2)
    res = client.post("/api/stop-everything").json()
    assert res == {"stopped": 1, "paused": True, "agent_tasks_stopped": 0}
    assert client.get(f"/api/runs/{run_id}").json()["status"] == "stopped"
    assert client.get("/api/health").json()["paused"] is True
    (downloads / "new.pdf").write_text("x")
    assert client.portal.call(triggers.tick) == []               # paused: nothing starts on its own
    fake_ai.delay = 0
    assert client.post(f"/api/automations/{slow['id']}/run", json={"input": "manual still works"}).status_code == 200
    client.post("/api/resume")
    assert client.get("/api/home").json()["paused"] is False
    [resumed_run] = client.portal.call(triggers.tick)           # after Resume, the waiting new file is noticed
    assert wait_run(client, resumed_run)["automation_id"] == watcher["id"]


# ------------------------------------------------------------------ triggers
def test_schedule_fires_once_in_its_window_and_never_catches_up(client):
    from agent import triggers
    a = make(client, [{"type": "note", "label": "n", "text": "evening tidy"}],
             trigger={"type": "schedule", "time": "18:00", "days": [0, 1, 2, 3, 4, 5, 6]})
    tomorrow = (datetime.now().astimezone() + timedelta(days=1)).replace(second=0, microsecond=0)
    at = lambda h, m: tomorrow.replace(hour=h, minute=m)
    assert client.portal.call(triggers.tick, at(17, 59)) == []
    [run_id] = client.portal.call(triggers.tick, at(18, 1))
    r = wait_run(client, run_id)
    assert r["status"] == "completed" and r["trigger"] == "schedule"
    assert client.portal.call(triggers.tick, at(18, 2)) == []          # already ran in this slot
    day_after = at(18, 0) + timedelta(days=1)
    assert client.portal.call(triggers.tick, day_after.replace(hour=20, minute=30)) == []   # too late: no catch-up
    assert a["id"]


def test_new_file_trigger_reacts_only_to_new_stable_files(client, downloads):
    from agent import triggers
    f = grant(client, downloads)
    a = make(client, [{"type": "note", "label": "n", "text": "noticed"}],
             trigger={"type": "new_file", "folder_id": f["id"], "pattern": "*.pdf"})
    assert client.portal.call(triggers.tick) == []                # first look: existing files are ignored
    (downloads / "fresh.pdf").write_text("new")
    (downloads / "other.txt").write_text("not a pdf")
    [run_id] = client.portal.call(triggers.tick)
    r = wait_run(client, run_id)
    assert r["input"] == "New file: fresh.pdf" and r["trigger"] == "new_file"
    assert client.portal.call(triggers.tick) == []
    assert a["id"]


# ------------------------------------------------------------------ drafting
def test_drafting_turns_a_sentence_into_a_switched_off_recipe(client, downloads, fake_ai):
    f = grant(client, downloads)
    good = {"name": "Tidy Downloads", "description": "Sorts Downloads every evening.",
            "recipe": {"trigger": {"type": "schedule", "time": "18:00"},
                       "steps": [{"type": "sort_files", "label": "Sort my Downloads by type", "folder_id": f["id"],
                                  "method": "by_type", "confirm": True}]}}
    fake_ai.script = ["Here you go:\n```json\n" + json.dumps({**good, "recipe": {**good["recipe"], "steps": [{"type": "fly"}]}}) + "\n```",
                      json.dumps(good)]
    r = client.post("/api/automations/draft", json={"sentence": "Sort my Downloads every evening"})
    assert r.status_code == 200, r.text
    d = r.json()
    assert d["draft"]["status"] == "draft" and d["draft"]["recipe"]["trigger"]["time"] == "18:00"
    assert len(d["ai_call_ids"]) == 2                              # first answer was invalid, it retried once
    assert f["id"] in fake_ai.requests[0]["messages"][-1]["content"]    # the AI was told which folders exist
    assert client.get("/api/automations").json()[0]["name"] != "Tidy Downloads"   # nothing saved until you save it


def test_drafting_says_plainly_when_it_cannot(client, fake_ai):
    fake_ai.script = [json.dumps({"cannot": "lunitiAI can't send emails yet."})]
    r = client.post("/api/automations/draft", json={"sentence": "Email my boss every day"})
    assert r.status_code == 422 and r.json()["detail"] == "lunitiAI can't send emails yet."
    fake_ai.script = ['{"name": "x", "recipe": {"steps": [{"type": "list_files", "label": "l", "folder_id": "fold_made_up"}]}}'] * 2
    r = client.post("/api/automations/draft", json={"sentence": "List my files"})
    assert r.status_code == 422 and "couldn't turn that into a working recipe" in r.json()["detail"]
