"""Recording AI calls and the activity log.

Every AI call is stored with full technical metadata (model, tokens, timing, errors) and a
timeline of real events. Each event has a plain-language `message` for everyone and an
optional technical `detail` for the "Technical details" view.
"""
import asyncio
import sqlite3
import time

from . import ai, config, db

MAX_PROMPT = 20_000
MAX_ATTEMPTS = 2                        # one automatic retry for temporary provider errors
RETRYABLE_STATUS = {429, 502, 503, 504}
RETRY_DELAY_S = 1.5                     # tests set this to 0


class DuplicateRequest(Exception):
    """The same client_request_id was submitted twice."""


def default_model() -> str:
    """The model chosen in Settings, else the one from .env."""
    return db.get_setting("default_model") or config.ai_default_model()


async def run_ai_call(*, prompt: str, model: str | None, system_prompt: str | None, temperature: float | None,
                      source: str, run_id: str | None = None, step_index: int | None = None,
                      client_request_id: str | None = None, task_id: str | None = None) -> dict:
    """Ask the AI once (with one retry on temporary errors) and record every real stage."""
    model = model or default_model()
    t0 = time.perf_counter()
    call_id = db.new_id("ai")
    received = db.now()
    try:
        with db.connect() as conn:
            conn.execute(
                "INSERT INTO ai_calls(id, created_at, source, run_id, step_index, client_request_id, prompt, system_prompt,"
                " temperature, model_requested, provider, status, task_id) VALUES (?,?,?,?,?,?,?,?,?,?,?, 'running', ?)",
                (call_id, received, source, run_id, step_index, client_request_id, prompt, system_prompt, temperature,
                 model, config.ai_provider_name(), task_id))
            db.add_event(conn, "request_received", "Received the task.",
                         detail=f"Source: {source}. Prompt length {len(prompt)} characters.", ai_call_id=call_id, ts=received)
            db.add_event(conn, "validation_completed", "Checked the task is valid.",
                         detail=f"Prompt ≤ {MAX_PROMPT} characters, model '{model}', temperature "
                                f"{'default' if temperature is None else temperature}.", ai_call_id=call_id)
            db.add_event(conn, "ai_request_started", "Asked the AI.",
                         detail=f"POST {config.ai_base_url()}/chat/completions with model '{model}'.", ai_call_id=call_id)
    except sqlite3.IntegrityError:
        raise DuplicateRequest()

    result, err = None, None
    try:
        for attempt in range(1, MAX_ATTEMPTS + 1):
            try:
                result, err = await ai.chat(prompt, model, system_prompt, temperature), None
                break
            except ai.AIError as e:
                err = e
                if attempt < MAX_ATTEMPTS and e.http_status in RETRYABLE_STATUS:
                    with db.connect() as conn:
                        db.add_event(conn, "ai_request_retry", "The AI service was busy, so lunitiAI tried again.",
                                     detail=f"Attempt {attempt} failed with HTTP {e.http_status}. Retrying in {RETRY_DELAY_S}s.",
                                     ai_call_id=call_id)
                    await asyncio.sleep(RETRY_DELAY_S)
                    continue
                break
    except asyncio.CancelledError:                  # the person pressed Stop while the AI was thinking
        with db.connect() as conn:
            conn.execute("UPDATE ai_calls SET status='failed', error=?, error_type='stopped', completed_at=?, total_ms=? WHERE id=?",
                         ("Stopped by you before the AI answered.", db.now(), int((time.perf_counter() - t0) * 1000), call_id))
            db.add_event(conn, "ai_request_stopped", "You stopped this before the AI answered.", ai_call_id=call_id)
        raise

    with db.connect() as conn:
        if result:
            via = f"{result.upstream_provider}/{result.model_used}" if result.upstream_provider else (result.model_used or "unknown")
            db.add_event(conn, "ai_response_received", "Got an answer from the AI.",
                         detail=f"{result.latency_ms} ms via {via}"
                                f"{'' if result.total_tokens is None else f', {result.total_tokens} tokens'}"
                                f"{'' if not result.finish_reason else f', finish reason {result.finish_reason}'}.",
                         ai_call_id=call_id)
            if result.fallback_attempts:
                db.add_event(conn, "provider_fallback", "The AI service switched to another model to answer.",
                             detail=f"{result.fallback_attempts} fallback(s): {result.fallback_trail or 'no trail'}.",
                             ai_call_id=call_id)
            if not result.content.strip():
                db.add_event(conn, "empty_response", "The AI answered with nothing.", ai_call_id=call_id)
            status = "success"
            conn.execute(
                "UPDATE ai_calls SET status=?, response=?, model_used=?, upstream_provider=?, latency_ms=?, input_tokens=?,"
                " output_tokens=?, total_tokens=?, fallback_attempts=? WHERE id=?",
                (status, result.content, result.model_used, result.upstream_provider, result.latency_ms,
                 result.input_tokens, result.output_tokens, result.total_tokens, result.fallback_attempts, call_id))
        else:
            status = "failed"
            db.add_event(conn, "ai_request_failed", plain_error(err.error_type), detail=f"[{err.error_type}] {err.message}",
                         ai_call_id=call_id)
            conn.execute("UPDATE ai_calls SET status=?, error=?, error_type=? WHERE id=?",
                         (status, err.message, err.error_type, call_id))
        total_ms = int((time.perf_counter() - t0) * 1000)
        done = db.now()
        conn.execute("UPDATE ai_calls SET completed_at=?, total_ms=? WHERE id=?", (done, total_ms, call_id))
        db.add_event(conn, "execution_stored", "Saved a record of this task.",
                     detail=f"Stored with status '{status}' ({total_ms} ms end-to-end).", ai_call_id=call_id, ts=done)
    return get_ai_call(call_id)


PLAIN_ERRORS = {
    "configuration": "lunitiAI isn't connected to an AI service yet.",
    "connection": "lunitiAI couldn't reach the AI service. Is it running?",
    "timeout": "The AI took too long to answer.",
    "authentication": "The AI service didn't accept lunitiAI's key.",
    "rate_limited": "The AI service is busy right now.",
    "bad_request": "The AI service couldn't handle this request.",
    "provider_error": "The AI service had a problem on its side.",
    "invalid_response": "The AI service sent back something lunitiAI couldn't read.",
    "network": "There was a network problem talking to the AI service.",
    "stopped": "You stopped this before the AI answered.",
    "interrupted": "lunitiAI was restarted before the AI answered.",
}


def plain_error(error_type: str | None) -> str:
    return PLAIN_ERRORS.get(error_type or "", "Something went wrong talking to the AI.")


def get_ai_call(call_id: str) -> dict | None:
    with db.connect() as conn:
        c = db.row(conn.execute("SELECT * FROM ai_calls WHERE id=?", (call_id,)).fetchone())
        if not c:
            return None
        c["events"] = db.rows(conn.execute("SELECT * FROM events WHERE ai_call_id=? ORDER BY id", (call_id,)))
        c["plain_error"] = plain_error(c["error_type"]) if c["status"] == "failed" else None
    return c


def list_ai_calls(*, status=None, model=None, source=None, q=None, date_from=None, date_to=None,
                  limit=50, offset=0) -> dict:
    where, args = [], []
    for col, val in (("status", status), ("source", source)):
        if val:
            where.append(f"{col}=?"); args.append(val)
    if model:
        where.append("(model_used=? OR model_requested=?)"); args += [model, model]
    if q:
        where.append("(prompt LIKE ? OR response LIKE ? OR id LIKE ? OR error LIKE ?)"); args += [f"%{q}%"] * 4
    if date_from:
        where.append("created_at >= ?"); args.append(date_from)
    if date_to:
        where.append("created_at <= ?"); args.append(date_to)
    clause = f"WHERE {' AND '.join(where)}" if where else ""
    with db.connect() as conn:
        total = conn.execute(f"SELECT COUNT(*) FROM ai_calls {clause}", args).fetchone()[0]
        items = db.rows(conn.execute(
            f"SELECT id, created_at, source, run_id, substr(prompt,1,200) AS prompt, substr(response,1,200) AS response,"
            f" model_requested, model_used, upstream_provider, status, latency_ms, total_tokens, error_type"
            f" FROM ai_calls {clause} ORDER BY created_at DESC LIMIT ? OFFSET ?", args + [limit, offset]))
        models = [r[0] for r in conn.execute("SELECT DISTINCT COALESCE(model_used, model_requested) FROM ai_calls ORDER BY 1")]
    return {"total": total, "items": items, "models": models}


def activity_feed(*, limit: int = 50, before_id: int | None = None) -> list[dict]:
    """The plain-language activity feed: what automations did, step by step, newest first."""
    args: list = []
    clause = "WHERE e.run_id IS NOT NULL"
    if before_id:
        clause += " AND e.id < ?"; args.append(before_id)
    with db.connect() as conn:
        return db.rows(conn.execute(
            "SELECT e.*, a.name AS automation_name, a.id AS automation_id FROM events e "
            "LEFT JOIN runs r ON r.id = e.run_id LEFT JOIN automations a ON a.id = r.automation_id "
            f"{clause} ORDER BY e.id DESC LIMIT ?", args + [limit]))
