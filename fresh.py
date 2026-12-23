"""New releases near your taste: who is making music now that sounds like what you keep, and what they just put out.

It starts from songs you love (or the filters, or covers you tapped) and walks Deezer's map two steps out. Two other
places add names the map misses: MusicBrainz (new records and new bands filed under your styles) and ListenBrainz
(what came out lately). Whoever is found, Deezer's own list of their records decides: something new in the last year,
that isn't a reissue, by someone who is still making music. Catalogues date reissues as if they were new, and most of an
old artist's list is made of them, so a list like that is taken as a sign rather than any one title.
"""
import datetime
import json
import math
import random
import re
import time
import urllib.request
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import store
from engine import COMPILATION, FILLER, LIVE, SEASONAL, norm, tidy
from net import UA, urlopen
from threads import GENERIC, tag_name

KINDS = {"album": "Album", "ep": "EP", "single": "Single"}
YOUNG = 6                      # a band whose first record is this many years old at most is a new one
QUIET = 8                      # with less than two records in this many years, a "new" one is usually from the archive


# titles that say it's an old recording coming round again. Catalogues are full of them, dated this year
AGAIN = re.compile(r"soundtrack|bandes? originale|colonna sonora|motion picture|original (series|score|theatrical)|\bo\.?s\.?t\b|musique de film|"
                   r"\bmono\b|re-?master|re-?record|re-?issue|classic albums|\blegends\b|oldies|\bclassics\b|\bvol(ume)?\.? ?\d|\bsessions\b|\btour\b|karaoke|"
                   r"lullaby (renditions|versions)|\bremix(es|ed)?\b|\bb/w\b|\barchives?\b|\bdemos?\b|rarities|b-sides|outtakes|expanded|bonus|\bredux\b|songbook|\bstandards\b|"
                   r"\brecordings\b|\bbbc\b|\bthe best\b|\b(1[89]\d\d|200\d)s?\b|\b\d\d\d\d ?[-–/] ?\d\d", re.I)
CLASSICAL, FILMS = 98, 173     # Deezer's genres: composers and scores, always being recorded and issued again
LEGACY = 35                    # who began longer ago than this is only here when it's known to be a new record


def reissue(title):
    return bool(COMPILATION.search(title) or LIVE.search(title) or SEASONAL.search(title) or AGAIN.search(title))


def new_record(albums, today=None, months=12, own=False, title=""):
    """The newest thing someone put out in the last months, from Deezer's list of their records, or None: someone who is
    making music now, not an old catalogue coming round again. own: an artist of yours, so only the record itself has to
    be new. title: a record known to be new (ListenBrainz or MusicBrainz saw it first come out), so an older artist counts too.
    {"id", "title", "date", "kind", "cover", "first", "young"}"""
    today = today or datetime.date.today()
    since = (today - datetime.timedelta(days=round(months * 30.44))).isoformat()
    until, rows = today.isoformat(), []
    for a in albums:
        d = a.get("release_date") or ""
        if len(d) == 10 and "1900" < d <= until and a.get("record_type") in KINDS and a.get("id"):
            rows.append((d, a))
    if not rows:
        return None
    before = {norm(tidy(a["title"])) for d, a in rows if d < since}
    late = [(d, a) for d, a in rows if d >= since and not reissue(a["title"]) and norm(tidy(a["title"])) not in before and a.get("genre_id") not in (CLASSICAL, FILMS)]
    if not late or len(late) > 9:                            # more than nine in a year is a catalogue, not a band
        return None
    sure = [x for x in late if title and norm(tidy(x[1]["title"])) == norm(tidy(title))]
    years = sorted(int(d[:4]) for d, a in rows if not reissue(a["title"]) and d != "1970-01-01")      # that one means "not known"
    while len(years) > 2 and years[1] - years[0] > 15:       # one early date far before the rest is a mistake
        years.pop(0)
    first = years[0] if years else today.year
    young = first >= today.year - YOUNG
    if not own and not sure:
        old = sum(reissue(a["title"]) for _, a in rows)
        genres = [a.get("genre_id") for _, a in rows]
        if first < today.year - LEGACY or len(rows) >= 8 and old > .34 * len(rows) \
                or sum(g in (CLASSICAL, FILMS) for g in genres) > len(rows) / 2 or len(rows) >= 40 and all(a["record_type"] == "album" for _, a in rows):
            return None
        lately = {norm(tidy(a["title"])) for d, a in rows if d < since and int(d[:4]) >= today.year - QUIET and not reissue(a["title"])}
        if not young and len(lately) < 2:                    # nothing much between then and now: from the archive
            return None
    if len(rows) >= 60 and first >= 2018:
        return None
    rank = {"album": 3, "ep": 2, "single": 1}
    d, a = max(sure or late, key=lambda x: (rank[x[1]["record_type"]], x[0]))
    return {"id": a["id"], "title": a["title"], "date": d, "kind": KINDS[a["record_type"]], "first": first, "young": young,
            "cover": a.get("cover_big") or a.get("cover_medium") or "", "newest": max(x[0] for x in late)}


def when(d):
    return datetime.date.fromisoformat(d).strftime("%b %Y")


class Fresh:
    def __init__(self, wall, mb=None, cache=None, fetch=None, era_of=None):
        self.wall, self.dz, self.mb = wall, wall.dz, mb
        self.cache = Path(cache) if cache else None
        self.fetch = fetch or self._fetch
        self.era_of = era_of or (lambda name: None)          # when someone began, if it's known already

    def _fetch(self, url):
        with urlopen(urllib.request.Request(url, headers={"User-Agent": UA}), timeout=90) as r:
            return json.loads(r.read(60_000_000).decode("utf-8"))

    def lately(self, wait=True):
        """[(artist, {tags}, title)] of every record ListenBrainz saw first come out in the last 90 days: no reissues, live
        ones or soundtracks. Asked once a day, and it takes about a minute, so wait=False only gives what's already here."""
        day = datetime.date.today()
        f = self.cache / "lately.json" if self.cache else None
        kept = (store.read_json(f, {}) or {}) if f else {}
        old = kept.get("v") != 2 or not kept.get("rows")
        if not old and (kept["day"] == day.isoformat() or not wait):
            return [(a, set(t), n) for a, t, n in kept["rows"]]
        if not wait:
            return []
        try:
            d = self.fetch(f"https://api.listenbrainz.org/1/explore/fresh-releases/?release_date={day}&days=90&past=true&future=false")
        except Exception as e:
            print("New releases: ListenBrainz didn't answer:", e)
            return [] if old else [(a, set(t), n) for a, t, n in kept["rows"]]
        rows = (d.get("payload") or d).get("releases") if isinstance(d, dict) else d
        out = []
        for r in rows if isinstance(rows, list) else []:
            tags = {tag_name(t if isinstance(t, str) else (t or {}).get("tag") or "") for t in r.get("release_tags") or []} - {""}
            if tags and r.get("artist_credit_name") and norm(r["artist_credit_name"]) != "various artists" and not r.get("release_group_secondary_type") \
                    and str(r.get("release_group_primary_type") or "Album") in ("Album", "EP", "Single") and not tags & {"christmas", "soundtrack", "vgm"}:
                out.append((r["artist_credit_name"], tags, r.get("release_name") or ""))
        if f and out:
            try:
                store.write_json(f, {"v": 2, "day": day.isoformat(), "rows": [[a, sorted(t), n] for a, t, n in out]})
            except OSError:
                pass
        return out

    def taste(self, names, tags):
        """{style: how much it says}: the filters', with a little of what your artists share behind them."""
        n = {}
        for a in names:
            for t, v in self.wall.tags_of(a).items():
                n[t] = n.get(t, 0) + v * (.3 if t in GENERIC else 1)
        top = max(n.values(), default=1) or 1
        return {**{t: v / top * (.25 if tags else 1) for t, v in n.items()}, **{t: 1.0 for t in tags}}

    def others(self, taste, wait=True, most=90):
        """[(artist, how well they fit, their new record)] from the two places beside Deezer, best first."""
        rows, out = self.lately(wait), {}
        seen = {}
        for _, t, _ in rows:
            for x in t:
                seen[x] = seen.get(x, 0) + 1
        tell = {t: v * math.log((len(rows) + 1) / (seen.get(t, 0) + 1)) for t, v in taste.items()}      # a rare style says more than "rock"
        fit = [(sum(tell.get(x, 0) for x in t) / math.sqrt(2 + len(t)), a, n) for a, t, n in rows]
        best = max((f[0] for f in fit), default=0)
        for f, a, n in sorted(fit, key=lambda x: -x[0])[:most]:
            if best and f > .3 * best:
                out.setdefault(a, (.35 + .6 * f / best, n))
        if self.mb and wait:
            for t in sorted((t for t in taste if t not in GENERIC), key=lambda t: -tell.get(t, taste[t]))[:4]:
                for a, n in self.mb.newly(t):
                    out[a] = (min(1.1, out[a][0] + .15), out[a][1] or n) if a in out else (.55, n)
        return sorted(((a, f, n) for a, (f, n) in out.items()), key=lambda x: -x[1])[:most]

    def build(self, answers=(), loved=(), tags=(), skip=(), own=(), n=18, known=(), found=None, limit=130, seconds=45, wait=False):
        """Tiles as Wall.build gives them, each a song from a record that just came out, with "out", "kind" and "young".
        own: your artists, when they may be here too. found: told of each one as soon as it's there. wait: ask the slow
        places too (for gathering ahead of time)."""
        pulls = [(l.split(" — ")[0], 1.0) for l in answers] + [(l.split(" — ")[0], 1.6) for l in loved]
        no = {norm(s) for s in skip} | {norm(x) for x, _ in pulls if x not in own}
        score, who, via, title = {}, {}, {}, {}
        today, began, mine = datetime.date.today(), time.time(), {norm(o) for o in own}

        def add(aid, name, s, near="", new=""):
            if not norm(name) or norm(name) in no or FILLER.search(name):
                return
            era = None if new or norm(name) in mine else self.era_of(name)
            if era and era < today.year - LEGACY:            # known to be from long ago: not worth looking up
                return
            score[aid] = score.get(aid, 0) + s
            who[aid] = name
            if near:
                via.setdefault(aid, []).append(near)
            if new:
                title[aid] = new
        with ThreadPoolExecutor(6) as ex:
            ids = list(ex.map(lambda p: self.wall.find(p[0]), pulls))
            rel = lambda a: self.dz.data(f"/artist/{a}/related", limit=20) if a is not None else []
            for (name, pull), near in zip(pulls, list(ex.map(lambda a: rel(a["id"] if a else None), ids))):
                for pos, a in enumerate(near):
                    add(a["id"], a["name"], pull * (1 - .5 * pos / max(1, len(near) - 1)), name)
            step = sorted(score, key=lambda k: -score[k])[:14]           # and their neighbours: small bands sit further out
            for k, near in zip(step, list(ex.map(rel, step))):
                for pos, a in enumerate(near):
                    add(a["id"], a["name"], .45 * min(1.5, score[k]) * (1 - .5 * pos / max(1, len(near) - 1)), who[k])
            for o, hit in zip(own, ex.map(self.wall.find, own)):
                if hit:
                    add(hit["id"], hit["name"], .9)
            extra = self.others(self.taste([p[0] for p in pulls], tags), wait, 90 if wait else 24)
            for (name, s, new), hit in zip(extra, ex.map(lambda x: self.wall.find(x[0]), extra)):
                if hit and (hit.get("nb_fan") or 0) >= 30:
                    add(hit["id"], hit["name"], s, new=new)
            want = set(tags)
            for k in score:
                if want:
                    score[k] += .5 * max([v for t, v in self.wall.tags_of(who[k]).items() if t in want] or [0])
                score[k] += random.random() * .25
            order = sorted(score, key=lambda k: -score[k])[:limit]

            def one(k):
                r = new_record(self.dz.data(f"/artist/{k}/albums", limit=100), today, own=norm(who[k]) in mine, title=title.get(k, ""))
                t = r and self.song(k, who[k], r, known)
                if not t:
                    return None
                near = list(dict.fromkeys(via.get(k, [])))[:2]
                t["why"] = f"{r['kind']}: {r['title']}, {when(r['date'])}" + (" · near " + " and ".join(near) if near else "")
                age = (today - datetime.date.fromisoformat(r["date"])).days
                return score[k] + .3 * max(0, 1 - age / 200) + (.3 if r["young"] else .15 if r["first"] >= today.year - 16 else 0) + (.1 if r["kind"] != "Single" else 0), t
            out = []
            while order and len(out) < n and time.time() - began < seconds:
                batch, order = order[:12], order[12:]
                for hit in ex.map(one, batch):
                    if hit and len(out) < n:
                        out.append(hit)
                        if found:
                            found(hit[1])
        return [t for _, t in sorted(out, key=lambda x: -x[0])]

    def mine(self, artists, known=(), n=12):
        """New records by artists you have."""
        def one(name):
            hit = self.wall.find(name)
            r = new_record(self.dz.data(f"/artist/{hit['id']}/albums", limit=100), own=True) if hit else None
            t = r and self.song(hit["id"], hit["name"], r, known)
            if t:
                t["why"] = f"{r['kind']}: {r['title']}, {when(r['date'])} · by an artist you have"
            return t
        with ThreadPoolExecutor(4) as ex:
            return [t for t in ex.map(one, artists) if t][:n]

    def song(self, aid, name, r, known=()):
        """The song to hear from a new record: the one most people play."""
        rows = [t for t in self.dz.data(f"/album/{r['id']}/tracks", limit=60)
                if (t.get("duration") or 0) >= 75 and not LIVE.search(t.get("title", "")) and norm((t.get("artist") or {}).get("name") or name) == norm(name)
                and norm(f"{name} {tidy(t['title'])}") not in known]
        if not rows or not r["cover"]:
            return None
        t = max(rows, key=lambda t: t.get("rank") or 0)
        return {"artist": name, "title": tidy(t["title"]), "art": r["cover"], "album": r["title"], "out": r["date"], "kind": r["kind"],
                "young": r["young"], "first": r["first"], "preview": t.get("preview") or "", "dzid": t.get("id"), "record": r["id"]}
