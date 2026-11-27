"""Recipes (automations): what they can contain, validation, and storage. Running them lives in runner.py.

Triggers:  manual · schedule (days + time) · new_file (a new file appears in a granted folder)
Steps:
  ai          ask the AI and save the answer                         (uses the AI service)
  check       verify a saved answer; the run stops if it fails
  ask         pause for a person's OK, then continue
  note        record a note in the activity log only
  list_files  look at the files in a granted folder                  (needs "Look only")
  read_files  read text from files in a granted folder               (needs "Look only")
  sort_files  move files into subfolders, by type or AI decision     (needs "Look and organise", undoable)
  write_file  save a new text file in a granted folder                (needs "Look and organise", undoable)
"""
import json
import re
from typing import Annotated, Literal, Union
from urllib.parse import urlparse

from pydantic import BaseModel, Field, field_validator, model_validator

from . import db, permissions
from .files import safe_folder_name

MAX_PROMPT = 20_000
NAME_RE = r"^[a-z_][a-z0-9_]{0,39}$"
TEMPLATE_RE = re.compile(r"\{\{\s*([a-z_][a-z0-9_]*)\s*\}\}")
BUILTINS = {"input", "date", "time"}
PATTERN_RE = r"^[^\\/:]{1,60}$"          # a file pattern like *.pdf; never a path


# ------------------------------------------------------------------ triggers
class ManualTrigger(BaseModel):
    type: Literal["manual"] = "manual"


class ScheduleTrigger(BaseModel):
    type: Literal["schedule"]
    time: str = Field(..., pattern=r"^([01]\d|2[0-3]):[0-5]\d$")
    days: list[int] = Field(default_factory=lambda: list(range(7)), min_length=1, max_length=7)   # 0 = Monday

    @field_validator("days")
    @classmethod
    def _days(cls, v):
        if any(d < 0 or d > 6 for d in v):
            raise ValueError("Days must be 0 (Monday) to 6 (Sunday).")
        return sorted(set(v))


class NewFileTrigger(BaseModel):
    type: Literal["new_file"]
    folder_id: str = Field(..., min_length=1, max_length=40)
    pattern: str = Field("*", pattern=PATTERN_RE)


Trigger = Annotated[Union[ManualTrigger, ScheduleTrigger, NewFileTrigger], Field(discriminator="type")]


# ------------------------------------------------------------------ steps
class Check(BaseModel):
    type: Literal["not_empty", "contains_any", "contains_all", "not_contains", "max_length", "min_length"]
    value: str | int | None = None


class _Base(BaseModel):
    label: str = Field(..., min_length=1, max_length=200)


class AIStep(_Base):
    type: Literal["ai"]
    prompt: str = Field(..., min_length=1, max_length=MAX_PROMPT)
    system: str | None = Field(None, max_length=8_000)
    model: str | None = Field(None, max_length=200)
    temperature: float | None = Field(None, ge=0, le=2)
    save_as: str = Field("result", pattern=NAME_RE)


class CheckStep(_Base):
    type: Literal["check"]
    target: str = Field("result", pattern=NAME_RE)
    checks: list[Check] = Field(..., min_length=1, max_length=10)


class AskStep(_Base):
    type: Literal["ask"]
    question: str = Field(..., min_length=1, max_length=1_000)
    show: str | None = Field(None, pattern=NAME_RE)


class NoteStep(_Base):
    type: Literal["note"]
    text: str = Field(..., min_length=1, max_length=1_000)


class ListFilesStep(_Base):
    type: Literal["list_files"]
    folder_id: str = Field(..., min_length=1, max_length=40)
    pattern: str = Field("*", pattern=PATTERN_RE)
    save_as: str = Field("files", pattern=NAME_RE)


class ReadFilesStep(_Base):
    type: Literal["read_files"]
    folder_id: str = Field(..., min_length=1, max_length=40)
    pattern: str = Field("*", pattern=PATTERN_RE)
    max_files: int = Field(10, ge=1, le=20)
    save_as: str = Field("file_text", pattern=NAME_RE)


class SortFilesStep(_Base):
    type: Literal["sort_files"]
    folder_id: str = Field(..., min_length=1, max_length=40)
    pattern: str = Field("*", pattern=PATTERN_RE)
    method: Literal["by_type", "by_ai"] = "by_type"
    categories: list[str] = Field(default_factory=list, max_length=12)
    instructions: str | None = Field(None, max_length=1_000)
    model: str | None = Field(None, max_length=200)
    confirm: bool = True
    save_as: str = Field("sorted", pattern=NAME_RE)

    @model_validator(mode="after")
    def _cats(self):
        bad = [c for c in self.categories if not safe_folder_name(c)]
        if bad:
            raise ValueError(f"These aren't safe folder names: {', '.join(bad)}")
        if self.method == "by_ai" and len(self.categories) < 2:
            raise ValueError("When the AI decides, give it at least two folders to choose from.")
        return self


class WriteFileStep(_Base):
    type: Literal["write_file"]
    folder_id: str = Field(..., min_length=1, max_length=40)
    filename: str = Field(..., min_length=1, max_length=120)
    content: str = Field(..., min_length=1, max_length=MAX_PROMPT)


URL_RE = r"^https?://[^\s{}<>\"]{3,500}$"         # a fixed web address; never built from templates


class WebReadStep(_Base):
    type: Literal["web_read"]
    url: str = Field(..., pattern=URL_RE)
    selector: str | None = Field(None, max_length=200)
    save_as: str = Field("page_text", pattern=NAME_RE)


class WebChangesStep(_Base):
    type: Literal["web_changes"]
    url: str = Field(..., pattern=URL_RE)
    selector: str | None = Field(None, max_length=200)
    save_as: str = Field("changes", pattern=NAME_RE)


class FormField(BaseModel):
    label: str | None = Field(None, max_length=120)
    selector: str | None = Field(None, max_length=200)
    value: str = Field(..., max_length=2_000)

    @model_validator(mode="after")
    def _target(self):
        if not (self.label or self.selector):
            raise ValueError("Each form field needs the field's label (the text next to it on the page).")
        return self


class WebFillStep(_Base):
    type: Literal["web_fill"]
    url: str = Field(..., pattern=URL_RE)
    fields: list[FormField] = Field(..., min_length=1, max_length=20)
    submit: str = Field(..., min_length=1, max_length=120)
    save_as: str = Field("form_result", pattern=NAME_RE)


Step = Annotated[Union[AIStep, CheckStep, AskStep, NoteStep, ListFilesStep, ReadFilesStep, SortFilesStep, WriteFileStep,
                       WebReadStep, WebChangesStep, WebFillStep], Field(discriminator="type")]
STEP_LEVEL = {"list_files": "read", "read_files": "read", "sort_files": "organise", "write_file": "organise"}
SITE_STEP_LEVEL = {"web_read": "read", "web_changes": "read", "web_fill": "fill"}


def _uses(step) -> set[str]:
    if isinstance(step, AIStep):
        return set(TEMPLATE_RE.findall(step.prompt)) | set(TEMPLATE_RE.findall(step.system or ""))
    if isinstance(step, CheckStep):
        return {step.target}
    if isinstance(step, AskStep):
        return {step.show} if step.show else set()
    if isinstance(step, WriteFileStep):
        return set(TEMPLATE_RE.findall(step.filename)) | set(TEMPLATE_RE.findall(step.content))
    if isinstance(step, WebFillStep):
        return {n for f in step.fields for n in TEMPLATE_RE.findall(f.value)}
    return set()


class Recipe(BaseModel):
    trigger: Trigger = ManualTrigger()
    steps: list[Step] = Field(..., min_length=1, max_length=20)

    @model_validator(mode="after")
    def _names_are_defined(self):
        known = set(BUILTINS)
        for i, s in enumerate(self.steps, start=1):
            missing = _uses(s) - known
            if missing:
                raise ValueError(f"Step {i} uses an answer that no earlier step creates ({', '.join(sorted(missing))}). "
                                 f"Move it below the step that produces that answer.")
            if getattr(s, "save_as", None):
                known.add(s.save_as)
        return self


class AutomationIn(BaseModel):
    name: str = Field(..., min_length=1, max_length=120)
    description: str | None = Field(None, max_length=1_000)
    status: Literal["draft", "active"] = "active"
    recipe: Recipe


# ------------------------------------------------------------------ errors
class NotFound(Exception):
    pass


class InvalidState(Exception):
    pass


class InvalidRecipe(Exception):
    pass


# ------------------------------------------------------------------ access
def access_needed(recipe: dict) -> list[dict]:
    """Which folders a recipe touches, the level it needs, and whether that is currently granted."""
    needs: dict[str, str] = {}
    trig = recipe.get("trigger") or {}
    if trig.get("type") == "new_file":
        needs[trig["folder_id"]] = "read"
    for s in recipe["steps"]:
        lvl = STEP_LEVEL.get(s["type"])
        if lvl and permissions.LEVELS[lvl] > permissions.LEVELS.get(needs.get(s["folder_id"], ""), 0):
            needs[s["folder_id"]] = lvl
    out = []
    for fid, lvl in needs.items():
        try:
            f = permissions.get_folder(fid)
            out.append({"folder_id": fid, "label": f["label"], "path": f["path"], "needs": lvl, "granted": f["level"],
                        "ok": permissions.LEVELS[f["level"]] >= permissions.LEVELS[lvl]})
        except permissions.PermissionDenied:
            out.append({"folder_id": fid, "label": None, "path": None, "needs": lvl, "granted": None, "ok": False})
    return out


def sites_needed(recipe: dict) -> list[dict]:
    """Which websites a recipe visits, the level it needs there, and whether that is currently allowed."""
    out = []
    for s in recipe["steps"]:
        need = SITE_STEP_LEVEL.get(s["type"])
        if not need:
            continue
        site = permissions.site_for_url(s["url"])
        host = urlparse(s["url"]).hostname or s["url"]
        ok = bool(site) and permissions.SITE_LEVELS[site["level"]] >= permissions.SITE_LEVELS[need]
        existing = next((x for x in out if x["host"] == host), None)
        if existing:
            if permissions.SITE_LEVELS[need] > permissions.SITE_LEVELS[existing["needs"]]:
                existing.update(needs=need, ok=ok)
            continue
        out.append({"host": host, "needs": need, "granted": site["level"] if site else None, "ok": ok})
    return out


def validate_access(recipe: dict) -> None:
    for s in sites_needed(recipe):
        if s["granted"] is None:
            raise InvalidRecipe(f"{s['host']} isn't on lunitiAI's list of allowed websites. Add it in Access & settings first.")
        if not s["ok"]:
            raise InvalidRecipe(f"lunitiAI may only read pages on {s['host']}. To fill in forms there, change it to "
                                f"“Read pages and fill in forms” in Access & settings.")
    for a in access_needed(recipe):
        if a["granted"] is None:
            raise InvalidRecipe("This automation uses a folder lunitiAI doesn't have access to. "
                                "Add it in Access & settings, then choose it again.")
        if not a["ok"]:
            raise InvalidRecipe(f"“{a['label']}” is set to Look only, but this automation needs to organise files in it. "
                                f"Change it to Look and organise in Access & settings.")


# ------------------------------------------------------------------ storage
def _automation_out(conn, a: dict) -> dict:
    a["recipe"] = json.loads(a["recipe"])
    s = db.row(conn.execute(
        "SELECT COUNT(*) runs, SUM(status='completed') completed, SUM(status='failed') failed,"
        " SUM(status='waiting_for_you') waiting, SUM(status='declined') declined, SUM(status='running') running,"
        " MAX(created_at) last_run_at FROM runs WHERE automation_id=?", (a["id"],)).fetchone())
    a["stats"] = {k: (v or 0) if k != "last_run_at" else v for k, v in s.items()}
    last = conn.execute("SELECT status FROM runs WHERE automation_id=? ORDER BY created_at DESC LIMIT 1", (a["id"],)).fetchone()
    a["last_run_status"] = last["status"] if last else None
    a["access"] = access_needed(a["recipe"])
    a["sites"] = sites_needed(a["recipe"])
    return a


def list_automations() -> list[dict]:
    with db.connect() as conn:
        return [_automation_out(conn, a) for a in db.rows(conn.execute("SELECT * FROM automations ORDER BY created_at DESC"))]


def get_automation(automation_id: str, *, with_runs: bool = True) -> dict:
    with db.connect() as conn:
        a = db.row(conn.execute("SELECT * FROM automations WHERE id=?", (automation_id,)).fetchone())
        if not a:
            raise NotFound("Automation not found")
        a = _automation_out(conn, a)
        if with_runs:
            a["runs"] = db.rows(conn.execute(
                "SELECT id, status, input, summary, trigger, created_at, completed_at FROM runs WHERE automation_id=?"
                " ORDER BY created_at DESC LIMIT 50", (automation_id,)))
    return a


def create_automation(body: AutomationIn) -> dict:
    recipe = json.loads(body.recipe.model_dump_json())
    validate_access(recipe)
    ts, aid = db.now(), db.new_id("auto")
    with db.connect() as conn:
        conn.execute("INSERT INTO automations(id, name, description, status, recipe, created_at, updated_at, last_triggered_at)"
                     " VALUES (?,?,?,?,?,?,?,?)",
                     (aid, body.name.strip(), body.description, body.status, json.dumps(recipe), ts, ts, ts))
    return get_automation(aid)


def update_automation(automation_id: str, body: AutomationIn) -> dict:
    recipe = json.loads(body.recipe.model_dump_json())
    validate_access(recipe)
    ts = db.now()
    with db.connect() as conn:
        # last_triggered_at = now: changing a schedule never makes it fire for a time that already passed
        cur = conn.execute("UPDATE automations SET name=?, description=?, status=?, recipe=?, updated_at=?, last_triggered_at=?"
                           " WHERE id=?", (body.name.strip(), body.description, body.status, json.dumps(recipe), ts, ts, automation_id))
        if cur.rowcount == 0:
            raise NotFound("Automation not found")
    return get_automation(automation_id)


def delete_automation(automation_id: str) -> None:
    with db.connect() as conn:
        if conn.execute("SELECT 1 FROM automations WHERE id=?", (automation_id,)).fetchone() is None:
            raise NotFound("Automation not found")
        if conn.execute("SELECT 1 FROM runs WHERE automation_id=? AND status='running'", (automation_id,)).fetchone():
            raise InvalidState("This automation is running. Stop it first.")
        conn.execute("DELETE FROM automations WHERE id=?", (automation_id,))  # AI call records and change log are kept
