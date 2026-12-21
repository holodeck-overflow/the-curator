"""python3 tests/test_story.py"""
import sys
from datetime import datetime, timedelta
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
import story
bad, now = 0, datetime(2026, 12, 21, 22)


def check(what, ok, more=""):
    global bad
    bad += not ok
    print("ok   " if ok else "FAIL ", what, "" if ok else more)


ev = lambda days, h, e, i, lis=0, **k: dict(ts=(now.replace(hour=h) - timedelta(days=days)).isoformat(timespec="seconds"), event=e, id=f"s{i}", label=f"Artist {i % 5} — Song {i}", listened=lis, **k)
log = []
for d in range(20, -1, -1):
    for i in range(d % 7, d % 7 + 4):
        log += [ev(d, 9 if i % 2 else 21, "play", i, 100), ev(d, 9 if i % 2 else 21, "complete", i, 240, at=240)]
log += [ev(0, 20, "louder", 1), ev(0, 20, "rewind", 2, at=130)]
log.sort(key=lambda r: r["ts"])
songs = {f"s{i}": {"label": f"Artist {i % 5} — Song {i}", "feel": "love" if i > 5 else ""} for i in range(30)}
snd = {f"s{i}": {"feat": {"tempo": 184 if i % 2 else 92, "energy": i / 30, "brightness": 1500 + i, "noisiness": .01, "dynamics": .3, "key": "C minor", "keysure": .8}} for i in range(30)}
for p in ("week", "month", "year", "all"):
    s = story.tell(log, p, songs, snd, lambda a, t: {"dream pop": 1, "rock": 1}, {f"s{i}": "far" for i in range(4)}, now)
    if p == "week":
        check("a week is seven days", len(s["days"]) == 7 and s["now"]["plays"] == 28, s["now"])
        check("compared with the week before", s["was"] and s["was"]["plays"] == 28, s["was"])
        check("double time folds to one pulse", s["sound"]["tempo"] == 92, s["sound"])
    check(f"{p}: hours add up", abs(sum(s["hours"]) - s["now"]["minutes"]) <= 12)
check("generic styles are left out", [x["name"] for x in s["styles"]["list"]] == ["dream pop"])
check("signs: came back", any(x["what"] == "returned" for x in s["noticed"]))
check("landing counts only its own picks", s["landing"]["far"]["tried"] == 4 and s["landing"]["close"]["tried"] == 0, s["landing"])
check("the trail pairs a play with how it ended", s["trail"][0]["end"] == "complete", s["trail"][0])
check("nothing played yet", story.tell([], "month", {}, {}, lambda a, t: {}, {}, now)["now"]["plays"] == 0)
print("\nAll passed" if not bad else f"\n{bad} FAILED")
