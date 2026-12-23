"""Albums to suggest under your own: three short rows.

new      an album or EP from the last year, by someone near your taste or by an artist you keep (fresh.py finds them)
deep     for an artist whose songs you loved: the album one of those songs is on, or their best-loved one you don't have
evening  older albums by artists near your taste that you don't have: each one's best-loved record

Deezer says what an artist made and what's on it. It often dates a record by its reissue, so the years shown come from
MusicBrainz, which keeps when each one first came out.
"""
import datetime
import random
import re
import time
from concurrent.futures import ThreadPoolExecutor

from engine import FILLER, LIVE, norm, tidy
from fresh import new_record, reissue, when

EDITION = re.compile(r"\s*[\(\[][^)\]]*(deluxe|edition|remaster|expanded|version|anniversary|bonus|mono|stereo|legacy|reissue)[^)\]]*[\)\]]"
                     r"|\s+-\s+[^-]*(deluxe|remaster|anniversary|expanded)[^-]*$", re.I)


# not albums in their own right, whatever the catalogue calls them
NOT_ONE = re.compile(r"\blove songs\b|great songs|golden greats|& friends|and friends|philharmonic|symphony orchestra|\bmedley\b|instrumentals?\b|/", re.I)


def bare(title):
    """An album's own name, without which edition of it this is."""
    return EDITION.sub("", str(title or "")).strip() or str(title or "")


def key(title):
    t = bare(title).replace("²", " 2").replace("³", " 3")
    return norm(t) or t.lower()


def song_name(title):
    return re.sub(r"\s*[\(\[][^)\]]*re-?record[^)\]]*[\)\]]", "", tidy(title), flags=re.I) or title


def same(artist, title):
    return f"{norm(artist)}|{key(title)}"


def records(rows, kinds=("album",)):
    """{key: row}: what an artist made, once each and in its plainest edition. No best-ofs, live or Christmas albums."""
    out = {}
    for a in rows:
        t = bare(a.get("title"))
        if a.get("record_type") not in kinds or not a.get("id") or reissue(t) or LIVE.search(a["title"]) or NOT_ONE.search(t) or a.get("genre_id") == 98:
            continue
        k = key(t)
        was = out.get(k)
        row = dict(a) if not was or len(a["title"]) < len(was["title"]) else was
        row["fans"] = max(x.get("fans") or 0 for x in (a, was or {}))
        row["release_date"] = min([x["release_date"] for x in (a, was or {}) if x.get("release_date")] or [""])
        out[k] = row
    return out


def first_year(firsts, title, year=""):
    """The year a record first came out. firsts: from MusicBrainz (first_records). Only ever earlier than the catalogue says."""
    y = ((firsts or {}).get(key(title)) or (None,))[0]
    if str(year) == "1970" and y:                            # the catalogue's way of saying it doesn't know
        return str(y)
    return str(y) if y and (not str(year).isdigit() or y < int(year)) else str(year or "")


class Shelves:
    def __init__(self, wall, mb=None):
        self.wall, self.dz, self.mb = wall, wall.dz, mb

    def firsts(self, artist):
        """{key: (the year it first came out, is it a studio album)} for each of their records; {} when it isn't known"""
        try:
            return self.mb.first_records(artist, key) or {} if self.mb else {}
        except Exception as e:
            print("Album years:", e)
            return {}

    def made(self, aid, artist, kinds=("album",)):
        """What they made, with the year each first came out. Where MusicBrainz knows their albums, only the studio ones."""
        out, firsts = records(self.dz.data(f"/artist/{aid}/albums", limit=100), kinds), self.firsts(artist)
        real = {k for k, (_, studio) in firsts.items() if studio}
        new = str(datetime.date.today().year - 1)
        out = {k: a for k, a in out.items() if k in real or a["record_type"] == "ep"
               or k not in firsts and (len(real) < 5 or (a["release_date"] or "9")[:4] >= new)}      # one it hasn't heard of is a repackaging, or very new
        for a in out.values():
            a["year"] = first_year(firsts, a["title"], (a.get("release_date") or "")[:4])
        return out

    def card(self, a, artist, why, known=(), lengths=(7, 24)):
        """An album as the page shows it, with a song to hear it by: the most played one you don't have. None if it isn't
        really an album, or is one of those editions with everything in it."""
        d = self.dz.get(f"/album/{a['id']}") or {}
        rows = [t for t in (d.get("tracks") or {}).get("data") or [] if norm((t.get("artist") or {}).get("name") or artist) == norm(artist)]
        n = d.get("nb_tracks") or len(rows)
        art = a.get("cover_big") or d.get("cover_big") or a.get("cover_medium") or ""
        if not rows or not art or not lengths[0] <= n <= lengths[1]:
            return None
        song = max(rows, key=lambda t: (norm(f"{artist} {tidy(t['title'])}") not in known, not LIVE.search(t["title"]), (t.get("duration") or 0) >= 75, t.get("rank") or 0))
        return {"id": a["id"], "artist": artist, "title": bare(a["title"]), "year": a.get("year") or (a.get("release_date") or d.get("release_date") or "")[:4], "art": art,
                "why": why, "song": tidy(song["title"]), "type": a.get("record_type") or "album", "preview": song.get("preview") or "", "dzid": song.get("id")}

    # ---------------- go deeper
    def deep(self, loved, own=(), no=(), known=(), n=12, found=None):
        """loved: {artist: [(song title, weight, "which you loved")]}. own: albums you have, no: ones you passed on, as same()."""
        have = {}
        for s in own:
            have.setdefault(s.split("|")[0], set()).add(s)
        order = sorted(loved, key=lambda a: -(min(9, sum(w for _, w, _ in loved[a])) * (.6 + .8 * random.random())))

        def one(artist):
            hit = self.wall.find(artist)
            if not hit:
                return None
            made = self.made(hit["id"], artist, ("album", "ep"))
            left = {k: a for k, a in made.items() if same(artist, a["title"]) not in own and same(artist, a["title"]) not in no}
            on = {}
            for title, w, why in sorted(loved[artist], key=lambda x: -x[1])[:3]:
                rows = self.dz.data("/search", q=f'artist:"{artist}" track:"{tidy(title)}"', limit=25)
                for k in dict.fromkeys(key((t.get("album") or {}).get("title")) for t in rows
                                       if norm((t.get("artist") or {}).get("name")) == norm(artist) and norm(tidy(t.get("title"))) == norm(tidy(title))):
                    if k in left:
                        on.setdefault(k, []).append((title, w, why))
            for k in sorted(on, key=lambda k: -sum(w for _, w, _ in on[k])):
                songs = [f"“{song_name(t)}”" for t, _, _ in on[k][:2]]
                c = self.card(left[k], artist, f"Has {' and '.join(songs)}, {on[k][0][2]}", known, (4, 24))
                if c:
                    return c
            best = sorted((a for a in left.values() if a["record_type"] == "album"), key=lambda a: -(a.get("fans") or 0))
            title, _, why = max(loved[artist], key=lambda x: x[1])
            for a in best[:2]:
                c = self.card(a, artist, f"By the artist of “{song_name(title)}”, {why}" if not have.get(norm(artist)) else f"More by {artist}, whose album you have", known)
                if c:
                    return c
            return None
        return self.gather(order[:n * 2], one, n, found)

    # ---------------- worth a whole evening
    def evening(self, around, skip=(), own=(), no=(), known=(), n=12, found=None, today=None):
        """around: artists you love. skip: artists you have already, or have turned down."""
        off = {norm(s) for s in skip} | {norm(a) for a in around}
        since = str((today or datetime.date.today()).year - 2)
        score, who, via = {}, {}, {}
        with ThreadPoolExecutor(5) as ex:
            hits = list(ex.map(self.wall.find, around))
            near = list(ex.map(lambda h: self.dz.data(f"/artist/{h['id']}/related", limit=20) if h else [], hits))
        for name, rel in zip(around, near):
            for pos, a in enumerate(rel):
                if norm(a["name"]) and norm(a["name"]) not in off and not FILLER.search(a["name"]):
                    score[a["id"]] = score.get(a["id"], 0) + 1 - .5 * pos / max(1, len(rel) - 1)
                    who[a["id"]] = a["name"]
                    via.setdefault(a["id"], []).append(name)
        order = sorted(score, key=lambda k: -(score[k] + .5 * random.random()))

        def one(k):
            made = [a for a in self.made(k, who[k]).values() if same(who[k], a["title"]) not in own and same(who[k], a["title"]) not in no and (a["year"] or "9") < since]
            for a in sorted(made, key=lambda a: -(a.get("fans") or 0))[:2]:
                c = self.card(a, who[k], "Near " + " and ".join(list(dict.fromkeys(via[k]))[:2]), known)
                if c:
                    return c
            return None
        return self.gather(order[:n * 3], one, n, found)

    # ---------------- new, by the artists you keep
    def lately(self, artists, own=(), no=(), known=(), n=8, today=None):
        def one(name):
            hit = self.wall.find(name)
            r = new_record(self.dz.data(f"/artist/{hit['id']}/albums", limit=100), today, own=True) if hit else None
            if not r or r["kind"] == "Single" or same(name, r["title"]) in own or same(name, r["title"]) in no:
                return None
            return self.card({"id": r["id"], "title": r["title"], "release_date": r["date"], "record_type": r["kind"].lower(), "cover_big": r["cover"]},
                             name, f"{when(r['date'])} · by an artist you keep", known, (3, 30))
        return self.gather(artists, one, n)

    def gather(self, keys, one, n, found=None, seconds=150):
        """The first n of them that turn out to have an album, in order, asking a few at a time."""
        out, keys, began = [], list(keys), time.time()
        with ThreadPoolExecutor(4) as ex:
            while keys and len(out) < n and time.time() - began < seconds:
                batch, keys = keys[:6], keys[6:]
                out += [c for c in ex.map(one, batch) if c]
                if found:
                    found(out[:n])
        return out[:n]
