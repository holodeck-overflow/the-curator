"""The Curator's knowledge base: what it has learned about songs and artists, with where each fact came from.

One small SQLite file beside the curator (kb.sqlite). Facts are reused for 90 days, so the curator works
offline from everything it has looked up before, and a failed lookup is never saved as "nothing known".
Later sources (Last.fm, Discogs, ListenBrainz, Wikidata, your own audio) add to the same records.
"""
import json
import sqlite3
import threading
import time
from pathlib import Path

FRESH = 90 * 86400


class KB:
    def __init__(self, path, clean=None):
        self.path = Path(path)
        self.clean = clean                    # tag -> keep it? (threads.tag_name)
        self.lock = threading.Lock()
        self.db = sqlite3.connect(str(self.path), check_same_thread=False)
        self.db.execute("""CREATE TABLE IF NOT EXISTS facts (
            key TEXT PRIMARY KEY,      -- 'artist:scott walker' or 'song:scott walker|it s raining today'
            kind TEXT, name TEXT, mbid TEXT, era INTEGER,
            tags TEXT,                 -- {tag: strength 0..1}
            sources TEXT,              -- {tag or field: where it came from}
            updated REAL)""")
        self.db.execute("""CREATE TABLE IF NOT EXISTS links (
            a TEXT, b TEXT, role TEXT, source TEXT, via TEXT,   -- 'Julee Cruise', 'Angelo Badalamenti', 'Arranged By'
            PRIMARY KEY (a, b, role))""")
        self.db.commit()

    def link(self, a, b, role, source, via=""):
        with self.lock:
            self.db.execute("INSERT OR IGNORE INTO links VALUES (?,?,?,?,?)", (a, b, role, source, via))
            self.db.commit()

    def links(self, a):
        with self.lock:
            return self.db.execute("SELECT b, role, source, via FROM links WHERE a=?", (a,)).fetchall()

    def get(self, key, fresh=True):
        with self.lock:
            row = self.db.execute("SELECT kind, name, mbid, era, tags, sources, updated FROM facts WHERE key=?", (key,)).fetchone()
        if not row or (fresh and time.time() - row[6] > FRESH):
            return None
        tags = json.loads(row[4] or "{}")
        if self.clean:                         # tags saved under older rules: drop what now counts as noise
            tags = {t: v for t, v in tags.items() if self.clean(t)}
        return {"kind": row[0], "name": row[1], "mbid": row[2], "era": row[3],
                "tags": tags, "sources": json.loads(row[5] or "{}")}

    def put(self, key, kind, name, mbid, era, tags, sources):
        with self.lock:
            self.db.execute("INSERT OR REPLACE INTO facts VALUES (?,?,?,?,?,?,?,?)",
                            (key, kind, name, mbid, era, json.dumps(tags), json.dumps(sources), time.time()))
            self.db.commit()

    def count(self):
        with self.lock:
            return self.db.execute("SELECT kind, COUNT(*) FROM facts GROUP BY kind").fetchall()
