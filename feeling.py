"""Generating from how you feel.

A feeling is typed in plain words ("rainy, late night, a bit heartbroken") and read into tags the Curator
already knows: tags from its knowledge base, the same ones your threads are made of. The local AI, when it
is set up, does the reading, but it can only choose from those known tags, so it can't make one up. Without
it, a small list of everyday words does the same job.
"""
import json
import re

# everyday words -> tags music sources actually use (MusicBrainz, Last.fm, Wikipedia genres)
WORDS = {
    "sad": ["melancholic", "melancholy", "sad", "slowcore", "sadcore"],
    "melancholy": ["melancholic", "melancholy"], "melancholic": ["melancholic", "melancholy"],
    "heartbroken": ["melancholic", "sad", "torch song", "breakup"], "heartbreak": ["melancholic", "sad", "torch song", "breakup"],
    "lonely": ["melancholic", "lonely", "slowcore"], "blue": ["melancholic", "blues", "torch song"],
    "happy": ["upbeat", "feel good", "happy", "sunshine pop"], "joy": ["upbeat", "feel good", "euphoric"],
    "euphoric": ["euphoric", "uplifting", "dance"], "uplifting": ["uplifting", "euphoric"],
    "calm": ["calm", "mellow", "ambient", "chill"], "chill": ["chill", "chillout", "mellow", "downtempo"],
    "relaxed": ["chill", "mellow", "relaxing"], "mellow": ["mellow", "soft rock", "chill"],
    "sleepy": ["ambient", "dream pop", "lullaby", "calm"], "tired": ["slowcore", "ambient", "mellow"],
    "dreamy": ["dream pop", "dreamy", "ethereal", "shoegaze"], "ethereal": ["ethereal", "dream pop", "ambient"],
    "hazy": ["dream pop", "shoegaze", "psychedelic"], "floating": ["ambient", "dream pop", "ethereal"],
    "night": ["nocturnal", "late night", "night", "noir"], "late": ["late night", "nocturnal"],
    "midnight": ["nocturnal", "late night", "noir"], "3am": ["late night", "nocturnal", "slowcore"],
    "rain": ["rainy", "melancholic", "dream pop"], "rainy": ["rainy", "melancholic"],
    "dark": ["dark", "noir", "gothic", "darkwave"], "moody": ["moody", "atmospheric", "noir"],
    "eerie": ["eerie", "haunting", "dark ambient"], "haunting": ["haunting", "atmospheric", "ethereal"],
    "angry": ["aggressive", "punk", "noise rock", "angry"], "energetic": ["energetic", "upbeat", "dance"],
    "dance": ["dance", "disco", "danceable"], "party": ["party", "dance", "disco"],
    "romantic": ["romantic", "love", "love songs", "soul"], "love": ["love", "romantic", "love songs"],
    "sexy": ["sensual", "sexy", "slow jams"], "sensual": ["sensual", "slow jams"],
    "nostalgic": ["nostalgic", "nostalgia", "oldies"], "nostalgia": ["nostalgic", "nostalgia"],
    "summer": ["summer", "sunshine pop", "surf"], "sunny": ["sunshine pop", "summer", "feel good"],
    "winter": ["winter", "cold", "atmospheric"], "cold": ["cold", "cold wave", "minimal"],
    "cinematic": ["cinematic", "soundtrack", "film score", "orchestral"], "epic": ["epic", "cinematic", "orchestral"],
    "focus": ["instrumental", "ambient", "minimal"], "study": ["instrumental", "ambient", "lo-fi"],
    "drive": ["driving", "road trip", "synthwave"], "driving": ["driving", "road trip"],
    "lush": ["lush", "orchestral pop", "baroque pop"], "strange": ["experimental", "weird", "avant-garde"],
    "weird": ["experimental", "weird", "avant-garde"], "spacey": ["space rock", "spacey", "ambient", "psychedelic"],
    "space": ["space rock", "spacey", "space age pop"], "western": ["western", "spaghetti western", "americana"],
    "desert": ["desert rock", "western", "americana"], "lofi": ["lo-fi"], "lo-fi": ["lo-fi"],
}
STOP = set("a an and the i im i'm am feel feeling feels like kind of bit little very so really something some "
           "music songs song want need for to in on at with my me it its it's more less mood today now tonight vibe vibes".split())


def words(text):
    return [w for w in re.findall(r"[a-z0-9][a-z0-9'\-]*", (text or "").lower()) if w not in STOP]


def looks_like_song(text):
    """'Artist — Title', 'Artist - Title' or a link: a song, not a feeling."""
    t = (text or "").strip()
    return bool(re.search(r"https?://|youtu", t) or re.search(r"\S\s+[—–-]\s+\S", t))


def vocabulary(kb):
    """Every tag the Curator knows, with how many songs and artists carry it."""
    counts = {}
    with kb.lock:
        rows = kb.db.execute("SELECT tags FROM facts").fetchall()
    for (tags,) in rows:
        try:
            for t in json.loads(tags or "{}"):
                if kb.clean is None or kb.clean(t):
                    counts[t] = counts.get(t, 0) + 1
        except ValueError:
            pass
    return counts


def by_words(text, vocab):
    """The quick reading: typed words and their everyday meanings, kept only where the Curator knows the tag."""
    ws = words(text)
    phrase = " ".join(ws)
    out = []

    def add(t):
        if t not in out and (not vocab or t in vocab):
            out.append(t)
    for t in sorted(vocab, key=lambda t: -len(t)):          # whole known tags typed as they are ("dream pop")
        if len(t) > 2 and re.search(r"(^|\s)" + re.escape(t) + r"($|\s)", phrase):
            add(t)
    for w in ws:
        for t in WORDS.get(w, []) + WORDS.get(w.rstrip("y"), []):
            add(t)
        if w in vocab:
            add(w)
    return out[:5]


SCHEMA_NOTE = "Choose the tags that best describe music for this feeling. Use only tags from the list."


def by_ai(ai, text, vocab):
    """The local model reads the feeling, choosing only from tags the Curator knows (a grammar holds it to them)."""
    known = sorted(vocab, key=lambda t: -vocab[t])[:400]
    if not known:
        return []
    schema = {"type": "object", "required": ["tags"], "properties": {
        "tags": {"type": "array", "minItems": 1, "maxItems": 4, "items": {"type": "string", "enum": known}}}}
    ans = ai.chat("You match a listener's feeling to music tags. Answer only with the JSON asked for.",
                  f'Feeling: "{text}"\n{SCHEMA_NOTE}\nTags: ' + ", ".join(known), schema, max_tokens=120, temperature=.2)
    out = []
    for t in ans.get("tags") or []:
        if t in vocab and t not in out:
            out.append(t)
    return out


def read(text, vocab, ai=None):
    """{"tags", "by"}: the AI's reading when it's set up, else the quick one."""
    if ai is not None:
        try:
            tags = by_ai(ai, text, vocab)
            if tags:
                return {"tags": tags, "by": "ai"}
        except Exception:
            pass
    return {"tags": by_words(text, vocab), "by": "words"}


def seeds(tags, kb, yours=()):
    """Songs to start a feeling's signal from, best first: your own songs that carry the most of these tags,
    then any song the Curator knows. yours: labels 'Artist — Title' from your playlists, most loved first."""
    want = set(tags)
    if not want:
        return []
    mine = {l.lower(): i for i, l in enumerate(yours)}
    found = []
    with kb.lock:
        rows = kb.db.execute("SELECT kind, name, tags FROM facts WHERE kind IN ('song', 'artist')").fetchall()
    arts = {}
    for kind, name, tg in rows:
        try:
            tg = json.loads(tg or "{}")
        except ValueError:
            continue
        s = sum(v for t, v in tg.items() if t in want)
        if s <= 0:
            continue
        if kind == "artist":
            arts[name.lower()] = (name, s)
        else:
            found.append((name, s))
    for label in yours:                     # your songs whose artist carries the feeling count too
        a = label.split(" — ")[0].lower()
        if a in arts:
            found.append((label, arts[a][1] * .8))
    best = {}
    for name, s in found:
        k = name.lower()
        bonus = 1.5 if k in mine else 0
        best[k] = max(best.get(k, (0, name))[0], s + bonus), name
    songs = [n for _, n in sorted(best.values(), key=lambda x: -x[0])]
    return songs + [n for n, _ in sorted(arts.values(), key=lambda x: -x[1])[:10]]


def thread(tags, text):
    """A thread made of the feeling, for the engine to follow beside the ones it learned from you."""
    return {"name": ", ".join(tags[:2]), "tags": [(t, 1.0) for t in tags], "anchor": f'how you feel ("{text}")' if text else "how you feel",
            "anchor_why": "", "anchors": [], "weight": 1e9, "era": None, "lean": True}
