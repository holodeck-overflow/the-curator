"""Nearby devices and Wi-Fi sync: your PC and phone keep the same playlists, hearts and listening, with no account.

How it works, in short:
- Off until you turn it on. Then the curator listens on the local network (port 8779) for other Curators, and
  says hello on port 8780 (a broadcast) so they can find it. The player page itself stays on this device only.
- Pairing, once: one device shows a 6-digit code, you type it on the other. The code never crosses the network;
  both sides prove they know it, and the pair then shares a secret that signs every request between them.
- Syncing: each paired device links one profile on each side, and the others too if "all profiles" is on. Playlists are notes, merged song by song against
  the version both last agreed on, so a heart on the phone and a new song on the PC both survive. Listening
  logs are combined. A few player settings follow whichever device changed them last. Songs can copy too.
- Sending: any nearby Curator can be offered a playlist or a whole profile; the other side has to accept it.
- Profile files: a whole profile packed into one compressed .curator file, for sending any other way.

Kept apart from server.py so it stays readable; server.py wires it in with a few hooks (see Sync.__init__).
"""
import base64
import hashlib
import hmac
import json
import os
import re
import secrets
import shutil
import socket
import threading
import time
import urllib.parse
import urllib.request
import zlib
from datetime import datetime, timedelta
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

import store

SYNC_PORT = int(os.environ.get("CURATOR_SYNC_PORT") or 8779)
FIND_PORT = 8780
HELLO = "curator-sync-1"
PIN_LIFE = 180                       # a pairing code works for three minutes
SKEW = 300                           # signed requests older than five minutes are refused
PROTO = 3                            # how playlists are compared; both devices must agree
MAX_LOST = 2                         # more playlists than this vanishing at once is treated as a loss, not a wish
AUTO_EVERY = 300                     # paired devices in sight sync every five minutes, and on changes
SKIP_NOTES = {"Taste model (learned).md"}   # each device learns its own taste
PREF_KEYS = ["curator-fx", "curator-leo", "curator-xfade", "curator-wander", "curator-even", "curator-endless",
             "curator-shuffle", "curator-repeat", "curator-grow-small", "curator-eq", "curator-gapless"]
BUNDLE = b"CURATORP1\n"              # profile files start with this
ROW_LINK = re.compile(r"^\|[^|]*\|\s*\[([^\]]+)\]\((https?://[^)]+)\)")
VID = re.compile(r"(?:v=|youtu\.be/)([\w-]{11})")
QUERY = re.compile(r"search_query=([^&)]+)")
_direct = urllib.request.build_opener(urllib.request.ProxyHandler({}))   # the local network never goes via a proxy


def _now():
    return time.time()


def _sha(b):
    """Same text, same hash, whatever the line endings: Windows writes CRLF, phones write LF."""
    b = b if isinstance(b, bytes) else b.encode("utf-8")
    return hashlib.sha1(b.replace(b"\r\n", b"\n")).hexdigest()


def my_ip():
    """This device's address on the local network (no packet is sent to find it)."""
    s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    try:
        s.connect(("10.255.255.255", 1))
        return s.getsockname()[0]
    except OSError:
        return "127.0.0.1"
    finally:
        s.close()


def default_name(android):
    if os.environ.get("CURATOR_DEVICE"):                 # an iPhone or iPad says its own
        return os.environ["CURATOR_DEVICE"][:40]
    if android:
        try:
            from java import jclass
            b = jclass("android.os.Build")
            return f"{b.MANUFACTURER.capitalize()} {b.MODEL}".strip()[:40] or "Phone"
        except Exception:
            return "Phone"
    return (socket.gethostname() or "PC")[:40]


def _multicast_lock(android):
    """Android drops broadcasts to apps unless they hold the Wi-Fi multicast lock."""
    if not android:
        return None
    try:
        from java import jclass
        ctx = jclass("com.chaquo.python.Python").getPlatform().getApplication()
        lock = ctx.getSystemService("wifi").createMulticastLock("curator-sync")
        lock.setReferenceCounted(False)
        lock.acquire()
        return lock
    except Exception:
        return None


# ---------------- merging two versions of a playlist note, song by song
def _row_key(line):
    m = ROW_LINK.match(line)
    if not m:
        return None
    v = VID.search(m.group(2))
    if v:
        return v.group(1)
    q = QUERY.search(m.group(2))
    return "q:" + urllib.parse.unquote_plus(q.group(1)).lower() if q else "l:" + m.group(1).lower()


def _split(text):
    lines = (text or "").split("\n")
    rows = {}
    for ln in lines:
        k = _row_key(ln)
        if k and k not in rows:
            rows[k] = ln
    rest = [ln for ln in lines if not _row_key(ln)]
    return lines, rows, rest


def _richness(row):
    cells = [c.strip() for c in row.strip().strip("|").split("|")]
    return sum(1 for c in cells[3:5] if c)          # the You and Feel columns


# ---------------- playlists are known by their uid, not their file name (names change when they're renumbered)
UID_RE = re.compile(r"^uid:[ \t]*([\w-]+)[ \t]*$", re.M)
NUMBERING = [("signal", re.compile(r"^signal:")), ("sigline", re.compile(r"^Signal \d{3},"))]
NAMED = re.compile(r"^(title:|#) .* \d{3}\s*$")     # the name counts as content (renames sync), its number doesn't
LINKNUM = re.compile(r"(\[\[[^\]|#]*?) \d{3}(?=[\]|#])")


def note_key(rel, text):
    m = UID_RE.search(text or "")
    return "uid:" + m.group(1) if m else "path:" + rel


def canon(text):
    """A note without the parts that only reflect its number (title, heading, signal:, links to numbered
    playlists): renumbering on one device must never look like a change to sync."""
    out, seen = [], set()
    for ln in (text or "").replace("\r", "").split("\n"):
        kind = next((k for k, rx in NUMBERING if rx.match(ln)), None)
        if kind and kind not in seen:
            seen.add(kind)
            out.append("\x00" + kind)
        elif NAMED.match(ln):
            out.append(re.sub(r" \d{3}\s*$", " ###", ln))
        else:
            out.append(LINKNUM.sub(r"\1 ###", ln))
    return "\n".join(out)


def restore(ctext, *sources):
    """Put the numbering lines back, taken from the first source note that has them."""
    lines, links, number = {}, {}, None
    for src in sources:
        src = (src or "").replace("\r", "")
        for ln in src.split("\n"):
            kind = next((k for k, rx in NUMBERING if rx.match(ln)), None)
            if kind and kind not in lines:
                lines[kind] = ln
            m = re.match(r"^title: .* (\d{3})\s*$", ln)
            if m and number is None:
                number = m.group(1)
        for m in re.finditer(r"\[\[([^\]|#]*?) (\d{3})(?=[\]|#])", src):
            links.setdefault(m.group(1), m.group(2))
    out = []
    for ln in ctext.split("\n"):
        if ln.startswith("\x00"):
            if ln[1:] in lines:
                out.append(lines[ln[1:]])
        elif re.match(r"^(title:|#) .* ###$", ln):
            out.append(ln[:-4] + (" " + number if number else ""))
        else:                                            # a link whose number nobody knows loses it, and is found by name
            out.append(re.sub(r"\[\[([^\]|#]*?) ###(?=[\]|#])",
                              lambda m: "[[" + m.group(1) + (" " + links[m.group(1)] if m.group(1) in links else ""), ln))
    return "\n".join(out)


def csha(text):
    return _sha(canon(text))


def where(rel):
    """Which folder of the profile a note sits in: "" for the playlists themselves, or Deleted, Radio..."""
    return rel.rsplit("/", 1)[0] if "/" in rel else ""


def lsha(rel, text):
    return where(rel) + "|" + csha(text)


def base_pack(rel, text):
    return where(rel) + "\x00" + text


def base_unpack(b):
    """(folder, text) of a stored common version."""
    if b is None:
        return None, None
    d, sep, t = b.partition("\x00")
    return (d, t) if sep else ("", b)


def derive_uid(text):
    """For notes made before playlists had a uid: the same playlist gets the same uid on every device."""
    t = (text or "").replace("\r", "")
    pick = lambda k: ((re.search(rf"^{k}:[ \t]*(.*?)\s*$", t, re.M) or [None, ""])[1] or "").strip('"')
    ids = sorted(VID.findall(t))
    return hashlib.sha1(f"{pick('created')[:10]}|{pick('source_id')}|{','.join(ids)}".encode()).hexdigest()[:12]


@store.locked
def ensure_uids(folder):
    """Give every playlist note a uid (written into it), deriving it for older notes."""
    folder, n = Path(folder), 0
    for p in folder.rglob("*.md") if folder.is_dir() else []:
        try:
            text = store.read(p)
        except OSError:
            continue
        if UID_RE.search(text) or not re.search(r"^type:\s*(signal|radio|deleted-signal)\s*$", text, re.M):
            continue
        new = re.sub(r"^(type:\s*(?:signal|radio|deleted-signal)\s*)$", lambda m: m.group(1) + "\nuid: " + derive_uid(text),
                     text, count=1, flags=re.M)
        store.write(p, new)
        n += 1
    return n


def uid_names(folder):
    """{uid: name the listening log uses} for every playlist in a profile folder (radio keeps its folder), and
    the notes as (log name, uid, title, where) for matching old log rows that have no uid yet."""
    folder, names, notes = Path(folder), {}, []
    for p in sorted(folder.rglob("*.md")) if folder.is_dir() else []:
        try:
            text = store.read(p)
        except OSError:
            continue
        m = UID_RE.search(text)
        if not m:
            continue
        rel = p.relative_to(folder).as_posix()
        place = where(rel)
        name = rel if place in ("Radio", "Deleted") else p.name   # a deleted one can share a live one's number
        t = re.search(r"^title:\s*(.+)$", text, re.M)
        title = (t.group(1).strip().strip('"') if t else p.stem)
        title = re.sub(r" \d{3}$", "", title)
        if place != "Deleted" or m.group(1) not in names:
            names[m.group(1)] = name
        notes.append((name, m.group(1), title, place))
    return names, notes


def uid_for_name(name, notes):
    """Which playlist an old log row meant, from the name it was logged under: that exact note if it still
    has the same name, else the one playlist with that title (live first, then deleted)."""
    if not name:
        return None
    title = re.sub(r" \d{3}$", "", Path(str(name)).stem)
    for same in (lambda n: n == name, lambda n: n.rsplit("/", 1)[-1] == name):   # deleted ones were logged bare
        exact = [u for n, u, t, w in sorted(notes, key=lambda x: x[3] != "") if same(n) and t == title]
        if exact:
            return exact[0]
    for want in ("", "Radio", "Deleted"):
        hits = {u for n, u, t, w in notes if t == title and w == want}
        if len(hits) == 1:
            return hits.pop()
    return None


def fix_listen_rows(rows, folder):
    """Give each listening row its playlist's uid (pl) and the playlist's current name. True if any changed."""
    names, notes = uid_names(folder)
    changed = False
    for r in rows:
        if not isinstance(r, dict):
            continue
        f = r.get("file")
        if not f or str(f).startswith("album:"):
            continue
        if not r.get("pl"):
            u = uid_for_name(f, notes)
            if u:
                r["pl"] = u
                changed = True
        cur = names.get(r.get("pl"))
        if cur and cur != f:
            r["file"] = cur
            changed = True
    return changed


@store.locked
def fold_duplicates(folder):
    """Several notes with one uid are copies of one playlist: merge them (keeping every heart and thumb, and the
    most plays) into the live copy, and remove the rest. Returns how many copies went."""
    folder, groups = Path(folder), {}
    for p in folder.rglob("*.md") if folder.is_dir() else []:
        try:
            text = store.read(p)
        except OSError:
            continue
        m = UID_RE.search(text)
        if m:
            groups.setdefault(m.group(1), []).append((p, text))
    gone = 0
    for uid, copies in groups.items():
        if len(copies) < 2:
            continue
        plays = lambda t: int((re.search(r"^plays:\s*(\d+)", t, re.M) or [0, 0])[1])
        live = [c for c in copies if c[0].parent == folder] or copies
        live.sort(key=lambda c: (-plays(c[1]), c[0].name))
        keep_path, keep_text = live[0]
        merged = canon(keep_text)
        for p, t in copies:
            if p != keep_path:
                merged = merge_note("", merged, canon(t))
        most = max(plays(t) for _, t in copies)
        merged = re.sub(r"^plays:\s*\d+", f"plays: {most}", merged, count=1, flags=re.M)
        new = restore(merged, keep_text)
        if new != keep_text:
            store.write(keep_path, new)
        for p, _ in copies:
            if p != keep_path:
                try:
                    store.remove(p)
                    gone += 1
                except OSError:
                    pass
    return gone


def _props(lines):
    """A note's properties as ordered blocks: {key: its line and any list lines under it}; and where they end."""
    if not lines or lines[0].strip() != "---":
        return {}, 0
    out, key = {}, None
    for i, ln in enumerate(lines[1:], 1):
        if ln.strip() == "---":
            return out, i + 1
        m = re.match(r"^(\x00?[\w-]+)(?::|$)", ln)
        if m:
            key = m.group(1)
            out.setdefault(key, [ln])
        elif key and ln.strip():
            out[key].append(ln)
    return {}, 0


def _merge_props(b, m, t, prefer_mine):
    out = {}
    for k in list(m) + [k for k in t if k not in m]:
        bv, mv, tv = b.get(k), m.get(k), t.get(k)
        if mv == tv or tv == bv:
            v = mv
        elif mv == bv:
            v = tv
        elif k in ("plays", "last_played", "validated") and mv and tv:       # both went up: the later one
            num = lambda x: (len(re.sub(r"\D", "", x[0])), re.sub(r"\D", "", x[0]))
            v = max(mv, tv, key=num)
        else:                                            # both changed it: a mark beats none, then the newer side
            said = lambda x: bool(x and x[0].partition(":")[2].strip().strip('"'))
            v = (mv if prefer_mine else tv) if said(mv) == said(tv) else (mv if said(mv) else tv)
        if v:
            out[k] = v
    return out


def _parts(lines):
    """The note under its properties: everything but song rows and your comments, and the comments."""
    rest, said, section = [], [], ""
    for ln in lines:
        if ln.startswith("## "):
            section = ln[3:].strip().lower()
        if section == "your notes" and ln.startswith("- "):
            said.append(ln)
        elif not _row_key(ln):
            rest.append(ln)
    return rest, said


def merge_note(base, mine, theirs, prefer_mine=True):
    """Three-way merge, piece by piece: each song row, each property and each comment comes from whichever side
    changed it since the last agreed version. Comments from both sides are all kept. Where both changed the same
    thing, the newer side wins."""
    (_, b_rows, _), (m_lines, m_rows, _), (t_lines, t_rows, _) = _split(base), _split(mine), _split(theirs)
    b_lines = (base or "").split("\n")
    (b_prop, b_at), (m_prop, m_at), (t_prop, t_at) = _props(b_lines), _props(m_lines), _props(t_lines)
    (b_rest, b_said), (m_rest, m_said), (t_rest, t_said) = _parts(b_lines[b_at:]), _parts(m_lines[m_at:]), _parts(t_lines[t_at:])
    squeeze = lambda ls: [x for x in ls if x.strip()]
    note = lambda ls: next((x for x in ls if x.startswith("**Your notes on the source:**")), None)
    drop = lambda ls: [x for x in squeeze(ls) if not x.startswith("**Your notes on the source:**") and x.strip() != "## Your notes"]
    if drop(m_rest) == drop(b_rest) and drop(t_rest) != drop(b_rest):
        frame = t_lines[t_at:]
    elif drop(t_rest) == drop(b_rest) or prefer_mine:
        frame = m_lines[m_at:]
    else:
        frame = t_lines[t_at:]
    # the order of the songs: from the side that moved them
    order = lambda rows: [k for k in rows if k in b_rows]
    lead = t_rows if order(m_rows) == [k for k in b_rows if k in m_rows] and order(t_rows) != [k for k in b_rows if k in t_rows] else \
        m_rows if order(t_rows) == [k for k in b_rows if k in t_rows] else (m_rows if prefer_mine else t_rows)
    merged = {}
    for k in list(lead) + [k for k in list(m_rows) + list(t_rows) if k not in lead]:
        if k in merged:
            continue
        b, m, t = b_rows.get(k), m_rows.get(k), t_rows.get(k)
        if m == t:
            v = m
        elif m == b:
            v = t
        elif t == b:
            v = m
        elif m and t and b is None and _richness(m) != _richness(t):
            v = m if _richness(m) > _richness(t) else t      # no common version: the row with your marks on it
        elif m and t:                                        # both changed it: cell by cell, so no mark is lost
            v = _merge_row(b, m, t, prefer_mine)
        else:
            v = m or t
        if v:
            merged[k] = v
    told = note(m_rest) if note(t_rest) == note(b_rest) else note(t_rest) if note(m_rest) == note(b_rest) else \
        (note(m_rest) if prefer_mine else note(t_rest))
    said = [x for x in m_said if x in t_said or x not in b_said]
    said += [x for x in t_said if x not in said and (x in m_said or x not in b_said)]
    said.sort(key=lambda x: x[2:12])
    out, rows_in, said_in, section = [], False, False, ""
    table_at = None
    for ln in frame:
        if ln.startswith("## "):
            section = ln[3:].strip().lower()
        if _row_key(ln):
            if not rows_in:
                out += list(merged.values())
                rows_in = True
            continue
        if section == "your notes" and ln.startswith("- "):
            if not said_in:
                out += said
                said_in = True
            continue
        if ln.startswith("**Your notes on the source:**") and told is not None:
            ln = told
        out.append(ln)
        if re.match(r"^\|[\s:|-]+\|\s*$", ln):
            table_at = len(out)
    if merged and not rows_in:
        at = table_at if table_at is not None else len(out)
        out[at:at] = list(merged.values())
    if said and not said_in:
        while out and not out[-1].strip():
            out.pop()
        if not any(x.strip().lower() == "## your notes" for x in out):
            out += ["", "## Your notes", ""]
        else:
            at = next(i for i, x in enumerate(out) if x.strip().lower() == "## your notes")
            out[at + 1:at + 1] = said
            said = []
        out += said + [""]
    props = _merge_props(b_prop, m_prop, t_prop, prefer_mine)
    head = ["---"] + [x for v in props.values() for x in v] + ["---"] if props else []
    return "\n".join(head + out)


def _merge_row(b, m, t, prefer_mine):
    cut = lambda r: re.split(r"(?<!\\)\|", r) if r else []
    B, M, T = cut(b), cut(m), cut(t)
    if len(M) != len(T) or len(M) < 6:
        return m if prefer_mine else t
    B = B if len(B) == len(M) else [""] * len(M)
    out = []
    for i, (x, y, z) in enumerate(zip(B, M, T)):
        x_, y_, z_ = x.strip(), y.strip(), z.strip()
        if y_ == z_ or z_ == x_:
            out.append(y)
        elif y_ == x_:
            out.append(z)
        else:
            out.append((y if prefer_mine else z) if bool(y_) == bool(z_) else (y if y_ else z))
    return "|".join(out)


# ---------------- profile files
def pack_profile(name, folder, listens_path, with_history):
    notes = {}
    folder = Path(folder)
    if folder.is_dir():
        for p in sorted(folder.rglob("*.md")):
            rel = p.relative_to(folder).as_posix()
            if p.name in SKIP_NOTES or rel.split("/")[0] == "Deleted":
                continue
            try:
                notes[rel] = store.read(p)
            except OSError:
                pass
    rows = []
    if with_history:
        try:
            rows = store.read_rows(listens_path)
        except OSError:
            rows = []
    data = {"name": name, "made": datetime.now().isoformat(timespec="seconds"), "notes": notes, "listens": rows}
    return BUNDLE + zlib.compress(json.dumps(data, ensure_ascii=False, separators=(",", ":")).encode("utf-8"), 9)


def unpack_profile(raw):
    if not raw.startswith(BUNDLE):
        raise ValueError("That isn't a Curator profile file.")
    try:
        data = json.loads(zlib.decompressobj().decompress(raw[len(BUNDLE):], 300_000_000).decode("utf-8"))
    except Exception:
        raise ValueError("That profile file is damaged or incomplete.")
    notes = {}
    for rel, text in (data.get("notes") or {}).items():
        rel = str(rel).replace("\\", "/")
        parts = rel.split("/")
        if not rel.endswith(".md") or any(p in ("", ".", "..") for p in parts) or ":" in rel:
            continue
        notes[rel] = str(text)
    if not notes:
        raise ValueError("There are no playlists in that profile file.")
    rows = [r for r in data.get("listens") or [] if isinstance(r, dict)]
    return {"name": str(data.get("name") or "Shared profile")[:40], "notes": notes, "listens": rows}


# ---------------- the sync service
class Sync:
    def __init__(self, data_dir, android, hooks, port=None):
        """hooks: profile_paths(pid) -> (folder, listens) or None; active() -> pid; profile_name(pid);
        listen_lock; local_files() -> {id: path}; library() -> Path; import_code(code) -> dict;
        import_profile(bundle_bytes) -> dict; changed() called after notes on this device change."""
        self.dir = Path(data_dir) / "sync"
        self.dir.mkdir(parents=True, exist_ok=True)
        self.android, self.h, self.port = android, hooks, port or SYNC_PORT
        self.path = self.dir / "sync.json"
        self.lock = threading.RLock()
        self.busy = threading.Lock()                 # one sync at a time, from either side
        self.busy_since = 0.0
        self.busy_by, self.busy_seen = "", 0.0       # who's running it, and when we last heard from them
        self.cfg = self._load()
        self.nearby = {}                             # id -> {name, addr, seen, paired}
        self.pin = None                              # {code, nonce, until, tries, profile}
        self.offers = []                             # waiting for this device's yes
        self.handoff = None                          # "carry on with this song here", from a paired device
        self.log = []
        self.version = 0                             # goes up when synced notes change here
        self.server = self.sock = self.mlock = None
        self.running = False
        self.progress = {}
        self.stage = None                            # what a sync is doing right now, for the page
        if self.cfg.get("enabled"):
            threading.Thread(target=self.start, daemon=True).start()

    # ----- settings, kept in sync/sync.json (with the pair secrets; nothing here leaves the device)
    def _load(self):
        c = store.read_json(self.path, {})
        c.setdefault("id", secrets.token_hex(8))
        c.setdefault("name", default_name(self.android))
        c.setdefault("enabled", False)
        c.setdefault("songs", False)
        c.setdefault("all", False)                   # offer paired devices every profile, not only the linked one
        c.setdefault("peers", {})
        c.setdefault("prefs", {"ts": 0, "data": {}})
        return c

    def _save(self):
        with self.lock:
            store.write_json(self.path, self.cfg)

    def step(self, peer_name, text, done=None, total=None, by="here"):
        self.stage = {"peer": peer_name, "text": text, "done": done, "total": total, "by": by,
                      "since": (self.stage or {}).get("since") or _now()}

    def note(self, msg):
        self.log = (self.log + [datetime.now().strftime("%H:%M ") + msg])[-30:]

    def status(self):
        now = _now()
        with self.lock:
            near = [{"id": k, "name": v["name"], "addr": v["addr"], "paired": k in self.cfg["peers"]}
                    for k, v in self.nearby.items() if now - v["seen"] < 40]
            peers = []
            for k, p in self.cfg["peers"].items():
                peers.append({"id": k, "name": p["name"], "here": any(n["id"] == k for n in near),
                              "last": p.get("last", ""), "result": p.get("result", ""), "ok": p.get("ok", True),
                              "addr": p.get("addr", ""),
                              "profile": self.h["profile_name"](p.get("profile")), "theirs": p.get("their_profile", ""),
                              "more": [n for n in (self.h["profile_name"](x) for x in (p.get("links") or {}).values()) if n]})
            return {"enabled": self.cfg["enabled"], "running": self.running, "id": self.cfg["id"], "name": self.cfg["name"],
                    "ip": my_ip() if self.running else "", "songs": self.cfg["songs"], "all": self.cfg["all"], "nearby": near, "peers": peers,
                    "pin": self.pin["code"] if self.pin and self.pin["until"] > now else "",
                    "pinLeft": int(self.pin["until"] - now) if self.pin and self.pin["until"] > now else 0,
                    "offers": [{k: o[k] for k in ("id", "from", "kind", "title", "size")} for o in self.offers],
                    "handoff": {k: v for k, v in self.handoff.items() if k != "got"} if self.handoff and now - self.handoff["got"] < 180 else None,
                    "busy": self.busy.locked(), "progress": dict(self.progress), "version": self.version,
                    "stage": dict(self.stage, secs=int(now - self.stage["since"])) if self.stage and self.busy.locked() else None,
                    "auto": AUTO_EVERY,
                    "prefs": self.cfg["prefs"], "log": self.log[-8:]}

    # ----- on and off
    def set_enabled(self, on):
        self.cfg["enabled"] = bool(on)
        self._save()
        if on:
            self.start()
        else:
            self.stop()

    def start(self):
        if self.running:
            return
        try:
            self.server = ThreadingHTTPServer(("0.0.0.0", self.port), self._handler())
            self.server.daemon_threads = True
        except OSError as e:
            self.note(f"Couldn't listen on the network: {e}")
            raise ValueError("Couldn't start Wi-Fi sync: another program is using its port (8779).")
        self.running = True
        threading.Thread(target=self.server.serve_forever, daemon=True).start()
        try:
            self.sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
            self.sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
            self.sock.setsockopt(socket.SOL_SOCKET, socket.SO_BROADCAST, 1)
            self.sock.bind(("", FIND_PORT))
            self.sock.settimeout(1.0)
        except OSError as e:
            self.note(f"Can't look for nearby devices ({e}); add one by its address instead.")
            self.sock = None
        self.mlock = _multicast_lock(self.android)
        try:
            if self._heal():
                self.h["changed"]()
        except Exception as e:
            self.note(f"Couldn't tidy duplicates: {e}")
        threading.Thread(target=self._listen_loop, daemon=True).start()
        threading.Thread(target=self._announce_loop, daemon=True).start()
        threading.Thread(target=self._auto_loop, daemon=True).start()
        self.note("Wi-Fi sync is on.")

    def stop(self):
        self.running = False
        for closer in (lambda: self.server.shutdown(), lambda: self.server.server_close(), lambda: self.sock.close(),
                       lambda: self.mlock.release()):
            try:
                closer()
            except Exception:
                pass
        self.server = self.sock = self.mlock = None
        self.nearby.clear()
        self.pin = None
        self.note("Wi-Fi sync is off.")

    # ----- finding each other
    def _hello(self):
        return json.dumps({"curator": HELLO, "id": self.cfg["id"], "name": self.cfg["name"], "port": self.port}).encode()

    def _announce_loop(self):
        while self.running:
            if self.sock:
                try:
                    self.sock.sendto(self._hello(), ("255.255.255.255", FIND_PORT))
                except OSError:
                    pass
            for p in list(self.cfg["peers"].values()):      # also knock directly on the last address we knew
                if p.get("addr"):
                    self._probe(p["addr"])
            for _ in range(10):
                if not self.running:
                    return
                time.sleep(1)

    def _probe(self, addr):
        try:
            d = self._get(addr, "/sync/hello", timeout=2)
            if d.get("curator") == HELLO and d.get("id") != self.cfg["id"]:
                self._seen(d["id"], d.get("name", "?"), addr)
                return d
        except Exception:
            return None

    def _seen(self, pid, name, addr):
        with self.lock:
            fresh = pid not in self.nearby or _now() - self.nearby[pid]["seen"] > 60
            self.nearby[pid] = {"name": str(name)[:40], "addr": addr, "seen": _now()}
            p = self.cfg["peers"].get(pid)
            if p and (p.get("addr") != addr or p.get("name") != name):
                p.update(addr=addr, name=str(name)[:40])
                self._save()
        if fresh and pid in self.cfg["peers"]:
            threading.Thread(target=self.sync_with, args=(pid, "they came into range"), daemon=True).start()

    def _listen_loop(self):
        replied = {}
        while self.running:
            if not self.sock:
                time.sleep(1)
                continue
            try:
                raw, (ip, _) = self.sock.recvfrom(2048)
                d = json.loads(raw)
            except (socket.timeout, OSError, ValueError):
                continue
            if d.get("curator") != HELLO or d.get("id") == self.cfg["id"]:
                continue
            self._seen(d["id"], d.get("name", "?"), f"{ip}:{int(d.get('port') or SYNC_PORT)}")
            if _now() - replied.get(d["id"], 0) > 8:            # answer directly: phones often miss broadcasts
                replied[d["id"]] = _now()
                try:
                    self.sock.sendto(self._hello(), (ip, FIND_PORT))
                except OSError:
                    pass

    def add_address(self, addr):
        addr = addr.strip()
        if not re.fullmatch(r"[\w.-]+(:\d+)?", addr):
            raise ValueError("Type the other device's address, like 192.168.1.20.")
        if ":" not in addr:
            addr += f":{self.port}"
        d = self._probe(addr)
        if not d:
            raise ValueError("No Curator answered at that address. Is Wi-Fi sync on there, on the same network?")
        return {"id": d["id"], "name": d.get("name")}

    # ----- talking to another device
    def _sign(self, secret, method, path, body):
        ts = str(int(_now()))
        msg = f"{method}\n{path}\n{ts}\n{hashlib.sha256(body).hexdigest()}".encode()
        return ts, hmac.new(bytes.fromhex(secret), msg, hashlib.sha256).hexdigest()

    def _req(self, addr, path, body=None, peer=None, timeout=20, raw=False, stream_to=None):
        data = body if isinstance(body, bytes) else (json.dumps(body).encode() if body is not None else b"")
        method = "POST" if body is not None else "GET"
        headers = {"User-Agent": "TheCurator-sync", "X-Curator-Port": str(self.port), "Content-Type": "application/octet-stream" if isinstance(body, bytes) else "application/json"}
        if peer:
            ts, sig = self._sign(self.cfg["peers"][peer]["secret"], method, path, data)
            headers.update({"X-Curator-Device": self.cfg["id"], "X-Curator-Time": ts, "X-Curator-Sig": sig})
        req = urllib.request.Request(f"http://{addr}{path}", data=data if body is not None else None, headers=headers, method=method)
        try:
            with _direct.open(req, timeout=timeout) as r:
                if stream_to:
                    with open(stream_to, "wb") as f:
                        shutil.copyfileobj(r, f, 1 << 20)
                    return None
                out = r.read()
        except urllib.error.HTTPError as e:
            try:
                msg = json.loads(e.read()).get("error")
            except Exception:
                msg = None
            raise ValueError(msg or f"The other device said {e.code}.")
        return out if raw else json.loads(out or b"{}")

    def _get(self, addr, path, **kw):
        return self._req(addr, path, None, **kw)

    def _call(self, pid, path, body=None, **kw):
        addr = (self.nearby.get(pid) or {}).get("addr") or self.cfg["peers"][pid].get("addr")
        if not addr:
            raise ValueError("That device isn't in sight.")
        return self._req(addr, path, body, peer=pid, **kw)

    # ----- pairing
    def open_pairing(self):
        if not self.running:
            raise ValueError("Turn Wi-Fi sync on first.")
        self.pin = {"code": f"{secrets.randbelow(10**6):06d}", "nonce": secrets.token_hex(16), "until": _now() + PIN_LIFE,
                    "tries": 0, "profile": self.h["active"]()}
        return self.status()

    @staticmethod
    def _pin_key(code, nonce):
        return hashlib.pbkdf2_hmac("sha256", code.encode(), bytes.fromhex(nonce), 100_000)

    def pair_with(self, addr, code):
        """This device types the code the other one shows."""
        code = re.sub(r"\D", "", str(code or ""))
        if len(code) != 6:
            raise ValueError("The pairing code is 6 digits.")
        hello = self._get(addr, "/sync/hello", timeout=4)
        if not hello.get("nonce"):
            raise ValueError(f"{hello.get('name', 'That device')} isn't showing a pairing code. Tap Pair a device there first.")
        key = self._pin_key(code, hello["nonce"])
        me = self.cfg["id"]
        proof = hmac.new(key, b"pair" + me.encode(), hashlib.sha256).hexdigest()
        r = self._req(addr, "/sync/pair", {"id": me, "name": self.cfg["name"], "proof": proof,
                                            "profile": self.h["profile_name"](self.h["active"]())}, timeout=10)
        if not hmac.compare_digest(r.get("ok", ""), hmac.new(key, b"ok" + me.encode(), hashlib.sha256).hexdigest()):
            raise ValueError("That device couldn't prove it knows the code. Try pairing again.")
        pad = hmac.new(key, b"wrap" + me.encode(), hashlib.sha256).digest()
        secret = bytes(a ^ b for a, b in zip(bytes.fromhex(r["wrapped"]), pad)).hex()
        with self.lock:
            self.cfg["peers"][hello["id"]] = {"name": hello.get("name", "?"), "secret": secret, "addr": addr,
                                              "profile": self.h["active"](), "their_profile": r.get("profile", ""),
                                              "since": datetime.now().isoformat(timespec="seconds")}
            self._save()
        self._seen(hello["id"], hello.get("name", "?"), addr)
        self.note(f"Paired with {hello.get('name')}.")
        return {"id": hello["id"], "name": hello.get("name")}

    def _accept_pair(self, d, ip):          # ip: the pairing device's address, with its port
        pin = self.pin
        if not pin or pin["until"] < _now():
            raise PermissionError("No pairing code is showing.")
        pin["tries"] += 1
        if pin["tries"] > 5:
            self.pin = None
            raise PermissionError("Too many wrong codes. Start pairing again.")
        pid = str(d.get("id") or "")[:32]
        key = self._pin_key(pin["code"], pin["nonce"])
        want = hmac.new(key, b"pair" + pid.encode(), hashlib.sha256).hexdigest()
        if not pid or not hmac.compare_digest(str(d.get("proof") or ""), want):
            raise PermissionError("Wrong code.")
        secret = secrets.token_bytes(32)
        pad = hmac.new(key, b"wrap" + pid.encode(), hashlib.sha256).digest()
        with self.lock:
            self.cfg["peers"][pid] = {"name": str(d.get("name") or "?")[:40], "secret": secret.hex(), "addr": ip,
                                      "profile": pin["profile"], "their_profile": str(d.get("profile") or "")[:40],
                                      "since": datetime.now().isoformat(timespec="seconds")}
            self._save()
        self.pin = None
        self.note(f"Paired with {d.get('name')}.")
        return {"ok": hmac.new(key, b"ok" + pid.encode(), hashlib.sha256).hexdigest(),
                "wrapped": bytes(a ^ b for a, b in zip(secret, pad)).hex(),
                "profile": self.h["profile_name"](pin["profile"])}

    def unpair(self, pid, tell=True):
        if tell:
            try:
                self._call(pid, "/sync/unpair", {}, timeout=4)
            except Exception:
                pass
        with self.lock:
            self.cfg["peers"].pop(pid, None)
            self._save()
        shutil.rmtree(self.dir / "base" / pid, ignore_errors=True)
        for f in (self.dir / "base").glob(f"{pid}-*.json"):        # what the extra profiles had agreed
            store.remove(f)

    # ----- what a profile holds, as files
    def _folder(self, pid_peer, uid=""):
        """uid: one of the other profiles synced with that device; without it, the linked one."""
        peer = self.cfg["peers"][pid_peer]
        p = self.h["profile_paths"]((peer.get("links") or {}).get(uid) if uid else peer.get("profile"))
        if not p:
            raise ValueError("The profile this device syncs no longer exists.")
        return Path(p[0]), Path(p[1])

    @staticmethod
    def _safe(folder, rel):
        rel = str(rel or "").replace("\\", "/")
        parts = rel.split("/")
        if not rel.endswith(".md") or any(p in ("", ".", "..") for p in parts) or ":" in rel or parts[-1] in SKIP_NOTES:
            raise ValueError("Not a playlist note.")
        path = (folder / rel).resolve()
        if folder.resolve() not in path.parents:
            raise ValueError("Not a playlist note.")
        return path

    @staticmethod
    def manifest(folder):
        """{key: {"rel": path in the profile, "sha": hash without the numbering}} for every note that syncs."""
        out = {}
        if folder.is_dir():
            for p in sorted(folder.rglob("*.md")):
                if p.name in SKIP_NOTES:
                    continue
                try:
                    rel = p.relative_to(folder).as_posix()
                    text = store.read(p)
                except (OSError, ValueError):
                    continue
                out.setdefault(note_key(rel, text), {"rel": rel, "sha": lsha(rel, text)})
        return out

    def _bases(self, peer):
        try:
            d = store.read_json(self.dir / "base" / f"{peer}.json", {})
        except (OSError, ValueError):
            return {}
        return d if isinstance(d, dict) else {}

    def _save_bases(self, peer, bases):
        p = self.dir / "base" / f"{peer}.json"
        p.parent.mkdir(parents=True, exist_ok=True)
        store.write_json(p, bases, indent=None, keep=False)

    def _place(self, folder, mine, key, rel, text):
        """Write a note that came from the other device: over this device's copy of the same playlist (moving it
        if the other device moved it, as into Deleted), or at the other device's name if it's new here."""
        want_dir = rel.rsplit("/", 1)[0] if "/" in rel else ""
        cur = mine.get(key)
        if cur:
            cur_dir = cur["rel"].rsplit("/", 1)[0] if "/" in cur["rel"] else ""
            if cur_dir == want_dir:
                self._write(self._safe(folder, cur["rel"]), text)
                return cur["rel"]
        target = rel
        n = 2
        while (folder / target).exists() and not (cur and target == cur["rel"]):
            try:
                if note_key(target, store.read(folder / target)) == key:
                    break
            except OSError:
                pass
            target = rel[:-3] + f" ({n}).md"
            n += 1
        self._write(self._safe(folder, target), text)
        if cur and cur["rel"] != target:
            store.remove(self._safe(folder, cur["rel"]))
        mine[key] = {"rel": target, "sha": lsha(target, text)}
        return target

    @staticmethod
    def _now_at(folder, mine, key):
        """(path in the profile, text) of a playlist right now, wherever a rename or a delete has just put it."""
        rel = (mine.get(key) or {}).get("rel")
        try:
            if rel:
                text = store.read(folder / rel)
                if note_key(rel, text) == key:
                    return rel, text
        except OSError:
            pass
        for p in sorted(folder.rglob("*.md")) if folder.is_dir() else []:
            if p.name in SKIP_NOTES or not p.is_file():
                continue
            r = p.relative_to(folder).as_posix()
            try:
                text = store.read(p)
            except OSError:
                continue
            if note_key(r, text) == key:
                mine[key] = {"rel": r, "sha": lsha(r, text)}
                return r, text
        return None

    def _let_go(self, folder, rel):
        """The other device no longer has this one: a playlist goes to Deleted, where it can still be found."""
        path = self._safe(folder, rel)
        if where(rel) == "":
            text = re.sub(r"^type:\s*signal\s*$", f"type: deleted-signal\ndeleted: {datetime.now():%Y-%m-%d}", store.read(path), count=1, flags=re.M)
            (folder / "Deleted").mkdir(exist_ok=True)
            dest, n = folder / "Deleted" / path.name, 2
            while dest.exists():
                dest, n = folder / "Deleted" / f"{path.stem} ({n}).md", n + 1
            store.write(dest, text)
        store.remove(path)

    @staticmethod
    def _write(path, text):
        path.parent.mkdir(parents=True, exist_ok=True)
        store.write(path, text)

    # ----- listening logs
    @staticmethod
    def _key(r):
        return f"{r.get('ts')}|{r.get('event')}|{r.get('id')}|{r.get('at')}"

    def _read_rows(self, path):
        return store.read_rows(path)                     # raises if it's there but can't be read: never taken as empty

    def _rows_since(self, path, since):
        return [r for r in self._read_rows(path) if str(r.get("ts", "")) >= since]

    def _merge_rows(self, path, rows, folder):
        if not rows:
            return 0
        with self.h["listen_lock"]:
            mine = self._read_rows(path)
            have = {self._key(r): i for i, r in enumerate(mine)}
            added, oldest = 0, ""
            for r in rows:
                if not isinstance(r, dict) or not r.get("ts"):
                    continue
                k = self._key(r)
                if k not in have:
                    have[k] = len(mine)
                    mine.append(r)
                    added += 1
                    oldest = min(oldest or str(r["ts"]), str(r["ts"]))
                else:                                # same listen; keep the name of a playlist that exists here
                    old = mine[have[k]]
                    if old.get("file") != r.get("file") and (folder / str(r.get("file") or "")).is_file() \
                            and not (folder / str(old.get("file") or "")).is_file():
                        mine[have[k]] = r
            fix_listen_rows(mine, folder)            # each play under this device's name for its playlist
            mine.sort(key=lambda r: str(r.get("ts", "")))
            if added:
                store.write_rows(path, mine)
        if oldest:                                       # older plays that arrived late still reach the other devices
            for p in self.cfg["peers"].values():
                if p.get("cursor", "") > oldest:
                    p["cursor"] = oldest
                for u, at in (p.get("cursors") or {}).items():
                    if at > oldest:
                        p["cursors"][u] = oldest
        return added

    # ----- player settings that follow you
    def set_prefs(self, data):
        clean = {k: str(v)[:4000] for k, v in (data or {}).items() if k in PREF_KEYS and v is not None}
        if clean != self.cfg["prefs"]["data"]:
            self.cfg["prefs"] = {"ts": _now(), "data": clean, "from": self.cfg["name"]}
            self._save()
        return self.cfg["prefs"]

    # ----- songs
    def _song_list(self):
        lib = self.h["library"]().resolve()
        out = {}
        for vid, url in self.h["local_files"]().items():
            try:
                p = self.h["local_path"](url)
                p = p.resolve() if p else None
                if p and p.is_file() and lib in p.parents:
                    out[vid] = {"rel": p.relative_to(lib).as_posix(), "size": p.stat().st_size}
            except (OSError, ValueError):
                pass
        return out

    @staticmethod
    def _ids_in(folder):
        ids = set()
        for p in folder.rglob("*.md") if folder.is_dir() else []:
            try:
                ids.update(VID.findall(store.read(p)))
            except OSError:
                pass
        return ids

    # ----- the other profiles: matched by an id of their own, and made where they're missing
    def _offered(self, pid):
        """This device's profiles for that one, beside the linked one: all of them if that's switched on, else those already shared."""
        if "profiles" not in self.h:
            return []
        peer = self.cfg["peers"][pid]
        links = peer.get("links") or {}
        return [p for p in self.h["profiles"]() if p["pid"] != peer.get("profile") and (self.cfg["all"] or p["uid"] in links)]

    def _linked_elsewhere(self, local):
        return any(local in (p.get("links") or {}).values() for p in self.cfg["peers"].values())

    def _link(self, pid, uid, name, by_name):
        """Which profile here is that one: the same id, else the same name (by_name), else a new one."""
        peer = self.cfg["peers"][pid]
        links = peer.setdefault("links", {})
        mine = [p for p in self.h["profiles"]() if p["pid"] != peer.get("profile")]
        if uid in links and any(p["pid"] == links[uid] for p in mine):
            return links[uid]
        hit = next((p["pid"] for p in mine if p["uid"] == uid), None)
        same = next((p["pid"] for p in mine if p["name"].casefold() == name.casefold() and not self._linked_elsewhere(p["pid"])), None)
        if not hit and same and by_name:
            self.h["profile_uid"](same, uid)
            hit = same
        if not hit:
            taken = {p["name"].casefold() for p in self.h["profiles"]()}
            hit = self.h["make_profile"](name if name.casefold() not in taken else f"{name} ({peer['name']})"[:40], uid)
            self.note(f"Added the profile {name} from {peer['name']}.")
            self.version += 1
        links[uid] = hit
        self._save()
        return hit

    def _extras(self, pid, theirs):
        """Sync the other profiles, each like the linked one. Returns what to add to the result."""
        if theirs is None:
            return f"; to sync the other profiles too, update The Curator on {self.cfg['peers'][pid]['name']}" if self._offered(pid) else ""
        uids = []
        for t in theirs:
            uid, name = re.sub(r"[^0-9a-f]", "", str(t.get("uid") or ""))[:32], str(t.get("name") or "Profile")[:40]
            here = next((p for p in self.h["profiles"]() if p["name"].casefold() == name.casefold()), None)
            links = self.cfg["peers"][pid].get("links") or {}
            if len(uid) < 8 or (here and here["uid"] != uid and uid not in links and self.cfg["all"] and self._linked_elsewhere(here["pid"])):
                continue                                 # ours is already shared under its own id: offered below, and they take that
            self._link(pid, uid, name, by_name=self.cfg["all"])
            uids.append(uid)
        for p in self._offered(pid):
            if p["uid"] not in uids:
                self._call(pid, "/sync/profile", {"uid": p["uid"], "name": p["name"]}, timeout=20)
                self.cfg["peers"][pid].setdefault("links", {})[p["uid"]] = p["pid"]
                self._save()
                uids.append(p["uid"])
        out = ""
        for uid in uids:
            out += f"; {self.h['profile_name'](self.cfg['peers'][pid]['links'][uid])}: " + self._sync_body(pid, uid)
        return out

    # ----- the sync itself
    def sync_with(self, pid, why="asked"):
        if pid not in self.cfg["peers"] or not self.running:
            return {"error": "Not paired."}
        self._free_dead()
        if not self.busy.acquire(blocking=False):
            return {"busy": True}
        self.busy_by = "here"
        self.busy_since = _now()
        peer = self.cfg["peers"][pid]
        self.stage = None
        self.step(peer["name"], "Reaching " + peer["name"])
        try:
            try:
                self._call(pid, "/sync/begin", {}, timeout=6)
            except ValueError as e:
                if "busy" in str(e).lower():
                    return {"busy": True}
                raise
            try:
                result = self._sync_body(pid)
            finally:
                try:
                    self._call(pid, "/sync/end", {}, timeout=6)
                except Exception:
                    pass
            self.step(peer["name"], "Numbering the playlists")
            self._settle()
            peer["last"] = datetime.now().isoformat(timespec="seconds")
            peer["result"], peer["ok"] = result, True
            self._save()
            self.note(f"Synced with {peer['name']}: {result}")
            return {"ok": True, "result": result}
        except Exception as e:
            peer["result"], peer["ok"] = f"Couldn't sync: {e}", False
            peer["tried"] = datetime.now().isoformat(timespec="seconds")
            self._save()
            self.note(f"Couldn't sync with {peer['name']}: {e}")
            return {"error": str(e)}
        finally:
            self.progress = {}
            self.stage = None
            self.busy.release()

    def _heal(self):
        """Every playlist gets a uid; copies of one playlist (same uid) are folded back into one."""
        healed = 0
        for pid, uid in [(k, u) for k, p in list(self.cfg["peers"].items()) for u in ["", *(p.get("links") or {})]]:
            try:
                folder = self._folder(pid, uid)[0]
            except Exception:
                continue
            ensure_uids(folder)
            healed += fold_duplicates(folder)
        if healed:
            self.note(f"Folded {healed} duplicate playlist{'s' if healed > 1 else ''} back together.")
        return healed

    def _settle(self):
        """After a sync that changed playlists here: number them by when they were made (both devices do the
        same, so they agree), with no sync running in the middle of the renaming."""
        if self._heal():
            self.dirty = True
        if getattr(self, "dirty", False):
            self.dirty = False
            try:
                if self.h["changed"]():
                    self.version += 1
            except Exception as e:
                self.note(f"Couldn't renumber after syncing: {e}")

    def _sync_body(self, pid, uid=""):
        folder, listens = self._folder(pid, uid)
        started = datetime.now()
        name = self.cfg["peers"][pid]["name"]
        base_id = f"{pid}-{uid}" if uid else pid
        cursors = self.cfg["peers"][pid].setdefault("cursors", {}) if uid else self.cfg["peers"][pid]
        cursor_of = uid or "cursor"

        def call(path, *a, **kw):                        # the same questions, about this profile
            return self._call(pid, path + (("&" if "?" in path else "?") + "pf=" + uid if uid else ""), *a, **kw)
        self.step(name, "Comparing playlists")
        if self.h.get("backup"):
            self.h["backup"]()
        with store.NOTES:                                # nothing half-numbered is ever compared
            mine, bases = self.manifest(folder), self._bases(base_id)
        theirs = call("/sync/manifest" + ("?songs=1" if self.cfg["songs"] else ""), timeout=60)
        if theirs.get("proto") != PROTO:
            raise ValueError(f"Update The Curator on {name} first: it syncs the older way.")
        files, their_prefs, their_songs_on = theirs["files"], theirs.get("prefs") or {}, theirs.get("songs")
        got = sent = merged = gone = back = 0
        todo = sorted(set(mine) | set(files) | set(bases), key=lambda k: (files.get(k) or mine.get(k) or {"rel": k})["rel"])
        fetch = lambda key: store.decode(call("/sync/file?" + urllib.parse.urlencode({"k": key}), raw=True))
        sha_of = lambda key: (lambda d, x: d + "|" + csha(x) if x is not None else None)(*base_unpack(bases.get(key)))
        # A playlist deleted in the app moves to Deleted. One that has vanished altogether was more likely lost: a
        # couple are taken at their word, but several at once are put back from the other device instead.
        lost_there = [k for k in todo if k not in files and k in mine and sha_of(k) == mine[k]["sha"]]
        lost_here = [k for k in todo if k not in mine and k in files and sha_of(k) == files[k]["sha"]]
        put_back = set(lost_there if len(lost_there) > MAX_LOST else []) | set(lost_here if len(lost_here) > MAX_LOST else [])
        for key in put_back:
            bases.pop(key, None)
        back = len(put_back)
        for k_, key in enumerate(todo):
            t = (files.get(key) or {}).get("sha")
            label = (files.get(key) or mine.get(key) or {"rel": key})["rel"]
            if (mine.get(key) or {}).get("sha") != t:
                self.step(name, "Playlists: " + label[:-3].split("/")[-1], k_ + 1, len(todo))
            b = sha_of(key)
            tt = fetch(key) if t is not None and t != b and t != (mine.get(key) or {}).get("sha") else None
            send = drop = None
            with store.NOTES:                            # as the note is this very moment, not when we first looked
                cur = self._now_at(folder, mine, key)
                m = lsha(cur[0], cur[1]) if cur else None
                bdir, bt = base_unpack(bases.get(key))
                if m == t:
                    if m is None:
                        bases.pop(key, None)
                    elif b != m:
                        bases[key] = base_pack(cur[0], cur[1])
                    continue
                if t is not None and t != b and tt is None:
                    continue                             # it changed here just now: next time round
                if m == b:                               # only they changed it
                    if t is None:
                        self._let_go(folder, cur[0])
                        mine.pop(key, None)
                        bases.pop(key, None)
                        gone += 1
                    else:
                        self._place(folder, mine, key, files[key]["rel"], tt)
                        bases[key] = base_pack(files[key]["rel"], tt)
                        got += 1
                elif t == b:                             # only this device changed it
                    if m is None:
                        drop = True
                    else:
                        send = cur
                        sent += 1
                else:                                    # both changed: merge piece by piece, numbering aside
                    if cur is None or tt is None:        # deleted on one side, changed on the other: keep it
                        text = cur[1] if cur else tt
                    else:
                        try:
                            newer = (folder / cur[0]).stat().st_mtime >= float(theirs.get("mtimes", {}).get(key, 0))
                        except OSError:
                            newer = True
                        text = restore(merge_note(canon(bt or ""), canon(cur[1]), canon(tt), prefer_mine=newer), cur[1], tt)
                    # where it ends up: the side that moved it (into Deleted, say) wins; otherwise this device's place
                    if not cur:
                        rel = files[key]["rel"]
                    elif t and where(cur[0]) == bdir and where(files[key]["rel"]) != bdir:
                        rel = files[key]["rel"]
                    else:
                        rel = cur[0]
                    send = (self._place(folder, mine, key, rel, text), text)
                    merged += 1
            if drop:
                if call("/sync/delete", {"k": key, "was": t}).get("kept"):
                    bases.pop(key, None)                 # it was changed there meanwhile: it comes back next time
                else:
                    bases.pop(key, None)
                    gone += 1
            elif send:
                call("/sync/put", {"k": key, "p": send[0], "text": send[1], "was": t})
                bases[key] = base_pack(send[0], send[1])
            if k_ % 10 == 9:
                self._save_bases(base_id, bases)             # a sync cut short remembers what it had agreed
        self._save_bases(base_id, bases)
        if got or merged or gone:
            self.version += 1
            self.dirty = True
        # listening: everything since a day before the last sync, both ways (repeats are recognised)
        since = (datetime.fromisoformat(cursors[cursor_of]) - timedelta(days=1)).isoformat(timespec="seconds") if cursors.get(cursor_of) else ""
        self.step(name, "Listening history")
        rows_in = call("/sync/listens?" + urllib.parse.urlencode({"since": since}), timeout=60)["rows"]
        added = self._merge_rows(listens, rows_in, folder)
        call("/sync/listens", {"rows": self._rows_since(listens, since)}, timeout=60)
        cursors[cursor_of] = started.isoformat(timespec="seconds")
        if added:
            self.dirty = True                            # the notes' own play counts follow the log
        # player settings: whichever changed last (these, the sounds and the picks belong to the device, not to one profile)
        if uid:
            pass
        elif float(their_prefs.get("ts") or 0) > float(self.cfg["prefs"].get("ts") or 0):
            self.cfg["prefs"] = their_prefs
        elif float(self.cfg["prefs"].get("ts") or 0) > float(their_prefs.get("ts") or 0):
            self._call(pid, "/sync/prefs", self.cfg["prefs"])
        # what each device has listened to (tempo, key, sound): the phone can't listen, so the PC's measures go across
        ears = None if uid else self.h.get("sound")
        if ears and theirs.get("sound_ids") is not None:
            self.step(name, "What the songs sound like")
            mine_s, theirs_s = set(ears.ids()), set(theirs["sound_ids"])
            new = lambda a, b: [i for i in a if i not in b and i + "|c" not in b][:500]     # the rest next time round
            want = new(theirs_s, mine_s)
            if want:
                ears.put(self._call(pid, "/sync/sound-get", {"ids": want}, timeout=120).get("entries"))
            give = new(mine_s, theirs_s)
            if give:
                self._call(pid, "/sync/sound-put", {"entries": ears.get(give)}, timeout=120)
        tuner = None if uid else self.h.get("tuner")                    # the engine's picks and their reasons, for self-tuning
        if tuner and theirs.get("picks") is not None and theirs["picks"] != len(tuner.picks()):
            self.step(name, "What the engine has learned")
            r = self._call(pid, "/sync/picks", {"rows": tuner.picks()}, timeout=120)
            tuner.merge(r.get("rows") or [])
        bits = [f"{n} {w}" for n, w in ((got, "in"), (sent, "out"), (merged, "merged"), (gone, "removed")) if n]
        result = ("playlists " + ", ".join(bits)) if bits else "playlists already the same"
        if added:
            result += f"; {added} listens added"
        if back:
            result += f"; put back {back} playlists that had gone missing on one device"
        if self.cfg["songs"] or their_songs_on:
            result += self._songs(pid, folder, theirs.get("songs_list") or {}, pull=self.cfg["songs"], push=their_songs_on)
        if not uid and "profiles" in self.h:
            result += self._extras(pid, theirs.get("profiles"))
        return result

    def _songs(self, pid, folder, theirs, pull, push):
        lib = self.h["library"]()
        mine = self._song_list()
        wanted = self._ids_in(folder)
        todo_in = [v for v in wanted if v in theirs and v not in mine] if pull else []
        todo_out = [v for v in wanted if v in mine and v not in theirs] if push else []
        done_in = done_out = 0
        total = len(todo_in) + len(todo_out)
        for i, vid in enumerate(todo_in):
            self.progress = {"what": "songs", "done": i, "total": total}
            self.step(self.cfg["peers"][pid]["name"], "Copying songs", i + 1, total)
            rel = theirs[vid]["rel"]
            dest = (lib / rel).resolve()
            if lib.resolve() not in dest.parents:
                continue
            dest.parent.mkdir(parents=True, exist_ok=True)
            tmp = dest.with_name(dest.name + ".part")
            try:
                self._call(pid, "/sync/song?" + urllib.parse.urlencode({"id": vid}), timeout=120, stream_to=tmp)
                os.replace(tmp, dest)
                done_in += 1
            except Exception:
                tmp.unlink(missing_ok=True)
        for j, vid in enumerate(todo_out):
            self.progress = {"what": "songs", "done": len(todo_in) + j, "total": total}
            self.step(self.cfg["peers"][pid]["name"], "Copying songs", len(todo_in) + j + 1, total)
            p = lib.resolve() / mine[vid]["rel"]
            try:
                self._call(pid, "/sync/song-in?" + urllib.parse.urlencode({"id": vid, "rel": mine[vid]["rel"]}),
                           p.read_bytes(), timeout=300)
                done_out += 1
            except Exception:
                pass
        bits = [f"{n} {w}" for n, w in ((done_in, "in"), (done_out, "out")) if n]
        return ("; songs " + ", ".join(bits)) if bits else ""

    def _free_dead(self):
        """A sync the other device started and then dropped (closed, or out of range) stops blocking this one."""
        if self.busy.locked() and self.busy_by == "them" and _now() - self.busy_seen > 75:
            self.busy_by = ""
            self.stage = None
            try:
                self.busy.release()
            except RuntimeError:
                pass

    def _auto_loop(self):
        changed_at = {}
        while self.running:
            time.sleep(15)
            now = _now()
            self._free_dead()
            for pid, p in list(self.cfg["peers"].items()):
                near = self.nearby.get(pid)
                if not near or now - near["seen"] > 40:
                    continue
                try:
                    held = lambda: _sha(json.dumps([self.manifest(self._folder(pid, u)[0]) for u in ["", *(p.get("links") or {})]
                                                    if self.h["profile_paths"]((p.get("links") or {}).get(u) if u else p.get("profile"))], sort_keys=True))
                    sig = held()
                except Exception:
                    continue
                last = p.get("last")
                stale = not last or (datetime.now() - datetime.fromisoformat(last)).total_seconds() > AUTO_EVERY
                if stale or changed_at.get(pid) != sig:
                    changed_at[pid] = sig
                    if self.sync_with(pid, "auto").get("ok"):
                        changed_at[pid] = held()

    # ----- continue on another device: the song, where it had got to, and what it was playing from
    def send_handoff(self, pid, d):
        body = {k: d.get(k) for k in ("id", "label", "file", "album", "liked", "pos", "playing")}
        body["from"] = self.cfg["name"]
        self._call(pid, "/sync/handoff", body, timeout=8)
        return {"ok": True}

    # ----- sending a playlist or a profile to a nearby device (it has to say yes)
    def send(self, pid, kind, title, payload):
        addr = (self.nearby.get(pid) or {}).get("addr")
        if not addr:
            raise ValueError("That device isn't in sight any more.")
        body = {"from": self.cfg["name"], "fromId": self.cfg["id"], "kind": kind, "title": title,
                "payload": base64.b64encode(payload).decode("ascii")}
        self._req(addr, "/sync/offer", body, timeout=120)
        return {"ok": True}

    def _take_offer(self, d, ip):
        kind = d.get("kind")
        if kind not in ("playlist", "profile"):
            raise ValueError("Unknown offer.")
        payload = base64.b64decode(d.get("payload") or "")
        self.offers = [o for o in self.offers if _now() - o["at"] < 600 and o["ip"] != ip][-4:]
        self.offers.append({"id": secrets.token_hex(6), "from": str(d.get("from") or "A device")[:40], "kind": kind,
                            "title": str(d.get("title") or "")[:80], "size": len(payload), "payload": payload,
                            "ip": ip, "at": _now()})
        return {"ok": True, "waiting": True}

    def answer_offer(self, oid, yes):
        o = next((o for o in self.offers if o["id"] == oid), None)
        self.offers = [x for x in self.offers if x["id"] != oid]
        if not o:
            raise ValueError("That offer has gone.")
        if not yes:
            return {"ok": True}
        if o["kind"] == "playlist":
            return dict(self.h["import_code"](o["payload"].decode("utf-8")), kind="playlist")
        return dict(self.h["import_profile"](o["payload"]), kind="profile")

    # ----- the network side: what other Curators may ask this one
    def _handler(self):
        svc = self

        class H(BaseHTTPRequestHandler):
            protocol_version = "HTTP/1.1"

            def log_message(self, *a):
                pass

            def _send(self, obj, code=200, raw=None, ctype="application/json"):
                body = raw if raw is not None else json.dumps(obj).encode()
                self.send_response(code)
                self.send_header("Content-Type", ctype)
                self.send_header("Content-Length", str(len(body)))
                self.end_headers()
                self.wfile.write(body)

            def _body(self, limit):
                n = int(self.headers.get("Content-Length") or 0)
                if n > limit:
                    raise ValueError("Too big.")
                return self.rfile.read(n) if n else b""

            def _peer(self, body):
                pid = self.headers.get("X-Curator-Device", "")
                p = svc.cfg["peers"].get(pid)
                ts = self.headers.get("X-Curator-Time", "0")
                if not p or not ts.isdigit() or abs(_now() - int(ts)) > SKEW:
                    raise PermissionError("Not paired with this device (or its clock is far off).")
                msg = f"{self.command}\n{self.path}\n{ts}\n{hashlib.sha256(body).hexdigest()}".encode()
                want = hmac.new(bytes.fromhex(p["secret"]), msg, hashlib.sha256).hexdigest()
                if not hmac.compare_digest(want, self.headers.get("X-Curator-Sig", "")):
                    raise PermissionError("Not paired with this device.")
                port = self.headers.get("X-Curator-Port", "")
                svc._seen(pid, p["name"], f"{self.client_address[0]}:{int(port) if port.isdigit() else SYNC_PORT}")
                return pid

            def do_GET(self):
                self._route(b"")

            def do_POST(self):
                try:
                    limit = 450_000_000 if self.path.startswith("/sync/song-in") else 60_000_000
                    body = self._body(limit)
                except ValueError as e:
                    return self._send({"error": str(e)}, 413)
                self._route(body)

            def _route(self, body):
                u = urllib.parse.urlparse(self.path)
                q = urllib.parse.parse_qs(u.query)
                ip = self.client_address[0]
                try:
                    if u.path == "/sync/hello":
                        d = {"curator": HELLO, "id": svc.cfg["id"], "name": svc.cfg["name"]}
                        if svc.pin and svc.pin["until"] > _now():
                            d["nonce"] = svc.pin["nonce"]
                        return self._send(d)
                    if u.path == "/sync/pair":
                        port = self.headers.get("X-Curator-Port", "")
                        return self._send(svc._accept_pair(json.loads(body or b"{}"), f"{ip}:{int(port) if port.isdigit() else SYNC_PORT}"))
                    if u.path == "/sync/offer":
                        return self._send(svc._take_offer(json.loads(body or b"{}"), ip))
                    pid = self._peer(body)
                    svc.busy_seen = _now()
                    d = json.loads(body) if body and not u.path.startswith("/sync/song-in") else {}
                    if u.path == "/sync/begin":
                        svc._free_dead()
                        if not svc.busy.acquire(blocking=False):
                            return self._send({"error": "busy"}, 409)
                        svc.busy_by, svc.busy_seen = "them", _now()
                        svc.busy_since = _now()
                        if svc.h.get("backup"):
                            svc.h["backup"]()
                        svc.stage = None
                        svc.step(svc.cfg["peers"][pid]["name"], svc.cfg["peers"][pid]["name"] + " is syncing with this device", by="them")
                        return self._send({"ok": True})
                    if u.path == "/sync/end":
                        svc._settle()
                        svc.cfg["peers"][pid].update(last=datetime.now().isoformat(timespec="seconds"), ok=True,
                                                     result="up to date (they started the sync)")
                        svc._save()
                        svc.stage = None
                        svc.busy_by = ""
                        try:
                            svc.busy.release()
                        except RuntimeError:
                            pass
                        svc.progress = {}
                        return self._send({"ok": True})
                    if u.path == "/sync/handoff":
                        svc.handoff = {"id": str(d.get("id") or "")[:20], "label": str(d.get("label") or "")[:200],
                                       "file": str(d.get("file") or "")[:300], "album": str(d.get("album") or "")[:300],
                                       "liked": bool(d.get("liked")), "pos": float(d.get("pos") or 0),
                                       "from": str(d.get("from") or "")[:40], "got": _now(), "key": secrets.token_hex(4)}
                        return self._send({"ok": True})
                    if u.path == "/sync/unpair":
                        svc.unpair(pid, tell=False)
                        return self._send({"ok": True})
                    if u.path == "/sync/profile" and "profiles" in svc.h:        # one of theirs we don't have yet
                        uid = re.sub(r"[^0-9a-f]", "", str(d.get("uid") or ""))[:32]
                        if len(uid) < 8:
                            return self._send({"error": "Which profile?"}, 400)
                        svc._link(pid, uid, str(d.get("name") or "Profile").strip()[:40] or "Profile", by_name=svc.cfg["all"])
                        return self._send({"ok": True})
                    uid = q.get("pf", [""])[0]
                    if uid and (own := next((p for p in svc._offered(pid) if p["uid"] == uid), None)):      # one we offered: now it's shared
                        svc.cfg["peers"][pid].setdefault("links", {}).setdefault(uid, own["pid"])
                    if uid and uid not in (svc.cfg["peers"][pid].get("links") or {}):
                        return self._send({"error": "That profile isn't shared with this device."}, 404)
                    base_id = f"{pid}-{uid}" if uid else pid
                    folder, listens = svc._folder(pid, uid)
                    if u.path == "/sync/manifest":
                        with store.NOTES:
                            man = svc.manifest(folder)
                        mt = {}
                        for key, f in man.items():
                            try:
                                mt[key] = (folder / f["rel"]).stat().st_mtime
                            except OSError:
                                pass
                        out = {"proto": PROTO, "files": man, "mtimes": mt, "prefs": svc.cfg["prefs"], "songs": svc.cfg["songs"],
                               "sound_ids": svc.h["sound"].ids() if svc.h.get("sound") else None,
                               "picks": len(svc.h["tuner"].picks()) if svc.h.get("tuner") else None}
                        if "profiles" in svc.h and not uid:
                            out["profiles"] = [{"uid": p["uid"], "name": p["name"]} for p in svc._offered(pid)]
                        if svc.cfg["songs"] or q.get("songs"):         # only when someone copies songs
                            out["songs_list"] = svc._song_list()
                        return self._send(out)
                    if u.path in ("/sync/file", "/sync/put", "/sync/delete"):
                        key = (q.get("k") or [None])[0] if u.path == "/sync/file" else d.get("k")
                        if not key:
                            return self._send({"error": "Update The Curator on both devices: they sync the older way."}, 409)
                        if u.path == "/sync/file":
                            cur = svc._now_at(folder, {}, key)
                            if not cur:
                                return self._send({"error": "No such playlist here."}, 404)
                            return self._send(None, raw=cur[1].encode("utf-8"), ctype="text/markdown")
                        with store.NOTES:
                            man, bases = {}, svc._bases(base_id)
                            cur = svc._now_at(folder, man, key)
                            here = lsha(cur[0], cur[1]) if cur else None
                            touched = "was" in d and here != d["was"]        # changed here since they looked
                            if u.path == "/sync/put":
                                text, rel = store.decode(str(d.get("text") or "").encode("utf-8")), str(d.get("p") or (cur or [""])[0])
                                if touched and cur:
                                    bt = base_unpack(bases.get(key))[1]
                                    svc._place(folder, man, key, rel, restore(merge_note(canon(bt or ""), canon(cur[1]), canon(text)), cur[1], text))
                                else:
                                    svc._place(folder, man, key, rel, text)
                                bases[key] = base_pack(rel, text)            # what they have now; ours goes out next time
                            elif touched and cur:
                                return self._send({"ok": True, "kept": True})
                            else:
                                if cur:
                                    svc._let_go(folder, cur[0])
                                bases.pop(key, None)
                            svc._save_bases(base_id, bases)
                        svc.version += 1
                        svc.dirty = True
                        return self._send({"ok": True})
                    if u.path == "/sync/sound-get" and svc.h.get("sound"):
                        return self._send({"entries": svc.h["sound"].get([str(i) for i in d.get("ids") or []][:3000])})
                    if u.path == "/sync/picks" and svc.h.get("tuner"):
                        return self._send({"rows": svc.h["tuner"].picks(),
                                           "added": svc.h["tuner"].merge(d.get("rows") or [])})
                    if u.path == "/sync/sound-put" and svc.h.get("sound"):
                        return self._send({"added": svc.h["sound"].put(d.get("entries") or {})})
                    if u.path == "/sync/listens":
                        if self.command == "GET":
                            return self._send({"rows": svc._rows_since(listens, q.get("since", [""])[0])})
                        return self._send({"added": svc._merge_rows(listens, d.get("rows") or [], folder)})
                    if u.path == "/sync/prefs":
                        if float(d.get("ts") or 0) > float(svc.cfg["prefs"].get("ts") or 0):
                            svc.cfg["prefs"] = {"ts": float(d["ts"]), "data": {k: v for k, v in (d.get("data") or {}).items() if k in PREF_KEYS},
                                                "from": str(d.get("from") or "")[:40]}
                            svc._save()
                        return self._send({"ok": True})
                    if u.path == "/sync/song":
                        s = svc._song_list().get(q.get("id", [""])[0])
                        if not s:
                            return self._send({"error": "No such song here."}, 404)
                        p = svc.h["library"]() / s["rel"]
                        self.send_response(200)
                        self.send_header("Content-Type", "application/octet-stream")
                        self.send_header("Content-Length", str(p.stat().st_size))
                        self.end_headers()
                        with open(p, "rb") as f:
                            shutil.copyfileobj(f, self.wfile, 1 << 20)
                        return
                    if u.path == "/sync/song-in":
                        if not svc.cfg["songs"]:
                            return self._send({"error": "Song copying is off here."}, 403)
                        vid, rel = q.get("id", [""])[0], q.get("rel", [""])[0]
                        lib = svc.h["library"]().resolve()
                        dest = (lib / rel).resolve()
                        if not re.fullmatch(r"[\w-]{11}", vid) or lib not in dest.parents or f"[{vid}]" not in dest.name:
                            return self._send({"error": "Bad song."}, 400)
                        dest.parent.mkdir(parents=True, exist_ok=True)
                        tmp = dest.with_name(dest.name + ".part")
                        tmp.write_bytes(body)
                        os.replace(tmp, dest)
                        return self._send({"ok": True})
                    return self._send({"error": "Not found"}, 404)
                except PermissionError as e:
                    return self._send({"error": str(e)}, 403)
                except ValueError as e:
                    return self._send({"error": str(e)}, 400)
                except Exception as e:
                    return self._send({"error": str(e)}, 500)
        return H
