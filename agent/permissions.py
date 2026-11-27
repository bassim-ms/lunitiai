"""Folder permissions: the guard every file action goes through.

The person grants lunitiAI access to specific folders, at one of two levels:
  read      "Look only"           list and read files
  organise  "Look and organise"   also move files into subfolders and add new files (all undoable)
Nothing in Phase 1 can delete or overwrite a file, at any level.

The AI never decides what is allowed: every file path is resolved (following links and "..") and must sit
inside a granted folder with a high enough level, or the action is refused.
"""
import os
import re
from pathlib import Path
from urllib.parse import urlparse

from . import config, db

LEVELS = {"read": 1, "organise": 2}
LEVEL_LABEL = {"read": "Look only", "organise": "Look and organise"}


class PermissionDenied(Exception):
    pass


def blocked_roots() -> list[Path]:
    """Places lunitiAI must never be given access to (tests may replace this)."""
    home = Path.home()
    sysdrive = Path(os.environ.get("SystemDrive", "C:") + "\\")
    roots = [sysdrive / "Windows", sysdrive / "Program Files", sysdrive / "Program Files (x86)", sysdrive / "ProgramData",
             home / "AppData", home / ".ssh", config.ROOT, config.INSTALL_ROOT, config.data_dir()]
    return [r.resolve() for r in roots]


def _blocked_reason(p: Path) -> str | None:
    if p.parent == p:
        return "lunitiAI can't be given a whole drive. Choose a specific folder."
    if p == Path.home().resolve():
        return "lunitiAI can't be given your entire user folder. Choose a specific folder such as Downloads."
    for root in blocked_roots():
        if p == root or root in p.parents:
            return "That's a system or private folder. lunitiAI can't be given access to it."
    return None


def _row_out(r: dict) -> dict:
    r["level_label"] = LEVEL_LABEL.get(r["level"], r["level"])
    r["exists"] = Path(r["path"]).is_dir()
    return r


def list_folders() -> list[dict]:
    with db.connect() as conn:
        return [_row_out(r) for r in db.rows(conn.execute("SELECT * FROM folders ORDER BY label"))]


def get_folder(folder_id: str) -> dict:
    with db.connect() as conn:
        r = db.row(conn.execute("SELECT * FROM folders WHERE id=?", (folder_id,)).fetchone())
    if not r:
        raise PermissionDenied("lunitiAI doesn't have access to that folder (it may have been removed in Access & settings).")
    return _row_out(r)


def grant(path_str: str, level: str, label: str | None = None) -> dict:
    if level not in LEVELS:
        raise PermissionDenied("Unknown access level.")
    raw = Path(os.path.expandvars(os.path.expanduser(path_str.strip().strip('"'))))
    if not raw.is_absolute():
        raise PermissionDenied("Please give the full folder path, e.g. C:\\Users\\you\\Downloads.")
    p = raw.resolve()
    if not p.is_dir():
        raise PermissionDenied("That folder doesn't exist on this computer.")
    reason = _blocked_reason(p)
    if reason:
        raise PermissionDenied(reason)
    with db.connect() as conn:
        existing = db.row(conn.execute("SELECT * FROM folders WHERE path=?", (str(p),)).fetchone())
        if existing:
            conn.execute("UPDATE folders SET level=?, label=? WHERE id=?", (level, label or existing["label"], existing["id"]))
            fid = existing["id"]
        else:
            fid = db.new_id("fold")
            conn.execute("INSERT INTO folders(id, path, label, level, created_at) VALUES (?,?,?,?,?)",
                         (fid, str(p), (label or p.name or str(p))[:80], level, db.now()))
    return get_folder(fid)


def revoke(folder_id: str) -> None:
    with db.connect() as conn:
        if conn.execute("DELETE FROM folders WHERE id=?", (folder_id,)).rowcount == 0:
            raise PermissionDenied("That folder wasn't in the list.")


def suggestions() -> list[dict]:
    """Common folders the person might want to grant, if they exist and aren't granted yet."""
    home = Path.home()
    granted = {f["path"] for f in list_folders()}
    out = []
    for name in ("Downloads", "Documents", "Desktop", "Pictures"):
        for base in (home, home / "OneDrive"):
            p = (base / name)
            if p.is_dir() and str(p.resolve()) not in granted and not _blocked_reason(p.resolve()):
                out.append({"label": name if base == home else f"{name} (OneDrive)", "path": str(p.resolve())})
    return out


# ------------------------------------------------------------------ websites
SITE_LEVELS = {"read": 1, "fill": 2}
SITE_LEVEL_LABEL = {"read": "Read pages", "fill": "Read pages and fill in forms"}
HOST_RE = re.compile(r"^(?=.{1,253}$)([a-z0-9]([a-z0-9-]{0,61}[a-z0-9])?\.)*[a-z0-9]([a-z0-9-]{0,61}[a-z0-9])?$")


def normalise_host(text: str) -> str:
    """Accept 'example.com', 'www.example.com' or a full address; return the site name (without 'www.')."""
    t = text.strip().lower()
    if "://" in t:
        parsed = urlparse(t)
        if parsed.scheme not in ("http", "https"):
            raise PermissionDenied("Only normal web addresses (http or https) can be added.")
        t = parsed.hostname or ""
    t = t.split("/")[0].split(":")[0].strip(".")
    if t.startswith("www."):
        t = t[4:]
    if not t or "*" in t or not HOST_RE.match(t):
        raise PermissionDenied("That doesn't look like a website address. Try something like example.com.")
    return t


def _site_out(r: dict) -> dict:
    r["level_label"] = SITE_LEVEL_LABEL.get(r["level"], r["level"])
    return r


def list_sites() -> list[dict]:
    with db.connect() as conn:
        return [_site_out(r) for r in db.rows(conn.execute("SELECT * FROM sites ORDER BY host"))]


def grant_site(text: str, level: str, label: str | None = None) -> dict:
    if level not in SITE_LEVELS:
        raise PermissionDenied("Unknown access level.")
    host = normalise_host(text)
    with db.connect() as conn:
        existing = db.row(conn.execute("SELECT * FROM sites WHERE host=?", (host,)).fetchone())
        if existing:
            conn.execute("UPDATE sites SET level=?, label=? WHERE id=?", (level, label or existing["label"], existing["id"]))
            sid = existing["id"]
        else:
            sid = db.new_id("site")
            conn.execute("INSERT INTO sites(id, host, label, level, created_at) VALUES (?,?,?,?,?)",
                         (sid, host, (label or host)[:80], level, db.now()))
        return _site_out(db.row(conn.execute("SELECT * FROM sites WHERE id=?", (sid,)).fetchone()))


def revoke_site(site_id: str) -> None:
    with db.connect() as conn:
        if conn.execute("DELETE FROM sites WHERE id=?", (site_id,)).rowcount == 0:
            raise PermissionDenied("That website wasn't in the list.")


def site_for_url(url: str) -> dict | None:
    parsed = urlparse(url)
    if parsed.scheme not in ("http", "https") or not parsed.hostname:
        return None
    host = parsed.hostname.lower()
    for s in list_sites():
        if host == s["host"] or host.endswith("." + s["host"]) or host == "www." + s["host"]:
            return s
    return None


def check_url(url: str, need: str) -> dict:
    """The site a URL belongs to, if lunitiAI may use it at level `need`; otherwise refuse."""
    if urlparse(url).scheme not in ("http", "https"):
        raise PermissionDenied("lunitiAI only opens normal web addresses (http or https).")
    site = site_for_url(url)
    if not site:
        host = urlparse(url).hostname or url
        raise PermissionDenied(f"{host} isn't on lunitiAI's list of allowed websites.")
    if SITE_LEVELS[site["level"]] < SITE_LEVELS[need]:
        raise PermissionDenied(f"lunitiAI may only read pages on {site['host']}, not fill in forms there.")
    return site


# ------------------------------------------------------------------ folder path guard
def resolve(folder_id: str, relative: str | os.PathLike | None, need: str) -> tuple[dict, Path]:
    """Return (folder, absolute path) if `relative` is inside the granted folder at level `need`, else refuse."""
    folder = get_folder(folder_id)
    if LEVELS[folder["level"]] < LEVELS[need]:
        raise PermissionDenied(f"lunitiAI may only look at “{folder['label']}”, not change anything in it.")
    base = Path(folder["path"]).resolve()
    if not base.is_dir():
        raise PermissionDenied(f"The folder “{folder['label']}” no longer exists.")
    target = (base / relative).resolve() if relative not in (None, "") else base
    if target != base and base not in target.parents:
        raise PermissionDenied(f"That would go outside “{folder['label']}”, so lunitiAI refused.")
    return folder, target
