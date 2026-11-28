"""SQLite storage.

Vocabulary (new product language, mapped from the MVP):
  ai_calls     <- executions         one request to the AI, with full technical metadata
  events       <- execution_events   the activity log: plain-language message + technical detail
  automations  <- workflows          a named recipe (trigger + list of steps)
  runs         <- workflow_runs      one run of an automation, which can pause for approval
  approvals    <- approvals          "Needs your OK" items
"""
import json
import sqlite3
import uuid
from datetime import datetime, timezone

from . import config

SCHEMA_VERSION = 4

# Browser agent: a task the person describes, and every step the agent takes (with screenshots as evidence).
MIGRATION_4 = """
ALTER TABLE ai_calls ADD COLUMN task_id TEXT;
CREATE TABLE IF NOT EXISTS agent_tasks (
    id             TEXT PRIMARY KEY,
    instruction    TEXT NOT NULL,
    status         TEXT NOT NULL,       -- planning | awaiting_approval | running | waiting_for_you | completed | failed | stopped
    understanding  TEXT,
    plan           TEXT,                -- JSON list of plan steps
    plan_progress  INTEGER NOT NULL DEFAULT 0,
    notes          TEXT NOT NULL DEFAULT '[]',   -- JSON: findings the agent saved while working
    report         TEXT,                -- JSON: summary + evidence
    pending        TEXT,                -- JSON: what the agent is waiting for (plan / action / sign-in / question)
    stop_requested INTEGER NOT NULL DEFAULT 0,
    created_at     TEXT NOT NULL,
    completed_at   TEXT
);
CREATE TABLE IF NOT EXISTS agent_steps (
    id          INTEGER PRIMARY KEY AUTOINCREMENT,
    task_id     TEXT NOT NULL REFERENCES agent_tasks(id) ON DELETE CASCADE,
    kind        TEXT NOT NULL,          -- plan | think | action | check | approval | signin | question | report | error
    title       TEXT NOT NULL,          -- plain language
    detail      TEXT,
    action      TEXT,                   -- JSON of the action taken
    url         TEXT,
    screenshot  TEXT,
    ok          INTEGER,                -- 1 succeeded, 0 failed, NULL n/a
    created_at  TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_agent_steps_task ON agent_steps(task_id);
"""

# Phase 2: websites lunitiAI may visit, remembered page versions (for change checks), screenshots.
MIGRATION_3 = """
CREATE TABLE IF NOT EXISTS sites (
    id          TEXT PRIMARY KEY,
    host        TEXT NOT NULL UNIQUE,           -- e.g. example.com (also allows its subdomains)
    label       TEXT NOT NULL,
    level       TEXT NOT NULL,                  -- read | fill
    created_at  TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS page_snapshots (
    automation_id TEXT NOT NULL,
    key           TEXT NOT NULL,                -- url + optional page part
    url           TEXT NOT NULL,
    text          TEXT NOT NULL,
    captured_at   TEXT NOT NULL,
    PRIMARY KEY (automation_id, key)
);
ALTER TABLE events ADD COLUMN screenshot TEXT;
ALTER TABLE approvals ADD COLUMN screenshot TEXT;
"""

# Phase 1: background runs that can be stopped, folder permissions, a change log for undo, triggers.
MIGRATION_2 = """
ALTER TABLE runs ADD COLUMN progress TEXT;
ALTER TABLE runs ADD COLUMN stop_requested INTEGER NOT NULL DEFAULT 0;
ALTER TABLE runs ADD COLUMN trigger TEXT NOT NULL DEFAULT 'manual';
ALTER TABLE automations ADD COLUMN last_triggered_at TEXT;
ALTER TABLE approvals ADD COLUMN kind TEXT NOT NULL DEFAULT 'ask';
CREATE TABLE IF NOT EXISTS folders (
    id          TEXT PRIMARY KEY,
    path        TEXT NOT NULL UNIQUE,           -- absolute, resolved path
    label       TEXT NOT NULL,
    level       TEXT NOT NULL,                  -- read | organise
    created_at  TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS changes (
    id          INTEGER PRIMARY KEY AUTOINCREMENT,
    run_id      TEXT REFERENCES runs(id) ON DELETE SET NULL,
    action      TEXT NOT NULL,                  -- move | create
    src         TEXT,                           -- original path (move)
    dst         TEXT NOT NULL,                  -- new path
    size        INTEGER,
    mtime       REAL,
    created_at  TEXT NOT NULL,
    undone_at   TEXT,
    undo_note   TEXT
);
CREATE INDEX IF NOT EXISTS idx_changes_run ON changes(run_id);
"""

SCHEMA = """
CREATE TABLE IF NOT EXISTS ai_calls (
    id                TEXT PRIMARY KEY,
    created_at        TEXT NOT NULL,
    completed_at      TEXT,
    source            TEXT NOT NULL,            -- quick_task | automation
    run_id            TEXT REFERENCES runs(id) ON DELETE SET NULL,
    step_index        INTEGER,
    client_request_id TEXT UNIQUE,
    prompt            TEXT NOT NULL,
    system_prompt     TEXT,
    temperature       REAL,
    response          TEXT,
    model_requested   TEXT NOT NULL,
    model_used        TEXT,
    provider          TEXT NOT NULL,
    upstream_provider TEXT,
    status            TEXT NOT NULL,            -- running | success | failed
    latency_ms        INTEGER,
    total_ms          INTEGER,
    input_tokens      INTEGER,
    output_tokens     INTEGER,
    total_tokens      INTEGER,
    fallback_attempts INTEGER,
    error             TEXT,
    error_type        TEXT
);
CREATE INDEX IF NOT EXISTS idx_ai_calls_created ON ai_calls(created_at);

CREATE TABLE IF NOT EXISTS automations (
    id          TEXT PRIMARY KEY,
    name        TEXT NOT NULL,
    description TEXT,
    status      TEXT NOT NULL,                  -- draft | active
    recipe      TEXT NOT NULL,                  -- JSON: {"trigger": {...}, "steps": [...]}
    created_at  TEXT NOT NULL,
    updated_at  TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS runs (
    id                TEXT PRIMARY KEY,
    automation_id     TEXT NOT NULL REFERENCES automations(id) ON DELETE CASCADE,
    client_request_id TEXT UNIQUE,
    status            TEXT NOT NULL,            -- running | waiting_for_you | completed | failed | declined
    recipe            TEXT NOT NULL,            -- JSON snapshot taken when the run started
    input             TEXT NOT NULL,
    current_step      INTEGER NOT NULL DEFAULT 0,
    outputs           TEXT NOT NULL DEFAULT '{}',  -- JSON: values saved by steps (save_as)
    step_results      TEXT NOT NULL DEFAULT '[]',  -- JSON: one entry per finished step
    summary           TEXT,                     -- one plain-language sentence about the outcome
    created_at        TEXT NOT NULL,
    completed_at      TEXT
);
CREATE INDEX IF NOT EXISTS idx_runs_automation ON runs(automation_id);

CREATE TABLE IF NOT EXISTS approvals (
    id          TEXT PRIMARY KEY,
    run_id      TEXT NOT NULL REFERENCES runs(id) ON DELETE CASCADE,
    step_index  INTEGER NOT NULL,
    question    TEXT NOT NULL,
    preview     TEXT,                           -- what the person is approving (e.g. the AI draft)
    status      TEXT NOT NULL,                  -- pending | approved | declined
    created_at  TEXT NOT NULL,
    decided_at  TEXT,
    note        TEXT,
    UNIQUE(run_id, step_index)
);

CREATE TABLE IF NOT EXISTS events (
    id          INTEGER PRIMARY KEY AUTOINCREMENT,
    created_at  TEXT NOT NULL,
    ai_call_id  TEXT REFERENCES ai_calls(id) ON DELETE CASCADE,
    run_id      TEXT REFERENCES runs(id) ON DELETE CASCADE,
    kind        TEXT NOT NULL,                  -- machine-readable event type
    message     TEXT NOT NULL,                  -- plain language, shown to everyone
    detail      TEXT                            -- technical detail, shown on request
);
CREATE INDEX IF NOT EXISTS idx_events_ai_call ON events(ai_call_id);
CREATE INDEX IF NOT EXISTS idx_events_run ON events(run_id);
CREATE INDEX IF NOT EXISTS idx_events_created ON events(created_at);

CREATE TABLE IF NOT EXISTS settings (
    key   TEXT PRIMARY KEY,
    value TEXT NOT NULL
);
"""

SAMPLE_AUTOMATION = {
    "name": "Customer feedback sorter",
    "description": "Reads a piece of customer feedback, decides if it is positive, neutral or negative, "
                   "and asks you before recording the follow-up.",
    "recipe": {
        "trigger": {"type": "manual"},
        "steps": [
            {"type": "ai", "label": "Decide if the feedback is positive, neutral or negative",
             "system": "You are a customer-feedback analyst. Reply in exactly two lines.\n"
                       "Line 1: CLASSIFICATION: <positive|neutral|negative>\n"
                       "Line 2: REASON: <one short sentence>",
             "prompt": "Classify this customer feedback:\n\n\"\"\"{{input}}\"\"\"",
             "model": None, "temperature": 0.2, "save_as": "classification"},
            {"type": "check", "label": "Make sure the answer contains a valid classification",
             "target": "classification",
             "checks": [{"type": "not_empty"},
                        {"type": "contains_any", "value": "positive, neutral, negative"},
                        {"type": "max_length", "value": 600}]},
            {"type": "ask", "label": "Ask me before recording the follow-up",
             "question": "Tag this feedback with the classification and send it to the customer-success queue?",
             "show": "classification"},
            {"type": "note", "label": "Record the follow-up",
             "text": "Tagged the feedback and queued it for customer success (recorded inside lunitiAI only)."},
        ],
    },
}


def now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="milliseconds").replace("+00:00", "Z")


def new_id(prefix: str) -> str:
    return f"{prefix}_{uuid.uuid4().hex[:12]}"


def connect() -> sqlite3.Connection:
    path = config.db_path()
    path.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(path, timeout=10)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON")
    return conn


def init_db() -> None:
    with connect() as conn:
        conn.executescript(SCHEMA)
        version = conn.execute("PRAGMA user_version").fetchone()[0]
        if version < 2:
            conn.executescript(MIGRATION_2)
        if version < 3:
            conn.executescript(MIGRATION_3)
        if version < 4:
            conn.executescript(MIGRATION_4)
        conn.execute(f"PRAGMA user_version = {SCHEMA_VERSION}")
        conn.execute("INSERT OR IGNORE INTO settings(key, value) VALUES ('theme', 'dark')")
        if not conn.execute("SELECT 1 FROM settings WHERE key='sample_seeded'").fetchone():
            ts = now()
            conn.execute(
                "INSERT INTO automations(id, name, description, status, recipe, created_at, updated_at) VALUES (?,?,?,?,?,?,?)",
                (new_id("auto"), SAMPLE_AUTOMATION["name"], SAMPLE_AUTOMATION["description"], "active",
                 json.dumps(SAMPLE_AUTOMATION["recipe"]), ts, ts))
            conn.execute("INSERT INTO settings(key, value) VALUES ('sample_seeded', '1')")


def row(r):
    return dict(r) if r is not None else None


def rows(rs):
    return [dict(r) for r in rs]


def add_event(conn: sqlite3.Connection, kind: str, message: str, *, detail: str | None = None,
              ai_call_id: str | None = None, run_id: str | None = None, ts: str | None = None,
              screenshot: str | None = None) -> None:
    conn.execute(
        "INSERT INTO events(created_at, ai_call_id, run_id, kind, message, detail, screenshot) VALUES (?,?,?,?,?,?,?)",
        (ts or now(), ai_call_id, run_id, kind, message, detail, screenshot))


def get_setting(key: str, default: str | None = None) -> str | None:
    with connect() as conn:
        r = conn.execute("SELECT value FROM settings WHERE key=?", (key,)).fetchone()
        return r["value"] if r else default


def set_setting(key: str, value: str) -> None:
    with connect() as conn:
        conn.execute("INSERT INTO settings(key, value) VALUES (?, ?) ON CONFLICT(key) DO UPDATE SET value=excluded.value",
                     (key, value))
