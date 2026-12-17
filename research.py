"""Internet research for the AI curator: facts from the web, so a small local model doesn't have to
rely on what it remembers.

  Wikipedia      no key   what a song and its artist are: era, style, who they worked with and influenced
  Last.fm        free key what people who play this song also play, and the tags listeners give it
  Brave Search   free key answers to the curator's own questions ("dark 1960s baroque pop ballads like X")

Everything is cached on disk for a week, and every source is optional: with no internet the curator
simply works from what it knows.
"""
import hashlib
import json
import re
import threading
import time
import urllib.error
import urllib.parse
import urllib.request

from net import urlopen
from pathlib import Path

from net import UA  # noqa: E402  (one name, with a contact, for every site)
WEEK = 7 * 86400


class Research:
    def __init__(self, cache_dir, keys=None, fetch=None):
        self.cache = Path(cache_dir)
        self.cache.mkdir(parents=True, exist_ok=True)
        self.keys = keys or {}
        self.fetch = fetch or self._fetch
        self.lock = threading.Lock()
        self.last = 0
        self.read = []                       # what was read, for the note ("Sources")
        self.errors = []
        self.intros = {}                     # artist name -> (page title, opening text), filled in batches

    def _fetch(self, url, headers=None):
        req = urllib.request.Request(url, headers={"User-Agent": UA, **(headers or {})})
        with urlopen(req, timeout=12) as r:
            return json.loads(r.read().decode("utf-8"))

    def get(self, url, headers=None):
        key = self.cache / (hashlib.sha1(url.encode()).hexdigest()[:20] + ".json")
        try:
            if key.is_file() and time.time() - key.stat().st_mtime < WEEK:
                return json.loads(key.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            pass
        with self.lock:                      # gentle: about 5 requests a second at most
            wait = self.last + .2 - time.time()
            if wait > 0:
                time.sleep(wait)
            self.last = time.time()
        data = None
        for attempt in range(3):
            try:
                data = self.fetch(url, headers)
                break
            except urllib.error.HTTPError as e:
                if e.code == 429 and attempt < 2:            # "slow down": wait as asked, then try again
                    time.sleep(min(10, float(e.headers.get("Retry-After") or 2 * (attempt + 1))))
                    continue
                self.errors.append(f"{urllib.parse.urlparse(url).netloc}: {e}")
                return None
            except Exception as e:
                self.errors.append(f"{urllib.parse.urlparse(url).netloc}: {e}")
                return None
        if data is None:
            return None
        try:
            key.write_text(json.dumps(data), encoding="utf-8")
        except OSError:
            pass
        return data

    # ---------------- Wikipedia (no key)
    def wiki_title(self, query):
        d = self.get("https://en.wikipedia.org/w/api.php?" + urllib.parse.urlencode(
            {"action": "query", "list": "search", "srsearch": query, "srlimit": 1, "format": "json"}))
        hits = ((d or {}).get("query") or {}).get("search") or []
        return hits[0]["title"] if hits else ""

    def wiki_text(self, title, chars=900, intro=True, record=True):
        if not title:
            return ""
        q = {"action": "query", "prop": "extracts", "explaintext": 1, "titles": title, "format": "json", "redirects": 1}
        if intro:
            q["exintro"] = 1
        d = self.get("https://en.wikipedia.org/w/api.php?" + urllib.parse.urlencode(q))
        pages = ((d or {}).get("query") or {}).get("pages") or {}
        text = next(iter(pages.values()), {}).get("extract", "") if pages else ""
        text = re.sub(r"==+[^=]+==+", " ", text)              # section headings
        text = re.sub(r"\s+", " ", text).strip()
        if text and record:
            self.read.append(f"Wikipedia: {title}")
        return text[:chars].rsplit(" ", 1)[0] + "…" if len(text) > chars else text

    def about_song(self, artist, title):
        """Only a page that's really about the song: "Title" or "Title (… song)", not an album that shares its name."""
        name = title.lower().split(" (")[0].strip()
        t = self.wiki_title(f"{title} {artist} song")
        tl = t.lower()
        if t and (tl == name or (tl.startswith(name + " (") and "song" in tl)) and "album" not in tl:
            return self.wiki_text(t, 1400, intro=False)
        return ""

    def artist_page(self, artist):
        """The artist's own Wikipedia page: an exact title, or "Name (band)", "Name (singer)" and so on."""
        key = lambda t: re.sub(r"^the\s+", "", t.lower().replace("&", "and")).strip()
        want = key(artist)
        for query in (artist, f"{artist} band", f"{artist} singer"):
            d = self.get("https://en.wikipedia.org/w/api.php?" + urllib.parse.urlencode(
                {"action": "query", "list": "search", "srsearch": query, "srlimit": 6, "format": "json"}))
            for h in ((d or {}).get("query") or {}).get("search") or []:
                t = h["title"]
                base, _, qual = key(t).partition(" (")
                if base == want and (not qual or re.search(r"band|singer|musician|group|duo|rapper|composer|songwriter|artist", qual)):
                    return t
        return ""

    def prefetch(self, artists):
        """The opening of many artists' pages in a few requests: Wikipedia gives up to 20 pages at once.
        Tries each exact name first, then "Name (band)", "Name (singer)" and "Name (musician)" for the rest."""
        todo = [a for a in dict.fromkeys(artists) if a and a not in self.intros]
        for suffix in ("", " (band)", " (singer)", " (musician)"):
            if not todo:
                break
            for i in range(0, len(todo), 20):
                chunk = todo[i:i + 20]
                titles = {f"{a}{suffix}": a for a in chunk}
                d = self.get("https://en.wikipedia.org/w/api.php?" + urllib.parse.urlencode(
                    {"action": "query", "prop": "extracts|pageprops", "exintro": 1, "explaintext": 1, "exlimit": 20,
                     "redirects": 1, "titles": "|".join(titles), "format": "json"}))
                q = (d or {}).get("query") or {}
                alias = {}
                for m in (q.get("normalized") or []) + (q.get("redirects") or []):
                    alias[m["to"]] = alias.get(m["from"], m["from"])
                for page in (q.get("pages") or {}).values():
                    text = page.get("extract") or ""
                    if not text or "disambiguation" in (page.get("pageprops") or {}) or "may refer to" in text[:200]:
                        continue
                    if not re.search(r"\b(singer|band|musician|rapper|duo|group|composer|songwriter|producer|DJ|orchestra|ensemble|artist)\b", text[:500]):
                        continue                            # a page about something else of the same name
                    t = page.get("title")
                    if not t:
                        continue
                    asked = alias.get(t, t)
                    asked = alias.get(asked, asked)
                    name = titles.get(asked)
                    if name:
                        self.intros[name] = (t, re.sub(r"\s+", " ", text).strip())
            todo = [a for a in todo if a not in self.intros]
        for a in todo:
            self.intros[a] = ("", "")

    def about_artist(self, artist, chars=700, record=True):
        if artist not in self.intros:
            self.prefetch([artist])
        t, text = self.intros.get(artist, ("", ""))
        if not text:
            return ""
        if record:
            self.read.append(f"Wikipedia: {t}")
        return text[:chars].rsplit(" ", 1)[0] + "…" if len(text) > chars else text

    def artist_era(self, artist):
        """When an artist's music began, from the opening of their Wikipedia page: the year they formed or
        began, born + 20, or the first decade mentioned. Catalogue dates can't be trusted for this: older
        artists' albums there are mostly later reissues."""
        text = self.about_artist(artist, 1500, record=False)
        if not text:
            return None
        ok = lambda y: 1900 <= y <= time.localtime().tm_year
        # most telling first: when they formed or began; then born + 20; a decade named on the page last,
        # since pages also name decades for an artist's style ("1950s Americana")
        m = re.search(r"\b(?:formed|founded|began|started|debuted|emerged)\b[^.]{0,60}?\b(1[89]\d\d|20\d\d)\b", text)
        if m and ok(int(m.group(1))):
            return int(m.group(1))
        m = re.search(r"\((?:[^()]*?)(1[89]\d\d|20[0-2]\d)\b", text[:400])        # the dates after the name: born
        if m and ok(int(m.group(1)) + 22):
            return int(m.group(1)) + 22
        m = re.search(r"\b(1[89]\d0|20[0-2]0)s\b", text)
        return int(m.group(1)) if m and ok(int(m.group(1))) else None

    # ---------------- Last.fm (free key)
    def lastfm(self, method, **q):
        key = self.keys.get("lastfm")
        if not key:
            return None
        return self.get("https://ws.audioscrobbler.com/2.0/?" + urllib.parse.urlencode(
            {"method": method, "api_key": key, "format": "json", "autocorrect": 1, **q}))

    def similar_tracks(self, artist, title, n=30):
        d = self.lastfm("track.getsimilar", artist=artist, track=title, limit=n)
        out = [(t["artist"]["name"], t["name"], float(t.get("match") or 0))
               for t in ((d or {}).get("similartracks") or {}).get("track", []) if isinstance(t, dict)]
        if out:
            self.read.append("Last.fm: listeners' similar tracks")
        return out

    def tags(self, artist, title):
        d = self.lastfm("track.gettoptags", artist=artist, track=title)
        tags = [t["name"] for t in ((d or {}).get("toptags") or {}).get("tag", [])[:10] if isinstance(t, dict)]
        if not tags:
            d = self.lastfm("artist.gettoptags", artist=artist)
            tags = [t["name"] for t in ((d or {}).get("toptags") or {}).get("tag", [])[:10] if isinstance(t, dict)]
        return tags

    # ---------------- Brave Search (free key)
    def web(self, query, n=4):
        key = self.keys.get("brave")
        if key:
            d = self.get("https://api.search.brave.com/res/v1/web/search?" + urllib.parse.urlencode({"q": query, "count": n}),
                         {"X-Subscription-Token": key, "Accept": "application/json"})
            hits = ((d or {}).get("web") or {}).get("results") or []
            if hits:
                self.read.append(f"Web search: {query}")
            return [f"{h.get('title', '')}: {re.sub('<[^>]+>', '', h.get('description', ''))}" for h in hits[:n]]
        # no key: Wikipedia's own search is the fallback
        d = self.get("https://en.wikipedia.org/w/api.php?" + urllib.parse.urlencode(
            {"action": "query", "list": "search", "srsearch": query, "srlimit": n, "format": "json"}))
        hits = ((d or {}).get("query") or {}).get("search") or []
        if hits:
            self.read.append(f"Wikipedia search: {query}")
        return [f"{h['title']}: {re.sub('<[^>]+>', '', h.get('snippet', ''))}" for h in hits]

    # ---------------- what the curator reads about the seed
    def seed_brief(self, artist, title):
        parts = []
        song = self.about_song(artist, title)
        if song:
            parts.append(f"About the song: {song}")
        who = self.about_artist(artist)
        if who:
            parts.append(f"About {artist}: {who}")
        tags = self.tags(artist, title)
        if tags:
            parts.append("Listeners tag it: " + ", ".join(tags))
        sim = self.similar_tracks(artist, title, 25)
        if sim:
            parts.append("People who play it also play: " + "; ".join(f"{a} — {t}" for a, t, _ in sim[:25]))
        return "\n".join(parts), sim
