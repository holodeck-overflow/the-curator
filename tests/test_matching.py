"""python3 tests/test_matching.py"""
import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
import matching as M
bad = 0


def yes(got, want, what):
    global bad
    ok = got == want
    bad += not ok
    print("ok   " if ok else "FAIL ", what, "" if ok else f"-> {got}")


# (artist, title, length, channel, upload name, length, strict, should it be taken?)
J = [
    ("Holy Motors", "Into Flames", 95, "Rammstein Official", "Rammstein - Feuer Frei! (Official Video)", 196, 1, 0),
    ("Holy Motors", "Into Flames", 95, "Holy Motors - Topic", "Into Flames", 96, 1, 1),
    ("Holy Motors", "Lonesome Sinner", 200, "JustinBieberVEVO", "Justin Bieber - Holy ft. Chance The Rapper", 212, 1, 0),
    ("Holy Motors", "Under My Tongue", 220, "Holy Motors - Topic", "Tough Crush", 222, 1, 0),
    ("Holy Motors", "Last Ones", 230, "Holy Motors", "Holy Motors - Tallinna täna õhtul", 230, 1, 0),
    ("Justin Bieber", "Holy", 212, "Holy Motors", "Holy Motors - Tough Crush", 212, 1, 0),
    ("Herman Düne", "This Summer", 0, "Herman Dune", "Herman Dune - I Wish That I Could See You Soon", 190, 0, 0),
    ("Herman Düne", "This Summer", 0, "some fan", "Herman Dune - This Summer", 190, 0, 1),
    ("Beyoncé", "Halo", 261, "BeyoncéVEVO", "Beyoncé - Halo", 264, 1, 1),
    ("Beyonce", "Halo", 261, "beyonceVEVO", "Beyoncé - Halo (Official Video)", 264, 1, 1),
    ("Nancy Sinatra & Lee Hazlewood", "Some Velvet Morning", 0, "Lee Hazlewood - Topic", "Some Velvet Morning", 220, 0, 1),
    ("Jacques Brel", "Ne me quitte pas", 0, "Jacques Brel Officiel", "Jacques Brel - Ne me quitte pas (Official Lyric Video)", 230, 0, 1),
    ("Jacques Brel", "Ne me quitte pas", 0, "Nina Simone", "Nina Simone - Ne me quitte pas (Jacques Brel cover)", 215, 0, 0),
    ("Julee Cruise", "Falling", 320, "Julee Cruise - Topic", "Falling Down", 321, 1, 0),
    ("Julee Cruise", "Falling", 320, "Julee Cruise - Topic", "Falling (2020 Remaster)", 321, 1, 1),
    ("Air", "All I Need", 268, "Radiohead", "Radiohead - All I Need", 228, 0, 0),
    ("Del Shannon", "Runaway", 0, "x", "Del Shannon - Runaway (karaoke)", 140, 0, 0),
    ("Дельфин", "Весна", 0, "Дельфин - Topic", "Весна", 240, 0, 1),
    ("Portishead", "Roads", 303, "Portishead", "Portishead - Roads (Live)", 330, 1, 0),
    ("The Crickets", "It Doesn't Matter Anymore", 0, "The Crickets - Topic", "It Doesn’t Matter Anymore", 125, 0, 1),
    ("Tindersticks", "Tiny Tears", 340, "Tindersticks", "Tindersticks - Tiny Tears (full album)", 340, 1, 0),
    ("Sade", "Kiss of Life", 0, "Sade", "Sade - Kiss Of Life - Official - 1993", 250, 0, 1),
    ("Vangelis", "Blade Runner Blues", 533, "Vangelis - Topic", "Blade Runner Blues", 534, 1, 1),
    ("AC/DC", "T.N.T.", 214, "AC/DC - Topic", "T.N.T.", 215, 1, 1),
    ("Lana Del Rey", "Let the Light In (feat. Father John Misty)", 278, "Lana Del Rey - Topic", "Let The Light In", 279, 1, 1),
]
for a, t, s, c, n, d, strict, want in J:
    cost, why = M.judge(a, t, s, c, n, d, bool(strict))
    yes(not why, bool(want), f"{a} — {t}  <-  {c}: {n}  ({why or 'taken'})")
best = M.rank("Holy Motors", "Into Flames", 95, [("a" * 11, "Rammstein", "Rammstein - Feuer Frei!", 196), ("b" * 11, "fan", "Holy Motors Into Flames", 99), ("c" * 11, "Holy Motors - Topic", "Into Flames", 95)])
yes([r[0][0] for r in best if not r[5]], ["c", "b"], "the record's own upload comes first, the wrong song is left out")
T = [("Holy Motors — Into Flames", {"title": "Feuer Frei!", "artist": "Rammstein", "music": True}, "wrong"),
     ("Holy Motors — Last Ones", {"title": "Holy Motors - Tallinna täna õhtul", "artist": "Holy Motors", "music": False}, "wrong"),
     ("Martina Topley-Bird — Overcome", {"title": "Overcome", "artist": "Tricky", "music": True}, "maybe"),
     ("Vangelis — Blade Runner Blues", {"title": "Vangelis - Blade Runner Blues", "artist": "someone", "music": False}, ""),
     ("Sade — Kiss Of Life - Official - 1993", {"title": "Kiss of Life", "artist": "Sade", "music": True}, ""),
     ("Unknown", {"title": "x"}, "")]
for label, tags, want in T:
    yes(M.looks_wrong(label, tags)[0], want, f"file check: {label}")
yes(M.fold("Beyoncé"), M.fold("BEYONCE"), "accents")
print("\nAll passed" if not bad else f"\n{bad} FAILED")
