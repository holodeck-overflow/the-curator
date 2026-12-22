"""A playlist as one web page you can send to anyone: covers, why each song is there, and (if you choose) your
hearts and comments. Everything is inside the one file, pictures included, so it opens in any browser with
nothing installed. Songs link to YouTube; the share code at the bottom adds the playlist to a friend's Curator."""
import html
import re

LOVE = '<svg viewBox="0 0 24 24" width="15" height="15" fill="#ff5d6c" role="img" aria-label="Loved"><path d="M12 21C6 16.5 3 13 3 8.9 3 6.2 5.1 4 7.7 4c1.7 0 3.3.9 4.3 2.4C13 4.900 14.600 4 16.300 4 18.900 4 21 6.200 21 8.900 21 13 18 16.500 12 21z"/></svg>'
UP = '<svg viewBox="0 0 24 24" width="15" height="15" fill="none" stroke="#b9c9e6" stroke-width="1.8" stroke-linejoin="round" role="img" aria-label="Thumbs up"><path d="M7 11v9H4v-9zM7 11l4-8c1.500 0 2.500 1 2.500 2.500V9h5.200c1.200 0 2 1 1.800 2.200l-1.200 7c-.2 1-1 1.800-2 1.800H7"/></svg>'

CSS = """
:root{--a:#5b3f4e;--b:#2b3a52;--ink:#f4f1ec;--mute:rgba(244,241,236,.68);--line:rgba(244,241,236,.13)}
*{box-sizing:border-box}html{background:#0a0908;color:var(--ink);-webkit-text-size-adjust:100%}
body{margin:0;font:16px/1.5 -apple-system,"Segoe UI Variable Text","Segoe UI",Inter,system-ui,sans-serif;min-height:100vh;position:relative}
.wash{position:fixed;inset:0;z-index:-1;background:radial-gradient(70vw 70vh at 12% 8%,var(--a),transparent 70%),radial-gradient(70vw 80vh at 95% 60%,var(--b),transparent 72%),#0a0908;opacity:.62}
main{max-width:1060px;margin:0 auto;padding:56px 32px 72px;display:grid;grid-template-columns:minmax(260px,380px) minmax(0,1fr);gap:56px;align-items:start}
.side{position:sticky;top:48px}
.cover{width:100%;aspect-ratio:1;object-fit:cover;border-radius:6px;display:block;background:#1a1715;box-shadow:0 24px 60px rgba(0,0,0,.45)}
h1{font-size:34px;line-height:1.12;font-weight:500;letter-spacing:-.015em;margin:24px 0 6px;text-wrap:balance;overflow-wrap:anywhere}
.from,.meta{margin:0;color:var(--mute);font-size:15px}.meta{margin-top:4px;font-size:14px}
.play{display:inline-block;margin-top:20px;padding:10px 20px;border-radius:999px;background:var(--ink);color:#141110;text-decoration:none;font-size:15px;font-weight:500}
.play:hover{background:#fff}a:focus-visible,button:focus-visible,summary:focus-visible{outline:2px solid var(--ink);outline-offset:3px;border-radius:6px}
ol{list-style:none;margin:0;padding:0}
li{display:grid;grid-template-columns:72px minmax(0,1fr) 18px;gap:16px;padding:14px 0;border-top:1px solid var(--line)}li:first-child{border-top:0;padding-top:0}
li img,li .no{width:72px;height:72px;border-radius:4px;object-fit:cover;background:#1f1b19;display:block}
li a{color:inherit;text-decoration:none}li a:hover .t{text-decoration:underline;text-underline-offset:3px}
.t{font-size:16px;font-weight:500;overflow-wrap:anywhere}.ar{color:var(--mute);font-size:14px}
.why{margin:4px 0 0;color:var(--mute);font-size:14px;max-width:58ch}
.said{margin:6px 0 0;font-size:15px;max-width:58ch}.said:before{content:"\\201C"}.said:after{content:"\\201D"}
.f{padding-top:4px}
footer{max-width:1060px;margin:0 auto;padding:0 32px 64px;color:var(--mute);font-size:14px}
details{border-top:1px solid var(--line);padding-top:18px}summary{cursor:pointer;color:var(--ink)}
textarea{width:100%;height:84px;margin-top:12px;background:#15120f;color:var(--ink);border:1px solid var(--line);border-radius:8px;padding:10px;font:12px/1.45 ui-monospace,Consolas,monospace;resize:vertical;word-break:break-all}
button{font:inherit;color:var(--ink);background:none;border:1px solid var(--line);border-radius:999px;padding:7px 16px;margin-top:8px;cursor:pointer}
footer a{color:inherit}
@media (max-width:760px){main{grid-template-columns:minmax(0,1fr);gap:32px;padding:24px 18px 40px}.side{position:static}h1{font-size:28px;margin-top:18px}
li{grid-template-columns:60px minmax(0,1fr) 18px;gap:12px}li img,li .no{width:60px;height:60px}footer{padding:0 18px 40px}}
@media print{.wash,.play,footer button{display:none}html,body{background:#fff;color:#111}.side{position:static}:root{--mute:#444;--ink:#111;--line:#ccc}}
"""

# the background takes its two colours from the cover (it's inside the file, so the page may read it)
JS = """
(function(){var i=document.querySelector('.cover');function go(){try{var c=document.createElement('canvas');c.width=c.height=24;var x=c.getContext('2d');x.drawImage(i,0,0,24,24);
var d=x.getImageData(0,0,24,24).data,b={};for(var p=0;p<d.length;p+=4){var m=Math.max(d[p],d[p+1],d[p+2]),n=Math.min(d[p],d[p+1],d[p+2]);if(m<30)continue;
var k=(d[p]>>5)+','+(d[p+1]>>5)+','+(d[p+2]>>5),e=b[k]||(b[k]=[0,0,0,0,0]);e[0]++;e[1]+=d[p];e[2]+=d[p+1];e[3]+=d[p+2];e[4]+=.25+(m?(m-n)/m:0)*1.6}
var t=Object.keys(b).map(function(k){return b[k]}).sort(function(p,q){return q[4]-p[4]}).map(function(e){return[e[1]/e[0],e[2]/e[0],e[3]/e[0]]});if(!t.length)return;
var s=t.find(function(c){return Math.hypot(c[0]-t[0][0],c[1]-t[0][1],c[2]-t[0][2])>70})||t[0];
[['--a',t[0]],['--b',s]].forEach(function(v){var m=Math.max.apply(0,v[1]),f=m>135?135/m:1;document.documentElement.style.setProperty(v[0],'rgb('+v[1].map(function(q){return Math.round(q*f)}).join(',')+')')})}catch(e){}}
if(i&&i.src){i.complete?go():i.onload=go}
var c=document.getElementById('cp');if(c)c.onclick=function(){var t=document.getElementById('code');t.select();(navigator.clipboard?navigator.clipboard.writeText(t.value):Promise.reject()).catch(function(){document.execCommand('copy')}).then(function(){c.textContent='Copied'})}})();
"""


def spoken(notes):
    """{song label: [comments]} from a playlist's notes: only what you wrote about a song. Skips are left out,
    and so are lyric lines you kept (they belong to whoever wrote the song)."""
    out = {}
    for n in notes or []:
        parts = str(n).split(" · ")
        if len(parts) < 3 or not re.fullmatch(r"\d{4}-\d{2}-\d{2}", parts[0].strip()):
            continue
        label, rest = parts[1].strip(), [p for p in parts[2:] if not re.fullmatch(r"@\d+:\d\d(:\d\d)?", p.strip())]
        text = " · ".join(rest).strip()
        if text and not text.startswith("♪") and not re.match(r"skipped at \d", text):
            out.setdefault(label, []).append(text)
    return out


def for_friends(why, hearts):
    """A pick's reason was written to you; on a page for someone else "you" is "I". With hearts off, the parts
    that say what you loved or liked go too."""
    w = str(why or "")
    if not hearts:
        w = re.sub(r"\s*\((?:your heart|you (?:loved|liked)[^)]*)\)|,\s*(?:which|that|who) you(?:'ve)? (?:loved?|liked?|hearted)\b[^.;,)]*", "", w)
        w = " ".join(s for s in re.split(r"(?<=[.!?])\s+", w) if not re.search(r"\byou(?:'ve|r)?\b[^.]*\b(?:lov|lik|heart|enjoy|thumb)", s, re.I))
    w = re.sub(r"\s*\(your [^()]*\bnotes?\)", "", w).replace("(your heart)", "(a favourite of mine)")
    kept = []                                      # names stay as they are: quoted or starred, and titles after a dash

    def keep(m):
        kept.append(m.group(0))
        return f"\x00{len(kept) - 1}\x00"
    w = re.sub(r"\*[^*]+\*|\"[^\"]+\"|(?<!\w)'[^']+'(?!\w)| — [^,.;()]+", keep, w)
    for x, y in ((r"\byou've\b", "I've"), (r"\byou're\b", "I'm"), (r"\byourself\b", "myself"), (r"\byours\b", "mine"), (r"\byour\b", "my")):
        w = re.sub(x, y, w)
        w = re.sub(x.replace(r"\by", r"\bY"), y[0].upper() + y[1:], w)
    w = re.sub(r"\b(to|for|with|from|of|at) you\b", r"\1 me", w)
    w = re.sub(r"\b[Yy]ou\b", "I", w)
    return re.sub(r"\x00(\d+)\x00", lambda m: kept[int(m.group(1))], w).strip()


def build(sig, picture, code="", hearts=True, comments=True, why=True):
    """The page. picture(label, id, big) -> a data: URL, or "" when there's no cover."""
    e = lambda s: html.escape(str(s or ""), quote=True)
    said = spoken(sig.get("notes")) if comments else {}
    title = re.sub(r"\s+\d{3}$", "", sig["title"]) if sig.get("signal") else sig["title"]
    rows = []
    src = sig.get("source") or ""
    if sig.get("sourceId"):
        rows.append({"id": sig["sourceId"], "label": src, "feel": sig.get("sourceFeel"), "why": "The song this playlist was generated from."})
    rows += [t for t in sig["tracks"] if not t.get("removed") and not t.get("pending") and t["id"] != sig.get("sourceId")]
    items = []
    for t in rows:
        artist, _, name = t["label"].partition(" — ")
        artist, name = (artist, name) if name else ("", t["label"])
        img, reason = picture(t["label"], t["id"], False), for_friends(t.get("why"), hearts)
        link = "https://www.youtube.com/watch?v=" + t["id"] if re.fullmatch(r"[\w-]{11}", str(t["id"])) else ""
        words = f'<span class="t">{e(name)}</span>' + (f'<br><span class="ar">{e(artist)}</span>' if artist else "")
        items.append("<li>" + (f'<img src="{e(img)}" alt="">' if img else '<span class="no"></span>') + "<div>"
                     + (f'<a href="{e(link)}" target="_blank" rel="noopener">{words}</a>' if link else words)
                     + "".join(f'<p class="said">{e(c)}</p>' for c in said.get(t["label"], []))
                     + (f'<p class="why">{e(reason)}</p>' if why and reason else "") + "</div><span class=\"f\">"
                     + ((LOVE if t.get("feel") == "love" else UP if t.get("feel") == "up" else "") if hearts else "") + "</span></li>")
    lead = (sig.get("mix") or [src])[0]
    cover = picture(lead, sig.get("sourceId"), True) if lead else ""
    ids = [t["id"] for t in rows if re.fullmatch(r"[\w-]{11}", str(t["id"]))]
    play = "https://www.youtube.com/watch_videos?video_ids=" + ",".join(ids[:50]) if ids else ""
    return f"""<!doctype html>
<html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<meta name="referrer" content="no-referrer"><title>{e(title)}</title><style>{CSS}</style></head>
<body><div class="wash"></div><main><div class="side">
{f'<img class="cover" src="{e(cover)}" alt="Cover of {e(src)}">' if cover else ''}
<h1>{e(title)}</h1><p class="from">Generated from {e(src[:1].lower() + src[1:] if sig.get("mix") else src)}</p><p class="meta">{len(rows)} songs</p>
{f'<a class="play" href="{e(play)}" target="_blank" rel="noopener">Play all on YouTube</a>' if play else ''}
</div><ol>{''.join(items)}</ol></main>
<footer>{f'''<details><summary>Add this playlist to your own Curator</summary>
<textarea id="code" readonly aria-label="Share code">{e(code)}</textarea><button id="cp">Copy the code</button>
<p>In The Curator, choose Import a shared playlist and paste it.</p></details>''' if code else ''}
<p>Made with <a href="https://github.com/holodeck-overflow/the-curator" target="_blank" rel="noopener">The Curator</a></p></footer>
<script>{JS}</script></body></html>
"""
