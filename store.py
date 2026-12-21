"""Safe keeping: the one way the Curator reads and writes your notes, logs and settings.

- A write goes to a temporary file first and is swapped in whole, so a crash, a full disk or a power cut leaves
  either the old version or the new one, never half of one.
- NOTES is held while a note is read, changed and written, so two changes at once can't undo each other.
  (Never take NOTES while holding the listening log's lock: always the other way round.)
- Reading copes with what other programs leave behind: other encodings, Windows line endings, a torn last line.
- backup() keeps dated copies of everything you've made, in backups/, and restore() brings notes back from one.
"""
import json
import os
import re
import shutil
import threading
import time
import zipfile
from datetime import datetime, timedelta
from functools import wraps
from pathlib import Path

NOTES = threading.RLock()


def locked(fn):
    @wraps(fn)
    def inner(*a, **kw):
        with NOTES:
            return fn(*a, **kw)
    return inner


def write_bytes(path, data):
    path = Path(path)
    tmp = path.with_name(f".{path.name[:80]}.{os.getpid()}-{threading.get_ident()}.tmp")
    try:
        with open(tmp, "wb") as f:
            f.write(data)
            f.flush()
            os.fsync(f.fileno())
        for wait in (.05, .1, .2, .4, .8, 1.2, 0):       # Obsidian or a virus scanner may have it open for a moment
            try:
                os.replace(tmp, path)
                return
            except PermissionError:
                if not wait:
                    raise
                time.sleep(wait)
    finally:
        try:
            tmp.unlink()
        except OSError:
            pass


def write(path, text):
    """A note or any other text file, whole or not at all. Line endings are always plain \\n."""
    write_bytes(path, re.sub(r"\r*\n", "\n", text).replace("\r", "").encode("utf-8"))


def remove(path):
    for wait in (.05, .1, .2, .4, .8, 0):
        try:
            Path(path).unlink()
            return True
        except FileNotFoundError:
            return True
        except PermissionError:
            if not wait:
                raise
            time.sleep(wait)


def decode(raw):
    try:
        text = raw.decode("utf-8-sig")
    except UnicodeDecodeError:                           # saved by an older editor: Windows' own encoding
        text = raw.decode("cp1252", errors="replace")
    return re.sub(r"\r+\n", "\n", text).replace("\r", "\n")


def read(path):
    return decode(Path(path).read_bytes())


def notes(folder):
    """The Markdown files directly in a folder, in name order."""
    folder = Path(folder)
    return [p for p in sorted(folder.glob("*.md")) if p.is_file()] if folder.is_dir() else []


# ---------------- JSON: settings, profiles and the like
def write_json(path, obj, indent=1, keep=True):
    """keep: also hold on to the last good version beside it, as name.bak."""
    path = Path(path)
    if keep:
        try:
            old = path.read_bytes()
            json.loads(old.decode("utf-8-sig"))
            write_bytes(path.with_name(path.name + ".bak"), old)
        except (OSError, ValueError):
            pass
    write_bytes(path, json.dumps(obj, indent=indent, ensure_ascii=False).encode("utf-8"))


def read_json(path, default):
    path = Path(path)
    if not path.is_file():
        return default
    try:
        return json.loads(path.read_bytes().decode("utf-8-sig"))
    except (OSError, ValueError):
        pass
    bak = path.with_name(path.name + ".bak")
    try:
        good = json.loads(bak.read_bytes().decode("utf-8-sig"))
        print(f"{path.name} was damaged: using the last good copy.")
        return good
    except (OSError, ValueError):
        pass
    try:                                                 # no good copy: set the damaged one aside, never over it
        shutil.copy2(path, path.with_name(f"{path.name}.damaged-{datetime.now():%Y%m%d-%H%M%S}"))
        path.unlink()
    except OSError:
        pass
    return default


# ---------------- logs: one JSON object to a line
def read_rows(path):
    """Every good line of a log. A line that can't be read is skipped, not the whole file. A file that exists
    but can't be opened raises, so that nobody mistakes it for an empty one."""
    path = Path(path)
    if not path.is_file():
        return []
    out = []
    for line in decode(path.read_bytes()).split("\n"):
        line = line.strip().strip("\x00")
        if line.startswith("{"):
            try:
                r = json.loads(line)
            except ValueError:
                continue
            if isinstance(r, dict):
                out.append(r)
    return out


def append_rows(path, rows):
    """Add lines to a log, starting a fresh line first if the last one was cut off."""
    data = "".join(json.dumps(r, ensure_ascii=False) + "\n" for r in rows).encode("utf-8")
    with open(path, "ab+") as f:
        f.seek(0, 2)
        if f.tell():
            f.seek(-1, 2)
            if f.read(1) != b"\n":
                data = b"\n" + data
        f.write(data)
        f.flush()


def write_rows(path, rows):
    write_bytes(path, "".join(json.dumps(r, ensure_ascii=False) + "\n" for r in rows).encode("utf-8"))


# ---------------- backups
STAMP = "%Y-%m-%d_%H%M%S"
FILES = ("profiles.json", "settings.json", "picks.jsonl", "tuning.json", "art-picks.json", "gains.json")
_backup = threading.Lock()


def _taken(p):
    try:
        return datetime.strptime(p.stem[:17], STAMP)
    except ValueError:
        return None


def backups(data_dir):
    folder = Path(data_dir) / "backups"
    out = [(t, p) for p in folder.glob("*.zip") if (t := _taken(p))] if folder.is_dir() else []
    return sorted(out, key=lambda x: x[0], reverse=True)


def backup(data_dir, profiles, why="daily", older_than=0):
    """Everything you've made, in one small zip: each profile's notes and listening log, and the settings.
    older_than: skip it if there's already one from the last so many seconds."""
    data_dir = Path(data_dir)
    with _backup:
        have = backups(data_dir)
        if have and (datetime.now() - have[0][0]).total_seconds() < older_than:
            return None
        folder = data_dir / "backups"
        folder.mkdir(parents=True, exist_ok=True)
        dest = folder / f"{datetime.now():{STAMP}} {re.sub(r'[^a-z ]', '', why)}.zip"
        tmp = dest.with_suffix(".part")
        n = 0
        try:
            with NOTES, zipfile.ZipFile(tmp, "w", zipfile.ZIP_DEFLATED) as z:
                for pid, p in profiles.items():
                    base = Path(p["signals"])
                    for f in sorted(base.rglob("*.md")) if base.is_dir() else []:
                        try:
                            z.writestr(f"notes/{pid}/{f.relative_to(base).as_posix()}", f.read_bytes())
                            n += 1
                        except OSError:
                            pass
                    try:
                        z.writestr(f"listening/{pid}.jsonl", Path(p["listens"]).read_bytes())
                    except OSError:
                        pass
                for name in FILES:
                    try:
                        z.writestr(f"app/{name}", (data_dir / name).read_bytes())
                    except OSError:
                        pass
            if not n:                                    # nothing there to keep: don't let it push out a good one
                return None
            os.replace(tmp, dest)
        finally:
            try:
                tmp.unlink()
            except OSError:
                pass
        _thin(data_dir)
        return dest


def _thin(data_dir):
    """Keep the newest 10, the last one of each of the past 14 days, and one a week for 8 weeks before that."""
    now, keep, days, weeks = datetime.now(), set(), set(), set()
    for i, (t, p) in enumerate(backups(data_dir)):
        day, week = t.date(), t.strftime("%G-%V")
        if i < 10:
            keep.add(p)
        if now - t < timedelta(days=14) and day not in days:
            keep.add(p)
        elif now - t < timedelta(days=70) and week not in weeks and day not in days:
            keep.add(p)
        days.add(day)
        weeks.add(week)
    for _, p in backups(data_dir):
        if p not in keep:
            try:
                p.unlink()
            except OSError:
                pass


def look_in(data_dir, name, pid):
    """{note path: text} and the listening rows of one profile in one backup."""
    p = next((p for _, p in backups(data_dir) if p.name == name), None)
    if not p:
        raise ValueError("That backup isn't there any more.")
    out, rows = {}, []
    with zipfile.ZipFile(p) as z:
        for n in z.namelist():
            if n.startswith(f"notes/{pid}/") and n.endswith(".md"):
                rel = n[len(f"notes/{pid}/"):]
                if all(x not in ("", ".", "..") for x in rel.split("/")) and ":" not in rel and "\\" not in rel:
                    out[rel] = decode(z.read(n))
        try:
            for line in decode(z.read(f"listening/{pid}.jsonl")).split("\n"):
                try:
                    r = json.loads(line)
                    if isinstance(r, dict):
                        rows.append(r)
                except ValueError:
                    pass
        except KeyError:
            pass
    return out, rows
