"""python3 tests/test_right_song.py  (no internet needed: YouTube and the music catalogue are stand-ins)"""
import json, os, struct, sys, tempfile, time
from pathlib import Path
T = Path(tempfile.mkdtemp(prefix="curator-right-"))
os.environ.update(CURATOR_DATA=str(T), HOME=str(T), CURATOR_APP="1")
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
import server as S, store
bad = 0


def check(what, ok, more=""):
    global bad
    bad += not ok
    print("ok   " if ok else "FAIL ", what, "" if ok else more)


def box(k, d):
    return struct.pack(">I", len(d) + 8) + k + d


def m4a(title, artist, secs):
    tag = lambda k, v: box(k, box(b"data", b"\0\0\0\1\0\0\0\0" + v.encode()))
    ilst = box(b"ilst", tag(b"\xa9nam", title) + tag(b"\xa9ART", artist) + tag(b"\xa9alb", "x"))
    mvhd = box(b"mvhd", b"\0" * 12 + struct.pack(">II", 1000, int(secs * 1000)) + b"\0" * 12)
    return box(b"ftyp", b"M4A \0\0\0\0") + box(b"mdat", b"x" * 50000) + box(b"moov", mvhd + box(b"udta", box(b"meta", b"\0\0\0\0" + ilst)))


lib = S.library(); alb = lib / "Albums/Holy Motors/Heavens Night (2021)"; pl = lib / "Mine 001"
alb.mkdir(parents=True); pl.mkdir(parents=True); S.SIGNALS.mkdir(parents=True, exist_ok=True)
W, R, G, N = "wrongwrong1", "rightright1", "goodgoodgo1", "nowherenow1"
(alb / f"01 Into Flames [{W}].m4a").write_bytes(m4a("Feuer Frei!", "Rammstein", 196))
(pl / f"Sade — Smooth Operator [{G}].m4a").write_bytes(m4a("Smooth Operator", "Sade", 258))
(pl / f"Rare — Unfindable [{N}].m4a").write_bytes(m4a("Something Else", "Nobody", 200))
(alb / "album.json").write_text(json.dumps({"deezer": 5, "artist": "Holy Motors", "title": "Heaven's Night", "year": "2021", "tracks": [
    {"n": 1, "title": "Into Flames", "artist": "Holy Motors", "duration": 95, "id": W, "sure": False}]}))
rows = "\n".join(f"| {i} | [{l}](https://www.youtube.com/watch?v={v}) | 0.5 |  | love | w |" for i, (l, v) in enumerate([("Sade — Smooth Operator", G), ("Rare — Unfindable", N), ("Holy Motors — Into Flames", W)], 1))
note = S.SIGNALS / "Mine 001.md"
note.write_text(f'---\ntype: signal\nuid: u1\ntitle: Mine 001\nsignal: 1\ncreated: 2026-12-01T10:00:00\nsource: "Holy Motors — Into Flames"\nsource_id: {W}\ntags:\n  - music\n---\n\n# Mine 001\n\n**Source:** [Holy Motors — Into Flames](https://www.youtube.com/watch?v={W})\n\n## Signal\n\n| # | Track | Curator | You | Feel | Why |\n|---|---|---|---|---|---|\n{rows}\n\n## Your notes\n')


class D:
    data = lambda s, *a, **k: []
    get = lambda s, u: {"data": []}


S.dz = lambda: D()
S.find_ytdlp = lambda: "yes"
S.internet = lambda: True
S.yt_candidates = lambda q, n=5: ([(W, "Rammstein Official", "Rammstein - Feuer Frei! (Official Video)", 196), (R, "Holy Motors - Topic", "Into Flames", 96)] if "Flames" in q
                                  else [("somethinge1", "Nobody", "Not it at all", 100)])
works = [True]


def fake_download(vid, label, folder):
    if not works[0]:
        return False, "Video unavailable"
    d = lib / folder; d.mkdir(parents=True, exist_ok=True)
    a, t = S.matching.split_label(label if " — " in label else "Holy Motors — " + label[3:])
    (d / f"{S.safe_file(label)} [{vid}].m4a").write_bytes(m4a(t, a, 96))
    return True, ""


S.download_one = fake_download
w = S.wrong_songs()
check("finds the two wrong ones and nothing else", sorted({x["id"] for x in w}) == sorted([W, N]), w)
check("they lead Library health", S.library_health()["items"][0]["kind"] == "wrong")
S.start_workers()
fixed, lost = S.fix_wrong([x for x in w if x["kind"] == "wrong"])
time.sleep(1.5)
text = note.read_text()
check("the right one is linked in the playlist, as its seed, and in the album", W not in text and text.count(R) >= 3 and json.loads((alb / "album.json").read_text())["tracks"][0]["id"] == R, text)
check("its heart is kept", "love" in next(l for l in text.splitlines() if "| 3 |" in l))
check("the right file is here and the wrong one is gone", R in S.local_files() and W not in S.local_files(), list(S.local_files()))
check("one YouTube doesn't have stays as it is", "Rare — Unfindable" in lost and N in S.local_files() and N in text, lost)
check("and isn't tried by itself again", all(x.get("tried") for x in S.wrong_songs()))
S.right_song({"id": N, "label": "Rare — Unfindable", "ok": True})
check("\"it's the right song\" is remembered", not S.wrong_songs())
try:
    S.resolve_track("Rare — Unfindable"); check("adding by name refuses a stranger", False)
except ValueError as e:
    check("adding by name refuses a stranger", "exact song" in str(e), str(e))
check("typed the other way round", S.resolve_track("Into Flames - Holy Motors")[1] == "Holy Motors — Into Flames")
check("an album track nobody has is left empty", S.match_track("Holy Motors", "Lonesome Sinner", 200) == (None, False))
works[0] = False
r = S.right_song({"id": G, "label": "Sade — Smooth Operator", "new": "https://youtu.be/brandnewone"}); time.sleep(1)
check("a failed download keeps the old file", G in S.local_files(), r)
print("\nAll passed" if not bad else f"\n{bad} FAILED")
os._exit(bool(bad))
