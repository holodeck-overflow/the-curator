"""The wall: covers to choose from, gathered around the songs your quiz answers (or your taps) stand for.

It reads the same map the engine generates from, Deezer's neighbours: an artist near several of your answers comes
first, one from the wrong years moves back, and one whose known tags fit the mood moves up. So whatever you tap is
already somewhere the engine can start from.
"""
import math
import random
import threading
from concurrent.futures import ThreadPoolExecutor

from engine import Engine, norm, tidy

LOVED = 1.6                    # a cover you tapped pulls harder than a quiz answer


class Wall:
    def __init__(self, dz, tags_of=None):
        self.dz, self.eng = dz, Engine(dz)
        self.tags_of = tags_of or (lambda name: {})
        self.warming = threading.Lock()
        self.latest = 0

    def find(self, name):
        hits = self.dz.data("/search/artist", q=name, limit=5)
        return next((h for h in hits if norm(h.get("name")) == norm(name)), None)

    def tile(self, aid, name, why, known=(), vary=False):
        """The artist's best-known song, with its cover: the one you're likeliest to recognise. vary: any of the first few,
        and none you have."""
        songs = self.eng.top(aid, 6 if vary else 4)
        if vary:
            songs = [t for t in songs if norm(f"{name} {tidy(t['title'])}") not in known]
            songs = random.sample(songs[:3], len(songs[:3])) + songs[3:]
        for t in songs:
            art = (t.get("album") or {}).get("cover_big") or (t.get("album") or {}).get("cover_medium") or ""
            if art and norm((t.get("artist") or {}).get("name") or name) == norm(name):
                return {"artist": name, "title": tidy(t["title"]), "art": art, "why": why, "album": (t.get("album") or {}).get("title", "")}
        return None

    def genre(self, names):
        """Songs to start a genre from: the best known of its artists. names: [(artist, how many people filed them under it)]"""
        with ThreadPoolExecutor(5) as ex:
            hits = list(ex.map(lambda x: self.find(x[0]) if norm(x[0]) else None, names))
            good = {h["id"]: (h, c) for h, (_, c) in zip(hits, names) if h and (h.get("nb_fan") or 0) >= 200}
            best = sorted(good.values(), key=lambda x: -(math.log10(x[0]["nb_fan"]) + 1.5 * math.log2(1 + max(0, x[1]))))[:9]
            songs = [t for t in ex.map(lambda x: self.tile(x[0]["id"], x[0]["name"], ""), best) if t]
        return [f"{t['artist']} — {t['title']}" for t in songs][:6]

    def build(self, answers=(), loved=(), years=None, tags=(), skip=(), n=18, known=(), vary=False, found=None, info=None):
        """answers, loved: 'Artist — Title'. years: (first, last). skip: artists already seen or not wanted.
        info: a dict that is told how many artists were near, and how many of them were left out."""
        pulls = [(l, 1.0) for l in answers] + [(l, LOVED) for l in loved]
        names = [l.split(" — ")[0] for l, _ in pulls]
        no = {norm(s) for s in skip} | {norm(x) for x in names}
        with ThreadPoolExecutor(5) as ex:
            known_as = list(ex.map(self.find, names))
            near = list(ex.map(lambda a: self.dz.data(f"/artist/{a['id']}/related", limit=20) if a else [], known_as))
            score, who, via = {}, {}, {}
            if info is not None:
                around = {norm(a["name"]) for rel in near for a in rel} - {norm(x) for x in names}
                info.update(near=len(around), had=len(around & no))
            for (_, pull), name, rel in zip(pulls, names, near):
                for pos, a in enumerate(rel):
                    if norm(a["name"]) in no:
                        continue
                    score[a["id"]] = score.get(a["id"], 0) + pull * (1 - .5 * pos / max(1, len(rel) - 1))
                    who[a["id"]] = a["name"]
                    via.setdefault(a["id"], []).append(name)
            first = sorted(score, key=lambda k: -score[k])[:max(8, round(n * 1.7))]
            facts = dict(zip(first, ex.map(lambda k: self.eng.artist_facts(k, who[k]), first)))
            want = set(tags)
            for k in first:
                era = facts[k]["era"]
                if years and era:                            # an artist's years begin with their first record
                    lo, hi = years[0] - 8, years[1]
                    score[k] -= min(.6, .2 * max(0, lo - era, era - hi) / 10)
                if want:
                    score[k] += .4 * max([v for t, v in self.tags_of(who[k]).items() if t in want] or [0])
            if vary:                                     # not the same wall twice
                for k in first:
                    score[k] += random.random() * .3
            place = {k: i + 1 for i, k in enumerate(sorted(score, key=lambda k: -score[k]))}
            order = [k for k in sorted(first, key=lambda k: -score[k]) if not facts[k].get("filler")]
            out = []
            while order and len(out) < n:                    # a few artists have no usable song: go on to the next
                batch, order = order[:n - len(out)], order[n - len(out):]
                def one(k):
                    t = self.tile(k, who[k], "Near " + " and ".join(via[k][:2]), known, vary)
                    if t:
                        t.update(rank=place[k], era=facts[k]["era"], tags=[x for x, _ in sorted(self.tags_of(who[k]).items(), key=lambda x: -x[1])[:4]])
                        if found:
                            found(t)
                    return t
                out += [t for t in ex.map(one, batch) if t]
        return out

    def warm(self, **kw):
        """Gather the wall quietly while the quiz is still going (everything it reads is kept on disk), so it's there at the end."""
        self.latest += 1
        mine = self.latest

        def run():
            with self.warming:
                if mine == self.latest:                      # a newer answer has replaced this one
                    try:
                        self.build(**kw)
                    except Exception as e:
                        print("Gathering the wall:", e)
        threading.Thread(target=run, daemon=True).start()
