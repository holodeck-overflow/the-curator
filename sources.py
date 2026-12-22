"""All the curator's sources at once: each song and artist is read from every source in parallel, and the
answers are merged, so a tag that several sources agree on counts for more than one that only one mentions.

  MusicBrainz     tags on the song, its album and the artist           (no key)
  Wikipedia       genres in the infoboxes of the song, album, artist   (no key)
  Wikidata        which artist is meant, and their MusicBrainz ID      (no key)
  ListenBrainz    the artist's tags, and who listeners also play       (no key; works while MusicBrainz is busy)
  Last.fm         song and artist tags, moods included                 (free key, optional)
  Discogs         the album's styles, its original year, and its credits (free token, optional)

Every answer is cached on disk, and every merged result is kept in the knowledge base with its sources.
"""
import hashlib
import json
import re
import threading
import time
import urllib.parse
import urllib.request
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from net import urlopen
import threads as T

from net import UA  # noqa: E402  (one name, with a contact, for every site)
WEEK = 7 * 86400
MUSICAL = re.compile(r"sing|music|band|group|compos|rapper|duo|trio|orchestra|producer|songwriter|DJ|ensemble|vocal", re.I)

# how much each source's tag counts: the song itself most, the artist's whole career least
WEIGHT = {"MusicBrainz": 1.0, "Wikipedia (song)": 1.0, "Last.fm (song)": .9, "Wikipedia (album)": .85,
          "Discogs (album)": .9, "ListenBrainz (artist)": .55, "Wikipedia (artist)": .5, "Last.fm (artist)": .5, "Wikidata (artist)": .35}


class Web:
    """Polite cached GETs: each site gets its own pace, so the sources run side by side."""
    PACE = {"musicbrainz.org": 1.2, "www.wikidata.org": 1.0, "en.wikipedia.org": 1.0,
            "api.listenbrainz.org": .3, "labs.api.listenbrainz.org": .5, "ws.audioscrobbler.com": .25, "api.deezer.com": .13,
            "api.discogs.com": 1.1}

    def __init__(self, cache_dir, fetch=None):
        self.cache = Path(cache_dir)
        self.cache.mkdir(parents=True, exist_ok=True)
        self.fetch = fetch or self._fetch
        self.locks, self.last, self.misses, self.down = {}, {}, {}, set()
        self.guard = threading.Lock()

    def _fetch(self, url):
        req = urllib.request.Request(url, headers={"User-Agent": UA, "Accept": "application/json"})
        with urlopen(req, timeout=20) as r:
            body = r.read()
            return json.loads(body.decode("utf-8")) if body.strip() else []       # an empty answer means there's nothing, not a fault

    def get(self, url):
        host = urllib.parse.urlparse(url).hostname
        key = self.cache / (hashlib.sha1(url.encode()).hexdigest()[:20] + ".json")
        try:
            if key.is_file() and time.time() - key.stat().st_mtime < WEEK:
                return json.loads(key.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            pass
        if host in self.down:
            return None
        with self.guard:
            lock = self.locks.setdefault(host, threading.Lock())
        for attempt in range(2):
            with lock:
                wait = self.last.get(host, 0) + self.PACE.get(host, .3) - time.time()
                if wait > 0:
                    time.sleep(wait)
                self.last[host] = time.time()
            try:
                data = self.fetch(url)
            except Exception as e:
                code = getattr(e, "code", None)
                if code in (400, 404):
                    return None
                print(f"[sources] {host}: {code or type(e).__name__} {str(e)[:120]}", flush=True)
                retry = getattr(e, "headers", None) and e.headers.get("Retry-After")
                time.sleep(min(30, int(retry)) if retry and str(retry).isdigit() else 8 if code == 429 else 2)
                continue
            self.misses[host] = 0
            try:
                key.write_text(json.dumps(data), encoding="utf-8")
            except OSError:
                pass
            return data
        self.misses[host] = self.misses.get(host, 0) + 1
        if self.misses[host] >= 5:
            self.down.add(host)
            print(f"[sources] {host} stopped answering: carrying on without it for this run", flush=True)
        return None


def genres_from_wikitext(text):
    """The genre list of a Wikipedia infobox."""
    text = re.sub(r"<ref[^>]*/>|<ref[^>]*>.*?</ref>|<!--.*?-->", "", text or "", flags=re.S)
    m = re.search(r"\|\s*genre\s*=(.*?)(?:\n\s*\|\s*[a-z_ ]+\s*=|\n\}\})", text, re.S | re.I)
    if not m:
        return []
    v = m.group(1)
    links = [x.split("|")[-1] if x.lower().startswith(("baroque", "chamber")) else x.split("|")[0]
             for x in re.findall(r"\[\[([^\]]+)\]\]", v)]
    if not links:
        v = re.sub(r"\{\{[^|}]*\|?|\}\}", "", v)
        links = re.split(r"[,*\n|]", v)
    out = []
    for x in links:
        x = re.sub(r"\s*\(.*?\)", "", x).strip()          # "Pop (music genre)" -> "Pop"
        x = re.sub(r"\s+music$", "", x, flags=re.I)
        if x and len(x) < 40:
            out.append(x)
    return out[:8]


class Ensemble:
    def __init__(self, mb, kb, cache_dir, lastfm_key="", discogs_token="", fetch=None):
        self.mb, self.kb = mb, kb
        self.web = Web(cache_dir, fetch)
        self.lastfm_key = lastfm_key
        self.discogs_token = discogs_token
        self.failed = mb.failed
        self.used = {}                     # source -> how many facts it gave this run
        self.mem = {}
        self.lock = threading.Lock()

    def _count(self, source):
        with self.lock:
            self.used[source] = self.used.get(source, 0) + 1

    # ---------------- single sources
    def wikidata(self, name):
        """The artist's Wikidata entry: {qid, mbid, genres, wiki} or None."""
        k = "wd:" + T.norm(name)
        if k in self.mem:
            return self.mem[k]
        out = None
        s = self.web.get("https://www.wikidata.org/w/api.php?" + urllib.parse.urlencode(
            {"action": "wbsearchentities", "search": name, "language": "en", "type": "item", "limit": 8, "format": "json"}))
        hits = [h for h in (s or {}).get("search", []) if MUSICAL.search(h.get("description", ""))
                and T.norm(h.get("label")) == T.norm(name)] or \
               [h for h in (s or {}).get("search", []) if MUSICAL.search(h.get("description", ""))][:1]
        if hits:
            q = hits[0]["id"]
            e = self.web.get("https://www.wikidata.org/w/api.php?" + urllib.parse.urlencode(
                {"action": "wbgetentities", "ids": q, "props": "claims|sitelinks", "sitefilter": "enwiki", "format": "json"}))
            ent = ((e or {}).get("entities") or {}).get(q) or {}
            c = ent.get("claims") or {}
            val = lambda p: [x["mainsnak"].get("datavalue", {}).get("value") for x in c.get(p, []) if x.get("mainsnak")]
            gids = [v["id"] for v in val("P136") if isinstance(v, dict)][:8]
            infl = [v["id"] for v in val("P737") if isinstance(v, dict)][:10]          # influenced by
            labels, names = [], {}
            if gids or infl:
                L = self.web.get("https://www.wikidata.org/w/api.php?" + urllib.parse.urlencode(
                    {"action": "wbgetentities", "ids": "|".join(gids + infl), "props": "labels", "languages": "en", "format": "json"}))
                lab = lambda g: (((L or {}).get("entities") or {}).get(g, {}).get("labels") or {}).get("en", {}).get("value", "")
                labels = [lab(g) for g in gids]
                names = [lab(g) for g in infl if lab(g)]
            out = {"qid": q, "mbid": next((v for v in val("P434") if isinstance(v, str)), ""),
                   "genres": [re.sub(r"\s+music$", "", x) for x in labels if x], "influences": list(names or []),
                   "wiki": ((ent.get("sitelinks") or {}).get("enwiki") or {}).get("title", "")}
        self.mem[k] = out
        return out

    LINEAGE = {"member of band": ("was in", "had in the band"), "collaboration": ("worked with", "worked with"),
               "supporting musician": ("played with", "was backed by"), "vocal supporting musician": ("sang with", "was backed by"),
               "instrumental supporting musician": ("played with", "was backed by"), "subgroup": ("grew out of", "led on to"),
               "teacher": ("was taught by", "taught"), "founder": ("founded", "was founded by"), "tribute": ("paid tribute to", "was honoured by")}

    def lineage(self, name, n=10):
        """Who an artist descends from or worked with: [(other, how)], from MusicBrainz relations, Wikidata's
        "influenced by" and Discogs credits kept in the knowledge base. Nearest kinds first."""
        k = "lin:" + T.norm(name)
        if k in self.mem:
            return self.mem[k]
        out = {}
        try:
            rec = self.mb.artist(name) or {}
            mbid = rec.get("mbid") or (self.wikidata(name) or {}).get("mbid")
            if mbid:
                d = self.mb.get(f"/artist/{mbid}", inc="artist-rels") or {}
                for r in d.get("relations") or []:
                    other = (r.get("artist") or {}).get("name")
                    words = self.LINEAGE.get(r.get("type"))
                    if other and words and T.norm(other) != T.norm(name):
                        out.setdefault(other, words[0] if r.get("direction") != "backward" else words[1])
        except Exception:
            pass
        try:
            for other in (self.wikidata(name) or {}).get("influences") or []:
                out.setdefault(other, "was influenced by")
        except Exception:
            pass
        try:
            for b, role, src, via in (self.kb.links(name) if self.kb else [])[:30]:
                out.setdefault(b, "made records with")
        except Exception:
            pass
        order = ["was in", "had in the band", "grew out of", "led on to", "was influenced by", "worked with", "sang with",
                 "played with", "was backed by", "was taught by", "taught", "founded", "was founded by", "made records with"]
        res = sorted(out.items(), key=lambda x: order.index(x[1]) if x[1] in order else 99)[:n]
        self.mem[k] = res
        return res

    def listenbrainz_tags(self, mbid):
        d = self.web.get(f"https://api.listenbrainz.org/1/metadata/artist/?artist_mbids={mbid}&inc=tag")
        tags = {}
        for t in (((d or [{}])[0] if isinstance(d, list) and d else {}).get("tag") or {}).get("artist") or []:
            tags[t.get("tag")] = max(tags.get(t.get("tag"), 0), t.get("count") or 1)
        return tags

    def similar(self, name, n=12):
        """Who people who play this artist also play (ListenBrainz), most similar first."""
        wd = self.wikidata(name)
        if not wd or not wd["mbid"]:
            return []
        d = self.web.get("https://labs.api.listenbrainz.org/similar-artists/json?" + urllib.parse.urlencode(
            {"artist_mbids": wd["mbid"],
             "algorithm": "session_based_days_7500_session_300_contribution_5_threshold_10_limit_100_filter_True_skip_30"}))
        if isinstance(d, dict):
            d = d.get("data") or d.get("payload") or []
        names = [a.get("name") for a in (d or []) if isinstance(a, dict) and a.get("name")]
        if names:
            self._count("ListenBrainz (similar)")
        return names[:n]

    def wiki_page(self, query, must, kind):
        """The Wikipedia page for a song or album: its title must start with `must`, and it must be about the artist."""
        s = self.web.get("https://en.wikipedia.org/w/api.php?" + urllib.parse.urlencode(
            {"action": "query", "list": "search", "srsearch": query, "srlimit": 5, "format": "json"}))
        for h in ((s or {}).get("query") or {}).get("search", []):
            if T.norm(h["title"]).startswith(T.norm(must)):
                return h["title"]
        return ""

    def wiki_genres(self, title, artist=""):
        if not title:
            return []
        p = self.web.get("https://en.wikipedia.org/w/api.php?" + urllib.parse.urlencode(
            {"action": "parse", "prop": "wikitext", "page": title, "redirects": 1, "format": "json"}))
        text = (((p or {}).get("parse") or {}).get("wikitext") or {}).get("*", "")
        if artist and T.norm(artist.split(" & ")[0]) not in T.norm(text[:6000]):
            return []                                       # a page about something else of the same name
        return genres_from_wikitext(text)

    def deezer_album(self, artist, title):
        d = self.web.get("https://api.deezer.com/search?" + urllib.parse.urlencode(
            {"q": f'artist:"{artist}" track:"{title}"', "limit": 5}))
        for t in (d or {}).get("data") or []:
            if T.norm(t.get("title", "")).startswith(T.norm(title)):
                a = (t.get("album") or {}).get("title", "")
                return re.sub(r"\s*[\(\[].*?[\)\]]", "", a).strip()
        return ""

    def lastfm(self, method, **q):
        if not self.lastfm_key:
            return {}
        d = self.web.get("https://ws.audioscrobbler.com/2.0/?" + urllib.parse.urlencode(
            dict(q, method=method, api_key=self.lastfm_key, format="json", autocorrect=1)))
        return {t["name"]: int(t.get("count") or 1) for t in ((d or {}).get("toptags") or {}).get("tag", [])[:15]}

    def discogs(self, artist, title):
        """The album a song is on, from Discogs: (styles and genres, original year). Its credits (arrangers,
        producers, writers, players) go into the knowledge base as links between artists, for lineage."""
        if not self.discogs_token:
            return {}, None
        d = self.web.get("https://api.discogs.com/database/search?" + urllib.parse.urlencode(
            {"type": "master", "artist": artist, "track": title, "per_page": 5, "token": self.discogs_token}))
        lead = T.norm(re.split(r"\s+(?:&|and)\s+", artist)[0])
        hit = next((r for r in (d or {}).get("results") or [] if T.norm(r.get("title", "")).startswith(lead)), None)
        if not hit:
            return {}, None
        styles = hit.get("style") or []
        tags = {s: 3 for s in styles}
        for g in hit.get("genre") or []:
            tags.setdefault(g, 1)
        year = int(hit["year"]) if str(hit.get("year", "")).isdigit() else None
        if self.kb and hit.get("id"):
            try:
                m = self.web.get(f"https://api.discogs.com/masters/{hit['id']}?token={self.discogs_token}") or {}
                rel = m.get("main_release")
                r = self.web.get(f"https://api.discogs.com/releases/{rel}?token={self.discogs_token}") if rel else None
                for c in ((r or {}).get("extraartists") or [])[:40]:
                    name = re.sub(r"\s*\(\d+\)$", "", c.get("name", "")).strip()   # "Name (2)" -> "Name"
                    if name and T.norm(name) != T.norm(artist):
                        self.kb.link(artist, name, c.get("role", ""), "Discogs", hit.get("title", ""))
            except Exception:
                pass
        return tags, year

    # ---------------- all at once
    def _artist_parts(self, name):
        """What every source says about an artist: [(source, {tag: count})]."""
        parts = []
        wd = self.wikidata(name)
        if wd:
            if wd["genres"]:
                parts.append(("Wikidata (artist)", {g: 1 for g in wd["genres"]}))
            if wd["mbid"]:
                lb = self.listenbrainz_tags(wd["mbid"])
                if lb:
                    parts.append(("ListenBrainz (artist)", lb))
            if wd["wiki"]:
                g = self.wiki_genres(wd["wiki"])
                if g:
                    parts.append(("Wikipedia (artist)", {x: len(g) - i for i, x in enumerate(g)}))
        lf = self.lastfm("artist.gettoptags", artist=name)
        if lf:
            parts.append(("Last.fm (artist)", lf))
        return parts, wd

    @staticmethod
    def merge(parts):
        """Noisy-OR: each source that names a tag raises it; agreement counts for more than one loud source."""
        score, by = {}, {}
        for source, raw in parts:
            raw = {T.tag_name(t): c for t, c in raw.items()}
            raw.pop("", None)
            if not raw:
                continue
            top = max(raw.values()) or 1
            for t, c in raw.items():
                p = WEIGHT.get(source, .5) * (.45 + .55 * c / top)
                score[t] = 1 - (1 - score.get(t, 0)) * (1 - p)
                by.setdefault(t, []).append(source)
        top = sorted(score.items(), key=lambda x: -x[1])[:14]
        best = top[0][1] if top else 1
        return {t: round(v / best, 3) for t, v in top}, {t: by[t] for t, _ in top}

    def artist(self, name, mbid=None):
        k = "mix-artist:" + T.norm(name)
        if k in self.mem:
            return self.mem[k]
        if self.kb and (hit := self.kb.get(k)):
            self.mem[k] = hit if hit["tags"] else None
            return self.mem[k]
        with ThreadPoolExecutor(2) as ex:
            f_mb = ex.submit(self.mb.artist, name, mbid)
            f_rest = ex.submit(self._artist_parts, name)
            mbr = f_mb.result()
            parts, wd = f_rest.result()
        if mbr and mbr["tags"]:
            parts.append(("MusicBrainz", mbr["tags"]))
        for s, _ in parts:
            self._count(s)
        tags, by = self.merge(parts)
        rec = {"kind": "artist", "name": name, "mbid": (mbr or {}).get("mbid") or (wd or {}).get("mbid", ""),
               "era": (mbr or {}).get("era"), "tags": tags, "sources": by}
        if self.kb and tags:
            self.kb.put(k, "artist", name, rec["mbid"], rec["era"], tags, by)
        self.mem[k] = rec if tags else None
        return self.mem[k]

    def song(self, artist, title):
        k = f"mix-song:{T.norm(artist)}|{T.norm(title)}"
        if k in self.mem:
            return self.mem[k]
        if self.kb and (hit := self.kb.get(k)):
            self.mem[k] = hit
            return hit

        def wiki_song():
            page = self.wiki_page(f'"{title}" {artist} song', title, "song")
            return self.wiki_genres(page, artist)

        def wiki_album():
            album = self.deezer_album(artist, title)
            if not album or T.norm(album) == T.norm(title):
                return [], album
            page = self.wiki_page(f'"{album}" {artist} album', album, "album")
            return self.wiki_genres(page, artist), album

        with ThreadPoolExecutor(6) as ex:
            f_dc = ex.submit(self.discogs, artist, title)
            f_mb = ex.submit(self.mb.song, artist, title)
            f_ws = ex.submit(wiki_song)
            f_wa = ex.submit(wiki_album)
            f_ar = ex.submit(self.artist, artist)
            f_lf = ex.submit(self.lastfm, "track.gettoptags", artist=artist, track=title)
            mbr, ws, (wa, album), ar, lf = f_mb.result(), f_ws.result(), f_wa.result(), f_ar.result(), f_lf.result()
            dc, dc_year = f_dc.result()
        parts = []
        if mbr and mbr["tags"] and mbr.get("kind") == "song" and "not found" not in json.dumps(mbr.get("sources", {})) \
                and "unavailable" not in json.dumps(mbr.get("sources", {})):
            parts.append(("MusicBrainz", mbr["tags"]))
        if ws:
            parts.append(("Wikipedia (song)", {x: len(ws) - i for i, x in enumerate(ws)}))
        if wa:
            parts.append(("Wikipedia (album)", {x: len(wa) - i for i, x in enumerate(wa)}))
        if lf:
            parts.append(("Last.fm (song)", lf))
        if dc:
            parts.append(("Discogs (album)", dc))
        for s, _ in parts:
            self._count(s)
        if ar:                                           # the artist's merged tags, at the artist's lighter weight
            parts.append(("ListenBrainz (artist)", {t: v for t, v in ar["tags"].items()}))
        tags, by = self.merge(parts)
        if ar:                                           # say which sources the artist's tags came from
            for t in by:
                by[t] = [s for s in by[t] if s != "ListenBrainz (artist)"] + \
                        (sorted(set(ar["sources"].get(t, []))) if "ListenBrainz (artist)" in by[t] else [])
        era = (mbr or {}).get("era") or dc_year or (ar or {}).get("era")
        rec = {"kind": "song", "name": f"{artist} — {title}", "mbid": (mbr or {}).get("mbid", ""), "era": era,
               "tags": tags, "sources": by, "album": album}
        if self.kb and tags:
            self.kb.put(k, "song", rec["name"], rec["mbid"], era, tags, by)
        self.mem[k] = rec if tags else None
        return self.mem[k]

    def summary(self):
        return ", ".join(f"{s} {n}" for s, n in sorted(self.used.items(), key=lambda x: -x[1]))
