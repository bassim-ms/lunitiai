"""lunitiAI Agent: HTTP API (local only).

Run from the project folder:  python -m uvicorn agent.main:app --host 127.0.0.1 --port 8100
"""
import asyncio
import contextlib
from contextlib import asynccontextmanager
from typing import Literal

from fastapi import FastAPI, HTTPException, Query
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel, Field, field_validator

from . import activity, agent, ai, browser, config, db, drafting, permissions, recipes, runner, stats, triggers, web

RUN_TRIGGERS = True          # tests switch the background trigger loop off and call triggers.tick() themselves


@asynccontextmanager
async def lifespan(_app: FastAPI):
    db.init_db()
    runner.recover_after_restart()
    agent.recover_after_restart()
    triggers.reset()
    loop_task = asyncio.create_task(triggers.loop()) if RUN_TRIGGERS else None
    yield
    await agent.shutdown()
    if loop_task:
        loop_task.cancel()
        with contextlib.suppress(asyncio.CancelledError):
            await loop_task


app = FastAPI(title="lunitiAI", version="1.0.0", lifespan=lifespan)
app.add_middleware(CORSMiddleware, allow_origins=["http://localhost:5173", "http://127.0.0.1:5173"],
                   allow_methods=["*"], allow_headers=["*"])
STARTED_AT = db.now()

# Only this computer may talk to lunitiAI, and only lunitiAI's own page may change things.
#  * Host check: stops "DNS rebinding", where a website points its own name at 127.0.0.1 to reach local apps.
#  * Origin check: a website open in your browser can't send commands (approve, run, grant access...).
ALLOWED_HOSTS = {"127.0.0.1", "localhost"}       # tests add "testserver"


@app.middleware("http")
async def local_only(request, call_next):
    from fastapi.responses import JSONResponse
    host = (request.headers.get("host") or "").rsplit(":", 1)[0].strip("[]").lower()
    if host not in ALLOWED_HOSTS:
        return JSONResponse({"detail": "lunitiAI only accepts requests from this computer."}, status_code=403)
    origin = request.headers.get("origin")
    if request.method not in ("GET", "HEAD", "OPTIONS") and origin:
        from urllib.parse import urlparse
        if (urlparse(origin).hostname or "").lower() not in ALLOWED_HOSTS:
            return JSONResponse({"detail": "Requests from other websites are not allowed."}, status_code=403)
    return await call_next(request)


def _http(e: Exception) -> HTTPException:
    if isinstance(e, (recipes.NotFound, agent.NotFound)):
        return HTTPException(404, str(e))
    if isinstance(e, (agent.InvalidState, browser.BrowserError)):
        return HTTPException(409, str(e))
    if isinstance(e, (recipes.InvalidRecipe, permissions.PermissionDenied, drafting.DraftFailed)):
        return HTTPException(422, str(e))
    if isinstance(e, recipes.InvalidState):
        return HTTPException(409, str(e))
    if isinstance(e, activity.DuplicateRequest):
        return HTTPException(409, "This request was already received.")
    raise e


KNOWN = (recipes.NotFound, recipes.InvalidRecipe, recipes.InvalidState, permissions.PermissionDenied,
         drafting.DraftFailed, activity.DuplicateRequest, agent.NotFound, agent.InvalidState, browser.BrowserError)


def _wrap(fn):
    try:
        return fn()
    except KNOWN as e:
        raise _http(e)


async def _await(coro):
    try:
        return await coro
    except KNOWN as e:
        raise _http(e)


# ------------------------------------------------------------------ request models
class QuickTaskIn(BaseModel):
    prompt: str = Field(..., max_length=activity.MAX_PROMPT)
    model: str | None = Field(None, max_length=200)
    system_prompt: str | None = Field(None, max_length=8_000)
    temperature: float | None = Field(None, ge=0, le=2)
    client_request_id: str | None = Field(None, max_length=64)

    @field_validator("prompt")
    @classmethod
    def _nonblank(cls, v: str) -> str:
        if not v.strip():
            raise ValueError("Please write something for lunitiAI to do.")
        return v


class RunIn(BaseModel):
    input: str = Field("", max_length=activity.MAX_PROMPT)
    client_request_id: str | None = Field(None, max_length=64)


class DecisionIn(BaseModel):
    decision: Literal["approve", "decline"]
    note: str | None = Field(None, max_length=1_000)


class SettingsIn(BaseModel):
    theme: Literal["light", "dark"] | None = None
    default_model: str | None = Field(None, min_length=1, max_length=200)
    show_browser: bool | None = None
    agent_show_window: bool | None = None
    agent_allow_local: bool | None = None


class AgentTaskIn(BaseModel):
    instruction: str = Field(..., min_length=3, max_length=4_000)

    @field_validator("instruction")
    @classmethod
    def _nonblank(cls, v: str) -> str:
        if not v.strip():
            raise ValueError("Please describe what you'd like lunitiAI to do.")
        return v


class AgentNoteIn(BaseModel):
    note: str | None = Field(None, max_length=2_000)


class AgentAnswerIn(BaseModel):
    text: str = Field(..., min_length=1, max_length=2_000)


class BrowseIn(BaseModel):
    url: str = Field(..., min_length=1, max_length=2_000)


class FolderIn(BaseModel):
    path: str = Field(..., min_length=1, max_length=500)
    level: Literal["read", "organise"]
    label: str | None = Field(None, max_length=80)


class SiteIn(BaseModel):
    site: str = Field(..., min_length=1, max_length=500)
    level: Literal["read", "fill"]
    label: str | None = Field(None, max_length=80)


class DraftIn(BaseModel):
    sentence: str = Field(..., min_length=3, max_length=2_000)


# ------------------------------------------------------------------ system
@app.get("/api/health")
def health():
    return {"status": "ok", "started_at": STARTED_AT, "provider": config.ai_provider_name(),
            "base_url": config.ai_base_url(), "key_configured": ai.key_configured(), "paused": runner.is_paused()}


@app.get("/api/settings")
def get_settings():
    return {"provider": config.ai_provider_name(), "base_url": config.ai_base_url(), "key_configured": ai.key_configured(),
            "key_preview": ai.masked_key(), "default_model": activity.default_model(),
            "timeout_seconds": config.ai_timeout_seconds(), "theme": db.get_setting("theme", "dark"),
            "show_browser": db.get_setting("show_browser", "1") == "1",
            "agent_show_window": db.get_setting("agent_show_window", "1") == "1",
            "agent_allow_local": db.get_setting("agent_allow_local", "0") == "1", "started_at": STARTED_AT}


@app.put("/api/settings")
async def put_settings(body: SettingsIn):
    if body.theme:
        db.set_setting("theme", body.theme)
    if body.default_model:
        db.set_setting("default_model", body.default_model.strip())
    if body.show_browser is not None:
        db.set_setting("show_browser", "1" if body.show_browser else "0")
    for key in ("agent_show_window", "agent_allow_local"):
        val = getattr(body, key)
        if val is not None:
            db.set_setting(key, "1" if val else "0")
            if key == "agent_show_window" and browser.session().running and not _agent_busy():
                await browser.reset_session()          # reopens with the new setting next time
    return get_settings()


@app.get("/api/models")
async def models():
    try:
        return {"ok": True, **(await ai.list_models()), "error": None}
    except ai.AIError as e:
        return {"ok": False, "models": [{"id": config.ai_default_model(), "owned_by": "router", "execution_status": None}],
                "error": e.message}


@app.post("/api/settings/test")
async def test_connection():
    checked_at = db.now()
    try:
        r = await ai.list_models()
        ready = [m for m in r["models"] if not str(m["id"]).startswith(("auto", "fusion"))]
        return {"ok": True, "checked_at": checked_at, "latency_ms": r["latency_ms"], "models_ready": len(ready),
                "message": f"Connected to {config.ai_provider_name()}. {len(ready)} model(s) ready."}
    except ai.AIError as e:
        return {"ok": False, "checked_at": checked_at, "error_type": e.error_type, "message": e.message}


# ------------------------------------------------------------------ AI connection (set up in the app)
PRESETS = [
    {"id": "freellmapi", "name": "FreeLLMAPI", "base_url": "http://127.0.0.1:31415/v1", "cost": "Free",
     "help": "A free app that runs on your computer and combines many free AI services. Install “FreeLLMAPI” from the "
             "Microsoft Store, add a free provider key inside it, then copy its Unified API key here.",
     "key_url": "https://github.com/tashfeenahmed/freellmapi"},
    {"id": "groq", "name": "Groq", "base_url": "https://api.groq.com/openai/v1", "cost": "Free tier",
     "help": "Fast and has a free tier. Create a free account and an API key.", "key_url": "https://console.groq.com/keys"},
    {"id": "openrouter", "name": "OpenRouter", "base_url": "https://openrouter.ai/api/v1", "cost": "Some free models",
     "help": "Gives access to many AI models, including free ones. Create an account and an API key.",
     "key_url": "https://openrouter.ai/keys"},
    {"id": "openai", "name": "OpenAI", "base_url": "https://api.openai.com/v1", "cost": "Paid",
     "help": "The makers of ChatGPT. Requires a paid API account.", "key_url": "https://platform.openai.com/api-keys"},
    {"id": "custom", "name": "Other (OpenAI-compatible)", "base_url": "", "cost": "",
     "help": "Any service that speaks the OpenAI API, such as LM Studio or Ollama on your computer.", "key_url": None},
]


class ConnectionIn(BaseModel):
    provider_name: str = Field(..., min_length=1, max_length=60)
    base_url: str = Field(..., pattern=r"^https?://[^\s]{3,300}$")
    api_key: str | None = Field(None, max_length=500)          # omitted = keep the current key
    default_model: str | None = Field(None, min_length=1, max_length=200)


@app.get("/api/connection/presets")
def connection_presets():
    return PRESETS


@app.put("/api/connection")
def save_connection(body: ConnectionIn):
    from . import secrets_store
    db.set_setting("ai_provider_name", body.provider_name.strip())
    db.set_setting("ai_base_url", body.base_url.strip().rstrip("/"))
    if body.api_key is not None and body.api_key.strip():
        try:
            secrets_store.set("ai_api_key", body.api_key.strip())
        except secrets_store.SecretStoreError as e:
            raise HTTPException(500, str(e))
    if body.default_model:
        db.set_setting("default_model", body.default_model.strip())
    return get_settings()


@app.delete("/api/connection/key")
def forget_key():
    from . import secrets_store
    secrets_store.delete("ai_api_key")
    return get_settings()


# ------------------------------------------------------------------ safety: stop and pause
@app.post("/api/stop-everything")
async def stop_everything():
    result = await runner.stop_everything()
    result["agent_tasks_stopped"] = await agent.stop_all()
    return result


@app.post("/api/resume")
def resume():
    runner.set_paused(False)
    return {"paused": False}


# ------------------------------------------------------------------ folders lunitiAI may use
@app.get("/api/folders")
def list_folders():
    return {"folders": permissions.list_folders(), "suggestions": permissions.suggestions()}


@app.post("/api/folders")
def grant_folder(body: FolderIn):
    return _wrap(lambda: permissions.grant(body.path, body.level, body.label))


@app.delete("/api/folders/{folder_id}")
def revoke_folder(folder_id: str):
    _wrap(lambda: permissions.revoke(folder_id))
    return {"revoked": folder_id}


# ------------------------------------------------------------------ websites lunitiAI may visit
@app.get("/api/sites")
def list_sites():
    return permissions.list_sites()


@app.post("/api/sites")
def grant_site(body: SiteIn):
    return _wrap(lambda: permissions.grant_site(body.site, body.level, body.label))


@app.delete("/api/sites/{site_id}")
def revoke_site(site_id: str):
    _wrap(lambda: permissions.revoke_site(site_id))
    return {"revoked": site_id}


@app.get("/api/screenshots/{name}")
def screenshot(name: str):
    from fastapi.responses import FileResponse
    path = web.shots_dir() / name
    if not web.SHOT_NAME_RE.match(name) or not path.is_file():
        raise HTTPException(404, "Screenshot not found")
    return FileResponse(path, media_type="image/jpeg" if name.endswith(".jpg") else "image/png")


# ------------------------------------------------------------------ home + activity
@app.get("/api/home")
def home():
    return runner.home()


@app.get("/api/activity")
def activity_feed(limit: int = Query(50, ge=1, le=200), before_id: int | None = None):
    return activity.activity_feed(limit=limit, before_id=before_id)


@app.get("/api/stats")
def technical_stats():
    return stats.technical_stats()


# ------------------------------------------------------------------ quick tasks + AI call records
@app.post("/api/quick-tasks")
async def quick_task(body: QuickTaskIn):
    return await _await(activity.run_ai_call(
        prompt=body.prompt, model=body.model, system_prompt=body.system_prompt or None, temperature=body.temperature,
        source="quick_task", client_request_id=body.client_request_id))


@app.get("/api/ai-calls")
def list_ai_calls(status: str | None = None, model: str | None = None, source: str | None = None, q: str | None = None,
                  date_from: str | None = None, date_to: str | None = None,
                  limit: int = Query(50, ge=1, le=500), offset: int = Query(0, ge=0)):
    return activity.list_ai_calls(status=status, model=model, source=source, q=q, date_from=date_from, date_to=date_to,
                                  limit=limit, offset=offset)


@app.get("/api/ai-calls/{call_id}")
def get_ai_call(call_id: str):
    c = activity.get_ai_call(call_id)
    if not c:
        raise HTTPException(404, "AI call not found")
    return c


# ------------------------------------------------------------------ automations, runs, approvals
@app.get("/api/automations")
def list_automations():
    return recipes.list_automations()


@app.post("/api/automations")
def create_automation(body: recipes.AutomationIn):
    return _wrap(lambda: recipes.create_automation(body))


@app.post("/api/automations/draft")
async def draft_automation(body: DraftIn):
    return await _await(drafting.draft(body.sentence))


@app.get("/api/automations/{automation_id}")
def get_automation(automation_id: str):
    return _wrap(lambda: recipes.get_automation(automation_id))


@app.put("/api/automations/{automation_id}")
def update_automation(automation_id: str, body: recipes.AutomationIn):
    return _wrap(lambda: recipes.update_automation(automation_id, body))


@app.delete("/api/automations/{automation_id}")
def delete_automation(automation_id: str):
    _wrap(lambda: recipes.delete_automation(automation_id))
    return {"deleted": automation_id}


@app.post("/api/automations/{automation_id}/run")
async def run_automation(automation_id: str, body: RunIn):
    return await _await(runner.start_run(automation_id, body.input, body.client_request_id))


@app.get("/api/runs/{run_id}")
def get_run(run_id: str):
    return _wrap(lambda: runner.get_run(run_id))


@app.post("/api/runs/{run_id}/stop")
async def stop_run(run_id: str):
    _wrap(lambda: runner.stop_run(run_id))
    await runner.wait_stopped(run_id)
    return _wrap(lambda: runner.get_run(run_id))


@app.post("/api/runs/{run_id}/undo")
def undo_run(run_id: str):
    return _wrap(lambda: runner.undo(run_id))


@app.get("/api/approvals")
def list_approvals(status: Literal["pending", "decided", "all"] = "all"):
    return runner.list_approvals(status)


@app.post("/api/approvals/{approval_id}/decision")
async def decide(approval_id: str, body: DecisionIn):
    return _wrap(lambda: runner.decide(approval_id, body.decision == "approve", body.note))


# ------------------------------------------------------------------ the browser agent
def _agent_busy() -> bool:
    with db.connect() as conn:
        return conn.execute("SELECT 1 FROM agent_tasks WHERE status IN ('running')").fetchone() is not None


@app.post("/api/agent/tasks")
async def agent_create(body: AgentTaskIn):
    if not ai.key_configured():
        raise HTTPException(409, "Connect an AI service first (Settings), then try again.")
    return await agent.create_task(body.instruction)


@app.get("/api/agent/tasks")
def agent_list(limit: int = Query(30, ge=1, le=100)):
    return agent.list_tasks(limit)


@app.get("/api/agent/tasks/{task_id}")
def agent_get(task_id: str, after: int = Query(0, ge=0)):
    return _wrap(lambda: agent.get_task(task_id, after))


@app.post("/api/agent/tasks/{task_id}/approve")
async def agent_approve(task_id: str):
    return await _await(agent.approve(task_id))


@app.post("/api/agent/tasks/{task_id}/decline")
async def agent_decline(task_id: str, body: AgentNoteIn):
    return await _await(agent.decline(task_id, body.note))


@app.post("/api/agent/tasks/{task_id}/answer")
async def agent_answer(task_id: str, body: AgentAnswerIn):
    return await _await(agent.answer(task_id, body.text))


@app.post("/api/agent/tasks/{task_id}/signin-window")
async def agent_signin_window(task_id: str):
    return await _await(agent.open_signin_window(task_id))


@app.post("/api/agent/tasks/{task_id}/signed-in")
async def agent_signed_in(task_id: str):
    return await _await(agent.signed_in(task_id))


@app.post("/api/agent/tasks/{task_id}/stop")
async def agent_stop(task_id: str):
    return await _await(agent.stop(task_id))


@app.get("/api/browser/state")
async def browser_state():
    s = browser.session()
    state = await s.state()
    state["signin_window_open"] = s.signin_window_open()
    state["busy"] = _agent_busy()
    return state


@app.get("/api/browser/live")
async def browser_live():
    from fastapi.responses import Response
    img = await browser.session().live_screenshot()
    if not img:
        raise HTTPException(404, "The browser isn't open.")
    return Response(img, media_type="image/jpeg", headers={"Cache-Control": "no-store"})


async def _manual(fn):
    """You can look around in lunitiAI's browser yourself, but not while a task is driving it."""
    if _agent_busy():
        raise HTTPException(409, "A task is using the browser right now.")
    try:
        await fn(browser.session())
    except browser.BrowserError as e:
        raise HTTPException(409, str(e))
    return await browser_state()


@app.post("/api/browser/open")
async def browser_open(body: BrowseIn):
    url = body.url.strip()
    url = url if "://" in url else "https://" + url
    return await _manual(lambda s: s.goto(url))


@app.post("/api/browser/back")
async def browser_back():
    return await _manual(lambda s: s.back())


@app.post("/api/browser/forward")
async def browser_forward():
    return await _manual(lambda s: s.forward())


@app.post("/api/browser/reload")
async def browser_reload():
    return await _manual(lambda s: s.reload())


@app.post("/api/browser/close")
async def browser_close():
    if _agent_busy():
        raise HTTPException(409, "A task is using the browser right now.")
    await browser.reset_session()
    return {"open": False}


# ------------------------------------------------------------------ the built UI (single-command mode)
UI_DIST = config.RESOURCE_ROOT / "ui" / "dist"
if UI_DIST.exists():
    from fastapi.responses import FileResponse
    from fastapi.staticfiles import StaticFiles

    app.mount("/assets", StaticFiles(directory=UI_DIST / "assets"), name="assets")

    @app.get("/{path:path}", include_in_schema=False)
    def spa(path: str):
        if path.startswith("api/"):
            raise HTTPException(404)
        f = (UI_DIST / path).resolve()
        inside = UI_DIST.resolve() in f.parents
        return FileResponse(f if path and inside and f.is_file() else UI_DIST / "index.html")
