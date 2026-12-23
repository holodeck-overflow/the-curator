"""New releases near your taste: who is making music now that sounds like what you keep, and what they just put out.

It starts from songs you love (or the filters, or covers you tapped) and walks Deezer's map two steps out. Two other
places add names the map misses: MusicBrainz (new records and new bands filed under your styles) and ListenBrainz
(what came out lately). Whoever is found, Deezer's own list of their records decides: something new in the last year,
that isn't a reissue, by someone who is still making music.
"""
import datetime
import json
import random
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
QUIET = 12                     # with nothing for longer than this, a "new" record is usually from the archive


def reissue(title):
    return bool(COMPILATION.search(title) or LIVE.search(title) or SEASONAL.search(title))


def new_record(albums, today=None, months=12, own=False):
    """The newest thing someone put out in the last months, from Deezer's list of their records, or None.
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
    late = [(d, a) for d, a in rows if d >= since and not reissue(a["title"]) and norm(tidy(a["title"])) not in before]
    if not late or len(late) > 9:                            # more than nine in a year is a catalogue, not a band
        return None
    years = sorted(int(d[:4]) for d, a in rows if not reissue(a["title"]))
    first = years[0] if years else today.year
    young = first >= today.year - YOUNG
    if not own and not young and not any(d < since and int(d[:4]) >= today.year - QUIET and not reissue(a["title"]) for d, a in rows):
        return None
    if len(rows) >= 60 and first >= 2018:
        return None
    rank = {"album": 3, "ep": 2, "single": 1}
    d, a = max(late, key=lambda x: (rank[x[1]["record_type"]], x[0]))
    return {"id": a["id"], "title": a["title"], "date": d, "kind": KINDS[a["record_type"]], "first": first, "young": young,
            "cover": a.get("cover_big") or a.get("cover_medium") or "", "newest": max(x[0] for x in late)}


def when(d):
    return datetime.date.fromisoformat(d).strftime("%b %Y")


class Fresh:
    def __init__(self, wall, mb=None, cache=None, fetch=None):
        self.wall, self.dz, self.mb = wall, wall.dz, mb
        self.cache = Path(cache) if cache else None
        self.fetch = fetch or self._fetch

    def _fetch(self, url):
        with urlopen(urllib.request.Request(url, headers={"User-Agent": UA}), timeout=40) as r:
            return json.loads(r.read(30_000_000).decode("utf-8"))

    def lately(self):
        """[(artist, {tags}, listens)] of everything ListenBrainz saw come out in the last 90 days; asked once a day."""
        day = datetime.date.today().isoformat()
        f = self.cache / "lately.json" if self.cache else None
        if f:
            kept = store.read_json(f, {}) or {}
            if kept.get("day") == day:
                return [(a, set(t), n) for a, t, n in kept["rows"]]
        try:
            d = self.fetch(f"https://api.listenbrainz.org/1/explore/fresh-releases/?release_date={day}&days=90&past=true&future=false")
        except Exception as e:
            print("New releases: ListenBrainz didn't answer:", e)
            return []
        rows = (d.get("payload") or d).get("releases") if isinstance(d, dict) else d
        out = []
        for r in rows if isinstance(rows, list) else []:
            tags = {tag_name(t if isinstance(t, str) else (t or {}).get("tag") or "") for t in r.get("release_tags") or []} - {""}
            if tags and r.get("artist_credit_name") and str(r.get("release_group_primary_type") or "Album") in ("Album", "EP", "Single"):
                out.append((r["artist_credit_name"], tags, int(r.get("listen_count") or 0)))
        if f and out:
            try:
                store.write_json(f, {"day": day, "rows": [[a, sorted(t), n] for a, t, n in out]})
            except OSError:
                pass
        return out

    def styles(self, names, tags):
        """Up to four styles to ask for by name: the filters', else the ones your artists share, the telling ones first."""
        if tags:
            return [t for t in tags][:4]
        n = {}
        for a in names:
            for t, v in self.wall.tags_of(a).items():
                n[t] = n.get(t, 0) + v * (.3 if t in GENERIC else 1)
        return [t for t, v in sorted(n.items(), key=lambda x: -x[1]) if v >= .5][:4]

    def others(self, styles):
        """{artist: how well they fit} from the two places beside Deezer."""
        out = {}
        want = set(styles)
        rows = sorted((r for r in self.lately() if r[1] & want), key=lambda r: (-len(r[1] & want), -r[2]))[:30]
        for a, t, _ in rows:
            out[a] = .35 + .15 * min(3, len(t & want))
        if self.mb:
            for t in styles[:3]:
                for a in self.mb.newly(t):
                    out[a] = max(out.get(a, 0), .45) + .1 * (a in out)
        return out

    def build(self, answers=(), loved=(), tags=(), skip=(), own=(), n=18, known=(), found=None, limit=130, seconds=45):
        """Tiles as Wall.build gives them, each a song from a record that just came out, with "out", "kind" and "young".
        own: your artists, when they may be here too."""
        pulls = [(l.split(" — ")[0], 1.0) for l in answers] + [(l.split(" — ")[0], 1.6) for l in loved]
        no = {norm(s) for s in skip} | {norm(x) for x, _ in pulls if x not in own}
        score, who, via = {}, {}, {}
        began = time.time()

        def add(aid, name, s, near):
            if norm(name) and norm(name) not in no:
                score[aid] = score.get(aid, 0) + s
                who[aid] = name
                if near:
                    via.setdefault(aid, []).append(near)
        with ThreadPoolExecutor(6) as ex:
            more = ex.submit(self.others, self.styles([p[0] for p in pulls], tags))
            ids = list(ex.map(lambda p: self.wall.find(p[0]), pulls))
            rel = lambda a: self.dz.data(f"/artist/{a}/related", limit=20) if a is not None else []
            first = list(ex.map(lambda a: rel(a["id"] if a else None), ids))
            for (name, pull), near in zip(pulls, first):
                for pos, a in enumerate(near):
                    add(a["id"], a["name"], pull * (1 - .5 * pos / max(1, len(near) - 1)), name)
            step = sorted(score, key=lambda k: -score[k])[:14]           # and their neighbours: small bands sit further out
            for k, near in zip(step, list(ex.map(rel, step))):
                for pos, a in enumerate(near):
                    add(a["id"], a["name"], .45 * min(1.5, score[k]) * (1 - .5 * pos / max(1, len(near) - 1)), who[k])
            mine = {norm(o) for o in own}
            for o, hit in zip(own, ex.map(self.wall.find, own)):
                if hit:
                    add(hit["id"], hit["name"], .9, "")
            try:
                extra = more.result(timeout=25)
            except Exception:
                extra = {}
            for (name, s), hit in zip(extra.items(), ex.map(self.wall.find, list(extra))):
                if hit and (hit.get("nb_fan") or 0) >= 30:
                    add(hit["id"], hit["name"], s, "")
            want = set(tags)
            for k in score:
                if want:
                    score[k] += .5 * max([v for t, v in self.wall.tags_of(who[k]).items() if t in want] or [0])
                score[k] += random.random() * .25
            order = sorted((k for k in score if not FILLER.search(who[k])), key=lambda k: -score[k])[:limit]
            today, hits = datetime.date.today(), []

            def look(k):
                r = new_record(self.dz.data(f"/artist/{k}/albums", limit=100), today, own=norm(who[k]) in mine)
                return (k, r) if r else None
            while order and len(hits) < n * 1.4 and time.time() - began < seconds:
                batch, order = order[:18], order[18:]
                hits += [h for h in ex.map(look, batch) if h]
            for k, r in hits:
                age = (today - datetime.date.fromisoformat(r["date"])).days
                score[k] += .3 * max(0, 1 - age / 200) + (.3 if r["young"] else 0) + (.1 if r["kind"] != "Single" else 0)
            hits.sort(key=lambda h: -score[h[0]])

            def one(h):
                k, r = h
                t = self.song(k, who[k], r, known)
                if t:
                    near = list(dict.fromkeys(via.get(k, [])))[:2]
                    t["why"] = f"{r['kind']}: {r['title']}, {when(r['date'])}" + (" · near " + " and ".join(near) if near else "")
                    if found:
                        found(t)
                return t
            out = []
            while hits and len(out) < n:
                batch, hits = hits[:n - len(out)], hits[n - len(out):]
                out += [t for t in ex.map(one, batch) if t]
        return out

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
