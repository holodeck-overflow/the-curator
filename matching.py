"""Is this the right song? One set of rules for picking an upload on YouTube, checking a file once it's here, and
going through the library: the title and the artist must both be there, and the length has to be close.
Nothing here goes online.
"""
import difflib
import re
import struct
import unicodedata

LETTERS = str.maketrans({"ø": "o", "ß": "ss", "æ": "ae", "œ": "oe", "ł": "l", "đ": "d", "ð": "d", "þ": "th", "ı": "i", "&": " and ", "$": "s"})
# never the song itself, whatever else matches
FAKE = re.compile(r"\b(cover(ed)?( by)?|karaoke|tribute|8d|sped up|speed up|slowed|reverb|nightcore|reaction|reacts|tutorial|lesson|how to play|"
                  r"piano version|guitar tab|backing track|type beat|mashup|full album|compilation|1 hour|10 hours|loop(ed)?)\b", re.I)
# a different recording of it: only when it was asked for, or nothing else exists
OTHER = re.compile(r"\b(live|remix|rmx|mix|instrumental|acoustic|demo|a ?cappella|session|concert|rehearsal|edit|dub)\b", re.I)
# played somewhere else than on the record, going by what the upload says
STAGE = re.compile(r"\b(live|concert|session|rehearsal|unplugged|tv special|ed sullivan|toppop|top of the pops|soul train|documentary|bbc|acoustic|demo|remix|karaoke|cover)\b", re.I)
# words an upload adds around a title that say nothing about which song it is
PLAIN = set("official video audio lyric lyrics music hd hq 4k 1080p 720p visualizer visualiser visualisation remaster remastered remasterd version "
            "original album single track full song clip videoclip promo mv m v with on screen ost soundtrack from the a an of in and by feat ft featuring "
            "stereo mono vinyl lp ep 45 rpm rip high quality best explicit clean radio edit extended upload topic vevo records digital restored "
            "enhanced upscaled subtitulado sub letra oficial officiel clipe complete new year deluxe bonus long short unofficial fan hi res uhd".split())
PARENS = re.compile(r"[(\[{][^)\]}]*[)\]}]")
FEAT = re.compile(r"\s*[(\[]?\b(?:feat|ft|featuring|with)\b\.?\s+[^)\]]*[)\]]?", re.I)
SPLIT = re.compile(r"\s*(?:,|;|/|&|\+|\bx\b|\band\b|\bwith\b|\bfeat\b\.?|\bft\b\.?|\bfeaturing\b|\bvs\b\.?)\s*", re.I)


def fold(s):
    """Lower case, accents off, punctuation to spaces; letters of every alphabet stay. "Beyoncé" and "Beyonce" are one."""
    s = unicodedata.normalize("NFKD", str(s or "").lower().translate(LETTERS))
    s = "".join(c for c in s if not unicodedata.combining(c)).translate(LETTERS)
    s = re.sub(r"['’`´]", "", s)
    return re.sub(r"[\W_]+", " ", s).strip()


def core(title):
    """A title without its asides: "Falling (2011 Remaster) [feat. X]" -> "falling"."""
    bare = fold(re.split(r"\s+[-–—]\s+(?=[^-–—]*\b(?:remaster|version|edit|mono|stereo|live|mix)\w*)", FEAT.sub("", PARENS.sub(" ", str(title or ""))), flags=re.I)[0])
    return bare or fold(title)


def _has(phrase, text):
    """Is this phrase in that text, as whole words, give or take a letter?"""
    if not phrase:
        return False
    if f" {phrase} " in f" {text} ":
        return True
    if len(phrase) >= 5 and phrase.replace(" ", "") in text.replace(" ", ""):
        return True
    if " and " in phrase:                              # "Bonnie and Clyde", "Bonnie Clyde"
        return _has(phrase.replace(" and ", " "), re.sub(r"\s+", " ", f" {text} ".replace(" and ", " ")).strip())
    want, have = phrase.split(), text.split()
    if len(phrase) < 5:
        return False
    for size in {len(want) - 1, len(want), len(want) + 1}:
        for i in range(0, max(0, len(have) - size) + 1) if size > 0 else ():
            if difflib.SequenceMatcher(None, phrase, " ".join(have[i:i + size])).ratio() >= .88:
                return True
    return False


def _strip(phrase, text):
    return re.sub(r"\s+", " ", f" {text} ".replace(f" {phrase} ", " ", 1)).strip() if phrase else text


def artist_names(artist):
    whole = fold(artist)
    names = [whole] + [fold(a) for a in SPLIT.split(str(artist or "")) if len(fold(a)) > 1]
    out = []
    for n in names:
        n = re.sub(r"^the ", "", n)
        if n and n not in out:
            out.append(n)
    return out


def artist_in(artist, text):
    """The artist, or one of them when several share the song."""
    text = fold(text)
    return any(_has(n, text) for n in artist_names(artist))


def title_in(title, artist, name):
    """(is the title there, how many words are left over that belong to neither)."""
    text = fold(name)
    want = core(title)
    whole = fold(title)
    rest = text
    if not (rest == want or rest == whole):
        for n in artist_names(artist):                 # "Holy Motors - X" isn't the song "Holy"
            cut = _strip(n, rest)
            if _has(want, cut) or not _has(want, rest):
                rest = cut
            elif n != want and n in rest and want in n:
                rest = cut
    if not _has(want, rest):
        first = fold(re.split(r"[,;:]", str(title or ""))[0])       # "Hello Mary Lou, Goodbye Heart" is on many labels as its first half
        if first == want or " " not in first or len(first) < 8 or not _has(first, rest):
            return False, 0
        want = first
    bare = fold(PARENS.sub(" ", FEAT.sub("", str(name or "")))) or text
    for n in artist_names(artist) + [want]:
        bare = _strip(n, bare)
    left = [w for w in bare.split() if w not in PLAIN and w not in whole.split() and not re.fullmatch(r"(19|20)\d\d|\d{1,2}", w)]
    return True, len(left)


def judge(artist, title, seconds, channel, name, dur, strict=True):
    """How well an upload fits: (cost, reason). A reason means it isn't the song; lower costs fit better.
    strict: the length is known for certain (an album's own track list)."""
    want, got = f"{artist} {title}", f"{name}"
    ok, extra = title_in(title, artist, name)
    if not ok:
        return 1e6, "a different title"
    topic = str(channel or "").strip().endswith("- Topic")
    if not artist_in(artist, f"{channel} {name}"):
        return 5e5, "a different artist"
    if FAKE.search(got) and not FAKE.search(want):
        return 4e5, "a cover or an altered copy"
    cost = 0.0
    if OTHER.search(got) and not OTHER.search(want):
        if strict:
            return 3e5, "another recording"
        cost += 45
    if topic and extra:
        return 1e6, "a different title"                # these channels use the song's exact title
    cost += min(extra, 6) * 5
    if seconds and dur:
        off = abs(float(dur) - float(seconds))
        if off > (max(15, .07 * seconds) if strict else max(60, .35 * seconds)):
            return 2e5 + off, "the wrong length"
        cost += off if strict else off * .4
    elif strict and seconds:
        cost += 20
    if not seconds and dur and dur > 1200:
        cost += 40                                     # an album or a mix with the song's name on it
    if topic:
        cost -= 8                                      # YouTube's own copy of the record
    elif re.search(r"\bofficial\b|vevo$", f"{name} {channel}", re.I):
        cost -= 4
    if fold(re.sub(r"\s*-\s*Topic$", "", str(channel or ""))) in artist_names(artist):
        cost -= 4
    return cost, ""


def rank(artist, title, seconds, found, strict=True, exclude=()):
    """[(id, channel, name, seconds, cost, reason)], best first; each upload once."""
    seen, out = set(exclude), []
    for k, (vid, channel, name, dur) in enumerate(found):
        if vid in seen:
            continue
        seen.add(vid)
        cost, why = judge(artist, title, seconds, channel, name, dur, strict)
        out.append((vid, channel, name, dur, cost + k * .2, why))
    out.sort(key=lambda r: r[4])
    return out


def split_label(label):
    """"Artist — Title" -> (artist, title); without a dash the artist is empty."""
    p = re.split(r"\s+[—–-]\s+", str(label or ""), maxsplit=1)
    return (p[0].strip(), p[1].strip()) if len(p) == 2 else ("", str(label or "").strip())


def other_recording(label, title):
    """What the upload says that the song's name doesn't ("Live", "The Ed Sullivan Show"), or ""."""
    m = STAGE.search(str(title or ""))
    return m.group(0) if m and not STAGE.search(label) and not re.search(r"\b" + m.group(0) + r"\b", core(split_label(label)[1]), re.I) else ""


def looks_wrong(label, tags, seconds=0):
    """Compare a file's own title with the song it's meant to be. Returns ("", "") when it fits or can't be told,
    ("wrong", why) when it's another song, ("maybe", why) when only the artist differs."""
    artist, title = split_label(label)
    if not artist or not tags or not tags.get("title"):
        return "", ""
    says = f"{tags.get('artist')} — {tags['title']}" if tags.get("artist") else tags["title"]
    if not title_in(title, artist, tags["title"])[0]:
        if title_in(title, artist, says)[0] or title_in(tags["title"], tags.get("artist") or "", title)[0] and artist_in(artist, says):
            return "", ""
        if not fold(tags["title"]).isascii() and fold(title).isascii() and artist_in(artist, says):
            return "", ""                              # the same title in its own alphabet, most likely
        return "wrong", f"The file is {says}"
    if not artist_in(artist, f"{tags.get('artist') or ''} {tags['title']}") and tags.get("artist"):
        by = tags["artist"] if tags.get("music") else split_label(tags["title"])[0]
        if by and not _has(core(title), fold(by)):
            return "maybe", f"The file is by {by}"
    return "", ""


# ---------------- what an .m4a says about itself
def _boxes(f, start, end):
    pos = start
    while pos + 8 <= end:
        f.seek(pos)
        head = f.read(8)
        if len(head) < 8:
            return
        size, kind, skip = struct.unpack(">I", head[:4])[0], head[4:], 8
        if size == 1:
            size, skip = struct.unpack(">Q", f.read(8))[0], 16
        elif size == 0:
            size = end - pos
        if size < skip:
            return
        yield kind, pos + skip, min(pos + size, end)
        pos += size


def file_tags(path):
    """{"title", "artist", "music", "seconds"} from an .m4a, or {} when it says nothing. "music" is set when the artist is
    a real credit (YouTube knows the record), not just whoever uploaded it."""
    out = {}
    try:
        with open(path, "rb") as f:
            f.seek(0, 2)
            whole = f.tell()

            def find(kind, a, b):
                return next(((x, y) for k, x, y in _boxes(f, a, b) if k == kind), None)
            moov = find(b"moov", 0, whole)
            if not moov:
                return {}
            mvhd = find(b"mvhd", *moov)
            if mvhd:
                f.seek(mvhd[0])
                d = f.read(32)
                scale, length = struct.unpack(">IQ", d[20:32]) if d[0] == 1 else struct.unpack(">II", d[12:20])
                if scale and length and length < 2 ** 32 - 1:
                    out["seconds"] = round(length / scale, 1)
            udta = find(b"udta", *moov)
            meta = udta and find(b"meta", *udta)
            ilst = meta and find(b"ilst", meta[0] + 4, meta[1])
            for k, a, b in _boxes(f, *ilst) if ilst else ():
                name = {b"\xa9nam": "title", b"\xa9ART": "artist", b"\xa9alb": "album"}.get(k)
                data = name and find(b"data", a, b)
                if data:
                    f.seek(data[0] + 8)
                    out[name] = f.read(min(data[1] - data[0] - 8, 2000)).decode("utf-8", "replace").strip()
    except (OSError, struct.error, ValueError):
        return {}
    out["music"] = bool(out.pop("album", ""))
    return out
