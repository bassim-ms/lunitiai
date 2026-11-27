"""Triggers that start automations on their own: schedules and new files in a granted folder.

Safety rules:
  * nothing starts while lunitiAI is paused ("Stop everything")
  * an automation never starts again while a previous run is still running or waiting for you
  * a schedule fires only within LATE_WINDOW of its time; runs missed while lunitiAI was closed are not caught up
  * folder watchers ignore files that were already there when watching began, files still downloading,
    and files lunitiAI created itself (so an automation can't trigger itself in a loop)
"""
import asyncio
import json
import logging
from datetime import datetime, timedelta, timezone

from . import db, files, permissions, runner

log = logging.getLogger("lunitiai.triggers")
TICK_SECONDS = 20
LATE_WINDOW = timedelta(minutes=60)
_seen: dict[str, set[str]] = {}


def reset() -> None:
    _seen.clear()


def _parse(ts: str | None) -> datetime | None:
    if not ts:
        return None
    return datetime.fromisoformat(ts.replace("Z", "+00:00"))


def schedule_due(trigger: dict, last_triggered_at: str | None, now: datetime) -> bool:
    if now.weekday() not in trigger.get("days", range(7)):
        return False
    h, m = map(int, trigger["time"].split(":"))
    slot = now.replace(hour=h, minute=m, second=0, microsecond=0)
    if not (slot <= now < slot + LATE_WINDOW):
        return False
    last = _parse(last_triggered_at)
    return last is None or last < slot


def _created_by_lunitiai() -> set[str]:
    with db.connect() as conn:
        return {r["dst"] for r in conn.execute("SELECT dst FROM changes WHERE action='create'")}


def _busy(automation_id: str) -> bool:
    with db.connect() as conn:
        return conn.execute("SELECT 1 FROM runs WHERE automation_id=? AND status IN ('running','waiting_for_you')",
                            (automation_id,)).fetchone() is not None


def _mark(automation_id: str, when: datetime) -> None:
    stamp = when.astimezone(timezone.utc).isoformat(timespec="milliseconds").replace("+00:00", "Z")
    with db.connect() as conn:
        conn.execute("UPDATE automations SET last_triggered_at=? WHERE id=?", (stamp, automation_id))


async def tick(now: datetime | None = None) -> list[str]:
    """Check every automation once. Returns the ids of runs started."""
    if runner.is_paused():
        return []
    now = now or datetime.now().astimezone()
    started = []
    with db.connect() as conn:
        autos = db.rows(conn.execute("SELECT id, name, recipe, last_triggered_at FROM automations WHERE status='active'"))
    active_watchers = set()
    for a in autos:
        trig = json.loads(a["recipe"]).get("trigger") or {"type": "manual"}
        try:
            if trig["type"] == "schedule":
                if schedule_due(trig, a["last_triggered_at"], now) and not _busy(a["id"]):
                    _mark(a["id"], now)
                    run = await runner.start_run(a["id"], f"Scheduled run, {now:%A %d %B, %H:%M}", trigger="schedule")
                    started.append(run["id"])
            elif trig["type"] == "new_file":
                active_watchers.add(a["id"])
                _, base = permissions.resolve(trig["folder_id"], None, "read")
                mine = _created_by_lunitiai()
                names = {p.name for p in files.candidate_files(base, trig.get("pattern") or "*") if str(p) not in mine}
                if a["id"] not in _seen:           # first look: remember what's there, don't react to it
                    _seen[a["id"]] = names
                    continue
                new = sorted(names - _seen[a["id"]])
                if new and not _busy(a["id"]):
                    _seen[a["id"]] = names
                    _mark(a["id"], now)
                    run = await runner.start_run(a["id"], "New file" + ("s" if len(new) > 1 else "") + ": " + ", ".join(new),
                                                 trigger="new_file")
                    started.append(run["id"])
                elif not new:
                    _seen[a["id"]] = names         # files that left the folder are forgotten
        except permissions.PermissionDenied as e:
            log.warning("trigger for %s skipped: %s", a["name"], e)
        except Exception:
            log.exception("trigger for %s failed", a["name"])
    for stale in set(_seen) - active_watchers:
        _seen.pop(stale, None)
    return started


async def loop() -> None:
    while True:
        try:
            await tick()
        except Exception:
            log.exception("trigger tick failed")
        await asyncio.sleep(TICK_SECONDS)
