"""Leo, the Curator's record, in many art styles: one drawing of the record and face, rendered by style settings, every pose in every style.
All motion is stepped (held frames), set inline so each style keeps its own frame rate."""
import math, random

# ---------------------------------------------------------------- poses
MOODS = [
    ("humming",    "Humming",     "closed", "o",      "sparkles"),
    ("content",    "Content",     "closed", "smile",  "sparkles"),
    ("singing",    "Singing",     "closed", "big",    "notes"),
    ("headphones", "Headphones",  "closed", "smile",  "headphones"),
    ("inlove",     "In love",     "closed", "smile",  "hearts"),
    ("sleepy",     "Sleepy",      "flat",   "small",  "zz"),
    ("discovery",  "Discovery",   "wide",   "o",      "burst"),
    ("thinking",   "Thinking",    "up",     "flat",   "dots"),
    ("wink",       "Wink",        "wink",   "smile",  "sparkles"),
    ("puzzled",    "Puzzled",     "open",   "wobble", "one"),
    ("deck",       "On the deck", "closed", "o",      "tonearm"),
    ("leo",        "Leo",         "up",     "o",      "constellation"),
]
GEN = ("generating", "Generating", "closed", "o", "notes")      # the progress-card animation

# ---------------------------------------------------------------- styles
B = dict(mode="fill", bg="#141210", rec="#121010", rec_line="#3A3438", rec_w=2, rough=0, boil=False,
         grooves="#2A2626", groove_n=5, groove_dash=None, rec_pat=None,
         shine="#ffffff", shine_op=.25, shine_kind="arc",
         lab="#E2A54E", lab_line=None, lab_w=0, lab_shade=None, lab_pat=None, lab_offset=False, lab_rings=None,
         ink="#1A1210", lw=1.6, cheek="#C98C45", cheek_kind="dot", eye="dot", grin=False,
         extra="#F4F1EC", heart="#E8636B", filt=None, overlay=None,
         spin=(8, 1.33), bob="step", bob_s=.5, fps="12 fps", flat_shadow=None, gloss=False)

def S(key, name, family, desc, era=None, years=None, **kw):
    d = dict(B); d.update(kw); d.update(key=key, name=name, family=family, desc=desc, era=era, years=years)
    return d

STYLES = [
    # ---- eras: picked by the year of the song a signal grows from
    S("engraving", "Engraving", "Eras", "Victorian printed-music engraving: fine hatching, cross-hatched shade, ink on parchment. Held drawings, like a turning page.",
      era="Before 1920", years=(0, 1919), bg="radial-gradient(circle,#f3ead3 0%,#dccba4 100%)", rec="#2b2118", rec_pat="hatch", rec_line="#2b2118",
      grooves="#f3ead3", groove_n=3, shine="#f3ead3", shine_op=.8, lab="#efe2c0", lab_line="#2b2118", lab_w=1.4, lab_pat="xhatch",
      ink="#2b2118", cheek=None, eye="pie", extra="#2b2118", heart="#7a2a1a", spin=(4, 2), bob="none", fps="4 fps"),
    S("silent", "Silent film", "Eras", "1920s: black and white, film grain, a flickering projector and a vignette. Pie-cut eyes, jittering on every frame.",
      era="1920s", years=(1920, 1929), bg="radial-gradient(circle,#cfcfcf 0%,#8a8a8a 70%,#2b2b2b 100%)", rec="#121212", rec_line="#000", grooves="#3b3b3b",
      shine="#f0f0f0", shine_op=.6, lab="#d6d6d6", lab_line="#000", lab_w=2, ink="#0a0a0a", cheek="#9a9a9a", eye="pie", grin=True,
      extra="#f4f4f4", heart="#1a1a1a", overlay="grain", spin=(6, 1), bob="flicker", bob_s=.33, fps="12 fps, flickering"),
    S("hose", "Rubber hose", "Eras", "1930s: boiling ink lines, pie-cut eyes, a big grin and squash-and-stretch on every beat, on cream stock.",
      era="1930s", years=(1930, 1939), bg="radial-gradient(circle at 50% 45%,#f1e4c6 0%,#d9c49a 75%,#b39a6c 100%)", rec="#171310", rec_line="#0b0908", rec_w=4,
      boil=True, grooves="#4a3f35", groove_n=3, shine="#f3e6c8", shine_op=1, lab="#E4B062", lab_line="#0b0908", lab_w=3,
      ink="#0b0908", cheek="#c97a45", eye="pie", grin=True, extra="#0b0908", heart="#b33a2e", overlay="grain", spin=(8, 1), bob="squash", bob_s=.66),
    S("techni", "Technicolor", "Eras", "1940s: rich three-strip colour, soft painted shading, white oval eyes with big pupils, and a glossy finish.",
      era="1940s", years=(1940, 1949), bg="radial-gradient(circle at 40% 35%,#2f6fa3 0%,#173a5e 75%)", rec="#1b1016", rec_line="#0b0608", rec_w=2.5,
      grooves="#3a2430", shine="#fff", shine_op=.45, lab="url(#techni)", lab_line="#5a2a08", lab_w=1.6, lab_shade="#b5561f",
      ink="#1a0b05", cheek="#e2584a", eye="whiteoval", extra="#ffe9a8", heart="#ff4f6a", spin=(12, 1.5), bob="step", gloss=True),
    S("modern", "Mid-century modern", "Eras", "1950s limited animation: flat shapes, colour slipping off its outline, boomerang shine, held for four frames at a time.",
      era="1950s", years=(1950, 1959), bg="#efe3c8", rec="#23394a", rec_line=None, rec_w=0, grooves="#2f4b60", groove_n=2,
      shine="#e8b23a", shine_op=1, shine_kind="boomerang", lab="#e8b23a", lab_line="#23394a", lab_w=1.4, lab_offset=True,
      ink="#23394a", cheek="#d9573c", cheek_kind="oval", eye="dot", extra="#d9573c", heart="#d9573c", spin=(4, 2), bob="step", bob_s=1, fps="on fours, 6 fps"),
    S("popart", "Pop art", "Eras", "1960s: thick black outlines, Ben-Day dots, primary colours, a comic-book sparkle.",
      era="1960s", years=(1960, 1969), bg="#ffd83a", rec="#111", rec_line="#000", rec_w=3.5, grooves="#2c2c2c", groove_n=3, shine="#3a7bd5", shine_op=1,
      lab="#ff4d4d", lab_line="#000", lab_w=2.6, lab_pat="dots-red", ink="#000", cheek="#fff", eye="dot", extra="#000", heart="#ff2e2e",
      spin=(6, 1), bob="step", bob_s=.5),
    S("funk", "Seventies funk", "Eras", "1970s Saturday-morning: mustard, orange and brown stripes, chunky rounded outlines, sunburst behind.",
      era="1970s", years=(1970, 1979), bg="repeating-conic-gradient(from 0deg,#e9a23b 0 10deg,#d9822b 10deg 20deg)", rec="#3b2314", rec_line="#24140b", rec_w=3,
      grooves="#5a3820", groove_n=3, shine="#f6d38a", shine_op=.9, lab="#f2c14e", lab_line="#24140b", lab_w=2.4, lab_rings=["#e07b39", "#b5562a"],
      ink="#24140b", cheek="#e07b39", eye="dot", extra="#fff3d6", heart="#c0392b", spin=(8, 1.2), bob="step"),
    S("neon", "Neon eighties", "Eras", "1980s: neon outlines that glow, a magenta-cyan grid, VHS scanlines. Drawn in light, not ink.",
      era="1980s", years=(1980, 1989), mode="neon",
      bg="linear-gradient(#1a0633 0%,#2d0b4e 55%,#0b0220 56%),repeating-linear-gradient(90deg,rgba(255,62,200,.35) 0 1px,transparent 1px 22px)",
      rec="#0b0220", rec_line="#29f0ff", rec_w=2, grooves="#29f0ff", groove_n=2, shine="#29f0ff", shine_op=.9, lab="#ff3ec8", ink="#ff3ec8",
      cheek="#ff3ec8", cheek_kind="hatch", eye="ring", extra="#29f0ff", heart="#ff3ec8", filt="glow", overlay="scan", spin=(8, 1)),
    S("toon90", "Nineties cartoon", "Eras", "1990s TV cartoon: lopsided eyes, wobbly boiling outlines, loud colours, a bit gross in a good way.",
      era="1990s", years=(1990, 1999), bg="#8ee04f", rec="#2a1840", rec_line="#120a1c", rec_w=3.5, boil=True, grooves="#3e2760", groove_n=3,
      shine="#ff7ad9", shine_op=1, lab="#ff9a1f", lab_line="#120a1c", lab_w=2.6, lab_shade="#c4590c", ink="#120a1c", cheek="#ff4f8b",
      eye="lopsided", extra="#120a1c", heart="#ff2e6e", spin=(8, 1), bob="squash", bob_s=.5),
    S("y2k", "Y2K gloss", "Eras", "2000s: chrome, glossy bubble highlights, lens-flare sparkles, aqua and silver like an early-2000s music player.",
      era="2000s", years=(2000, 2009), bg="radial-gradient(circle at 50% 30%,#e9f6ff 0%,#9fd3f2 60%,#4d9cd3 100%)", rec="url(#chrome)", rec_line="#5d7f9a", rec_w=1.6,
      grooves="#8fb4cc", groove_n=3, shine="#fff", shine_op=.9, lab="url(#aqua)", lab_line="#2a7fb5", lab_w=1.2, ink="#0d3b5c", cheek="#ff8fc7",
      eye="gloss", extra="#fff", heart="#ff5fa8", spin=(12, 1.5), gloss=True),
    S("flat", "Flat design", "Eras", "2010s: flat colours, no outlines, a long shadow falling to the corner.",
      era="2010s", years=(2010, 2019), bg="#3fb39a", rec="#26323c", rec_line=None, rec_w=0, grooves="#2f3d48", groove_n=3, shine="#3c4b57", shine_op=1,
      lab="#f2b84b", ink="#26323c", cheek="#e8873a", extra="#fff", heart="#e8505b", flat_shadow="#2f8c78", spin=(12, 1.5)),
    # ---- the app's Leo
    S("app", "The app's Leo", "Clean", "Today's look, stepped: the shine jumps in eight positions and the notes rise in hops.",
      era="2020s, or no year known", years=(2020, 9999)),
    S("app-light", "Light", "Clean", "The same Leo on cream, for light screens.", bg="#f4f1ec", extra="#1A1210", rec_line="#121010"),
    S("app-mono", "Mono", "Clean", "Greyscale with one amber accent: the label.", bg="#1b1b1b", rec="#0e0e0e", grooves="#2b2b2b", lab="#E2A54E", cheek="#b0844a"),
    # ---- 1930s variations
    S("hose-night", "Rubber hose, night", "1930s", "The same boiling ink, in black and white, on a dark stage.",
      bg="radial-gradient(circle,#3a3a3a 0%,#111 80%)", rec="#0a0a0a", rec_line="#eee", rec_w=3.5, boil=True, grooves="#333", groove_n=3,
      shine="#eee", shine_op=1, lab="#e8e8e8", lab_line="#0a0a0a", lab_w=3, ink="#0a0a0a", cheek="#9a9a9a", eye="pie", grin=True,
      extra="#eee", heart="#eee", overlay="grain", spin=(8, 1), bob="squash", bob_s=.66),
    S("hose-twostrip", "Two-strip colour", "1930s", "Early colour cartoons' red-and-teal palette, before full colour.",
      bg="radial-gradient(circle,#f2d4b8 0%,#d9a98a 80%)", rec="#1d3a3a", rec_line="#0b1a1a", rec_w=4, boil=True, grooves="#2c5050", groove_n=3,
      shine="#f2d4b8", shine_op=1, lab="#e2643c", lab_line="#0b1a1a", lab_w=3, ink="#0b1a1a", cheek="#b83a24", eye="pie", grin=True,
      extra="#1d3a3a", heart="#c0392b", overlay="grain", spin=(8, 1), bob="squash", bob_s=.66),
    # ---- anime
    S("anime", "Anime, night", "Anime", "Cel shading, big glossy eyes that blink, blush hatching and pop-in sparkles over speed lines.",
      bg="radial-gradient(circle,#2b2450 0%,#141027 70%),repeating-conic-gradient(from 0deg,rgba(255,255,255,.07) 0 3deg,transparent 3deg 12deg)",
      rec="#0f0d14", rec_line="#2d2840", grooves="#252033", groove_n=4, shine="#fff", shine_op=.55, shine_kind="band",
      lab="#F2B35A", lab_shade="#D88E3E", ink="#2a160b", cheek="#ff7f8f", cheek_kind="hatch", eye="gloss", extra="#fff", heart="#ff7f8f",
      spin=(12, 1.5), bob="step", bob_s=.75, fps="on threes, 8 fps"),
    S("anime-shoujo", "Anime, shoujo", "Anime", "Pastel pink, sparkling eyes with pink irises, flowers of light in the background.",
      bg="radial-gradient(circle at 50% 50%,#fff0f6 0%,#ffc6de 70%),radial-gradient(circle,#fff 0 2px,transparent 3px)",
      rec="#3a2034", rec_line="#e7a1c2", grooves="#57304e", groove_n=4, shine="#fff", shine_op=.6, shine_kind="band",
      lab="#ffd28a", lab_shade="#f0a560", ink="#5a1f3e", cheek="#ff8fb8", cheek_kind="hatch", eye="gloss-pink", extra="#ff6fae", heart="#ff4f9a",
      spin=(12, 1.5), bob="step", bob_s=.75),
    S("anime-cel", "Anime, 90s cel", "Anime", "Warm sunset cel paint, hard shadow, slightly grainy film like an old TV broadcast.",
      bg="linear-gradient(#ff9a5a 0%,#c94b6e 60%,#4a2a6a 100%)", rec="#1a1020", rec_line="#3a1f3a", grooves="#2c1a30", groove_n=4,
      shine="#ffd9a8", shine_op=.6, shine_kind="band", lab="#f5c06a", lab_shade="#d98a3e", ink="#2a1208", cheek="#ff6f6f", cheek_kind="hatch",
      eye="gloss-blue", extra="#fff1d6", heart="#ff5a6e", overlay="grain", spin=(8, 1), bob="step"),
    # ---- pixel
    S("nes", "8-bit", "Pixel", "A 16 by 16 sprite in four frames, with an 8-bit console palette.", mode="pixel", bg="#0e1626",
      px=dict(rec="#141320", rim="#2b2a3a", groove="#22212f", lab="#f0a848", ink="#1A1210", cheek="#d9783f", shine="#cfd6ff", extra="#ffffff", heart="#ff5a6e"),
      spin=(4, .66), fps="4 frames, 6 fps"),
    S("gameboy", "Handheld green", "Pixel", "Four shades of green, like an early handheld screen.", mode="pixel", bg="#9bbc0f",
      px=dict(rec="#0f380f", rim="#306230", groove="#0f380f", lab="#8bac0f", ink="#0f380f", cheek="#306230", shine="#9bbc0f", extra="#0f380f", heart="#306230"),
      spin=(4, .8), fps="4 frames, 5 fps"),
    S("snes", "16-bit", "Pixel", "More colours, a dithered rim and a lit edge, like a 16-bit console sprite.", mode="pixel", bg="#1d2b53",
      px=dict(rec="#1a1426", rim="#3b2f55", groove="#2a2140", lab="#ffb347", ink="#2a1208", cheek="#ff7b5a", shine="#fff1c1", extra="#ffd6f2", heart="#ff4f7a", dither="#2a2140", lablight="#ffd38a"),
      spin=(4, .5), fps="4 frames, 8 fps"),
    # ---- paper
    S("paper", "Paper cut-out", "Paper", "Cut card with rough edges and a soft shadow, nudged a little every frame like stop-motion.",
      bg="#c9a77a", rec="#26211d", rec_line=None, rec_w=0, rough=1.8, grooves="#3a332d", groove_n=2, groove_dash="6 3", shine="#f2ead7", shine_op=1, shine_kind="strip",
      lab="#E8A447", rough_lab=1.4, ink="#26211d", cheek="#d66a4a", extra="#f2ead7", heart="#d64a4a", filt="shadow", spin=(6, .75), bob="jitter", fps="8 fps"),
    S("felt", "Felt", "Paper", "Soft felt with running-stitch outlines, sewn rather than cut.",
      bg="#6a8f7a", rec="#2e2a33", rec_line="#e9e1d0", rec_w=1.2, rec_stitch=True, rough=.8, grooves="#3a3540", groove_n=2, groove_dash="3 3",
      shine="#e9e1d0", shine_op=.9, shine_kind="strip", lab="#e7a85a", lab_stitch=True, ink="#2e2a33", cheek="#d9776a", extra="#e9e1d0",
      heart="#d9566a", filt="shadow", spin=(6, .9), bob="jitter"),
    S("origami", "Origami", "Paper", "Folded paper: the record is faceted, light catching one fold at a time.",
      bg="#e8e2d6", rec="#2b2b33", facets=True, rec_line=None, rec_w=0, grooves=None, groove_n=0, shine="#8a8aa0", shine_op=1, shine_kind="facet",
      lab="#e8a447", ink="#2b2b33", cheek="#e07a5a", extra="#2b2b33", heart="#e0505a", filt="shadow", spin=(8, 1.2), bob="step"),
    # ---- risograph
    S("riso", "Risograph, blue and pink", "Riso", "Two inks printed slightly out of register; the registration slips between frames.", mode="riso",
      bg="#f4efe6", ink1="#0078BF", ink2="#FF48B0", spin=(6, 1), fps="6 fps"),
    S("riso-teal", "Risograph, teal and yellow", "Riso", "The same print in teal and sunflower yellow.", mode="riso", bg="#f6f1e4", ink1="#00838A", ink2="#FFC21A", spin=(6, 1)),
    S("riso-red", "Risograph, navy and red", "Riso", "Navy and bright red, like a gig poster.", mode="riso", bg="#f3ede2", ink1="#1f2a5a", ink2="#FF4C3B", spin=(6, 1)),
    # ---- new inspirations
    S("ukiyo", "Woodblock print", "New", "Japanese woodblock print: wave pattern on an indigo record, soft graded sky, fine black line work.",
      bg="linear-gradient(#f3d9a6 0%,#f0e6cf 45%,#cfe0e0 100%)", rec="#1f3a5f", rec_pat="waves", rec_line="#14243c", rec_w=1.6, grooves=None, groove_n=0,
      shine="#f0e6cf", shine_op=.7, lab="#f1e3c2", lab_line="#2b1d14", lab_w=1.2, ink="#2b1d14", cheek="#d9534f", cheek_kind="oval", eye="almond",
      extra="#c0392b", heart="#c0392b", spin=(6, 1.5), bob="none", fps="6 fps"),
    S("clay", "Claymation", "New", "Modelled in clay: rounded, softly lit, a fingerprint shine, shapes that shift a touch between frames.",
      bg="radial-gradient(circle at 50% 40%,#fbe3c8 0%,#e7b98f 100%)", rec="url(#clayrec)", rec_line=None, rec_w=0, rough=1.2, boil=True, grooves="#2a2526", groove_n=3,
      shine="#ffffff", shine_op=.35, lab="url(#claylab)", ink="#2a1a12", cheek="#e8826a", eye="button", extra="#fff", heart="#e8505b",
      filt="shadow", spin=(6, 1), bob="jitter", fps="stop-motion, 8 fps", gloss=True),
    S("glass", "Stained glass", "New", "Leaded glass: jewel-coloured panes, dark leading between them, light glowing through.", mode="glass",
      bg="radial-gradient(circle,#2a2018 0%,#0d0a08 80%)", spin=(4, 2), fps="4 frames, held"),
    S("chalk", "Chalkboard", "New", "Drawn in chalk on a classroom board, smudgy lines redrawn every frame.", mode="neon",
      bg="radial-gradient(circle,#2f4a3c 0%,#1d3328 100%)", rec="none", rec_line="#f1f1ea", rec_w=2.2, grooves="#f1f1ea", groove_n=2,
      shine="#ffe9a8", shine_op=.9, lab="#ffe9a8", ink="#f1f1ea", cheek="#ff9fb0", cheek_kind="hatch", eye="ring", extra="#a8d8ff", heart="#ff9fb0",
      filt="chalk", boil=True, spin=(6, 1), bob="step"),
]
ERA_STYLES = [s for s in STYLES if s["family"] == "Eras"] + [s for s in STYLES if s["key"] == "app"]

DEFS = """<defs>
<filter id="lv-glow" x="-30%" y="-30%" width="160%" height="160%"><feGaussianBlur stdDeviation="1.6" result="b"/><feMerge><feMergeNode in="b"/><feMergeNode in="b"/><feMergeNode in="SourceGraphic"/></feMerge></filter>
<filter id="lv-shadow" x="-20%" y="-20%" width="140%" height="140%"><feDropShadow dx="1.6" dy="2.6" stdDeviation="1.2" flood-color="#2b1d0e" flood-opacity=".5"/></filter>
<filter id="lv-chalk" x="-10%" y="-10%" width="120%" height="120%"><feTurbulence type="fractalNoise" baseFrequency="1.2" numOctaves="2" seed="3" result="n"/><feDisplacementMap in="SourceGraphic" in2="n" scale="2.2"/></filter>
<filter id="lv-grain"><feTurbulence type="fractalNoise" baseFrequency=".9" numOctaves="2" seed="4"/><feColorMatrix values="0 0 0 0 .1  0 0 0 0 .08  0 0 0 0 .06  0 0 0 .38 0"/></filter>
<pattern id="hatch" width="3" height="3" patternUnits="userSpaceOnUse" patternTransform="rotate(45)"><rect width="3" height="3" fill="#2b2118"/><path d="M0 0V3" stroke="#6b5a44" stroke-width=".6"/></pattern>
<pattern id="xhatch" width="3" height="3" patternUnits="userSpaceOnUse" patternTransform="rotate(30)"><path d="M0 0V3M0 0H3" stroke="#2b2118" stroke-width=".35" stroke-opacity=".55"/></pattern>
<pattern id="dots-red" width="3.2" height="3.2" patternUnits="userSpaceOnUse" patternTransform="rotate(20)"><rect width="3.2" height="3.2" fill="#ff4d4d"/><circle cx="1.6" cy="1.6" r=".75" fill="#ffd2c4"/></pattern>
<pattern id="waves" width="12" height="6" patternUnits="userSpaceOnUse"><rect width="12" height="6" fill="#1f3a5f"/><path d="M0 6a6 6 0 0 1 12 0M2 6a4 4 0 0 1 8 0M4 6a2 2 0 0 1 4 0" fill="none" stroke="#b9cfe0" stroke-width=".6"/><path d="M-6 3a6 6 0 0 1 12 0M6 3a6 6 0 0 1 12 0" fill="none" stroke="#b9cfe0" stroke-width=".6"/></pattern>
<pattern id="ri-dots" width="3.4" height="3.4" patternUnits="userSpaceOnUse" patternTransform="rotate(30)"><circle cx="1.7" cy="1.7" r=".9" fill="currentColor"/></pattern>
<radialGradient id="techni" cx=".38" cy=".35" r=".75"><stop offset="0" stop-color="#ffd27a"/><stop offset=".6" stop-color="#f29a3a"/><stop offset="1" stop-color="#c8631f"/></radialGradient>
<radialGradient id="aqua" cx=".4" cy=".3" r=".8"><stop offset="0" stop-color="#e8fbff"/><stop offset=".5" stop-color="#7fd4f5"/><stop offset="1" stop-color="#2a8fd0"/></radialGradient>
<linearGradient id="chrome" x1="0" y1="0" x2="0" y2="1"><stop offset="0" stop-color="#f2f6fa"/><stop offset=".45" stop-color="#8ea6ba"/><stop offset=".5" stop-color="#4f6b82"/><stop offset="1" stop-color="#c9d7e3"/></linearGradient>
<radialGradient id="clayrec" cx=".38" cy=".32" r=".8"><stop offset="0" stop-color="#5a5050"/><stop offset=".55" stop-color="#2e2829"/><stop offset="1" stop-color="#171314"/></radialGradient>
<radialGradient id="claylab" cx=".38" cy=".32" r=".8"><stop offset="0" stop-color="#ffd48f"/><stop offset=".6" stop-color="#eaa24a"/><stop offset="1" stop-color="#c47a2a"/></radialGradient>
</defs>"""

KEYFRAMES = """
@keyframes lvspin{to{transform:rotate(360deg)}}
@keyframes lvbob{0%{transform:translateY(0)}50%{transform:translateY(-2px)}}
@keyframes lvsquash{0%{transform:scale(1,1)}25%{transform:scale(1.07,.93)}50%{transform:scale(.96,1.05) translateY(-3px)}75%{transform:scale(1,1) translateY(-1px)}}
@keyframes lvjit{0%{transform:translate(0,0) rotate(0)}25%{transform:translate(.8px,-.6px) rotate(1.2deg)}50%{transform:translate(-.6px,.4px) rotate(-.8deg)}75%{transform:translate(.4px,.8px) rotate(.6deg)}}
@keyframes lvflick{0%{transform:translate(0,0);opacity:1}25%{transform:translate(.6px,-.4px);opacity:.86}50%{transform:translate(-.5px,.5px);opacity:1}75%{transform:translate(.3px,.2px);opacity:.92}}
@keyframes lvmis{0%{transform:translate(1.5px,-1px)}25%{transform:translate(-1px,1.5px)}50%{transform:translate(2px,1px)}75%{transform:translate(-1.5px,-.5px)}}
@keyframes lvrise{0%{transform:translate(0,4px);opacity:0}20%{opacity:1}100%{transform:translate(6px,-14px);opacity:0}}
@keyframes lvpop{0%{transform:scale(0)}15%{transform:scale(.6)}30%{transform:scale(1.15)}45%{transform:scale(.85)}60%,100%{transform:scale(1)}}
@keyframes lvtw{0%{opacity:1}50%{opacity:.25}}
@keyframes lvb3{0%,33.3%{visibility:visible}33.4%,100%{visibility:hidden}}
@keyframes lvf4{0%,24.9%{visibility:visible}25%,100%{visibility:hidden}}
@keyframes lvblinkc{0%,92%{visibility:hidden}93%,97%{visibility:visible}98%{visibility:hidden}}
@keyframes lvblinko{0%,92%{visibility:visible}93%,97%{visibility:hidden}98%{visibility:visible}}
.lv-bf{visibility:hidden}
@media (prefers-reduced-motion: reduce){.lv *{animation:none!important}.lv .lv-bf0{visibility:visible}.lv .lv-shut{visibility:hidden}}
"""

# ---------------------------------------------------------------- helpers
def A(name, dur, steps=None, delay=0, origin=False, extra=""):
    t = f"steps({steps},end)" if steps else "steps(1,end)"
    s = f"animation:{name} {dur}s {t} infinite" + (f" {-delay:.3f}s" if delay else "")
    if origin:
        s += ";transform-box:fill-box;transform-origin:center"
    return f' style="{s}{extra}"'

def rough_circle(r, jit, n=40, seed=0):
    rnd = random.Random(seed)
    pts = []
    for i in range(n):
        a = 2 * math.pi * i / n; rr = r + rnd.uniform(-jit, jit)
        pts.append(f"{rr*math.cos(a):.1f},{rr*math.sin(a):.1f}")
    return "M" + " L".join(pts) + "Z"

def star(x, y, r, fill):
    return f'<path d="M{x:.1f} {y-r:.1f}Q{x:.1f} {y:.1f} {x+r:.1f} {y:.1f}Q{x:.1f} {y:.1f} {x:.1f} {y+r:.1f}Q{x:.1f} {y:.1f} {x-r:.1f} {y:.1f}Q{x:.1f} {y:.1f} {x:.1f} {y-r:.1f}z" fill="{fill}"/>'

def note(x, y, s, fill):
    return (f'<g transform="translate({x} {y}) scale({s})" fill="{fill}"><ellipse rx="5" ry="4" transform="rotate(-20)"/>'
            f'<rect x="3.4" y="-20" width="2" height="20"/><path d="M5.4 -20q8 4 5.5 12q-1.5 -5 -5.5 -6.5z"/></g>')

def heart(x, y, s, fill):
    return f'<path transform="translate({x} {y}) scale({s})" d="M0 6C-9 0 -11 -6 -6.5 -9C-3.5 -11 -1 -9 0 -7C1 -9 3.5 -11 6.5 -9C11 -6 9 0 0 6z" fill="{fill}"/>'

# ---------------------------------------------------------------- the face, in the label's own space (label radius 20)
def eyes(st, kind, neon=False):
    ink, lw = st["ink"], 2.0 if not neon else 1.6
    closed = lambda x: f'<path d="M{x-5} -3q5 4.2 10 0" fill="none" stroke="{ink}" stroke-width="{lw}" stroke-linecap="round"/>'
    flat = lambda x: f'<path d="M{x-4.5} -1.5h9" stroke="{ink}" stroke-width="{lw}" stroke-linecap="round"/>'
    def opened(x, y=-2.5, big=1.0, side=1):
        e = st["eye"]
        if neon or e == "ring":
            return f'<circle cx="{x}" cy="{y}" r="{2.4*big}" fill="none" stroke="{ink}" stroke-width="1.4"/><circle cx="{x}" cy="{y}" r=".8" fill="{ink}"/>'
        if e == "pie":
            return (f'<ellipse cx="{x}" cy="{y}" rx="{2.6*big}" ry="{3.7*big}" fill="{ink}"/>'
                    f'<path d="M{x} {y} L{x+.7} {y-3.6*big:.1f} A{2.6*big} {3.7*big} 0 0 1 {x+2.5*big:.1f} {y-1.2} Z" fill="#fff" fill-opacity=".9"/>')
        if e in ("gloss", "gloss-pink", "gloss-blue"):
            iris = {"gloss": "#8a4f22", "gloss-pink": "#e0559a", "gloss-blue": "#3a7bd5"}[e]
            return (f'<ellipse cx="{x}" cy="{y}" rx="{3*big}" ry="{3.9*big}" fill="{ink}"/><ellipse cx="{x}" cy="{y+1.4}" rx="{2.3*big}" ry="{2.3*big}" fill="{iris}"/>'
                    f'<circle cx="{x-1}" cy="{y-1.7}" r="{1.25*big}" fill="#fff"/><circle cx="{x+1.1}" cy="{y+1.6}" r=".6" fill="#fff"/>')
        if e == "whiteoval":
            return (f'<ellipse cx="{x}" cy="{y-.6}" rx="{3.1*big}" ry="{4.4*big}" fill="#fff" stroke="{ink}" stroke-width=".9"/>'
                    f'<ellipse cx="{x+.6}" cy="{y+.6}" rx="{1.5*big}" ry="{2.2*big}" fill="{ink}"/><circle cx="{x+.1}" cy="{y-.4}" r=".5" fill="#fff"/>')
        if e == "lopsided":
            k = 1.25 if side < 0 else .85
            return (f'<circle cx="{x}" cy="{y}" r="{3.4*k*big:.1f}" fill="#fff" stroke="{ink}" stroke-width="1.1"/><circle cx="{x+.6}" cy="{y+.4}" r="{1.3*k*big:.1f}" fill="{ink}"/>')
        if e == "almond":
            return (f'<path d="M{x-3.6} {y}Q{x} {y-2.6} {x+3.6} {y}Q{x} {y+1.8} {x-3.6} {y}Z" fill="#fff" stroke="{ink}" stroke-width=".8"/><circle cx="{x}" cy="{y-.1}" r="1.3" fill="{ink}"/>')
        if e == "button":
            return f'<circle cx="{x}" cy="{y}" r="{2.6*big}" fill="{ink}"/><circle cx="{x-.9}" cy="{y-1}" r=".9" fill="#fff" fill-opacity=".85"/>'
        return f'<circle cx="{x}" cy="{y}" r="{2.3*big}" fill="{ink}"/>'
    if kind == "closed":
        return closed(-8) + closed(8)
    if kind == "flat":
        return flat(-8) + flat(8)
    if kind == "wide":
        out = opened(-8, big=1.2, side=-1) + opened(8, big=1.2, side=1)
        if st["eye"] in ("dot", "ring", "button"):
            out += f'<circle cx="-8.8" cy="-3.6" r=".8" fill="#fff"/><circle cx="7.2" cy="-3.6" r=".8" fill="#fff"/>'
        return out
    if kind == "up":
        return opened(-6.5, -4, side=-1) + opened(9.5, -4, side=1)
    if kind == "wink":
        return closed(-8) + opened(8, side=1)
    # "open": blinks now and then in styles with glossy eyes
    o = opened(-8, side=-1) + opened(8, side=1)
    if st["eye"].startswith("gloss"):
        return (f'<g{A("lvblinko", 3)}>{o}</g><g class="lv-shut"{A("lvblinkc", 3)}>{closed(-8)}{closed(8)}</g>')
    return o

def mouth(st, kind, neon=False):
    ink = st["ink"]
    if st.get("grin") and kind in ("smile", "big", "o"):
        return (f'<path d="M-7 4 Q0 13.5 7 4 Q0 7 -7 4Z" fill="{ink}"/>' +
                ('<path d="M-3.2 7.6 Q0 10.4 3.2 7.6 Q0 9 -3.2 7.6Z" fill="#c4473a"/>' if kind != "o" else ""))
    f = (lambda d: f'<path d="{d}" fill="none" stroke="{ink}" stroke-width="1.6" stroke-linecap="round"/>')
    e = (lambda rx, ry: f'<ellipse cy="{6+ry-3:.1f}" rx="{rx}" ry="{ry}" fill="{"none" if neon else ink}"' + (f' stroke="{ink}" stroke-width="1.3"' if neon else '') + '/>')
    if kind == "o": return e(2.2, 3)
    if kind == "big": return e(3, 4.2)
    if kind == "small": return e(1.5, 1.8)
    if kind == "smile": return f("M-3 5q3 2.8 6 0")
    if kind == "flat": return f("M-2 6.5h4")
    if kind == "wobble": return f("M-3.6 7q1.8 -2 3.6 0q1.8 2 3.6 0")
    return ""

def cheeks(st):
    c = st["cheek"]
    if not c: return ""
    k = st["cheek_kind"]
    if k == "hatch":
        return "".join(f'<path d="M{x} 2.4l-1.1 1.8M{x+1.8} 2.4l-1.1 1.8M{x+3.6} 2.4l-1.1 1.8" stroke="{c}" stroke-width=".8" stroke-linecap="round"/>' for x in (-13, 9.4))
    if k == "oval":
        return f'<ellipse cx="-11" cy="3" rx="2.8" ry="1.6" fill="{c}"/><ellipse cx="11" cy="3" rx="2.8" ry="1.6" fill="{c}"/>'
    return f'<circle cx="-10.5" cy="2.6" r="2" fill="{c}"/><circle cx="10.5" cy="2.6" r="2" fill="{c}"/>'

# ---------------------------------------------------------------- extras around the record
LEO = [(23, -21), (25, -27), (24, -33), (28, -37), (33, -35), (35, -30)]
LEOB = [(24, -33), (13, -40), (5, -38), (10, -31), (23, -21)]

def extras(st, kind):
    c, h = st["extra"], st["heart"]
    spin_note = lambda inner, d=0: f'<g{A("lvrise", 2, 5, d)}>{inner}</g>'
    pop = lambda inner, d=0: f'<g{A("lvpop", 1.2, None, d, True)}>{inner}</g>'
    tw = lambda inner, d=0: f'<g{A("lvtw", .8, None, d)}>{inner}</g>'
    if kind in ("sparkles", "headphones", "tonearm"):
        out = tw(star(31, -33, 4.5, c)) + f'<circle cx="37" cy="-18" r=".9" fill="{c}" opacity=".6"/>' + tw(star(-29, 31, 2.4, c), .4)
        if kind == "headphones":
            out = (f'<path d="M-55 -2A55 55 0 0 1 55 -2" fill="none" stroke="{st["rec_line"] or c}" stroke-width="3"/>'
                   f'<rect x="-60" y="-11" width="9" height="22" rx="4.5" fill="{st["lab"] if not str(st["lab"]).startswith("url") else "#E2A54E"}" stroke="{st["ink"]}" stroke-width="1"/>'
                   f'<rect x="51" y="-11" width="9" height="22" rx="4.5" fill="{st["lab"] if not str(st["lab"]).startswith("url") else "#E2A54E"}" stroke="{st["ink"]}" stroke-width="1"/>') + out
        if kind == "tonearm":
            out += (f'<circle cx="50" cy="-50" r="5" fill="{c}" opacity=".85"/><path d="M50 -50 L31 -18 L26 -14" fill="none" stroke="{c}" stroke-width="2.2" stroke-linecap="round" stroke-linejoin="round" opacity=".85"/>')
        return out
    if kind == "notes":
        return spin_note(note(32, -26, .55, c)) + spin_note(note(24, -34, .42, c), 1)
    if kind == "hearts":
        return pop(heart(30, -30, .6, h)) + pop(heart(-28, 30, .32, h), .5)
    if kind == "zz":
        return f'<g fill="{c}" font-family="Space Grotesk, sans-serif" font-weight="700"{A("lvrise", 2.4, 4)}><text x="20" y="-22" font-size="7">z</text><text x="26" y="-30" font-size="10">z</text></g>'
    if kind == "dots":
        return "".join(f'<g{A("lvtw", .9, None, i*.3)}><circle cx="{x}" cy="{y}" r="{r}" fill="{c}"/></g>' for i, (x, y, r) in enumerate(((24, -24, 1.2), (29, -30, 1.7), (35, -37, 2.2))))
    if kind == "burst":
        return pop(star(31, -33, 5.5, c)) + pop(star(-31, -14, 3, c), .3) + pop(star(22, -42, 2.6, c), .6) + pop(star(-29, 31, 3, c), .9)
    if kind == "one":
        return tw(star(-29, 31, 2.4, c))
    if kind == "constellation":
        pts = lambda P: " ".join(f"{x},{y}" for x, y in P)
        return (f'<g{A("lvtw", 1.2, None)}><polyline points="{pts(LEO)}" fill="none" stroke="{c}" stroke-opacity=".55" stroke-width=".6"/>'
                f'<polyline points="{pts(LEOB)}" fill="none" stroke="{c}" stroke-opacity=".55" stroke-width=".6"/>'
                + "".join(f'<circle cx="{x}" cy="{y}" r="{1.2 if i in (0, 4) else .8}" fill="{c}"/>' for i, (x, y) in enumerate(LEO + LEOB[1:4])) + '</g>')
    return ""

# ---------------------------------------------------------------- record
def shine_shape(st):
    c, o, k = st["shine"], st["shine_op"], st["shine_kind"]
    if k == "band":
        return f'<path d="M-36 -22A43 43 0 0 1 -16 -40L-12 -33A35 35 0 0 0 -29 -18Z" fill="{c}" fill-opacity="{o}"/><path d="M34 24A43 43 0 0 1 22 37L18 31A35 35 0 0 0 28 20Z" fill="{c}" fill-opacity="{o*.5}"/>'
    if k == "boomerang":
        return f'<path d="M-34 -28Q-22 -44 -4 -44Q-20 -38 -28 -22Z" fill="{c}" fill-opacity="{o}"/>'
    if k == "strip":
        return f'<path d="M-30 -32L-8 -44L-6 -39L-27 -28Z" fill="{c}" fill-opacity="{o}"/>'
    if k == "facet":
        return f'<path d="M0 0L-24 -40L0 -46Z" fill="{c}" fill-opacity="{o*.6}"/>'
    return f'<path d="M-33 -30A44 44 0 0 1 -8 -43" fill="none" stroke="{c}" stroke-opacity="{o}" stroke-width="3.5" stroke-linecap="round"/>'

def spinner(st, inner):
    n, d = st["spin"]
    return f'<g{A("lvspin", d, n, 0, True)}><circle r="47" fill="none"/>{inner}</g>'

def boil_frames(make):
    """Three held drawings of the same shape, shown in turn: lines that 'boil' like hand-inked animation."""
    return "".join(f'<g class="lv-bf lv-bf{i}" style="animation:lvb3 .25s linear infinite {-i*.0833:.4f}s">{make(i)}</g>' for i in range(3))

def record_fill(st):
    rough = st["rough"]
    line = f' stroke="{st["rec_line"]}" stroke-width="{st["rec_w"]}"' if st["rec_line"] else ''
    def base(i=0):
        d = rough_circle(46, rough or 1.4, 44, seed=11 + i) if (rough or st["boil"]) else None
        shape = f'<path d="{d}"' if d else '<circle r="46"'
        s = f'{shape} fill="{st["rec"]}"{line}/>'
        if st.get("rec_stitch"):
            s += f'<circle r="43" fill="none" stroke="{st["rec_line"]}" stroke-width="1" stroke-dasharray="3 2.4"/>'
        if st["rec_pat"]:
            s += f'{shape} fill="url(#{st["rec_pat"]})"/>'
        return s
    out = boil_frames(base) if st["boil"] else base()
    if st.get("facets"):
        cols = ["#2b2b33", "#3a3a46", "#24242c", "#45455a", "#30303a", "#3d3d4c"]
        pts = [(46 * math.cos(2 * math.pi * i / 6 - math.pi / 2), 46 * math.sin(2 * math.pi * i / 6 - math.pi / 2)) for i in range(6)]
        out = "".join(f'<path d="M0 0L{pts[i][0]:.1f} {pts[i][1]:.1f}L{pts[(i+1)%6][0]:.1f} {pts[(i+1)%6][1]:.1f}Z" fill="{cols[i]}"/>' for i in range(6))
    if st["grooves"] and st["groove_n"]:
        rs = [24 + (20 * k / max(1, st["groove_n"])) + 2 for k in range(st["groove_n"])]
        dash = f' stroke-dasharray="{st["groove_dash"]}"' if st["groove_dash"] else ''
        out += f'<g fill="none" stroke="{st["grooves"]}" stroke-width=".8"{dash}>' + "".join(f'<circle r="{r:.1f}"/>' for r in rs) + '</g>'
    out += spinner(st, shine_shape(st))
    return out

def label_fill(st, mood):
    _, _, ek, mk, _ = mood
    line = f' stroke="{st["lab_line"]}" stroke-width="{st["lab_w"]}"' if st["lab_line"] else ''
    def lab(i=0):
        if st["boil"] or st.get("rough_lab"):
            return f'<path d="{rough_circle(20, st.get("rough_lab") or 1.0, 28, seed=31 + i)}" fill="{st["lab"]}"{line}/>'
        return f'<circle r="20" fill="{st["lab"]}"{line}/>'
    if st["lab_offset"]:
        out = f'<circle cx="1.8" cy="-1.6" r="20" fill="{st["lab"]}"/><circle r="20" fill="none" stroke="{st["lab_line"]}" stroke-width="{st["lab_w"]}"/>'
    else:
        out = boil_frames(lab) if st["boil"] else lab()
    if st["lab_rings"]:
        out += "".join(f'<circle r="{r}" fill="none" stroke="{c}" stroke-width="2.4"/>' for r, c in zip((17.5, 15), st["lab_rings"]))
    if st["lab_pat"]:
        out += f'<circle r="20" fill="url(#{st["lab_pat"]})"/>'
    if st["lab_shade"]:
        out += f'<path d="M7 -18.7A20 20 0 0 1 7 18.7A24 24 0 0 0 7 -18.7Z" fill="{st["lab_shade"]}"/>'
    if st.get("lab_stitch"):
        out += f'<circle r="17.5" fill="none" stroke="#fff6e6" stroke-width=".8" stroke-dasharray="2.2 1.8"/>'
    if st["gloss"]:
        out += '<ellipse cx="-6" cy="-12" rx="8" ry="3.4" fill="#fff" fill-opacity=".55" transform="rotate(-20 -6 -12)"/>'
    out += cheeks(st) + eyes(st, ek) + mouth(st, mk)
    return out

def bob_wrap(st, inner):
    b = st["bob"]
    if b == "step": return f'<g{A("lvbob", st["bob_s"])}>{inner}</g>'
    if b == "squash": return f'<g style="animation:lvsquash {st["bob_s"]}s steps(1,end) infinite;transform-box:fill-box;transform-origin:50% 100%">{inner}</g>'
    if b == "jitter": return f'<g{A("lvjit", .5)}>{inner}</g>'
    if b == "flicker": return f'<g{A("lvflick", st["bob_s"])}>{inner}</g>'
    return inner

# ---------------------------------------------------------------- whole drawings by mode
def draw_fill(st, mood):
    ek = mood[4]
    body = record_fill(st) + label_fill(st, mood)
    if st["flat_shadow"]:
        body = f'<path d="M32.5 -32.5L80 15L80 80L15 80L-32.5 32.5Z" fill="{st["flat_shadow"]}"/>' + body
    flt = f' filter="url(#lv-{st["filt"]})"' if st["filt"] else ''
    return bob_wrap(st, f'<g{flt}>{body}</g>') + f'<g{flt}>{extras(st, ek)}</g>'

def draw_neon(st, mood):
    _, _, ek, mk, xk = mood
    L, lab = st["rec_line"], st["lab"]
    flt = f' filter="url(#lv-{st["filt"]})"' if st["filt"] else ''
    def rec(i=0):
        d = rough_circle(46, 1.2, 40, seed=50 + i) if st["boil"] else None
        return (f'<path d="{d}"' if d else '<circle r="46"') + f' fill="{st["rec"]}" stroke="{L}" stroke-width="{st["rec_w"]}"/>'
    out = boil_frames(rec) if st["boil"] else rec()
    out += f'<g fill="none" stroke="{st["grooves"]}" stroke-width=".7" stroke-opacity=".5"><circle r="30"/><circle r="38"/></g>'
    out += spinner(st, shine_shape(st))
    def lb(i=0):
        d = rough_circle(20, .9, 26, seed=70 + i) if st["boil"] else None
        return (f'<path d="{d}"' if d else '<circle r="20"') + f' fill="none" stroke="{lab}" stroke-width="1.8"/>'
    out += boil_frames(lb) if st["boil"] else lb()
    out += cheeks(st) + eyes(st, ek, True) + mouth(st, mk, True)
    return bob_wrap(st, f'<g{flt}>{out}</g>') + f'<g{flt}>{extras(st, xk)}</g>'

def draw_riso(st, mood):
    _, _, ek, mk, xk = mood
    i1, i2 = st["ink1"], st["ink2"]
    s1 = dict(st, ink=i1, eye="dot", cheek=None, grin=False)
    blue = (f'<g style="mix-blend-mode:multiply"><circle r="46" fill="{i1}"/><g fill="none" stroke="#fff" stroke-opacity=".35" stroke-width="1.1"><circle r="29"/><circle r="35"/><circle r="41"/></g>'
            f'<circle r="20" fill="{st["bg"]}"/>{eyes(s1, ek)}{mouth(s1, mk)}</g>')
    s2 = dict(st, extra=i2, heart=i2, cheek=i2, cheek_kind="dot", rec_line=i2, lab=i2, ink=i2)
    pink = (f'<g style="mix-blend-mode:multiply;color:{i2};animation:lvmis .66s steps(1,end) infinite"><circle r="20" fill="url(#ri-dots)"/><circle r="20" fill="{i2}" fill-opacity=".45"/>'
            f'{cheeks(s2)}{spinner(st, f"""<path d="M-33 -30A44 44 0 0 1 -8 -43" fill="none" stroke="{i2}" stroke-width="5" stroke-linecap="round"/>""")}'
            f'{extras(s2, xk)}</g>')
    return blue + pink

def draw_glass(st, mood):
    _, _, ek, mk, xk = mood
    lead = "#1d1712"
    jewels = ["#1f4e8c", "#6a2c8c", "#1f6b5a", "#8c1f3a", "#2f3f8c", "#5a1f6b", "#1f5e8c", "#7a2a4a", "#1f6b6b", "#3a2a8c"]
    out = ""
    n = 10
    for i in range(n):
        a0, a1 = 2 * math.pi * i / n, 2 * math.pi * (i + 1) / n
        out += (f'<path d="M{20*math.cos(a0):.1f} {20*math.sin(a0):.1f}L{46*math.cos(a0):.1f} {46*math.sin(a0):.1f}'
                f'A46 46 0 0 1 {46*math.cos(a1):.1f} {46*math.sin(a1):.1f}L{20*math.cos(a1):.1f} {20*math.sin(a1):.1f}Z" fill="{jewels[i]}" stroke="{lead}" stroke-width="2.2"/>')
    out += f'<circle r="33" fill="none" stroke="{lead}" stroke-width="1.6"/>'
    out += spinner(st, '<path d="M-30 -32L-8 -44L-6 -38L-26 -27Z" fill="#fff" fill-opacity=".35"/>')
    amb = ["#f2b24a", "#e89a2e", "#f5c46a", "#e8a23a", "#f2b24a", "#f0ba5a"]
    for i in range(6):
        a0, a1 = 2 * math.pi * i / 6, 2 * math.pi * (i + 1) / 6
        out += (f'<path d="M0 0L{20*math.cos(a0):.1f} {20*math.sin(a0):.1f}A20 20 0 0 1 {20*math.cos(a1):.1f} {20*math.sin(a1):.1f}Z" fill="{amb[i]}" stroke="{lead}" stroke-width=".7" stroke-opacity=".5"/>')
    out += f'<circle r="20" fill="none" stroke="{lead}" stroke-width="2.4"/><circle r="46" fill="none" stroke="{lead}" stroke-width="3"/>'
    sg = dict(st, ink=lead, eye="dot", cheek="#c0392b", cheek_kind="dot", grin=False, extra="#ffe08a", heart="#c0392b", rec_line=lead, lab="#f2b24a")
    out += cheeks(sg) + eyes(sg, ek) + mouth(sg, mk)
    return out + extras(sg, xk)

# ---- pixel: a 16 by 16 sprite
PX_EYES = {
    "closed": [(5, 7), (6, 8), (7, 7), (9, 7), (10, 8), (11, 7)], "flat": [(5, 8), (6, 8), (9, 8), (10, 8)],
    "open": [(6, 7), (9, 7)], "wide": [(6, 6), (6, 7), (9, 6), (9, 7)],
    "up": [(6, 6), (10, 6)], "wink": [(5, 7), (6, 8), (7, 7), (10, 7)],
}
PX_MOUTH = {"o": [(7, 10)], "big": [(7, 10), (8, 10), (7, 11), (8, 11)], "small": [(8, 10)],
            "smile": [(6, 10), (7, 11), (8, 11), (9, 10)], "flat": [(7, 10), (8, 10)], "wobble": [(6, 11), (7, 10), (8, 11), (9, 10)]}
PX_EXTRA = {
    "note": [(13, 0), (13, 1), (14, 0), (13, 2), (12, 2), (12, 3)], "heart": [(12, 1), (14, 1), (11, 2), (12, 2), (13, 2), (14, 2), (15, 2), (12, 3), (13, 3), (14, 3), (13, 4)],
    "sparkle": [(14, 0), (13, 1), (14, 1), (15, 1), (14, 2)], "z": [(12, 0), (13, 0), (14, 0), (13, 1), (12, 2), (13, 2), (14, 2)],
    "dots": [(12, 3), (13, 2), (15, 0)], "stars": [(11, 1), (13, 0), (15, 2), (14, 4), (12, 3)],
}

def draw_pixel(st, mood):
    _, _, ek, mk, xk = mood
    p = st["px"]; P = 8; out = []
    def px(x, y, c): out.append(f'<rect x="{x*P-64}" y="{y*P-64}" width="{P}" height="{P}" fill="{c}"/>')
    for y in range(16):
        for x in range(16):
            d = math.hypot(x - 7.5, y - 7.5)
            if d <= 7.3:
                c = p["rim"] if d > 6.4 else p["rec"]
                if 4.4 < d <= 6.4 and (x + y) % 5 == 0: c = p["groove"]
                if p.get("dither") and d > 6.4 and (x + y) % 2: c = p["dither"]
                if d <= 4.3: c = p["lab"]
                if p.get("lablight") and d <= 4.3 and x + y < 12: c = p["lablight"]
                px(x, y, c)
    for x, y in PX_EYES[ek]: px(x, y, p["ink"])
    for x, y in PX_MOUTH[mk]: px(x, y, p["ink"])
    px(4, 9, p["cheek"]); px(11, 9, p["cheek"])
    spots = [[(3, 3), (4, 2)], [(12, 3), (13, 4)], [(12, 12), (11, 13)], [(3, 12), (2, 11)]]
    n, d = st["spin"]
    frames = "".join(f'<g class="lv-bf{" lv-bf0" if i == 0 else ""}" style="animation:lvf4 {d}s linear infinite {-(d/4)*(4-i)%d:.3f}s">'
                     + "".join(f'<rect x="{x*P-64}" y="{y*P-64}" width="{P}" height="{P}" fill="{p["shine"]}"/>' for x, y in s) + '</g>' for i, s in enumerate(spots))
    sprite = {"sparkles": "sparkle", "headphones": "sparkle", "tonearm": "sparkle", "notes": "note", "hearts": "heart", "zz": "z",
              "dots": "dots", "burst": "stars", "one": "sparkle", "constellation": "stars"}[xk]
    col = p["heart"] if sprite == "heart" else p["extra"]
    ex = f'<g{A("lvbob", .66)}>' + "".join(f'<rect x="{x*P-64}" y="{y*P-64}" width="{P}" height="{P}" fill="{col}"/>' for x, y in PX_EXTRA[sprite]) + '</g>'
    if xk == "headphones":
        ex += "".join(f'<rect x="{x*P-64}" y="{y*P-64}" width="{P}" height="{P}" fill="{p["extra"]}"/>' for x, y in [(0, 6), (0, 7), (0, 8), (15, 6), (15, 7), (15, 8), (1, 5), (14, 5)])
    return '<g shape-rendering="crispEdges">' + "".join(out) + frames + ex + '</g>'

def draw(st, mood):
    m = st["mode"]
    inner = {"fill": draw_fill, "neon": draw_neon, "riso": draw_riso, "glass": draw_glass, "pixel": draw_pixel}[m](st, mood)
    over = ""
    if st["overlay"] == "grain":
        over = '<rect x="-64" y="-64" width="128" height="128" filter="url(#lv-grain)"/>'
    elif st["overlay"] == "scan":
        over = '<g opacity=".18">' + "".join(f'<rect x="-64" y="{y}" width="128" height="1" fill="#000"/>' for y in range(-64, 64, 3)) + '</g>'
    return inner + over

def svg(st, mood, size):
    return (f'<svg class="lv" viewBox="-64 -64 128 128" width="{size}" height="{size}" aria-hidden="true" '
            f'style="display:block;overflow:hidden">{draw(st, mood)}</svg>')


# ---------------------------------------------------------------- which style for which signal
BY_KEY = {s["key"]: s for s in STYLES}
ERA_POOLS = {  # a decade can have more than one look; one is picked for each signal
    1930: ["hose", "hose-night", "hose-twostrip"],
}
OTHERS = [s["key"] for s in STYLES if s["family"] not in ("Eras",)]   # the app's own, anime, pixel, paper, riso, new ones


def for_year(year, seed=""):
    """The era style for a song's year (and a variation of it where the decade has several)."""
    if not year:
        return None
    rnd = random.Random(seed)
    if year >= 2020:
        return "app"
    decade = year // 10 * 10
    if decade in ERA_POOLS:
        return rnd.choice(ERA_POOLS[decade])
    for s in STYLES:
        if s["family"] == "Eras" and s["years"] and s["years"][0] <= year <= s["years"][1]:
            return s["key"]
    return "app"


def any_style(seed=""):
    return random.Random(seed).choice(OTHERS)


def card(key, size=56):
    st = BY_KEY.get(key) or BY_KEY["app"]
    return {"key": st["key"], "name": st["name"], "era": st["era"] or "", "bg": st["bg"],
            "work": svg(st, GEN, size), "found": svg(st, MOODS[6], size)}
