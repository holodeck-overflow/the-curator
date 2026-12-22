"""Your listening from before the Curator, brought in once per profile and kept beside its listening log (history.json).

  a file       Spotify's "Download your data" (either kind), YouTube Music from Google Takeout (JSON), an iTunes or
               Apple Music library (XML), or a CSV with artist and track columns. A .zip can be given as it comes.
  a name       Last.fm (needs your free key) or ListenBrainz (no key): public listening totals, by user name.

Only artist, title and how often are kept; the rest of the file (dates, places, addresses) is never stored.
What it does: your most played artists make a wall to start from and count a little as liked; your most played
songs help find your threads; and songs you already know well aren't suggested back to you.
"""
import collections
import csv
import io
import json
import plistlib
import re
import time
import urllib.error
import urllib.parse
import urllib.request
import zipfile
from pathlib import Path

import store
from engine import SEASONAL, clean_artist, norm, tidy
from net import UA, urlopen

HEARD = 30_000                 # milliseconds before a stream counts, as on Spotify
KNOWN = 3                      # plays before a song counts as one you know
BIG = 400_000_000              # the most one file inside a zip may unpack to
WANTED = re.compile(r"(streaming_?history.*(audio|music).*|streaminghistory\d*|endsong.*|yourlibrary|watch-history|.*library.*)\.(json|xml)$|.*\.csv$", re.I)
SKIP = re.compile(r"video|podcast|audiobook", re.I)


class Plays:
    """Songs and how often they were played, from however many files."""

    def __init__(self):
        self.n, self.names, self.artists, self.source = collections.Counter(), {}, collections.Counter(), ""

    def add(self, artist, title, n=1):
        artist, title = clean_artist(re.sub(r"\s+", " ", str(artist or ""))).strip()[:120], tidy(re.sub(r"\s+", " ", str(title or "")))[:200].strip()
        if not artist or artist.lower() in ("various artists", "unknown artist") or n <= 0:
            return
        self.artists[artist] += n
        if title:
            k = norm(f"{artist} {title}") or f"{artist} {title}".lower()
            self.names.setdefault(k, (artist, title))
            self.n[k] += n

    def result(self):
        """What is kept: totals only."""
        by, name = collections.Counter(), {}
        for a, n in self.artists.items():                    # one spelling per artist, the most played one
            k = norm(a) or a.lower()
            by[k] += n
            if k not in name or n > self.artists[name[k]]:
                name[k] = a
        return {"source": self.source, "added": time.strftime("%Y-%m-%d"), "plays": sum(self.artists.values()),
                "artists": [[name[k], n] for k, n in by.most_common(400)],
                "songs": [[" — ".join(self.names[k]), n] for k, n in self.n.most_common(5000)]}


# ---------------- files
def read_json(data, plays):
    if isinstance(data, dict) and isinstance(data.get("tracks"), list):        # songs saved on Spotify
        for t in data["tracks"]:
            if isinstance(t, dict):
                plays.add(t.get("artist"), t.get("track"), KNOWN)
        return "Spotify"
    if not isinstance(data, list):
        return ""
    source = ""
    for r in data:
        if not isinstance(r, dict):
            continue
        if "master_metadata_track_name" in r:                                  # Spotify, the whole history
            source = "Spotify"
            if (r.get("ms_played") or 0) >= HEARD:
                plays.add(r.get("master_metadata_album_artist_name"), r.get("master_metadata_track_name"))
        elif "msPlayed" in r and "trackName" in r:                             # Spotify, the last year
            source = "Spotify"
            if (r.get("msPlayed") or 0) >= HEARD:
                plays.add(r.get("artistName"), r.get("trackName"))
        elif "header" in r and "titleUrl" in r:                                # Google Takeout
            channel = str(((r.get("subtitles") or [{}])[0] or {}).get("name") or "")
            if r["header"] != "YouTube Music" and not channel.endswith(" - Topic"):
                continue                                                       # an ordinary video, not a song
            source = "YouTube Music"
            title = str(r.get("title") or "")
            plays.add(channel, title[8:] if title.startswith("Watched ") else "")
    return source


def read_csv(text, plays):
    rows = csv.reader(io.StringIO(text))
    head = [h.strip().lower() for h in next(rows, [])]
    pick = lambda *names: next((head.index(n) for n in names if n in head), None)
    a, t = pick("artist name(s)", "artist name", "artist", "artists"), pick("track name", "track", "title", "song", "name")
    n = pick("play count", "plays", "playcount", "count")
    if a is None or t is None:
        return ""
    for r in rows:
        if len(r) > max(a, t):
            times = int(r[n]) if n is not None and len(r) > n and r[n].strip().isdigit() else 1
            plays.add(r[a].split(";")[0], r[t], times)
    return "your file"


def read_bytes(name, raw, plays):
    head = raw[:400].lstrip(b"\xef\xbb\xbf \r\n\t")
    if head.startswith((b"[", b"{")):
        return read_json(json.loads(raw.decode("utf-8-sig")), plays)
    if head.startswith((b"<?xml", b"<!DOCTYPE plist", b"<plist", b"bplist")):
        for t in (plistlib.loads(raw).get("Tracks") or {}).values():
            if not t.get("Podcast") and not t.get("Movie"):
                plays.add(t.get("Artist"), t.get("Name"), int(t.get("Play Count") or 0))
        return "Apple Music"
    if head.lower().startswith((b"<html", b"<!doctype html")):
        raise ValueError("That’s the web page version. In Google Takeout, choose JSON as the format for history, then bring that file.")
    return read_csv(raw.decode("utf-8-sig", "replace"), plays)


def read_file(path, name, plays):
    """One file, or a zip of them. Says where it came from in plays.source."""
    found = ""
    try:
        if zipfile.is_zipfile(path):
            with zipfile.ZipFile(path) as z:
                for i in z.infolist():
                    base = i.filename.rsplit("/", 1)[-1]
                    if i.is_dir() or i.file_size > BIG or not WANTED.match(base) or SKIP.search(base):
                        continue
                    try:
                        found = read_bytes(base, z.read(i), plays) or found
                    except (ValueError, plistlib.InvalidFileException):
                        continue
        else:
            found = read_bytes(name, Path(path).read_bytes(), plays)
    except (json.JSONDecodeError, UnicodeDecodeError, plistlib.InvalidFileException, zipfile.BadZipFile):
        raise ValueError(f"Couldn’t read {name}. Is it the file as it was downloaded?")
    if found:
        plays.source = found
    return found


# ---------------- names
def _get(url):
    with urlopen(urllib.request.Request(url, headers={"User-Agent": UA, "Accept": "application/json"}), timeout=20) as r:
        body = r.read()
        return json.loads(body.decode("utf-8")) if body else {}


def from_name(service, user, key="", get=_get):
    """Your totals by user name: Last.fm or ListenBrainz."""
    p, q = Plays(), urllib.parse.quote(user, safe="")
    songs = {}
    try:
        if service == "listenbrainz":
            p.source, base = "ListenBrainz", f"https://api.listenbrainz.org/1/stats/user/{q}/"
            arts = [(a.get("artist_name"), a.get("listen_count")) for a in
                    ((get(base + "artists?count=100&range=all_time") or {}).get("payload") or {}).get("artists") or []]
            tracks = [(t.get("artist_name"), t.get("track_name"), t.get("listen_count")) for off in (0, 100, 200) for t in
                      ((get(base + f"recordings?count=100&offset={off}&range=all_time") or {}).get("payload") or {}).get("recordings") or []]
        else:
            if not key:
                raise ValueError("Last.fm needs your free key first: Settings, then Keys.")
            p.source, base = "Last.fm", "https://ws.audioscrobbler.com/2.0/?" + urllib.parse.urlencode(
                {"user": user, "api_key": key, "format": "json", "period": "overall", "limit": 200}) + "&method="
            d = get(base + "user.gettopartists") or {}
            if d.get("error"):
                raise ValueError(d.get("message") or "Last.fm couldn’t find that.")
            arts = [(a.get("name"), a.get("playcount")) for a in (d.get("topartists") or {}).get("artist") or []]
            tracks = [((t.get("artist") or {}).get("name"), t.get("name"), t.get("playcount")) for page in (1, 2) for t in
                      ((get(base + f"user.gettoptracks&page={page}") or {}).get("toptracks") or {}).get("track") or []]
    except urllib.error.HTTPError as e:
        if e.code == 404:
            raise ValueError(f"No one called “{user}” on {p.source}.")
        if e.code == 403:
            raise ValueError(f"{p.source} turned that down. Check the key in Settings, and that the profile’s listening isn’t private.")
        raise ValueError(f"{p.source} isn’t answering right now. Try again in a minute.")
    except OSError:
        raise ValueError("Couldn’t reach " + p.source + ". Check the internet and try again.")
    for a, t, n in tracks:
        p.add(a, t, int(n or 0))
    p.artists = collections.Counter()                         # the service's own artist totals cover every song, not only the top ones
    for a, n in arts:
        p.add(a, "", int(n or 0))
    return p


# ---------------- what is kept, per profile
def path_for(listens):
    return Path(listens).with_name("history.json")


_kept = {}


def load(listens):
    p = path_for(listens)
    try:
        k = (str(p), p.stat().st_mtime_ns)
        if k not in _kept:
            d = json.loads(p.read_text(encoding="utf-8"))
            _kept.clear()
            _kept[k] = d if isinstance(d, dict) and d.get("artists") else None
        return _kept[k]
    except (OSError, ValueError):
        return None


def save(listens, plays):
    d = plays.result()
    if len(d["artists"]) < 3:
        raise ValueError("Couldn’t find enough music in there. Bring the file as it was downloaded, or try another.")
    p = path_for(listens)
    p.parent.mkdir(parents=True, exist_ok=True)
    store.write_json(p, d, indent=None, keep=False)
    return d


def forget(listens):
    path_for(listens).unlink(missing_ok=True)


def view(h):
    return {"source": h["source"], "added": h["added"], "plays": h["plays"], "artists": len(h["artists"]), "songs": len(h["songs"])} if h else {}


def favourites(h, n=15):
    """The artists played most, as mild likes."""
    return [a for a, c in h["artists"][:n] if c >= 5] if h else []


def known(h):
    return [s for s, c in h["songs"] if c >= KNOWN] if h else []


def evidence(h, n=10):
    """The songs played most, one per artist, as mild evidence for your threads."""
    out, seen = [], set()
    for s, c in (h["songs"] if h else []):
        a = s.split(" — ")[0]
        if c >= 5 and norm(a) not in seen and not SEASONAL.search(s):
            seen.add(norm(a))
            out.append({"artist": a, "label": s, "weight": 1, "why": f"which you played {c} times on {h['source']}"})
        if len(out) >= n:
            break
    return out


def tiles(h, seen=(), n=18):
    """Your most played artists, each with the song of theirs you played most."""
    skip, best, out = {norm(a) for a in seen}, {}, []
    for s, c in h["songs"]:
        a, _, t = s.partition(" — ")
        if not SEASONAL.search(t):
            best.setdefault(norm(a), t)
    for a, c in h["artists"]:
        if norm(a) in best and norm(a) not in skip:
            out.append({"artist": a, "title": best[norm(a)], "why": f"{c:,} play{'' if c == 1 else 's'}"})
        if len(out) >= n:
            break
    return out
