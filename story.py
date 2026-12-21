"""Your listening, told back to you: what you played, how those songs sound (from the audio engine), and what the
Curator took from it. Everything here is worked out from the listening log and the engine's own measurements;
nothing is guessed, and a part with too little behind it is left out.
"""
from collections import Counter, defaultdict
from datetime import datetime, timedelta

from sound import cosine

PLAIN = {"rock", "pop", "indie", "alternative", "alternative rock", "indie rock", "indie pop", "singer songwriter", "misc", "lyricist",
         "classic pop and rock", "pop rock", "experimental", "electronic", "folk", "4ad", "oldies", "classic rock", "ballad", "vocal", "american", "british"}
ENDS = ("complete", "leave", "next", "skip")
# name, its two ends, and the words for "more" and "less" than the library
AXES = (("tempo", "slow", "fast", "faster", "slower"), ("energy", "calm", "intense", "more intense", "calmer"),
        ("brightness", "dark", "bright", "brighter in tone", "darker in tone"), ("noisiness", "smooth", "rough", "rougher", "smoother"),
        ("dynamics", "steady", "swelling", "more swelling", "steadier"))


def when(r):
    try:
        return datetime.fromisoformat(r.get("ts", ""))
    except ValueError:
        return None


def bounds(period, now):
    day = now.replace(hour=0, minute=0, second=0, microsecond=0)
    if period == "week":
        return day - timedelta(days=6), day - timedelta(days=13)
    if period == "month":
        a = day.replace(day=1)
        return a, (a - timedelta(days=1)).replace(day=1)
    if period == "year":
        a = day.replace(month=1, day=1)
        return a, a.replace(year=a.year - 1)
    return None, None


def beat(t):
    """A listener's tempo: the measurement often lands on double or half time."""
    while t > 150:
        t /= 2
    while 0 < t < 55:
        t *= 2
    return t


def part(h):
    return "mornings" if 5 <= h < 12 else "afternoons" if h < 17 and h >= 12 else "evenings" if 17 <= h < 22 else "nights"


def percentile(sorted_vals, v):
    lo = sum(x < v for x in sorted_vals)
    return 100 * (lo + .5 * sum(x == v for x in sorted_vals)) / len(sorted_vals)


def totals(rows):
    plays = [r for _, r in rows if r.get("event") == "play"]
    ends = [r for _, r in rows if r.get("event") in ENDS]
    return {"plays": len(plays), "minutes": round(sum(r.get("listened") or 0 for r in ends) / 60),
            "songs": len({r.get("label") for r in plays}), "artists": len({r["label"].split(" — ")[0] for r in plays if " — " in r.get("label", "")}),
            "days": len({t.date() for t, r in rows if r.get("event") == "play"})}


def tell(listens, period, songs, sounds, tags_of, picks, now=None):
    """listens: the log. songs: {id: {"label", "feel"}} in your playlists and albums now. sounds: the audio engine's
    store. tags_of(artist, title): {style: strength}. picks: {id: distance band} for songs the Curator chose."""
    now = now or datetime.now()
    start, before = bounds(period, now)
    log = [(t, r) for t, r in ((when(r), r) for r in listens) if t]
    log.sort(key=lambda x: x[0])
    rows = [(t, r) for t, r in log if start is None or t >= start]
    out = {"period": period, "now": totals(rows), "was": None, "since": log[0][0].isoformat() if log else ""}
    if start and log and log[0][0] <= before + timedelta(days=1):       # only against a stretch that was there in full
        same = now - start
        out["was"] = totals([(t, r) for t, r in log if before <= t < min(start, before + same)])
    # a file that turned out to be another song and was swapped: its plays are still yours, but it isn't evidence about this song
    live = {s["label"] for s in songs.values()}
    real = lambda r: r.get("id") in songs or r.get("label") not in live
    ends = [(t, r) for t, r in rows if r.get("event") in ENDS and (r.get("listened") or 0) > 0]

    # ---- when
    per_day, per_hour = defaultdict(float), [0.0] * 24
    for t, r in ends:
        per_day[t.date()] += r["listened"] / 60
        per_hour[t.hour] += r["listened"] / 60
    if period in ("week", "month"):
        first = max(start, log[0][0]).date() if log and period == "month" else start.date()      # not a row of empty days from before you had it
        out["days"] = [{"at": (first + timedelta(days=i)).isoformat(), "min": round(per_day.get(first + timedelta(days=i), 0))}
                       for i in range((now.date() - first).days + 1)]
    elif per_day:
        first = min(per_day) - timedelta(days=min(per_day).weekday())
        weeks = defaultdict(float)
        for d, m in per_day.items():
            weeks[(d - first).days // 7] += m
        out["days"] = [{"at": (first + timedelta(days=7 * i)).isoformat(), "week": True, "min": round(weeks.get(i, 0))} for i in range((now.date() - first).days // 7 + 1)][-52:]
    else:
        out["days"] = []
    out["hours"] = [round(x) for x in per_hour]

    # ---- what
    by_song = {}
    for t, r in rows:
        l = r.get("label") or ""
        if not l or not real(r):
            continue
        s = by_song.setdefault(l, {"label": l, "id": r.get("id"), "plays": 0, "done": 0, "min": 0.0, "early": 0, "louder": 0, "back": [], "visits": []})
        if r.get("id") in songs:
            s["id"] = r["id"]
        e = r.get("event")
        s["plays"] += e == "play"
        s["done"] += e == "complete"
        s["louder"] += e == "louder"
        s["min"] += (r.get("listened") or 0) / 60 if e in ENDS else 0
        s["early"] += e in ("skip", "next") and (r.get("listened") or 0) < 30
        if e == "rewind" and r.get("at") is not None:
            s["back"].append(int(r["at"]))
        if e == "play":
            s["visits"].append(t)
    ranked = sorted((s for s in by_song.values() if s["plays"]), key=lambda s: (-s["plays"], -s["min"]))
    out["top"] = [{"id": s["id"], "label": s["label"], "plays": s["plays"], "min": round(s["min"])} for s in ranked[:6]]
    art = {}
    for s in by_song.values():
        a, _, b = s["label"].partition(" — ")
        if b and s["plays"]:
            x = art.setdefault(a, {"name": a, "plays": 0, "min": 0.0, "songs": 0})
            x["plays"] += s["plays"]; x["min"] += s["min"]; x["songs"] += 1
    out["artists"] = [dict(a, min=round(a["min"])) for a in sorted(art.values(), key=lambda a: (-a["min"], -a["plays"]))[:6]]
    if start and log and log[0][0] < start - timedelta(days=3):
        known = {r["label"].split(" — ")[0] for t, r in log if t < start and r.get("event") == "play" and " — " in r.get("label", "")}
        out["fresh"] = [a["name"] for a in sorted(art.values(), key=lambda a: -a["min"]) if a["name"] not in known][:6]
    styles, known_min, all_min = Counter(), 0.0, 0.0
    for s in by_song.values():
        a, _, b = s["label"].partition(" — ")
        tags = {k: v for k, v in (tags_of(a, b) or {}).items() if k not in PLAIN and v >= .4} if b else {}
        all_min += s["min"]
        if tags:
            known_min += s["min"]
            for k, v in sorted(tags.items(), key=lambda x: -x[1])[:5]:
                styles[k] += s["min"] * v
    if known_min > 20 and styles:
        best = styles.most_common(1)[0][1]
        out["styles"] = {"list": [{"name": k, "share": round(v / best, 2)} for k, v in styles.most_common(6)], "covers": round(100 * known_min / all_min)}

    # ---- how it sounds
    lib = [sounds[i]["feat"] for i in songs if (sounds.get(i) or {}).get("feat")]
    heard = [(s, sounds[s["id"]]) for s in by_song.values() if s["min"] > .5 and s["id"] in songs and (sounds.get(s["id"]) or {}).get("feat")]
    if len(lib) >= 12 and len(heard) >= 5:
        val = lambda f, k: beat(f[k]) if k == "tempo" else f[k]
        col = {k: sorted(val(f, k) for f in lib if f.get(k) is not None) for k, *_ in AXES}
        w = sum(s["min"] for s, _ in heard)
        # the songs you kept (hearts, thumbs, coming back, turning up), against everything you have
        kept = [sounds[s["id"]]["feat"] for s, _ in heard if (songs[s["id"]].get("feel") in ("love", "up")) or s["louder"]
                or any((b - a).total_seconds() >= 20 * 3600 for a, b in zip(s["visits"], s["visits"][1:]))]
        snd = {"songs": len(heard), "library": len(lib), "kept": len(kept), "axes": [], "lean": []}
        if len(kept) >= 6:
            axes = []
            for k, lo, hi, m, l in AXES:
                at = [percentile(col[k], val(f, k)) for f in kept]
                mu = sum(at) / len(at)
                err = (sum((x - mu) ** 2 for x in at) / (len(at) - 1) / len(at)) ** .5
                axes.append({"key": k, "at": round(mu), "sure": abs(mu - 50) > max(5, 1.6 * err), "say": m if mu > 50 else l})
            snd["axes"] = [{k: a[k] for k in ("key", "at", "sure")} for a in axes]
            snd["lean"] = [a["say"] for a in sorted((a for a in axes if a["sure"]), key=lambda a: -abs(a["at"] - 50))[:2]]
        beats = sorted((beat(x["feat"]["tempo"]), s["min"]) for s, x in heard)
        run = 0
        for b, m in beats:
            run += m
            if run >= w / 2:
                snd["tempo"] = round(b); break
        sure = [(s, x["feat"]) for s, x in heard if x["feat"].get("keysure", 0) >= .65]
        sm = sum(s["min"] for s, _ in sure)
        if sm > w * .4:
            snd["minor"] = round(100 * sum(s["min"] for s, f in sure if f["key"].endswith("minor")) / sm)
        deep = [(s, x["clap"]) for s, x in heard if x.get("clap")]
        if len(deep) >= 8:
            dim = len(deep[0][1]); tot = sum(s["min"] for s, _ in deep)
            mid = [sum(s["min"] * v[i] for s, v in deep) / tot for i in range(dim)]
            near = sorted(((cosine(mid, v) or 0, s) for s, v in deep), key=lambda x: -x[0])
            snd["heart"] = {"id": near[0][1]["id"], "label": near[0][1]["label"]}
            snd["odd"] = {"id": near[-1][1]["id"], "label": near[-1][1]["label"]}
        # does the hour change what you reach for?
        byp = defaultdict(lambda: defaultdict(float))
        for t, r in ends:
            if r.get("id") in songs and (sounds.get(r["id"]) or {}).get("feat"):
                byp[part(t.hour)][r["id"]] += r["listened"] / 60
        lv, er = {}, {}
        for p, d in byp.items():
            at = [percentile(col["energy"], sounds[i]["feat"]["energy"]) for i in d]
            if len(at) >= 10:
                lv[p] = sum(at) / len(at)
                er[p] = sum((x - lv[p]) ** 2 for x in at) / (len(at) - 1) / len(at)
        if len(lv) >= 2:
            hi, lo = max(lv, key=lv.get), min(lv, key=lv.get)
            if lv[hi] - lv[lo] >= max(6, 2 * (er[hi] + er[lo]) ** .5):       # more than chance would give
                snd["parts"] = {"calm": lo, "loud": hi}
        out["sound"] = snd

    # ---- what the Curator noticed: only things that move its picks
    seen = []
    for s in by_song.values():
        gaps = sum((b - a).total_seconds() >= 20 * 3600 for a, b in zip(s["visits"], s["visits"][1:]))
        base = {"id": s["id"], "label": s["label"]}
        if gaps:
            seen.append((gaps * 1.5 + .3, dict(base, what="returned", n=gaps)))
        if s["louder"]:
            seen.append((s["louder"] * 1.2, dict(base, what="louder", n=s["louder"])))
        if s["back"]:
            seen.append((1.4 * len(s["back"]), dict(base, what="rewound", n=len(s["back"]), at=s["back"][-1])))
        if s["early"] >= 2 and not s["done"]:
            seen.append((s["early"] * .9, dict(base, what="early", n=s["early"])))
    seen.sort(key=lambda x: -x[0])
    took, used, kinds = [], set(), Counter()
    for _, x in seen:                                    # the strongest signs, a song once, no more than three of a kind
        if x["label"] in used or kinds[x["what"]] >= 3 or len(took) >= 7:
            continue
        used.add(x["label"]); kinds[x["what"]] += 1; took.append(x)
    out["noticed"] = took

    # ---- how its picks are landing, by distance from the song they came from
    land = {b: {"tried": 0, "landed": 0} for b in ("close", "middle", "far")}
    for s in by_song.values():
        b = picks.get(s["id"])
        if b and (s["plays"] or s["early"]):
            land[b]["tried"] += 1
            land[b]["landed"] += bool(s["done"] or (songs.get(s["id"]) or {}).get("feel") in ("love", "up"))
    out["landing"] = land

    # ---- the trail: each time you put something on, newest first
    trail, open_ = [], {}
    for t, r in reversed(rows):
        e = r.get("event")
        if e in ENDS:
            open_[r.get("id")] = r
        elif e == "play" and len(trail) < 60:
            end = open_.pop(r.get("id"), None)
            trail.append({"id": r.get("id"), "label": r.get("label", ""), "ts": r.get("ts", ""), "how": r.get("how") or "",
                          "end": (end or {}).get("event", ""), "at": (end or {}).get("at"), "dur": r.get("dur")})
    out["trail"] = trail
    return out
