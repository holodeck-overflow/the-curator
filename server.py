"""Curator: a small local server for Music/Signals in the Obsidian vault.

Serves the signal screen, reads signal notes from the vault (Music/Signals) and saves your
reshaped wave back into the note. Listens on this computer only (127.0.0.1).
Run "Start curator.bat" or:  python server.py
"""
import _thread
import base64
import hashlib
import random
import secrets
import json
from collections import Counter
import shutil
import signal
import subprocess
import tempfile
import mimetypes
import os
import re
import threading
import traceback
import time
import urllib.error
import urllib.parse
import urllib.request
import webbrowser
from datetime import date, datetime
from functools import partial
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

import matching
from net import urlopen as net_open      # for every outside address: some PCs need the certificates it brings
import store           # store.py: safe reading and writing, and backups

PORT = int(os.environ.get("CURATOR_PORT") or 8778)
HERE = Path(__file__).resolve().parent      # the Curator folder: its code
# On a phone the code is read-only, so everything the curator writes goes to a data folder of its own.
# On Windows that's the Curator folder itself, as it always was.
ANDROID = bool(os.environ.get("CURATOR_ANDROID"))            # a phone: Android, or an iPhone or iPad (then IOS too)
IOS = bool(os.environ.get("CURATOR_IOS"))
DATA = Path(os.environ.get("CURATOR_DATA") or HERE)
DATA.mkdir(parents=True, exist_ok=True)
# Signal notes live in the Obsidian vault so Obsidian can see them; without a vault, in the curator's own folder.
_VAULT = Path.home() / "Documents" / "Obsidian Vault"
SIGNALS = _VAULT / "Music" / "Signals" if _VAULT.is_dir() and not ANDROID else DATA / "playlists"
# Your OmniGet downloads: files named "... [YouTubeID].m4a" play locally.
OMNIGET = Path.home() / "Music" / "OmniGet"
LOCAL_RE = re.compile(r"\[([\w-]{11})\]\.(m4a|mp3|opus|ogg|webm|flac|wav|aac|mp4)$", re.I)
AUDIO_TYPES = {".m4a": "audio/mp4", ".aac": "audio/aac", ".mp3": "audio/mpeg", ".opus": "audio/ogg",
               ".ogg": "audio/ogg", ".webm": "audio/webm", ".flac": "audio/flac", ".wav": "audio/wav", ".mp4": "audio/mp4"}
OMNIGET_DATA = Path(os.environ.get("APPDATA", str(Path.home() / "AppData" / "Roaming"))) / "wtf.tonho.omniget"
OMNIGET_MAP = DATA / "omniget-map.json"        # YouTube ID -> file, for names without [ID]
SETTINGS = DATA / "settings.json"              # the curator's own settings (library folder, last yt-dlp update)
LINK_RE = re.compile(r"\[([^\]]+)\]\((https?://[^)]+)\)")
ID_RE = re.compile(r"(?:v=|youtu\.be/)([\w-]{11})")
SEARCH_RE = re.compile(r"youtube\.com/results\?search_query=")


def row_id(cell):
    """The YouTube id of a table row, or 'q:<slug>' for a song listed by name that still needs finding."""
    link = LINK_RE.search(cell)
    if not link:
        return None, None
    m = ID_RE.search(link.group(2))
    if m:
        return m.group(1), link.group(1)
    if SEARCH_RE.search(link.group(2)):
        return "q:" + re.sub(r"[^a-z0-9]+", "-", link.group(1).lower()).strip("-")[:60], link.group(1)
    return None, None
WIKI_RE = re.compile(r"\[\[([^\]|]+)(?:\|([^\]]+))?\]\]")
SOURCE_NOTES = "**Your notes on the source:**"
NEEDS_SHELL = 2              # the phone app this code needs (android_main.SHELL); higher means a new APK first
SHELL = int(os.environ.get("CURATOR_SHELL") or 1)
PHONE_UPDATE = {"ready": "", "needs_app": "", "error": "", "checked": ""}
VERSION = "2026.12.25.1"   # this release; GitHub releases are tagged v<VERSION>, and newer numbers are updates
TABLE_HEAD = ["| # | Track | Curator | You | Feel | Why |", "|---|---|---|---|---|---|"]
FEELS = ("love", "up", "down")


def split_note(text):
    meta, body, head = {}, text, ""
    if text.startswith("---"):
        end = text.find("\n---", 3)
        if end != -1:
            head = text[: end + 4]
            for line in text[3:end].splitlines():
                m = re.match(r"^([A-Za-z_][\w-]*):\s*(.*)$", line)
                if m:
                    meta[m.group(1)] = m.group(2).strip().strip('"')
            body = text[end + 4:]
    return meta, head, body


def cells_of(line):
    parts = line.replace("\\|", "\x00").strip().strip("|").split("|")
    return [p.strip().replace("\x00", "|") for p in parts]


def plain(md):
    md = WIKI_RE.sub(lambda m: m.group(2) or m.group(1), md)
    return re.sub(r"(?<!\w)[*_]+|[*_]+(?!\w)", "", LINK_RE.sub(lambda m: m.group(1), md)).strip()


def num(s):
    try:
        return round(max(-1.0, min(1.0, float(s.replace("−", "-")))), 2)
    except ValueError:
        return None


def playlist_url(source_id, tracks):
    """A YouTube playlist of the whole signal (the same watch_videos link the playlist tool made)."""
    ids = ([source_id] if re.fullmatch(r"[\w-]{11}", source_id or "") else []) + \
          [t["id"] for t in tracks if not t["removed"] and not t["id"].startswith("q:")]
    return "https://www.youtube.com/watch_videos?video_ids=" + ",".join(ids[:50]) if ids else ""


@store.locked
def set_front(path, key, value):
    text = store.read(path)
    meta, head, body = split_note(text)
    if not head:
        return
    line = f"{key}: {value}" if isinstance(value, (int, float)) else f'{key}: "{value}"'
    head = re.sub(rf"^{key}:.*$", line, head, flags=re.M) if re.search(rf"^{key}:", head, re.M) else head.replace("\n---", f"\n{line}\n---", 1)
    store.write(path, head + body)


def mix_of(meta):
    """The songs a mixed signal came from, when no single one leads; [] for a signal with a song of its own."""
    if meta.get("source_id"):
        return []
    return [m.strip() for m in str(meta.get("mix", "")).split(" | ") if " — " in m][:4]


def parse(path, deleted=False):
    meta, _, body = split_note(store.read(path))
    if meta.get("type") not in (("deleted-signal",) if deleted else ("signal", "radio")):
        return None
    tracks, notes, section, source_notes = [], [], "", ""
    for line in body.splitlines():
        if line.startswith("## "):
            section = line[3:].strip().lower()
            continue
        if line.startswith(SOURCE_NOTES):
            source_notes = line[len(SOURCE_NOTES):].strip()
        if section == "signal" and line.lstrip().startswith("|"):
            c = cells_of(line)
            vid, label = row_id(c[1]) if len(c) > 4 else (None, None)
            if not vid:
                continue
            artist, _, title = label.partition(" — ")
            you = c[3].strip().lower()
            feel = c[4].strip().lower() if len(c) > 5 else ""
            tracks.append({
                "id": vid, "label": label, "pending": vid.startswith("q:"),
                "artist": artist if title else "", "title": title or label,
                "curator": num(c[2]),
                "you": None if you in ("", "removed") else num(you),
                "removed": you == "removed", "why": plain(c[-1]),
                "feel": feel if feel in FEELS else "",
            })
        if section == "your notes" and line.startswith("- ") and len(line) > 2:
            notes.append(line[2:])
    src = meta.get("source", "")
    parent = WIKI_RE.search(str(meta.get("from", "")))
    try:
        number = int(str(meta.get("signal", "")).strip() or 0)
    except ValueError:
        number = 0
    return {
        "file": rel_name(path), "title": meta.get("title") or path.stem,
        "signal": number, "from": parent.group(1) if parent else "", "created": str(meta.get("created", "")),
        "source": src, "sourceId": meta.get("source_id", ""), "mix": mix_of(meta),
        "sourceFeel": meta.get("source_feel", "") if meta.get("source_feel", "") in ("love", "up") else "",
        "carrier": meta.get("carrier", ""), "validated": meta.get("validated", ""),
        "sourceNotes": source_notes, "tracks": tracks, "notes": notes,
        "playlistUrl": playlist_url(meta.get("source_id", ""), tracks),
        "private": str(meta.get("private", "")).lower() in ("true", "yes", "1"), "uid": str(meta.get("uid", "")),
    }


def parse_all(folder, deleted=False):
    """Every playlist note in a folder. One that can't be read is named in the log and passed over."""
    out = []
    for p in store.notes(folder):
        try:
            s = parse(p, deleted)
        except Exception as e:
            print(f"Couldn't read the note {p.name}: {e}")
            continue
        if s:
            out.append(s)
    return out


ART_CACHE = DATA / "art-cache.json"
ART_MISS_DAYS = 3                      # a song with no cover anywhere is looked up again after this many days
_art = {"cache": None, "lock": threading.Lock(), "dirty": False}
FEAT = re.compile(r"\s*[\(\[]?\s*(feat\.?|ft\.?|featuring)\s.*$", re.I)
VIDEO_NOISE = re.compile(r"\s*[\(\[][^)\]]*(official|video|audio|lyrics?|visuali[sz]er|hd|hq|4k)[^)\]]*[\)\]]", re.I)


def _art_cache():
    """The cache, read once and kept in memory; saved whole to a temporary file and swapped in, so that many
    covers loading at once can't overwrite each other or leave a half-written file behind."""
    if _art["cache"] is None:
        try:
            c = json.loads(ART_CACHE.read_text(encoding="utf-8-sig"))
            _art["cache"] = c if isinstance(c, dict) else {}
        except Exception:
            _art["cache"] = {}
    return _art["cache"]


def _art_save():
    with _art["lock"]:
        if not _art["dirty"]:
            return
        data = json.dumps(_art["cache"], ensure_ascii=False, indent=0)
        _art["dirty"] = False
    try:
        tmp = ART_CACHE.with_suffix(".tmp")
        tmp.write_text(data, encoding="utf-8")
        os.replace(tmp, ART_CACHE)
    except Exception:
        _art["dirty"] = True


def _same_artist(want, got):
    w, g = curator_engine.norm(want), curator_engine.norm(got)
    if not w:
        return True
    return w == g or w in g or g in w or w.split(" ")[0] == g.split(" ")[0]


def _art_deezer(artist, title):
    d = curator_engine.Deezer(DATA / "cache" / "deezer")
    q = f'artist:"{artist}" track:"{title}"' if artist else title
    hits = d.data("/search", q=q, limit=5) or (d.data("/search", q=f"{artist} {title}", limit=5) if artist else [])
    for h in hits:
        if _same_artist(artist, (h.get("artist") or {}).get("name", "")):
            al = h.get("album") or {}
            u = al.get("cover_xl") or al.get("cover_big") or ""
            if u and "/images/cover//" not in u:          # Deezer's blank placeholder
                return u
    return ""


def _itunes(artist, title, paid=False):
    """Apple's catalogue for a song, within what it takes (ROOM). paid: room has been made for this question already."""
    if not paid:
        for _ in range(12):
            if ROOM["apple"].take():
                break
            time.sleep(.25)
        else:
            return []                                    # let the others answer
    q = urllib.parse.urlencode({"term": f"{artist} {title}".strip(), "entity": "song", "limit": 8})
    try:
        req = urllib.request.Request(f"https://itunes.apple.com/search?{q}", headers={"User-Agent": UA})
        with net_open(req, timeout=6) as r:
            return json.loads(r.read().decode("utf-8")).get("results", [])
    except urllib.error.HTTPError as e:
        if e.code in (403, 429):
            ROOM["apple"].shut(60)
            print("Covers: Apple's search asked for a minute's rest.", flush=True)
        raise


def _art_itunes(artist, title):
    for h in _itunes(artist, title):
        if h.get("artworkUrl100") and _same_artist(artist, h.get("artistName", "")):
            return h["artworkUrl100"].replace("100x100bb", "400x400bb")
    return ""


def _art_caa(artist, title):
    """MusicBrainz finds the release, the Cover Art Archive has its front cover."""
    if not artist:
        return ""
    q = f'recording:"{title}" AND artist:"{artist}"'
    url = "https://musicbrainz.org/ws/2/recording?" + urllib.parse.urlencode({"query": q, "fmt": "json", "limit": 3})
    req = urllib.request.Request(url, headers={"User-Agent": UA})
    with net_open(req, timeout=8) as r:
        recs = json.loads(r.read().decode("utf-8")).get("recordings", [])
    for rec in recs:
        for rel in rec.get("releases", [])[:4]:
            if (rel.get("status") or "Official") != "Official":
                continue
            u = f"https://coverartarchive.org/release/{rel['id']}/front-500"
            try:
                with net_open(urllib.request.Request(u, method="HEAD", headers={"User-Agent": UA}), timeout=6):
                    return u
            except Exception:
                continue
    return ""


def album_art(artist, title, vid=""):
    """A song's cover. Tried in turn: Deezer, Apple (iTunes), the Cover Art Archive; each answer has to be by
    the same artist. If none has one, the YouTube video's own picture. Found covers are kept; a song with
    none is looked up again after a few days, and a lookup that failed for a network reason isn't kept at all."""
    artist = curator_engine.clean_artist(artist)
    title = FEAT.sub("", VIDEO_NOISE.sub("", curator_engine.tidy(title))).strip() or title
    key = f"{artist} — {title}".lower()
    picked = art_picks().get(key)
    if picked:
        return picked
    with _art["lock"]:
        cache = _art_cache()
        hit = cache.get(key)
    if isinstance(hit, str) and hit:
        return hit
    if isinstance(hit, dict) and time.time() - hit.get("miss", 0) < ART_MISS_DAYS * 86400:
        return youtube_thumb(vid)
    url, failed = "", False
    for source in (_art_deezer, _art_itunes, _art_caa):
        try:
            url = source(artist, title)
        except Exception:
            failed = True                               # offline, refused or busy: not a real "no cover"
            url = ""
        if url:
            break
    with _art["lock"]:
        if url:
            cache[key] = url; _art["dirty"] = True
        elif not failed:
            cache[key] = {"miss": time.time()}; _art["dirty"] = True
    _art_save()
    return url or youtube_thumb(vid)


ART_PICKS = DATA / "art-picks.json"          # covers you chose yourself; they always win
COVERS = DATA / "covers"                      # pictures you uploaded or linked, kept here
IMG_TYPES = {"image/jpeg": ".jpg", "image/png": ".png", "image/webp": ".webp", "image/gif": ".gif"}


def art_key(artist, title):
    artist = curator_engine.clean_artist(artist)
    title = FEAT.sub("", VIDEO_NOISE.sub("", curator_engine.tidy(title))).strip() or title
    return f"{artist} — {title}".lower()


def art_picks():
    return read_json(ART_PICKS, {})


def art_options(artist, title, vid=""):
    """Covers to choose from for one song: several from Deezer and Apple, the Cover Art Archive's, the video's."""
    artist = curator_engine.clean_artist(artist)
    title = FEAT.sub("", VIDEO_NOISE.sub("", curator_engine.tidy(title))).strip() or title
    out, seen = [], set()

    def add(url, where, note=""):
        if url and url not in seen:
            seen.add(url); out.append({"url": url, "from": where, "note": note})
    try:
        d = curator_engine.Deezer(DATA / "cache" / "deezer")
        for h in d.data("/search", q=f"{artist} {title}".strip(), limit=12):
            al = h.get("album") or {}
            if _same_artist(artist, (h.get("artist") or {}).get("name", "")) and "/images/cover//" not in (al.get("cover_xl") or "/images/cover//"):
                add(al.get("cover_xl"), "Deezer", al.get("title", ""))
    except Exception:
        pass
    try:
        q = urllib.parse.urlencode({"term": f"{artist} {title}".strip(), "entity": "song", "limit": 12})
        req = urllib.request.Request(f"https://itunes.apple.com/search?{q}", headers={"User-Agent": UA})
        with net_open(req, timeout=6) as r:
            for h in json.loads(r.read().decode("utf-8")).get("results", []):
                if h.get("artworkUrl100") and _same_artist(artist, h.get("artistName", "")):
                    add(h["artworkUrl100"].replace("100x100bb", "600x600bb"), "Apple", h.get("collectionName", ""))
    except Exception:
        pass
    try:
        add(_art_caa(artist, title), "Cover Art Archive")
    except Exception:
        pass
    add(youtube_thumb(vid), "YouTube", "the video's picture")
    return {"options": out[:16], "current": album_art(artist, title, vid), "picked": art_key(artist, title) in art_picks()}


def set_art(data):
    """Use this cover for this song from now on: a catalogue cover, an image link, or a picture you uploaded."""
    artist, title = clean(data.get("artist"), 200), clean(data.get("title"), 300)
    if not title:
        raise ValueError("Which song?")
    key = art_key(artist, title)
    picks = art_picks()
    if data.get("reset"):
        picks.pop(key, None)
        with _art["lock"]:
            _art_cache().pop(key, None); _art["dirty"] = True
        _art_save()
        store.write_json(ART_PICKS, picks)
        return {"url": album_art(artist, title, data.get("id", ""))}
    url = str(data.get("url") or "").strip()
    raw = None
    if data.get("data"):                                  # an uploaded picture, as a data: URL
        head, _, b64 = str(data["data"]).partition(",")
        ctype = head[5:].split(";")[0] if head.startswith("data:") else ""
        if ctype not in IMG_TYPES:
            raise ValueError("That file isn't a picture the Curator can use (JPEG, PNG, WebP or GIF).")
        import base64
        raw = base64.b64decode(b64)
    elif url:
        u = urllib.parse.urlparse(url)
        if u.scheme not in ("https", "http"):
            raise ValueError("That isn't a web address.")
        if not (u.hostname or "").endswith(IMG_HOSTS):     # any other site: fetch it once and keep a copy here
            try:
                req = urllib.request.Request(url, headers={"User-Agent": UA})
                with net_open(req, timeout=12) as r:
                    ctype = (r.headers.get("Content-Type") or "").split(";")[0]
                    raw = r.read(8_000_001)
            except Exception:
                raise ValueError("Couldn't fetch that link. Check it opens in a browser, or save the picture and choose it instead.")
            if ctype not in IMG_TYPES:
                raise ValueError("That link isn't a picture. Right-click the picture on the page and copy the image address.")
    else:
        raise ValueError("Choose a cover, paste an image link, or pick a picture.")
    if raw is not None:
        if len(raw) > 8_000_000:
            raise ValueError("That picture is too big (over 8 MB).")
        ext = IMG_TYPES.get(ctype, ".jpg")
        COVERS.mkdir(parents=True, exist_ok=True)
        import hashlib
        name = hashlib.sha1(raw).hexdigest()[:16] + ext
        (COVERS / name).write_bytes(raw)
        url = "/api/cover?f=" + name
    picks[key] = url
    store.write_json(ART_PICKS, picks)
    return {"url": url}


def youtube_thumb(vid):
    vid = str(vid or "")
    return f"https://i.ytimg.com/vi/{vid}/hqdefault.jpg" if re.fullmatch(r"[\w-]{11}", vid) else ""


def read_json(path, default):
    return store.read_json(path, default)


ROOTS = {"library": None, "omniget": OMNIGET}   # served at /library/… and /omniget/…; the library's folder can be changed


def root_of(kind):
    return library() if kind == "library" else ROOTS.get(kind)


def local_files():
    """YouTube ID -> where its audio is served. The Curator Library wins over the old OmniGet folder."""
    found = {}
    for vid, rel in read_json(OMNIGET_MAP, {}).items():
        if (OMNIGET / rel).is_file():
            found[vid] = "/omniget/" + urllib.parse.quote(rel)
    for kind in ("omniget", "library"):
        root = root_of(kind)
        if root and root.is_dir():
            for p in root.rglob("*"):
                m = LOCAL_RE.search(p.name)
                if m and p.is_file():
                    found[m.group(1)] = f"/{kind}/" + urllib.parse.quote(p.relative_to(root).as_posix())
    return found


def local_path(url):
    kind, _, rel = url.lstrip("/").partition("/")
    root = root_of(kind)
    return root / urllib.parse.unquote(rel) if root else None


# ---- Lyrics ---------------------------------------------------------------------
# Timed lyrics from LRCLIB (lrclib.net, free, no account). Each track's lyrics are saved as a
# standard .lrc file beside its audio in Music/OmniGet, and in Curator/lyrics as a cache.
LYRICS = DATA / "lyrics"
LRC_LINE = re.compile(r"^\[(\d+):(\d+(?:\.\d+)?)\](.*)$")
from net import UA  # noqa: E402  (one name, with a contact, for every site)
lyrics_lock = threading.Lock()
last_lrclib = [0.0]


def tidy_title(title):
    """Strip video-title noise so the lyrics search finds the song."""
    t = re.sub(r"\s*[\(\[][^)\]]*(official|video|audio|lyric|remaster|hd|hq|live|version|mono|stereo)[^)\]]*[\)\]]", "", title, flags=re.I)
    return re.sub(r"\s+-\s+(remaster|\d{4} remaster|single version|mono).*$", "", t, flags=re.I).strip()


def lrclib(path, **q):
    with lyrics_lock:  # LRCLIB asks for requests one at a time, a moment apart
        wait = .35 - (time.time() - last_lrclib[0])
        if wait > 0:
            time.sleep(wait)
        req = urllib.request.Request("https://lrclib.net" + path + "?" + urllib.parse.urlencode({k: v for k, v in q.items() if v}),
                                     headers={"User-Agent": UA})
        try:
            with net_open(req, timeout=8) as r:
                return json.loads(r.read().decode("utf-8"))
        except urllib.error.HTTPError as e:
            if e.code == 404:
                return None
            raise
        finally:
            last_lrclib[0] = time.time()


def parse_lrc(text):
    lines = []
    for raw in (text or "").splitlines():
        stamps, rest = [], raw.strip()
        while (m := LRC_LINE.match(rest)):
            stamps.append(int(m.group(1)) * 60 + float(m.group(2))); rest = m.group(3)
            rest2 = rest.strip()
            if not rest2.startswith("["):
                break
            rest = rest2
        for t in stamps:
            lines.append({"t": round(t, 2), "text": rest.strip()})
    return sorted(lines, key=lambda l: l["t"])


def lyrics(artist, title, vid="", duration=0):
    """Timed lyrics for a track: {"lines": [{t, text}], "plain": bool, "instrumental": bool, "found": bool}."""
    key = re.sub(r"[^\w-]", "", vid) or re.sub(r"[^a-z0-9]+", "-", f"{artist} {title}".lower())[:80]
    LYRICS.mkdir(exist_ok=True)
    cache = LYRICS / f"{key}.json"
    if cache.is_file():
        data = read_json(cache, {})
        if data.get("found") or time.time() - data.get("checked", 0) < 7 * 86400:
            return data
    title2, data = tidy_title(title), None
    try:
        hit = lrclib("/api/get", artist_name=artist, track_name=title2, duration=int(duration) if duration else None)
        if not hit or not (hit.get("syncedLyrics") or hit.get("instrumental")):
            found = lrclib("/api/search", track_name=title2, artist_name=artist) or []
            if not found and artist:
                found = lrclib("/api/search", q=f"{artist} {title2}") or []
            synced = [h for h in found if h.get("syncedLyrics")]
            if duration:
                synced.sort(key=lambda h: abs((h.get("duration") or 0) - duration))
            hit = synced[0] if synced else (found[0] if found else hit)
    except Exception:
        return {"lines": [], "found": False, "error": "offline"}   # don't cache: try again next time
    if hit and hit.get("syncedLyrics"):
        data = {"lines": parse_lrc(hit["syncedLyrics"]), "plain": False, "instrumental": False, "found": True,
                "matched": f"{hit.get('artistName')} — {hit.get('trackName')}", "lrc": hit["syncedLyrics"]}
    elif hit and hit.get("instrumental"):
        data = {"lines": [], "instrumental": True, "found": True}
    else:
        data = {"lines": [], "found": False, "checked": time.time(), "plainOnly": bool(hit and hit.get("plainLyrics"))}
    cache.write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")
    if data.get("lrc") and vid:  # save a .lrc beside the audio, so the lyrics travel with the track
        audio = local_path(local_files().get(vid, "/none/"))
        if audio:
            try:
                audio.with_suffix(".lrc").write_text(data["lrc"], encoding="utf-8")
            except OSError:
                pass
    return {k: v for k, v in data.items() if k != "lrc"}


# ---- The downloader: yt-dlp + ffmpeg, run by the curator itself ----------------
# The tools live in Curator/bin (copied there once from OmniGet's own folder, if it's installed).
# Songs go to Music/Curator Library/<playlist>/"Artist — Title [YouTube ID].m4a". Older music in
# Music/OmniGet still plays: the library is read from both.
BIN = HERE / "bin"
OMNIGET_BIN = OMNIGET_DATA / "bin"
TOOLS = ("yt-dlp.exe", "ffmpeg.exe", "ffprobe.exe", "deno.exe")
FAILURES = DATA / "download-failures.json"     # YouTube ID -> why it couldn't be downloaded
WORKERS = 2                                     # songs downloaded at once
NO_WINDOW = getattr(subprocess, "CREATE_NO_WINDOW", 0)
job = {"running": False, "total": 0, "done": 0, "current": "", "pct": 0, "failed": [], "message": "", "log": "", "need": "", "labels": {}}
job_lock = threading.Lock()
queue_ids, active = set(), {}                  # waiting or downloading; ID -> percent for the ones downloading
dl_queue = []
PLAYING = [0.0]          # when a song last streamed or the player said it was playing
dl_wake = threading.Condition(job_lock)


def settings():
    return read_json(SETTINGS, {})


@store.locked
def save_settings(**kw):
    s = settings()
    s.update(kw)
    store.write_json(SETTINGS, s)


def library():
    custom = settings().get("library")
    if custom:
        return Path(custom)
    if ANDROID:                                  # the app's music folder on the phone
        return Path(os.environ.get("CURATOR_MUSIC") or DATA / "Library")
    return Path.home() / "Music" / "Curator Library"


def tool(name):
    """Curator/bin first; then OmniGet's folder; then anything on PATH."""
    for d in (BIN, OMNIGET_BIN):
        if (d / name).is_file():
            return str(d / name)
    return shutil.which(name.replace(".exe", "")) or ""


def ensure_tools():
    """Copy the tools into Curator/bin once, so the curator no longer needs OmniGet installed."""
    if ANDROID:
        return
    BIN.mkdir(exist_ok=True)
    for name in TOOLS:
        if not (BIN / name).is_file() and (OMNIGET_BIN / name).is_file():
            try:
                shutil.copy2(OMNIGET_BIN / name, BIN / name)
            except OSError as e:
                print(f"Couldn't copy {name}: {e}")


def find_ytdlp():
    return "" if ANDROID else tool("yt-dlp.exe")


import ytlib as curator_yt                 # noqa: E402  (yt-dlp as a library, where there's no yt-dlp.exe)


def use_lib():
    """Search and download through the yt-dlp library: on a phone, or when the exe is missing."""
    return ANDROID or (not find_ytdlp() and curator_yt.available())


def find_ffmpeg():
    return tool("ffmpeg.exe")


def ytdlp_base():
    """yt-dlp with the curator's ffmpeg, and Deno for YouTube's JavaScript challenges."""
    cmd = [find_ytdlp(), "--no-colors", "--no-playlist"]
    ff = find_ffmpeg()
    if ff:
        cmd += ["--ffmpeg-location", str(Path(ff).parent)]
    deno = tool("deno.exe")
    if deno:
        cmd += ["--js-runtimes", f"deno:{deno}"]
    return cmd


def tools_status():
    def version(exe, *args):
        if not exe:
            return ""
        try:
            r = subprocess.run([exe, *args], capture_output=True, text=True, timeout=20, creationflags=NO_WINDOW)
            return (r.stdout or r.stderr).strip().splitlines()[0][:80]
        except Exception:
            return ""
    yt, ff, de = find_ytdlp(), find_ffmpeg(), tool("deno.exe")
    return {"ytdlp": version(yt, "--version"), "ffmpeg": version(ff, "-version").replace("ffmpeg version ", "").split(" ")[0],
            "deno": version(de, "--version").replace("deno ", "").split(" ")[0],
            "own": all((BIN / n).is_file() for n in TOOLS), "library": str(library()),
            "updated": settings().get("ytdlp_updated", ""), "workers": WORKERS, "setup": dict(setup_job),
            "canSetup": not ANDROID and os.name == "nt"}


# ---- first run: fetch the downloader's tools into Curator/bin (Windows; the installer already brings them)
TOOL_SOURCES = [
    ("yt-dlp.exe", "https://github.com/yt-dlp/yt-dlp/releases/latest/download/yt-dlp.exe", None),
    ("ffmpeg", "https://www.gyan.dev/ffmpeg/builds/ffmpeg-release-essentials.zip", ("ffmpeg.exe", "ffprobe.exe")),
    ("deno.exe", "https://github.com/denoland/deno/releases/latest/download/deno-x86_64-pc-windows-msvc.zip", ("deno.exe",)),
]
setup_job = {"running": False, "step": "", "pct": 0, "error": "", "done": False}


def setup_tools(data=None):
    """Download yt-dlp, ffmpeg and Deno into the curator's own bin folder, with progress for the page."""
    if ANDROID or os.name != "nt":
        return dict(setup_job, error="Only needed on Windows: elsewhere the downloader comes with the app.")
    if setup_job["running"]:
        return dict(setup_job)
    def run():
        import zipfile
        setup_job.update(running=True, error="", done=False, pct=0)
        try:
            BIN.mkdir(exist_ok=True)
            for i, (name, url, inside) in enumerate(TOOL_SOURCES):
                want = inside or (name,)
                if all((BIN / w).is_file() for w in want):
                    continue
                setup_job["step"] = {"yt-dlp.exe": "the downloader (yt-dlp)", "ffmpeg": "the audio converter (ffmpeg)", "deno.exe": "Deno (for YouTube's checks)"}[name]
                tmp = BIN / (name + ".download")
                req = urllib.request.Request(url, headers={"User-Agent": UA})
                with urlopen(req, timeout=60) as r, open(tmp, "wb") as f:
                    total, got = int(r.headers.get("Content-Length") or 0), 0
                    while (chunk := r.read(1 << 20)):
                        f.write(chunk); got += len(chunk)
                        part = got / total if total else 0
                        setup_job["pct"] = round((i + part) / len(TOOL_SOURCES) * 100)
                if inside:
                    with zipfile.ZipFile(tmp) as z:
                        for member in z.namelist():
                            base = member.rsplit("/", 1)[-1]
                            if base in inside:
                                with z.open(member) as src, open(BIN / base, "wb") as dst:
                                    shutil.copyfileobj(src, dst)
                    tmp.unlink()
                else:
                    os.replace(tmp, BIN / name)
            setup_job.update(done=True, pct=100, step="")
        except Exception as e:
            setup_job["error"] = f"Couldn't fetch {setup_job['step'] or 'the tools'}: {e}"
        finally:
            setup_job["running"] = False
    threading.Thread(target=run, daemon=True).start()
    return dict(setup_job, running=True)


def stage_phone_update():
    """The phone: download newer code (not a new app) so it runs next time the curator starts."""
    if not ANDROID:
        return
    try:
        r = curator_updater.stage_code(DATA, VERSION, SHELL)
        PHONE_UPDATE.update(ready=r.get("ready") or "", needs_app="", error="")
    except curator_updater.NeedsApp as e:
        PHONE_UPDATE.update(ready="", needs_app=e.version, error="")
    except Exception as e:
        PHONE_UPDATE.update(error=str(e)[:200])
    PHONE_UPDATE["checked"] = datetime.now().isoformat(timespec="seconds")


def phone_update_status():
    if not ANDROID:
        return {}
    try:
        st = json.loads((DATA / "ota" / "state.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        st = {}
    return {"phone": True, "ready": PHONE_UPDATE["ready"], "needsApp": PHONE_UPDATE["needs_app"],
            "canRestart": SHELL >= 2 and not IOS, "bundled": st.get("bundled", ""), "bad": st.get("bad") or [],
            "updateError": PHONE_UPDATE["error"], "checked": PHONE_UPDATE["checked"]}


def first_run_tools():
    """On Windows, if the downloader is missing (not installed with the installer), fetch it once by itself."""
    if not ANDROID and os.name == "nt" and not find_ytdlp() and not settings().get("tools_auto_tried"):
        save_settings(tools_auto_tried=datetime.now().isoformat(timespec="seconds"))
        setup_tools()
    if not ANDROID and os.name == "nt" and not settings().get("sound_auto_tried"):   # listening: librosa, once
        save_settings(sound_auto_tried=datetime.now().isoformat(timespec="seconds"))
        try:
            if not EARS.installed():
                EARS.setup(deep=False)
        except Exception as e:
            print("Listening setup:", e)


def update_ytdlp(force=False):
    """YouTube changes often; yt-dlp keeps up. Update it about once a week (or when asked)."""
    if ANDROID:
        return {"updated": False, "message": "On the phone, yt-dlp comes with each app update."}
    last = settings().get("ytdlp_updated", "")
    if not force and last and (datetime.now() - datetime.fromisoformat(last)).days < 7:
        return {"updated": False, "message": "yt-dlp was updated recently."}
    exe = BIN / "yt-dlp.exe"
    if not exe.is_file():
        return {"updated": False, "message": "yt-dlp isn't in the curator's own folder yet."}
    try:
        r = subprocess.run([str(exe), "-U"], capture_output=True, text=True, timeout=180, creationflags=NO_WINDOW)
        out = (r.stdout + r.stderr).strip().splitlines()
        save_settings(ytdlp_updated=datetime.now().isoformat(timespec="seconds"))
        return {"updated": r.returncode == 0, "message": out[-1] if out else "Done."}
    except Exception as e:
        return {"updated": False, "message": f"Couldn't update yt-dlp: {e}"}


def failures():
    return read_json(FAILURES, {})


def set_failure(vid, why):
    f = failures()
    if why:
        f[vid] = why
    else:
        f.pop(vid, None)
    store.write_json(FAILURES, f)


def safe_name(name):
    name = re.sub(r"[^\w .\-]", "", str(name or ""), flags=re.UNICODE).strip(" .")
    return name[:80] or "Signals"


def safe_file(label):
    name = re.sub(r'[<>:"/\\|?*\x00-\x1f]+', "", str(label or "")).strip(" .")
    return name[:120] or "Track"


PROGRESS_RE = re.compile(r"^CURATOR\s+(\S+)%")


def download_one(vid, label, folder):
    """One song: best audio, kept as .m4a (or converted to it), named after the track."""
    dest = library() / folder
    dest.mkdir(parents=True, exist_ok=True)
    out = str(dest / f"{safe_file(label)} [%(id)s].%(ext)s")
    if use_lib():
        def progress(pct):
            with job_lock:
                active[vid] = pct
                job["pct"] = round(pct)
        ok, why = curator_yt.download(vid, out, progress)
        ok = ok and vid in local_files()
        return ok, why if not ok else ""
    cmd = ytdlp_base() + ["--newline", "--no-part", "--no-mtime", "-f", "bestaudio[ext=m4a]/bestaudio/best",
                          "-x", "--audio-format", "m4a", "--audio-quality", "0", "--embed-metadata",
                          "--progress-template", "download:CURATOR %(progress._percent_str)s",
                          "-o", out, f"https://www.youtube.com/watch?v={vid}"]
    errors = []
    try:
        p = subprocess.Popen(cmd, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True, encoding="utf-8",
                             errors="replace", creationflags=NO_WINDOW,
                             env=dict(os.environ, PYTHONIOENCODING="utf-8", PYTHONUTF8="1"))
        start = time.time()
        for line in p.stdout:
            line = line.strip()
            m = PROGRESS_RE.match(line)
            if m:
                try:
                    pct = float(m.group(1))
                except ValueError:
                    continue
                with job_lock:
                    active[vid] = pct
                    job["pct"] = round(pct)
            elif line.startswith("ERROR"):
                errors.append(re.sub(r"^ERROR:\s*(\[[^\]]+\]\s*[\w-]{11}:\s*)?", "", line))
            if time.time() - start > 900:
                p.kill(); errors.append("Took longer than 15 minutes.")
                break
        p.wait(timeout=60)
        ok = p.returncode == 0 and vid in local_files()
    except Exception as e:
        ok, errors = False, errors + [str(e)]
    return ok, (errors[-1] if errors else "" if ok else "yt-dlp stopped without saying why.")


def set_aside(vid):
    """A song file that can't be used steps aside (its name gets .bad) while a new copy is fetched. It's only
    deleted once the new one is here, and comes back if that fails. Nothing moves when no copy can be fetched."""
    p = local_path(local_files().get(vid, "")) if vid in local_files() else None
    if not p or not p.is_file() or not (find_ytdlp() or use_lib()) or not internet():
        return False
    try:
        os.replace(p, p.with_name(p.name + ".bad"))
        return True
    except OSError:
        return False


def after_download(vid, ok):
    root = library()
    for p in root.rglob(f"*.bad") if root.is_dir() else []:
        if f"[{vid}]" not in p.name:
            continue
        try:
            if ok or vid in local_files():
                p.unlink()
            else:
                os.replace(p, p.with_name(p.name[:-4]))
        except OSError:
            pass


def file_plays(p):
    """Does this file hold a whole song, as far as this device can tell?"""
    try:
        if p.stat().st_size < 40_000:
            return False
        with open(p, "rb") as f:
            head = f.read(64)
        if not head.strip(b"\x00"):
            return False
        if p.suffix.lower() in (".m4a", ".mp4") and b"ftyp" not in head[:16]:
            return False
    except OSError:
        return None                                    # can't tell right now (a drive waking up, a file in use)
    ff = find_ffmpeg()
    if ff:
        try:
            r = subprocess.run([ff, "-v", "error", "-t", "20", "-i", str(p), "-f", "null", "-"], capture_output=True,
                               timeout=60, creationflags=NO_WINDOW)
            return r.returncode == 0
        except Exception:
            return None
    return True


def worker():
    while True:
        with job_lock:
            while not dl_queue:
                dl_wake.wait()
            vid, label, folder = dl_queue.pop(0)
            active[vid] = 0
            job["current"] = label
        ok, why = download_one(vid, label, folder)
        after_download(vid, ok)
        if ok:
            drop_swapped(vid)
        set_failure(vid, "" if ok else why)
        with job_lock:
            active.pop(vid, None); queue_ids.discard(vid)
            if ok:
                job["done"] += 1; job["last"] = label
            else:
                job["failed"].append(label); job["log"] = why
            if active:
                job["current"] = job.get("labels", {}).get(next(iter(active)), "")
            if not dl_queue and not active:
                n = job["total"] - len(job["failed"])
                job.update(running=False, current="", pct=0,
                           message=f"{n} of {job['total']} tracks are now in your library." +
                           (f" Couldn't get: {', '.join(job['failed'])}." if job["failed"] else ""))


def start_workers():
    for _ in range(WORKERS):
        threading.Thread(target=worker, daemon=True).start()


def start_downloads(data):
    folder = safe_name(data.get("signal"))
    have, bad = local_files(), failures()
    items = [(str(t.get("id")), clean(t.get("label"), 200)) for t in data.get("tracks", [])
             if re.fullmatch(r"[\w-]{11}", str(t.get("id", ""))) and str(t.get("id")) not in have]
    if data.get("force"):
        for vid, _ in items:
            set_failure(vid, "")
    else:
        items = [(v, l) for v, l in items if v not in bad]
    if not items:
        with job_lock:
            return dict(job, message=job["message"] or "Everything here is already in your library.")
    if not find_ytdlp() and not use_lib():
        return {"running": False, "need": "tools",
                "message": "The downloader (yt-dlp) is missing from the Curator's bin folder."}
    with job_lock:
        new = [(v, l) for v, l in items if v not in queue_ids]
        if not job["running"]:
            job.update(running=True, total=0, done=0, current="", pct=0, failed=[], message="", log="", need="", labels={})
        job["total"] += len(new)
        for vid, label in new:
            queue_ids.add(vid); job["labels"][vid] = label
            dl_queue.append((vid, label, folder))
        dl_wake.notify_all()
        return dict(job)


# ---------------- library health: what's broken, why, and fixing it
GONE_RE = re.compile(r"unavailable|private|removed|terminated|copyright|not available|deleted|no longer|blocked", re.I)
health_job = {"running": False, "done": 0, "total": 0, "message": ""}


def library_health():
    have, bad = local_files(), failures()
    songs, _ = listening_stats()
    with job_lock:
        busy = set(queue_ids) | set(active)
    items = []
    for s in all_signals():
        for t in s["tracks"]:
            if t["removed"]:
                continue
            base = {"id": t["id"], "label": t["label"], "file": s["file"], "playlist": s["title"]}
            if t["pending"]:
                items.append(dict(base, kind="unfound", why="Not found on YouTube yet"))
                continue
            vid = t["id"]
            if vid in have:
                p = local_path(have[vid])
                try:
                    if p and p.stat().st_size < 40_000:
                        items.append(dict(base, kind="damaged", why="The file is too small to be the whole song"))
                except OSError:
                    pass
                continue
            if vid in busy:
                continue
            if vid in bad:
                gone = bool(GONE_RE.search(bad[vid]))
                items.append(dict(base, kind="gone" if gone else "failed", why=bad[vid][:160]))
            elif (songs.get(vid) or {}).get("plays"):
                items.append(dict(base, kind="missing", why="It was in your library, but the file has gone"))
            else:
                items.append(dict(base, kind="waiting", why="Not downloaded yet"))
    items = [dict(w, kind=w["kind"]) for w in wrong_songs() if w["id"] not in busy] + items
    for a in my_albums():
        miss = [t for t in a["tracks"] if t["state"] in ("failed", "missing", "notfound")]
        if miss and not a["busy"]:
            items.append({"kind": "album", "key": a["key"], "label": f"{a.get('artist', '')} — {a.get('title', '')}",
                          "why": f"{len(miss)} of {len(a['tracks'])} songs missing", "playlist": "Albums"})
    leftovers = [p for p in library().rglob("*.part")] if library().is_dir() else []
    counts = Counter(i["kind"] for i in items)
    return {"items": items[:400], "counts": dict(counts), "total": len(items), "leftovers": len(leftovers),
            "job": dict(health_job)}


def fix_library(data=None):
    """Fix all: download what's missing or failed, replace songs YouTube removed, retry albums."""
    if health_job["running"]:
        return library_health()
    h = library_health()
    def run():
        items = h["items"]
        health_job.update(running=True, done=0, total=len(items), message="Fixing your library…")
        try:
            for p in library().rglob("*.part"):
                try:
                    p.unlink()
                except OSError:
                    pass
            by_list = {}
            for i in items:
                if i["kind"] == "damaged":
                    set_aside(i["id"])
                if i["kind"] in ("damaged", "missing", "failed", "waiting"):
                    by_list.setdefault(i["playlist"], []).append({"id": i["id"], "label": i["label"]})
            for title, tracks in by_list.items():
                start_downloads({"signal": title, "tracks": tracks, "force": True})
                health_job["done"] += len(tracks)
            wrong = [i for i in items if i["kind"] == "wrong"]
            health_job["message"] = "Finding the right songs…" if wrong else health_job["message"]
            _, lost = fix_wrong(wrong)
            health_job["done"] += len(wrong)
            for i in items:
                try:
                    if i["kind"] == "gone":
                        add_track({"file": i["file"], "query": i["label"], "replace": i["id"]})
                    elif i["kind"] == "unfound":
                        resolve_pending({"file": i["file"]})
                    elif i["kind"] == "album":
                        retry_album({"key": i["key"]})
                except Exception as e:
                    print(f"Couldn't fix {i.get('label')}: {e}")
                if i["kind"] in ("gone", "unfound", "album"):
                    health_job["done"] += 1
            health_job["message"] = "Done: songs are downloading." + (f" Couldn't find the right one for: {', '.join(lost)}." if lost else "")
        finally:
            health_job["running"] = False
    threading.Thread(target=run, daemon=True).start()
    return dict(h, job=dict(health_job, running=True))


def startup_check():
    """On start: quietly fetch again any song whose file went missing or got cut short."""
    time.sleep(25)
    try:
        h = library_health()
        todo = [i for i in h["items"] if i["kind"] in ("missing", "damaged")]
        here = local_files()                             # and the odd one never fetched, in a playlist that's otherwise here
        part = {s["title"]: sum(t["id"] in here for t in s["tracks"]) >= len(s["tracks"]) / 2 for s in all_signals()}
        todo += [i for i in h["items"] if i["kind"] == "waiting" and part.get(i["playlist"])]
        for i in todo:
            if i["kind"] == "damaged":
                set_aside(i["id"])
        by_list = {}
        for i in todo:
            by_list.setdefault(i["playlist"], []).append({"id": i["id"], "label": i["label"]})
        for title, tracks in by_list.items():
            start_downloads({"signal": title, "tracks": tracks, "force": True})
        health_job["autofixed"] = len(todo)
        if internet():
            learn_titles()
        wrong = [i for i in wrong_songs() if i["kind"] == "wrong" and not i.get("tried")]
        if wrong and internet() and (find_ytdlp() or use_lib()):
            fix_wrong(wrong)
    except Exception as e:
        print(f"Library check: {e}")


def redownload(data):
    """The player couldn't play a file. Look at the file first: if it's sound, leave it alone; if it isn't, fetch
    a new copy and only then let the old one go."""
    vid = str(data.get("id") or "")
    p = local_path(local_files()[vid]) if vid in local_files() else None
    if p and p.is_file():
        good = file_plays(p)
        if good is not False:
            return {"fine": True, "message": "The file is there and looks sound, so it wasn't touched."}
        if not set_aside(vid):
            return {"kept": True, "message": "The file is damaged. A new copy can be fetched when you're online."}
    return start_downloads({"signal": clean(data.get("playlist"), 200) or "Library", "tracks": [{"id": vid, "label": clean(data.get("label"), 200)}], "force": True})


# ---------------- export: playlists and albums as M3U, for any other player
def export_m3u(data):
    have = local_files()
    def lines_for(title, rows):
        out = ["#EXTM3U", f"#PLAYLIST:{title}"]
        for vid, label in rows:
            p = local_path(have[vid]) if vid in have else None
            out.append(f"#EXTINF:-1,{label.replace(' — ', ' - ')}")
            out.append(str(p) if p else f"https://www.youtube.com/watch?v={vid}")
        return "\n".join(out) + "\n"
    what = data.get("what")
    files = []
    if what == "album":
        a = next((x for x in my_albums() if x["key"] == data.get("key")), None)
        if not a:
            raise ValueError("That album isn't in your library.")
        files.append((f"{a.get('artist', '')} - {a.get('title', '')}", lines_for(a.get("title", ""), [(t["id"], f"{t.get('artist', a.get('artist', ''))} — {t['title']}") for t in a["tracks"] if t.get("id")])))
    else:
        sigs = all_signals() if what == "all" else [parse(signal_path(data.get("file")))]
        for s in sigs:
            rows = ([(s["sourceId"], s["source"])] if s["sourceId"] else []) + [(t["id"], t["label"]) for t in s["tracks"] if not t["removed"] and not t["pending"]]
            files.append((s["title"], lines_for(s["title"], rows)))
    folder = (Path(os.environ.get("CURATOR_MUSIC") or DATA).parent / "Shared") if ANDROID else Path.home() / "Downloads"
    if what == "all":
        folder = folder / "Curator playlists"
    folder.mkdir(parents=True, exist_ok=True)
    paths = []
    for title, text in files:
        p = folder / (re.sub(r'[\\/:*?"<>|]+', "", title).strip() or "playlist")
        p = p.with_name(p.name + ".m3u8")
        p.write_text(text, encoding="utf-8")
        paths.append(str(p))
    return {"folder": str(folder), "files": paths, "count": len(paths)}


def shared_picture(label, vid, big, _kept={}):
    """A song's cover as text that fits inside a page; "" if there isn't one to be had."""
    artist, _, title = label.partition(" — ")
    if not title:
        artist, title = "", label
    try:
        url = album_art(artist, title, vid if re.fullmatch(r"[\w-]{11}", str(vid or "")) else "")
    except Exception:
        url = ""
    if not url:
        return ""
    px = 500 if big else 250
    url = re.sub(r"\d+x\d+bb", f"{px + 100}x{px + 100}bb" if big else "200x200bb", url)
    url = re.sub(r"/\d+x\d+-000000-80-0-0\.jpg$", f"/{px}x{px}-000000-80-0-0.jpg", url)
    name_cover(url, artist, title)
    if url not in _kept:
        try:
            m = re.match(r"/api/cover\?f=([0-9a-f]{16}\.(?:jpg|png|webp|gif))$", url)
            if m:
                data, ctype = (COVERS / m.group(1)).read_bytes(), mimetypes.guess_type(m.group(1))[0] or "image/jpeg"
            else:
                data, ctype = cover_for(url)
            if not str(ctype).startswith("image/"):
                return ""
            if len(_kept) > 80:
                _kept.clear()
            _kept[url] = f"data:{ctype.split(';')[0]};base64," + base64.b64encode(data).decode("ascii")
        except Exception:
            return ""
    return _kept[url]


_pages = set()


def share_page(d):
    """One playlist as a web page in a single file (sharepage.py): {"preview": true} gives the page itself,
    otherwise it's saved to Downloads (on the phone, handed to the share sheet)."""
    if d.get("show"):                                  # open the folder with the file picked out
        p = str(d["show"])
        if p in _pages and os.name == "nt" and os.path.isfile(p):
            subprocess.Popen(["explorer", "/select,", p])
        return {"ok": True}
    s = parse(signal_path(d.get("file")))
    from concurrent.futures import ThreadPoolExecutor
    lead = s["mix"][0] if s["mix"] else s["source"]
    songs = [(lead, s["sourceId"], True), (lead, s["sourceId"], False)] + \
            [(t["label"], t["id"], False) for t in s["tracks"] if not t["removed"] and not t["pending"]]
    with ThreadPoolExecutor(6) as ex:
        got = dict(zip(songs, ex.map(lambda x: shared_picture(*x), songs)))
    text = curator_sharepage.build(s, lambda *k: got.get(k, ""), curator_extras.share_code(s), hearts=d.get("hearts", True),
                                   comments=d.get("comments", True), why=d.get("why", True))
    missing = sum(1 for k, v in got.items() if not k[2] and not v)
    if d.get("preview"):
        return {"html": text, "missing": missing}
    folder = (Path(os.environ.get("CURATOR_MUSIC") or DATA).parent / "Shared") if ANDROID else Path.home() / "Downloads"
    folder.mkdir(parents=True, exist_ok=True)
    title = re.sub(r"\s+\d{3}$", "", s["title"]) if s["signal"] else s["title"]
    name = re.sub(r"[^\w .()-]+", "", title).strip(" .") or "playlist"
    p, i = folder / f"{name}.html", 2
    while p.exists() and str(p) not in _pages:         # never over a file this didn't make
        p, i = folder / f"{name} ({i}).html", i + 1
    p.write_text(text, encoding="utf-8")
    _pages.add(str(p))
    return {"path": str(p), "folder": str(folder), "name": p.name, "size": len(text.encode("utf-8")), "missing": missing}


def download_state():
    with job_lock:
        st = dict(job)
        st["active"] = {k: round(v) for k, v in active.items()}            # YouTube ID -> percent
        st["queued"] = len(dl_queue)
    st.pop("labels", None)
    return dict(st, local=local_files(), failures=failures())


# ---------------- albums: whole albums by an artist, found on Deezer, matched on YouTube, saved in the library
# Each album lives in <library>/Albums/<Artist>/<Album (Year)>/, with album.json beside its tracks.
album_jobs = {}                       # Deezer album id -> {"stage", "done", "total", "error"}
album_lock = threading.Lock()


def albums_root():
    return library() / "Albums"


def dz():
    return curator_engine.Deezer(DATA / "cache" / "deezer")


def album_artists(q):
    """Artists matching what you typed, best first."""
    q = clean(q, 120)
    if len(q) < 2:
        return []
    out = []
    for a in dz().data("/search/artist", q=q, limit=8):
        out.append({"id": a.get("id"), "name": a.get("name", ""), "picture": a.get("picture_medium", ""),
                    "fans": a.get("nb_fan", 0), "albums": a.get("nb_album", 0)})
    return out


def artist_page(name):
    """An artist by name: their picture, best-known songs (with previews) and albums. An act of several is looked up
    whole first, then by its first name; "others" are the rest."""
    name = clean(name, 120)
    if not name:
        raise ValueError("Which artist?")
    parts = [p.strip() for p in matching.SPLIT.split(name) if len(p.strip()) > 1]
    hit = None
    for want in dict.fromkeys([name] + parts):
        key = re.sub(r"^the ", "", matching.fold(want))
        same = [a for a in album_artists(want) if re.sub(r"^the ", "", matching.fold(a["name"])) == key]
        if same:
            hit = max(same, key=lambda a: a["fans"])     # namesakes: the one people know
            break
    out = {"name": hit["name"] if hit else name, "asked": name, "others": [p for p in parts if len(parts) > 1 and (not hit or matching.fold(p) != matching.fold(hit["name"]))],
           "id": 0, "picture": "", "top": [], "albums": []}
    if not hit:
        return out
    out.update(id=hit["id"], picture=hit["picture"], albums=album_list(hit["id"]))
    try:                                                 # fetched fresh: the preview links expire
        rows = (dz()._fetch(f"https://api.deezer.com/artist/{hit['id']}/top?limit=10") or {}).get("data") or []
        out["top"] = [{"title": t.get("title", ""), "duration": t.get("duration", 0), "preview": t.get("preview", ""),
                       "cover": (t.get("album") or {}).get("cover_medium", "")} for t in rows]
    except Exception:
        pass
    return out


def album_list(artist_id):
    """An artist's albums and EPs, newest first, without the duplicates (deluxe, clean, regional)."""
    rows = dz().data(f"/artist/{int(artist_id)}/albums", limit=200)
    mine = {a["deezer"]: a for a in my_albums()}
    seen, out = set(), []
    for a in sorted(rows, key=lambda a: a.get("release_date") or "", reverse=False):
        if a.get("record_type") not in ("album", "ep"):
            continue
        key = re.sub(r"\s*[\(\[].*?(deluxe|edition|remaster|expanded|version|anniversary|bonus).*?[\)\]]", "", a.get("title", ""), flags=re.I).strip().lower()
        if key in seen:
            continue
        seen.add(key)
        have = mine.get(a.get("id"))
        out.append({"id": a.get("id"), "title": a.get("title", ""), "year": (a.get("release_date") or "")[:4],
                    "type": a.get("record_type"), "cover": a.get("cover_xl") or a.get("cover_big") or a.get("cover_medium", ""),
                    "coverSmall": a.get("cover_medium", ""), "have": bool(have), "key": have["key"] if have else ""})
    out.reverse()
    return out


def yt_candidates(query, n=5):
    """[(id, channel, title, seconds)] from a YouTube search, without opening each video."""
    target = f"ytsearch{n}:{query}"
    if use_lib():
        import yt_dlp
        with yt_dlp.YoutubeDL({"quiet": True, "no_warnings": True, "extract_flat": "in_playlist", "skip_download": True}) as y:
            info = y.extract_info(target, download=False) or {}
        return [(e["id"], e.get("channel") or e.get("uploader") or "", e.get("title") or "", e.get("duration") or 0)
                for e in info.get("entries") or [] if e and e.get("id")]
    exe = find_ytdlp()
    if not exe:
        raise ValueError("The downloader (yt-dlp) is missing from the Curator's bin folder.")
    r = subprocess.run(ytdlp_base() + ["--no-warnings", "--flat-playlist", "--encoding", "utf-8", "--print",
                        "%(id)s\t%(channel,uploader)s\t%(title)s\t%(duration)s", target],
                       capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=90, creationflags=NO_WINDOW)
    out = []
    for l in r.stdout.splitlines():
        p = l.split("\t")
        if len(p) >= 4 and re.fullmatch(r"[\w-]{11}", p[0]):
            try:
                d = float(p[3])
            except ValueError:
                d = 0
            out.append((p[0], p[1], p[2], d))
    return out


def song_length(artist, title):
    """How long the record is, from Deezer; 0 when it isn't there. Tells the song from its namesakes and hour-long mixes."""
    try:
        q = urllib.parse.quote(f'artist:"{matching.artist_names(artist)[0]}" track:"{matching.core(title)}"')
        for r in (dz().get(f"/search?q={q}&limit=5") or {}).get("data") or []:
            if matching.core(r.get("title")) == matching.core(title) and matching.artist_in(artist, (r.get("artist") or {}).get("name", "")) \
                    and not (matching.OTHER.search(r.get("title", "")) and not matching.OTHER.search(title)):
                return int(r.get("duration") or 0)
    except Exception:
        pass
    return 0


def find_uploads(artist, title, seconds=0, strict=False, exclude=(), n=8):
    """What YouTube has for a song, best first, each with why it isn't the song ("" when it is)."""
    seconds, found = seconds or song_length(artist, title), []
    for q in (f"{artist} {title}", f"{artist} {title} topic audio", f'"{title}" "{artist}"'):
        found += yt_candidates(q, n)
        ranked = matching.rank(artist, title, seconds, found, strict, exclude)
        if ranked and not ranked[0][5] and ranked[0][4] < 25:
            break
    return ranked


def match_track(artist, title, seconds, taken=()):
    """The YouTube upload that is this album track, or None: title, artist and length must all fit."""
    best = next((r for r in find_uploads(artist, title, seconds, True, taken) if not r[5]), None)
    return (best[0] if best else None), bool(best)


# ---------------- is each file the song it says it is?
SONG_CHECKS = DATA / "song-checks.json"        # vid -> {"ok": true} (you said it's right, or picked it yourself) / {"tried": when}
_tags, _swap = {}, {}                           # path -> (stamp, tags) ; new id -> the wrong one it replaces


def tags_of(p):
    st = p.stat()
    stamp = (st.st_size, st.st_mtime_ns)
    if _tags.get(str(p), (None,))[0] != stamp:
        _tags[str(p)] = (stamp, matching.file_tags(p))
    return _tags[str(p)][1]


@store.locked
def mark_song(vid, **kw):
    c = read_json(SONG_CHECKS, {})
    c[vid] = dict(c.get(vid) or {}, **kw)
    store.write_json(SONG_CHECKS, c)


def title_online(vid):
    """A video's title and channel, from YouTube itself, for files that don't carry them (every song on the phone)."""
    url = "https://www.youtube.com/oembed?format=json&url=" + urllib.parse.quote(f"https://www.youtube.com/watch?v={vid}", safe="")
    with net_open(urllib.request.Request(url, headers={"User-Agent": UA}), timeout=12) as r:
        d = json.loads(r.read(100_000).decode("utf-8"))
    return {"title": str(d.get("title") or "")[:200], "artist": str(d.get("author_name") or "")[:120]}


def learn_titles(limit=400):
    """Look up what the untitled files are, once each, a few a second, so they can be checked too."""
    have, checks, n = local_files(), read_json(SONG_CHECKS, {}), 0
    for vid in list(have):
        if n >= limit or not re.fullmatch(r"[\w-]{11}", vid):
            continue
        p = local_path(have[vid])
        c = checks.get(vid) or {}
        if c.get("title") or c.get("untitled") or not p or not p.is_file() or tags_of(p).get("title"):
            continue
        n += 1
        try:
            mark_song(vid, **title_online(vid))
        except urllib.error.HTTPError:
            mark_song(vid, untitled=True)              # private or gone: nothing to learn
        except Exception as e:
            print(f"Song titles: {e}")
            break                                       # offline: another day
        time.sleep(.3)
    return n


def wrong_songs():
    """Songs whose file is something else, by what the file itself says: in playlists, their seeds, and albums."""
    have, checks, out, seen = local_files(), read_json(SONG_CHECKS, {}), [], set()
    rows = []
    for s in all_signals():
        if s["sourceId"] and s["source"]:
            rows.append((s["sourceId"], s["source"], 0, {"file": s["file"], "playlist": s["title"]}))
        rows += [(t["id"], t["label"], 0, {"file": s["file"], "playlist": s["title"]}) for t in s["tracks"] if not t["removed"] and not t["pending"]]
    for a in my_albums():
        rows += [(t["id"], f"{t.get('artist') or a.get('artist', '')} — {t['title']}", t.get("duration") or 0,
                  {"album": a["key"], "n": t["n"], "playlist": a.get("title", "")}) for t in a["tracks"] if t.get("id")]
    for vid, label, seconds, where in rows:
        if vid not in have or (checks.get(vid) or {}).get("ok") or (vid, label) in seen:
            continue
        seen.add((vid, label))
        try:
            tags = dict(tags_of(local_path(have[vid])))
            c = checks.get(vid) or {}
            if not tags.get("title") and c.get("title"):
                tags.update(title=c["title"], artist=c.get("artist", ""))
            kind, why = matching.looks_wrong(label, tags, seconds)
            if not kind and matching.other_recording(label, tags.get("title")):
                kind, why = "version", tags["title"]
        except (OSError, AttributeError):
            continue
        if kind:
            out.append(dict(where, id=vid, label=label, kind=kind, why=why, seconds=seconds, tried=(checks.get(vid) or {}).get("tried", "")))
    return out


def song_options(data):
    """Uploads to choose from for "Not the right song?"."""
    artist, title = matching.split_label(clean(data.get("label"), 200))
    ranked = find_uploads(artist, title, int(data.get("seconds") or 0), False, (str(data.get("id") or ""),))
    return {"options": [{"id": r[0], "channel": r[1], "title": r[2], "seconds": int(r[3] or 0), "why": r[5]} for r in ranked[:8]]}


def right_song(data):
    """Put the right upload in place of a wrong one, everywhere it's used under this name: playlists, seeds and albums.
    {"id", "label", "new"}: new is an id or a link you picked; without it the best match is looked up."""
    old, label = str(data.get("id") or ""), clean(data.get("label"), 200)
    m = ID_RE.search(str(data.get("new") or "")) or re.fullmatch(r"([\w-]{11})", str(data.get("new") or ""))
    new = m.group(1) if m else ""
    if data.get("new") and not new:
        raise ValueError("That isn't a YouTube link.")
    if data.get("ok"):
        mark_song(old, ok=True)
        return {"ok": True}
    if not new:
        artist, title = matching.split_label(label)
        r = next((r for r in find_uploads(artist, title, int(data.get("seconds") or 0), bool(data.get("seconds")), (old,))
                  if not r[5] and not (data.get("record") and matching.other_recording(label, r[2]))), None)
        if not r:
            if data.get("record"):
                raise ValueError("Only other recordings of it turned up.")
            raise ValueError("YouTube doesn't seem to have it. If you know a link, paste it.")
        new = r[0]
    else:
        mark_song(new, ok=True)
    if new == old:
        raise ValueError("That's the same video.")
    where, places = "", 0
    with store.NOTES:
        for s in all_signals():
            hit = s["sourceId"] == old and s["source"] == label
            if not hit and not any(t["id"] == old and t["label"] == label for t in s["tracks"]):
                continue
            if any(t["id"] == new for t in s["tracks"]):
                continue                                # it's already here in its own right
            path = SIGNALS / s["file"]
            store.write(path, store.read(path).replace(f"watch?v={old})", f"watch?v={new})"))
            if hit:
                set_front(path, "source_id", new)
            fresh = parse(path)
            if fresh.get("playlistUrl"):
                set_front(path, "youtube_playlist", fresh["playlistUrl"])
            where, places = where or s["title"], places + 1
    album = None
    for a in my_albums(True):
        for t in a["tracks"]:
            if t.get("id") == old and f"{t.get('artist') or a.get('artist', '')} — {t['title']}" == label:
                man_path = library() / a["key"] / "album.json"
                man = read_json(man_path, {})
                for x in man.get("tracks", []):
                    if x.get("id") == old and x["n"] == t["n"]:
                        x["id"], x["sure"], places = new, True, places + 1
                store.write_json(man_path, man, keep=False)
                album = (a["key"], t)
    if not places:
        raise ValueError("That song isn't in a playlist or album any more.")
    _swap[new] = old
    set_failure(new, "")
    if new in local_files():
        drop_swapped(new)
        dl = {"message": "Already in your library"}
    elif album:
        queue_album_track(new, f"{album[1]['n']:02d} {album[1]['title']}", label, album[0])
        dl = dict(job)
    else:
        dl = start_downloads({"signal": where, "tracks": [{"id": new, "label": label}], "force": True})
    return {"id": new, "old": old, "label": label, "places": places, "download": dl}


def drop_swapped(new):
    """The right song is here: the wrong file goes, unless something else still uses it."""
    old = _swap.pop(new, "")
    if not old or old not in local_files():
        return
    used = used_songs()
    p = local_path(local_files()[old])
    if old not in used and p and p.is_file():
        for x in (p, p.with_suffix(".lrc")):
            try:
                x.unlink()
            except OSError:
                pass


def find_records(data=None):
    """Swap concert and TV recordings for the record itself, where YouTube has it. The rest stay as they are."""
    items = [i for i in wrong_songs() if i["kind"] == "version"]
    if health_job["running"] or not items:
        return library_health()
    health_job.update(running=True, done=0, total=len(items), message="Finding the records…")
    def run():
        kept = []
        try:
            for i in items:
                try:
                    right_song({"id": i["id"], "label": i["label"], "seconds": i.get("seconds") or 0, "record": True})
                except Exception as e:
                    kept.append(i["label"])
                    print(f"Record for {i['label']}: {e}")
                health_job["done"] += 1
            health_job["message"] = "Done." + (f" Kept as they are: {', '.join(kept)}." if kept else "")
        finally:
            health_job["running"] = False
    threading.Thread(target=run, daemon=True).start()
    return library_health()


def fix_wrong(items):
    """Find the right song for each; (fixed, not found). Each is tried by itself once: after that it's yours to pick."""
    fixed, lost = 0, []
    for i in items:
        try:
            right_song({"id": i["id"], "label": i["label"], "seconds": i.get("seconds") or 0})
            fixed += 1
        except Exception as e:
            lost.append(i["label"])
            print(f"Right song for {i['label']}: {e}")
        mark_song(i["id"], tried=datetime.now().isoformat(timespec="seconds"))
    return fixed, lost


def album_folder(artist, title, year):
    return "Albums/" + safe_file(artist)[:60] + "/" + safe_file(f"{title} ({year})" if year else title)[:90]


def get_album(data):
    """Start fetching a whole album: read it from Deezer, match each track on YouTube, then download them in order."""
    aid = int(data.get("id") or 0)
    if not aid:
        raise ValueError("Which album?")
    if not find_ytdlp() and not use_lib():
        raise ValueError("The downloader (yt-dlp) is missing from the Curator's bin folder.")
    with album_lock:
        if aid in album_jobs and not album_jobs[aid].get("finished"):
            return dict(album_jobs[aid])
        album_jobs[aid] = {"stage": "Reading the album", "done": 0, "total": 0, "error": ""}
    threading.Thread(target=_get_album, args=(aid, profile_now()), daemon=True).start()
    return dict(album_jobs[aid])


def album_preview(aid):
    """An album's songs with Deezer's 30-second previews, fetched fresh because the preview links expire."""
    aid = int(aid)
    a = dz()._fetch(f"https://api.deezer.com/album/{aid}")
    if not a or a.get("error"):
        raise ValueError("Deezer doesn't know that album.")
    rows = (a.get("tracks") or {}).get("data") or []
    return {"id": aid, "title": a.get("title", ""), "artist": (a.get("artist") or {}).get("name", ""),
            "year": (a.get("release_date") or "")[:4], "cover": a.get("cover_xl") or a.get("cover_big") or "",
            "tracks": [{"n": i, "title": t.get("title", ""), "duration": t.get("duration", 0), "preview": t.get("preview", "")}
                       for i, t in enumerate(rows, 1)]}


def _get_album(aid, pid):
    def state(**kw):
        with album_lock:
            album_jobs[aid].update(**kw)
    try:
        a = dz().get(f"/album/{aid}")
        if not a or a.get("error"):
            raise ValueError("Deezer doesn't know that album.")
        artist = (a.get("artist") or {}).get("name", "")
        year = (a.get("release_date") or "")[:4]
        rows = (a.get("tracks") or {}).get("data") or []
        folder = album_folder(artist, a.get("title", ""), year)
        dest = library() / folder
        dest.mkdir(parents=True, exist_ok=True)
        man_path = dest / "album.json"
        old = read_json(man_path, {})
        known = {(t["n"]): t for t in old.get("tracks", []) if t.get("id")}
        man = {"deezer": aid, "artist": artist, "title": a.get("title", ""), "year": year, **({"first": old["first"]} if "first" in old else {}), "type": a.get("record_type", ""),
               "cover": a.get("cover_xl") or a.get("cover_big") or "", "label": a.get("label", ""),
               "added": old.get("added") or datetime.now().isoformat(timespec="seconds"), "tracks": [],
               "owners": list(dict.fromkeys((album_owners(old) if old.get("tracks") else []) + [pid]))}
        for i, t in enumerate(rows, 1):
            man["tracks"].append({"n": i, "title": t.get("title", ""), "artist": (t.get("artist") or {}).get("name", artist),
                                  "duration": t.get("duration", 0), "id": known.get(i, {}).get("id", ""),
                                  "sure": known.get(i, {}).get("sure", True),
                                  **{k: known[i][k] for k in ("feel", "feels") if known.get(i, {}).get(k)}})       # hearts outlive a second try
        store.write_json(man_path, man, keep=False)
        state(stage="Finding the songs on YouTube", total=len(rows), key=folder)
        taken = set()
        for t in man["tracks"]:
            if not t["id"]:
                try:
                    t["id"], t["sure"] = match_track(t["artist"], t["title"], t["duration"], taken)
                except Exception:
                    t["id"] = ""
                t["id"] = t["id"] or ""
                store.write_json(man_path, man, keep=False)
            if t["id"]:
                taken.add(t["id"])
                queue_album_track(t["id"], f"{t['n']:02d} {t['title']}", f"{t['artist']} — {t['title']}", folder)
            state(done=t["n"])
        missing = [t["title"] for t in man["tracks"] if not t["id"]]
        state(stage="Downloading", finished=True, error=("Couldn't find on YouTube: " + ", ".join(missing)) if missing else "")
        threading.Thread(target=album_years, daemon=True).start()
    except Exception as e:
        state(stage="", finished=True, error=str(e) or "Something went wrong.")


def queue_album_track(vid, file_label, label, folder):
    if vid in local_files():
        return
    with job_lock:
        if vid in queue_ids:
            return
        if not job["running"]:
            job.update(running=True, total=0, done=0, current="", pct=0, failed=[], message="", log="", need="", labels={})
        job["total"] += 1
        queue_ids.add(vid); job["labels"][vid] = label
        dl_queue.append((vid, file_label, folder))
        dl_wake.notify_all()


def my_albums(everyone=False):
    """This profile's albums, with where each track is (or how its download is going)."""
    root, pid = albums_root(), profile_now()
    if not root.is_dir():
        return []
    local, bad = local_files(), failures()
    with job_lock:
        busy, pct = set(queue_ids), dict(active)
    with album_lock:
        jobs = {k: dict(v) for k, v in album_jobs.items()}
    out, feels = [], feel_map()
    for man_path in root.glob("*/*/album.json"):
        m = read_json(man_path, {})
        if not m.get("tracks") or not (everyone or pid in album_owners(m)):
            continue
        key = man_path.parent.relative_to(library()).as_posix()
        j = jobs.get(m.get("deezer"), {})
        for t in m["tracks"]:
            t["local"] = local.get(t["id"], "") if t.get("id") else ""
            t.pop("feels", None)
            t["feel"] = feels.get(t.get("id")) or feels.get("n:" + song_key(f"{t.get('artist') or m.get('artist', '')} — {t['title']}"), "")
            t["state"] = ("here" if t["local"] else "downloading" if t.get("id") in pct else "queued" if t.get("id") in busy
                          else "failed" if t.get("id") in bad else "missing" if t.get("id")
                          else "finding" if j and not j.get("finished") else "notfound")
        name_cover(m.get("cover"), m.get("artist", ""), m["tracks"][0]["title"], m.get("title", ""))
        m.update(key=key, year=m.get("first") or m.get("year", ""), have=sum(1 for t in m["tracks"] if t["local"]), job=j,
                 busy=bool(j and not j.get("finished")) or any(t["state"] in ("downloading", "queued") for t in m["tracks"]))
        out.append(m)
    out.sort(key=lambda m: m.get("added", ""), reverse=True)
    return out


@store.locked
def album_feel(data):
    """A heart or thumb on an album song, kept in the album's own album.json."""
    key = str(data.get("key") or "")
    man = (library() / key / "album.json").resolve()
    if albums_root().resolve() not in man.parents or not man.is_file():
        raise ValueError("That album isn't in your library.")
    m = read_json(man, {})
    feel = data.get("feel") if data.get("feel") in ("love", "up", "down") else ""
    for t in m.get("tracks", []):
        if t.get("id") == data.get("id"):
            set_track_feel(t, profile_now(), feel)
    store.write_json(man, m, keep=False)
    t = next((t for t in m.get("tracks", []) if t.get("id") == data.get("id")), None)
    if t:
        spread_feel(t["id"], f"{t.get('artist') or m.get('artist', '')} — {t['title']}", feel)
    return {"ok": True}


def delete_album(data):
    """Delete an album and its songs from the library (songs also in a playlist are kept)."""
    key = str(data.get("key") or "")
    folder = (library() / key).resolve()
    if albums_root().resolve() not in folder.parents or not (folder / "album.json").is_file():
        raise ValueError("That album isn't in your library.")
    m, me = read_json(folder / "album.json", {}), profile_now()
    others = [p for p in album_owners(m) if p != me and p in profiles_data()["profiles"]]
    if others:                                      # it's in another profile too: it only leaves this one
        store.write_json(folder / "album.json", dict(m, owners=others), keep=False)
        return {"ok": True, "kept": len(m.get("tracks", []))}
    store.write_json(folder / "album.json", dict(m, tracks=[]), keep=False)      # its own list no longer counts as using them
    keep, kept = used_songs(), 0
    for p in folder.iterdir():
        m = LOCAL_RE.search(p.name)
        if m and m.group(1) in keep:                # a playlist uses it: move it to the library's top folder
            try:
                shutil.move(str(p), str(library() / p.name)); kept += 1
            except OSError:
                pass
    shutil.rmtree(folder, ignore_errors=True)
    try:
        folder.parent.rmdir()                       # the artist's folder, if that was their only album
    except OSError:
        pass
    return {"ok": True, "kept": kept}


def retry_album(data):
    """Try an album's missing tracks again: find the ones YouTube didn't give, re-download the ones that failed."""
    m = next((a for a in my_albums() if a["key"] == data.get("key")), None)
    if not m:
        raise ValueError("That album isn't in your library.")
    for t in m["tracks"]:
        if t.get("id") and t["state"] == "failed":
            set_failure(t["id"], "")
    with album_lock:
        album_jobs.pop(m["deezer"], None)
    return get_album({"id": m["deezer"]})


def load_signals():
    if not SIGNALS.is_dir():
        return []
    local = local_files()
    out = parse_all(SIGNALS)
    out.sort(key=lambda s: (s["signal"] or 9999, s["title"].lower()))
    songs, lists = listening_stats()
    feels = feel_map()
    for s in out:
        s["sourceLocal"] = local.get(s["sourceId"], "")
        s["sourceStats"] = songs.get(s["sourceId"], {})
        s["stats"] = lists.get(s["file"], {})
        feel_shown(s, feels)
        for t in s["tracks"]:
            t["local"] = local.get(t["id"], "")
            t["stats"] = songs.get(t["id"], {})
    return out


# ---------------- listening: what you actually do with each song, kept for the taste model
LISTENS = DATA / "listening.jsonl"     # one line per event; never rewritten, only added to
LISTEN_EVENTS = {
    "play",      # listened long enough to count: half the song, or 4 minutes (the Last.fm rule)
    "complete",  # heard to the end
    "skip",      # the Skip button
    "next",      # moved on with Next before it counted as a play
    "rewind",    # jumped back to hear a part again
    "replay",    # started it again from the top
    "leave",     # moved on part-way after it had counted as a play (not a skip)
    "louder",    # you turned it up while it played
}
HOW = {"picked", "auto", "stepped"}   # you chose it / it came on next / Next, Skip or a thumbs down moved to it
listen_lock = threading.Lock()


def listen(data):
    event = str(data.get("event", ""))
    if event not in LISTEN_EVENTS:
        raise ValueError("Unknown event")
    album = str(data.get("file") or "").startswith("album:")
    path = None if album else signal_path(data.get("file"))
    num_or_none = lambda v: round(float(v), 1) if isinstance(v, (int, float)) and v >= 0 else None
    row = {"ts": datetime.now().isoformat(timespec="seconds"), "event": event,
           "file": clean(data.get("file"), 300) if album else rel_name(path),
           "pl": None if album or not path else note_uid(path),
           "id": clean(data.get("id"), 80), "label": clean(data.get("label"), 200),
           "at": num_or_none(data.get("at")), "from": num_or_none(data.get("from")),
           "dur": num_or_none(data.get("dur")), "listened": num_or_none(data.get("listened")),
           "source": bool(data.get("source")),
           "how": data.get("how") if data.get("how") in HOW else "",
           "vol": round(float(data["vol"]), 2) if isinstance(data.get("vol"), (int, float)) else None}
    with listen_lock:
        store.append_rows(LISTENS, [row])
    schedule_taste_update()
    if event == "play":              # heard half the song, or four minutes: it counts on Last.fm too
        try:
            LASTFM.scrobble(row["label"], time.time() - (row["listened"] or 0), row["dur"])
        except Exception:
            pass
    if event == "play" and path and path.is_file():     # the note's own play count, so it shows in Obsidian too
        try:                         # (outside the log's lock: a note is never waited for while holding the log)
            with store.NOTES:        # counted here, once it's this play's turn, so a slower one can't put back an older count
                with listen_lock:
                    plays = sum(1 for r in read_listens() if r.get("file") == row["file"] and r.get("event") == "play")
                set_front(path, "plays", plays)
                set_front(path, "last_played", date.today().isoformat())
        except Exception as e:
            print("Couldn't write the play count:", e)
    return {"ok": True}


def fix_listen_log():
    """Every play in the listening log tied to its playlist's uid, under the playlist's current name, and each
    note's plays: count brought in line with the log."""
    with listen_lock:
        if not LISTENS.is_file():
            return
        rows = store.read_rows(LISTENS)
        if curator_sync.fix_listen_rows(rows, SIGNALS):
            store.write_rows(LISTENS, rows)
        count = {}
        for r in rows:
            if isinstance(r, dict) and r.get("event") == "play" and r.get("file"):
                count[r["file"]] = count.get(r["file"], 0) + 1
    for p in list(SIGNALS.glob("*.md")) + list((SIGNALS / RADIO).glob("*.md")):
        try:
            text = store.read(p)
            m = re.search(r"^plays:\s*(\d+)", text, re.M)
            n = count.get(rel_name(p), 0)
            if n and (not m or int(m.group(1)) != n):
                set_front(p, "plays", n)
        except (OSError, ValueError):
            pass


def read_listens():
    try:
        return store.read_rows(LISTENS)
    except OSError:
        return []


def part_of_day(ts):
    try:
        h = int(ts[11:13])
    except (ValueError, TypeError):
        return ""
    return "morning" if 5 <= h < 12 else "afternoon" if h < 17 else "evening" if h < 22 else "night"


def skip_phase(r):
    at, dur = r.get("at"), r.get("dur")
    if at is None or not dur:
        return ""
    return "intro" if at < 30 or at / dur < .2 else "end" if at / dur > .7 else "middle"


RETURN_GAP_H = 20     # a play this long after the last one counts as coming back to it


def listening_stats():
    """Per song (by YouTube ID, across playlists) and per playlist."""
    songs, lists, last_play = {}, {}, {}
    for r in read_listens():
        e, ts = r.get("event"), r.get("ts", "")
        is_return = False
        if e == "play" and r.get("id"):
            prev = last_play.get(r["id"])
            try:
                is_return = bool(prev) and (datetime.fromisoformat(ts) - datetime.fromisoformat(prev)).total_seconds() >= RETURN_GAP_H * 3600
            except ValueError:
                pass
            last_play[r["id"]] = ts
        for key, bucket in ((r.get("id"), songs), (r.get("file"), lists)):
            if not key:
                continue
            st = bucket.setdefault(key, {"plays": 0, "complete": 0, "skips": 0, "rewinds": 0, "replays": 0,
                                         "minutes": 0.0, "last": "", "picked": 0, "auto": 0, "returns": 0,
                                         "louder": 0, "skipAt": {}, "when": {}, "early": 0})
            if e == "play":
                st["plays"] += 1
                if r.get("how") in ("picked", "auto"):
                    st[r["how"]] += 1
                st["returns"] += is_return
                part = part_of_day(ts)
                if part:
                    st["when"][part] = st["when"].get(part, 0) + 1
            elif e == "complete":
                st["complete"] += 1
            elif e == "skip":                    # only the Skip button counts as a skip;
                st["skips"] += 1                    # moving on any other way says nothing against the song
                ph = skip_phase(r)
                if ph:
                    st["skipAt"][ph] = st["skipAt"].get(ph, 0) + 1
            elif e == "next" and (r.get("listened") or 0) < 30:
                st["early"] += 1                    # moved on within half a minute: not held against the song elsewhere
            elif e == "rewind":
                st["rewinds"] += 1
            elif e == "replay":
                st["replays"] += 1
            elif e == "louder":
                st["louder"] += 1
            if e in ("complete", "skip", "next", "leave") and r.get("listened"):
                st["minutes"] = round(st["minutes"] + r["listened"] / 60, 1)
            st["last"] = max(st["last"], ts)
    return songs, lists


# ---------------- what the listening says, written into the taste model note
TASTE_NOTE = "Taste model (learned).md"
MARK_A, MARK_B = "<!-- curator:listening -->", "<!-- /curator:listening -->"
BANDS = (("close", .3, 9), ("middle", -.3, .3), ("far", -9, -.3))
taste_timer = None


def band_of(score):
    if score is None:
        return ""
    return "close" if score >= .3 else "far" if score <= -.3 else "middle"


def insights():
    rows = read_listens()
    songs, _ = listening_stats()
    sigs = [s for s in parse_all(SIGNALS) if not s.get("private")]
    # distance bands: does the curator's far end land with you?
    bands = {b[0]: {"songs": 0, "heard": 0, "plays": 0, "complete": 0, "skips": 0, "loved": 0, "down": 0} for b in BANDS}
    for sg in sigs:
        for t in sg["tracks"]:
            b = band_of(t["curator"])
            if not b or t["removed"]:
                continue
            st, bd = songs.get(t["id"], {}), bands[b]
            bd["songs"] += 1
            bd["heard"] += bool(st.get("plays") or st.get("skips") or st.get("complete"))
            for k in ("plays", "complete", "skips"):
                bd[k] += st.get(k, 0)
            bd["loved"] += t["feel"] in ("love", "up")
            bd["down"] += t["feel"] == "down"
    plays = [r for r in rows if r.get("event") == "play"]
    skips = [r for r in rows if r.get("event") == "skip"]
    phases, parts = {}, {}
    for r in skips:
        ph = skip_phase(r)
        if ph:
            phases[ph] = phases.get(ph, 0) + 1
    for r in plays:
        pt = part_of_day(r.get("ts", ""))
        if pt:
            parts[pt] = parts.get(pt, 0) + 1
    labels = {r.get("id"): r.get("label") for r in rows}
    returned = sorted(((v["returns"], labels.get(k, k)) for k, v in songs.items() if v["returns"]), reverse=True)[:8]
    louder = sorted(((v["louder"], labels.get(k, k)) for k, v in songs.items() if v["louder"]), reverse=True)[:8]
    moments = {}
    for r in rows:
        if r.get("event") == "rewind" and r.get("at") is not None:
            key = (labels.get(r.get("id"), r.get("id")), int(r["at"]) // 5 * 5)
            moments[key] = moments.get(key, 0) + 1
    return {
        "events": len(rows), "plays": len(plays),
        "picked": sum(r.get("how") == "picked" for r in plays), "auto": sum(r.get("how") == "auto" for r in plays),
        "minutes": round(sum(v["minutes"] for v in songs.values()), 1),
        "skipPhases": phases, "partsOfDay": parts, "bands": bands,
        "returned": [{"label": l, "times": n} for n, l in returned],
        "louder": [{"label": l, "times": n} for n, l in louder],
        "moments": [{"label": k[0], "at": k[1], "times": n} for k, n in sorted(moments.items(), key=lambda x: -x[1])[:8]],
    }


def taste_section(i):
    mmss = lambda s: f"{s // 60}:{s % 60:02d}"
    order = lambda d, keys: " · ".join(f"{k} {d[k]}" for k in keys if d.get(k)) or "none yet"
    lines = [MARK_A, "## Your listening (updated automatically)", "",
             f"*Updated {datetime.now():%Y-%m-%d %H:%M} by the Curator, from {i['events']} listening events. "
             "Everything between the markers is rewritten; write your own notes above them.*", ""]
    hours = i["minutes"] / 60
    lines.append(f"- **Plays:** {i['plays']} ({i['picked']} you picked, {i['auto']} came on next) · "
                 + (f"{hours:.1f} hours" if hours >= 1 else f"{round(i['minutes'])} minutes"))
    lines.append("- **Came back to after a day or more:** "
                 + (", ".join(f"{r['label']} ({r['times']}×)" for r in i["returned"]) or "none yet"))
    lines.append("- **Where you skip:** " + order(i["skipPhases"], ("intro", "middle", "end")))
    lines.append("- **When you listen:** " + order(i["partsOfDay"], ("morning", "afternoon", "evening", "night")))
    lines.append("- **Turned up:** " + (", ".join(f"{r['label']} ({r['times']}×)" for r in i["louder"]) or "none yet"))
    lines.append("- **Moments you went back to:** "
                 + (", ".join(f"{m['label']} @{mmss(m['at'])} ({m['times']}×)" for m in i["moments"]) or "none yet"))
    lines += ["", "**Do the far picks land?** (by the curator's own score: close is 0.3 and up, far is −0.3 and below)", "",
              "| Distance | Songs | Heard | Plays | Finished | Skipped | ♥ or 👍 | 👎 |", "|---|---|---|---|---|---|---|---|"]
    for name, *_ in BANDS:
        b = i["bands"][name]
        lines.append(f"| {name} | {b['songs']} | {b['heard']} | {b['plays']} | {b['complete']} | {b['skips']} | {b['loved']} | {b['down']} |")
    lines.append(MARK_B)
    return "\n".join(lines)


def update_taste_note():
    try:
        learn_weights()
    except Exception as e:
        print("Self-tuning:", e)
    section = taste_section(insights())
    with store.NOTES:
        _write_taste(section)


def _write_taste(section):
    path = SIGNALS / TASTE_NOTE
    if not path.is_file():
        return
    try:
        text = store.read(path)
        if MARK_A in text and MARK_B in text:
            a, b = text.index(MARK_A), text.index(MARK_B) + len(MARK_B)
            new = text[:a] + section + text[b:]
        else:
            new = text.rstrip("\n") + "\n\n" + section + "\n"
        if new != text:
            store.write(path, new)
    except Exception as e:
        print("Couldn't update the taste note:", e)


MARK_T1, MARK_T2 = "<!-- threads:start -->", "<!-- threads:end -->"
THREAD_LINE = re.compile(r"^- \[( |x|X)\] \*\*(.+?)\*\*", re.M)


def muted_threads():
    """Threads you've unticked in the Taste model note: new signals stop following them."""
    try:
        text = store.read(SIGNALS / TASTE_NOTE)
    except OSError:
        return set()
    return {m.group(2).strip().lower() for m in THREAD_LINE.finditer(text) if m.group(1) == " "}


@store.locked
def write_threads(ths):
    """The threads the curator has learned, written into the Taste model note where you can see and untick them."""
    path = SIGNALS / TASTE_NOTE
    if not path.is_file():
        return
    muted = muted_threads()
    lines = [MARK_T1, "## Threads the curator follows", "",
             "What your favourite songs share, strongest first. New signals follow these; untick one (change `[x]` to "
             "`[ ]`) and they stop following it.", ""]
    for th in ths:
        if th.get("lean"):
            continue
        tags = ", ".join(t for t, _ in th["tags"])
        era = f"; {th['era'][0]}–{th['era'][1]}" if th.get("era") else ""
        lines.append(f"- [{' ' if th['name'].lower() in muted else 'x'}] **{th['name']}** — carried best by {th['anchor']}"
                     f" ({len(th.get('anchors') or [])} songs{era}); tags: {tags}")
    for name in sorted(muted - {th["name"].lower() for th in ths}):
        lines.append(f"- [ ] **{name}** — not among the strongest threads right now")
    lines.append(MARK_T2)
    section = "\n".join(lines)
    try:
        text = store.read(path)
        if MARK_T1 in text and MARK_T2 in text:
            a, b = text.index(MARK_T1), text.index(MARK_T2) + len(MARK_T2)
            new = text[:a] + section + text[b:]
        else:
            new = text.rstrip("\n") + "\n\n" + section + "\n"
        if new != text:
            store.write(path, new)
    except OSError as e:
        print("Couldn't write the threads:", e)


def threads_view():
    try:
        text = store.read(SIGNALS / TASTE_NOTE)
    except OSError:
        return {"threads": []}
    out = []
    if MARK_T1 in text:
        part = text[text.index(MARK_T1):text.index(MARK_T2) if MARK_T2 in text else len(text)]
        for line in part.splitlines():
            m = THREAD_LINE.match(line)
            if m:
                out.append({"name": m.group(2).strip(), "on": m.group(1) != " ", "about": line[m.end():].strip(" —")})
    return {"threads": out}


@store.locked
def thread_toggle(d):
    path = SIGNALS / TASTE_NOTE
    name = clean(d.get("name"), 120)
    text = store.read(path)
    want = "x" if d.get("on") else " "
    new = re.sub(rf"^- \[( |x|X)\] \*\*{re.escape(name)}\*\*", f"- [{want}] **{name}**", text, count=1, flags=re.M)
    store.write(path, new)
    return threads_view()


def schedule_taste_update(delay=30):
    """Rewrite the note 30 s after listening goes quiet, not on every event."""
    global taste_timer
    if taste_timer:
        taste_timer.cancel()
    taste_timer = threading.Timer(delay, update_taste_note)
    taste_timer.daemon = True
    taste_timer.start()


def clean(s, n):
    return re.sub(r"\s+", " ", str(s or "")).replace("|", "/").strip()[:n]


def fmt(v):
    return "" if v is None else f"{v:.2f}"


RADIO = "Radio"                       # endless-play sessions, kept apart until you keep one as a signal


def note_uid(path):
    try:
        m = curator_sync.UID_RE.search(store.read(path))
        return m.group(1) if m else None
    except OSError:
        return None


def rel_name(path):
    """How the page and the listening log name a playlist note: radio sessions keep their folder."""
    return f"{RADIO}/{path.name}" if path.parent.name == RADIO and path.parent.parent == SIGNALS else path.name


def signal_path(name):
    raw = str(name or "").replace("\\", "/")
    name = Path(raw).name
    path = SIGNALS / RADIO / name if raw.startswith(RADIO + "/") else SIGNALS / name
    if not name.endswith(".md") or not path.is_file():
        raise ValueError("Unknown signal")
    return path


def resolve_track(query, exclude=()):
    """A YouTube link, or 'Artist — Title' to search for. Returns (id, label)."""
    query = clean(query, 300)
    if not query:
        raise ValueError("Type a song or paste a YouTube link.")
    m = ID_RE.search(query)
    typed = re.split(r"\s+[—–-]\s+", query, maxsplit=1)
    label = f"{typed[0]} — {typed[1]}" if len(typed) == 2 and not m else ""
    if label:                                        # a song by name: it, or nothing
        try:
            ranked = find_uploads(typed[0], typed[1], exclude=exclude)
        except subprocess.TimeoutExpired:
            raise ValueError("YouTube took too long to answer. Try again, or paste a link.")
        except ValueError:
            raise
        except Exception as e:
            raise ValueError(f"YouTube didn't answer: {e}")
        if not ranked:
            raise ValueError("Nothing found on YouTube for that.")
        if ranked[0][5]:                             # typed the other way round: "Runaway - Del Shannon"
            turned = matching.rank(typed[1], typed[0], 0, [r[:4] for r in ranked], False, exclude)
            if turned and not turned[0][5]:
                return turned[0][0], f"{typed[1]} — {typed[0]}"
            raise ValueError("Couldn't find that exact song on YouTube. Pick it yourself, or paste a link.")
        return ranked[0][0], label
    target = f"https://www.youtube.com/watch?v={m.group(1)}" if m else f"ytsearch{6 if exclude else 1}:{query}"
    if use_lib():
        try:
            hits = [h for h in curator_yt.search(target) if h[0] not in exclude]
        except Exception as e:
            raise ValueError(f"YouTube didn't answer: {e}")
        if not hits:
            raise ValueError("Nothing found on YouTube for that.")
        vid, artist, title = hits[0]
        artist = re.sub(r"\s*-\s*Topic$", "", artist).strip()
        return vid, label or (f"{artist} — {title}" if artist and artist.lower() not in title.lower() else title)
    if m and not find_ytdlp():
        return m.group(1), label or "Unknown — YouTube track"
    exe = find_ytdlp()
    if not exe:
        raise ValueError("Paste a YouTube link: the search needs yt-dlp, which is missing from the Curator's bin folder.")
    target = f"https://www.youtube.com/watch?v={m.group(1)}" if m else f"ytsearch{6 if exclude else 1}:{query}"
    try:
        r = subprocess.run(ytdlp_base() + ["--no-warnings", "--skip-download", "--encoding", "utf-8", "--print",
                            "%(id)s\t%(artist,creator,uploader)s\t%(track,title)s", target],
                           capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=60,
                           creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
    except subprocess.TimeoutExpired:
        raise ValueError("YouTube took too long to answer. Try again, or paste a link.")
    line = next((l for l in r.stdout.splitlines() if l.count("\t") >= 2 and l.split("\t")[0] not in exclude), "")
    if not line:
        raise ValueError("Nothing found on YouTube for that.")
    vid, artist, title = line.split("\t")[:3]
    artist = re.sub(r"\s*-\s*Topic$", "", artist).strip()
    if not re.fullmatch(r"[\w-]{11}", vid):
        raise ValueError("Nothing found on YouTube for that.")
    return vid, label or (f"{artist} — {title}" if artist and artist.lower() not in title.lower() else title)


def add_track(data):
    """Add a track to a signal, optionally in place of another (which is marked removed)."""
    path = signal_path(data.get("file"))
    vid, label = resolve_track(data.get("query"), exclude={str(data.get("replace"))} if data.get("replace") else set())
    label = label.replace("|", "/").replace("[", "(").replace("]", ")")
    with store.NOTES:
        sig, label = _add_track(path, vid, label, str(data.get("replace") or ""))
    dl = start_downloads({"signal": sig["title"], "tracks": [{"id": vid, "label": label}], "force": True})
    return {"signal": sig, "id": vid, "label": label, "download": dl}


def _add_track(path, vid, label, old):
    sig = parse(path)
    if any(t["id"] == vid for t in sig["tracks"]):
        raise ValueError("That track is already in this playlist.")
    why = f"Your pick, in place of {next((t['label'] for t in sig['tracks'] if t['id'] == old), 'a removed track')}." if old else "Your pick."
    text = store.read(path)
    lines, out, section, inserted = text.split("\n"), [], "", False
    new_row = f"| + | [{label}](https://www.youtube.com/watch?v={vid}) |  |  |  | {why} |"
    rows_seen = 0
    for line in lines:
        if line.startswith("## "):
            section = line[3:].strip().lower()
        if section == "signal" and line.lstrip().startswith("|"):
            c = cells_of(line)
            m = ID_RE.search(c[1]) if len(c) > 4 else None
            if m and old and m.group(1) == old and not inserted:
                out.append(new_row)
                inserted = True
            if m:
                rows_seen += 1
            out.append(line)
            continue
        if section == "signal" and rows_seen and not inserted and not line.lstrip().startswith("|"):
            out.append(new_row)
            inserted = True
        out.append(line)
    if not inserted:
        out.append(new_row)
    store.write(path, "\n".join(out))
    sig = parse(path)
    if old:  # mark the replaced track removed, keeping everything else as it was
        sig = save({"file": rel_name(path), "tracks": [dict(t, removed=t["removed"] or t["id"] == old) for t in sig["tracks"]],
                    "sourceNotes": sig["sourceNotes"]})
    return sig, label


def resolve_pending(data):
    """Find songs listed by name on YouTube (a couple per call, so the page can show progress)."""
    path = signal_path(data.get("file"))
    sig = parse(path)
    pending = [t for t in sig["tracks"] if t["pending"]]
    skip = set(data.get("skip") or [])
    done, failed = [], []
    for t in [t for t in pending if t["id"] not in skip][:2]:
        try:
            vid, _ = resolve_track(t["label"])
        except ValueError as e:
            failed.append({"id": t["id"], "label": t["label"], "error": str(e)})
            continue
        with store.NOTES:
            text = store.read(path)
            url = f"https://www.youtube.com/results?search_query={urllib.parse.quote_plus(t['label'])}"
            new = text.replace(f"[{t['label']}]({url})", f"[{t['label']}](https://www.youtube.com/watch?v={vid})", 1)
            if new == text:  # link written some other way: replace whatever search link sits on that label
                new = re.sub(r"\[" + re.escape(t["label"]) + r"\]\(https://www\.youtube\.com/results\?search_query=[^)]*\)",
                             lambda m: f"[{t['label']}](https://www.youtube.com/watch?v={vid})", text, count=1)
            store.write(path, new)
        done.append({"label": t["label"], "id": vid})
    sig = parse(path)
    left = [t for t in sig["tracks"] if t["pending"] and t["id"] not in skip and t["id"] not in {f["id"] for f in failed}]
    if not left and sig["playlistUrl"]:
        set_front(path, "youtube_playlist", sig["playlistUrl"])
        sig = parse(path)
    return {"signal": sig, "done": done, "failed": failed, "remaining": len(left)}


def relink(data):
    """Point a track at another upload of the same song (or a link you give), keeping its place and ratings."""
    path = signal_path(data.get("file"))
    old = str(data.get("id") or "")
    sig = parse(path)
    t = next((x for x in sig["tracks"] if x["id"] == old), None)
    if not t:
        raise ValueError("That track isn't in this playlist.")
    query = data.get("query") or t["label"]
    vid, _ = resolve_track(query, exclude=(old,) if not old.startswith("q:") else ())
    if vid == old:
        raise ValueError("That's the same video. Try another link.")
    if data.get("query"):
        mark_song(vid, ok=True)
    with store.NOTES:
        text = store.read(path)
        if old.startswith("q:"):  # a song listed by name: swap its search link for the real one
            text = re.sub(r"\[" + re.escape(t["label"]) + r"\]\(https://www\.youtube\.com/results\?search_query=[^)]*\)",
                          lambda m: f"[{t['label']}](https://www.youtube.com/watch?v={vid})", text, count=1)
        else:
            text = text.replace(f"watch?v={old})", f"watch?v={vid})")
        store.write(path, text)
    dl = start_downloads({"signal": sig["title"], "tracks": [{"id": vid, "label": t["label"]}], "force": True})
    return {"signal": parse(path), "id": vid, "old": old, "label": t["label"], "download": dl}


def retry(data):
    sig = parse(signal_path(data.get("file")))
    t = next((x for x in sig["tracks"] if x["id"] == str(data.get("id"))), None)
    if not t:
        raise ValueError("That track isn't in this playlist.")
    return start_downloads({"signal": sig["title"], "tracks": [{"id": t["id"], "label": t["label"]}], "force": True})


@store.locked
def comment(data):
    """Add a comment on a track to the note's 'Your notes' section."""
    path = signal_path(data.get("file"))
    label, text = clean(data.get("label"), 200), clean(data.get("text"), 600)
    if not text:
        raise ValueError("Write something first.")
    at = data.get("at")
    stamp = f"@{int(at) // 60}:{int(at) % 60:02d} · " if isinstance(at, (int, float)) and at >= 0 else ""
    body = store.read(path).rstrip("\n")
    if "\n## Your notes" not in body:
        body += "\n\n## Your notes\n"
    body = body.rstrip("\n") + f"\n- {date.today().isoformat()} · {label} · {stamp}{text}\n"
    store.write(path, body)
    return parse(path)


NUMBER_RE = re.compile(r"\s+\d{3}$")


def numbered(title, n):
    """Playlists are named after their number: 'Running Scared 003'."""
    base = NUMBER_RE.sub("", clean(title, 80)).strip()
    if not base:
        raise ValueError("Give the playlist a name.")
    return f"{base} {n:03d}"


def file_name(title):
    name = re.sub(r'[<>:"/\\|?*]+', "", title).strip(" .")
    if not name:
        raise ValueError("Give the playlist a name.")
    return name + ".md"


def next_number():
    return max([s["signal"] for s in parse_all(SIGNALS)] + [0]) + 1


DELETED = "Deleted"


@store.locked
def delete_signal(data):
    """Deleting a playlist moves its note into Signals/Deleted, out of the Curator and your Signals table.
    Nothing is lost: move it back into Signals (and set type: signal) to restore it."""
    path = signal_path(data.get("file"))
    text = store.read(path)
    text = re.sub(r"^type:\s*signal\s*$", f"type: deleted-signal\ndeleted: {date.today().isoformat()}", text, count=1, flags=re.M)
    folder = SIGNALS / DELETED
    folder.mkdir(exist_ok=True)
    dest, i = folder / path.name, 2
    while dest.exists():
        dest, i = folder / f"{path.stem} ({i}).md", i + 1
    keep_backup("before a delete", 3600)
    store.write(dest, text)
    store.remove(path)
    return {"deleted": path.name, "to": dest.name, "renumbered": renumber()}


def deleted_list():
    """Deleted playlists, the latest first."""
    out = []
    for p in store.notes(SIGNALS / DELETED):
        try:
            text = store.read(p)
            s = parse(p, deleted=True)
        except Exception:
            continue
        if not s:
            continue
        m = re.search(r"^deleted:\s*([\d-]+)", text, re.M)
        out.append({"file": p.name, "title": NUMBER_RE.sub("", s["title"]), "source": s["source"], "sourceId": s["sourceId"], "mix": s["mix"],
                    "songs": sum(1 for t in s["tracks"] if not t["removed"]) + (not s["mix"]), "deleted": m.group(1) if m else "", "at": p.stat().st_mtime})
    out.sort(key=lambda d: (d["deleted"], d["at"]), reverse=True)
    return {"deleted": out}


@store.locked
def restore_signal(data):
    """Bring a deleted playlist back, with everything it had; it takes its old place in the numbering."""
    name = Path(str(data.get("file") or "").replace("\\", "/")).name
    src = SIGNALS / DELETED / name
    if not name.endswith(".md") or not src.is_file():
        raise ValueError("That playlist isn't in the Deleted folder any more.")
    text = re.sub(r"^deleted:.*\n", "", store.read(src), count=1, flags=re.M)
    text = re.sub(r"^type:\s*deleted-signal\s*$", "type: signal", text, count=1, flags=re.M)
    uid = (re.search(r"^uid:\s*(\S+)", text, re.M) or [0, ""])[1]
    dest, i = SIGNALS / name, 2
    while dest.exists():
        dest, i = SIGNALS / f"{Path(name).stem} ({i}).md", i + 1
    store.write(dest, text)
    store.remove(src)
    renumber()
    s = next((s for s in all_signals() if uid and s.get("uid") == uid), None)
    return {"file": s["file"] if s else dest.name, "title": s["title"] if s else dest.stem}


def made_stamp():
    """When a playlist was made, to the second: playlists are numbered in this order on every device."""
    return datetime.now().isoformat(timespec="seconds")


def made_key(s):
    """Sort key for numbering: the time it was made (older notes only have a date), then its old number,
    then its name, so two devices that hold the same playlists always number them the same way."""
    c = str(s.get("created") or "").strip().strip('"')
    if re.fullmatch(r"\d{4}-\d{2}-\d{2}", c):
        c += "T00:00:00"
    return (c or "9999", s.get("uid") or "", s["file"].lower())       # uid, not the old number: the same everywhere


renumber_lock = threading.Lock()


def renumber(data=None):
    """Number the playlists 1, 2, 3… in the order they were made, closing gaps and untangling duplicates
    (two devices that each made a 001 before they synced). Renames each note, its title and heading,
    links to it from other notes, its folder in the library, and the playlist name in the listening log."""
    with store.NOTES, renumber_lock:
        return _renumber()


def unspread(text):
    """Older versions could double every line break when two PCs synced. A note with blank lines inside its
    properties has been through that: close it up again."""
    m = re.match(r"---\n(.*?)\n---[ \t]*\n", text, re.S)
    if not m or not re.search(r"^type:\s*(signal|radio|deleted-signal)\s*$", m.group(1), re.M) or "\n\n" not in m.group(1):
        return text
    head = "---\n" + "\n".join(l for l in m.group(1).split("\n") if l.strip()) + "\n---\n"
    out, body = [], text[m.end():].split("\n")
    for k, line in enumerate(body):
        if line.strip():
            out.append(line)
            continue
        before = next((l for l in reversed(out) if l.strip()), "")
        after = next((l for l in body[k + 1:] if l.strip()), "")
        same = lambda c: before.lstrip().startswith(c) and after.lstrip().startswith(c)
        if same("|") or same("- ") or (out and not out[-1].strip()):
            continue
        out.append("")
    return head + "\n" + "\n".join(out).strip("\n") + "\n"


def tidy_playlists():
    """Before numbering: every playlist gets a uid, and copies of one playlist are folded back together."""
    try:
        curator_sync.ensure_uids(SIGNALS)
        for p in store.notes(SIGNALS) + store.notes(SIGNALS / RADIO) + store.notes(SIGNALS / DELETED):
            text = store.read(p)
            new = unspread(text)
            if new != text:
                store.write(p, new)
        fix_listen_log()                     # before folding: plays logged under a copy's name find their playlist
        n = curator_sync.fold_duplicates(SIGNALS)
        # older playlists only say which day they were made: keep their order within the day, written in once
        for s in all_signals():
            c = str(s.get("created") or "").strip().strip('"')
            if re.fullmatch(r"\d{4}-\d{2}-\d{2}", c):
                k = max(1, int(s["signal"] or 1))
                set_front(SIGNALS / s["file"], "created", f"{c}T00:{k // 60:02d}:{k % 60:02d}")
        if n:
            print(f"Folded {n} duplicate playlists back together.")
    except Exception as e:
        print("Couldn't tidy the playlists:", e)


def recover_parked():
    """Older versions renamed notes to *.renumber-N for a moment while numbering; if they were stopped just then,
    the notes stayed hidden. Bring any back."""
    n = 0
    for p in list(SIGNALS.glob("*.md.renumber-*")) if SIGNALS.is_dir() else []:
        dest = p.with_name(p.name.split(".renumber-")[0])
        k = 2
        while dest.exists():
            dest, k = p.with_name(p.name.split(".md.renumber-")[0] + f" ({k}).md"), k + 1
        try:
            p.rename(dest)
            n += 1
        except OSError as e:
            print(f"Couldn't bring back {p.name}: {e}")
    if n:
        print(f"Brought back {n} playlists left hidden by an interrupted numbering.")
    return n


def _with_number(text, title, number):
    meta, head, body = split_note(text)
    head = re.sub(r"^title:.*$", lambda m: f"title: {title}", head, flags=re.M) if re.search(r"^title:", head, re.M) \
        else head.replace("\n---", f"\ntitle: {title}\n---", 1)
    head = re.sub(r"^signal:.*$", f"signal: {number}", head, flags=re.M) if re.search(r"^signal:", head, re.M) \
        else head.replace(f"\ntitle: {title}", f"\ntitle: {title}\nsignal: {number}", 1)
    body = re.sub(r"^# .*$", lambda m: f"# {title}", body, count=1, flags=re.M)
    body = re.sub(r"^Signal \d{3},", f"Signal {number:03d},", body, count=1, flags=re.M)
    return head + body


def _renumber():
    """Every step leaves every playlist visible, under its old name or its new one: a note is written whole under
    its new name before the old one goes. Stopped half-way, the next start folds the pair back together."""
    recover_parked()
    tidy_playlists()
    moved, todo = {}, []
    for i, s in enumerate(sorted(all_signals(), key=made_key), 1):
        try:
            title = numbered(s["title"], i)
            if s["signal"] != i or s["file"] != file_name(title):
                todo.append([SIGNALS / s["file"], SIGNALS / file_name(title), title, i, s["file"]])
        except ValueError:
            continue

    def put(job):
        src, dest, title, i, first = job
        new = _with_number(store.read(src), title, i)
        store.write(dest, new)
        if src != dest and not (dest.exists() and src.exists() and os.path.samefile(src, dest)):
            store.remove(src)
        elif src != dest:                                # only capitals differ, on a disk that ignores them
            os.replace(src, dest)
        if first != dest.name:
            moved[first] = dest.name
            old_dir, new_dir = library() / first[:-3], library() / dest.stem
            try:
                if old_dir.is_dir() and not new_dir.exists():
                    old_dir.rename(new_dir)
            except OSError:
                pass                                     # songs are found by their ID wherever they are
    turns = len(todo) * 2 + 2
    while todo and turns:
        turns -= 1
        waiting = {str(t[0]).lower() for t in todo}
        free = [t for t in todo if t[0] == t[1] or not t[1].exists() or str(t[0]).lower() == str(t[1]).lower()]
        if free:
            for t in free:
                try:
                    put(t)
                except OSError as e:                     # in use elsewhere: it keeps its old number until next time
                    print(f"Couldn't renumber {t[4]}: {e}")
                todo.remove(t)
            continue
        t = next((t for t in todo if str(t[1]).lower() in waiting), None)
        if t:                                            # a ring (1 wants 2, 2 wants 1): one steps aside, still a playlist
            aside, k = t[0].with_name(f"{t[0].stem} (moving).md"), 2
            while aside.exists():
                aside, k = t[0].with_name(f"{t[0].stem} (moving {k}).md"), k + 1
            try:
                os.replace(t[0], aside)
                t[0] = aside
            except OSError as e:
                print(f"Couldn't renumber {t[4]}: {e}")
                todo.remove(t)
        else:                                            # the name is taken by something that isn't a playlist
            t = todo[0]
            t[1] = SIGNALS / file_name(f"{t[2]} ({t[3]})")
            if t[1].exists():
                todo.remove(t)
    # links to renamed playlists, in one pass so 004->005 and 005->006 don't chain; then any link left
    # pointing at a number that no longer exists goes to the one live playlist with that name
    live = {p.stem for p in store.notes(SIGNALS)}
    binned = {p.stem for p in store.notes(SIGNALS / DELETED)}
    by_name, by_name_binned = {}, {}
    for group, names in ((by_name, live), (by_name_binned, binned)):
        for st in names:
            m = re.fullmatch(r"(.+) (\d{3})", st)
            if m:
                group.setdefault(m.group(1), []).append(st)
    ren = {a[:-3]: b[:-3] for a, b in moved.items()}
    pat = re.compile(r"\[\[([^\]|#\n]+?)(?: ###)?(?=[\]|#])")

    def fix(m):
        t = m.group(1).rstrip()
        if t in ren:
            return "[[" + ren[t]
        if t not in live and t not in binned:
            n = re.fullmatch(r"(.+?)(?: \d{3})?", t)
            for group in (by_name, by_name_binned):
                if len(group.get(n.group(1), [])) == 1:
                    return "[[" + group[n.group(1)][0]
        return m.group(0)
    for p in store.notes(SIGNALS) + store.notes(SIGNALS / DELETED):
        try:
            text = store.read(p)
            new = pat.sub(fix, text)
            if new != text:
                store.write(p, new)
        except OSError as e:
            print(f"Couldn't update links in {p.name}: {e}")
    fix_listen_log()                         # plays follow their playlist (by uid) to its new name
    return moved


@store.locked
def set_title(path, title, number=None):
    meta, head, body = split_note(store.read(path))
    head = re.sub(r"^title:.*$", lambda m: f"title: {title}", head, flags=re.M) if re.search(r"^title:", head, re.M) \
        else head.replace("\n---", f"\ntitle: {title}\n---", 1)
    if number is not None:
        head = re.sub(r"^signal:.*$", f"signal: {number}", head, flags=re.M) if re.search(r"^signal:", head, re.M) \
            else head.replace(f"\ntitle: {title}", f"\ntitle: {title}\nsignal: {number}", 1)
    body = re.sub(r"^# .*$", lambda m: f"# {title}", body, count=1, flags=re.M)
    store.write(path, head + body)


def move_note(path, title):
    """Rename a signal note to match its title, and update [[links]] to it in the other notes."""
    dest = SIGNALS / file_name(title)
    if dest == path:
        return path
    if dest.exists():
        raise ValueError("A playlist with that name already exists.")
    old = path.stem
    path.rename(dest)
    link = re.compile(r"\[\[" + re.escape(old) + r"(?=[\]|#])")
    for p in store.notes(SIGNALS) + store.notes(SIGNALS / DELETED):
        text = store.read(p)
        new = link.sub(lambda m: "[[" + dest.stem, text)
        if new != text:
            store.write(p, new)
    fix_listen_log()                         # its plays follow it to the new name
    return dest


@store.locked
def save_as(data):
    """Copy a signal note as the next numbered playlist, grown from this one."""
    src = signal_path(data.get("file"))
    n = next_number()
    title = numbered(data.get("title"), n)
    dest = SIGNALS / file_name(title)
    if dest.exists():
        raise ValueError("A playlist with that name already exists.")
    meta, head, body = split_note(store.read(src))
    head = re.sub(r"^created:.*$", f"created: {made_stamp()}", head, flags=re.M)
    head = re.sub(r"^uid:.*$", f"uid: {secrets.token_hex(6)}", head, flags=re.M) if re.search(r"^uid:", head, re.M) \
        else re.sub(r"^(type:.*)$", lambda m: m.group(1) + f"\nuid: {secrets.token_hex(6)}", head, count=1, flags=re.M)
    head = re.sub(r"^(plays|last_played):.*\n", "", head, flags=re.M)
    head = re.sub(r"^from:.*$", f'from: "[[{src.stem}]]"', head, flags=re.M) if re.search(r"^from:", head, re.M) \
        else head.replace("\n---", f'\nfrom: "[[{src.stem}]]"\n---', 1)
    store.write(dest, head + body)
    set_title(dest, title, n)
    return parse(dest)


@store.locked
def rename(data):
    """Rename keeps the playlist's number: 'Rain' on 002 becomes 'Rain 002'."""
    path = signal_path(data.get("file"))
    s = parse(path)
    n = s["signal"] or next_number()
    title = numbered(data.get("title"), n)
    set_title(path, title, n)
    return parse(move_note(path, title))


IMG_HOSTS = (".mzstatic.com", ".dzcdn.net", "coverartarchive.org", "i.ytimg.com")


# ---------------- pictures. Each site only gives out so many so fast: Deezer's picture server turns an address away for
# a good while (403) after a handful, Apple's search takes about twenty questions a minute, and so on. So a cover is
# asked of whichever of three catalogues has room right now, several at once, the ones on the page first; every one is
# kept on disk; and a site that says no is left alone.
IMG_CACHE, IMG_KEEP = DATA / "cache" / "covers", 4000
IMG_REST = (600, 1200, 2400, 3600)                             # how long to leave a site after a no, longer each time
IMG_SIZE = re.compile(r"/(\d+)x\d+(-\d+-\d+-\d+-\d+\.jpg|bb\.\w+)$")
_img = {"n": 0, "lock": threading.Lock(), "until": {}, "nos": {}, "names": {}}


class Room:
    """How many questions a site takes: some at once, then one every so many seconds."""

    def __init__(self, burst, every):
        self.burst, self.every, self.left, self.at, self.lock = burst, every, float(burst), time.time(), threading.Lock()

    def _fill(self):
        now = time.time()
        self.left, self.at = min(self.burst, self.left + (now - self.at) / self.every), now

    def take(self):
        with self.lock:
            self._fill()
            if self.left < 1:
                return False
            self.left -= 1
            return True

    def spare(self):
        with self.lock:
            self._fill()
            return self.left

    def shut(self, seconds, slower=1.5):                 # it said no: nothing for a while, and gentler after
        with self.lock:
            self.left, self.at, self.every = 0.0, time.time() + seconds, min(30, self.every * slower)


ROOM = {"deezer": Room(3, 6), "apple": Room(16, 3), "archive": Room(2, 1.3)}


class Resting(Exception):
    """The picture site has asked for a rest."""


class NotYet(Exception):
    """The cover is on its way."""


def cover_kind(data):
    return ("image/jpeg" if data[:3] == b"\xff\xd8\xff" else "image/png" if data[:4] == b"\x89PNG" else "image/gif" if data[:3] == b"GIF"
            else "image/webp" if data[8:12] == b"WEBP" else "")


def cover_address(url):
    u = urllib.parse.urlparse(url)
    if u.scheme != "https" or not (u.hostname or "").endswith(IMG_HOSTS) or re.search(r"[\s\\]", url):
        raise ValueError("Not an album-art address")
    return u


def cover_sizes(url):
    """The size to fetch, and the other one that would do: every small use shares one picture."""
    m = IMG_SIZE.search(url)
    if not m:
        return url, None
    size = lambda n: f"{url[:m.start()]}/{n}x{n}{m.group(2)}"
    return (size(500), size(1000)) if int(m.group(1)) <= 500 else (size(1000), size(500))


def cover_file(url, tail=""):
    return IMG_CACHE / (hashlib.sha1(url.encode()).hexdigest() + tail)


def picture_id(url):
    return IMG_SIZE.sub("", url)


def kept_cover(url):
    """(picture, kind) if it's on disk already, in this size, the other, or as another catalogue has it."""
    want, other = cover_sizes(url)
    for p in (cover_file(want), other and cover_file(other), cover_file(picture_id(url), ".else")):
        try:
            data = p.read_bytes() if p else b""
        except OSError:
            continue
        if cover_kind(data):
            return data, cover_kind(data)
    return None


def keep_cover(p, data):
    try:
        IMG_CACHE.mkdir(parents=True, exist_ok=True)
        tmp = p.with_name(f"{p.name}.{threading.get_ident()}.part")
        tmp.write_bytes(data)
        os.replace(tmp, p)
        _img["n"] += 1
        if _img["n"] % 200 == 1:                         # now and then, let the oldest go
            for f in sorted(IMG_CACHE.iterdir(), key=lambda f: f.stat().st_mtime, reverse=True)[IMG_KEEP:]:
                f.unlink(missing_ok=True)
    except OSError:
        pass


def fetch_image(url):
    """A picture from one of the picture sites; a site that says no is left alone for a while."""
    host = cover_address(url).hostname
    if time.time() < _img["until"].get(host, 0):
        raise Resting(host)
    try:
        with net_open(urllib.request.Request(url, headers={"User-Agent": UA}), timeout=8) as r:
            data = r.read(4_000_000)
    except urllib.error.HTTPError as e:
        if e.code in (403, 429):
            with _img["lock"]:
                if time.time() >= _img["until"].get(host, 0):
                    n = _img["nos"].get(host, 0)
                    rest = IMG_REST[min(n, len(IMG_REST) - 1)]
                    _img["nos"][host], _img["until"][host] = n + 1, time.time() + rest
                    print(f"Covers: {host} said {e.code}. Leaving it alone for {rest // 60} minutes; covers come from elsewhere meanwhile.", flush=True)
            raise Resting(host)
        raise
    if not cover_kind(data):
        raise ValueError("not a picture")
    return data, cover_kind(data)


def name_cover(url, artist, title, album=""):
    """Remember whose cover a picture is, so another catalogue can be asked for it."""
    if url and artist:
        if len(_img["names"]) > 20000:
            _img["names"].clear()
        k = picture_id(url)
        if album or k not in _img["names"]:
            _img["names"][k] = (artist, title, album)


def whose_cover(url):
    k = picture_id(url)
    if k not in _img["names"]:
        with _art["lock"]:
            for label, u in _art_cache().items():
                if isinstance(u, str) and " — " in label:
                    _img["names"].setdefault(picture_id(u), (*label.split(" — ", 1), ""))
        _img["names"].setdefault(k, None)
    return _img["names"].get(k)


def same_record(who, artist, title, album):
    """How surely another catalogue's record is this one: 0 is no."""
    n, (a, t, al) = curator_engine.norm, who
    if not _same_artist(a, artist):
        return 0
    score = 1 + (n(artist) == n(a)) + 3 * (bool(t) and n(title) == n(t)) - bool(curator_engine.COMPILATION.search(album or ""))
    if al:
        score += 4 if n(album) == n(al) else 2 if n(album) and (n(album).startswith(n(al)) or n(al).startswith(n(album))) else 0
    return score


def cover_from(source, url):
    """The cover from one catalogue, kept. None when it doesn't have it."""
    if source == "deezer":                               # also any other address that is itself the only place to ask
        want = cover_sizes(url)[0]
        got = fetch_image(want)
        keep_cover(cover_file(want), got[0])
        return got
    who, found = whose_cover(url), []
    if source == "apple":
        for h in _itunes(who[0], who[1], paid=True):
            if h.get("artworkUrl100"):
                found.append((same_record(who, h.get("artistName", ""), h.get("trackName", ""), h.get("collectionName", "")), h["artworkUrl100"].replace("100x100bb", "600x600bb")))
    else:
        q = urllib.parse.urlencode({"query": f'recording:"{who[1]}" AND artist:"{who[0]}"', "fmt": "json", "limit": 5})
        with net_open(urllib.request.Request("https://musicbrainz.org/ws/2/recording?" + q, headers={"User-Agent": UA}), timeout=8) as r:
            recs = json.loads(r.read().decode("utf-8")).get("recordings", [])
        for rec in recs:
            by = " & ".join((c.get("name") or "") for c in rec.get("artist-credit") or [] if isinstance(c, dict)) or who[0]
            for rel in rec.get("releases", [])[:6]:
                if (rel.get("status") or "Official") == "Official":
                    found.append((same_record(who, by, rec.get("title", ""), rel.get("title", "")), f"https://coverartarchive.org/release/{rel['id']}/front-500"))
    for score, u in sorted(found, key=lambda x: -x[0])[:1 if source == "apple" else 2]:
        if score > 1:
            try:
                got = fetch_image(u)
            except (Resting, urllib.error.HTTPError, ValueError):
                continue
            keep_cover(cover_file(picture_id(url), ".else"), got[0])
            return got
    return None


class Covers:
    """The covers being fetched: whatever's on the page first, several at a time, each from whoever has room."""
    WORKERS = 8

    def __init__(self):
        self.jobs, self.cond, self.seq, self.started, self.asked = {}, threading.Condition(), 0, False, 0.0

    def ask(self, url, rank=1):
        """rank: 1 on the page now, 0 will be soon, -1 one day."""
        k = picture_id(url)
        with self.cond:
            if rank > 0:
                self.asked = time.time()
            j = self.jobs.get(k)
            if not j:
                self.seq += 1
                j = self.jobs[k] = {"url": url, "tried": set(), "busy": False, "done": threading.Event(), "got": None, "key": None, "seq": self.seq, "rank": rank}
            j["rank"] = max(rank, j["rank"])
            j["key"] = (-j["rank"], -int(time.time() / 4), j["seq"])       # the latest page before an older one, each in its own order
            if not self.started:
                self.started = True
                for _ in range(self.WORKERS):
                    threading.Thread(target=self.work, daemon=True).start()
            self.cond.notify()
        return j

    def sources(self, url):
        host = urllib.parse.urlparse(url).hostname or ""
        if not host.endswith(".dzcdn.net"):
            return ["deezer"]                            # its own address is all there is
        out = [] if time.time() < _img["until"].get(host, 0) else ["deezer"]
        return out + (["apple", "archive"] if whose_cover(url) else [])

    def next(self):
        """(job, source) that can go now, or None."""
        for j in sorted((j for j in self.jobs.values() if not j["busy"]), key=lambda j: j["key"]):
            left = [s for s in self.sources(j["url"]) if s not in j["tried"]]
            if not left:
                self.jobs.pop(picture_id(j["url"]), None)
                j["done"].set()
                continue
            for s in left:
                if ".dzcdn.net/" not in j["url"] or ROOM[s].take():
                    j["busy"] = True
                    return j, s
        return None

    def work(self):
        while True:
            with self.cond:
                try:
                    go = self.next()
                except Exception as e:
                    print("Covers:", e)
                    go = None
                if not go:
                    self.cond.wait(.25 if self.jobs else None)
                    continue
            j, s = go
            try:
                j["got"] = kept_cover(j["url"]) or cover_from(s, j["url"])
            except Exception:
                j["got"] = None
            with self.cond:
                j["tried"].add(s)
                j["busy"] = False
                if j["got"]:
                    self.jobs.pop(picture_id(j["url"]), None)
                    j["done"].set()
                self.cond.notify()


COVERS_NOW = Covers()


def cover_for(url, wait=25):
    """(picture, kind) for the page. NotYet when it isn't here within the wait: it carries on coming."""
    cover_address(url)
    hit = kept_cover(url)
    if hit:
        return hit
    j = COVERS_NOW.ask(url)
    if not j["done"].wait(wait):
        raise NotYet()
    if not j["got"]:
        raise LookupError("No cover")
    return j["got"]


def cover_ahead(url, rank=0):
    """Fetch a cover that will be wanted soon."""
    try:
        cover_address(url)
        if not kept_cover(url):
            COVERS_NOW.ask(url, rank)
    except ValueError:
        pass


def keep_covers():
    """Quietly, when nothing else is wanted: the covers of the songs in your playlists, so those pages open with them."""
    time.sleep(40)
    given_up = set()
    while True:
        time.sleep(5)
        try:
            if time.time() - COVERS_NOW.asked < 20 or COVERS_NOW.jobs or ROOM["apple"].spare() < 10:
                continue
            with _art["lock"]:
                urls = [u for u in _art_cache().values() if isinstance(u, str) and u.startswith("https://")]
            u = next((u for u in urls if picture_id(u) not in given_up and not kept_cover(u)), None)
            if not u:
                time.sleep(600)
                continue
            given_up.add(picture_id(u))                  # one try each until the next start
            cover_ahead(u, -1)
        except Exception as e:
            print("Covers:", e)
            time.sleep(60)


def song_preview(artist, title):
    """Thirty seconds of a song, from Deezer. Asked for fresh each time, because the links expire."""
    artist, title = clean(artist, 120), curator_engine.tidy(clean(title, 200))
    if not title:
        raise ValueError("Which song?")
    d = dz()
    try:
        for q in (f'artist:"{artist}" track:"{title}"', f"{artist} {title}"):
            rows = (d._fetch(curator_engine.API + "/search?" + urllib.parse.urlencode({"q": q, "limit": 8})) or {}).get("data") or []
            rows = [t for t in rows if t.get("preview") and _same_artist(artist, (t.get("artist") or {}).get("name", ""))]
            want = curator_engine.norm(title)
            hit = next((t for t in rows if str(t.get("title")).lower() == title.lower()), None) or \
                next((t for t in rows if curator_engine.norm(t.get("title")) == want and not curator_engine.LIVE.search(str(t.get("title")))), None) or \
                next((t for t in rows if want in curator_engine.norm(t.get("title"))), None)
            if hit:
                return {"url": hit["preview"]}
    except OSError:
        pass
    return apple_preview(artist, title)


PREVIEW_HOSTS = (".dzcdn.net", ".itunes.apple.com")


def preview_sound(artist, title, url=""):
    """The sample itself: from the address given, or the song's own; from the other catalogue when one won't play."""
    def read(u):
        p = urllib.parse.urlparse(str(u))
        if p.scheme != "https" or not (p.hostname or "").endswith(PREVIEW_HOSTS):
            raise ValueError("Not a preview address")
        with net_open(urllib.request.Request(u, headers={"User-Agent": UA}), timeout=10) as r:
            data = r.read(6_000_000)
        if len(data) < 2000 or data[:1] in (b"<", b"{"):
            raise ValueError("Not a sound")
        return data
    if url:
        return read(url)
    try:
        return read(song_preview(artist, title)["url"])
    except Exception:
        return read(apple_preview(artist, title)["url"])


def apple_preview(artist, title):
    """The same song's sample from Apple, for when Deezer has none or it won't play."""
    try:
        hits = _itunes(artist, title)
    except Exception:
        hits = []
    want = curator_engine.norm(title)
    hit = next((h for h in hits if h.get("previewUrl") and _same_artist(artist, h.get("artistName", ""))
                and curator_engine.norm(h.get("trackName")) == want), None)
    if not hit:
        raise ValueError("There's no preview of that one.")
    return {"url": hit["previewUrl"]}


FEEL_RANK = {"love": 3, "up": 2, "down": 1, "": 0}


def song_key(label):
    return curator_engine.norm(label)


def feel_map():
    """How you feel about each song, wherever you said it: by its video, and by its name for another upload of it."""
    out = {}
    def add(vid, label, f):
        if f:
            for k in (vid, "n:" + song_key(label) if " — " in (label or "") else ""):
                if k and FEEL_RANK.get(f, 0) > FEEL_RANK.get(out.get(k, ""), 0):
                    out[k] = f
    for s in all_signals() + radio_signals():
        add(s["sourceId"], s["source"], s.get("sourceFeel"))
        for t in s["tracks"]:
            add(t["id"], t["label"], t["feel"])
    for a in album_manifests():
        for t in a["tracks"]:
            add(t.get("id"), f"{t.get('artist') or a.get('artist', '')} — {t['title']}", t.get("feel"))
    return out


def feel_shown(s, m=None):
    """A playlist as the page shows it: a heart given to a song in one place shows in every place it appears. The note
    itself isn't changed, so one heart still counts once when the Curator learns."""
    m = feel_map() if m is None else m
    get = lambda vid, label: m.get(vid) or m.get("n:" + song_key(label), "")
    f = get(s["sourceId"], s["source"])
    s["sourceFeel"] = f if f != "down" else s.get("sourceFeel", "")
    for t in s["tracks"]:
        t["feel"] = get(t["id"], t["label"])
    return s


def profile_now():
    return profiles_data()["active"]


def first_profile():
    """Albums saved before they had owners belong to the first profile, which was the only one there was."""
    p = profiles_data()["profiles"]
    return "main" if "main" in p else next(iter(p))


def album_owners(m):
    return m["owners"] if isinstance(m.get("owners"), list) else [first_profile()]


def track_feel(t, pid):
    """Your heart or thumb on an album song. The files are shared between profiles; how each one feels about them isn't."""
    return t.get("feel", "") if pid == first_profile() else (t.get("feels") or {}).get(pid, "")


def set_track_feel(t, pid, feel):
    if pid == first_profile():
        t["feel"] = feel
    else:
        t["feels"] = {**(t.get("feels") or {}), pid: feel}


def album_manifests(everyone=False):
    """The albums in this profile (or in every one), with each song's feel as this profile has it. Not for writing back."""
    root, pid = albums_root(), profile_now()
    out = []
    for p in root.glob("*/*/album.json") if root.is_dir() else []:
        m = read_json(p, {})
        if m.get("tracks") and (everyone or pid in album_owners(m)):
            for t in m["tracks"]:
                t["feel"] = track_feel(t, pid)
            out.append(dict(m, path=p))
    return out


def used_songs():
    """Every song any profile still uses, so deleting something in one never takes a file from another."""
    ids = {t.get("id") for a in album_manifests(True) for t in a["tracks"]}
    for p in profiles_data()["profiles"].values():
        for s in parse_all(Path(p["signals"])) if Path(p["signals"]).is_dir() else []:
            ids |= {s["sourceId"]} | {t["id"] for t in s["tracks"]}
    return ids - {"", None}


def spread_feel(vid, label, feel, but=""):
    """You changed your mind about a song: wherever else you'd marked it, that mark follows."""
    key = song_key(label) if " — " in (label or "") else ""
    same = lambda i, l: i == vid or (key and song_key(l) == key)
    for s in all_signals() + radio_signals():
        path = signal_path(s["file"])
        if s.get("sourceFeel") and same(s["sourceId"], s["source"]) and s["file"] != but:
            set_front(path, "source_feel", feel if feel != "down" else "")
        hits = {t["id"] for t in s["tracks"] if t["feel"] and t["feel"] != feel and same(t["id"], t["label"])}
        if hits and s["file"] != but:
            save({"file": s["file"], "sourceNotes": s.get("sourceNotes", ""), "quiet": True,
                  "tracks": [{"id": t["id"], "you": t["you"], "removed": t["removed"], "feel": feel if t["id"] in hits else t["feel"]}
                             for t in [x for x in s["tracks"] if not x["removed"]] + [x for x in s["tracks"] if x["removed"]]]})
        elif s["file"] == but and s.get("sourceFeel") and s["sourceId"] != vid and same(s["sourceId"], s["source"]):
            set_front(path, "source_feel", feel if feel != "down" else "")
    pid = profile_now()
    for path in [a["path"] for a in album_manifests()]:
        a, hit = read_json(path, {}), False
        for t in a.get("tracks", []):
            f = track_feel(t, pid)
            if f and f != feel and same(t.get("id"), f"{t.get('artist') or a.get('artist', '')} — {t['title']}"):
                set_track_feel(t, pid, feel); hit = True
        if hit:
            store.write_json(path, a, keep=False)


@store.locked
def set_feel(data):
    """A heart, thumbs up or thumbs down on one song in any playlist, without opening it (right-click menus,
    the Liked page). Everything else about the playlist stays as it is."""
    path = signal_path(data.get("file"))
    s = parse(path)
    vid, feel = str(data.get("id") or ""), str(data.get("feel") or "")
    if feel not in FEELS + ("",):
        raise ValueError("Unknown feeling.")
    if vid and vid == s.get("sourceId") and not any(t["id"] == vid for t in s["tracks"]):
        if feel == "down":                       # the song a playlist grew from can be loved, not marked down
            raise ValueError("A signal's own song can be loved or given a thumbs up.")
        set_front(path, "source_feel", feel)     # kept in the note's header, beside source and source_id
        spread_feel(vid, s["source"], feel, rel_name(path))
        return parse(path)
    if not any(t["id"] == vid for t in s["tracks"]):
        raise ValueError("That song isn't in this playlist.")
    rows = [t for t in s["tracks"] if not t["removed"]] + [t for t in s["tracks"] if t["removed"]]
    out = save({"file": rel_name(path), "sourceNotes": s.get("sourceNotes", ""), "quiet": True,
                "tracks": [{"id": t["id"], "you": t["you"], "removed": t["removed"],
                            "feel": feel if t["id"] == vid else t["feel"]} for t in rows]})
    spread_feel(vid, next(t["label"] for t in s["tracks"] if t["id"] == vid), feel, rel_name(path))
    return out


def merge_page(data, was, old):
    before = {str(t.get("id")): t for t in was.get("tracks") or []}
    now = {t["id"]: t for t in old["tracks"]}
    tracks, sent = [], [str(t.get("id")) for t in data.get("tracks", [])]
    for t in data.get("tracks", []):
        vid = str(t.get("id"))
        b, n = before.get(vid), now.get(vid)
        if not n:
            continue                                     # taken out of the note since: it stays out
        if b:
            t = dict(t)
            for k, empty in (("feel", ""), ("removed", False), ("you", None)):
                if (t.get(k) or empty) == (b.get(k) or empty):
                    t[k] = n[k]
        tracks.append(t)
    if sent == [str(t.get("id")) for t in was.get("tracks") or []]:       # this page didn't move anything
        order = {t["id"]: i for i, t in enumerate(old["tracks"])}
        tracks.sort(key=lambda t: order[str(t["id"])])
    known = {str(t["id"]) for t in tracks}
    for i, t in enumerate(old["tracks"]):                # songs this page hasn't seen go where the note has them
        if t["id"] not in known:
            tracks.insert(min(i, len(tracks)), t)
    data["tracks"] = tracks
    if clean(data.get("sourceNotes"), 800) == clean(was.get("sourceNotes"), 800):
        data["sourceNotes"] = old["sourceNotes"]
    return data


@store.locked
def save(data):
    """The page sends every song as it shows them, and (as "was") as they were when it last read the note. Only what
    changed between the two is applied, so marks made meanwhile in another window, on another device or in
    Obsidian stay. Songs the page doesn't know about stay too."""
    path = signal_path(data.get("file"))
    old = parse(path)
    by_id = {t["id"]: t for t in old["tracks"]}
    was = data.get("was") if isinstance(data.get("was"), dict) else None
    before = {str(t.get("id")): t.get("feel") or "" for t in (was or {}).get("tracks") or []}
    turned = [(str(t.get("id")), t.get("feel") or "") for t in data.get("tracks", []) if str(t.get("id")) in before
              and (t.get("feel") or "") != before[str(t.get("id"))]] if not data.get("quiet") else []
    if was:
        data = merge_page(dict(data), was, old)
    else:
        sent = {str(t.get("id")) for t in data.get("tracks", [])}
        data = dict(data, tracks=list(data.get("tracks", [])) + [t for t in old["tracks"] if t["id"] not in sent])
    text = store.read(path)
    meta, head, body = split_note(text)
    today = date.today().isoformat()

    # Table rows in the order you left them; removed tracks go last.
    rows, kept, gone, new_notes = [], [], [], []
    for t in data.get("tracks", []):
        o = by_id.get(str(t.get("id")))
        if not o:
            continue
        (gone if t.get("removed") else kept).append((o, t))
        note = clean(t.get("note"), 600)
        if note:
            new_notes.append(f"- {today} · {o['label']} · {note}")
    link = lambda o: (f"[{o['label']}](https://www.youtube.com/results?search_query={urllib.parse.quote_plus(o['label'])})"
                      if o["id"].startswith("q:") else f"[{o['label']}](https://www.youtube.com/watch?v={o['id']})")
    why = {}
    for line in body.splitlines():  # keep each row's original Why cell (wikilinks intact)
        c = cells_of(line) if line.lstrip().startswith("|") else []
        rid = row_id(c[1])[0] if len(c) > 4 else None
        if rid:
            why[rid] = c[-1].replace("|", "\\|")
    feel = lambda t: t.get("feel") if t.get("feel") in FEELS else ""
    for i, (o, t) in enumerate(kept, 1):
        you = num(str(t.get("you"))) if t.get("you") is not None else None
        rows.append(f"| {i} | {link(o)} | {fmt(o['curator'])} | {fmt(you)} | {feel(t)} | {why.get(o['id'], o['why'])} |")
    for o, t in gone:
        rows.append(f"| – | {link(o)} | {fmt(o['curator'])} | removed | {feel(t)} | {why.get(o['id'], o['why'])} |")

    # rows this page can't show (a link that isn't YouTube's, say) are kept as they are
    section = ""
    for line in body.split("\n"):
        if line.startswith("## "):
            section = line[3:].strip().lower()
        c = cells_of(line) if section == "signal" and line.lstrip().startswith("|") else []
        if len(c) > 1 and c[0] != "#" and not re.fullmatch(r":?-+:?", c[0]) and not (len(c) > 4 and row_id(c[1])[0]) and any(c[1:]):
            rows.append(line)

    out, section, table_done = [], "", False
    for line in body.split("\n"):
        if line.startswith("## "):
            section = line[3:].strip().lower()
        if line.startswith(SOURCE_NOTES):
            line = f"{SOURCE_NOTES} {clean(data.get('sourceNotes'), 800)}".rstrip()
        if section == "signal" and line.lstrip().startswith("|"):
            if not table_done:
                out += TABLE_HEAD + rows
                table_done = True
            continue
        out.append(line)
    body = "\n".join(out).rstrip("\n")
    if new_notes:
        if "\n## Your notes" not in body:
            body += "\n\n## Your notes\n"
        body = body.rstrip("\n") + "\n" + "\n".join(new_notes)
    if re.search(r"^validated:.*$", head, re.M):
        head = re.sub(r"^validated:.*$", f"validated: {today}", head, flags=re.M)
    else:
        head = head.replace("\n---", f"\nvalidated: {today}\n---", 1)
    store.write(path, head + body + "\n")
    for vid, feel in turned:
        if vid in by_id:
            spread_feel(vid, by_id[vid]["label"], feel, rel_name(path))
    return parse(path)


# ---------------- profiles: each with its own playlists and listening, sharing one music library
# The first profile is the one that already exists (playlists in the Obsidian vault). New ones keep
# their playlists inside the app (Curator/profiles/<id>/Signals), or in any folder you choose, such
# as an Obsidian vault. Music, album art and lyrics are shared, so a song is only downloaded once.
PROFILES = DATA / "profiles.json"
DEFAULT_SIGNALS = SIGNALS
TASTE_STUB = """---
type: taste-model
title: Taste model (learned)
tags:
  - music
---

# Taste model (learned)

What the Curator learns from how you listen: your hearts, thumbs, kept lyric lines, comments, skips and plays.
"""


def profiles_data():
    d = read_json(PROFILES, {})
    if not d.get("profiles"):
        d = {"active": "main", "profiles": {"main": {"name": "You", "signals": str(DEFAULT_SIGNALS),
                                                     "listens": str(DATA / "listening.jsonl")}}}
        store.write_json(PROFILES, d)
    return d


def activate(pid=None):
    """Point the curator at one profile's playlists and listening log."""
    global SIGNALS, LISTENS
    d = profiles_data()
    pid = pid if pid in d["profiles"] else d.get("active") if d.get("active") in d["profiles"] else next(iter(d["profiles"]))
    p = d["profiles"][pid]
    SIGNALS, LISTENS = Path(p["signals"]), Path(p["listens"])
    try:
        SIGNALS.mkdir(parents=True, exist_ok=True)
        if not (SIGNALS / TASTE_NOTE).is_file():
            store.write(SIGNALS / TASTE_NOTE, TASTE_STUB)
    except OSError:
        pass
    if d.get("active") != pid:
        d["active"] = pid
        store.write_json(PROFILES, d)
    return pid


def profiles_list():
    d = profiles_data()
    out = []
    for pid, p in d["profiles"].items():
        folder = Path(p["signals"])
        n = sum(1 for f in folder.glob("*.md") if f.name not in (TASTE_NOTE, BLOCKED_NOTE, WALL_NOTE, PASSED_NOTE)) if folder.is_dir() else 0
        out.append({"id": pid, "name": p["name"], "signals": p["signals"], "inApp": str(DATA) in p["signals"], "notes": n})
    return {"active": d.get("active"), "profiles": out}


def profile_action(data):
    act, d = data.get("action"), profiles_data()
    if act == "new":
        name = clean(data.get("name"), 40)
        if not name:
            raise ValueError("Give the profile a name.")
        pid = re.sub(r"[^a-z0-9]+", "-", name.lower()).strip("-") or "profile"
        base, n = pid, 2
        while pid in d["profiles"]:
            pid, n = f"{base}-{n}", n + 1
        home = DATA / "profiles" / pid
        folder = Path(data["folder"]) if data.get("folder") else home / "Signals"
        if data.get("folder") and not folder.is_dir():
            raise ValueError("That folder doesn't exist.")
        home.mkdir(parents=True, exist_ok=True)
        d["profiles"][pid] = {"name": name, "signals": str(folder), "listens": str(home / "listening.jsonl")}
        store.write_json(PROFILES, d)
        activate(pid)
    elif act == "switch":
        if data.get("id") not in d["profiles"]:
            raise ValueError("No such profile.")
        with store.NOTES:
            activate(data["id"])
            renumber()                               # a sync may have changed it while another was open
    elif act == "rename":
        pid = data.get("id") or d["active"]
        name = clean(data.get("name"), 40)
        if pid not in d["profiles"] or not name:
            raise ValueError("Give the profile a name.")
        d["profiles"][pid]["name"] = name
        store.write_json(PROFILES, d)
    elif act == "folder":
        pid = data.get("id") or d["active"]
        folder = Path(clean(data.get("folder"), 400))
        if pid not in d["profiles"] or not folder.is_dir():
            raise ValueError("That folder doesn't exist.")
        d["profiles"][pid]["signals"] = str(folder)
        store.write_json(PROFILES, d)
        activate(pid)
    else:
        raise ValueError("Unknown action.")
    return profiles_list()


# ---------------- growing signals with the engine
import sys as _sys
_sys.path.insert(0, str(HERE))
import engine as curator_engine          # noqa: E402  (engine.py, beside this file)
import threads as curator_threads        # noqa: E402  (threads.py: the threads in the songs you love)
import kb as curator_kb                  # noqa: E402  (kb.py: what the curator has learned, kept in kb.sqlite)
import sources as curator_sources        # noqa: E402  (sources.py: every source at once, merged)
import updater as curator_updater        # noqa: E402  (updater.py: new versions from GitHub)
import extras as curator_extras          # noqa: E402  (extras.py: recent plays, volume levels, share codes, Last.fm)
import history as curator_history        # noqa: E402  (history.py: your listening from before the Curator)
import wall as curator_wall              # noqa: E402  (wall.py: covers to start from, around your answers)
import fresh as curator_fresh            # noqa: E402  (fresh.py: who near your taste just put something out)
import shelves as curator_shelves
GAINS = curator_extras.Gains(DATA / "gains.json")
LASTFM = curator_extras.LastFM(settings, save_settings, DATA / "scrobble-queue.json")


def import_shared(data):
    """A playlist a friend shared as a code: saved as your next numbered playlist, its songs then download."""
    sh = curator_extras.read_code(data.get("code"))
    if sh.get("needs_labels"):
        curator_extras.fill_labels(sh["tracks"])
    n = next_number()
    name = numbered(curator_engine.tidy(sh["title"]) or "Shared", n)
    urls = {f"{t['artist']} — {t['title']}" if t["artist"] else t["title"]: f"https://www.youtube.com/watch?v={t['id']}"
            for t in sh["tracks"]}
    text = curator_engine.note_text(name, n, sh["source"], sh["sourceId"], sh["carrier"] or "shared by a friend", "",
                                    [f"Shared with you: {sh['title']}."], sh["tracks"], made_stamp(),
                                    lambda label: urls.get(label, "https://www.youtube.com/results?search_query=" + urllib.parse.quote_plus(label)))
    text = text.replace("grown_by: curator engine", "grown_by: shared", 1).replace(
        ", generated by the Curator from", ", shared with you, generated from", 1)
    path = SIGNALS / file_name(name)
    store.write(path, text)
    return {"file": path.name, "title": name}


import sync as curator_sync               # noqa: E402  (sync.py: nearby devices, Wi-Fi sync, profile files)
SYNC = None


def keep_backup(why="daily", older_than=0):
    try:
        return store.backup(DATA, profiles_data()["profiles"], why, older_than)
    except Exception as e:
        print("Couldn't make a backup:", e)
        return None


def backup_loop():
    while True:
        keep_backup("daily", 20 * 3600)
        time.sleep(3600)


def backups_view():
    out = []
    for t, p in store.backups(DATA):
        try:
            out.append({"name": p.name, "at": t.isoformat(timespec="seconds"), "why": p.stem[18:], "size": p.stat().st_size})
        except OSError:
            pass
    return {"backups": out, "folder": str(DATA / "backups")}


def backup_action(d):
    if d.get("action") == "now":
        if not keep_backup("by hand"):
            raise ValueError("Couldn't make a backup. Is the drive full?")
        return backups_view()
    if d.get("action") != "restore":
        raise ValueError("Unknown action.")
    pid = profiles_data()["active"]
    notes, rows = store.look_in(DATA, str(d.get("name") or ""), pid)
    if not notes:
        raise ValueError("There are no playlists for this profile in that backup.")
    keep_backup("before a restore")
    with store.NOTES:
        at = {}                                          # which note is which playlist now
        for folder in (SIGNALS, SIGNALS / RADIO, SIGNALS / DELETED):
            for p in store.notes(folder):
                m = curator_sync.UID_RE.search(store.read(p))
                if m:
                    at[m.group(1)] = p
        n = 0
        for rel, text in notes.items():
            m = curator_sync.UID_RE.search(text)
            here = at.get(m.group(1)) if m else SIGNALS / rel
            dest = SIGNALS / rel
            dest.parent.mkdir(parents=True, exist_ok=True)
            if m and here is None and dest.exists():     # another playlist has that name now
                dest = dest.with_name(f"{dest.stem} (restored).md")
            if here is not None and here.is_file() and store.read(here) == text and here.parent == dest.parent:
                continue
            if here is not None and here.is_file() and here != dest:
                store.write(here if here.parent == dest.parent else dest, text)
                if here.parent != dest.parent:
                    store.remove(here)
            else:
                store.write(dest, text)
            n += 1
        with listen_lock:                                # plays: everything from both, nothing twice
            have = read_listens()
            key = lambda r: (r.get("ts"), r.get("event"), r.get("id"), r.get("at"))
            seen = {key(r) for r in have}
            more = [r for r in rows if key(r) not in seen]
            if more:
                store.write_rows(LISTENS, sorted(have + more, key=lambda r: str(r.get("ts", ""))))
        renumber()
    return dict(backups_view(), restored=n, plays=len(more))


def profile_paths(pid):
    p = profiles_data()["profiles"].get(pid)
    return (p["signals"], p["listens"]) if p else None


def profile_name(pid):
    p = profiles_data()["profiles"].get(pid)
    return p["name"] if p else ""


def every_profile():
    """[{"pid", "uid", "name"}]: the uid is the same on every device a profile syncs with."""
    d = profiles_data()
    fresh = [p for p in d["profiles"].values() if not p.get("uid")]
    for p in fresh:
        p["uid"] = os.urandom(16).hex()
    if fresh:
        store.write_json(PROFILES, d)
    return [{"pid": k, "uid": p["uid"], "name": p["name"]} for k, p in d["profiles"].items()]


def profile_uid(pid, uid):
    d = profiles_data()
    d["profiles"][pid]["uid"] = uid
    store.write_json(PROFILES, d)


def make_profile(name, uid=""):
    """A new, empty profile, without switching to it. Returns its id."""
    d = profiles_data()
    base = pid = re.sub(r"[^a-z0-9]+", "-", name.lower()).strip("-") or "profile"
    n = 2
    while pid in d["profiles"]:
        pid, n = f"{base}-{n}", n + 1
    home = DATA / "profiles" / pid
    (home / "Signals").mkdir(parents=True, exist_ok=True)
    d["profiles"][pid] = {"name": name, "signals": str(home / "Signals"), "listens": str(home / "listening.jsonl"), "uid": uid or os.urandom(16).hex()}
    store.write_json(PROFILES, d)
    return pid


def import_profile_bytes(raw):
    """A profile file (or one sent from a nearby device): added as a new profile, and switched to."""
    b = curator_sync.unpack_profile(raw)
    names = {p["name"] for p in profiles_data()["profiles"].values()}
    name = b["name"] if b["name"] not in names else (b["name"] + " (shared)")[:40]
    profile_action({"action": "new", "name": name})
    folder, listens = Path(SIGNALS), Path(LISTENS)
    for rel, text in b["notes"].items():
        dest = folder / rel
        dest.parent.mkdir(parents=True, exist_ok=True)
        store.write(dest, text)
    if b["listens"]:
        store.append_rows(listens, b["listens"])
    return {"name": name, "playlists": len(b["notes"])}


def export_profile(data):
    d = profiles_data()
    pid = d["active"]
    p = d["profiles"][pid]
    raw = curator_sync.pack_profile(p["name"], p["signals"], p["listens"], bool(data.get("history")))
    safe = re.sub(r'[^\w .-]+', "", p["name"]).strip() or "profile"
    if ANDROID:
        folder = Path(os.environ.get("CURATOR_MUSIC") or DATA).parent / "Shared"
    else:
        folder = Path.home() / "Downloads"
    folder.mkdir(parents=True, exist_ok=True)
    dest, i = folder / f"{safe}.curator", 2
    while dest.exists():
        dest, i = folder / f"{safe} ({i}).curator", i + 1
    dest.write_bytes(raw)
    return {"path": str(dest), "folder": str(folder), "size": len(raw), "name": dest.name}


def sync_action(d):
    act = d.get("action")
    s = SYNC
    if act == "on":
        s.set_enabled(True)
    elif act == "off":
        s.set_enabled(False)
    elif act == "name":
        name = clean(d.get("name"), 40)
        if not name:
            raise ValueError("Give this device a name.")
        s.cfg["name"] = name
        s._save()
    elif act == "songs":
        s.cfg["songs"] = bool(d.get("on"))
        s._save()
    elif act == "all":                               # every profile, not only the one linked when pairing
        s.cfg["all"] = bool(d.get("on"))
        s._save()
        if s.cfg["all"]:
            for pid in list(s.cfg["peers"]):
                threading.Thread(target=s.sync_with, args=(pid,), daemon=True).start()
    elif act == "pairing":
        s.open_pairing()
    elif act == "pair":
        near = s.nearby.get(d.get("id")) or {}
        if not near.get("addr"):
            raise ValueError("That device isn't in sight any more.")
        s.pair_with(near["addr"], d.get("code"))
        threading.Thread(target=s.sync_with, args=(d.get("id"),), daemon=True).start()
    elif act == "address":
        return dict(s.status(), added=s.add_address(str(d.get("address") or "")))
    elif act == "unpair":
        s.unpair(d.get("id"))
    elif act == "sync":
        r = s.sync_with(d.get("id"))
        if r.get("error"):
            raise ValueError(r["error"])
        if r.get("busy"):
            raise ValueError("A sync with that device is already running. Try again in a moment.")
    elif act == "prefs":
        s.set_prefs(d.get("data"))
    elif act == "send":
        kind = d.get("kind")
        if kind == "playlist":
            sig = parse(signal_path(d.get("file")))
            return s.send(d.get("id"), "playlist", sig["title"], curator_extras.share_code(sig, full=True).encode("utf-8"))
        if kind == "profile":
            pd = profiles_data()
            p = pd["profiles"][pd["active"]]
            raw = curator_sync.pack_profile(p["name"], p["signals"], p["listens"], bool(d.get("history")))
            return s.send(d.get("id"), "profile", p["name"], raw)
        raise ValueError("Send what?")
    elif act == "handoff":
        return s.send_handoff(d.get("id"), d.get("now") or {})
    elif act == "handoff-done":
        s.handoff = None
    elif act == "answer":
        return s.answer_offer(d.get("offer"), bool(d.get("yes")))
    else:
        raise ValueError("Unknown action.")
    return s.status()


def lastfm_action(data):
    act = data.get("action")
    if act == "connect":
        return LASTFM.connect()
    if act == "finish":
        return LASTFM.finish()
    if act == "disconnect":
        return LASTFM.disconnect()
    if act == "nowplaying":
        LASTFM.now_playing(clean(data.get("label"), 200), data.get("dur") if isinstance(data.get("dur"), (int, float)) else None)
        return {"ok": True}
    return LASTFM.status()
_kb = []

# ---------------- endless play: when a playlist runs out, it carries on with songs grown from what you loved
RADIO_BATCH = 4
radio_lock = threading.Lock()


_online = {"at": 0, "ok": True}


# ---------------- somewhere to start: your history, and the wall
_wall = []
_bringing = {"plays": None}
bring_lock = threading.Lock()


def the_wall():
    if not _wall:
        def tags_of(name):                               # only what is already known: a wall shouldn't wait for slow sources
            rec = knowledge().get("mix-artist:" + curator_engine.norm(name), fresh=False)
            return (rec or {}).get("tags") or {}
        _wall.append(curator_wall.Wall(curator_engine.Deezer(DATA / "cache" / "deezer"), tags_of))
    return _wall[0]


def the_fresh():
    return curator_fresh.Fresh(the_wall(), the_mb(), DATA / "cache", era_of=began)


def began(artist):
    """The year an artist began, if the Curator has read about them already."""
    rec = knowledge().get("artist:" + curator_threads.norm(artist), fresh=False)
    return rec.get("era") if rec else None


def of_now(label):
    """How far a song you love is likely to lead to people making music now: those near a 1960s act are mostly from the 1960s."""
    y = began(label.split(" — ")[0])
    return 1.5 if not y else 3 if y >= 1985 else 1 if y >= 1970 else .25


def fresh_file():
    return DATA / "cache" / f"fresh-{profiles_data()['active']}.json"


def shown(t):
    """A new-release tile as the page gets it."""
    return {k: t[k] for k in ("artist", "title", "art", "why", "album", "out", "kind", "young", "first", "record", "rank", "era", "tags") if k in t}


def fresh_kept():
    """What was gathered ahead of time for this profile, or {}."""
    kept = read_json(fresh_file(), {})
    return kept if kept.get("v") == 2 else {}                # the first ones were full of reissues


def fresh_ready(skip, known, n, mine=False):
    """What was gathered (and listened to) ahead of time, if it's from the last day and a half and there's enough you
    haven't seen. mine: your own artists' new records too, one in three."""
    kept = fresh_kept()
    if time.time() - (kept.get("at") or 0) > 36 * 3600:
        return None
    no = {curator_engine.norm(a) for a in skip}
    left = lambda k: [t for t in kept.get(k) or [] if curator_engine.norm(t["artist"]) not in no and song_key(f"{t['artist']} — {t['title']}") not in known]
    tiles = left("tiles")
    for i, t in enumerate(left("mine") if mine else []):
        tiles.insert(min(len(tiles), i * 3), t)
    return {"tiles": tiles[:n], "around": kept["around"], "yours": kept["around"]} if len(tiles) >= min(n, 8) else None


# covers found so far for a page that's waiting: {turn: [tile]}
_found_now = {}


def finding(turn):
    if len(_found_now) > 12:
        _found_now.pop(next(iter(_found_now)), None)
    _found_now[turn] = []
    return _found_now[turn]


fresh_lock = threading.Lock()


def gather_fresh():
    with fresh_lock:                                     # the Albums page may be asking for the same thing
        return _gather_fresh()


def _gather_fresh():
    """Quietly, once a day: new releases near what this profile loves, the ones that sound most like it first."""
    sigs, at = all_signals(), fresh_file()
    around = wall_yours(sigs, [], None, 12, of_now)
    if len(around) < 3:
        return False                                     # too little to go by yet
    artists = sorted({t["artist"] for s in sigs for t in s["tracks"] if t["artist"] and not t["removed"]} | {s["source"].split(" — ")[0] for s in sigs if s["sourceId"]})
    known, blocked = {song_key(t["label"]) for s in sigs for t in s["tracks"]}, blocked_artists()
    yours = own_artists(sigs, blocked)
    f, prof = the_fresh(), EARS.profile(loved_ids(sigs)) if not ANDROID else None
    tiles = f.build(answers=around, skip=artists + blocked, n=54, known=known, limit=600, seconds=240, wait=True)
    mine = f.mine(yours, known)
    keep = lambda: store.write_json(at, {"v": 2, "at": time.time(), "around": around, "tiles": [shown(t) for t in tiles], "mine": [shown(t) for t in mine]})
    if tiles:
        keep()                                           # there to look at while the rest of this goes on
        for t in tiles[:18]:
            name_cover(t["art"], t["artist"], t["title"], t["album"])
            cover_ahead(t["art"], -1)
    if prof and len(tiles) >= 6:
        EARS.score(tiles, prof, limit=48, seconds=240)
        place = {id(t): 1 - i / len(tiles) + 1.2 * (t.get("sound") or 0) for i, t in enumerate(tiles)}
        tiles.sort(key=lambda t: -place[id(t)])
        for t in tiles:
            if (t.get("sound") or 0) > .35:
                t["why"] += " · sounds like what you keep"
        keep()
    print(f"New releases: {len(tiles)} near your taste, {len(mine)} by artists you have.")
    return bool(tiles)


def own_artists(sigs, blocked):
    """Your artists, best loved first."""
    no = {curator_engine.norm(x) for x in blocked}
    return [a for a, _ in Counter(e["label"].split(" — ")[0] for e in thread_evidence(sigs) if e["weight"] > 0).most_common(40) if curator_engine.norm(a) not in no]


def fresh_ahead():
    time.sleep(60)
    tried = {}
    while True:
        try:
            f = fresh_file()
            old = time.time() - (fresh_kept().get("at") or 0) > 20 * 3600
            quiet = not gen["running"] and (time.time() - PLAYING[0] > 60 or not fresh_kept())
            if old and quiet and time.time() - tried.get(f.name, 0) > 6 * 3600 and internet():
                tried[f.name] = time.time()
                gather_fresh()
            f = shelves_file()
            old = time.time() - (shelves_kept().get("at") or 0) > 20 * 3600
            if old and time.time() - PLAYING[0] > 60 and not gen["running"] and time.time() - tried.get(f.name, 0) > 6 * 3600 and internet():
                tried[f.name] = time.time()
                gather_shelves(listen=True)
            if internet():
                album_years()
        except Exception as e:
            print("New releases:", e)
        time.sleep(120)


# ---------------- albums to suggest, under your own on the Albums page (shelves.py)
PASSED_NOTE = "Albums passed on.md"
shelf_lock, gather_shelves_lock, _shelving, _mb, _years_tried = threading.Lock(), threading.Lock(), {}, [], {}


def the_mb():
    """One MusicBrainz between everything that asks about albums, so they share its one question a second. It starts
    again after an hour, in case it had stopped answering."""
    if not _mb or time.time() - _mb[0][0] > 3600:
        _mb[:] = [(time.time(), curator_threads.MusicBrainz(DATA / "cache" / "musicbrainz"))]
        _mb[0][1].patience = 45                          # busy now is not busy for good: this work can wait
    return _mb[0][1]


def the_shelves():
    return curator_shelves.Shelves(the_wall(), the_mb())


def shelves_file():
    return DATA / "cache" / f"shelves-{profile_now()}.json"


def shelves_kept():
    kept = read_json(shelves_file(), {})
    return kept if kept.get("v") == 2 else {}


def passed_albums():
    try:
        return [l[2:].strip() for l in store.read(SIGNALS / PASSED_NOTE).splitlines() if l.startswith("- ") and " — " in l]
    except OSError:
        return []


@store.locked
def shelf_no(d):
    """Not for me: {"artist", "album", "on"}. That album isn't suggested again, nor others by someone new to you."""
    artist, album = clean(d.get("artist"), 120).replace("\n", " ").strip(), clean(d.get("album"), 200).replace("\n", " ").strip()
    if not artist or not album:
        raise ValueError("Which album?")
    label = f"{artist} — {album}"
    rows = [l for l in passed_albums() if l != label] + ([label] if d.get("on", True) else [])
    SIGNALS.mkdir(parents=True, exist_ok=True)
    store.write(SIGNALS / PASSED_NOTE,
        "---\ntype: curator-passed-albums\ntags:\n  - music\n---\n\n# Albums passed on\n\n"
        "Albums you said weren't for you. The Curator doesn't suggest them again, nor other albums by an artist you don't "
        "have already. Delete a line to change your mind.\n\n" + "".join(f"- {l}\n" for l in rows))
    return {"ok": True}


def shelf_taste(sigs):
    """What the rows start from: {artist: [(song, weight, why)]}, hearts on album songs included."""
    loved = {}
    for e in thread_evidence(sigs):
        if e["weight"] >= 2 and " — " in e["label"]:
            a, t = e["label"].split(" — ", 1)
            loved.setdefault(a, []).append((t, e["weight"], e["why"] or "which you keep"))
    for m in album_manifests():
        for t in m["tracks"]:
            if t["feel"] in ("love", "up"):
                a, w = t.get("artist") or m["artist"], 3 if t["feel"] == "love" else 2
                if song_key(f"{a} — {t['title']}") not in {song_key(f"{a} — {x[0]}") for x in loved.get(a, [])}:
                    loved.setdefault(a, []).append((t["title"], w, "which you loved" if w == 3 else "which you gave a thumbs up"))
    return loved


def shelf_rows(rows):
    """The rows without what has since been downloaded, passed on or blocked."""
    same, n = curator_shelves.same, curator_engine.norm
    mine, passed = album_manifests(), passed_albums()
    have, ids = {same(m["artist"], m["title"]) for m in mine}, {m.get("deezer") for m in mine}
    no, off = {same(*l.split(" — ", 1)) for l in passed}, {n(l.split(" — ")[0]) for l in passed}
    blocked = {n(a) for a in blocked_artists()}
    keep = lambda k, c: (c["id"] not in ids and same(c["artist"], c["title"]) not in have | no and n(c["artist"]) not in blocked
                         and not (n(c["artist"]) in off and (k == "evening" or c.get("stranger"))))
    return {k: [{x: c[x] for x in ("id", "artist", "title", "year", "art", "why", "song", "type") if x in c} for c in v if keep(k, c)]
            for k, v in rows.items()}


def shelves_view():
    """GET /api/shelves: the three rows as they are, and whether they're still being gathered for the first time."""
    pid, kept = profile_now(), shelves_kept()
    old = time.time() - (kept.get("at") or 0) > 36 * 3600
    with shelf_lock:
        s = _shelving.setdefault(pid, {"on": False, "tried": 0})
        if old and not s["on"] and time.time() - s["tried"] > 300 and not gen["running"]:
            s.update(on=True, tried=time.time())

            def run():
                try:
                    gather_shelves()
                except Exception as e:
                    print("Albums to suggest:", e)
                finally:
                    s["on"] = False
            threading.Thread(target=run, daemon=True).start()
        on = s["on"]
    kept = shelves_kept()                                    # read after "on", so "finished" always comes with all of it
    return {"rows": shelf_rows(kept.get("rows") or {}), "busy": on and not kept.get("at")}


def gather_shelves(listen=False):
    """Find the three rows for this profile and keep them for the day. The first time, what's found shows as it comes."""
    with gather_shelves_lock:
        pid, f, sigs = profile_now(), shelves_file(), all_signals()
        kept = shelves_kept()
        first_time = not kept.get("at")
        if time.time() - (kept.get("at") or 0) < 3 * 3600:
            return True
        loved, mine, passed = shelf_taste(sigs), album_manifests(), passed_albums()
        around = [l.split(" — ")[0] for l in wall_yours(sigs, [], None, 8)]
        around += [m["artist"] for m in sorted(mine, key=lambda m: m.get("added") or "", reverse=True)[:3]]      # getting an album says something too
        around = list(dict.fromkeys(around))
        if not around:
            return False                                     # nothing to go by yet
        same = curator_shelves.same
        no, own = {same(*l.split(" — ", 1)) for l in passed}, {same(m["artist"], m["title"]) for m in mine}
        artists = {t["artist"] for s in sigs for t in s["tracks"] if t["artist"] and not t["removed"]} | {s["source"].split(" — ")[0] for s in sigs if s["sourceId"]}
        artists |= {m["artist"] for m in mine} | {l.split(" — ")[0] for l in wall_liked()}
        known = {song_key(t["label"]) for s in sigs for t in s["tracks"]} | {song_key(f"{t.get('artist') or m['artist']} — {t['title']}") for m in mine for t in m["tracks"]}
        blocked = {curator_engine.norm(a) for a in blocked_artists()}
        loved = {a: v for a, v in loved.items() if curator_engine.norm(a) not in blocked}
        skip = sorted(artists) + blocked_artists() + [l.split(" — ")[0] for l in passed]
        sh, rows, prof = the_shelves(), {}, EARS.profile(loved_ids(sigs)) if listen and not ANDROID else None

        def put(k, cards, done=False):
            rows[k] = list(cards)
            for c in cards:
                name_cover(c["art"], c["artist"], c["song"], c["title"])
                cover_ahead(c["art"], -1)
            if done or first_time:                           # yesterday's rows stay up until today's are whole
                store.write_json(f, {"v": 2, "at": time.time() if done else 0, "rows": {r: [{x: y for x, y in c.items() if x not in ("preview", "dzid", "sound")} for c in v]
                                                                                    for r, v in rows.items()}})
        new = sh.lately(sorted(loved, key=lambda a: -sum(x[1] for x in loved[a]))[:40], own, no, known)
        put("new", new)
        there = {same(c["artist"], c["title"]) for c in new}     # an album is in one row only
        put("deep", sh.deep(loved, own, no | there, known, found=lambda c: put("deep", c)))
        ev = sh.evening(around, skip, own, no, known, n=18 if prof else 12, found=lambda c: put("evening", c))
        if prof and len(ev) >= 6:                            # the ones that sound most like what you keep, first
            EARS.score(ev, prof, limit=18, seconds=150)
            place = {id(c): 1 - i / len(ev) + 1.2 * (c.get("sound") or 0) for i, c in enumerate(ev)}
            ev.sort(key=lambda c: -place[id(c)])
        put("evening", ev[:12])
        if profile_now() == pid and time.time() - (fresh_kept().get("at") or 0) > 36 * 3600:
            gather_fresh()
        for t in (fresh_kept().get("tiles") or []) if profile_now() == pid else []:
            if t.get("kind") in ("Album", "EP") and t.get("record") and same(t["artist"], t["album"]) not in own | no and curator_engine.norm(t["artist"]) not in blocked:
                new.append({"id": t["record"], "artist": t["artist"], "title": curator_shelves.bare(t["album"]), "year": t["out"][:4], "art": t["art"], "song": t["title"],
                            "type": t["kind"].lower(), "stranger": True,
                            "why": " · ".join(["New band"] * bool(t.get("young")) + [curator_fresh.when(t["out"])] + t["why"].split(" · ")[1:])})
        put("new", new[:18], True)
        print(f"Albums to suggest: {', '.join(f'{len(v)} {k}' for k, v in rows.items())}.")
        return True


# ---------------- the year an album first came out: catalogues date many by their reissue
@store.locked
def set_first_year(path, first):
    m = read_json(path, {})
    if m.get("tracks"):
        store.write_json(path, dict(m, first=first), keep=False)


def album_years():
    """Look up the first year of each album that hasn't got one yet."""
    for m in album_manifests(True):
        busy = album_jobs.get(m.get("deezer"))
        if "first" in m or (busy and not busy.get("finished")) or time.time() - _years_tried.get(m["path"], 0) < 1200:
            continue
        _years_tried[m["path"]] = time.time()
        firsts = the_mb().first_records(m["artist"], curator_shelves.key)
        if firsts is not None:                               # it answered: an album it doesn't know keeps the catalogue's year
            set_first_year(m["path"], curator_shelves.first_year(firsts, m["title"], m.get("year")))


def disco_years(aid, name):
    """{album id: year} for an artist's albums, where the catalogue gives a later one."""
    firsts = the_mb().first_records(clean(name, 120), curator_shelves.key) or {}
    return {str(a["id"]): y for a in album_list(aid) if (y := curator_shelves.first_year(firsts, a["title"], a["year"])) != a["year"]}


def wall_genre(text):
    """Songs to start any genre from: artists people on MusicBrainz file under it, and the ones the Curator already knows."""
    t = clean(text, 40).strip()
    tag = curator_threads.tag_name(t)
    if len(curator_engine.norm(tag)) < 2:
        raise ValueError("Type a genre, like ethio jazz or bluegrass.")
    names = curator_threads.MusicBrainz(DATA / "cache" / "musicbrainz").by_tag(tag)
    seen = {curator_engine.norm(n) for n, _ in names or []}
    mine = [s for s in curator_feeling.seeds([tag], knowledge()) if " — " not in s and curator_engine.norm(s) not in seen]
    blocked = {curator_engine.norm(a) for a in blocked_artists()}
    try:
        songs = the_wall().genre([(n, c) for n, c in (names or [])[:24] + [(n, 1) for n in mine[:6]] if curator_engine.norm(n) not in blocked])
    except OSError:
        songs, names = [], None
    if not songs:
        raise ValueError("Couldn't reach the music catalogue. Check the internet and try again." if names is None
                         else f"No artists filed under “{t}” yet. Try a broader or more common name for it.")
    return {"tag": tag, "songs": songs}


def wall_view(d):
    """Covers to choose from. warm: gather them quietly. history: from what you played most before."""
    if d.get("genre"):
        return wall_genre(d["genre"])
    labels = lambda k, n: [clean(x, 200) for x in (d.get(k) or [])[:n] if isinstance(x, str) and " — " in x]
    seen = [clean(x, 120) for x in (d.get("seen") or [])[:400] if isinstance(x, str)]
    try:
        n = max(1, min(24, int(d.get("n") or 18)))
        years = tuple(int(y) for y in d["years"][:2]) if d.get("years") else None
    except (TypeError, ValueError):
        raise ValueError("Something went wrong. Start the quiz again.")
    h = curator_history.load(LISTENS) if d.get("history") else None
    answers, loved = labels("answers", 4), labels("loved", 4)
    if h and not loved:
        return {"tiles": curator_history.tiles(h, seen + blocked_artists(), n)}
    around, known = [], ()
    if d.get("browse"):                                  # the wall as a page of its own: some songs of yours to look around too
        sigs = all_signals()
        if not loved and not d.get("near"):              # near: only around the star that was tapped, on Constellations
            around = wall_yours(sigs, d.get("tags") or [], years, 2 if answers else 8 if d.get("new") else 4, of_now if d.get("new") else None)
        artists = {t["artist"] for s in sigs for t in s["tracks"] if t["artist"] and not t["removed"]} | {s["source"].split(" — ")[0] for s in sigs if s["sourceId"]}
        known = {song_key(t["label"]) for s in sigs for t in s["tracks"]} | {song_key(s["source"]) for s in sigs} | {song_key(l) for l in wall_liked()}
        if d.get("fresh"):
            seen += sorted(artists) + [l.split(" — ")[0] for l in wall_liked()] + [a for a, _ in (curator_history.load(LISTENS) or {}).get("artists", [])]
        if not answers and not loved and not around:
            return {"tiles": [], "around": []}
    if not answers and not loved and not around:
        raise ValueError("Pick something first.")
    skip = seen + blocked_artists() + ([a for a, _ in h["artists"]] if h else [])       # around your history: artists new to you
    kw = dict(answers=answers + around, loved=loved, years=years, tags=[clean(t, 60) for t in (d.get("tags") or [])[:8]], skip=skip, n=n)
    if d.get("browse"):
        kw.update(known=known, vary=True)
    stars = finding(clean(d.get("turn"), 40)) if d.get("near") else None
    def found(t):                                        # its cover starts coming while the rest of the wall is still being gathered
        name_cover(t["art"], t["artist"], t["title"], t.get("album", ""))
        cover_ahead(t["art"])
        if stars is not None:                            # and a star shows as soon as it's found
            stars.append(shown(t))
    if d.get("new"):                                     # only what came out in the last year
        if not answers and not loved and not d.get("tags") and (kept := fresh_ready(skip, known, n, not d.get("fresh"))):
            return kept
        so_far = finding(clean(d.get("turn"), 40))
        def now(t):                                      # the page shows each one as it comes
            found(t)
            so_far.append(shown(t))
        own = [] if d.get("fresh") else own_artists(sigs, skip)
        try:
            tiles = the_fresh().build(answers=kw["answers"], loved=loved, tags=kw["tags"], skip=skip, own=own, n=n, known=known, found=now, seconds=40)
        except OSError:
            raise ValueError("Couldn't reach the music catalogue. Check the internet and try again.")
        return {"tiles": [shown(t) for t in tiles], "around": loved or answers + around, "yours": around}
    if d.get("warm"):
        if len(answers) >= 3:                            # by now most of this wall will be on the real one
            kw["found"] = found
            kw["n"] = 9
        the_wall().warm(**kw)
        return {"ok": True}
    try:
        info = {}
        if d.get("near"):
            kw["info"] = info
        tiles = the_wall().build(**kw, found=found)
        for t in tiles:                                  # whose cover it is, in case it has to come from elsewhere
            name_cover(t["art"], t["artist"], t["title"], t.pop("album", ""))
        return {"tiles": tiles, "around": loved or answers + around, "yours": around, **({"info": info} if info else {})}
    except OSError:
        raise ValueError("Couldn't reach the music catalogue. Check the internet and try again.")


def about_artist(d):
    """What an artist's music is called and when it began, and which of that they share with others: asked for one at a
    time, when you look at a song on Constellations. {"artist", "from": [artists]}"""
    name = clean(d.get("artist"), 120)
    if not name:
        raise ValueError("Which artist?")
    known = the_wall().tags_of

    def read(a):
        tags, rec = dict(known(a)), knowledge().get("artist:" + curator_threads.norm(a), fresh=False) or {}
        tags = tags or rec.get("tags") or {}
        if not tags:
            rec = the_mb().artist(a) or {}
            tags = rec.get("tags") or {}
        return tags, rec
    tags, rec = read(name)
    say = lambda t: [x for x, _ in sorted(t.items(), key=lambda x: (x[0] in curator_threads.GENERIC, -x[1]))]
    mine = {}
    for a in [clean(a, 120) for a in (d.get("from") or [])[:4] if isinstance(a, str)]:
        for t in read(a)[0]:
            mine.setdefault(t, a)
    both = [t for t in say(tags) if t in mine and t not in curator_threads.GENERIC]
    return {"tags": say(tags)[:5], "shared": both[:3]}


def history_action(d):
    if d.get("action") == "forget":
        curator_history.forget(LISTENS)
    elif d.get("action") == "name":
        user = clean(d.get("user"), 80).strip().lstrip("@").strip("/").rsplit("/", 1)[-1]        # a pasted profile address works too
        if not user:
            raise ValueError("Type your user name.")
        listens = LISTENS
        curator_history.save(listens, curator_history.from_name(
            "listenbrainz" if d.get("service") == "listenbrainz" else "lastfm", user, settings().get("lastfm_key", "")))
    return dict(curator_history.view(curator_history.load(LISTENS)), key=bool(settings().get("lastfm_key")))


def history_file(name, stream, size, first, last):
    """A history file straight from the page: read, counted and thrown away. Several can come one after another."""
    if size <= 0 or size > 1_000_000_000:
        raise ValueError("That file is empty." if size <= 0 else "That file is too big.")
    fd, tmp = tempfile.mkstemp(prefix="curator-history-")
    try:
        with os.fdopen(fd, "wb") as f:
            left = size
            while left:
                b = stream.read(min(left, 1 << 20))
                if not b:
                    raise ValueError("The file didn't arrive whole. Try again.")
                f.write(b)
                left -= len(b)
        with bring_lock:
            if first or _bringing["plays"] is None:
                _bringing["plays"] = curator_history.Plays()
            curator_history.read_file(tmp, clean(name, 120), _bringing["plays"])
            if not last:
                return {"ok": True}
            plays, _bringing["plays"] = _bringing["plays"], None
            return curator_history.view(curator_history.save(LISTENS, plays))
    finally:
        try:
            os.unlink(tmp)
        except OSError:
            pass


def internet():
    """Is the music catalogue reachable? Checked at most once a minute, in about four seconds at worst."""
    if time.time() - _online["at"] < 60:
        return _online["ok"]
    try:
        with net_open(urllib.request.Request("https://api.deezer.com/genre", headers={"User-Agent": UA}), timeout=4):
            ok = True
    except urllib.error.HTTPError:
        ok = True                                  # it answered, even if not with what we asked
    except Exception:
        ok = False
    _online.update(at=time.time(), ok=ok)
    return ok


def radio_signals():
    folder = SIGNALS / RADIO
    return parse_all(folder)


def radio_note(parent):
    """A new radio session: a note in Signals/Radio, so hearts, skips and plays on its songs count like any other."""
    folder = SIGNALS / RADIO
    folder.mkdir(parents=True, exist_ok=True)
    base = f"Radio from {NUMBER_RE.sub('', parent['title'])}" if parent else "Radio from your liked songs"
    stamp = datetime.now().strftime("%Y-%m-%d %H.%M")
    title = f"{base} ({stamp})"
    path = folder / file_name(title)
    src = parent["source"] if parent else ""
    src_id = parent.get("sourceId", "") if parent else ""
    from_line = f'from: "[[{Path(parent["file"]).stem}]]"\n' if parent else ""
    store.write(path, f'''---
type: radio
uid: {secrets.token_hex(6)}
title: {title}
created: {made_stamp()}
source: "{src}"
source_id: {src_id}
{from_line}grown_by: endless play
tags:
  - music
  - radio
---

# {title}

Endless play, carrying on from {parent['title'] if parent else 'your liked songs'}. Keep it as a signal to give it a number.

**Source:** [{src or "—"}](https://www.youtube.com/watch?v={src_id})

**Your notes on the source:**

## Signal

{TABLE_HEAD[0]}
{TABLE_HEAD[1]}
''')
    return path


@store.locked
def add_rows(path, rows):
    """Append songs to a note's table (the table is the note's last section in a radio note)."""
    text = store.read(path).rstrip("\n")
    n = sum(1 for line in text.split("\n") if line.startswith("| ") and "youtube.com/watch" in line)
    lines = [f"| {n + i} | [{r['label']}](https://www.youtube.com/watch?v={r['id']}) | {r['score']:.2f} |  |  | "
             f"{r['why'].replace('|', '/')} |" for i, r in enumerate(rows, 1)]
    store.write(path, text + "\n" + "\n".join(lines) + "\n")


def radio(data):
    """The next few songs for endless play.

    The seed, strongest first: songs you hearted or gave a thumbs up (in this playlist and this radio session),
    the playlist's original song as an anchor whose pull weakens a little with every batch (faster with
    Wander), and songs you played to the end. Songs you skipped or turned down steer away. The engine with
    threads grows candidates from the top seeds; anything you already have is left out. Without internet,
    it picks from songs already downloaded that fit your threads."""
    with radio_lock:
        parent = parse(signal_path(data["from"])) if data.get("from") else None
        sess_path = signal_path(data["session"]) if data.get("session") else radio_note(parent)
        sess = parse(sess_path)
        batch = len(sess["tracks"]) // RADIO_BATCH
        wander = bool(data.get("wander"))
        anchor = max(.15, 1 - (.25 if wander else .1) * batch)
        finished = {str(x) for x in data.get("finished") or []}
        skipped = {str(x) for x in data.get("skipped") or []}
        loved = {str(x) for x in data.get("loved") or []}

        # the evidence, from the playlist, the session so far and what the page saw you do
        weight, label_of = {}, {}
        for s in [parent, sess]:
            for t in (s or {}).get("tracks", []):
                label_of[t["id"]] = t["label"]
                w = {"love": 3, "up": 2, "down": -3}.get(t["feel"], 0) + (2 if t["id"] in loved else 0)
                w += 1 if t["id"] in finished else 0
                w -= 2 if t["id"] in skipped else 0
                if w:
                    weight[t["id"]] = weight.get(t["id"], 0) + w
        for lid in loved - set(label_of):                     # hearts from other playlists, this session
            for s in all_signals():
                for t in s["tracks"]:
                    if t["id"] == lid:
                        label_of[lid] = t["label"]; weight[lid] = weight.get(lid, 0) + 2
        evidence = [{"artist": label_of[i].split(" — ")[0], "label": label_of[i], "weight": w,
                     "why": "which you loved" if w >= 3 else "which you liked" if w >= 2 else "which you played through"}
                    for i, w in weight.items() if " — " in label_of.get(i, "")]
        if parent and " — " in parent["source"]:
            evidence.append({"artist": parent["source"].split(" — ")[0], "label": parent["source"],
                             "weight": 3 * anchor, "why": "the song this signal was generated from"})
        avoid = {curator_engine.norm(label_of[i].split(" — ")[0]) for i, w in weight.items() if w < 0 and i in label_of} \
            | {curator_engine.norm(a) for a in blocked_artists()}

        have = {t["label"] for s in all_signals() + deleted_signals() + radio_signals() for t in s["tracks"]}
        have |= {s["source"] for s in all_signals() + radio_signals()}
        seeds = sorted([e for e in evidence if e["weight"] > 0], key=lambda e: -e["weight"])[:3]
        # what the songs you're enjoying right now sound like (hearted ones count more), for listening to candidates
        fav = [i for i, w in sorted(weight.items(), key=lambda x: -x[1]) if w > 0 for _ in range(min(3, int(w)))]
        if parent and parent.get("sourceId"):
            fav += [parent["sourceId"]] * max(1, round(2 * anchor))
        prof = EARS.profile(fav) if fav else None
        picks, how = [], "online"
        if internet():
            try:
                picks = _radio_online(seeds, evidence, have, avoid, anchor, wander, prof)
            except Exception as e:
                print(f"[radio] going offline: {e}", flush=True)
        if not picks:
            how = "offline"
            skip_ids = {t["id"] for x in [parent, sess] for t in (x or {}).get("tracks", [])} | {(parent or {}).get("sourceId")}
            picks = _radio_offline(evidence, skip_ids, avoid, prof)
        if not picks:
            raise ValueError("Couldn't find more songs right now.")
        add_rows(sess_path, picks)
        try:
            TUNER.record([dict(p["c"], label=p["label"]) for p in picks if p.get("c")], rel_name(sess_path), "endless")
        except Exception as e:
            print("Self-tuning:", e)
        new_ids = [p["id"] for p in picks]
        if how == "online":
            start_downloads({"signal": RADIO, "tracks": [{"id": p["id"], "label": p["label"]} for p in picks]})
        out = parse(sess_path)
        local = local_files()
        return {"session": rel_name(sess_path), "title": out["title"], "how": how, "anchor": round(anchor, 2),
                "tracks": [dict(t, local=local.get(t["id"], "")) for t in out["tracks"] if t["id"] in new_ids]}


def _radio_online(seeds, evidence, have, avoid, anchor, wander, prof=None):
    mb = curator_sources.Ensemble(curator_threads.MusicBrainz(DATA / "cache" / "musicbrainz", kb=knowledge()),
                                  knowledge(), DATA / "cache" / "sources", lastfm_key=settings().get("lastfm_key", ""),
                                  discogs_token=settings().get("discogs_token", ""))
    ths = curator_threads.learn(evidence, mb, most=3)
    eng = curator_engine.Engine(curator_engine.Deezer(DATA / "cache" / "deezer"))
    eng.related = getattr(mb, "similar", None)
    hood, seen = None, set()
    for sd in seeds:
        a, _, t = sd["label"].partition(" — ")
        try:
            h = eng.neighbourhood(a, t)
        except ValueError:
            continue
        if hood is None:
            hood = h
            seen = {curator_engine.norm(c["artist"] + " " + c["title"]) for c in h["cands"]}
        else:
            for c in h["cands"]:
                k = curator_engine.norm(c["artist"] + " " + c["title"])
                if k not in seen:
                    seen.add(k); hood["cands"].append(c)
    if not hood:
        return []
    curator_threads.apply(hood, ths, mb)
    have_n = {curator_engine.norm(x) for x in have}
    # close: near the seeds and on a thread; wander: further out, still on a thread
    lo, hi = (-.7, .35) if wander else (-.1, .9)
    W = TUNER.weights()
    pool = []
    for c in hood["cands"]:
        label = f"{c['artist']} — {c['title']}"
        if curator_engine.norm(label) in have_n or curator_engine.norm(c["artist"]) in avoid or c.get("drop"):
            continue
        fit = (W["thread"] / .15) * 2 * c.get("tscore", 0) + (1 if lo <= c["close"] <= hi else 0) \
            - (.6 if c["ring"] == 0 and anchor < .5 else 0)
        pool.append((fit, c))
    pool.sort(key=lambda x: -x[0])
    # listen to the front-runners' previews: songs that sound like what you're enjoying move up
    if prof and not ANDROID and EARS.installed():
        front = [c for _, c in pool[:16]]
        try:
            EARS.score(front, prof, limit=16)
        except Exception as e:
            print("[radio] listening:", e)
        k = (W["sound"] / .2) * 1.5
        def first(p):
            got, arts = [], set()
            for _, c in p:
                if c["artist"].lower() not in arts and len(got) < RADIO_BATCH:
                    arts.add(c["artist"].lower()); got.append(f"{c['artist']} — {c['title']}")
            return got
        before = first(pool)
        pool = sorted(((f + k * (c.get("sound") or 0), c) for f, c in pool), key=lambda x: -x[0])
        after = first(pool)
        heard = sum(1 for c in front if c.get("sound") is not None)
        if heard:
            TUNER.note_run({"kind": "endless", "heard": heard, "seed": seeds[0]["label"] if seeds else "",
                            "where": "Endless play", "in": [x for x in after if x not in before],
                            "out": [x for x in before if x not in after]})
    out, artists = [], set()
    for fit, c in pool:
        if len(out) >= RADIO_BATCH or c["artist"].lower() in artists:
            continue
        try:
            vid, label = resolve_track(f"{c['artist']} — {c['title']}")
        except ValueError:
            continue
        artists.add(c["artist"].lower())
        why = curator_threads.why(c, hood["A"]["name"], hood["era0"], lambda y: f"{y // 10 * 10}s") or \
            f"Generated from {hood['A']['name']}."
        if (c.get("sound") or 0) >= .5:
            why = why.rstrip() + " Sounds like the songs you're enjoying."
        out.append({"id": vid, "label": f"{c['artist']} — {c['title']}", "score": c["close"], "why": why, "c": c})
    return out


def _radio_offline(evidence, skip_ids, avoid, prof=None):
    """No internet: songs already downloaded, on your threads by what the knowledge base knows, not played lately."""
    local = local_files()
    recent_ids = {r.get("id") for r in read_listens()[-300:]}
    kb = knowledge()
    want = {}
    for e in evidence:
        if e["weight"] <= 0:
            continue
        rec = kb.get("mix-artist:" + curator_threads.norm(e["artist"]), fresh=False)
        for t, v in (rec or {}).get("tags", {}).items():
            want[t] = want.get(t, 0) + v * e["weight"]
    pool = []
    for s in all_signals():
        for t in s["tracks"]:
            if t["id"] not in local or t["id"] in recent_ids or t["id"] in skip_ids or t["removed"] or t["feel"] == "down":
                continue
            artist = t["label"].split(" — ")[0]
            if curator_engine.norm(artist) in avoid:
                continue
            rec = kb.get("mix-artist:" + curator_threads.norm(artist), fresh=False)
            fit = sum(want.get(tag, 0) * v for tag, v in (rec or {}).get("tags", {}).items())
            fit += 2 if t["feel"] in ("love", "up") else 0
            snd = EARS.sound_of(t["id"]) if prof else None     # measured on the PC, synced to the phone too
            if snd:
                sim = curator_sound.cosine(snd.get("clap"), prof.get("clap")) if snd.get("clap") and prof.get("clap") \
                    else curator_sound.cosine(snd["vec"], prof["vec"])
                t = dict(t, _sound=sim or 0)
            pool.append((fit, t, s))
    sims = [t["_sound"] for _, t, _ in pool if "_sound" in t]
    if len(sims) >= 4:                                     # how much more alike than the rest, as in sound.py
        mu = sum(sims) / len(sims)
        sd = (sum((x - mu) ** 2 for x in sims) / len(sims)) ** .5 or 1
        k = (TUNER.weights()["sound"] / .2) * 3
        pool = [(f + k * max(-1, min(1, (t["_sound"] - mu) / (2 * sd))) if "_sound" in t else f, t, s) for f, t, s in pool]
    pool.sort(key=lambda x: -x[0])
    out, artists = [], set()
    for fit, t, s in pool:
        a = t["label"].split(" — ")[0].lower()
        if a in artists or len(out) >= RADIO_BATCH:
            continue
        artists.add(a)
        out.append({"id": t["id"], "label": t["label"], "score": 0.0, "why": f"Offline: from {s['title']}, already on this device."})
    return out


@store.locked
def keep_radio(data):
    """Keep a radio session as a numbered signal of its own."""
    path = signal_path(data.get("session"))
    s = parse(path)
    n = next_number()
    title = numbered(re.sub(r"\s*\(.*?\)\s*$", "", s["title"]).replace("Radio from ", "") + " radio", n)
    text = store.read(path)
    text = re.sub(r"^type:\s*radio\s*$", f"type: signal\nsignal: {n}", text, count=1, flags=re.M)
    text = re.sub(r"^title:.*$", f"title: {title}", text, count=1, flags=re.M)
    text = re.sub(r"^# .*$", f"# {title}", text, count=1, flags=re.M)
    dest = SIGNALS / file_name(title)
    store.write(dest, text)
    store.remove(path)
    return {"file": dest.name, "title": title}


def local_of(data):
    ids = [i for i in str(data.get("ids") or "").split(",") if i]
    local = local_files()
    return {i: local.get(i, "") for i in ids}



import leo as curator_leo        # noqa: E402


def leo_card():
    """Leo for the signal being generated: drawn in the style of the decade its song comes from (the song's
    first release, as MusicBrainz knows it); with no year, in a style picked at random from the others.
    Until the song has been looked up, the app's own Leo stands in."""
    with gen_lock:
        g = dict(gen)
    if g.get("leo"):
        return dict(curator_leo.card(g["leo"]), provisional=False)
    label = g.get("seed") or ""
    artist, _, title = label.partition(" — ")
    year, settled = None, bool(g.get("mixed"))
    if title and not settled:
        try:
            hit = knowledge().get(f"song:{curator_threads.norm(artist)}|{curator_threads.norm(title)}", fresh=False)
            year = int(hit["era"]) if hit and hit.get("era") else None
        except Exception:
            year = None
        settled = bool(year) or not re.match(r"^(finding (the|a) song|reading the songs you love)", g.get("stage", ""), re.I)
    key = curator_leo.for_year(year, label) if year else (curator_leo.any_style(label) if settled else None)
    if key:
        with gen_lock:
            if gen.get("seed") == label:
                gen["leo"] = key
        return dict(curator_leo.card(key), provisional=False, year=year)
    return dict(curator_leo.card("app"), provisional=True)


def knowledge():
    if not _kb:
        _kb.append(curator_kb.KB(DATA / "kb.sqlite", clean=curator_threads.tag_name))
    return _kb[0]

gen = {"running": False, "stage": "", "done": 0, "total": 0, "file": "", "error": "", "seed": "", "dry": None, "leo": None, "mixed": False}
gen_lock = threading.Lock()


def all_signals():
    return parse_all(SIGNALS)


def engine_taste(sigs, keep=None):
    """What the engine takes from this profile: who you liked, who you didn't, and how far to reach."""
    # Each artist gets a balance: hearts and thumbs count far more than skips, so a song you loved
    # but skipped past a couple of times never puts its artist on the avoid list.
    score = {}
    songs, _ = listening_stats()
    for s in sigs:
        if s.get("private"):
            continue                                # a private playlist doesn't shape your taste
        for t in s["tracks"]:
            artist = t["artist"] or t["label"].split(" — ")[0]
            st = songs.get(t["id"], {})
            good = (3 if t["feel"] == "love" else 2 if t["feel"] == "up" else 0) \
                + (1 if t["you"] is not None and t["you"] >= .7 else 0) + (1 if st.get("returns") else 0) \
                + (1 if st.get("louder") else 0)
            bad = (3 if t["feel"] == "down" else 0) + (2 if t["removed"] else 0)
            if not good and (st.get("skipAt") or {}).get("intro", 0) >= 2:
                bad += 1                            # skipped early again and again, and never liked
            score[artist] = score.get(artist, 0) + good - bad
    for label, w, _ in wall_weights(sigs):           # liked on the wall: a little, until you've really heard it
        score[label.split(" — ")[0]] = score.get(label.split(" — ")[0], 0) + w
    liked = {a for a, v in score.items() if v > 0}
    disliked = ({a for a, v in score.items() if v < 0} | set(blocked_artists())) - set(keep or ())
    reach, why = 1.0, ""
    try:
        b = insights()["bands"]
        rate = lambda x: (x["loved"] + x["complete"]) / x["heard"] if x["heard"] else None
        far, close = rate(b["far"]), rate(b["close"])
        if far is not None and close is not None and b["far"]["heard"] >= 3:
            reach = max(.6, min(1.5, 1 + (far - close)))
            why = ("Far picks have been landing with you, so this one reaches further." if reach > 1.05 else
                   "Far picks haven't landed as well as close ones, so this one stays nearer." if reach < .95 else "")
    except Exception:
        pass
    return {"liked_artists": sorted(liked - disliked), "disliked_artists": sorted(disliked), "reach": reach}, why


BLOCKED_NOTE = "Blocked artists.md"


def blocked_artists():
    """Artists you never want played or suggested: a note beside your signals (so it syncs, and you can edit it)."""
    p = SIGNALS / BLOCKED_NOTE
    try:
        return [l[2:].strip() for l in store.read(p).splitlines() if l.startswith("- ") and l[2:].strip()]
    except OSError:
        return []


@store.locked
def block_action(d):
    artist = clean(d.get("artist"), 120)
    if not artist:
        raise ValueError("Which artist?")
    names = blocked_artists()
    key = lambda a: curator_engine.norm(a) or a.lower()
    if d.get("action") == "remove":
        names = [a for a in names if key(a) != key(artist)]
    elif key(artist) not in {key(a) for a in names}:
        names.append(artist)
    SIGNALS.mkdir(parents=True, exist_ok=True)
    store.write(SIGNALS / BLOCKED_NOTE,
        "---\ntype: curator-blocked\ntags:\n  - music\n---\n\n# Blocked artists\n\n"
        "The Curator never plays or suggests these artists. Delete a line to let one back in.\n\n"
        + "".join(f"- {a}\n" for a in sorted(names, key=str.lower)))
    return {"blocked": names}


# ---------------- songs liked on the wall. You've heard thirty seconds at most, so a like there is a nudge (1). Once you
# hear the song to the end, or it's in a playlist, it counts like a thumbs up (2); and what you say about it there wins.
WALL_NOTE = "Wall likes.md"


def wall_liked():
    try:
        return list(dict.fromkeys(l[2:].strip() for l in store.read(SIGNALS / WALL_NOTE).splitlines() if l.startswith("- ") and " — " in l))
    except OSError:
        return []


def wall_weights(sigs):
    """[(label, weight, state)] for the songs liked on the wall. state: "maybe", "sure", or "no" once you've turned it down.
    A song with its own heart or thumb weighs nothing here: that already counts."""
    likes = wall_liked()
    if not likes:
        return []
    feels, kept, gone = feel_map(), set(), set()
    for s in sigs:
        for t in s["tracks"]:
            (gone if t["removed"] else kept).add(song_key(t["label"]))
    heard = {song_key(x.get("label")) for x in read_listens() if x.get("event") == "complete" and " — " in str(x.get("label"))}
    out = []
    for label in likes:
        k = song_key(label)
        f = feels.get("n:" + k, "")
        out.append((label, 0, "no") if f == "down" or (k in gone and k not in kept) else (label, 0, "sure") if f
                   else (label, 2, "sure") if k in kept or k in heard else (label, 1, "maybe"))
    return out


@store.locked
def wall_like(d):
    """{"label", "on", "art"}: like or unlike a song on the wall. Without a label: just the list."""
    likes, label = wall_liked(), clean(d.get("label"), 200).replace("\n", " ")
    if label:
        if " — " not in label:
            raise ValueError("Which song?")
        k = song_key(label)
        likes = [l for l in likes if song_key(l) != k] + ([label] if d.get("on") else [])
        SIGNALS.mkdir(parents=True, exist_ok=True)
        store.write(SIGNALS / WALL_NOTE,
            "---\ntype: curator-wall-likes\ntags:\n  - music\n---\n\n# Wall likes\n\n"
            "Songs you liked while browsing Discover. Each is a small nudge until you hear it to the end or put it in a "
            "playlist; then it counts like a thumbs up. Delete a line to take a like back.\n\n" + "".join(f"- {l}\n" for l in likes))
        artist, _, title = label.partition(" — ")
        if d.get("on") and d.get("art"):                 # the cover you saw is the one it keeps
            try:
                cover_address(d["art"])
                key = f"{curator_engine.clean_artist(artist)} — {title}".lower()
                with _art["lock"]:
                    if not isinstance(_art_cache().get(key), str):
                        _art_cache()[key], _art["dirty"] = IMG_SIZE.sub(lambda m: f"/1000x1000{m.group(2)}", d["art"]), True
                _art_save()
            except ValueError:
                pass
        schedule_taste_update()
    return {"likes": [{"label": l, "state": st} for l, _, st in reversed(wall_weights(all_signals()))]}


@store.locked
def wall_keep(d=None):
    """The songs liked on the wall and not yet in a playlist, as a playlist of their own. With songs: those, the new releases on show."""
    if (d or {}).get("songs"):
        rows = [{"artist": clean(x.get("artist"), 120), "title": clean(x.get("title"), 200), "score": .5, "why": clean(x.get("why"), 200) or "A new release."}
                for x in d["songs"][:24] if isinstance(x, dict) and x.get("artist") and x.get("title")]
        if not rows:
            raise ValueError("There's nothing here to keep yet.")
        n = next_number()
        return keep_rows(numbered("New releases", n), n, rows, "New releases near your taste", f"{len(rows)} songs from records that just came out, near what you love.")
    have = {song_key(t["label"]) for s in all_signals() for t in s["tracks"]}
    songs = [l for l, _, st in reversed(wall_weights(all_signals())) if st != "no" and song_key(l) not in have][:40]
    if not songs:
        raise ValueError("Every song you've liked here is in a playlist already.")
    n = next_number()
    name = numbered("From Discover", n)
    rows = [{"artist": l.split(" — ", 1)[0], "title": l.split(" — ", 1)[1], "score": .5, "why": "You liked it in Discover."} for l in songs]
    return keep_rows(name, n, rows, "Songs you liked in Discover", f"Your own pick of {len(rows)} songs from Discover.")


def keep_rows(name, n, rows, called, took):
    text = curator_engine.note_text(name, n, called, "", called[0].lower() + called[1:], "", [took], rows, made_stamp(),
                                    lambda l: "https://www.youtube.com/results?search_query=" + urllib.parse.quote_plus(l),
                                    mix=[f"{x['artist']} — {x['title']}" for x in rows[:4]])
    text = text.replace("grown_by: curator engine", "grown_by: you", 1).replace(", generated by the Curator from a mix: S", ": s", 1)
    path = SIGNALS / file_name(name)
    store.write(path, text)
    return {"file": path.name, "title": name, "songs": len(rows)}


def wall_yours(sigs, tags, years, n, lean=None):
    """A few songs you love to look around, best loved likeliest, chosen afresh each time; those that carry the mood or
    the years, when there are any to go by."""
    pool = {e["label"]: e["weight"] for e in thread_evidence(sigs) if e["weight"] > 0 and " — " in e["label"]}
    for e in curator_history.evidence(curator_history.load(LISTENS), 20):
        pool.setdefault(e["label"], .7)
    if tags:
        fits = curator_feeling.seeds(list(tags), knowledge(), list(pool))
        fits = [l for l in fits if l in pool][:8]
        pool = {l: pool[l] for l in fits}
    if years:
        def era(l):
            a, _, t = l.partition(" — ")
            hit = knowledge().get(f"mix-song:{curator_threads.norm(a)}|{curator_threads.norm(t)}", fresh=False) or {}
            return hit.get("era")
        pool = {l: w for l, w in pool.items() if (e := era(l)) and years[0] <= e <= years[1]}
    if lean:
        pool = {l: min(4, w) * lean(l) for l, w in pool.items()}
    out, artists = [], set()
    while pool and len(out) < n:
        l = random.choices(list(pool), [w if lean else min(4, w) for w in pool.values()])[0]
        pool.pop(l)
        if l.split(" — ")[0] not in artists:
            artists.add(l.split(" — ")[0])
            out.append(l)
    return out


def private_action(d):
    path = signal_path(d.get("file"))
    set_front(path, "private", "true" if d.get("on") else "false")
    return parse(path)


def deleted_signals():
    """Deleted playlists: gone from view, but what you did with their songs still teaches the curator."""
    folder = SIGNALS / DELETED
    return parse_all(folder, deleted=True)


def thread_evidence(sigs):
    """Every song you reacted to, with how much it says you like it, for learning your threads."""
    songs, _ = listening_stats()
    out, seen = [], set()
    for s in sigs:
        if s.get("private"):
            continue                                    # private: it teaches nothing
        if s.get("sourceFeel") and s.get("sourceId") and s["sourceId"] not in seen:
            seen.add(s["sourceId"])
            out.append({"artist": s["source"].split(" — ")[0], "label": s["source"],
                        "weight": 3 if s["sourceFeel"] == "love" else 2,
                        "why": "which you loved" if s["sourceFeel"] == "love" else "which you gave a thumbs up"})
        for t in s["tracks"]:
            if t["id"] in seen or t["pending"]:
                continue
            seen.add(t["id"])
            st = songs.get(t["id"], {})
            parts = [(3, "which you loved") if t["feel"] == "love" else (2, "which you gave a thumbs up") if t["feel"] == "up" else (0, ""),
                     (1, "which you moved closer") if (t["you"] or 0) >= .7 else (0, ""),
                     (min(2, 1.5 * st.get("returns", 0)), "which you keep coming back to"),
                     (.5 * min(2, st.get("louder", 0)), "which you turned up"),
                     (.5 * min(2, st.get("rewinds", 0)), "which you went back into"),
                     (min(1, .5 * st.get("complete", 0)), "which you played through")]
            w = sum(x for x, _ in parts)
            why = max(parts, key=lambda x: x[0])[1] if w > 0 else ""
            w -= (3 if t["feel"] == "down" else 0) + (2 if t["removed"] else 0) + min(2, st.get("skips", 0))
            if w:
                out.append({"artist": t["artist"] or t["label"].split(" — ")[0], "label": t["label"], "weight": w, "why": why})
    for label, w, _ in wall_weights(sigs):
        if w:
            out.append({"artist": label.split(" — ")[0], "label": label, "weight": w, "why": "which you liked in Discover"})
    return out


def seed_suggestions(limit=6):
    """Songs to grow the next signal from. Favourites: every song you hearted or gave a thumbs up (even one that
    already grew a signal), came back to on another day, or played through three times or more. Then, apart,
    songs you played through: the ones you heard to the end first; songs you skipped or moved on from early are
    left out, and only a few that you played most of but didn't finish are kept. limit=None: all of them."""
    sigs = all_signals()
    grew = {s["sourceId"]: Path(s["file"]).stem for s in sigs}
    songs, _ = listening_stats()
    out, seen = [], set()
    for s in sigs:                                   # the songs your playlists grew from, when you loved them
        if s.get("sourceFeel") and s.get("sourceId") and s["sourceId"] not in seen:
            seen.add(s["sourceId"])
            out.append({"id": s["sourceId"], "label": s["source"], "from": s["file"], "group": "fav",
                        "weight": 100 + (3 if s["sourceFeel"] == "love" else 2),
                        "reason": ("you loved it" if s["sourceFeel"] == "love" else "you gave it a thumbs up") + f" · generated {Path(s['file']).stem}"})
    for s in reversed(sigs):
        for t in s["tracks"]:
            if t["id"] in seen or t["pending"] or t["removed"]:
                continue
            st = songs.get(t["id"], {})
            plays, done, early = st.get("plays", 0), st.get("complete", 0), st.get("early", 0)
            fav = t["feel"] in ("love", "up") or st.get("returns") or plays >= 3
            if t["feel"] == "down":
                continue
            if fav:
                w = 100 + (3 if t["feel"] == "love" else 2 if t["feel"] == "up" else 0) + st.get("returns", 0) \
                    + st.get("louder", 0) * .5 + (1 if (t["you"] or 0) >= .8 else 0) + min(2, plays * .3)
                why = ("you loved it" if t["feel"] == "love" else "you gave it a thumbs up" if t["feel"] == "up"
                       else "you keep coming back to it" if st.get("returns") else f"you've played it through {plays} times")
                if t["id"] in grew:
                    why += f" · generated {grew[t['id']]}"
                group = "fav"
            else:
                if not plays or st.get("skips") or early > done:     # skipped, or moved on early more than finished
                    continue
                times = {1: "", 2: " twice"}.get(done, f" {done} times")
                if done:
                    w, why, group = 50 + 3 * done + plays - early, f"played to the end{times}, in {Path(s['file']).stem}", "played"
                else:
                    w, why, group = 10 + plays - early, f"played most of it, in {Path(s['file']).stem}", "partly"
            seen.add(t["id"])
            out.append({"id": t["id"], "label": t["label"], "from": s["file"], "weight": round(w, 1), "group": group, "reason": why})
    out.sort(key=lambda x: -x["weight"])
    partly = [x for x in out if x["group"] == "partly"][:5]
    out = [x for x in out if x["group"] != "partly"] + partly
    for x in partly:
        x["group"] = "played"
    if limit is None:
        return out
    return [x for x in out if x["group"] == "fav" and " · generated " not in x["reason"]][:limit]


# ---------------- finding a seed as you type: songs from the catalogue, or a feeling read into tags
import feeling as curator_feeling       # noqa: E402
_vocab = {"t": 0, "v": {}}


def vocab():
    if time.time() - _vocab["t"] > 300:
        try:
            _vocab["v"] = curator_feeling.vocabulary(knowledge())
        except Exception:
            _vocab["v"] = {}
        _vocab["t"] = time.time()
    return _vocab["v"]


def find_seed(q):
    """What you're typing in the generate box: matching songs from the catalogue, and the feeling it might be."""
    q = clean(q, 200)
    out = {"songs": [], "feeling": {"tags": [], "by": "words"}, "song": curator_feeling.looks_like_song(q)}
    if len(q) < 2:
        return out
    if not re.search(r"https?://", q):
        try:
            dz = curator_engine.Deezer(DATA / "cache" / "deezer")
            seen = set()
            for h in dz.data("/search", q=q, limit=8):
                label = f"{(h.get('artist') or {}).get('name', '')} — {curator_engine.tidy(h.get('title', ''))}"
                if label.lower() not in seen:
                    seen.add(label.lower())
                    out["songs"].append({"label": label, "album": (h.get("album") or {}).get("title", ""),
                                         "art": (h.get("album") or {}).get("cover_small", "")})
        except Exception:
            pass
    if not out["song"]:
        out["feeling"] = curator_feeling.read(q, vocab())
    return out


def read_feeling(data):
    """A feeling read into known tags, by the local AI when it's set up (it can only pick tags the Curator knows)."""
    text = clean(data.get("text"), 200)
    v = vocab()
    use_ai = local_ai if local_ai.status().get("ready") else None
    r = curator_feeling.read(text, v, use_ai)
    r["known"] = len(v)
    return r


class Cancelled(BaseException):
    """You stopped the signal being generated (not an Exception, so nothing on the way swallows it)."""


def gen_set(token, **kw):
    """Progress of one run; a run that was cancelled stops here."""
    with gen_lock:
        if gen.get("token") != token:
            raise Cancelled()
        gen.update(**kw)


def cancel_generate(data=None):
    with gen_lock:
        if gen["running"] and gen["stage"] == "Writing it down":
            return {"cancelled": False}                 # too late: it's done
        if gen["running"]:
            gen.update(running=False, token="", stage="", error="", file="", seed="", cancelled=True)
    return {"cancelled": True}


def covers_for(tracks):
    """A new signal's covers, on their way before it's opened."""
    for t in tracks:
        try:
            u = album_art(t["artist"], t["title"])
            if u:
                name_cover(u, t["artist"], t["title"])
                cover_ahead(u)
        except Exception:
            pass


def learn_later(mb, names):
    """The artists there wasn't time to look up, read quietly once the signal is done, so the next one knows them."""
    for n in names:
        if gen["running"]:
            return
        try:
            mb.artist(n)
        except Exception:
            pass


REACH = {"close": (.6, "You asked it to stay close."), "wander": (1.0, "You asked it to wander."),
         "far": (1.5, "You asked it to go far out.")}


def generate(data):
    with gen_lock:
        if gen["running"]:
            raise ValueError("Already generating a signal. Give it a moment.")
    query = clean(data.get("query") or data.get("label"), 300)
    if data.get("mix"):                          # several songs that count the same: called by what they stand for together
        query = clean(data["mix"], 200)
    lean = [clean(t, 60) for t in (data.get("feeling") or []) if clean(t, 60)][:5]
    if data.get("seeds") and not query:
        query = clean(data["seeds"][0].get("label"), 300)
    if data.get("playlist") and not query:
        query = "the playlist " + clean(data["playlist"], 200).rsplit(".md", 1)[0]
    if not query and not data.get("id") and not lean:
        raise ValueError("Pick a song to start from, or say how you feel.")
    if not query and not data.get("id"):
        query = "how you feel: " + ", ".join(lean)
    token = secrets.token_hex(4)
    with gen_lock:
        gen.update(token=token, cancelled=False, running=True, stage="Finding the song", done=0, total=1, file="", error="", seed=query, dry=None, leo=None, mixed=bool(data.get("mix")),
                   started=time.time(), lean=lean, feeling_text=clean(data.get("feeling_text"), 200))
    threading.Thread(target=_generate, args=(data, token), daemon=True).start()
    return dict(gen)


def _generate(data, token):
    try:
        lean = [clean(t, 60) for t in (data.get("feeling") or []) if clean(t, 60)][:5]
        lean_text = clean(data.get("feeling_text"), 200)
        more = []
        if data.get("playlist"):                # a whole playlist: its song plus the ones you loved most
            ps = parse(signal_path(data["playlist"]))
            picks = sorted([t for t in ps["tracks"] if not t["removed"] and not t["pending"]],
                           key=lambda t: -({"love": 3, "up": 2}.get(t["feel"], 0) + (t["you"] or 0)))
            seeds_ = ([{"id": ps["sourceId"], "label": ps["source"]}] if ps["sourceId"] else []) + \
                     [{"id": t["id"], "label": t["label"]} for t in picks if t["feel"] in ("love", "up")]
            seeds_ = seeds_ or [{"id": t["id"], "label": t["label"]} for t in picks[:3]]
            data = dict(data, seeds=seeds_[:4], **{"from": data["playlist"]})
        if data.get("seeds"):                   # several songs: the first is the source, the rest pull with it
            ss = [s for s in data["seeds"] if s.get("label")][:4]
            if not ss:
                raise ValueError("Pick the songs to start from.")
            data = dict(data, id=ss[0].get("id"), label=ss[0]["label"])
            more = [clean(s["label"], 200) for s in ss[1:]]
        mix = clean(data.get("mix"), 200).replace('"', "'") if data.get("seeds") else ""
        mixed = [label_ for label_ in [clean(data.get("label"), 200)] + more if " — " in label_] if mix else []
        if mix and not mixed:
            raise ValueError("Pick the songs to start from.")
        if mix:                                 # no song leads, so none is looked up to play first
            vid, label, more = "", mixed[0], mixed[1:]
        elif data.get("id") and data.get("label"):
            vid, label = str(data["id"]), clean(data["label"], 200)
        elif data.get("query"):
            vid, label = resolve_track(data.get("query"))
        else:                                   # a feeling alone: start from the song that carries it best
            gen_set(token, stage="Finding a song that feels like that")
            sigs0 = all_signals()
            used = {s["source"].lower() for s in sigs0}
            yours = [x["label"] for x in seed_suggestions(None)] + [t["label"] for s in sigs0 for t in s["tracks"] if not t["removed"]]
            picks = [p for p in curator_feeling.seeds(lean, knowledge(), yours) if p.lower() not in used]
            if not picks:
                raise ValueError("The Curator doesn't know enough songs with that feeling yet. Try a song, or other words.")
            pick = picks[0]
            if " — " not in pick:               # only an artist carries it: their best-known song
                try:
                    hit = next(iter(curator_engine.Deezer(DATA / "cache" / "deezer").data("/search", q=f'artist:"{pick}"', limit=1)), None)
                except Exception:
                    raise ValueError(f"Couldn't reach the music catalogue to find a song by {pick}. Check the internet and try again.")
                if not hit:
                    raise ValueError("Couldn't find a song to start that feeling from. Try other words.")
                pick = f"{hit['artist']['name']} — {curator_engine.tidy(hit['title'])}"
            vid, label = resolve_track(pick)
            label = pick
        gen_set(token, seed=mix or label, mixed=bool(mix))              # the song's name, not the link or words it was found from
        artist, _, title = label.partition(" — ")
        if not title:
            artist, title = "", label
        title = tidy_title(title)
        artist = curator_engine.clean_artist(artist)
        sigs = all_signals()
        taste, reach_why = engine_taste(sigs, keep=[artist])     # never avoid the artist you started from
        before = curator_history.load(LISTENS)
        if before:                              # what you played before the Curator: mild likes, and songs you know already
            no = {curator_engine.norm(a) for a in taste["disliked_artists"]}
            taste["liked_artists"] = taste["liked_artists"] + [a for a in curator_history.favourites(before)
                                                               if a not in taste["liked_artists"] and curator_engine.norm(a) not in no]
        if data.get("reach") in REACH:          # chosen on the wall, over what your listening suggests
            taste["reach"], reach_why = REACH[data["reach"]]
        exclude = [t["label"] for s in sigs + deleted_signals() for t in s["tracks"]] + [s["source"] for s in sigs] + [label] + mixed
        mine = len(set(exclude))
        exclude += curator_history.known(before)

        def progress(stage, done, total):
            gen_set(token, stage=stage, done=done, total=total)
        r = researcher()
        eng = curator_engine.Engine(curator_engine.Deezer(DATA / "cache" / "deezer"), progress,
                                    era_lookup=r.artist_era if r else None, prefetch=r.prefetch if r else None)
        res, by, ai_note = None, "curator engine", ""
        eng.weights = TUNER.weights()
        try:
            eng.sound = sound_hook(sigs, vid, lean, progress)
        except Exception as ex:
            print("Listening:", ex)
        ai_st = local_ai.status()
        if data.get("ai") and not ai_st["ready"]:
            raise ValueError("The AI curator isn't set up yet: choose a model in Settings → AI curator.")
        if data.get("ai") and ai_st["ready"]:     # the AI curator grows only when asked for by name now
            try:
                res = curator_ai.ai_grow(local_ai, curator_engine, eng, artist, title, ai_brief(sigs), taste, exclude, progress,
                                         research=r)
                by = f"curator AI ({curator_ai.MODELS[local_ai.model_key()]['name']}, on this PC)"
            except Exception as e:
                ai_note = f"The AI curator couldn't finish this one ({e}), so the engine generated it."
                res = None
        if res is None and not data.get("engine"):    # the engine with threads: how every signal is generated
            mb = curator_sources.Ensemble(curator_threads.MusicBrainz(DATA / "cache" / "musicbrainz", kb=knowledge()),
                                          knowledge(), DATA / "cache" / "sources", lastfm_key=settings().get("lastfm_key", ""),
                                          discogs_token=settings().get("discogs_token", ""))
            ths = curator_threads.learn(thread_evidence(sigs + deleted_signals() + radio_signals()) + curator_history.evidence(before), mb, progress=progress)
            write_threads(ths)
            muted = muted_threads()
            ths = [th for th in ths if th["name"].lower() not in muted]
            if lean:
                ths = [curator_feeling.thread(lean, lean_text)] + ths
            res = eng.grow_threads(artist, title, ths, mb, taste=taste, exclude=exclude, more=more, mixed=mix)
            if mix:
                res["took"].insert(0, "Generated from a mix where no song leads: " + "; ".join(mixed) + ".")
            elif more:
                res["took"].insert(0, f"Generated from {len(more) + 1} songs together: {label}; " + "; ".join(more) + ".")
            if muted:
                res["took"].append("Not following the threads you unticked: " + ", ".join(sorted(muted)) + ".")
            if mb.failed:
                res["took"].append(f"MusicBrainz couldn't be reached for {len(mb.failed)} lookups "
                                   f"({', '.join(mb.failed[:4])}); they'll be tried again next time.")
            by = "curator engine, with threads"
        if res is None:
            res = eng.grow(artist, title, taste=taste, exclude=exclude)
        if len(res["tracks"]) < 6:
            raise ValueError("Couldn't find enough music around that song. Try another one.")
        parent = data.get("from") or next((s["file"] for s in sigs if vid and any(t["id"] == vid for t in s["tracks"])), "")
        took = list(res.get("took") or [])
        if ai_note:
            took.append(ai_note)
        if res.get("ideas_checked"):
            took.append(f"Checked the AI's ideas against the music catalogue: {res['ideas_checked']} were real songs.")
        if not sigs and not more and not before and not lean:
            took.append("This is your first signal: everything is generated from this one song.")
        if lean:
            took.insert(0, f"Leaning into how you feel{' (' + chr(8220) + lean_text + chr(8221) + ')' if lean_text else ''}: "
                           + ", ".join(lean) + ".")
        if taste["liked_artists"]:
            took.append("Leaning towards artists you've liked: " + ", ".join(taste["liked_artists"][:8]) + ".")
        if taste["disliked_artists"]:
            took.append("Steering clear of: " + ", ".join(taste["disliked_artists"][:8]) + ".")
        if reach_why:
            took.append(reach_why)
        if sigs:
            took.append(f"Leaving out the {mine} songs already in your playlists.")
        if before:
            took.append(f"Your {before['source']} history counts too: your most played artists as mild likes, and the "
                        f"{len(curator_history.known(before)):,} songs you already know there left out.")
        if data.get("dry"):
            gen_set(token, running=False, stage="Done", dry=[{k: t[k] for k in ("artist", "title", "score", "why", "ring")} for t in res["tracks"]])
            return
        n = next_number()
        seed_label = mix or (f"{artist} — {title}" if artist else title)
        name = numbered((clean(data.get("name"), 60) or mix[:60]) if mix else curator_engine.tidy(title), n)
        path = SIGNALS / file_name(name)
        search = lambda l: "https://www.youtube.com/results?search_query=" + urllib.parse.quote_plus(l)
        text = curator_engine.note_text(name, n, seed_label, vid, res["carrier"], Path(parent).stem if parent else "",
                                        took, res["tracks"], made_stamp(), search, mix=mixed)
        text = text.replace("grown_by: curator engine", f"grown_by: {by}", 1).replace(
            ", generated by the Curator from", f", generated by the {'AI curator' if 'AI' in by else 'Curator'} from", 1)
        gen_set(token, stage="Writing it down")
        store.write(path, text)
        try:
            TUNER.record(res["tracks"], path.name, "signal")
            if res.get("sound_effect"):
                TUNER.note_run(dict(res["sound_effect"], where=name, seed=seed_label, kind="signal"))
        except Exception as e:
            print("Self-tuning:", e)
        gen_set(token, running=False, stage="Done", file=path.name)
        threading.Thread(target=covers_for, args=(res["tracks"],), daemon=True).start()
        if res.get("unread") and not ANDROID:
            threading.Thread(target=learn_later, args=(mb, res["unread"][:40]), daemon=True).start()
    except Cancelled:
        print("Generating was cancelled.")
    except Exception as e:
        try:
            gen_set(token, running=False, error=str(e) or "Something went wrong.", stage="")
        except Cancelled:
            pass


import sound as curator_sound            # noqa: E402  (sound.py: listening to the songs themselves)
import sharepage as curator_sharepage    # noqa: E402  (sharepage.py: a playlist as one web page)
EARS = curator_sound.Ears(DATA, lambda: find_ffmpeg(), ANDROID, ua=UA)
import story as curator_story            # noqa: E402  (story.py: your listening, told back to you)
import tuning as curator_tuning          # noqa: E402  (tuning.py: the engine tunes its own weights from what you keep)
TUNER = curator_tuning.Tuner(DATA)


def learn_weights():
    """Step 4: from how you treated the songs the engine picked, how much each of its reasons should count."""
    songs, _ = listening_stats()
    by_key = {}
    for s in all_signals() + radio_signals() + deleted_signals():
        if s.get("private"):
            continue
        for t in s["tracks"]:
            by_key.setdefault(curator_tuning.norm(t["label"]), t)
    return TUNER.learn(by_key, songs)


def tuning_action(d):
    if "on" in d:
        TUNER.set_on(d["on"])
    learn_weights()
    return learning_view()


def listening_story(period):
    sigs, songs, picks = all_signals(), {}, {}
    feels = feel_map()
    for s in sigs + radio_signals():
        if s["sourceId"]:
            songs.setdefault(s["sourceId"], {"label": s["source"]})
        for t in s["tracks"]:
            if not t["pending"] and not t["removed"]:
                songs.setdefault(t["id"], {"label": t["label"]})
                if not s.get("private") and band_of(t["curator"]):
                    picks.setdefault(t["id"], band_of(t["curator"]))
    for a in album_manifests():
        for t in a["tracks"]:
            if t.get("id"):
                songs.setdefault(t["id"], {"label": f"{t.get('artist') or a.get('artist', '')} — {t['title']}"})
    for i, x in songs.items():
        x["feel"] = feels.get(i, "")
    kb = knowledge()

    def tags(artist, title):
        a, t = curator_threads.norm(artist), curator_threads.norm(title)
        for key in (f"mix-song:{a}|{t}", f"song:{a}|{t}", f"mix-artist:{a}", f"artist:{a}"):
            r = kb.get(key, fresh=False)
            if r and r["tags"]:
                return r["tags"]
        return {}
    out = curator_story.tell(read_listens(), period, songs, EARS.store, tags, picks)
    try:
        taste, reach = engine_taste(sigs)
    except Exception:
        taste, reach = {"liked_artists": []}, ""
    view = TUNER.view()
    out["next"] = {"reach": reach, "threads": [t for t in threads_view()["threads"] if t["on"]][:6], "artists": len(taste["liked_artists"]),
                   "loved": sum(1 for x in songs.values() if x["feel"] in ("love", "up") ), "good": view.get("good", 0), "bad": view.get("bad", 0),
                   "tuned": bool(view.get("weights"))}
    return out


def learning_view():
    """Everything the page shows about how the Curator learns: listening, the sound map, self-tuning."""
    sigs = all_signals()
    feel = {}
    for s in sigs + radio_signals():
        for t in s["tracks"]:
            if t["id"] not in feel or t["feel"]:
                feel[t["id"]] = (t["label"], t["feel"], s["title"])
    for s in sigs:
        if s.get("sourceId") and s["sourceId"] not in feel:
            feel[s["sourceId"]] = (s["source"], s.get("sourceFeel") or "", s["title"])
    pts, meta = [], []
    for vid, (label, f, where) in feel.items():
        snd = EARS.sound_of(vid)
        if snd and snd.get("vec"):
            pts.append(snd["vec"]); meta.append((vid, label, f, where, snd.get("feat") or {}))
    pts, meta = pts[:600], meta[:600]
    xy = curator_tuning.project(pts) if pts else []
    loved = set(loved_ids(sigs))
    prof = EARS.profile(list(loved))
    centre = None
    if prof and pts:
        idx = [i for i, m in enumerate(meta) if m[0] in loved]
        if idx:
            centre = (round(sum(xy[i][0] for i in idx) / len(idx), 3), round(sum(xy[i][1] for i in idx) / len(idx), 3))
    dots = [{"id": m[0], "label": m[1], "feel": m[2], "where": m[3], "x": p[0], "y": p[1],
             "tempo": m[4].get("tempo"), "key": m[4].get("key"),
             "near": round(curator_sound.cosine(EARS.store[m[0]].get("clap") or EARS.store[m[0]]["vec"],
                                                (prof.get("clap") if EARS.store[m[0]].get("clap") else prof["vec"])) or 0, 2) if prof else None}
            for m, p in zip(meta, xy)]
    total = len(feel)
    return {"sound": dict(EARS.status(), android=ANDROID, library=total, mapped=len(dots), loved=len(loved & {m[0] for m in meta})),
            "map": dots, "centre": centre, "tuning": TUNER.view()}


def sound_action(d):
    act = d.get("action")
    if act == "setup":
        return EARS.setup(deep=False)
    if act == "deep":
        return EARS.setup(deep=True)
    if act in ("pause", "resume"):
        EARS.paused = act == "pause"
    return EARS.status()


def sound_find(q):
    """Songs in your library by sound: like one song (?id=), or like words (?words=, with deep listening)."""
    vid, words = str(q.get("id", [""])[0]), clean(q.get("words", [""])[0], 120)
    songs = {}
    for s in all_signals() + radio_signals():
        rows = ([{"id": s["sourceId"], "label": s["source"], "feel": s.get("sourceFeel", "")}] if s.get("sourceId") else []) + \
               [t for t in s["tracks"] if not t["removed"] and not t["pending"]]
        for t in rows:
            if t["id"] not in songs or (t["feel"] and not songs[t["id"]]["feel"]):
                a, _, b = t["label"].partition(" — ")
                songs[t["id"]] = {"id": t["id"], "label": t["label"], "artist": a if b else "", "title": b or a, "feel": t["feel"],
                                  "file": s["file"], "where": s["title"]}
    vec = None
    if words:
        vec = EARS.text([words])
        if not vec:
            raise ValueError("Finding songs by words runs on your PC, with deep listening set up." if ANDROID else
                             "Finding songs by words needs deep listening: Settings → Listening.")
    elif not EARS.store.get(vid, {}).get("vec"):
        raise ValueError("This song hasn't been listened to yet. " + ("It arrives from your PC through Wi-Fi sync." if ANDROID else
                         "Songs are measured when they're downloaded and the music is quiet."))
    got = EARS.alike(vid=vid or None, vec=vec, ids=list(songs))
    have = sum(1 for i in songs if EARS.store.get(i, {}).get("clap"))
    if not got:
        raise ValueError("Not enough songs have been listened to yet. Try again once more are measured.")
    return {"songs": [dict(songs[i], near=c, feat=EARS.store[i].get("feat")) for i, c in got], "deep": bool(vec or EARS.store.get(vid, {}).get("clap")),
            "measured": have, "library": len(songs)}


def loved_ids(sigs):
    sigs = [s for s in sigs if not s.get("private")]
    return [t["id"] for s in sigs for t in s["tracks"] if t["feel"] == "love" and not t["removed"]] + \
           [s["sourceId"] for s in sigs if s.get("sourceFeel") == "love" and s["sourceId"]] + \
           [t["id"] for s in sigs for t in s["tracks"] if t["feel"] == "up" and not t["removed"]]


def comment_words(sigs):
    """The words you've used about songs you love (comments, not kept lyric lines), for CLAP to listen for."""
    words = []
    for s in sigs:
        for n in (s.get("notes") or []) if not s.get("private") else []:
            text = str(n.get("text") if isinstance(n, dict) else n).rsplit(" · ", 1)[-1].strip()
            if text and not text.startswith("♪") and not re.match(r"skipped at \d", text):
                words.append(text[:40])
    return words[-8:]


def sound_hook(sigs, seed_id, lean, progress=None):
    """For the engine: listen to the candidates' previews and score how they sound against the songs you love."""
    if ANDROID or not EARS.installed():
        return None
    ids = loved_ids(sigs)
    if seed_id:
        p = local_path(local_files().get(seed_id, "")) if seed_id in local_files() else None
        if p and seed_id not in EARS.store:
            EARS.analyse_file(seed_id, p)
        ids = [seed_id, seed_id] + ids               # the seed counts double
    prof = EARS.profile(ids)
    words = list(lean or []) or comment_words(sigs)       # a feeling you typed for this signal comes before old comments
    if not prof and not (words and EARS.use_deep()):
        return None
    def hook(hood):
        hood["words"] = bool(words and EARS.use_deep())
        hood["lean_words"] = bool(lean)
        n = EARS.score(hood["cands"], prof, words=words or None, word_share=.5 if lean else .25,
                       progress=progress)
        hood["words"] = any(c.get("sound_words") is not None for c in hood["cands"])
        if not n and any(c.get("preview") for c in hood["cands"]):
            hood["unheard"] = EARS.last_error or "no preview could be played"
        return n
    return hook


def liner_notes(q):
    """A song's liner notes: what Wikipedia says about it (or its artist), its year and sound, and who played on it."""
    artist, title = clean(q.get("artist", [""])[0], 120), clean(q.get("title", [""])[0], 160)
    out = {"artist": artist, "title": title, "song": "", "about": "", "tags": [], "year": None, "credits": [], "links": [], "lineage": [],
           "sound": (EARS.sound_of(q.get("id", [""])[0]) or {}).get("feat")}
    try:
        rec = knowledge().get("song:" + curator_threads.norm(f"{artist} {title}"), fresh=False) or \
              knowledge().get("artist:" + curator_threads.norm(artist), fresh=False)
        if rec:
            out["tags"] = sorted(rec["tags"], key=lambda t: -rec["tags"][t])[:6]
            out["year"] = rec.get("era")
        seen = set()
        for b, role, src, via in knowledge().links(artist)[:40]:
            if (b, role) not in seen:
                seen.add((b, role)); out["credits"].append({"name": b, "role": role, "on": via})
        out["credits"] = out["credits"][:14]
    except Exception:
        pass
    r = researcher()
    if r:
        try:
            out["song"] = r.about_song(artist, title)
            if out["song"]:
                out["links"].append("https://en.wikipedia.org/wiki/" + urllib.parse.quote(r.wiki_title(f"{title} {artist} song").replace(" ", "_")))
            out["about"] = r.about_artist(artist, 600, record=False)
            page = r.artist_page(artist)
            if page:
                out["links"].append("https://en.wikipedia.org/wiki/" + urllib.parse.quote(page.replace(" ", "_")))
        except Exception:
            pass
    try:
        mb = curator_sources.Ensemble(curator_threads.MusicBrainz(DATA / "cache" / "musicbrainz", kb=knowledge()),
                                      knowledge(), DATA / "cache" / "sources", lastfm_key=settings().get("lastfm_key", ""),
                                      discogs_token=settings().get("discogs_token", ""))
        out["lineage"] = [{"name": o, "how": h} for o, h in mb.lineage(artist)[:8]]
    except Exception:
        pass
    return out


def norm_eq(a, b):
    return curator_engine.norm(a) == curator_engine.norm(b)


# ---------------- the local AI curator (ai.py): a model on this PC does the curating, the engine checks it
import ai as curator_ai                  # noqa: E402
import research as curator_research      # noqa: E402
local_ai = curator_ai.LocalAI(DATA / "ai", settings, save_settings)


def researcher():
    """Internet research for the AI curator, unless it's been turned off."""
    s = settings()
    if not s.get("research_on", True):
        return None
    return curator_research.Research(DATA / "cache" / "research", keys={"lastfm": s.get("lastfm_key", ""), "brave": s.get("brave_key", "")})


def ai_status():
    s = settings()
    return dict(local_ai.status(), research=bool(s.get("research_on", True)),
                lastfm=bool(s.get("lastfm_key")), lastfm_secret=bool(s.get("lastfm_secret")), brave=bool(s.get("brave_key")),
                discogs=bool(s.get("discogs_token")))


def research_preview(q):
    r = researcher()
    if not r:
        return {"on": False}
    if q.get("era"):                      # check what era research finds for some artists
        names = q["era"][0].split("|")[:40]
        r.prefetch(names)
        return {"eras": {a: r.artist_era(a) for a in names}, "pages": {a: r.intros.get(a, ("",))[0] for a in names}, "errors": r.errors[:5]}
    text, sim = r.seed_brief(q.get("artist", [""])[0], q.get("title", [""])[0])
    return {"on": True, "text": text, "read": r.read, "similar": len(sim), "errors": r.errors[:5]}


def ai_action(data):
    act = data.get("action")
    if act == "setup":
        local_ai.setup(data.get("model") or "standard")
        return ai_status()
    if act in ("enable", "disable"):
        save_settings(ai_enabled=act == "enable")
    elif act == "use":
        key = data.get("model")
        if key not in curator_ai.MODELS or not local_ai.ready(key):
            raise ValueError("That model isn't downloaded yet.")
        local_ai.stop(); save_settings(ai_model=key)
    elif act == "remove":
        return local_ai.remove(data.get("model") or local_ai.model_key())
    elif act == "stop":
        local_ai.stop()
    elif act == "research":
        save_settings(research_on=bool(data.get("on")))
    elif act == "keys":                       # kept in settings.json on this PC only, never shown back
        for k in ("lastfm_key", "lastfm_secret", "brave_key", "discogs_token"):
            if k in data:
                save_settings(**{k: clean(data.get(k), 120)})
    else:
        raise ValueError("Unknown action.")
    return ai_status()


def ai_brief(sigs):
    """What the AI curator is told about the listener, in plain words."""
    if not sigs:
        return "A new listener: this is their first signal, so all you know is the seed they chose."
    songs, _ = listening_stats()
    loved, up, down, have, kept, said = [], [], [], [], [], []
    for s in sigs:
        have.append(s["source"])
        for t in s["tracks"]:
            have.append(t["label"])
            if t["removed"] or t["feel"] == "down":
                down.append(t["label"])
            elif t["feel"] == "love":
                loved.append(t["label"])
            elif t["feel"] == "up" or (t["you"] is not None and t["you"] >= .8):
                up.append(t["label"])
        for line in s["notes"]:
            parts = [p.strip() for p in line.split(" · ")]
            if len(parts) >= 3:
                text, label = parts[-1], parts[1]
                if text.startswith("♪"):
                    kept.append(f"{text[1:].strip()} ({label})")
                elif not text.startswith("skipped"):
                    said.append(f"“{text}” on {label}")
    labels = {}
    for s in sigs:
        labels[s["sourceId"]] = s["source"]
        for t in s["tracks"]:
            labels[t["id"]] = t["label"]
    back = [labels[k] for k, v in songs.items() if v.get("returns") and k in labels]
    louder = [labels[k] for k, v in songs.items() if v.get("louder") and k in labels]
    early = [labels[k] for k, v in songs.items() if (v.get("skipAt") or {}).get("intro") and k in labels]
    out = []
    for title, xs, n in (("Loved", loved, 20), ("Liked", up, 20), ("Came back to days later", back, 10),
                         ("Turned up while playing", louder, 10), ("Lyric lines they kept", kept, 12),
                         ("Their comments", said, 12), ("Didn't like or skipped early", down + early, 15)):
        if xs:
            out.append(f"{title}: " + "; ".join(list(dict.fromkeys(xs))[:n]))
    carriers = [s["carrier"] for s in sigs if s.get("carrier")][-5:]
    if carriers:
        out.append("Threads followed in earlier signals: " + "; ".join(carriers))
    try:
        b = insights()["bands"]
        if b["far"]["heard"]:
            out.append(f"Far picks so far: {b['far']['heard']} heard, {b['far']['complete']} finished, "
                       f"{b['far']['loved']} liked; close picks: {b['close']['heard']} heard, {b['close']['complete']} finished.")
    except Exception:
        pass
    out.append("Already in their playlists (don't suggest these): " + "; ".join(list(dict.fromkeys(have))[:150]))
    return "\n".join(out)


class Handler(SimpleHTTPRequestHandler):
    def log_message(self, *a):
        pass

    def send_json(self, obj, status=200):
        b = json.dumps(obj, ensure_ascii=False).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(b)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(b)

    def ours(self):
        """Only pages served by this app may ask it for anything: not other websites open in a browser here, and
        not a web address pointed at this computer."""
        if not READY.is_set() and self.path != "/" and not self.path.startswith(("/api/version", "/curator.html")):
            READY.wait(120)
        ok = {f"{h}:{PORT}" for h in ("127.0.0.1", "localhost", "[::1]")}
        host = (self.headers.get("Host") or "").strip().lower()
        origin = self.headers.get("Origin")
        if host in ok and (origin is None or origin.strip().lower() in {"http://" + h for h in ok}) \
                and self.headers.get("Sec-Fetch-Site", "same-origin") in ("same-origin", "none", "same-site"):
            return True
        self.close_connection = True
        self.send_json({"error": "Only The Curator's own window can do that."}, 403)
        return False

    def do_HEAD(self):
        if not self.ours():
            return
        for kind in ("library", "omniget"):
            if self.path.startswith(f"/{kind}/"):
                return self.serve_local(kind, self.path[len(kind) + 2:].split("?")[0], head=True)
        self.send_json({"error": "Not found"}, 404)

    def serve_local(self, kind, rel, head=False):
        PLAYING[0] = time.time()
        base = root_of(kind)
        if not base:
            return self.send_json({"error": "Not found"}, 404)
        root = base.resolve()
        path = (root / urllib.parse.unquote(rel)).resolve()
        if root not in path.parents or not path.is_file():
            return self.send_json({"error": "Not found"}, 404)
        size = path.stat().st_size
        start, end, status = 0, size - 1, 200
        m = re.match(r"bytes=(\d*)-(\d*)$", self.headers.get("Range", "").strip())
        if m and (m.group(1) or m.group(2)):
            if m.group(1):
                start = int(m.group(1))
                end = min(int(m.group(2)), size - 1) if m.group(2) else size - 1
            else:
                start = max(0, size - int(m.group(2)))
            if start > end:
                self.send_response(416)
                self.send_header("Content-Range", f"bytes */{size}")
                self.end_headers()
                return
            status = 206
        self.send_response(status)
        self.send_header("Content-Type", AUDIO_TYPES.get(path.suffix.lower()) or mimetypes.guess_type(path.name)[0] or "application/octet-stream")
        self.send_header("Accept-Ranges", "bytes")
        self.send_header("Content-Length", str(end - start + 1))
        if status == 206:
            self.send_header("Content-Range", f"bytes {start}-{end}/{size}")
        self.end_headers()
        if head:
            return
        try:
            with open(path, "rb") as f:
                f.seek(start)
                left = end - start + 1
                while left > 0:
                    chunk = f.read(min(65536, left))
                    if not chunk:
                        break
                    self.wfile.write(chunk)
                    left -= len(chunk)
        except (ConnectionResetError, BrokenPipeError, ConnectionAbortedError):
            pass

    def do_GET(self):
        if not self.ours():
            return
        for kind in ("library", "omniget"):
            if self.path.startswith(f"/{kind}/"):
                return self.serve_local(kind, self.path[len(kind) + 2:].split("?")[0])
        if self.path == "/":
            self.send_response(302)
            self.send_header("Location", "/curator.html")
            self.end_headers()
        elif self.path.startswith("/api/leo-poses"):
            q = urllib.parse.parse_qs(urllib.parse.urlparse(self.path).query)
            self.send_json(dict(curator_leo.pose_set(q.get("style", ["app"])[0]), styles=curator_leo.style_list()))
        elif self.path.startswith("/api/leo-assets"):
            self.send_json({"css": curator_leo.KEYFRAMES, "defs": curator_leo.DEFS})
        elif self.path.startswith("/api/leo"):
            self.send_json(leo_card() if gen.get("running") else curator_leo.card(urllib.parse.parse_qs(urllib.parse.urlparse(self.path).query).get("style", ["app"])[0]))
        elif self.path.startswith("/api/art-options"):
            q = urllib.parse.parse_qs(urllib.parse.urlparse(self.path).query)
            self.send_json(art_options(q.get("artist", [""])[0], q.get("title", [""])[0], q.get("id", [""])[0]))
        elif self.path.startswith("/api/cover?"):
            f = urllib.parse.parse_qs(urllib.parse.urlparse(self.path).query).get("f", [""])[0]
            path = COVERS / f
            if not re.fullmatch(r"[0-9a-f]{16}\.(jpg|png|webp|gif)", f) or not path.is_file():
                return self.send_json({"error": "Not found"}, 404)
            data = path.read_bytes()
            self.send_response(200)
            self.send_header("Content-Type", mimetypes.guess_type(f)[0] or "image/jpeg")
            self.send_header("Content-Length", str(len(data)))
            self.send_header("Cache-Control", "max-age=31536000, immutable")
            self.end_headers()
            self.wfile.write(data)
        elif self.path.startswith("/api/art"):
            q = urllib.parse.parse_qs(urllib.parse.urlparse(self.path).query)
            self.send_json({"url": album_art(q.get("artist", [""])[0], q.get("title", [""])[0], q.get("id", [""])[0])})
        elif self.path.startswith("/api/preview?"):
            q = urllib.parse.parse_qs(urllib.parse.urlparse(self.path).query)
            one = lambda k: q.get(k, [""])[0]
            try:
                data = preview_sound(one("artist"), one("title"), one("u"))
            except ValueError as e:
                return self.send_json({"error": str(e) if "preview of" in str(e) else "That preview isn't available."}, 400)
            except Exception:
                return self.send_json({"error": "That preview isn't available."}, 400)
            self.send_response(200)
            self.send_header("Content-Type", "audio/mp4" if data[4:8] == b"ftyp" else "audio/mpeg")
            self.send_header("Content-Length", str(len(data)))
            self.send_header("Cache-Control", "max-age=3600")
            self.end_headers()
            self.wfile.write(data)
        elif self.path.startswith("/api/insights"):
            self.send_json(insights())
        elif self.path.startswith("/api/recent"):
            self.send_json(curator_extras.recent(read_listens()))
        elif self.path.startswith("/api/story"):
            q = urllib.parse.parse_qs(urllib.parse.urlparse(self.path).query)
            self.send_json(listening_story(q.get("period", ["month"])[0]))
        elif self.path.startswith("/api/summary"):
            q = urllib.parse.parse_qs(urllib.parse.urlparse(self.path).query)
            self.send_json(curator_extras.summary(read_listens(), q.get("period", ["month"])[0]))
        elif self.path.startswith("/api/local"):
            q = urllib.parse.parse_qs(urllib.parse.urlparse(self.path).query)
            self.send_json(local_of({"ids": q.get("ids", [""])[0]}))
        elif self.path.startswith("/api/gains"):
            self.send_json(GAINS.all())
        elif self.path.startswith("/api/lastfm"):
            self.send_json(LASTFM.status())
        elif self.path.startswith("/api/update"):
            self.send_json(dict(curator_updater.status(VERSION), **phone_update_status()))
        elif self.path == "/api/seen":
            self.send_json(PAGE_SEEN)
        elif self.path.startswith("/api/version"):
            self.send_json({"version": page_version(), "server": VERSION})
        elif self.path.startswith("/api/lyrics"):
            q = urllib.parse.parse_qs(urllib.parse.urlparse(self.path).query)
            g = lambda k: q.get(k, [""])[0]
            try:
                dur = float(g("dur") or 0)
            except ValueError:
                dur = 0
            self.send_json(lyrics(g("artist"), g("title"), g("id"), dur))
        elif self.path.startswith("/api/img"):
            q = urllib.parse.parse_qs(urllib.parse.urlparse(self.path).query)
            url = q.get("u", [""])[0]
            try:
                cover_address(url)
            except ValueError:
                return self.send_json({"error": "Not found"}, 404)
            try:                                         # soon=1: say so when it isn't here yet, rather than keep the page waiting
                data, ctype = cover_for(url, .8 if q.get("soon") else 25)
            except NotYet:
                return self.send_json({"soon": True}, 503)
            except Exception:
                return self.send_json({"error": "No cover right now"}, 404)
            self.send_response(200)
            self.send_header("Content-Type", ctype)
            self.send_header("Content-Length", str(len(data)))
            self.send_header("Cache-Control", "max-age=2592000")
            self.end_headers()
            self.wfile.write(data)
        elif self.path.startswith(("/api/downloads", "/api/omniget")):
            self.send_json(download_state())
        elif self.path.startswith("/api/profiles"):
            self.send_json(profiles_list())
        elif self.path.startswith("/api/sync"):
            self.send_json(SYNC.status() if SYNC else {"enabled": False})
        elif self.path.startswith("/api/generate"):
            with gen_lock:
                self.send_json(dict(gen))
        elif self.path.startswith("/api/seeds"):
            self.send_json(seed_suggestions(None if "all=1" in self.path else 6))
        elif self.path.startswith("/api/wall-found?"):
            q = urllib.parse.parse_qs(urllib.parse.urlparse(self.path).query)
            self.send_json({"tiles": list(_found_now.get(q.get("turn", [""])[0]) or [])})
        elif self.path.startswith("/api/shelves"):
            self.send_json(shelves_view())
        elif self.path.startswith("/api/albums"):
            q = urllib.parse.parse_qs(urllib.parse.urlparse(self.path).query)
            try:
                if "preview" in q:
                    self.send_json(album_preview(q["preview"][0]))
                elif "years" in q:
                    self.send_json(disco_years(q["years"][0], q.get("name", [""])[0]))
                elif "artist" in q:
                    self.send_json(album_list(q["artist"][0]))
                elif "q" in q:
                    self.send_json(album_artists(q["q"][0]))
                else:
                    self.send_json(my_albums())
            except Exception as e:
                self.send_json({"error": f"The music catalogue didn't answer: {e}"}, 502)
        elif self.path.startswith("/api/find"):
            self.send_json(find_seed(urllib.parse.parse_qs(urllib.parse.urlparse(self.path).query).get("q", [""])[0]))
        elif self.path.startswith("/api/ai"):
            self.send_json(ai_status())
        elif self.path.startswith("/api/research"):
            self.send_json(research_preview(urllib.parse.parse_qs(urllib.parse.urlparse(self.path).query)))
        elif self.path.startswith("/api/tools"):
            self.send_json(tools_status())
        elif self.path.startswith("/api/deleted"):
            self.send_json(deleted_list())
        elif self.path.startswith("/api/by-artist?"):
            q = urllib.parse.parse_qs(urllib.parse.urlparse(self.path).query)
            try:
                self.send_json(artist_page((q.get("name") or [""])[0]))
            except Exception as e:
                self.send_json({"error": str(e) or "The music catalogue didn't answer."}, 400)
        elif self.path.startswith("/api/health"):
            self.send_json(library_health())
        elif self.path.startswith("/api/review"):
            q = urllib.parse.parse_qs(urllib.parse.urlparse(self.path).query)
            self.send_json(curator_extras.year_review(read_listens(), int(q.get("year", [datetime.now().year])[0]),
                                                      [{"title": s["title"], "created": s["created"]} for s in all_signals()]))
        elif self.path.startswith("/api/sound-find"):
            try:
                self.send_json(sound_find(urllib.parse.parse_qs(urllib.parse.urlparse(self.path).query)))
            except ValueError as e:
                self.send_json({"error": str(e)}, 400)
        elif self.path.startswith("/api/sound"):
            self.send_json(EARS.status())
        elif self.path.startswith("/api/learning"):
            self.send_json(learning_view())
        elif self.path.startswith("/api/liner"):
            self.send_json(liner_notes(urllib.parse.parse_qs(urllib.parse.urlparse(self.path).query)))
        elif self.path.startswith("/api/threads"):
            self.send_json(threads_view())
        elif self.path.startswith("/api/blocked"):
            self.send_json({"blocked": blocked_artists()})
        elif self.path.startswith("/api/signals"):
            try:
                self.send_json(load_signals())
            except Exception as e:
                self.send_json({"error": str(e)}, 500)
        elif self.path.startswith("/api/backups"):
            self.send_json(backups_view())
        elif self.path.split("?")[0] == "/curator.html" and PAGE:
            self.send_response(200)
            self.send_header("Content-Type", "text/html; charset=utf-8")
            self.send_header("Content-Length", str(len(PAGE)))
            self.send_header("Cache-Control", "no-store")
            self.end_headers()
            self.wfile.write(PAGE)
        elif self.path.split("?")[0] in ("/curator.html", "/app/curator.ico"):
            super().do_GET()                           # nothing else in this folder is for the page: settings, keys, logs
        else:
            self.send_json({"error": "Not found"}, 404)

    def do_POST(self):
        if not self.ours():
            return
        if self.path.startswith(("/api/downloads", "/api/omniget")):
            try:
                n = min(int(self.headers.get("Content-Length", 0)), 200000)
                return self.send_json(start_downloads(json.loads(self.rfile.read(n) or b"{}")))
            except Exception as e:
                return self.send_json({"error": str(e)}, 500)
        if self.path.startswith("/api/update"):
            try:
                n = int(self.headers.get("Content-Length") or 0)
                body = json.loads(self.rfile.read(n) or b"{}") if n else {}
                if body.get("action") == "apply":
                    if ANDROID:                         # code alone if it can; a new APK only when the app itself changed
                        stage_phone_update()
                        if IOS:                         # new code starts with the app; a new app comes from its page
                            return self.send_json({"updated": "", "page": f"https://github.com/{curator_updater.REPO}/releases/latest"})
                        if PHONE_UPDATE["ready"] and SHELL >= 2:
                            return self.send_json({"updated": PHONE_UPDATE["ready"], "restart": True})
                        return self.send_json(curator_updater.apk(VERSION))
                    return self.send_json(curator_updater.apply(HERE, VERSION))
                curator_updater.latest(force=True)
                return self.send_json(curator_updater.status(VERSION))
            except Exception as e:
                return self.send_json({"error": str(e) or "Couldn't update."}, 400)
        if self.path.startswith("/api/history-file"):
            q = urllib.parse.parse_qs(urllib.parse.urlparse(self.path).query)
            one = lambda k: (q.get(k) or [""])[0]
            try:
                return self.send_json(history_file(one("name"), self.rfile, int(self.headers.get("Content-Length") or 0), one("first") == "1", one("last") == "1"))
            except Exception as e:
                self.close_connection = True             # some of the file may be unread
                return self.send_json({"error": str(e) or "Couldn't read that file."}, 400)
        if self.path.startswith("/api/seen"):            # which window opened the page, and what went wrong in it
            n = min(int(self.headers.get("Content-Length") or 0), 4000)
            d = json.loads(self.rfile.read(n) or b"{}")
            PAGE_SEEN["ua"] = self.headers.get("User-Agent", "")[:300]
            if d.get("error"):
                PAGE_SEEN["errors"] = (PAGE_SEEN["errors"] + [clean(d["error"], 300)])[-20:]
                print("In the page:", clean(d["error"], 300))
            return self.send_json({"ok": True})
        if self.path.startswith("/api/playing"):
            PLAYING[0] = time.time()
            return self.send_json({"ok": True})
        routes = {"/api/save": save, "/api/add": add_track, "/api/saveas": save_as, "/api/rename": rename, "/api/delete": delete_signal, "/api/feel": set_feel,
                  "/api/gain": lambda d: GAINS.set(d.get("id"), d.get("gain", 1)),
                  "/api/share": lambda d: {"code": curator_extras.share_code(parse(signal_path(d.get("file"))))},
                  "/api/import": import_shared, "/api/wall": wall_view, "/api/wall-like": wall_like, "/api/wall-keep": wall_keep, "/api/history": history_action, "/api/lastfm": lastfm_action,
                  "/api/radio": radio, "/api/health-fix": fix_library, "/api/sound": sound_action, "/api/tuning": tuning_action, "/api/thread-toggle": thread_toggle, "/api/tools/setup": setup_tools, "/api/redownload": redownload,
                  "/api/backup": backup_action, "/api/export-m3u": export_m3u, "/api/share-page": share_page, "/api/album-feel": album_feel, "/api/album-delete": delete_album, "/api/block": block_action, "/api/private": private_action, "/api/radio-keep": keep_radio, "/api/renumber": renumber,
                  "/api/restore": restore_signal, "/api/generate-cancel": cancel_generate, "/api/relink": relink, "/api/song-options": song_options, "/api/right-song": right_song, "/api/find-records": find_records, "/api/retry": retry, "/api/comment": comment, "/api/resolve": resolve_pending, "/api/listen": listen,
                  "/api/tools/update": lambda d: update_ytdlp(force=True),
                  "/api/profiles": profile_action, "/api/generate": generate, "/api/ai": ai_action, "/api/feeling": read_feeling,
                  "/api/album": get_album, "/api/shelf-no": shelf_no, "/api/about-artist": about_artist, "/api/album-retry": retry_album, "/api/art-set": set_art,
                  "/api/sync": sync_action, "/api/profile-export": export_profile,
                  "/api/profile-import": lambda d: import_profile_bytes(base64.b64decode(str(d.get("data") or "").split(",")[-1]))}
        fn = routes.get(self.path.split("?")[0])
        if not fn:
            return self.send_json({"error": "Not found"}, 404)
        try:
            n = min(int(self.headers.get("Content-Length", 0)), 12_000_000 if self.path.startswith("/api/art-set") else
                    80_000_000 if self.path.startswith("/api/profile-import") else 200000)
            r = fn(json.loads(self.rfile.read(n) or b"{}"))
            for s in (r, r.get("signal")) if isinstance(r, dict) else ():        # a playlist on its way to the page
                if isinstance(s, dict) and "tracks" in s and "sourceId" in s:
                    feel_shown(s)
            self.send_json(r)
        except ValueError as e:
            self.send_json({"error": str(e)}, 400)
        except Exception as e:
            self.send_json({"error": str(e)}, 500)


try:                                                    # the page this code came with. An update puts new files in place while music may
    PAGE = (HERE / "curator.html").read_bytes()         # still be playing: until the restart, the old page goes with the old code
except OSError:
    PAGE = b""


def page_version():
    """The version of the page that's actually being served, so the page only reloads for a real change."""
    m = re.search(rb"const PAGE_VERSION = '([^']+)'", PAGE)
    return m.group(1).decode() if m else VERSION


class QuietServer(ThreadingHTTPServer):
    """Don't fill the log with requests the page simply abandoned (a reload, a skipped track)."""
    request_queue_size = 64                            # covers and marks can arrive in a burst
    allow_reuse_address = os.name != "nt"              # on Windows that lets two copies share the port, and a stuck one takes the calls

    def process_request(self, request, client_address):
        """A thread for each request, started without waiting for it. threading.Thread.start() waits for ever when the PC
        is out of memory at that moment, and then nothing is answered again."""
        _thread.start_new_thread(self.process_request_thread, (request, client_address))

    def handle_error(self, request, client_address):
        import sys as _s
        if isinstance(_s.exc_info()[1], (ConnectionAbortedError, ConnectionResetError, BrokenPipeError)):
            return
        super().handle_error(request, client_address)


def open_browser(url):
    """Open in Zen; fall back to the default browser."""
    for exe in (Path(os.environ.get("ProgramFiles", r"C:\Program Files")) / "Zen Browser" / "zen.exe",
                Path(os.environ.get("LOCALAPPDATA", "")) / "Zen Browser" / "zen.exe"):
        if exe.is_file():
            try:
                subprocess.Popen([str(exe), url])
                return
            except OSError:
                pass
    webbrowser.open(url)


RESTART = threading.Event()


def restart_on_change(server):
    """When server.py is updated, stop cleanly with exit code 3; Start curator.bat runs it again."""
    files = [Path(__file__), HERE / "engine.py", HERE / "ai.py", HERE / "research.py", HERE / "threads.py",
             HERE / "sources.py", HERE / "kb.py", HERE / "updater.py", HERE / "net.py", HERE / "extras.py",
             HERE / "sync.py", HERE / "sound.py", HERE / "sound_worker.py", HERE / "tuning.py", HERE / "sharepage.py", HERE / "store.py", HERE / "matching.py", HERE / "story.py",
             HERE / "leo.py", HERE / "feeling.py", HERE / "curator.html"]
    stamp = lambda: tuple(f.stat().st_mtime if f.is_file() else 0 for f in files)
    seen = stamp()
    while True:
        time.sleep(2)
        try:
            m = stamp()
            if m == seen:
                continue
            time.sleep(1)
            for f in files:                                               # only restart into code that parses
                if f.is_file() and f.suffix == ".py":
                    compile(f.read_text(encoding="utf-8"), str(f), "exec")
            seen = m
        except Exception:
            continue
        # let songs that are downloading finish first (up to 10 minutes), then go at once:
        # open connections, like a song streaming to the player, must not hold the restart up
        deadline = time.time() + 600
        # and never cut a song off: wait until the player has been quiet for 30 s (up to 15 minutes)
        deadline2 = time.time() + 900
        while time.time() - PLAYING[0] < 30 and time.time() < deadline2:
            time.sleep(2)
        while (active or dl_queue) and time.time() < deadline:
            time.sleep(2)
        print("The Curator updated: restarting…")
        try:
            local_ai.stop()
        except Exception:
            pass
        RESTART.set()                                  # exit code 3 tells Start curator.bat / the app to start it again
        threading.Thread(target=server.shutdown, daemon=True).start()   # ask it to stop, but never wait on it
        time.sleep(3)
        os._exit(3)


PAGE_SEEN = {"ua": "", "errors": []}
SERVING = []                                           # the page's own server, so it can be opened again


# set once the start-up work is done. The version is answered before that, so the window can tell "starting" from "not there"
READY = threading.Event()
READY.set()


def leave_with(pid):
    """Stop when the app's window is gone, even if it crashed and couldn't say so: a server left behind keeps its memory,
    and gets in the way of the next one."""
    try:
        import ctypes
        k = ctypes.WinDLL("kernel32", use_last_error=True)
        k.OpenProcess.restype, k.OpenProcess.argtypes = ctypes.c_void_p, [ctypes.c_uint32, ctypes.c_int, ctypes.c_uint32]
        k.WaitForSingleObject.restype, k.WaitForSingleObject.argtypes = ctypes.c_uint32, [ctypes.c_void_p, ctypes.c_uint32]
        h = k.OpenProcess(0x00100000, 0, pid)                # only the right to wait for it
        if h and k.WaitForSingleObject(h, 0xFFFFFFFF) == 0:
            time.sleep(6)                                    # closing normally, it stops this one itself
            os._exit(0)
    except Exception as e:
        print("Can't watch the app's window:", e)


def open_server():
    s = QuietServer(("127.0.0.1", PORT), partial(Handler, directory=str(HERE)))
    s.daemon_threads = True                            # never wait on a connection (a song streaming) to stop
    SERVING[:] = [s]
    return s


def answering(timeout=2):
    try:
        with urllib.request.urlopen(f"http://127.0.0.1:{PORT}/api/version", timeout=timeout) as r:
            return bool(json.loads(r.read()).get("version"))
    except Exception:
        return False


def end_stuck():
    """Windows: stop a Curator left over from before that holds the port but answers nothing. Only ever a Python running
    a server.py. True if one was stopped."""
    ended = False
    try:
        hide = getattr(subprocess, "CREATE_NO_WINDOW", 0)
        rows = subprocess.run(["netstat", "-ano", "-p", "TCP"], capture_output=True, text=True, errors="replace",
                              timeout=30, creationflags=hide).stdout.splitlines()
        rows = [r.split() for r in rows]
        pids = {int(r[-1]) for r in rows if len(r) >= 5 and r[1] == f"127.0.0.1:{PORT}" and r[2] == "0.0.0.0:0" and r[-1].isdigit()}
        for pid in pids - {0, os.getpid()}:
            cmd = subprocess.run(["powershell", "-NoProfile", "-NonInteractive", "-Command",
                                  f"(Get-CimInstance Win32_Process -Filter 'ProcessId={pid}').CommandLine"],
                                 capture_output=True, text=True, errors="replace", timeout=60, creationflags=hide).stdout.lower()
            if "python" in cmd and "server.py" in cmd:
                os.kill(pid, signal.SIGTERM)                   # on Windows this ends it at once
                print(f"Stopped a stuck copy from before (process {pid}).")
                ended = True
            else:
                print(f"Port {PORT} is taken by something else: {cmd.strip()[:160] or pid}")
    except Exception as e:
        print("Couldn't look for a stuck copy:", e)
    return ended


def take_port():
    """The page's server; None if another copy is running and answering, or the port can't be had."""
    def attempt(seconds):
        until = time.time() + seconds
        while True:
            try:
                return open_server()
            except OSError:
                if answering() or time.time() > until:
                    return None
                time.sleep(.3)
    server = attempt(8)                                # one that's just closing lets go within a moment
    if not server and os.name == "nt" and not answering(4) and end_stuck():
        server = attempt(10)
    return server


def stay_answering():
    """If this copy goes deaf for over a minute, let the app start a fresh one."""
    missed = 0
    while True:
        time.sleep(15)
        missed = 0 if answering(15) else missed + 1
        if missed >= 4:
            print("Not answering any more: starting again.")
            os._exit(4)


def listen_again():
    """iOS closes a sleeping app's listening connections. Asked when the app is back in front: if the page's server
    doesn't answer, open it again (and Wi-Fi sync's with it)."""
    try:
        with urllib.request.urlopen(f"http://127.0.0.1:{PORT}/api/version", timeout=2) as r:
            r.read()
        return False
    except OSError:
        pass
    old = SERVING[0] if SERVING else None
    if old:
        threading.Thread(target=old.shutdown, daemon=True).start()
        old.server_close()
    for _ in range(20):
        try:
            threading.Thread(target=open_server().serve_forever, daemon=True).start()
            break
        except OSError:
            time.sleep(.25)
    if SYNC and SYNC.running:
        SYNC.stop()
        try:
            SYNC.start()
        except ValueError as e:
            print(e)
    print("Listening again after a sleep.")
    return True


def get_ready():
    """Everything the page needs in place, then the quiet work in the background."""
    activate()
    keep_backup("at start", 6 * 3600)           # before anything is tidied or numbered
    renumber()                                  # uids, duplicates folded, numbers by when made: before any sync
    global SYNC
    try:
        SYNC = curator_sync.Sync(DATA, ANDROID, {
            "profile_paths": profile_paths, "active": lambda: profiles_data()["active"], "profile_name": profile_name,
            "listen_lock": listen_lock, "local_files": local_files, "local_path": local_path, "library": library,
            "profiles": every_profile, "make_profile": make_profile, "profile_uid": profile_uid,
            "import_code": lambda code: import_shared({"code": code}), "import_profile": import_profile_bytes, "sound": EARS, "tuner": TUNER,
            "backup": lambda: keep_backup("before a sync", 6 * 3600), "changed": lambda: renumber()})
    except Exception as e:
        print(f"Wi-Fi sync couldn't start: {e}")
    def check_updates():                               # every six hours, so the page can say when there's news
        if ANDROID:
            time.sleep(20)                             # let the app settle first
        while True:
            try:
                curator_updater.latest(force=True)
                if ANDROID:
                    stage_phone_update()               # on the phone: fetch the new code by itself, ready for next start
            except Exception:
                pass
            time.sleep(3 * 3600 if ANDROID else 6 * 3600)
    threading.Thread(target=check_updates, daemon=True).start()
    threading.Thread(target=startup_check, daemon=True).start()
    threading.Thread(target=keep_covers, daemon=True).start()
    threading.Thread(target=fresh_ahead, daemon=True).start()
    threading.Thread(target=backup_loop, daemon=True).start()
    threading.Thread(target=first_run_tools, daemon=True).start()
    if not ANDROID:
        threading.Thread(target=EARS.library_pass, args=(local_files, local_path, lambda: time.time() - PLAYING[0] > 30), daemon=True).start()
        threading.Thread(target=EARS.idle_stop, daemon=True).start()
    try:
        curator_updater.migrate(DATA, settings, save_settings)   # data from older versions, brought up to date
    except Exception as e:
        print(f"Couldn't bring the data up to date: {e}")
    ensure_tools()
    start_workers()
    threading.Thread(target=update_ytdlp, daemon=True).start()    # weekly, in the background
    if ANDROID:                                        # this code started and is answering: android_main trusts it
        def confirm():
            time.sleep(8)
            try:
                with urllib.request.urlopen(f"http://127.0.0.1:{PORT}/api/version", timeout=10) as r:
                    r.read()
                import android_main
                android_main.code_ok(VERSION)
            except Exception as e:
                print("Couldn't confirm this code runs:", e)
        threading.Thread(target=confirm, daemon=True).start()


def main():
    url = f"http://127.0.0.1:{PORT}/"
    server = take_port()
    if not server:
        if not answering(4):
            print(f"Port {PORT} is taken, and whatever has it doesn't answer.")
            sys.exit(1)
        print("The Curator is already running.")
        if not os.environ.get("CURATOR_APP"):
            open_browser(url)
        return
    print(f"The Curator is running at {url}\nClose this window to stop it.")
    if not os.environ.get("CURATOR_RESTARTED") and not os.environ.get("CURATOR_APP"):
        open_browser(url)   # the desktop app shows its own window instead
    if not ANDROID:                                    # on a phone, new code comes as a new app
        threading.Thread(target=restart_on_change, args=(server,), daemon=True).start()
    if os.name == "nt" and os.environ.get("CURATOR_WINDOW", "").isdigit():
        threading.Thread(target=leave_with, args=(int(os.environ["CURATOR_WINDOW"]),), daemon=True).start()
    if os.environ.get("CURATOR_APP") and not ANDROID and not IOS:      # the app's window starts it again
        threading.Thread(target=stay_answering, daemon=True).start()
    READY.clear()

    def begin():
        t0 = time.time()
        try:
            get_ready()
        except Exception:                              # better a page that says what's wrong than no page
            traceback.print_exc()
        READY.set()
        if time.time() - t0 > 8:
            print(f"Starting took {time.time() - t0:.0f} seconds.")
    threading.Thread(target=begin, daemon=True).start()
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    except (OSError, ValueError):
        if not IOS:                                    # its connection was closed while the app slept: listen_again() opens it
            raise
    if RESTART.is_set() and not ANDROID:               # stopped for an update: whichever thread gets here first
        os._exit(3)


if __name__ == "__main__":
    main()
