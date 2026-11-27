"""File tools. Every path goes through permissions.resolve(); every change is recorded so it can be undone.

Rules that hold for every tool:
  * only files directly inside a granted folder (subfolders are where sorted files go, they are not scanned)
  * hidden/system files, half-downloaded files and files changed in the last minute are left alone
  * nothing is ever deleted or overwritten; name clashes get " (2)", " (3)"...
"""
import fnmatch
import os
import re
import stat
from datetime import datetime
from pathlib import Path

from . import db
from .permissions import PermissionDenied, list_folders, resolve

SETTLE_SECONDS = 60          # a file changed this recently may still be downloading (tests set 0)
SKIP_SUFFIXES = {".crdownload", ".part", ".tmp", ".download", ".partial", ".opdownload"}
SKIP_NAMES = {"desktop.ini", "thumbs.db", ".ds_store"}
TEXT_SUFFIXES = {".txt", ".md", ".csv", ".json", ".log", ".xml", ".html", ".htm", ".yaml", ".yml", ".ini", ".tsv"}
MAX_CHARS_PER_FILE = 8_000
MAX_CHARS_TOTAL = 18_000

TYPE_GROUPS: dict[str, set[str]] = {
    "Images": {".jpg", ".jpeg", ".png", ".gif", ".webp", ".heic", ".bmp", ".svg", ".tif", ".tiff"},
    "PDFs": {".pdf"},
    "Documents": {".doc", ".docx", ".odt", ".rtf", ".txt", ".md", ".pages"},
    "Spreadsheets": {".xls", ".xlsx", ".csv", ".ods", ".numbers"},
    "Presentations": {".ppt", ".pptx", ".odp", ".key"},
    "Archives": {".zip", ".rar", ".7z", ".tar", ".gz", ".bz2"},
    "Installers": {".exe", ".msi", ".msix", ".appx", ".dmg", ".pkg"},
    "Audio": {".mp3", ".wav", ".m4a", ".flac", ".aac", ".ogg"},
    "Video": {".mp4", ".mov", ".avi", ".mkv", ".webm", ".wmv"},
}
OTHER = "Other"
SAFE_FOLDER_NAME = re.compile(r"^[A-Za-z0-9][A-Za-z0-9 _\-&().,']{0,59}$")
RESERVED = {"con", "prn", "aux", "nul", *(f"com{i}" for i in range(1, 10)), *(f"lpt{i}" for i in range(1, 10))}


def safe_folder_name(name: str) -> bool:
    return bool(SAFE_FOLDER_NAME.match(name)) and name.strip().lower() not in RESERVED and not name.endswith((".", " "))


def _is_hidden(p: Path) -> bool:
    if p.name.startswith("."):
        return True
    attrs = getattr(p.stat(), "st_file_attributes", 0)
    return bool(attrs & (getattr(stat, "FILE_ATTRIBUTE_HIDDEN", 2) | getattr(stat, "FILE_ATTRIBUTE_SYSTEM", 4)))


def candidate_files(base: Path, pattern: str = "*") -> list[Path]:
    """Files directly inside `base` that lunitiAI may work on, oldest first."""
    now = datetime.now().timestamp()
    out = []
    for p in base.iterdir():
        try:
            if not p.is_file() or p.is_symlink():
                continue
            if p.name.lower() in SKIP_NAMES or p.suffix.lower() in SKIP_SUFFIXES or _is_hidden(p):
                continue
            if now - p.stat().st_mtime < SETTLE_SECONDS:
                continue
            if not fnmatch.fnmatch(p.name.lower(), (pattern or "*").lower()):
                continue
            out.append(p)
        except OSError:
            continue
    return sorted(out, key=lambda x: x.stat().st_mtime)


def _size(n: int) -> str:
    for unit in ("bytes", "KB", "MB", "GB"):
        if n < 1024 or unit == "GB":
            return f"{n:.0f} {unit}" if unit == "bytes" else f"{n:.1f} {unit}"
        n /= 1024
    return f"{n} bytes"


def describe(p: Path) -> str:
    s = p.stat()
    return f"{p.name} ({_size(s.st_size)}, modified {datetime.fromtimestamp(s.st_mtime):%Y-%m-%d})"


# ------------------------------------------------------------------ look
def list_files(folder_id: str, pattern: str = "*") -> tuple[str, list[str]]:
    folder, base = resolve(folder_id, None, "read")
    files = candidate_files(base, pattern)
    text = "\n".join(describe(p) for p in files) or "(no files)"
    return text, [p.name for p in files]


def _read_one(p: Path) -> str | None:
    suffix = p.suffix.lower()
    if suffix == ".pdf":
        from pypdf import PdfReader
        try:
            reader = PdfReader(str(p))
            if reader.is_encrypted:
                return None
            return "\n".join((page.extract_text() or "") for page in reader.pages[:30])
        except Exception:
            return None
    if suffix in TEXT_SUFFIXES:
        return p.read_text(encoding="utf-8", errors="replace")
    return None


def read_files(folder_id: str, pattern: str = "*", max_files: int = 10) -> tuple[str, list[str], list[str]]:
    """Read text from matching files. Returns (combined text, names read, names skipped with reason)."""
    folder, base = resolve(folder_id, None, "read")
    parts, read, skipped, total = [], [], [], 0
    for p in candidate_files(base, pattern)[-max_files:]:
        text = _read_one(p)
        if text is None:
            skipped.append(f"{p.name} (can't read this kind of file, or it's protected)")
            continue
        text = text.strip()[:MAX_CHARS_PER_FILE]
        if total + len(text) > MAX_CHARS_TOTAL:
            skipped.append(f"{p.name} (too much text in one go)")
            continue
        parts.append(f"=== {p.name} ===\n{text}")
        read.append(p.name)
        total += len(text)
    return "\n\n".join(parts) or "(nothing readable)", read, skipped


# ------------------------------------------------------------------ organise (undoable)
def group_for(name: str) -> str:
    ext = Path(name).suffix.lower()
    return next((g for g, exts in TYPE_GROUPS.items() if ext in exts), OTHER)


def plan_by_type(names: list[str]) -> list[dict]:
    return [{"name": n, "to": group_for(n)} for n in names]


def unique_dest(directory: Path, name: str) -> Path:
    dest = directory / name
    stem, suffix, i = Path(name).stem, Path(name).suffix, 2
    while dest.exists():
        dest = directory / f"{stem} ({i}){suffix}"
        i += 1
    return dest


def _record(run_id: str | None, action: str, src: Path | None, dst: Path) -> None:
    s = dst.stat()
    with db.connect() as conn:
        conn.execute("INSERT INTO changes(run_id, action, src, dst, size, mtime, created_at) VALUES (?,?,?,?,?,?,?)",
                     (run_id, action, str(src) if src else None, str(dst), s.st_size, s.st_mtime, db.now()))


def move_into_subfolder(folder_id: str, name: str, subfolder: str, run_id: str | None) -> Path | None:
    """Move one file (directly inside the granted folder) into a subfolder of it. Returns the new path,
    or None if the file is no longer there."""
    if not safe_folder_name(subfolder):
        raise PermissionDenied(f"“{subfolder}” isn't a safe folder name.")
    _, src = resolve(folder_id, name, "organise")
    _, target_dir = resolve(folder_id, subfolder, "organise")
    if src.parent != target_dir.parent or not src.is_file():
        return None
    target_dir.mkdir(exist_ok=True)
    dst = unique_dest(target_dir, src.name)
    os.rename(src, dst)                     # one atomic rename on the same drive: never half-moved
    _record(run_id, "move", src, dst)
    return dst


INVALID_FILENAME_CHARS = re.compile(r'[<>:"/\\|?*\x00-\x1f]')


def write_new_file(folder_id: str, filename: str, content: str, run_id: str | None) -> Path:
    """Create a new text file. Never overwrites: a clash gets a numbered name."""
    clean = INVALID_FILENAME_CHARS.sub("-", filename).strip().strip(".")[:120] or "lunitiAI note"
    if Path(clean).stem.lower() in RESERVED:
        clean = f"lunitiAI {clean}"
    if not Path(clean).suffix:
        clean += ".txt"
    _, base = resolve(folder_id, None, "organise")
    dst = unique_dest(base, clean)
    resolve(folder_id, dst.name, "organise")    # double-check the final name is still inside
    with open(dst, "x", encoding="utf-8") as f:
        f.write(content)
    _record(run_id, "create", None, dst)
    return dst


# ------------------------------------------------------------------ undo
def _organise_roots() -> list[Path]:
    return [Path(f["path"]).resolve() for f in list_folders() if f["level"] == "organise"]


def _inside_granted(p: Path) -> bool:
    p = p.resolve()
    return any(p == r or r in p.parents for r in _organise_roots())


def changes_for(run_id: str) -> list[dict]:
    with db.connect() as conn:
        return db.rows(conn.execute("SELECT * FROM changes WHERE run_id=? ORDER BY id", (run_id,)))


def undo_run(run_id: str) -> dict:
    """Reverse a run's changes, newest first. Only touches files lunitiAI moved or created, and only if
    nobody has changed them since."""
    undone, skipped = 0, []
    for c in reversed(changes_for(run_id)):
        if c["undone_at"]:
            continue
        dst = Path(c["dst"])
        note = None
        if not _inside_granted(dst):
            note = f"{dst.name}: lunitiAI no longer has access to that folder"
        elif not dst.exists():
            note = f"{dst.name}: it's no longer where lunitiAI put it"
        elif c["action"] == "move":
            src = Path(c["src"])
            if src.exists():
                note = f"{src.name}: another file now has its original name"
            elif not _inside_granted(src):
                note = f"{src.name}: lunitiAI no longer has access to its original folder"
            else:
                os.rename(dst, src)
        elif c["action"] == "create":
            s = dst.stat()
            if s.st_size != c["size"] or abs(s.st_mtime - (c["mtime"] or 0)) > 1:
                note = f"{dst.name}: it was edited after lunitiAI created it, so it was kept"
            else:
                dst.unlink()                # removing a file lunitiAI itself created, untouched since
        with db.connect() as conn:
            if note:
                skipped.append(note)
                conn.execute("UPDATE changes SET undo_note=? WHERE id=?", (note, c["id"]))
            else:
                undone += 1
                conn.execute("UPDATE changes SET undone_at=?, undo_note=NULL WHERE id=?", (db.now(), c["id"]))
    return {"undone": undone, "skipped": skipped}
