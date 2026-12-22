"""The Curator's signal engine: grows a signal playlist from one seed song, with no AI and no accounts.

It is a distilled, mechanical version of how the first signals were written by hand:

1. Find the seed: the song, its artist, the artist's era (decade) and main genre.
2. Map its neighbourhood with Deezer's public catalogue (no key needed):
     ring 0  the seed's own artist          -> close: deeper cuts, not the famous hit
     ring 1  artists Deezer lists beside it  -> near: peers and contemporaries
     ring 2  artists beside those            -> far: two steps out, often another era
3. Give every candidate a closeness from +1 (beside the source) to -1 (furthest discovery):
     where it sits in the neighbourhood, then nudged by era (each decade apart moves it further out)
     and genre (a different genre moves it further out).
4. Weigh in the profile's taste: artists you loved or kept are preferred, artists you turned down
   or skipped early are avoided, and if far picks have been landing with you the playlist reaches
   further (more far slots), if they haven't it stays closer.
5. Fill a ladder of 12 slots from close to far, at most one song per artist (two for the seed's
   own artist), never a song already in the profile.
6. Write a one-line "why" for each pick from what put it there.
"""
import hashlib
import json
import re
import unicodedata
import threading
import time
import urllib.parse
import urllib.request

from net import urlopen
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

API = "https://api.deezer.com"
from net import UA  # noqa: E402  (one name, with a contact, for every site)
WEEK = 7 * 86400
COMPILATION = re.compile(r"\b(best of|greatest|hits|collection|essential|ultimate|anthology|gold|definitive|"
                         r"live|in concert|remaster|deluxe|anniversary|years|singles|complete|box|edition)\b", re.I)
VERSION_NOISE = re.compile(r"\s*[\(\[][^)\]]*(remaster|mono|stereo|version|edit|mix|live|demo|take|single|from|feat\.?)"
                           r"[^)\]]*[\)\]]|\s+-\s+(\d{4}\s+)?(remaster(ed)?|mono|stereo|live|single version|radio edit).*$", re.I)
LIVE = re.compile(r"\blive\b|\bin concert\b|\bunplugged\b", re.I)
SEASONAL = re.compile(r"christmas|xmas|jingle bell|santa|silent night|we three kings|rudolph|noel|winter wonderland|holiday|mistletoe|sleigh|yuletide|let it snow|frosty the|little drummer boy|"
                      r"o holy night|hark the herald|away in a manger|deck the halls|auld lang syne|chestnuts roasting|stille nacht", re.I)


# "artists" that are content farms or AI-made filler: generic mood names, and dozens of releases in a few years
FILLER = re.compile(r"\b(relaxing|relaxation|sleep(ing)? music|study music|lo-?fi beats|meditation|spa music|"
                    r"background music|baby lullab|white noise|chill(out)? (music|beats)|piano covers|"
                    r"music for|healing|binaural|focus music|ambient music)\b", re.I)


LETTERS = str.maketrans({"ø": "o", "ß": "ss", "æ": "ae", "œ": "oe", "ł": "l", "đ": "d", "ð": "d", "þ": "th", "ı": "i"})


def norm(s):
    """One spelling for comparing: "Beyoncé" is "beyonce", and names in other alphabets keep their letters."""
    s = unicodedata.normalize("NFKD", VERSION_NOISE.sub("", str(s or "")).lower().translate(LETTERS))
    return re.sub(r"[\W_]+", " ", "".join(c for c in s if not unicodedata.combining(c))).strip()


CHANNEL = re.compile(r"\s*[-–|]\s*(archive|topic|official|music|vevo|records?|channel)\s*$|\s*(vevo|official)\s*$", re.I)


def clean_artist(name):
    """A YouTube channel name back to the artist: "Vangelis - Archive" -> "Vangelis", "ArtistVEVO" -> "Artist"."""
    prev = None
    name = str(name or "").strip()
    while prev != name:
        prev, name = name, CHANNEL.sub("", name).strip()
    return name


def tidy(title):
    return VERSION_NOISE.sub("", str(title or "")).strip() or str(title or "")


class Deezer:
    """Deezer's public API, gently: cached on disk for a week, about 8 requests a second at most."""

    def __init__(self, cache_dir, fetch=None):
        self.cache = Path(cache_dir)
        self.cache.mkdir(parents=True, exist_ok=True)
        self.fetch = fetch or self._fetch
        self.last = 0.0
        self.lock = threading.Lock()
        self.calls = 0

    def _fetch(self, url):
        req = urllib.request.Request(url, headers={"User-Agent": UA})
        with urlopen(req, timeout=15) as r:
            return json.loads(r.read().decode("utf-8"))

    def get(self, path, **q):
        url = API + path + ("?" + urllib.parse.urlencode(q) if q else "")
        key = self.cache / (hashlib.sha1(url.encode()).hexdigest()[:20] + ".json")
        try:
            if key.is_file() and time.time() - key.stat().st_mtime < WEEK:
                return json.loads(key.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            pass
        for attempt in range(4):
            with self.lock:
                wait = self.last + .13 - time.time()
                if wait > 0:
                    time.sleep(wait)
                self.last = time.time()
            self.calls += 1
            try:
                data = self.fetch(url)
            except Exception:
                if attempt == 3:
                    raise
                time.sleep(1 + attempt * 2)
                continue
            if isinstance(data, dict) and data.get("error"):
                if (data["error"] or {}).get("code") == 4:      # over the quota: wait it out
                    time.sleep(5)
                    continue
                return {"data": []}
            try:
                key.write_text(json.dumps(data), encoding="utf-8")
            except OSError:
                pass
            return data
        return {"data": []}

    def data(self, path, **q):
        return (self.get(path, **q) or {}).get("data") or []


class Engine:
    def __init__(self, deezer, progress=None, era_lookup=None, prefetch=None):
        self.dz = deezer
        self.era_lookup = era_lookup          # artist name -> year their music began (from Wikipedia), if research is on
        self.prefetch = prefetch or (lambda names: None)   # read many artists at once, before asking one by one
        self.progress = progress or (lambda stage, done, total: None)
        self._artist = {}
        self._genres = None
        self.related = None                   # more neighbours from elsewhere (ListenBrainz), beside Deezer's
        self.weights = None                   # self-tuning (tuning.py): how much each reason counts; None = defaults
        self.sound = None                     # hood -> how many candidates were listened to (sound.py), if set up

    # ---------------- facts about artists
    def genre_name(self, gid):
        if self._genres is None:
            self._genres = {g["id"]: g["name"] for g in self.dz.data("/genre")}
        return self._genres.get(gid, "")

    def artist_facts(self, aid, name=None):
        """Era (the decade it began) and main genre, from the artist's own albums, skipping
        compilations, live albums and reissues, whose dates say nothing about when the music was made."""
        if aid in self._artist:
            return self._artist[aid]
        albums = self.dz.data(f"/artist/{aid}/albums", limit=100)
        years, genres = [], {}
        for a in albums:
            y = (a.get("release_date") or "")[:4]
            if y.isdigit() and a.get("record_type") in ("album", "ep", "single") and not COMPILATION.search(a.get("title", "")):
                years.append(int(y))
            gid = a.get("genre_id")
            if gid and gid > 0:
                genres[gid] = genres.get(gid, 0) + 1
        years = sorted(y for y in years if 1900 <= y <= time.localtime().tm_year)
        first, releases = (years[0] if years else None), len(albums)
        # the earliest release: catalogues are full of later reissues, which only ever add later dates.
        # Skip a lone early date that sits far before everything else (a mis-dated upload).
        while len(years) > 2 and years[1] - years[0] > 15:
            years.pop(0)
        era = years[0] if years else None
        if self.era_lookup and name:
            try:
                better = self.era_lookup(name)
            except Exception:
                better = None
            if better:
                era = better
        genre = max(genres, key=genres.get) if genres else None
        self._artist[aid] = {"era": era, "genre": genre, "first": first, "releases": releases,
                             "filler": bool(FILLER.search(name or "")) or (releases >= 60 and bool(first) and first >= 2018)}
        return self._artist[aid]

    def ahead(self, artists, n):
        """Read several artists' albums and songs side by side (they're kept, so reading them again one by one is instant)."""
        if len(artists) < 3 or not hasattr(self.dz, "cache"):
            return
        def one(job):
            try:
                self.dz.data(job[0], limit=job[1])
            except Exception:
                pass                                      # the real reading will say what's wrong
        jobs = [j for a in artists for j in ((f"/artist/{a}/albums", 100), (f"/artist/{a}/top", n * 2))]
        with ThreadPoolExecutor(6) as ex:
            list(ex.map(one, jobs))

    def top(self, aid, n=10):
        seen, out = set(), []
        for t in self.dz.data(f"/artist/{aid}/top", limit=n * 2):
            if LIVE.search(t.get("title", "")) or LIVE.search((t.get("album") or {}).get("title", "")):
                continue
            if "/" in t.get("title", "") or len(t.get("title", "")) > 70:      # medleys and other oddities
                continue
            if SEASONAL.search(t.get("title", "")) or SEASONAL.search((t.get("album") or {}).get("title", "")):
                continue
            k = norm(t.get("title"))
            if k and k not in seen:
                seen.add(k)
                out.append(t)
        return out[:n]

    # ---------------- the seed
    def find_seed(self, artist, title):
        artist = clean_artist(artist)
        q = f"{artist} {tidy(title)}".strip()
        hits = self.dz.data("/search", q=q, limit=10)
        if artist:                    # strict search too, so a same-named song by someone else can't win
            hits = self.dz.data("/search", q=f'artist:"{artist}" track:"{tidy(title)}"', limit=10) + hits
        if not hits and artist:
            hits = self.dz.data("/search", q=tidy(title), limit=10)
        if not hits:
            return None
        na, nt = norm(artist), norm(title)
        def fit(h):
            s = 0
            ha, ht = norm(h["artist"]["name"]), norm(h.get("title"))
            s += 3 if ha == na else 1 if na and (na in ha or ha in na) else 0
            s += 3 if ht == nt else 1 if nt and (nt in ht or ht in nt) else 0
            return s + min(1, (h.get("rank") or 0) / 800000)
        best = max(hits, key=fit)
        if na and fit(best) < 3:          # nothing by that artist: better to say so than grow from a stranger
            return None
        return best

    # ---------------- growing a signal
    def grow(self, artist, title, taste=None, exclude=(), size=12):
        hood = self.neighbourhood(artist, title)
        return self.choose(hood, taste, exclude, size)

    def neighbourhood(self, artist, title, share=1):
        """The seed and every candidate around it, each with a closeness from +1 to -1.
        share: how many songs the playlist comes from; the more there are, the fewer neighbours each needs to bring."""
        near, far = {1: (30, 14), 2: (14, 8), 3: (10, 6)}.get(share, (8, 5))
        steps = [0, 0]
        def tick(stage, add=1, total=None):
            steps[0] += add
            if total:
                steps[1] = total
            self.progress(stage, steps[0], max(steps[0], steps[1]))

        tick("Finding the song", 0, 60)
        seed = self.find_seed(artist, title)
        if not seed:
            raise ValueError(f"Couldn't find “{artist} — {title}” in the music catalogue. Try spelling it as Artist — Title.")
        A = seed["artist"]
        facts0 = self.artist_facts(A["id"], A["name"]); tick("Reading the source")
        era0, genre0 = facts0["era"], facts0["genre"]
        cands = []          # {artist, aid, title, rank, ring, pos, support, via, facts}
        tracks0 = self.top(A["id"], 14); tick("Reading the source")
        known = [t for t in tracks0 if norm(t["title"]) != norm(seed["title"])]
        # ring 0: the seed's artist, past the most famous song or two
        for pos, t in enumerate(known):
            cands.append({"artist": A["name"], "aid": A["id"], "title": tidy(t["title"]), "rank": t.get("rank", 0), "preview": t.get("preview") or "", "dzid": t.get("id"),
                          "ring": 0, "pos": pos, "support": 1, "via": "", "facts": facts0})
        ring1 = self.dz.data(f"/artist/{A['id']}/related", limit=20); tick("Finding its neighbours")
        if self.related:                      # who listeners also play, found on Deezer so its songs can be read
            have = {norm(a["name"]) for a in ring1} | {norm(A["name"])}
            try:
                extra = self.related(A["name"])
            except Exception:
                extra = []
            for name in extra:
                if norm(name) in have:
                    continue
                h = next((x for x in self.dz.data("/search/artist", q=name, limit=3) if norm(x.get("name")) == norm(name)), None)
                if h:
                    ring1.append({"id": h["id"], "name": h["name"], "lb": True})
                    have.add(norm(name))
        ring1 = ring1[:near]
        tick("Finding its neighbours", 0, 4 + len(ring1) * 2 + 7 + 14 * 2)
        ids1 = {a["id"] for a in ring1} | {A["id"]}
        try:                                        # facts for every neighbour in a few requests; optional
            self.prefetch([A["name"]] + [a["name"] for a in ring1])
        except Exception:
            pass
        self.ahead([a["id"] for a in ring1[:len(ring1) // 2]], 3); tick("Reading the neighbours", 0)
        for i, a in enumerate(ring1):
            if i == len(ring1) // 2:
                self.ahead([a["id"] for a in ring1[i:]], 3)
            f = self.artist_facts(a["id"], a["name"]); tick("Reading the neighbours")
            for j, t in enumerate(self.top(a["id"], 3)):
                cands.append({"artist": a["name"], "aid": a["id"], "title": tidy(t["title"]), "rank": t.get("rank", 0), "preview": t.get("preview") or "", "dzid": t.get("id"),
                              "ring": 1, "pos": i, "support": 1, "via": A["name"], "facts": f, "nth": j, "lb": a.get("lb")})
            tick("Reading the neighbours")
        # ring 2: neighbours of a spread of the neighbours
        support, via, place = {}, {}, {}
        for a in ring1[::3][:7]:
            for pos, b in enumerate(self.dz.data(f"/artist/{a['id']}/related", limit=20)):
                if b["id"] in ids1:
                    continue
                support[b["id"]] = support.get(b["id"], 0) + 1
                via.setdefault(b["id"], (a["name"], b["name"]))
                place[b["id"]] = min(place.get(b["id"], 99), pos)
            tick("Going further out")
        # the most connected first, then taking turns between the neighbours they came through
        ring2 = sorted(support, key=lambda k: (-support[k], place[k]))[:far]
        try:
            self.prefetch([via[k][1] for k in ring2])
        except Exception:
            pass
        self.ahead(ring2, 2)
        for k in ring2:
            f = self.artist_facts(k, via[k][1]); tick("Going further out")
            for j, t in enumerate(self.top(k, 2)):
                cands.append({"artist": via[k][1], "aid": k, "title": tidy(t["title"]), "rank": t.get("rank", 0), "preview": t.get("preview") or "", "dzid": t.get("id"),
                              "ring": 2, "pos": ring2.index(k), "support": support[k], "via": via[k][0], "facts": f, "nth": j})
            tick("Going further out")

        # closeness, from +1 (beside the source) to -1 (furthest discovery)
        for c in cands:
            if c["ring"] == 0:
                base = .92 - .03 * min(c["pos"], 6)
            elif c["ring"] == 1:
                base = .68 - .38 * (c["pos"] / max(1, len(ring1) - 1)) - .04 * c.get("nth", 0)
            else:
                base = -.05 + .08 * (min(c["support"], 3) - 1) - .03 * c.get("nth", 0)
            era, genre = c["facts"]["era"], c["facts"]["genre"]
            gap = abs(era - era0) / 10 if era and era0 else 0
            c["gap"] = gap
            close = base - min(.55, .14 * gap) - (0 if not genre or not genre0 or genre == genre0 else .1)
            c["close"] = max(-.95, min(.95, close))
        return {"seed": seed, "A": A, "era0": era0, "genre0": genre0, "cands": cands, "ring1": ring1}

    def choose(self, hood, taste=None, exclude=(), size=12, prefer=None, weights=None):
        """Fill the close-to-far ladder. prefer: candidate keys to favour (picks made by the AI curator)."""
        taste = taste or {}
        W = {"thread": .15, "sound": .2, "lean": .45, "liked": .12, "hit": .08}
        W.update(weights if weights is not None else (self.weights or {}))
        seed, A, era0, genre0, cands, ring1 = (hood[k] for k in ("seed", "A", "era0", "genre0", "cands", "ring1"))
        prefer = prefer or {}
        # the profile's taste
        likes = {norm(a) for a in taste.get("liked_artists", [])}
        dislikes = {norm(a) for a in taste.get("disliked_artists", [])}
        reach = max(.6, min(1.5, taste.get("reach", 1.0)))
        excl = {norm(x) for x in exclude}
        had = {}                                  # title -> artists, so "Lee Hazlewood — Some Velvet Morning" counts as
        for x in exclude:                         # already had when the profile has "Nancy Sinatra & Lee Hazlewood — …"
            a_, _, t_ = str(x).partition(" — ")
            if t_:
                had.setdefault(norm(t_), []).append(norm(a_))
        def already(c):
            return any(norm(c["artist"]) in a_ or a_ in norm(c["artist"]) for a_ in had.get(norm(c["title"]), []))
        seed_key = norm(f"{A['name']} {seed['title']}")
        pool = []
        for c in cands:
            key = norm(f"{c['artist']} {c['title']}")
            if c["facts"].get("filler") or c.get("filler"):
                hood["filler"] = hood.get("filler", set()) | {c["artist"]}
                continue
            if key in excl or key == seed_key or norm(c["artist"]) in dislikes or already(c) or c.get("drop"):
                continue
            c["key"] = key
            c["liked"] = norm(c["artist"]) in likes
            c["bonus"] = (W["liked"] if c["liked"] else 0) + prefer.get(key, 0)
            pool.append(c)

        # the ladder: close to far; more far slots when far picks have been landing
        n_far = max(3, min(7, round(4 * reach)))
        n_close = size - n_far
        targets = [.9 - (.9 - .1) * i / max(1, n_close - 1) for i in range(n_close)] + \
                  [-.15 - (.85 - .15) * i / max(1, n_far - 1) for i in range(n_far)]
        chosen, per_artist, used = [], {}, set()
        mixed, turns = hood.get("mixed"), {}
        for tgt in targets:
            best, best_cost = None, 9
            for c in pool:
                if c["key"] in used:
                    continue
                limit = 2 if c["aid"] == A["id"] and not mixed else 1
                if per_artist.get(c["aid"], 0) >= limit:
                    continue
                cost = abs(c["close"] - tgt) - c["bonus"] - W["thread"] * c.get("tscore", 0) - W["lean"] * c.get("lean", 0) \
                    - W["sound"] * c.get("sound", 0)
                if tgt < -.1 and c.get("far_ok") is False:
                    cost += .35                        # the far end keeps one of your threads while changing era or genre
                if c["ring"] == 0 and c["pos"] == 0:
                    cost += W["hit"]                   # past the most famous song
                elif c["ring"] in (1, 2) and c.get("nth", 0) == 0:
                    cost += W["hit"] / 2                        # a neighbour's second or third best-known, over their biggest hit
                if mixed:
                    cost += .15 * turns.get(c.get("hood"), 0)      # every song in the mix gets its turn
                if cost < best_cost:
                    best, best_cost = c, cost
            if best:
                turns[best.get("hood")] = turns.get(best.get("hood"), 0) + 1
                used.add(best["key"]); per_artist[best["aid"]] = per_artist.get(best["aid"], 0) + 1
                chosen.append(best)
        chosen.sort(key=lambda c: -c["close"])
        decade = lambda y: f"{y // 10 * 10}s" if y else ""
        gname = self.genre_name
        threaded = "seed_tags" in hood
        if threaded:
            import threads as _threads
        for c in chosen:
            own = like = c.get("src") or A["name"]              # of several songs, the one it came in beside
            if mixed and c["ring"] and hood.get("tags_by"):
                like = max(hood["tags_by"], key=lambda a: sum(hood["tags_by"][a].get(t, 0) for t in c.get("seed_shared") or []))
            c["why"] = (threaded and _threads.why(c, like, era0, decade)) or self.why(c, own, era0, genre0, decade, gname)
            c["score"] = round(c["close"] * 20) / 20
        carrier_bits = [b for b in (decade(era0), gname(genre0)) if b]
        carrier = (f"{A['name']}'s world" + (f": {' '.join(carrier_bits)}" if carrier_bits else "")
                   + (f", then out through {', '.join(a['name'] for a in ring1[:3])} and beyond" if ring1 else ""))
        if threaded and hood.get("threads"):
            kept = []
            for c in chosen:
                if c.get("thread") and c["thread"]["name"] not in kept:
                    kept.append(c["thread"]["name"])
            carrier = (f"{', '.join(hood['seed_tags'][:2]) or A['name']}"
                       + (f", following your threads: {'; '.join(kept[:3])}" if kept else ""))
        return {"seed": {"artist": A["name"], "title": tidy(seed["title"]), "era": era0, "genre": gname(genre0)},
                "carrier": carrier, "tracks": chosen, "calls": self.dz.calls,
                "reach": reach, "far_slots": n_far}

    def add_artist(self, hood, name, ring, close, via, lineage="", n=2):
        """Bring in an artist that isn't one of Deezer's neighbours (lineage, or a bridge): their lesser-known songs."""
        have = {norm(c["artist"]) for c in hood["cands"]}
        if norm(name) in have:
            for c in hood["cands"]:                    # already a neighbour: just note the lineage
                if norm(c["artist"]) == norm(name) and lineage and not c.get("lineage"):
                    c["lineage"] = lineage
            return 0
        h = next((x for x in self.dz.data("/search/artist", q=name, limit=3) if norm(x.get("name")) == norm(name)), None)
        if not h:
            return 0
        f = self.artist_facts(h["id"], h["name"])
        era0, genre0 = hood["era0"], hood["genre0"]
        added = 0
        for j, t in enumerate(self.top(h["id"], n + 1)[1:] or self.top(h["id"], n)):     # past their biggest hit
            gap = abs(f["era"] - era0) / 10 if f["era"] and era0 else 0
            c = {"artist": h["name"], "aid": h["id"], "title": tidy(t["title"]), "rank": t.get("rank", 0), "preview": t.get("preview") or "", "dzid": t.get("id"), "ring": ring,
                 "pos": j, "support": 1, "via": via, "facts": f, "nth": j + 1, "lineage": lineage, "gap": gap}
            c["close"] = max(-.95, min(.95, close - min(.4, .1 * gap) - (0 if not f["genre"] or not genre0 or f["genre"] == genre0 else .08) - .05 * j))
            hood["cands"].append(c); added += 1
            if added >= n:
                break
        return added

    def lineage_and_bridges(self, hood, mb, taste, threads, limit=8):
        """Step 2 of hand-curation: who the seed's artist descends from or worked with (MusicBrainz, Wikidata,
        Discogs credits), and bridges: artists you love who share the seed's sound, and their own lineage."""
        A = hood["A"]
        notes = []
        if not hasattr(mb, "lineage"):
            return notes
        try:
            kin = mb.lineage(A["name"])[:limit]
        except Exception:
            kin = []
        n = 0
        for i, (other, rel) in enumerate(kin):
            self.progress("Following the lineage", i + 1, len(kin))
            n += self.add_artist(hood, other, 1, .35 - .5 * i / max(1, len(kin)), A["name"], f"{A['name']} {rel} {other}")
        if n:
            notes.append(f"Lineage: followed {A['name']}'s links to " + ", ".join(o for o, _ in kin[:5]) + ".")
        # bridges: loved artists whose tags share the seed's
        seed_tags = set(hood.get("seed_tags") or [])
        if seed_tags and taste:
            bridges = []
            for name in (taste.get("liked_artists") or [])[:20]:
                if norm(name) == norm(A["name"]):
                    continue
                f = mb.artist(name) or {}
                shared = [t for t in (f.get("tags") or {}) if t in seed_tags]
                if len(shared) >= 2:
                    bridges.append((name, shared))
            for name, shared in bridges[:2]:
                self.add_artist(hood, name, 1, .1, A["name"], f"a bridge through {name}, whom you love ({', '.join(shared[:2])})", n=1)
                try:
                    for other, rel in mb.lineage(name)[:3]:
                        self.add_artist(hood, other, 2, -.25, name, f"{name} {rel} {other}", n=1)
                except Exception:
                    pass
            if bridges:
                notes.append("Bridges through artists you love who share its sound: " + ", ".join(b for b, _ in bridges[:2]) + ".")
        return notes

    def merge_hoods(self, hoods, mixed=False):
        """Several seeds: one neighbourhood, where songs near more than one seed come closer.
        mixed: no seed leads, so the era is the middle one and the picks take turns between the seeds."""
        first = hoods[0]
        for i, h in enumerate(hoods):
            for c in h["cands"]:
                c["hood"], c["src"] = i, h["A"]["name"]
        seen = {}
        for h in hoods:
            for c in h["cands"]:
                k = norm(f"{c['artist']} {c['title']}")
                if k in seen:
                    seen[k]["close"] = min(.95, max(seen[k]["close"], c["close"]) + .12)
                    seen[k]["support"] = seen[k].get("support", 1) + 1
                else:
                    seen[k] = c
        merged = dict(first, cands=list(seen.values()), ring1=[a for h in hoods for a in h["ring1"]][:30])
        if mixed:
            eras = sorted(h["era0"] for h in hoods if h["era0"])
            genres = [h["genre0"] for h in hoods if h["genre0"]]
            merged.update(mixed=True, era0=eras[len(eras) // 2] if eras else None,
                          genre0=max(genres, key=genres.count) if len(genres) > len(set(genres)) else None,
                          ring1=[a for rank in zip(*(h["ring1"][:10] for h in hoods if h["ring1"])) for a in rank])
        merged["extra_seeds"] = [norm(f"{h['A']['name']} {h['seed']['title']}") for h in hoods[1:]]
        return merged

    def grow_threads(self, artist, title, threads, mb, taste=None, exclude=(), size=12, more=(), mixed=""):
        """The engine with threads: the same neighbourhood, then every candidate read against your threads.
        more: other seed songs ("Artist — Title"), for a signal grown from several songs.
        mixed: what the songs stand for together, when none of them leads (a quiz's answers, say)."""
        import threads as _threads
        self.related = getattr(mb, "similar", None)
        try:
            hoods = []
            try:
                hoods.append(self.neighbourhood(artist, title, 1 + len(list(more)[:3])))
            except ValueError:
                if not (mixed and more):          # in a mix, one song the catalogue doesn't have can be done without
                    raise
            for lab in list(more)[:3]:
                a2, _, t2 = lab.partition(" — ")
                try:
                    hoods.append(self.neighbourhood(a2, t2 or a2, 1 + len(list(more)[:3])))
                except Exception:
                    pass
            if not hoods:
                raise ValueError("Couldn't find those songs in the music catalogue. Try others.")
            hood = hoods[0]
            if len(hoods) > 1:
                hood = self.merge_hoods(hoods, bool(mixed))
                exclude = list(exclude) + [f"{h['A']['name']} — {h['seed']['title']}" for h in hoods]
        finally:
            self.related = None
        seed_rec = mb.song(hood["A"]["name"], hood["seed"].get("title", "")) or mb.artist(hood["A"]["name"]) or {}
        if hood.get("mixed"):                         # what the seeds are like together: a tag two of them share counts for more
            tags, by = {}, {}
            for h in hoods:
                rec = mb.song(h["A"]["name"], h["seed"].get("title", "")) or mb.artist(h["A"]["name"]) or {}
                by[h["A"]["name"]] = rec.get("tags") or {}
                for t, v in by[h["A"]["name"]].items():
                    tags[t] = tags.get(t, 0) + v
            top = max(tags.values(), default=1)
            seed_rec = {"tags": {t: round(v / top, 3) for t, v in sorted(tags.items(), key=lambda x: -x[1])[:14]}, "era": hood["era0"]}
            hood["seed_f"], hood["tags_by"] = seed_rec, by
        hood["seed_tags"] = sorted(seed_rec.get("tags") or {}, key=lambda t: -(seed_rec.get("tags") or {})[t])[:6]
        lin_notes = [] if hood.get("mixed") else self.lineage_and_bridges(hood, mb, taste or {}, threads)       # a lineage belongs to one song
        _threads.apply(hood, threads, mb, progress=lambda st, d, t: self.progress(st, d, t))
        hood["threads"] = threads
        heard = 0
        if self.sound:                                # step 3: listen to the candidates' previews
            # the likeliest first, taken from all along the ladder: there may not be time for every one
            likely = self.choose(hood, taste, exclude, 24)["tracks"]
            for i, c in enumerate(likely[::3] + likely[1::3] + likely[2::3]):
                c["likely"] = i
            try:
                heard = self.sound(hood)
            except Exception as ex:
                print("Listening to candidates:", ex)
        res = self.choose(hood, taste, exclude, size)
        res["unread"] = hood.get("unread") or []
        far = [t for t in res["tracks"] if t["close"] < -.1]
        if heard:
            lin_notes.append(f"Listened to {heard} of the candidates' previews and leaned towards the ones that sound "
                             f"like {'how you feel' if hood.get('lean_words') and hood.get('words') else 'the songs you love'}"
                             f"{' (and your own words for them)' if hood.get('words') and not hood.get('lean_words') else ''}.")
            # what listening changed: the same choice with sound left out
            w0 = dict(self.weights or {}, sound=0)
            alt = self.choose(hood, taste, exclude, size, weights=w0)
            lab = lambda c: f"{c['artist']} — {c['title']}"
            mine, theirs = {lab(c) for c in res["tracks"]}, {lab(c) for c in alt["tracks"]}
            came, went = [x for x in mine if x not in theirs], [x for x in theirs if x not in mine]
            res["sound_effect"] = {"heard": heard, "in": came, "out": went}
            if came:
                lin_notes.append(f"Listening changed {len(came)} of the {len(res['tracks'])} picks: it brought in "
                                 + ", ".join(came[:3]) + (" and more" if len(came) > 3 else "")
                                 + " in place of " + ", ".join(went[:3]) + (" and more" if len(went) > 3 else "") + ".")
            else:
                lin_notes.append("Listening agreed with the other reasons: the picks would have been the same without it.")
            for c in res["tracks"]:
                if (c.get("sound") or 0) >= .5 and "sound" not in c["why"].lower():
                    c["why"] = c["why"].rstrip() + (" Sounds like how you feel." if hood.get("lean_words") and (c.get("sound_words") or 0) >= .5
                                                    else " Sounds close to the songs you love.")
        elif hood.get("unheard"):
            lin_notes.append(f"Couldn't listen to the candidates' previews this time ({hood['unheard'][:100]}), so how they sound didn't count.")
            res["sound_effect"] = {"heard": 0, "failed": hood["unheard"][:160], "in": [], "out": []}
        res["took"] = lin_notes + ([f"Left out {len(hood['filler'])} likely AI-made or filler artists ("
                                    + ", ".join(sorted(hood["filler"])[:3]) + ")."] if hood.get("filler") else []) + [
            "Your threads: " + "; ".join(f"{th['name']} (from {th['anchor']})" for th in threads[:4]) + "." if threads else
            "No threads yet: heart or thumbs-up a few songs and the engine will follow what they share.",
            f"Far picks keep one of your threads but change era or genre: {sum(1 for t in far if t.get('far_ok'))} of {len(far)} do.",
        ]
        if hasattr(mb, "summary") and mb.summary():
            res["took"].append("Read from: " + mb.summary() + ".")
        return res

    @staticmethod
    def why(c, src, era0, genre0, decade, gname):
        era, genre = c["facts"]["era"], c["facts"]["genre"]
        same_era = era and era0 and abs(era - era0) < 10
        g = gname(genre) if genre else ""
        if c["ring"] == 0:
            return f"More {src}, past the obvious hits."
        if c["ring"] == 1 and c.get("lb"):
            return f"People who play {src} also play them (ListenBrainz)."
        if c["ring"] == 1:
            near = c["pos"] < 6
            lead = f"Sits right beside {src}" if near else f"A step out from {src}"
            if same_era:
                return f"{lead}: the same {decade(era)}" + (f" {g.lower()}." if g and genre == genre0 else ", another corner of it.")
            if era:
                return f"{lead}, carried into the {decade(era)}."
            return f"{lead}."
        tail = f"via {c['via']}"
        if era and era0 and abs(era - era0) >= 20:
            return f"Two steps out, {tail}: the same thread, {decade(era)}" + (f" {g.lower()}." if g else ".")
        if genre and genre0 and genre != genre0 and g:
            return f"Two steps out, {tail}, crossing into {g.lower()}."
        return f"Two steps out, {tail}" + (f": still the {decade(era)}." if same_era else ".")


def note_text(title, number, seed_label, seed_id, carrier, parent, took, tracks, created, search_url, mix=()):
    """A signal note in the same format as the hand-written ones. mix: the songs it came from together, when none leads."""
    rows = []
    for i, t in enumerate(tracks, 1):
        label = f"{t['artist']} — {t['title']}"
        rows.append(f"| {i} | [{label}]({search_url(label)}) | {t['score']:.2f} |  |  | {t['why']} |")
    clean = lambda x: str(x).replace('"', "'").replace("|", "/")
    mix_line = f'mix: "{" | ".join(clean(m) for m in mix)}"\n' if mix else ""
    src_link = f"https://www.youtube.com/watch?v={seed_id}" if seed_id else search_url(seed_label)
    took_md = "\n".join(f"- {x}" for x in took) or "- This is the first signal: everything is generated from this one song."
    parent_line = f'from: "[[{parent}]]"\n' if parent else ""
    return f'''---
type: signal
uid: {__import__("secrets").token_hex(6)}
title: {title}
signal: {number}
created: {created}
source: "{seed_label}"
source_id: {seed_id or ""}
{mix_line}carrier: {carrier}
validated: ""
{parent_line}grown_by: curator engine
tags:
  - music
  - signal
---

# {title}

Signal {number:03d}, generated by the Curator from {"a mix: " if mix else ""}{seed_label}.

**Source:** {", ".join(f"[{m}]({search_url(m)})" for m in mix) if mix else f"[{seed_label}]({src_link})"}

**Your notes on the source:**

## What the curator took from your listening

{took_md}

## Signal

Scores run from 1 (closest to the source) to −1 (furthest discovery). *Curator* is its guess; *You* is where you moved it. Songs are listed by name; the Curator finds each on YouTube and downloads it.

| # | Track | Curator | You | Feel | Why |
|---|---|---|---|---|---|
{chr(10).join(rows)}
'''
