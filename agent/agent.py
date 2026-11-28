"""The browser agent: you describe a task, lunitiAI plans it, you approve the plan, and it works in its own browser.

Loop:  look at the page -> the AI picks ONE action -> lunitiAI's safety rules check it -> do it -> record it (with a
screenshot) -> repeat, until the AI says it's finished. Safety rules are code, not AI: the AI can't talk its way past them.

* Sending, submitting, posting, buying, deleting (and similar) pause for your OK first.
* Sign-in pages and CAPTCHAs pause the task. You sign in yourself in a normal Edge window; lunitiAI never sees passwords.
* lunitiAI never types into password or payment fields.
* Stop works at any moment.
"""
import asyncio
import html as html_lib
import json
import re
from html.parser import HTMLParser
from urllib.parse import parse_qs, quote, unquote, urlparse

from playwright.async_api import Error as PWError, TimeoutError as PWTimeout

from . import activity, browser, db
from .browser import BrowserError
from .web import SENSITIVE_FIELD

MAX_ACTIONS = 45
MAX_FAILURES = 3
_tasks: dict[str, asyncio.Task] = {}
_signed_in_hosts: dict[str, set] = {}     # per task: sites the person said they'd signed in to
ACTIVE = ("planning", "awaiting_approval", "running", "waiting_for_you")

SENSITIVE_WORDS = re.compile(
    r"\b(send|submit|publish|post|tweet|reply|comment|buy|purchase|pay|order|checkout|check\s?out|confirm|delete|remove|"
    r"trash|subscribe|unsubscribe|sign\s?up|register|create account|book|reserve|transfer|donate|share|invite|accept|"
    r"agree|upload|apply|sign\s?out|log\s?out)\b", re.I)
SIGNIN_HOSTS = ("accounts.google.com", "login.microsoftonline.com", "login.live.com", "appleid.apple.com")
SIGNIN_PATH = re.compile(r"/(signin|sign-in|sign_in|login|log-in|auth|sso|servicelogin)(\b|/|$)", re.I)
SITE_NAMES = {"accounts.google.com": "Google", "login.microsoftonline.com": "Microsoft", "login.live.com": "Microsoft",
              "appleid.apple.com": "Apple"}
SAFE_KEYS = {"Enter", "Tab", "Escape", "ArrowDown", "ArrowUp", "ArrowLeft", "ArrowRight", "PageDown", "PageUp",
             "Home", "End"}


class NeedsApproval(Exception):
    def __init__(self, reason: str, preview: str | None = None):
        self.reason, self.preview = reason, preview


class NeedsSignIn(Exception):
    def __init__(self, url: str, captcha: bool = False):
        self.url, self.captcha = url, captcha
        self.resume: dict | None = None        # an approved action to carry on with after signing in


class AskPerson(Exception):
    def __init__(self, question: str):
        self.question = question


class Finished(Exception):
    def __init__(self, summary: str, evidence: list):
        self.summary, self.evidence = summary, evidence


class AgentError(Exception):
    """A step that couldn't be done (the agent may try something else)."""


class AIFailed(Exception):
    """The AI service failed or answered with something unusable."""
    def __init__(self, message: str, temporary: bool = False):
        super().__init__(message)
        self.temporary = temporary          # the service was down/busy: worth trying again later


AI_RETRY_DELAYS = (5, 15, 30)               # seconds between extra tries when the AI service is busy (tests: zeros)
AI_MIN_GAP_S = 4.0                          # at least this long between the agent's AI requests (free tiers count per minute)
AI_MAX_WAIT_S = 120                         # longest wait for a rate limit to reset before pausing
_last_ai_call = 0.0


def reset_wait(error: str | None) -> int | None:
    """FreeLLMAPI says when its limits reset ("Soonest reset ~88s"): wait that long rather than guessing."""
    m = re.search(r"reset\D{0,10}?(\d{1,4})\s*s", error or "", re.I)
    return int(m.group(1)) if m else None
TEMPORARY_AI_ERRORS = {"provider_error", "rate_limited", "timeout", "connection", "network"}


class InvalidState(Exception):
    pass


class NotFound(Exception):
    pass


# ================================================================== storage
def _j(v, default):
    try:
        return json.loads(v) if v else default
    except (TypeError, ValueError):
        return default


def get_task(task_id: str, after: int = 0) -> dict:
    with db.connect() as conn:
        t = db.row(conn.execute("SELECT * FROM agent_tasks WHERE id=?", (task_id,)).fetchone())
        if not t:
            raise NotFound("Task not found")
        t["steps"] = db.rows(conn.execute("SELECT * FROM agent_steps WHERE task_id=? AND id>? ORDER BY id",
                                          (task_id, after)))
        t["ai_calls"] = conn.execute("SELECT COUNT(*) FROM ai_calls WHERE task_id=?", (task_id,)).fetchone()[0]
    for k, d in (("plan", []), ("notes", []), ("report", None), ("pending", None)):
        t[k] = _j(t[k], d)
    for s in t["steps"]:
        s["action"] = _j(s["action"], None)
    t["stop_requested"] = bool(t["stop_requested"])
    return t


def list_tasks(limit: int = 30) -> list[dict]:
    with db.connect() as conn:
        items = db.rows(conn.execute(
            "SELECT t.id, t.instruction, t.status, t.understanding, t.created_at, t.completed_at, t.report,"
            " (SELECT COUNT(*) FROM agent_steps s WHERE s.task_id=t.id AND s.kind='action') AS actions,"
            " (SELECT screenshot FROM agent_steps s WHERE s.task_id=t.id AND s.screenshot IS NOT NULL ORDER BY s.id DESC LIMIT 1) AS last_screenshot"
            " FROM agent_tasks t ORDER BY t.created_at DESC LIMIT ?", (limit,)))
    for i in items:
        i["report"] = _j(i["report"], None)
    return items


def _update(task_id: str, **fields) -> None:
    for k in ("plan", "notes", "report", "pending"):
        if k in fields and not isinstance(fields[k], (str, type(None))):
            fields[k] = json.dumps(fields[k])
    cols = ", ".join(f"{k}=?" for k in fields)
    with db.connect() as conn:
        conn.execute(f"UPDATE agent_tasks SET {cols} WHERE id=?", (*fields.values(), task_id))


def _step(task_id: str, kind: str, title: str, *, detail: str | None = None, action: dict | None = None,
          url: str | None = None, screenshot: str | None = None, ok: bool | None = None) -> int:
    with db.connect() as conn:
        cur = conn.execute(
            "INSERT INTO agent_steps(task_id, kind, title, detail, action, url, screenshot, ok, created_at)"
            " VALUES (?,?,?,?,?,?,?,?,?)",
            (task_id, kind, title[:300], detail, json.dumps(action) if action else None, url, screenshot,
             None if ok is None else int(ok), db.now()))
        return cur.lastrowid


def _finish(task_id: str, status: str, report: dict | None = None) -> None:
    _update(task_id, status=status, pending=None, completed_at=db.now(),
            **({"report": report} if report is not None else {}))


# ================================================================== talking to the AI
SYSTEM_PLAN = """You are lunitiAI, an AI agent that does tasks in a real web browser for a person. Before doing \
anything you explain your understanding and your plan, and the person approves it.
You can: open websites, search the web (DuckDuckGo), click, type, scroll, read pages, take notes, and create a new \
Google Doc in the person's own Google account. You can't use the person's files or other apps.
Reply with JSON only, no other text:
{"understanding": "<one or two plain sentences: what the person wants and what the result will be>",
 "steps": ["<short plain step>", "... 3 to 8 steps"],
 "sites": ["<websites you expect to use>"],
 "needs_signin": ["<sites where the person will need to sign in themselves, e.g. Google>"],
 "needs_ok": ["<actions you will ask the person's permission for, e.g. creating the Google Doc, sending a form>"],
 "can_do": true, "reason": ""}
Set can_do to false (and explain in reason) if the task is something a browser agent must not do: buying or paying, \
getting around sign-ins, CAPTCHAs or security, collecting personal data about people, or anything harmful."""

SYSTEM_STEP = """You are lunitiAI, an AI agent operating a real web browser for a person, one action at a time. \
Each turn you see the current page and choose exactly ONE action. Reply with JSON only, no other text:
{"thought": "<one short plain sentence: what you see and why you're doing this>", "plan_step": <plan step number>, "action": {...}}

Actions:
{"type": "goto", "url": "https://..."}                 open a web address
{"type": "search", "query": "..."}                     search the web (DuckDuckGo results page)
{"type": "click", "id": 12}                            click element [12] from the list
{"type": "type", "id": 7, "text": "...", "submit": false}   type into a field; submit true presses Enter afterwards
{"type": "press", "key": "Enter"}                      keys: Enter, Tab, Escape, ArrowDown, ArrowUp, PageDown, PageUp
{"type": "scroll", "direction": "down"}                or "up"
{"type": "back"}
{"type": "switch_tab", "index": 0}
{"type": "read"}                                       read the full text of the page ({"type": "read", "id": 5} for one part)
{"type": "note", "text": "..."}                        save facts you'll need later (with their source URL). Notes last for the whole task.
{"type": "google_doc", "title": "...", "content": "..."}   create a NEW Google Doc in the person's account with this content. \
Use "# " for the main heading, "## " for section headings, "- " for bullet points, plain lines for paragraphs. \
lunitiAI opens Google Docs itself, types it in, and checks it saved: do NOT open docs.google.com yourself, just use this action. Write the complete, finished content (several sections, not an outline).
{"type": "ask_user", "question": "..."}                ask the person, only if you truly can't continue without them
{"type": "finish", "summary": "...", "evidence": ["..."]}   the task is done (or can't be done); say honestly what you did and found

Rules:
- Only use element numbers from the CURRENT list below; they change on every page.
- Never type passwords, payment details or codes, and never try to get around sign-in pages or CAPTCHAs: lunitiAI \
pauses and the person deals with them.
- Sending, submitting, posting, buying, deleting and similar actions are checked with the person automatically \
before they happen. Just choose the action.
- Never invent facts, sources or URLs. Only use what you have read on pages; save important facts with "note".
- For research: search, open the most promising results, and READ each one yourself (the "read" action) before you rely on it. After reading a source, save ONE note with its title, exact URL and key points. Then compare them.
- If the task asks you to compare, the document must have its own section comparing the sources (a heading with \
"Compare" or "Comparison" in it), e.g. who each source is for, how deep it goes, and its strengths.
- When you write a document from research, use what you read (not general knowledge), and end it with a "## References" section listing every source as "- [Title](URL)" plus one line on what it covers. Only list URLs you actually opened in this task; lunitiAI checks every link against the pages it visited.
- Cookie or consent banners: choose "Reject", "Necessary only", "Decline" or close the banner. Never choose \
"Accept all" (that needs the person's OK and shares more of their data).
- If an action failed, try a different approach instead of repeating it.
- Finish as soon as the task is complete. Keep the summary short and plain; list real URLs as evidence."""


def _parse_json(text: str) -> dict:
    t = re.sub(r"^```(?:json)?\s*|\s*```$", "", (text or "").strip())
    i, j = t.find("{"), t.rfind("}")
    if i < 0 or j < i:
        raise ValueError("no JSON object")
    return json.loads(t[i:j + 1])


async def _ask_ai(task_id: str, system: str, prompt: str) -> dict:
    last_err = "The AI's answer couldn't be understood."
    for attempt in range(2):
        call = await _call_ai_patiently(task_id, system, prompt)
        try:
            data = _parse_json(call["response"])
            if isinstance(data, dict):
                return data
        except (ValueError, json.JSONDecodeError):
            pass
        prompt += "\n\nYour previous reply was not valid JSON. Reply with ONE JSON object only."
    raise AIFailed(last_err)


async def _call_ai_patiently(task_id: str, system: str, prompt: str) -> dict:
    """Free AI services are sometimes busy for a minute. Wait and try again a few times before giving up."""
    global _last_ai_call
    call: dict = {}
    for extra, delay in enumerate((0,) + tuple(AI_RETRY_DELAYS)):
        if extra:
            told = reset_wait(call.get("error")) if call.get("error_type") == "rate_limited" else None
            if told is not None:
                delay = min(told + 3, AI_MAX_WAIT_S) if AI_RETRY_DELAYS[0] else 0
            _step(task_id, "think", f"The AI service is busy, so lunitiAI is trying again in {delay} seconds")
            await asyncio.sleep(delay)
        gap = AI_MIN_GAP_S - (asyncio.get_running_loop().time() - _last_ai_call)
        if gap > 0:
            await asyncio.sleep(gap)
        _last_ai_call = asyncio.get_running_loop().time()
        call = await activity.run_ai_call(prompt=prompt[:30_000], model=None, system_prompt=system, temperature=0.2,
                                          source="agent", task_id=task_id)
        if call["status"] == "success":
            return call
        if call.get("error_type") not in TEMPORARY_AI_ERRORS:
            raise AIFailed(call.get("plain_error") or "The AI service had a problem.")
    raise AIFailed(call.get("plain_error") or "The AI service had a problem.", temporary=True)


# ================================================================== starting, approving, stopping
def _launch(task_id: str, coro) -> None:
    task = asyncio.create_task(coro)
    _tasks[task_id] = task
    task.add_done_callback(lambda _t: _tasks.pop(task_id, None) if _tasks.get(task_id) is _t else None)


async def create_task(instruction: str) -> dict:
    task_id = db.new_id("task")
    with db.connect() as conn:
        conn.execute("INSERT INTO agent_tasks(id, instruction, status, created_at) VALUES (?,?, 'planning', ?)",
                     (task_id, instruction.strip(), db.now()))
    _step(task_id, "think", "Reading your request and making a plan")
    _launch(task_id, _plan(task_id))
    return get_task(task_id)


async def _plan(task_id: str, feedback: str | None = None) -> None:
    t = get_task(task_id)
    prompt = f"The person's request:\n\"\"\"{t['instruction']}\"\"\""
    if feedback:
        prompt += (f"\n\nYour previous plan was:\n{json.dumps(t['plan'])}\nThe person asked you to change it:\n"
                   f"\"\"\"{feedback}\"\"\"")
    try:
        plan = await _ask_ai(task_id, SYSTEM_PLAN, prompt)
    except AIFailed as e:
        _step(task_id, "error", "Couldn't make a plan", detail=str(e), ok=False)
        _finish(task_id, "failed", {"summary": f"lunitiAI couldn't make a plan: {e}", "evidence": []})
        return
    except asyncio.CancelledError:
        raise
    steps = [str(s)[:200] for s in plan.get("steps") or []][:10] or ["Work through the task in the browser"]
    understanding = str(plan.get("understanding") or "")[:600]
    if plan.get("can_do") is False:
        reason = str(plan.get("reason") or "This isn't something lunitiAI should do.")
        _update(task_id, understanding=understanding, plan=steps)
        _step(task_id, "plan", "lunitiAI won't do this task", detail=reason, ok=False)
        _finish(task_id, "failed", {"summary": reason, "evidence": []})
        return
    pending = {"kind": "plan", "sites": [str(s) for s in plan.get("sites") or []][:8],
               "needs_signin": [str(s) for s in plan.get("needs_signin") or []][:5],
               "needs_ok": [str(s) for s in plan.get("needs_ok") or []][:6]}
    _update(task_id, understanding=understanding, plan=steps, status="awaiting_approval", pending=pending)
    _step(task_id, "plan", "Plan ready: waiting for your OK" if not feedback else "Revised the plan: waiting for your OK",
          detail="\n".join(f"{i + 1}. {s}" for i, s in enumerate(steps)))


def _busy_elsewhere(task_id: str) -> bool:
    with db.connect() as conn:
        return conn.execute("SELECT 1 FROM agent_tasks WHERE status='running' AND id<>?", (task_id,)).fetchone() is not None


async def approve(task_id: str) -> dict:
    t = get_task(task_id)
    p = t["pending"] or {}
    if t["status"] not in ("awaiting_approval", "waiting_for_you") or p.get("kind") not in ("plan", "action"):
        raise InvalidState("There's nothing waiting for your OK on this task.")
    if _busy_elsewhere(task_id):
        raise InvalidState("Another task is using lunitiAI's browser. Wait for it to finish, or stop it.")
    _update(task_id, status="running", pending=None)
    if p["kind"] == "plan":
        _step(task_id, "approval", "You approved the plan", ok=True)
        _launch(task_id, _loop(task_id, fresh=True))
    else:
        _step(task_id, "approval", f"You said yes: {p.get('title', 'go ahead')}", ok=True)
        _launch(task_id, _loop(task_id, approved=p["action"]))
    return get_task(task_id)


async def decline(task_id: str, note: str | None = None) -> dict:
    t = get_task(task_id)
    p = t["pending"] or {}
    if p.get("kind") not in ("plan", "action"):
        raise InvalidState("There's nothing waiting for your OK on this task.")
    if p["kind"] == "plan":
        if note and note.strip():
            _update(task_id, status="planning", pending=None)
            _step(task_id, "approval", "You asked for changes to the plan", detail=note.strip())
            _launch(task_id, _plan(task_id, feedback=note.strip()))
        else:
            _step(task_id, "approval", "You declined the plan, so lunitiAI did nothing", ok=False)
            _finish(task_id, "stopped", {"summary": "You declined the plan, so nothing was done.", "evidence": []})
        return get_task(task_id)
    if _busy_elsewhere(task_id):
        raise InvalidState("Another task is using lunitiAI's browser.")
    _update(task_id, status="running", pending=None)
    _step(task_id, "approval", f"You said no: {p.get('title', 'that action')}",
          detail=(note or "").strip() or None, ok=False)
    _launch(task_id, _loop(task_id))
    return get_task(task_id)


async def answer(task_id: str, text: str) -> dict:
    t = get_task(task_id)
    kind = (t["pending"] or {}).get("kind")
    if kind not in ("question", "retry"):
        raise InvalidState("lunitiAI isn't waiting for an answer on this task.")
    if _busy_elsewhere(task_id):
        raise InvalidState("Another task is using lunitiAI's browser.")
    _update(task_id, status="running", pending=None)
    _step(task_id, "question", "You asked lunitiAI to try again" if kind == "retry" else "You answered",
          detail=None if kind == "retry" else text.strip())
    _launch(task_id, _loop(task_id))
    return get_task(task_id)


async def open_signin_window(task_id: str) -> dict:
    t = get_task(task_id)
    p = t["pending"] or {}
    if p.get("kind") not in ("signin", "captcha"):
        raise InvalidState("This task isn't waiting for you to sign in.")
    try:
        await browser.session().open_signin_window(p.get("url") or "about:blank")
    except BrowserError as e:
        raise InvalidState(str(e))
    _update(task_id, pending={**p, "window_open": True})
    _step(task_id, "signin", "Opened a normal Edge window for you", detail="Sign in (or finish the check) there, "
          "then close that window and press Continue. lunitiAI can't see or control that window.")
    return get_task(task_id)


async def signed_in(task_id: str) -> dict:
    t = get_task(task_id)
    p = t["pending"] or {}
    if p.get("kind") not in ("signin", "captcha"):
        raise InvalidState("This task isn't waiting for you to sign in.")
    if browser.session().signin_window_open():
        raise InvalidState("The sign-in window is still open. Close it first, then press Continue.")
    if _busy_elsewhere(task_id):
        raise InvalidState("Another task is using lunitiAI's browser.")
    _update(task_id, status="running", pending=None)
    _step(task_id, "signin", "You finished signing in, so lunitiAI carried on", ok=True)
    host = urlparse(p.get("url") or "").hostname
    if host:
        _signed_in_hosts.setdefault(task_id, set()).add(host)
    resume = p.get("resume_action")
    _launch(task_id, _loop(task_id, approved=resume, reopen=None if resume else after_signin_url(p.get("url") or "")))
    return get_task(task_id)


async def stop(task_id: str) -> dict:
    t = get_task(task_id)
    if t["status"] not in ACTIVE:
        return t
    _update(task_id, stop_requested=1)
    job = _tasks.get(task_id)
    if job and not job.done():
        job.cancel()
        try:
            await asyncio.wait_for(asyncio.shield(job), 5)
        except (asyncio.CancelledError, asyncio.TimeoutError, Exception):
            pass
    t = get_task(task_id)
    if t["status"] in ACTIVE:
        _step(task_id, "error", "You stopped the task", ok=False)
        _finish(task_id, "stopped", {"summary": "You stopped this task. Anything done before that stays done.",
                                     "evidence": [], "final_url": (await browser.session().state()).get("url")})
    return get_task(task_id)


async def stop_all() -> int:
    with db.connect() as conn:
        ids = [r[0] for r in conn.execute(f"SELECT id FROM agent_tasks WHERE status IN ({','.join('?' * len(ACTIVE))})",
                                          ACTIVE)]
    for i in ids:
        await stop(i)
    return len(ids)


def recover_after_restart() -> None:
    """Work that was mid-way when lunitiAI closed can't continue by itself: mark it, so nothing runs unexpectedly."""
    with db.connect() as conn:
        rows = conn.execute("SELECT id, status FROM agent_tasks WHERE status IN ('planning','running')").fetchall()
        for tid, status in rows:
            if status == "planning":       # no approved plan yet: nothing worth resuming
                conn.execute("UPDATE agent_tasks SET status='stopped', pending=NULL, completed_at=?, report=? WHERE id=?",
                             (db.now(), json.dumps({"summary": "lunitiAI was closed while this task was being planned, "
                                                    "so it stopped.", "evidence": []}), tid))
    for tid, status in rows:
        if status == "running":            # approved work: keep it, but wait for the person to say carry on
            _update(tid, status="waiting_for_you", pending={"kind": "retry", "reason": "restart"})
            _step(tid, "question", "lunitiAI was closed while this task was running",
                  detail="Everything done so far is kept. Press Try again to carry on, or stop the task.")


async def shutdown() -> None:
    for job in list(_tasks.values()):
        job.cancel()
    for job in list(_tasks.values()):
        try:
            await job
        except BaseException:
            pass
    await browser.reset_session()


# ================================================================== the loop
def _history(task_id: str) -> tuple[str, str]:
    with db.connect() as conn:
        steps = db.rows(conn.execute(
            "SELECT * FROM (SELECT * FROM agent_steps WHERE task_id=? AND kind IN ('action','approval','signin','question','error','check')"
            " ORDER BY id DESC LIMIT 14) ORDER BY id", (task_id,)))
    lines, last_read = [], ""
    for s in steps:
        act = _j(s["action"], {}) or {}
        mark = "" if s["ok"] is None else (" [ok]" if s["ok"] else " [FAILED]")
        detail = s["detail"] or ""
        if s["kind"] == "check" and detail.startswith("{"):
            c = _j(detail, {})
            detail = (f"DONE: the Google Doc \"{c.get('title')}\" exists at {c.get('url')} and lunitiAI checked it "
                      f"({c.get('paragraphs_found')} of {c.get('paragraphs_expected')} paragraphs saved). "
                      "Do not create it again." if c.get("verified") else
                      f"The Google Doc at {c.get('url')} was created but only {c.get('paragraphs_found')} of "
                      f"{c.get('paragraphs_expected')} paragraphs were found when checked.")
        if act.get("type") == "read" and s["ok"]:
            last_read = detail
            detail = f"({len(detail)} characters, see LAST READ below)"
        lines.append(f"- {s['title']}{mark}" + (f": {detail[:300]}" if detail else ""))
    return "\n".join(lines) or "(nothing yet)", last_read


def _clean_href(href: str) -> str:
    if "duckduckgo.com/l/" in href:
        q = parse_qs(urlparse(href).query).get("uddg")
        if q:
            return unquote(q[0])
    return href


def _page_text(snap: dict) -> str:
    out = []
    for e in snap["elements"]:
        kind = e["role"] or (f"{e['tag']}[{e['type']}]" if e["type"] else e["tag"])
        bits = [f"[{e['id']}] {kind} \"{e['name']}\""]
        if e["href"]:
            bits.append(f"-> {_clean_href(e['href'])[:120]}")
        if e["value"]:
            bits.append(f"(value: \"{e['value']}\")")
        elif e["placeholder"] and e["placeholder"] != e["name"]:
            bits.append(f"(placeholder: \"{e['placeholder']}\")")
        if not e["inView"]:
            bits.append("(below)")
        out.append(" ".join(bits))
    return "\n".join(out) or "(no interactive elements found)"


def _step_prompt(t: dict, snap: dict, n: int) -> str:
    history, last_read = _history(t["id"])
    plan = "\n".join(f"{i + 1}. {s}" for i, s in enumerate(t["plan"]))
    notes = "\n".join(f"- {x}" for x in t["notes"]) or "(none yet)"
    tabs = ", ".join(f"[{x['index']}] {x['title'][:40]}{' (current)' if x['active'] else ''}" for x in snap["tabs"])
    parts = [f"TASK: {t['instruction']}", f"YOUR UNDERSTANDING: {t['understanding']}",
             f"PLAN (currently on step {t['plan_progress'] or 1}):\n{plan}", f"NOTES YOU SAVED:\n{notes}",
             f"WHAT HAS HAPPENED SO FAR (oldest first):\n{history}"]
    pages = read_pages(t["id"])
    if pages:
        parts.append(f"PAGES YOU HAVE READ IN FULL IN THIS TASK ({len(pages)}):\n" + "\n".join(f"- {u}" for u in pages)
                     + "\nIf the task asks for a number of sources, count only these.")
    if last_read:
        parts.append(f"LAST READ (page text):\n{last_read[:5000]}")
    parts += [f"CURRENT PAGE: {snap['title']}\nURL: {snap['url']}\nTABS: {tabs}",
              f"ELEMENTS ON THE PAGE:\n{_page_text(snap)}",
              f"VISIBLE TEXT (start):\n{snap['text'][:2000]}",
              f"This is action {n + 1} of at most {MAX_ACTIONS}. Reply with JSON only."]
    return "\n\n".join(parts)


RETURN_PARAMS = ("continue", "followup", "next", "return_to", "returnto", "returnurl", "redirect", "redirect_uri",
                 "redirect_url", "service_url", "dest", "destination")


def after_signin_url(url: str) -> str | None:
    """Where to go once the person has signed in: the page the sign-in page was going to send them to (never the
    sign-in page itself, which would just ask again). None = let the agent decide."""
    u = urlparse(url)
    q = {k.lower(): v for k, v in parse_qs(u.query).items()}
    for key in RETURN_PARAMS:
        for v in q.get(key, []):
            if urlparse(v).scheme in ("http", "https"):
                # some addresses DO something when opened (docs.google.com/.../create makes a new document):
                # go to the page above it instead, and let the agent decide
                return re.sub(r"/create/?$", "/", v.split("?")[0]) if re.search(r"/create/?$", v.split("?")[0]) else v
    host = (u.hostname or "").lower()
    if any(host == h or host.endswith("." + h) for h in SIGNIN_HOSTS) or SIGNIN_PATH.search(u.path or ""):
        return None
    return url or None


def _signin_needed(snap: dict, task_id: str | None = None) -> bool:
    u = urlparse(snap.get("url") or "")
    host = (u.hostname or "").lower()
    if any(host == h or host.endswith("." + h) for h in SIGNIN_HOSTS):
        return True
    if SIGNIN_PATH.search(u.path or ""):
        return True
    # a visible password box: ask once per site (some pages just have a login box in a corner)
    return bool(snap.get("password")) and host not in _signed_in_hosts.get(task_id or "", set())


def _count_actions(task_id: str) -> int:
    with db.connect() as conn:
        return conn.execute("SELECT COUNT(*) FROM agent_steps WHERE task_id=? AND kind='action'", (task_id,)).fetchone()[0]


async def _evidence(task_id: str) -> str | None:
    name = f"{task_id}_{db.new_id('s')[2:]}.jpg".lower()
    return await browser.session().evidence_screenshot(name)


async def _pause(task_id: str, pending: dict, title: str, detail: str | None = None) -> None:
    shot = await _evidence(task_id)
    pending["screenshot"] = shot
    _update(task_id, status="waiting_for_you", pending=pending)
    _step(task_id, "approval" if pending["kind"] == "action" else
          ("question" if pending["kind"] in ("question", "retry") else "signin"), title, detail=detail, screenshot=shot,
          url=(await browser.session().state()).get("url"))


async def _loop(task_id: str, approved: dict | None = None, reopen: str | None = None, fresh: bool = False) -> None:
    s = browser.session()
    failures, recent = 0, []
    try:
        if fresh:
            await s.fresh_start()
        if reopen:
            try:
                await s.goto(reopen)
            except BrowserError as e:
                _step(task_id, "action", "Couldn't reopen the page after sign-in", detail=str(e), ok=False)
        if approved:
            if approved.get("type") in ("click", "type", "press"):
                await s.ensure()
            try:
                await _do(task_id, approved, approved=True)
            except (AgentError, BrowserError, PWTimeout) as e:
                # e.g. lunitiAI was restarted and the page closed: nothing was done; look again and carry on
                _step(task_id, "action", f"Couldn't do what you approved: {_describe(approved)}",
                      detail=f"Nothing was done: {e} lunitiAI will look at the page again.", action=approved, ok=False)
        while True:
            t = get_task(task_id)
            if t["stop_requested"]:
                return
            n = _count_actions(task_id)
            if n >= MAX_ACTIONS:
                _step(task_id, "error", f"Stopped after {MAX_ACTIONS} actions without finishing", ok=False)
                _finish(task_id, "failed", await _report(task_id, "lunitiAI took the maximum number of actions "
                                                                  "without finishing, so it stopped to be safe.", []))
                return
            try:
                snap = await s.snapshot()
            except BrowserError as e:
                raise AgentError(str(e))
            if snap["captcha"]:
                raise NeedsSignIn(snap["url"], captcha=True)
            if _signin_needed(snap, task_id):
                raise NeedsSignIn(snap["url"])
            decision = await _ask_ai(task_id, SYSTEM_STEP, _step_prompt(t, snap, n))
            act = decision.get("action") if isinstance(decision.get("action"), dict) else None
            if not act or "type" not in act:
                failures += 1
                _step(task_id, "error", "The AI didn't choose a valid action", detail=json.dumps(decision)[:500], ok=False)
                if failures >= MAX_FAILURES:
                    raise AskPerson("I'm having trouble deciding what to do next. Can you tell me how to continue?")
                continue
            try:
                ps = int(decision.get("plan_step") or 0)
                if 1 <= ps <= len(t["plan"]):
                    _update(task_id, plan_progress=ps)
            except (TypeError, ValueError):
                pass
            sig = json.dumps(act, sort_keys=True)
            recent = (recent + [sig])[-3:]
            if len(recent) == 3 and len(set(recent)) == 1 and act["type"] not in ("scroll",):
                failures = MAX_FAILURES
                raise AskPerson("I keep trying the same thing without making progress. How should I continue?")
            try:
                await _do(task_id, act, thought=str(decision.get("thought") or "")[:400], elements=snap["elements"])
                failures = 0
            except (AgentError, BrowserError, PWTimeout) as e:
                failures += 1
                _step(task_id, "action", _describe(act, snap["elements"]), detail=f"Didn't work: {e}", action=act,
                      url=snap["url"], ok=False)
                if failures >= MAX_FAILURES:
                    raise AskPerson(f"I've hit {MAX_FAILURES} problems in a row (the last one: {e}). "
                                    "How should I continue? You can also stop the task.")
    except NeedsApproval as e:
        await _pause(task_id, {"kind": "action", "action": e.action, "title": e.title, "reason": e.reason,
                               "preview": e.preview}, f"Waiting for your OK: {e.title}", detail=e.reason)
    except NeedsSignIn as e:
        host = urlparse(e.url).hostname or "this website"
        host = SITE_NAMES.get(host, host)
        if e.captcha:
            await _pause(task_id, {"kind": "captcha", "url": e.url, "site": host},
                         f"{host} wants to check you're a person", detail="lunitiAI doesn't solve CAPTCHAs. Open the "
                         "window, complete the check yourself, close it, then press Continue.")
        else:
            await _pause(task_id, {"kind": "signin", "url": e.url, "site": host, "resume_action": e.resume},
                         f"You need to sign in to {host}",
                         detail="lunitiAI never types passwords. Open the sign-in window, sign in yourself, close the "
                                "window, then press Continue.")
    except AskPerson as e:
        await _pause(task_id, {"kind": "question", "question": e.question}, "lunitiAI has a question for you",
                     detail=e.question)
    except Finished as e:
        _step(task_id, "report", "Finished", detail=e.summary, ok=True, screenshot=await _evidence(task_id),
              url=(await s.state()).get("url"))
        _finish(task_id, "completed", await _report(task_id, e.summary, e.evidence))
    except AIFailed as e:
        if e.temporary:                    # keep everything done so far; carry on when the service is back
            await _pause(task_id, {"kind": "retry", "error": str(e)}, "The AI service isn't answering right now",
                         detail=f"{e} Your task is saved. Press Try again in a minute or two.")
            return
        _step(task_id, "error", "The AI service had a problem", detail=str(e), ok=False)
        _finish(task_id, "failed", await _report(task_id, f"lunitiAI stopped because the AI service had a problem: {e}", []))
    except asyncio.CancelledError:
        raise
    except Exception as e:      # never leave a task stuck in "running"
        _step(task_id, "error", "Something unexpected went wrong", detail=f"{type(e).__name__}: {e}"[:600], ok=False)
        _finish(task_id, "failed", await _report(task_id, "lunitiAI hit an unexpected problem and stopped.", []))


async def _report(task_id: str, summary: str, evidence: list) -> dict:
    t = get_task(task_id)
    with db.connect() as conn:
        shot = conn.execute("SELECT screenshot FROM agent_steps WHERE task_id=? AND screenshot IS NOT NULL ORDER BY id DESC"
                            " LIMIT 1", (task_id,)).fetchone()
        checked = [json.loads(r[0]) for r in conn.execute(
            "SELECT detail FROM agent_steps WHERE task_id=? AND kind='check' AND detail LIKE '{%' ORDER BY id", (task_id,))]
    state = await browser.session().state()
    return {"summary": str(summary)[:2000], "evidence": [str(e)[:400] for e in (evidence or [])][:12],
            "checked": checked, "notes": t["notes"], "final_url": state.get("url"),
            "screenshot": shot[0] if shot else None, "actions": _count_actions(task_id), "pages_read": read_pages(task_id)}


# ================================================================== actions (with the safety rules)
def _el_name(eid, elements) -> str:
    for e in elements or []:
        if e["id"] == eid:
            return e["name"] or e["placeholder"] or e["tag"]
    return f"element {eid}"


def _describe(act: dict, elements=None) -> str:
    k = act.get("type")
    if k == "goto":
        return f"Opened {urlparse(str(act.get('url'))).hostname or act.get('url')}"
    if k == "search":
        return f"Searched the web for “{act.get('query')}”"
    if k == "click":
        return f"Clicked “{act.get('_name') or _el_name(act.get('id'), elements)}”"
    if k == "type":
        text = str(act.get("text") or "")
        return f"Typed “{text[:60]}{'…' if len(text) > 60 else ''}” into “{act.get('_name') or _el_name(act.get('id'), elements)}”" + \
            (" and pressed Enter" if act.get("submit") else "")
    if k == "press":
        return f"Pressed {act.get('key')}"
    if k == "scroll":
        return f"Scrolled {act.get('direction', 'down')}"
    if k == "back":
        return "Went back a page"
    if k == "switch_tab":
        return f"Switched to tab {act.get('index')}"
    if k == "read":
        return "Read the page"
    if k == "note":
        return "Saved a note"
    if k == "google_doc":
        return f"Create the Google Doc “{act.get('title')}”"
    return str(k)


def _form_preview(values: list[dict]) -> str | None:
    if not values:
        return None
    return "\n".join(f"{v['name']}: {v['value'] or '(empty)'}" for v in values)


class _Approval(NeedsApproval):
    def __init__(self, act, title, reason, preview=None):
        super().__init__(reason, preview)
        self.action, self.title = act, title


async def _do(task_id: str, act: dict, *, approved: bool = False, thought: str = "", elements=None) -> None:
    s = browser.session()
    k = act.get("type")
    title = _describe(act, elements)
    if elements is not None:
        act = {**act, "_name": _el_name(act.get("id"), elements)} if k in ("click", "type") else act
    shot_needed = True
    detail = thought or None

    if k == "finish":
        raise Finished(str(act.get("summary") or "Done."), act.get("evidence") or [])
    if k == "ask_user":
        raise AskPerson(str(act.get("question") or "How should I continue?"))
    if k == "note":
        text = str(act.get("text") or "").strip()[:1500]
        if not text:
            raise AgentError("The note was empty.")
        t = get_task(task_id)
        _update(task_id, notes=(t["notes"] + [text])[-40:])
        _step(task_id, "action", title, detail=text, action=act, ok=True)
        return

    if k == "goto":
        url = str(act.get("url") or "").strip()
        if url and "://" not in url:
            url = "https://" + url
        await s.goto(url)
    elif k == "search":
        q = str(act.get("query") or "").strip()
        if not q:
            raise AgentError("The search was empty.")
        await s.search(q)
    elif k == "click":
        eid = int(act.get("id") or 0)
        info = await s.element_info(eid)
        label = info["text"] or act.get("_name") or ""
        if not approved:
            if info["isSubmit"] and info["inForm"] and not info["isSearch"]:
                raise _Approval(act, f"Click “{label[:60]}”", "This button sends the form below. Check each field "
                                "says what you expect: lunitiAI asks before sending anything.",
                                preview=_form_preview(await s.form_values(eid)))
            if SENSITIVE_WORDS.search(label):
                values = await s.form_values(eid) if info["inForm"] else []
                raise _Approval(act, f"Click “{label[:60]}”", "This could send, publish, buy, delete or change "
                                "something, so lunitiAI asks first.", preview=_form_preview(values))
        await s.click(eid)
    elif k == "type":
        eid = int(act.get("id") or 0)
        text = str(act.get("text") or "")
        info = await s.element_info(eid)
        if info["type"] in ("password", "file") or SENSITIVE_FIELD.search(info["hints"]):
            raise AgentError("lunitiAI never types into password, payment or file fields. If this is a sign-in, "
                             "the person signs in themselves.")
        if act.get("submit") and not approved and not info["isSearch"]:
            raise _Approval(act, f"Type into “{(info['text'] or act.get('_name') or 'a field')[:50]}” and press Enter",
                            "Pressing Enter here may send or submit what was typed, so lunitiAI asks first.",
                            preview=text[:1500])
        await s.type(eid, text, submit=bool(act.get("submit")))
        detail = (detail + "\n" if detail else "") + f"Typed: {text[:400]}"
    elif k == "press":
        key = str(act.get("key") or "")
        if key not in SAFE_KEYS:
            raise AgentError(f"lunitiAI only presses simple keys ({', '.join(sorted(SAFE_KEYS))}).")
        if key == "Enter" and not approved:
            f = await s.focused_info()
            if f and not f["isSearch"] and (f["inForm"] or f["tag"] not in ("a", "button")):
                raise _Approval(act, "Press Enter", "Pressing Enter here may send or submit something, so lunitiAI "
                                "asks first.")
        await s.press(key)
    elif k == "scroll":
        await s.scroll(str(act.get("direction") or "down"))
    elif k == "back":
        await s.back()
    elif k == "switch_tab":
        await s.switch_tab(int(act.get("index") or 0))
    elif k == "read":
        text = await s.read(int(act["id"]) if act.get("id") else None)
        _step(task_id, "action", title, detail=text, action=act, url=s.page.url, ok=True)
        return
    elif k == "google_doc":
        doc_title = str(act.get("title") or "").strip()[:150] or "Untitled document"
        content = str(act.get("content") or "").strip()
        if len(content) < 20:
            raise AgentError("The document content was empty. Write the full content first.")
        existing = _doc_already_made(task_id, doc_title)
        if existing:
            raise AgentError(f"You already created the Google Doc “{doc_title}” in this task ({existing}). "
                             "Don't create it again: finish the task if it's done.")
        if not approved:
            problems = draft_problems(get_task(task_id)["instruction"], content, len(read_pages(task_id)),
                                      check_sources(task_id, content))
            if problems:                       # send it back to the AI; the person only sees drafts that fit the task
                raise AgentError("The document doesn't match the task yet, so lunitiAI didn't ask the person: "
                                 + " ".join(problems) + " Fix this, then create the doc again.")
            src = check_sources(task_id, content)
            note = (f" Sources: {src['links']} link(s), {src['links_visited']} of them opened by lunitiAI in this task."
                    if src["links"] else " It contains no source links.")
            if src["unvisited"]:
                note += " Not opened by lunitiAI: " + ", ".join(src["unvisited"]) + "."
            raise _Approval(act, f"Create the Google Doc “{doc_title}”", "lunitiAI will create a new, private Google "
                            "Doc in your account (not shared with anyone) and put this into it." + note,
                            preview=content[:6000])
        try:
            result = await write_google_doc(doc_title, content)
        except NeedsSignIn as e:
            e.resume = act                     # you already said yes: carry on with it after signing in
            raise
        result["sources"] = check_sources(task_id, content)
        _step(task_id, "action", f"Created the Google Doc “{doc_title}”", action={"type": "google_doc", "title": doc_title},
              url=result["url"], ok=True, screenshot=await _evidence(task_id))
        ok = result["verified"]
        _step(task_id, "check", "Checked the document saved correctly" if ok else "The document didn't fully check out",
              detail=json.dumps(result), url=result["url"], ok=ok)
        return
    else:
        raise AgentError(f"Unknown action “{k}”.")

    _step(task_id, "action", title, detail=detail, action={kk: v for kk, v in act.items() if kk != "_name"},
          url=s.page.url if s.page else None, ok=True, screenshot=await _evidence(task_id) if shot_needed else None)


def _url_key(url: str) -> str:
    u = urlparse(url.strip())
    host = (u.hostname or "").lower()
    host = host[4:] if host.startswith("www.") else host
    return f"{host}{u.path.rstrip('/')}".lower()


def visited_pages(task_id: str) -> list[str]:
    """Pages the browser was really on after a successful action in this task (not what the AI says it saw)."""
    with db.connect() as conn:
        rows = conn.execute("SELECT url FROM agent_steps WHERE task_id=? AND kind='action' AND ok=1 AND url LIKE 'http%'"
                            " ORDER BY id", (task_id,)).fetchall()
    return list(dict.fromkeys(r[0] for r in rows))


def read_pages(task_id: str) -> list[str]:
    """Pages lunitiAI actually read in full (the "read" action), in order."""
    with db.connect() as conn:
        rows = conn.execute("SELECT url, action FROM agent_steps WHERE task_id=? AND kind='action' AND ok=1"
                            " AND url LIKE 'http%' ORDER BY id", (task_id,)).fetchall()
    return list(dict.fromkeys(u for u, a in rows if (_j(a, {}) or {}).get("type") == "read"))


def check_sources(task_id: str, content: str) -> dict:
    links = [l for l in links_in(content) if "docs.google.com" not in l]
    seen = {_url_key(u) for u in visited_pages(task_id)}
    unvisited = [l for l in links if _url_key(l) not in seen]
    return {"links": len(links), "links_visited": len(links) - len(unvisited), "unvisited": unvisited[:10]}


NUMBER_WORDS = {"two": 2, "three": 3, "four": 4, "five": 5, "six": 6, "seven": 7, "eight": 8, "nine": 9, "ten": 10}
SOURCES_WANTED = re.compile(r"\b(\d{1,2}|two|three|four|five|six|seven|eight|nine|ten)\s+(?:[\w-]+\s+){0,3}?"
                            r"(?:sources|resources|articles|websites|sites|references|pages)\b", re.I)
COMPARE_ASKED = re.compile(r"\bcompar(?:e|es|ing|ison)\b", re.I)
COMPARE_HEADING = re.compile(r"^#{2,3}\s+.*\b(compar\w*|versus|vs\.?|side[- ]by[- ]side)\b", re.I | re.M)


def draft_problems(instruction: str, content: str, pages_read: int, src: dict) -> list[str]:
    """What the task asked for that the draft document doesn't do yet (checked by code before the person is asked)."""
    problems = []
    m = SOURCES_WANTED.search(instruction or "")
    wanted = (int(m.group(1)) if m.group(1).isdigit() else NUMBER_WORDS[m.group(1).lower()]) if m else 0
    if wanted and pages_read < wanted:
        problems.append(f"The task asks for {wanted} sources but you have read only {pages_read} in full: "
                        "find and read more first.")
    elif wanted and src.get("links_visited", 0) < wanted:
        problems.append(f"The task asks for {wanted} sources but the document links only "
                        f"{src.get('links_visited', 0)} pages you opened: list all {wanted} in References.")
    if src.get("unvisited"):
        problems.append("Remove links you didn't open in this task: " + ", ".join(src["unvisited"][:3]) + ".")
    if COMPARE_ASKED.search(instruction or "") and not COMPARE_HEADING.search(content or ""):
        problems.append("The task asks you to compare the sources, but there's no comparison section: add a section "
                        "like \"## How the sources compare\" (who each is for, depth, strengths).")
    return problems


def _doc_already_made(task_id: str, title: str) -> str | None:
    with db.connect() as conn:
        for (detail,) in conn.execute("SELECT detail FROM agent_steps WHERE task_id=? AND kind='check'", (task_id,)):
            c = _j(detail, {})
            if c.get("kind") == "google_doc" and _norm(c.get("title") or "") == _norm(title):
                return c.get("url")
    return None


# ================================================================== skill: Google Docs
DOC_URL = re.compile(r"docs\.google\.com/document/d/([A-Za-z0-9_-]+)")


LIST_TAG = {"li": "ul", "li2": "ul", "ol": "ol", "ol2": "ol"}    # bullets, sub-bullets, numbered, numbered sub-items
TYPED_PREFIX = {"li": "• ", "li2": "    ◦ ", "ol": "• ", "ol2": "    ◦ "}   # only for the key-by-key fallback


def _plain_lines(content: str) -> list[tuple[str, str]]:
    out = []
    for raw in content.splitlines():
        line = raw.rstrip()
        if not line.strip():
            continue
        m = re.match(r"^(#{1,3})\s+(.*)$", line)
        if m:
            out.append((f"h{len(m.group(1))}", m.group(2).strip()))
        elif re.match(r"^\s*(?:[-*•]|\d{1,3}[.)])\s+", line):
            numbered = bool(re.match(r"^\s*\d{1,3}[.)]\s+", line))
            indent = len(line.expandtabs(4)) - len(line.expandtabs(4).lstrip())
            sub = indent >= 2 and bool(out) and out[-1][0] in LIST_TAG      # an indented item under a list item
            kind = ("ol" if numbered else "li") + ("2" if sub else "")
            out.append((kind, re.sub(r"^\s*(?:[-*•]|\d{1,3}[.)])\s+", "", line)))
        else:
            out.append(("p", line.strip()))
    return out


def _norm(t: str) -> str:
    return re.sub(r"\s+", " ", re.sub(r"[*_`]", "", t)).strip().lower()


LINK_MD = re.compile(r"\[([^\]]+)\]\((https?://[^)\s]+)\)")
BARE_URL = re.compile(r"https?://[^\s<>\"')\]]+[^\s<>\"')\].,;:!?]")


def _visible(text: str) -> str:
    """What a reader sees: [Title](url) shows as Title."""
    return LINK_MD.sub(r"\1", text)


def links_in(text: str) -> list[str]:
    """Every web address in the content, in order, without repeats."""
    found = [m.group(2) for m in LINK_MD.finditer(text)] + BARE_URL.findall(LINK_MD.sub(" ", text))
    return list(dict.fromkeys(found))


def _link_html(m: re.Match) -> str:
    if m.group(1):
        return f'<a href="{m.group(2)}">{m.group(1)}</a>'
    return f'<a href="{m.group(3)}">{m.group(3)}</a>'


def _inline(text: str) -> str:
    """Links become real links; **bold** and *italic* become real bold and italic, instead of showing the marks."""
    t = html_lib.escape(text, quote=False)
    t = re.sub(r"\[([^\]]+)\]\((https?://[^)\s]+)\)|(https?://[^\s<>\"')\]]+[^\s<>\"')\].,;:!?])", _link_html, t)
    t = re.sub(r"\*\*(.+?)\*\*", r"<strong>\1</strong>", t)
    t = re.sub(r"(?<![\w*])\*(?!\s)(.+?)(?<!\s)\*(?![\w*])", r"<em>\1</em>", t)
    return t


def _doc_html(lines: list[tuple[str, str]]) -> str:
    """The content as simple HTML (real headings, paragraphs, bullet and numbered lists, sub-items nested inside
    their item) for pasting into Google Docs."""
    out, top, sub = [], None, None          # the open list tag (ul/ol) and the open nested list tag
    for kind, text in lines:
        t = _inline(text)
        if kind in ("li2", "ol2") and top:
            tag = LIST_TAG[kind]
            if sub != tag:
                if sub:
                    out.append(f"</{sub}>")
                out.append(f"<{tag}>")
                sub = tag
            out.append(f"<li>{t}</li>")
            continue
        if sub:
            out.append(f"</{sub}>")
            sub = None
        if kind in LIST_TAG:
            tag = LIST_TAG[kind[:2]]
            if top == tag:
                out.append("</li>")
            else:
                if top:
                    out.append(f"</li></{top}>")
                out.append(f"<{tag}>")
                top = tag
            out.append(f"<li>{t}")
            continue
        if top:
            out.append(f"</li></{top}>")
            top = None
        out.append(f"<{kind}>{t}</{kind}>")
    if sub:
        out.append(f"</{sub}>")
    if top:
        out.append(f"</li></{top}>")
    return '<meta charset="utf-8">' + "".join(out)


class _Blocks(HTMLParser):
    """Reads Google Docs' HTML export into blocks: (tag, text) for each heading, paragraph and list item."""
    TAGS = {"h1", "h2", "h3", "h4", "h5", "h6", "p", "li"}

    def __init__(self):
        super().__init__()
        self.blocks: list[tuple[str, str]] = []
        self.raw: list[tuple[str, str]] = []           # the same blocks before any clean-up
        self._tag, self._buf, self._skip = None, [], 0

    def handle_starttag(self, tag, attrs):
        if tag in ("style", "script", "title", "head"):
            self._skip += 1
        elif tag in self.TAGS:
            self._flush()
            self._tag = tag

    def handle_endtag(self, tag):
        if tag in ("style", "script", "title", "head"):
            self._skip = max(0, self._skip - 1)
        elif tag in self.TAGS:
            self._flush()

    def handle_data(self, data):
        if self._tag and not self._skip:
            self._buf.append(data)

    def _flush(self):
        if self._tag:
            raw = "".join(self._buf)
            text = _norm(raw)
            if raw.strip():
                self.raw.append((self._tag, raw))
            if text:
                self.blocks.append((self._tag, text))
        self._tag, self._buf = None, []


def check_doc_structure(lines: list[tuple[str, str]], exported_html: str) -> dict:
    """Compare what was meant to be written with the saved document, block by block: every paragraph must be its own
    paragraph and every heading a real heading (not just the right words somewhere in the document)."""
    parser = _Blocks()
    parser.feed(exported_html)
    blocks = [(tag, re.sub(r"^[•●◦▪-]\s*", "", text)) for tag, text in parser.blocks]
    found = headings_found = 0
    headings_expected = sum(1 for k, _ in lines if k.startswith("h"))
    for kind, text in lines:
        want = _norm(_visible(text))[:80]
        match = next((tag for tag, got in blocks if got[:80] == want), None)
        if match:
            found += 1
            if kind.startswith("h") and match.startswith("h"):
                headings_found += 1
    expected = len(lines)
    leftover = len(re.findall(r"\*\*|__|^#{1,6} |\]\(https?:", "\n".join(t for _, t in parser.raw), flags=re.M))   # formatting marks shown as text
    return {"leftover_marks": leftover, "paragraphs_expected": expected, "paragraphs_found": found, "headings_expected": headings_expected,
            "headings_found": headings_found, "blocks_in_document": len(blocks),
            "verified": expected > 0 and found >= max(1, int(expected * 0.9)) and headings_found == headings_expected
            and leftover == 0}


PASTE_JS = r"""
([html, text]) => {
  const target = document.querySelector('[contenteditable="true"]') || document.activeElement || document.body;
  const data = new DataTransfer();
  data.setData('text/html', html);
  data.setData('text/plain', text);
  const ev = new ClipboardEvent('paste', { clipboardData: data, bubbles: true, cancelable: true });
  target.dispatchEvent(ev);
  return ev.defaultPrevented;
}
"""


async def _export(s, doc_id: str) -> str:
    r = await s.ctx.request.get(f"https://docs.google.com/document/d/{doc_id}/export?format=html", timeout=20_000)
    return await r.text() if r.ok else ""


async def write_google_doc(title: str, content: str) -> dict:
    """Create a new Google Doc in the signed-in account and put the content in it with real headings and paragraphs,
    then check the SAVED document (exported with the person's own session) block by block."""
    s = browser.session()
    await s.goto("https://docs.google.com/document/create")
    page = s.page
    try:
        await page.wait_for_url(DOC_URL, timeout=30_000)
    except PWTimeout:
        snap = await s.snapshot()
        if _signin_needed(snap):
            raise NeedsSignIn(snap["url"])
        raise AgentError("Google Docs didn't open a new document.")
    doc_id = DOC_URL.search(page.url).group(1)
    url = f"https://docs.google.com/document/d/{doc_id}/edit"
    await page.wait_for_selector(".kix-appview-editor", timeout=30_000)
    await asyncio.sleep(1.5)

    title_set = False
    try:
        box = page.locator("input.docs-title-input").first
        await box.click(timeout=5_000)
        await page.keyboard.press("Control+A")
        await page.keyboard.insert_text(title)
        await page.keyboard.press("Enter")
        title_set = True
    except (PWTimeout, PWError):
        pass

    await page.locator(".kix-appview-editor").first.click(timeout=8_000)
    await asyncio.sleep(0.5)
    lines = _plain_lines(content)
    plain = "\n".join(TYPED_PREFIX.get(k, "") + t for k, t in lines)

    # 1) paste it as formatted text (keeps headings and paragraphs; doesn't touch your clipboard)
    method = "paste"
    pasted = False
    try:
        handle = await page.query_selector("iframe.docs-texteventtarget-iframe")
        frame = await handle.content_frame() if handle else None
        if frame:
            pasted = bool(await frame.evaluate(PASTE_JS, [_doc_html(lines), plain]))
    except PWError:
        pasted = False
    # 2) otherwise type it, one paragraph at a time
    if not pasted:
        method = "typing"
        for i, (kind, text) in enumerate(lines):
            await page.keyboard.type(TYPED_PREFIX.get(kind, "") + text, delay=2)
            if i < len(lines) - 1:
                await page.keyboard.press("Enter")
                await asyncio.sleep(0.12)

    result: dict = {}
    for _ in range(10):
        await asyncio.sleep(2)
        try:
            result = check_doc_structure(lines, await _export(s, doc_id))
        except PWError:
            continue
        if result["paragraphs_found"] == result["paragraphs_expected"] and result["headings_found"] == result["headings_expected"]:
            break
    try:
        page_title = await page.title()
    except PWError:
        page_title = ""
    title_ok = _norm(title) in _norm(page_title)
    try:
        saved = await _export(s, doc_id)
    except PWError:
        saved = ""
    links = links_in(content)
    links_saved = sum(1 for l in links if l in saved or quote(l, safe="") in saved or html_lib.escape(l) in saved)
    return {"kind": "google_doc", "url": url, "title": title, "title_set": title_set and title_ok, "method": method,
            "links_expected": len(links), "links_saved": links_saved,
            **(result or check_doc_structure(lines, ""))}
