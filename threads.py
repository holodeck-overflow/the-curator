"""Threads: the qualities in your favourite songs that a signal follows (step 1 of hand-curation in the engine).

A thread is a handful of tags that several songs you loved share, such as "baroque pop, crooner,
orchestral", with the song of yours that carries it best. Tags come from MusicBrainz (free, no key).

How the engine uses them:
  - every candidate song gets the thread it matches best, and how well
  - a pick at the far end must keep one of your threads while changing era or genre,
    so a far pick is a discovery, never a random one
  - each pick's reason names the thread and the song of yours it echoes
"""
import hashlib
import json
import re
import threading
import time
import urllib.parse
import urllib.request
from datetime import date, timedelta
from concurrent.futures import ThreadPoolExecutor

from net import urlopen
from pathlib import Path

API = "https://musicbrainz.org/ws/2"
from net import UA  # noqa: E402  (one name, with a contact, for every site)
MONTH = 30 * 86400
MATCH = .34                       # how much of a thread a song must share to count as keeping it

PLACES = re.compile(r"^(american|british|english|scottish|welsh|irish|uk|usa|us|french|german|italian|spanish|"
                    r"canadian|australian|swedish|norwegian|danish|finnish|icelandic|dutch|belgian|swiss|austrian|"
                    r"japanese|brazilian|mexican|greek|polish|russian|new zealand|nyc|london|.* based|based in .*|"
                    r"europe|european|north american)$")
NOISE = re.compile(r"^(seen live|favou?rites?|my .*|check out|awesome|love|loved|good|great|best|00s|"
                   r"under \d+ listeners|spotify|youtube|wikidata.*|[0-9]{4}|[0-9]{4}s|discogs.*|composer|"
                   r"producer|guitarist|pianist|singer|songwriter|band|vocalist|musician|artist|dj|"
                   r"4ad|sub pop|warp|matador|domino|rough trade|xl recordings|merge records|drag city|factory records|"
                   r"creation records|mute|\d{4} universal fire victim|death by .*|actors?|academy award winner|server name|greyhound|singstimme|britannique|big|game|"
                   r"the lost generation|.* records)$")
GENERIC = {"rock", "pop", "indie", "alternative", "alternative rock", "indie rock", "indie pop", "singer songwriter",
           "electronic", "folk", "male vocalists", "female vocalists", "vocal", "soul", "jazz", "classic rock",
           "pop rock", "rock and indie", "experimental", "acoustic", "instrumental", "soundtrack", "classical",
           "classic pop and rock", "classic rock", "alternative pop", "indie folk", "country", "blues", "ballad"}


def tag_name(t):
    t = re.sub(r"[-_/]+", " ", str(t or "").lower()).strip()
    t = re.sub(r"\s+", " ", t)
    t = re.sub(r"\s+music$", "", t)                      # Wikipedia's "pop music" is MusicBrainz's "pop"
    t = t.replace(" & ", " and ")
    if not t or len(t) > 32 or PLACES.match(t) or NOISE.match(t):
        return ""
    return {"synthpop": "synth pop", "hiphop": "hip hop", "hip hop rap": "hip hop", "jpop": "j pop", "kpop": "k pop", "raï": "rai", "drum n bass": "drum and bass",
            "singer/songwriter": "singer songwriter", "female vocalist": "female vocalists",
            "male vocalist": "male vocalists", "ambient music": "ambient"}.get(t, t)


def weight_of(tag):
    return .35 if tag in GENERIC else 1.0


def norm(s):
    return re.sub(r"[^a-z0-9]+", " ", str(s or "").lower()).strip()


LUCENE = re.compile(r'([+\-!(){}\[\]^"~*?:\\/]|&&|\|\|)')


def q(s):
    """A name made safe inside a MusicBrainz search, so 'The Good, The Bad & The Queen' stays one name."""
    return LUCENE.sub(r"\\\1", str(s or ""))


def year(s):
    s = str(s or "")[:4]
    return int(s) if s.isdigit() else None


class MusicBrainz:
    """MusicBrainz's public API, politely: about one request a second, backing off when it asks us to slow
    down, cached on disk for a month and kept in the knowledge base for 90 days."""

    lock, last = threading.Lock(), 0.0

    def __init__(self, cache_dir, fetch=None, kb=None):
        self.cache = Path(cache_dir)
        self.cache.mkdir(parents=True, exist_ok=True)
        self.fetch = fetch or self._fetch
        self.kb = kb
        self.calls = 0
        self.failed = []                 # what couldn't be read this run, for the note
        self.misses = {}                 # 'search' / 'lookup' -> failures in a row
        self.down = {}                   # services that stopped answering, and when: don't keep waiting on them
        self.patience = None             # seconds until one that's down is tried again; None: not in this run
        self.mem = {}

    def _fetch(self, url):
        req = urllib.request.Request(url, headers={"User-Agent": UA, "Accept": "application/json"})
        with urlopen(req, timeout=20) as r:
            return json.loads(r.read().decode("utf-8"))

    def get(self, path, **qs):
        """The answer, or None if MusicBrainz couldn't be reached (never cached, so it's tried again later)."""
        qs["fmt"] = "json"
        url = API + path + "?" + urllib.parse.urlencode(qs)
        key = self.cache / (hashlib.sha1(url.encode()).hexdigest()[:20] + ".json")
        try:
            if key.is_file() and time.time() - key.stat().st_mtime < MONTH:
                data = json.loads(key.read_text(encoding="utf-8"))
                if data:
                    return data
        except (OSError, ValueError):
            pass
        kind = "search" if path.endswith("/") else "lookup"
        if kind in self.down and (self.patience is None or time.time() - self.down[kind] < self.patience):
            return None
        for attempt in range(3):
            with MusicBrainz.lock:                           # one a second for the whole app, not for each part of it
                wait = MusicBrainz.last + 1.2 - time.time()
                if wait > 0:
                    time.sleep(wait)
                MusicBrainz.last = time.time()
            self.calls += 1
            try:
                data = self.fetch(url)
            except Exception as e:
                code = getattr(e, "code", None)
                if code == 404:
                    return {}
                if attempt < 2:
                    time.sleep(2 ** (attempt + 1))            # 503 "busy, slow down", or a dropped connection
                continue
            self.misses[kind] = 0
            if not data:
                return None
            try:
                key.write_text(json.dumps(data), encoding="utf-8")
            except OSError:
                pass
            return data
        self.misses[kind] = self.misses.get(kind, 0) + 1
        if self.misses[kind] >= 2:                         # busy or unreachable: go on with what's known
            self.down[kind] = time.time()
        return None

    @staticmethod
    def _tags(record, scale=1.0):
        raw = {}
        for t in (record.get("tags") or []) + (record.get("genres") or []):
            raw[t.get("name")] = max(raw.get(t.get("name"), 0), max(1, t.get("count") or 1))
        if not raw:
            return {}
        top = max(raw.values())
        out = {}
        for t, c in sorted(raw.items(), key=lambda x: -x[1])[:14]:
            n = tag_name(t)
            if n:
                out[n] = max(out.get(n, 0), round(scale * (.4 + .6 * c / top), 3))
        return out

    # ---------------- artists
    def by_tag(self, tag, limit=40):
        """[(artist, count)] people filed under a genre, most agreed on first; None if MusicBrainz couldn't be reached."""
        t = tag_name(tag) or norm(tag)
        forms = {t, t.replace(" ", "-"), t.replace(" and ", " & "), t.replace(" ", "")}
        data = self.get("/artist/", query=" OR ".join(f'tag:"{q(f)}"' for f in sorted(forms)), limit=limit)
        if data is None:
            return None
        want, out = {norm(f).replace(" ", "") for f in forms}, []
        for a in data.get("artists") or []:
            n = max([int(x.get("count") or 0) for x in a.get("tags") or [] if norm(x.get("name")).replace(" ", "") in want] or [0])
            if n > 0 and a.get("name"):
                out.append((a["name"], n))
        return sorted(out, key=lambda x: -x[1])

    def newly(self, tag, today=None):
        """[(artist, title)]: records filed under a style that first came out in the last year, and (with no title) bands that
        began lately and are filed under it."""
        t = tag_name(tag) or norm(tag)
        forms = " OR ".join(f'tag:"{q(f)}"' for f in sorted({t, t.replace(" ", "-")}))
        day = today or date.today()
        week = day - timedelta(days=day.weekday())           # the same question all week, so its answer can be kept
        d = self.get("/release-group/", query=f"({forms}) AND firstreleasedate:[{week - timedelta(days=365)} TO {week + timedelta(days=7)}]", limit=60) or {}
        out = [(c.get("name") or (c.get("artist") or {}).get("name"), g.get("title") or "") for g in d.get("release-groups") or [] if not g.get("secondary-types")
               for c in (g.get("artist-credit") or [])[:1] if isinstance(c, dict)]
        d = self.get("/artist/", query=f"({forms}) AND begin:[{day.year - 7} TO {day.year}]", limit=40) or {}
        out += [(a.get("name"), "") for a in d.get("artists") or []]
        seen = {}
        for n, t in out:
            if n and norm(n) != "various artists":
                seen.setdefault(n, t)
        return list(seen.items())

    def first_records(self, name, key):
        """{key(title): (the year it first came out, is it a studio album)}, albums before singles of the same name.
        {} when they aren't known; None when MusicBrainz couldn't be reached."""
        d = self.get("/artist/", query=f'artist:"{q(name)}"', limit=8)
        if d is None:
            return None
        hits = [a for a in d.get("artists") or [] if norm(a.get("name")) == norm(name) or norm(name) in {norm(x.get("name")) for x in a.get("aliases") or []}]
        if not hits:
            return {}
        out, at = {}, 0
        while at < 300:                                      # a hundred at a time; nearly everyone fits in one
            d = self.get("/release-group", artist=hits[0]["id"], limit=100, offset=at)
            if d is None:
                break
            rows = d.get("release-groups") or []
            for g in rows:
                y, more = year(g.get("first-release-date")), g.get("secondary-types") or []
                if y:
                    rank = (g.get("primary-type") != "Album", bool(more), y)
                    k = key(g.get("title"))
                    if k not in out or rank < out[k][0]:
                        out[k] = (rank, y)
            at += 100
            if at >= (d.get("release-group-count") or 0) or not rows:
                break
        return {k: (y, not r[0] and not r[1]) for k, (r, y) in out.items()} if out or d is not None else None

    def artist_by_id(self, mbid, name=""):
        k = "artist:" + mbid
        if k in self.mem:
            return self.mem[k]
        if self.kb and (hit := self.kb.get(k)):
            self.mem[k] = hit
            return hit
        full = self.get(f"/artist/{mbid}", inc="tags+genres")
        if full is None:
            self.failed.append(name or mbid)
            return None
        begin = year((full.get("life-span") or {}).get("begin"))
        era = begin + (20 if begin and full.get("type") == "Person" else 0) if begin else None
        tags = self._tags(full)
        rec = {"kind": "artist", "name": full.get("name") or name, "mbid": mbid, "era": era, "tags": tags,
               "sources": {"tags": "MusicBrainz artist"}}
        if self.kb:
            self.kb.put(k, "artist", rec["name"], mbid, era, tags, rec["sources"])
        self.mem[k] = rec
        return rec

    def artist(self, name, mbid=None):
        """{tags, era} for an artist by name, or None if unknown. Prefer artist_by_id when the ID is known."""
        if mbid:
            return self.artist_by_id(mbid, name)
        k = "artist:" + norm(name)
        if k in self.mem:
            return self.mem[k]
        if self.kb and (hit := self.kb.get(k)):
            self.mem[k] = hit if hit["tags"] else None
            return self.mem[k]
        data = self.get("/artist/", query=f'artist:"{q(name)}"', limit=8)
        if data is None:
            self.failed.append(name)
            return None
        hits = data.get("artists") or []
        n = norm(name)
        exact = [h for h in hits if norm(h.get("name")) == n or any(norm(a.get("name")) == n for a in h.get("aliases") or [])]
        exact.sort(key=lambda h: (-h.get("score", 0), -len(h.get("tags") or [])))
        found = None
        for h in exact[:3]:                       # several share a name: take the first that has anything known
            rec = self.artist_by_id(h["id"], name)
            if rec and rec["tags"]:
                found = rec
                break
        if not found:
            parts = [p for p in re.split(r"\s+(?:&|and|with|feat\.?|ft\.?)\s+", name, flags=re.I) if p.strip()]
            if len(parts) == 2 and "," not in name:   # a duet: the two artists' tags together
                found = self.merge([self.artist(p) for p in parts], name)
        self.mem[k] = found
        if self.kb and found:
            self.kb.put(k, "artist", name, found.get("mbid"), found.get("era"), found["tags"], found.get("sources", {}))
        return found

    @staticmethod
    def merge(recs, name):
        recs = [r for r in recs if r and r["tags"]]
        if not recs:
            return None
        tags = {}
        for r in recs:
            for t, v in r["tags"].items():
                tags[t] = max(tags.get(t, 0), v)
        eras = [r["era"] for r in recs if r.get("era")]
        return {"kind": "artist", "name": name, "mbid": "", "era": min(eras) if eras else None, "tags": tags,
                "sources": {"tags": "MusicBrainz artists together"}}

    # ---------------- songs
    def song(self, artist, title):
        """What one song is like: tags on the recording itself, then its album, then (lighter) its artists.
        Finding the recording also settles which artist is meant: the right Scott Walker, not a namesake."""
        k = f"song:{norm(artist)}|{norm(title)}"
        if k in self.mem:
            return self.mem[k]
        if self.kb and (hit := self.kb.get(k)):
            self.mem[k] = hit
            return hit
        data = self.get("/recording/", query=f'recording:"{q(title)}" AND artist:"{q(artist)}"', limit=10)
        if data is None:                          # search is busy: the artist alone, from what's cached or known
            self.failed.append(f"{artist} — {title}")
            rec = self.artist(artist)
            return rec and dict(rec, kind="song", sources={"tags": "MusicBrainz artist (song search unavailable)"})
        nt, na = norm(title), norm(artist)
        def credit(r):
            return " ".join(norm(c.get("name") or (c.get("artist") or {}).get("name")) for c in r.get("artist-credit") or [])
        recs = [r for r in data.get("recordings") or [] if norm(r.get("title")) == nt
                and (na in credit(r) or credit(r) in na or any(norm((c.get("artist") or {}).get("name")) in na
                                                                for c in r.get("artist-credit") or []))]
        if not recs:
            rec = self.artist(artist)             # the song isn't in MusicBrainz: the artist alone
            self.mem[k] = rec and dict(rec, kind="song", sources={"tags": "MusicBrainz artist (song not found)"})
            return self.mem[k]
        recs.sort(key=lambda r: (year(r.get("first-release-date")) or 9999, -r.get("score", 0)))
        r0 = recs[0]
        tags, sources = {}, {}
        def add(found, scale, where):
            for t, v in found.items():
                if v * scale > tags.get(t, 0):
                    tags[t] = round(v * scale, 3)
                    sources[t] = where
        full = self.get(f"/recording/{r0['id']}", inc="tags+genres") or {}
        add(self._tags(full), 1.0, "the song (MusicBrainz)")
        groups = [rel.get("release-group") or {} for x in recs[:3] for rel in x.get("releases") or []]
        rg = next((g for g in groups if g.get("primary-type") in ("Album", "EP", "Single")
                   and not (g.get("secondary-types") or [])), None) or next((g for g in groups if g.get("id")), None)
        if rg and rg.get("id"):
            add(self._tags(self.get(f"/release-group/{rg['id']}", inc="tags+genres") or {}), .85,
                f"the album {rg.get('title', '')} (MusicBrainz)".replace("album  ", "album "))
        eras = []
        for c in r0.get("artist-credit") or []:
            a = c.get("artist") or {}
            if a.get("id"):
                ar = self.artist_by_id(a["id"], a.get("name", ""))
                if ar:
                    add(ar["tags"], .55, f"{ar['name']} (MusicBrainz artist)")
                    if ar.get("era"):
                        eras.append(ar["era"])
        era = year(r0.get("first-release-date")) or (min(eras) if eras else None)
        top = sorted(tags.items(), key=lambda x: -x[1])[:14]
        best = top[0][1] if top else 1
        tags = {t: round(v / best, 3) for t, v in top}
        rec = {"kind": "song", "name": f"{artist} — {title}", "mbid": r0["id"], "era": era, "tags": tags,
               "sources": {t: sources[t] for t in tags}}
        if self.kb and tags:
            self.kb.put(k, "song", rec["name"], r0["id"], era, tags, rec["sources"])
        self.mem[k] = rec if tags else None
        return self.mem[k]


# ---------------- learning threads from your evidence
def learn(evidence, mb, most=4, progress=None):
    """evidence: [{"artist", "label", "weight", "why"}], positive weight = you liked it.
    Each liked song is read for what it is like (song tags, then album, then artist), and songs that share
    tags are grouped into threads, strongest first:
    {"name", "tags": [(tag, weight)], "anchor", "anchor_why", "anchors", "era", "weight"}."""
    songs = {}
    for e in evidence:
        if e["weight"] <= 0 or not e["artist"]:
            continue
        s = songs.setdefault(e["label"], {"w": 0, "artist": e["artist"], "label": e["label"], "why": e["why"], "best": 0})
        s["w"] += e["weight"]
        if e["weight"] > s["best"]:
            s.update(best=e["weight"], why=e["why"])
    names = sorted(songs, key=lambda n: -songs[n]["w"])[:30]
    done = [0]

    def read(n):
        s = songs[n]
        title = n.split(" — ", 1)[1] if " — " in n else n
        try:
            f = mb.song(s["artist"], title)
        except Exception:
            f = None
        s["tags"], s["era"] = (f["tags"], f.get("era")) if f else ({}, None)
        done[0] += 1
        if progress:
            progress("Reading the songs you love", done[0], len(names))
    with ThreadPoolExecutor(4) as ex:             # several songs at once; each source keeps its own pace
        list(ex.map(read, names))
    left = [n for n in names if songs[n]["tags"]]
    total = sum(songs[n]["w"] for n in left) or 1
    threads = []
    while left and len(threads) < most:
        score = {}
        for n in left:
            for t, v in songs[n]["tags"].items():
                score[t] = score.get(t, 0) + songs[n]["w"] * v * weight_of(t)
        specific = {t: v for t, v in score.items() if t not in GENERIC}
        if not specific:                          # "rock, pop" alone is not a thread
            break
        t0 = max(specific, key=specific.get)
        anchors = [n for n in left if t0 in songs[n]["tags"]]
        need = 1 if len(anchors) == 1 else max(2, (len(anchors) + 1) // 2)
        share = {}
        for n in anchors:
            for t, v in songs[n]["tags"].items():
                share.setdefault(t, []).append(songs[n]["w"] * v * weight_of(t))
        tags = sorted(((t, sum(v)) for t, v in share.items() if len(v) >= need or t == t0), key=lambda x: -x[1])[:5]
        top = tags[0][1] if tags else 1
        tags = [(t, round(v / top, 2)) for t, v in tags]
        w = sum(songs[n]["w"] for n in anchors)
        if threads and w < .12 * total:
            break
        lead = max(anchors, key=lambda n: songs[n]["w"])
        eras = [songs[n]["era"] for n in anchors if songs[n]["era"]]
        same = next((th for th in threads if len({t for t, _ in th["tags"]} & {t for t, _ in tags}) >= 3), None)
        if same:
            same["anchors"] += anchors
            same["weight"] += w
        else:
            specific = [t for t, _ in tags if t not in GENERIC] or [t for t, _ in tags]
            threads.append({"name": ", ".join(specific[:2]), "tags": tags, "anchor": songs[lead]["label"],
                            "anchor_why": songs[lead]["why"], "anchors": anchors, "weight": w,
                            "era": (min(eras), max(eras)) if eras else None})
        left = [n for n in left if n not in anchors]
    threads.sort(key=lambda th: -th["weight"])
    return threads


def match(tags, thread):
    """How much of a thread an artist's tags keep, 0..1, and which of its tags they share."""
    if not tags:
        return 0.0, []
    have, total, shared = 0.0, 0.0, []
    for t, v in thread["tags"]:
        w = v * weight_of(t)
        total += w
        if t in tags:
            have += w
            shared.append(t)
    return (have / total if total else 0.0), shared


def likeness(tags, seed_tags):
    """How alike two artists' tags are, 0..1, weighted towards the seed's strongest specific tags."""
    if not tags or not seed_tags:
        return 0.0
    top = sorted(seed_tags.items(), key=lambda x: -x[1])[:8]
    total = sum(v * weight_of(t) for t, v in top) or 1
    return sum(v * weight_of(t) for t, v in top if t in tags) / total


def phrase(tags):
    tags = [t for t in tags if t not in GENERIC] or tags
    tags = tags[:2]
    if not tags:
        return ""
    s = tags[0] if len(tags) == 1 else f"{tags[0]} and {tags[1]}"
    return s[0].upper() + s[1:]


READING = 50                                # seconds for looking up what candidates are like, best-placed first


def apply(hood, threads, mb, progress=None):
    """Tag every candidate in an engine neighbourhood, give it its best thread, adjust its closeness by how
    alike it is to the seed, and mark which can stand at the far end. Changes hood in place."""
    A = hood["A"]
    seed_f = hood.get("seed_f") or mb.song(A["name"], hood["seed"].get("title", "")) or mb.artist(A["name"]) or {"tags": {}, "era": None}
    seed_tags = seed_f["tags"]
    names = []
    for c in sorted(hood["cands"], key=lambda c: (min(c["ring"], 2), c.get("pos", 0))):
        if c["artist"] not in names:
            names.append(c["artist"])
    done, read_, until = [0], {}, time.time() + READING

    def read(n):
        try:
            if time.time() < until:
                read_[n] = mb.artist(n)
            elif getattr(mb, "kb", None):             # out of time: what's known already, and the rest is learned later
                read_[n] = mb.kb.get("mix-artist:" + norm(n), fresh=False)
        except Exception:
            pass
        done[0] += 1
        if progress:
            progress("Reading the candidates", done[0], len(names))
    with ThreadPoolExecutor(4) as ex:
        list(ex.map(read, names))
    hood["unread"] = [n for n in names if not read_.get(n)]
    era0, genre0 = hood["era0"], hood["genre0"]
    for c in hood["cands"]:
        f = read_.get(c["artist"]) or {"tags": {}}
        tags = f["tags"]
        best, best_s, best_shared = None, 0.0, []
        c["lean"] = 0.0
        for th in threads:
            s, shared = match(tags, th)
            if th.get("lean"):                    # a feeling you typed: how much of it this artist carries
                c["lean"] = round(s, 2)
            # one broad tag in common isn't a thread: it takes two of the thread's specific tags
            # (or its only one), so "art pop" alone can't carry Radiohead onto Nancy & Lee's thread
            specific = [t for t, _ in th["tags"] if t not in GENERIC]
            if len([t for t in shared if t not in GENERIC]) < min(2, len(specific)):
                continue
            if s > best_s:
                best, best_s, best_shared = th, s, shared
        sim = likeness(tags, seed_tags) if c["ring"] else 1.0
        c["tags"] = sorted(tags, key=lambda t: -tags[t])[:6]
        c["thread"], c["tscore"], c["tshared"] = (best, round(best_s, 2), best_shared) if best_s >= MATCH else (None, 0.0, [])
        c["seed_shared"] = [t for t in sorted(seed_tags, key=lambda t: -seed_tags[t]) if t in tags][:3]
        if c["ring"] and tags and seed_tags:
            c["close"] = max(-.95, min(.95, .75 * c["close"] + .25 * (2 * sim - 1)))
        era, genre = c["facts"]["era"], c["facts"]["genre"]
        changes = (era and era0 and abs(era - era0) >= 15) or (genre and genre0 and genre != genre0) or (tags and sim < .3)
        c["far_ok"] = bool(c["thread"]) and bool(changes)
        # "listeners also play" is full of giants: only those strongly on a thread, and never their biggest hit
        if c.get("lb") and (not c["thread"] or c["tscore"] < .5 or c.get("nth", 0) == 0):
            c["drop"] = True
    hood["seed_tags"] = sorted(seed_tags, key=lambda t: -seed_tags[t])[:6]
    return hood


def why(c, src, era0, decade):
    """The reason line: the thread a pick keeps, and the song of yours that carries it."""
    th = c.get("thread")
    era = c.get("song_era")                      # only a song's own year: when an artist began says little
    when = f", from the {decade(era)}" if era and era0 and abs(era - era0) >= 15 else ""
    if c["ring"] == 0:
        return f"More {src}, past the obvious hits."
    if c.get("lineage"):                         # a link between artists says more than shared tags
        return c["lineage"][0].upper() + c["lineage"][1:] + when + "."
    if th:
        what = phrase(c["tshared"]) or th["name"]
        return f"{what}{when}: the thread in {th['anchor']}, {th['anchor_why']}."
    specific = [t for t in c.get("seed_shared") or [] if t not in GENERIC]
    if specific:                     # only a real likeness is worth a line; "rock and indie" says nothing
        return f"{phrase(specific)}{when}, like {src}."
    return ""
