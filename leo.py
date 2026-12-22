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
MOODS_NEW = [
    ("shufoff",    "Shuffle off",   "flat",      "small", "shufoff"),
    ("endoff",     "Endless off",   "closed",    "flat",  "endoff"),
    ("heartoff",   "Heart removed", "closed",    "flat",  "heartoff"),
    ("hpclassic",  "Classic cans",  "closed",    "smile", "hpclassic"),
    ("hpstudio",   "Studio",        "closed",    "smile", "hpstudio"),
    ("hpfoam",     "Foam pads",     "closed",    "smile", "hpfoam"),
    ("hpfoam2",    "Foam straight", "closed",    "smile", "hpfoam2"),
    ("hpfoam3",    "Foam mirrored", "closed",    "smile", "hpfoam3"),
    ("hpfoam4",    "Foam coiled",   "closed",    "smile", "hpfoam4"),
    ("hppop",      "Two-tone",      "closed",    "smile", "hppop"),
    ("kiss",       "Kiss",          "closed",    "kiss",  "kiss"),
    ("cool",       "Cool",          "shades",    "smirk", "coolx"),
    ("download",   "Downloading",   "up",        "o",     "dl"),
    ("dlring",     "Progress ring", "up",        "o",     "dlring"),
    ("dlcloud",    "From the cloud","up",        "o",     "dlcloud"),
    ("dlstack",    "Into the sleeve","closed",   "smile", "dlstack"),
    ("shuffle",    "Shuffle",       "wink",      "smile", "shuf"),
    ("offline",    "Offline",       "flat",      "flat",  "off"),
]
MOODS_POP = [      # picked one by one for the popups and empty panels
    ("asleep",     "Fast asleep",    "asleep", "snore",  "moon"),
    ("endless",    "Endless search", "closed", "smile",  "infbadge"),
    ("quote",      "Loved line",     "closed", "big",    "quote"),
    ("saved",      "Bookmarked",     "closed", "smile",  "saved"),
    ("tick",       "All done",       "closed", "smile",  "tick"),
    ("swap",       "Swapping",       "up",     "wobble", "swap"),
    ("friend",     "New friend",     "wide",   "smile",  "friend"),
    ("sad",        "Sad",            "sad",    "frown",  "one"),
    ("sadalert",   "Something went wrong", "sad", "frown", "alert"),
    ("queue",      "On the list",    "closed", "smile",  "queue"),
    ("breaking",   "Heart breaks",   "sad",    "frown",  "breaking"),
    ("dusted",     "Turns to dust",  "sad",    "wobble", "nothing"),
    ("empty",      "Empty sleeve",   "up",     "flat",   "emptysleeve"),
    ("frame",      "New picture",    "wide",   "o",      "frame"),
    ("loop",       "Round again",    "closed", "o",      "loop"),
    ("loopoff",    "Repeat off",     "flat",   "small",  "loopoff"),
    ("pulse",      "Healthy",        "closed", "smile",  "pulse"),
    ("venn",       "What they share", "closed", "smile", "venn"),
    ("crate",      "Digging the crates", "down", "small", "crate"),
    ("unplugged",  "Unplugged",      "sad",    "frown",  "plug"),
    ("dust",       "Dust ball",      "flat",   "small",  "dust"),
    ("yawn",       "Yawning",        "flat",   "big",    "zz"),
    ("gift",       "A present",      "wide",   "o",      "gift"),
    ("search",     "Searching",      "up",     "small",  "search"),
    ("alert",      "Uh-oh",          "open",   "wobble", "alert"),
    ("coolinf",    "Endless on",     "shades", "smirk",  "coolinf"),
    ("trench",     "In a trench coat", "hidden", "flat", "trench"),
]
GEN = ("generating", "Generating", "closed", "o", "notes")      # the progress-card animation

# ---------------------------------------------------------------- styles
B = dict(mode="fill", bg="#141210", rec="#121010", rec_line="#3A3438", rec_w=2, rough=0, boil=False,
         grooves="#2A2626", groove_n=5, groove_dash=None, rec_pat=None,
         shine="#ffffff", shine_op=.25, shine_kind="arc",
         lab="#E2A54E", lab_line=None, lab_w=0, lab_shade=None, lab_pat=None, lab_offset=False, lab_rings=None,
         ink="#1A1210", lw=1.6, cheek="#C98C45", cheek_kind="dot", eye="dot", grin=False,
         extra="#F4F1EC", heart="#E8636B", filt=None, overlay=None,
         spin=(8, 1.33), bob="step", bob_s=.5, fps="12 fps", flat_shadow=None, gloss=False, halo=None, halo_w=5, tron=False, aero=False)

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
    S("memphis", "Memphis eighties", "Eras", "1980s Memphis design: a pink backdrop with confetti dots and a teal stripe, a black record with a thick outline, a yellow label and a teal glint.",
      era="1980s", years=(1980, 1989),
      bg="radial-gradient(circle at 14% 18%,#19c5c0 0 7px,transparent 8px),radial-gradient(circle at 86% 82%,#ffd83a 0 9px,transparent 10px),radial-gradient(circle at 82% 14%,#7a4cff 0 5px,transparent 6px),linear-gradient(135deg,transparent 0 76%,#19c5c0 76% 83%,transparent 83%),#ffb3d5",
      rec="#1b1030", rec_line="#000", rec_w=3, grooves="#3a2a5c", groove_n=3, shine="#19c5c0", shine_op=.9,
      lab="#ffd83a", lab_line="#000", lab_w=2.4, ink="#1b1030", cheek="#ff4fa3", eye="dot", extra="#19c5c0", heart="#ff4fa3", spin=(8, 1), bob="step", bob_s=.5),
    S("toon90", "Nineties cartoon", "Eras", "1990s TV cartoon: lopsided eyes, wobbly boiling outlines, loud colours, a bit gross in a good way.",
      era="1990s", years=(1990, 1999), bg="#8ee04f", rec="#2a1840", rec_line="#120a1c", rec_w=3.5, boil=True, grooves="#3e2760", groove_n=3,
      shine="#ff7ad9", shine_op=1, lab="#ff9a1f", lab_line="#120a1c", lab_w=2.6, lab_shade="#c4590c", ink="#120a1c", cheek="#ff4f8b",
      eye="lopsided", extra="#120a1c", heart="#ff2e6e", spin=(8, 1), bob="squash", bob_s=.5),
    S("y2k", "Y2K gloss", "Eras", "2000s, kept minimal: a clean white-to-sky backdrop, one navy glass record with a single gel highlight and an aqua orb for the label, the way an iPod ad or a Web 2.0 button looked.",
      era="2000s", years=(2000, 2009), aero=True,
      bg="radial-gradient(circle at 50% 38%,#ffffff 0,#e6f5fc 60%,#cbe9f7 100%)",
      rec="#0d3a5a", rec_line="#bfe6f7", rec_w=1.6, grooves="#4b8fb5", groove_n=2, shine="#fff", shine_op=.55, lab="url(#aqua)", lab_line="#2a8fd0", lab_w=1.2,
      ink="#0d3b5c", cheek="#ff9ccb", eye="gloss", extra="#1aa3e0", heart="#ff5fa8", spin=(12, 1.5), gloss=True),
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

    S("clay", "Claymation", "New", "Modelled in clay: rounded, softly lit, a fingerprint shine, shapes that shift a touch between frames.",
      bg="radial-gradient(circle at 50% 40%,#fbe3c8 0%,#e7b98f 100%)", rec="url(#clayrec)", rec_line=None, rec_w=0, rough=1.2, boil=True, grooves="#2a2526", groove_n=3,
      shine="#ffffff", shine_op=.35, lab="url(#claylab)", ink="#2a1a12", cheek="#e8826a", eye="button", extra="#fff", heart="#e8505b",
      filt="shadow", spin=(6, 1), bob="jitter", fps="stop-motion, 8 fps", gloss=True),
    S("glass", "Stained glass", "New", "Leaded glass: jewel-coloured panes, dark leading between them, light glowing through.", mode="glass",
      bg="radial-gradient(circle,#2a2018 0%,#0d0a08 80%)", spin=(4, 2), fps="4 frames, held"),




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
<radialGradient id="aerorec" cx=".5" cy=".42" r=".75"><stop offset="0" stop-color="#1f7aa8"/><stop offset=".65" stop-color="#0b3a58"/><stop offset="1" stop-color="#06233a"/></radialGradient>
<linearGradient id="aerogloss" x1="0" y1="0" x2="0" y2="1"><stop offset="0" stop-color="#fff" stop-opacity=".9"/><stop offset="1" stop-color="#fff" stop-opacity=".05"/></linearGradient>
<radialGradient id="aerobub" cx=".35" cy=".3" r=".8"><stop offset="0" stop-color="#fff" stop-opacity=".95"/><stop offset=".5" stop-color="#bfeaff" stop-opacity=".25"/><stop offset="1" stop-color="#6fc7ef" stop-opacity=".45"/></radialGradient>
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
@keyframes lvb2{0%,49.9%{visibility:visible}50%,100%{visibility:hidden}}
@keyframes lvshk{0%{transform:translate(0,0)}25%{transform:translate(1px,-.8px)}50%{transform:translate(-.8px,.6px)}75%{transform:translate(.6px,.8px)}}
@keyframes lvbang{0%{transform:rotate(12deg) translateY(-2px)}25%{transform:rotate(-16deg) translateY(4px)}50%{transform:rotate(12deg) translateY(-2px)}75%{transform:rotate(-16deg) translateY(4px)}}
@keyframes lvdrop{0%{transform:translateY(0);opacity:0}12%{opacity:1}80%{transform:translateY(26px);opacity:1}100%{transform:translateY(30px);opacity:0}}
@keyframes lvbop{0%{transform:rotate(-8deg)}25%{transform:rotate(0) translateY(-2px)}50%{transform:rotate(8deg)}75%{transform:rotate(0) translateY(-2px)}}
@keyframes lvswing{0%{transform:rotate(-70deg)}12%{transform:rotate(-30deg)}24%{transform:rotate(12deg)}36%{transform:rotate(-5deg)}48%,100%{transform:none}}
@keyframes lvleap{0%{transform:none}12%{transform:translateY(3px) scale(1.1,.86)}24%{transform:translateY(-9px) scale(.9,1.12)}36%{transform:translateY(-13px)}48%{transform:translateY(-5px)}60%{transform:translateY(2px) scale(1.1,.9)}72%,100%{transform:none}}
@keyframes lvshade{0%{transform:none;opacity:.32}24%{transform:scale(.7);opacity:.22}36%{transform:scale(.55);opacity:.14}48%{transform:scale(.8);opacity:.22}60%{transform:scale(1.15);opacity:.36}72%,100%{transform:none;opacity:.32}}
@keyframes lvbeat{0%{transform:scale(1)}15%{transform:scale(1.18)}30%{transform:scale(.96)}45%,100%{transform:scale(1)}}
@keyframes lvfill{0%{stroke-dashoffset:100}20%{stroke-dashoffset:80}40%{stroke-dashoffset:60}60%{stroke-dashoffset:40}80%{stroke-dashoffset:20}100%{stroke-dashoffset:0}}
@keyframes lvend{0%,79.9%{visibility:hidden}80%,100%{visibility:visible}}
@keyframes lvfall{0%{transform:translateY(0);opacity:0}20%{opacity:1}80%{transform:translateY(20px);opacity:1}100%{transform:translateY(24px);opacity:0}}
@keyframes lvfloat2{0%{transform:translate(0,0)}25%{transform:translate(1px,-3px)}50%{transform:translate(-1px,-5px)}75%{transform:translate(1px,-2px)}}
@keyframes lvsnore{0%{transform:scale(.35)}20%{transform:scale(.6)}40%{transform:scale(.85)}60%{transform:scale(1.05)}75%{transform:scale(.8)}88%{transform:scale(.5)}}
@keyframes lvhbeat{0%,22%,46%,100%{transform:scale(1);animation-timing-function:ease-out}10%{transform:scale(1.13);animation-timing-function:ease-in}34%{transform:scale(1.13);animation-timing-function:ease-in}60%{transform:translateX(-.5px)}68%{transform:translateX(.6px)}76%{transform:translateX(-.8px)}84%{transform:translateX(.9px)}92%{transform:translateX(-.6px)}}
@keyframes lvhcrack{from{stroke-dashoffset:1}to{stroke-dashoffset:0}}
@keyframes lvhold{from,to{opacity:1}}
@keyframes lvhl{0%{transform:none;animation-timing-function:cubic-bezier(.1,.8,.3,1)}22%{transform:translate(-4.6px,-1.5px) rotate(-16deg);animation-timing-function:ease-in-out}42%{transform:translate(-3.4px,0) rotate(-11deg);animation-timing-function:ease-in-out}100%{transform:translate(-4.4px,3px) rotate(-16deg)}}
@keyframes lvhr{0%{transform:none;animation-timing-function:cubic-bezier(.1,.8,.3,1)}22%{transform:translate(4.6px,-1.5px) rotate(16deg);animation-timing-function:ease-in-out}42%{transform:translate(3.4px,0) rotate(11deg);animation-timing-function:ease-in-out}100%{transform:translate(4.4px,4.5px) rotate(18deg)}}
@keyframes lvshard{0%{transform:none;opacity:1}100%{transform:translate(var(--x),var(--y)) rotate(var(--r));opacity:0}}
@keyframes lvsweep{from{transform:translateX(70px)}to{transform:translateX(-118px)}}
@keyframes lvmote{0%{transform:none;opacity:0}7%{opacity:1}55%{opacity:.85}100%{transform:translate(var(--x),var(--y)) rotate(var(--r));opacity:0}}
@keyframes lvshifty{0%,30%{transform:translateX(-2.3px)}38%,72%{transform:translateX(2.3px)}80%,100%{transform:translateX(-2.3px)}}
@keyframes lvflip{0%,30%,100%{transform:none}12%{transform:translateY(-9px) rotate(-5deg)}18%{transform:translateY(-9px) rotate(-5deg)}}
@keyframes lvroll{0%{transform:translateX(5px) rotate(0)}25%{transform:translate(2px,-3px) rotate(-60deg)}50%{transform:translateX(-2px) rotate(-120deg)}75%{transform:translate(2px,-2px) rotate(-60deg)}}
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
    if kind == "hearteyes":
        return "".join(f'<g{A("lvpop", 1.1, None, d, True)}>{heart(x, -2.4, .62, st["heart"])}</g>' for x, d in ((-8, 0), (8, .2)))
    if kind == "shades":
        return (f'<path d="M-14 -6.5H-2.5V-1.5Q-2.5 3 -7 3H-9.5Q-14 3 -14 -1.5Z" fill="{ink}"/><path d="M14 -6.5H2.5V-1.5Q2.5 3 7 3H9.5Q14 3 14 -1.5Z" fill="{ink}"/>'
                f'<path d="M-2.5 -5H2.5" stroke="{ink}" stroke-width="{lw}"/><path d="M-12 -4.4h3.4M4.6 -4.4h3.4" stroke="#fff" stroke-opacity=".7" stroke-width="1" stroke-linecap="round"/>')
    if kind == "shy":
        bl = st["cheek"] or "#e8736a"
        return (opened(-9.5, -1.5, .85) + opened(6.5, -1.5, .85)
                + f'<ellipse cx="-12" cy="4.4" rx="4" ry="2.2" fill="{bl}" fill-opacity=".6"/><ellipse cx="12" cy="4.4" rx="4" ry="2.2" fill="{bl}" fill-opacity=".6"/>')
    if kind == "sad":
        return (opened(-8, -1.2, 1.0) + opened(8, -1.2, 1.0)
                + f'<path d="M-13 -6.5l8 -3.2M13 -6.5l-8 -3.2" stroke="{ink}" stroke-width="{lw*.8:.1f}" stroke-linecap="round"/>'
                + f'<path d="M-12.5 3.4q2 3 0 4.6q-2 -1.6 0 -4.6z" fill="#8fd8ff" stroke="{ink}" stroke-width=".7"/>')
    if kind == "hidden": return ""
    if kind == "down":
        return "".join(f'<circle cx="{x}" cy="1.6" r="2.7" fill="{ink}"/><circle cx="{x-.7}" cy=".8" r=".9" fill="#fff" fill-opacity=".85"/><path d="M{x-4} -2.6q4 -1.8 8 0" fill="none" stroke="{ink}" stroke-width="1.3" stroke-linecap="round"/>' for x in (-8, 8))
    if kind == "asleep":         # heavy lids with lashes, not the happy arcs
        lid = lambda x, d: (f'<path d="M{x-5} -2.4q5 5.6 10 0" fill="none" stroke="{ink}" stroke-width="{lw}" stroke-linecap="round"/>'
                            f'<path d="M{x-4.4*d} .2l{-2*d} 2.2M{x-1.4*d} 1.4l{-.9*d} 2.8" stroke="{ink}" stroke-width="1.1" stroke-linecap="round"/>')
        return lid(-8, 1) + lid(8, -1)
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
    if kind == "snore":
        return e(2, 2.3) + f'<g style="animation:lvsnore 2.4s steps(1,end) infinite;transform-origin:3px 5px"><circle cx="7.4" cy="8.4" r="4" fill="#bfe8ff" fill-opacity=".75" stroke="{ink}" stroke-width=".8"/><path d="M5.6 7.2a2.4 2.4 0 0 1 1.6 -1.4" fill="none" stroke="#fff" stroke-width=".9" stroke-linecap="round"/></g>'
    if kind == "smile": return f("M-3 5q3 2.8 6 0")
    if kind == "smirk": return f("M-3 6q4 3 6.4 -1.2")
    if kind == "frown": return f("M-3.4 8q3.4 -3.6 6.8 0")
    if kind == "kiss": return f'<ellipse cx="1" cy="6.6" rx="1.6" ry="2" fill="{ink}"/>'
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

CLOUD_BUB = "M-15 -13H15Q18 -13 18 -10V5Q18 8 15 8H-3L-10 14V8H-15Q-18 8 -18 5V-10Q-18 -13 -15 -13Z"
def props(st, k):
    """What Leo has with him in the popups. Everything sits at the top right, over the record's edge."""
    c, h, ink = st["extra"], st["heart"], st["ink"]
    def lum(x):
        x = str(x); x = "#" + "".join(ch * 2 for ch in x[1:]) if x.startswith("#") and len(x) == 4 else x
        return sum(int(x[i:i+2], 16) * w for i, w in ((1, .3), (3, .59), (5, .11))) if x.startswith("#") and len(x) == 7 else 200
    bg = "#fff6e6" if lum(c) < 120 else "#1c1816"      # the badge behind an icon always contrasts with it
    if h == c or abs(lum(h) - lum(bg)) < 45: h = bg if h == c else c
    lab = st["lab"] if not str(st["lab"]).startswith("url") else "#E2A54E"
    dark = "#1a1210"
    tw = lambda i, d=0: f'<g{A("lvtw", .8, None, d)}>{i}</g>'
    L = lambda d, w=2.2, col=None: f'<path d="{d}" fill="none" stroke="{col or c}" stroke-width="{w}" stroke-linecap="round" stroke-linejoin="round"/>'
    def badge(inner, col=None, slash=False):
        cut = L("M-10 -10L10 10", 3, h) if slash else ""
        return f'<g transform="translate(37 -37) scale(1.22)"><g{A("lvpop", 1.6, None, 0, True)}><circle r="14" fill="{bg}" stroke="{col or c}" stroke-width="1.4"/>{inner}{cut}</g></g>'
    at = lambda i, x=37, y=-35, s=1.2, a="lvfloat2", d=1.6: f'<g transform="translate({x} {y}) scale({s})"><g{A(a, d)}>{i}</g></g>'
    tail = f'<g{A("lvrise", 2, 5, .3)}>{note(-36, 14, .42, c)}</g>'
    shine = tw(star(-34, -28, 4, c))
    INF, REP = "M-9 0C-9 -7 -3 -7 0 0C3 7 9 7 9 0C9 -7 3 -7 0 0C-3 7 -9 7 -9 0Z", "M-7 -1V-2A3 3 0 0 1 -4 -5H7M4 -8L7 -5L4 -2M7 1V2A3 3 0 0 1 4 5H-7M-4 2L-7 5L-4 8"
    if k == "moon":
        return (at(f'<path d="M4 -14A13 13 0 1 0 12 7A11 11 0 0 1 4 -14Z" fill="{lab}" stroke="{ink}" stroke-width="1"/>') + tw(star(-34, -30, 4, c)) + tw(star(14, -52, 3, c), .5)
                + f'<g fill="{c}" font-family="Space Grotesk, sans-serif" font-weight="700"{A("lvrise", 2.4, 4)}><text x="-42" y="6" font-size="9">z</text><text x="-50" y="-6" font-size="13">z</text></g>')
    if k == "infbadge": return badge(L(INF, 2.4)) + tail
    if k == "coolinf": return badge(L(INF, 2.4)) + tw(star(-10, -8, 4.5, "#fff"), .4) + shine
    if k == "quote": return at(f'<path d="{CLOUD_BUB}" fill="{c}" stroke="{ink}" stroke-width="1.3" stroke-linejoin="round"/>' + heart(0, 0, .82, st["heart"] if st["heart"] != c else bg), 35, -37, 1.05) + tail
    if k == "saved": return badge(f'<path d="M-5.5 -8H5.5V8L0 3.6L-5.5 8Z" fill="{lab}"/>') + shine
    if k == "tick": return badge(L("M-6.5 .5L-2 5L7 -5", 3)) + shine
    if k == "swap":              # two arrows passing each other, each a little off centre
        arrow = lambda d, col: L(d, 6.4, bg) + L(d, 3.2, col)
        return (f'<g transform="translate(35 -36)"><g{A("lvshk", .9)}>{arrow("M-17 -6H9M3 -12L9 -6L3 0", c)}</g></g>'
                f'<g transform="translate(35 -36)"><g{A("lvshk", .9, None, .45)}>{arrow("M17 9H-9M-3 3L-9 9L-3 15", lab)}</g></g>') + tail
    if k == "friend": return badge(f'<circle cy="-4" r="3.8" fill="{c}"/><path d="M-7.5 8Q-7 1.5 0 1.5Q7 1.5 7.5 8Z" fill="{c}"/>') + shine
    if k == "alert": return badge(f'<path d="M-1.9 -8.5h3.8l-.8 10h-2.2z" fill="{h}"/><circle cy="6" r="2" fill="{h}"/>', h)
    if k == "queue": return badge(L("M-7 -5H7M-7 0H2M-7 5H2M7 1.5V8.5M3.5 5H10.5", 2.1)) + tail
    if k == "breaking":          # whole, then it cracks and falls in two; it stays broken
        h = st["heart"]
        crack = "L-3.6 -5.6L3 -1.2L-2.6 4.2L1.6 8.6L0 14"
        go = lambda name, dur, wait, ease="linear": f"animation:{name} {dur}s {ease} {wait}s both"
        def half(outer, name, still, shine=""):      # each half turns about the heart's foot
            return (f'<g transform="translate(0 14)"><g transform="{still}" style="{go(name, 1.5, 1.3)}"><g transform="translate(0 -14)">'
                    f'<path d="M0 -11{crack}{outer}Z" fill="{h}" stroke="{bg}" stroke-width=".8" stroke-linejoin="round"/>{shine}</g></g></g>')
        shard = lambda x, y, dx, dy, a, z: (f'<g transform="translate({x} {y})"><path d="M0 -{z}L{z} {z*.7:.1f}L-{z*.8:.1f} {z*.5:.1f}Z" fill="{h}" opacity="0" '
                                            f'style="--x:{dx}px;--y:{dy}px;--r:{a}deg;animation:lvshard .9s cubic-bezier(.15,.7,.4,1) 1.3s"/></g>')
        gleam = '<path d="M-15 -8Q-14.4 -12.6 -10 -13.4" fill="none" stroke="#fff" stroke-opacity=".6" stroke-width="2" stroke-linecap="round"/>'
        return ('<g transform="translate(31 -32) scale(1.04)"><g style="' + go("lvhbeat", 1.3, 0) + '">'
                + half("C-20 0 -22 -14 -11 -17C-5 -18.6 -1 -15 0 -11", "lvhl", "translate(-4.4 3) rotate(-16)", gleam)
                + half("C20 0 22 -14 11 -17C5 -18.6 1 -15 0 -11", "lvhr", "translate(4.4 4.5) rotate(18)")
                + f'<g opacity="0" style="animation:lvhold 1.3s linear"><path d="M0 14C-20 0 -22 -14 -11 -17C-5 -18.6 -1 -15 0 -11C1 -15 5 -18.6 11 -17C22 -14 20 0 0 14Z" fill="{h}" stroke="{bg}" stroke-width=".8"/>{gleam}<path d="M0 -11{crack}" pathLength="1" stroke-dasharray="1 2" fill="none" stroke="{bg}" stroke-width="2" stroke-linejoin="round" stroke-linecap="round" style="{go("lvhcrack", .55, .72, "ease-in")}"/></g></g>'
                + shard(-1, -6, -9, -13, -120, 2) + shard(1, -1, 13, -9, 150, 1.7) + shard(-1, 4, -14, 2, -90, 1.5) + shard(1, 8, 11, 8, 100, 1.3) + shard(0, -9, 3, -15, 60, 1.3) + '</g>')
    if k == "emptysleeve": return at(f'<rect x="-14" y="-14" width="28" height="28" rx="3" fill="none" stroke="{c}" stroke-width="2.2" stroke-dasharray="5 4"/>', 37, -36, 1.05)
    if k == "frame":
        return at(f'<rect x="-14" y="-14" width="28" height="28" rx="2.5" fill="{c}" stroke="{ink}" stroke-width="1.4"/><rect x="-10.5" y="-10.5" width="21" height="21" fill="{h}"/><circle cx="4" cy="-4" r="3.4" fill="{lab}"/>'
                  f'<path d="M-10.5 10.5V4L-4 -2L3 5L6 2L10.5 6V10.5Z" fill="{dark}"/>') + shine
    if k == "loop": return badge(L(REP, 2)) + tail
    if k == "loopoff": return badge(f'<g opacity=".55">{L(REP, 2)}</g>', None, True)
    if k == "pulse": return badge(L("M-10 0H-5L-2 -7L2 7L5 0H10", 2.4, h)) + shine
    if k == "venn":              # two sounds, and what they share
        return at(f'<circle cx="-6" r="11" fill="{st["heart"]}" fill-opacity=".8"/><circle cx="6" r="11" fill="{lab}" fill-opacity=".8"/><path d="M0 -9.2A11 11 0 0 1 0 9.2A11 11 0 0 1 0 -9.2Z" fill="{c}"/>') + tail
    if k == "crate":             # leaning over a crate of sleeves, flipping through them
        cols = [h, "#5fa8a0", lab, c, "#8f7bc4"]
        sleeve = lambda i, x: (f'<g transform="translate({x} 27)"><g style="animation:lvflip 3s ease-in-out {i*.6:.1f}s infinite both"><rect x="-11" y="0" width="22" height="26" rx="1.6" fill="{cols[i]}" stroke="{ink}" stroke-width="1.3"/>'
                               f'<circle cy="8.5" r="4.6" fill="#1a1210" fill-opacity=".8"/><circle cy="8.5" r="1.5" fill="{cols[i]}"/></g></g>')
        slat = lambda y: f'<rect x="-45" y="{y}" width="90" height="9.4" rx="1.6" fill="#b07d46" stroke="{ink}" stroke-width="1.4"/><path d="M-36 {y+3.2}H-8M4 {y+6}H34" stroke="#8a5c2e" stroke-width="1" stroke-linecap="round"/>'
        return "".join(sleeve(i, x) for i, x in enumerate((-31, -15.5, 0, 15.5, 31))) + slat(41.5) + slat(52) + "".join(f'<rect x="{x}" y="39.5" width="6.5" height="24" rx="1" fill="#96673a" stroke="{ink}" stroke-width="1.3"/>' for x in (-46, 39.5))
    if k == "plug":
        return at(L("M-16 14C-8 14 -9 2 -5 -1", 2.4) + f'<path d="M-8 -5L2 5L7 0A7 7 0 0 0 -3 -10Z" fill="{lab}" stroke="{ink}" stroke-width="1.2"/>' + L("M3 -9l4 -4M7 -5l4 -4", 2.4) + L("M13 2l3 1M4 -17l-1 -3M12 -14l2 -2", 1.6, h), 36, -34, 1.15, "lvshk", .8)
    if k == "dust":
        rnd = random.Random(4)
        fluff = "".join(f'<path d="M{8*math.cos(a):.1f} {8*math.sin(a):.1f}Q{12*math.cos(a+.3):.1f} {12*math.sin(a+.3):.1f} {rnd.uniform(12, 16)*math.cos(a+.15):.1f} {rnd.uniform(12, 16)*math.sin(a+.15):.1f}"/>' for a in [i * math.pi / 8 for i in range(16)])
        ball = (f'<circle r="11.5" fill="#a39a90"/><g fill="none" stroke="#a39a90" stroke-width="1.8" stroke-linecap="round">{fluff}</g>'
                '<path d="M-7 -2C-5 -9 5 -8 6 -2S-1 6 -4 2S1 -5 4 0M-6 5Q1 10 7 4" fill="none" stroke="#6d655d" stroke-width="1.5" stroke-linecap="round"/>')
        puff = lambda x, y, r, d: f'<g{A("lvtw", 1.1, None, d)}><circle cx="{x}" cy="{y}" r="{r}" fill="#a39a90"/></g>'
        return f'<g transform="translate(36 -35) scale(1.1)"><g style="animation:lvroll 2.4s steps(1,end) infinite">{ball}</g></g>' + puff(12, -50, 2, 0) + puff(55, -14, 1.6, .5) + puff(-36, 32, 2, .3)
    if k == "gift":
        return at(f'<rect x="-13" y="-4" width="26" height="17" rx="2" fill="{lab}" stroke="{ink}" stroke-width="1.3"/><rect x="-15" y="-9" width="30" height="7" rx="2" fill="{c}" stroke="{ink}" stroke-width="1.3"/><path d="M-2.4 -9h4.8V13h-4.8z" fill="{h}"/>'
                  + L("M0 -9C-10 -10 -11 -19 -5 -18C-1 -17 0 -12 0 -9C0 -12 1 -17 5 -18C11 -19 10 -10 0 -9", 2.4, h)) + shine
    if k == "search":
        return at(L("M6 6L14 14", 6, ink) + L("M6 6L14 14", 3.4, lab) + f'<circle r="10" fill="{c}" fill-opacity=".22" stroke="{ink}" stroke-width="4.6"/><circle r="10" fill="none" stroke="{c}" stroke-width="2.6"/>' + L("M-5 -3A6 6 0 0 1 0 -6.4", 1.4)) + shine
    if k == "trench":            # collar up, hat down, eyes everywhere
        tan, fold, deep = "#cba36c", "#b0854f", "#7d5a32"
        P = lambda d, f, w=1.4: f'<path d="{d}" fill="{f}" stroke="{ink}" stroke-width="{w}" stroke-linejoin="round"/>'
        ln = lambda d, w=1.2: f'<path d="{d}" fill="none" stroke="{deep}" stroke-width="{w}" stroke-linecap="round" stroke-linejoin="round"/>'
        side = lambda i: f'<g transform="scale({i} 1)">{i and P("M-20 13L-37 -12Q-39 -17 -34 -18L-26 -17Q-22 -15 -21.5 -9L-18.5 8Z", tan)}{P("M-37 -1L-20 9L0 37L-11 47L-20 33L-31 35Z", fold)}{ln("M-44 19L-31 13")}</g>'
        coat = (P("M-49 66C-52 40 -49 18 -36 6L0 36L36 6C49 18 52 40 49 66Z", tan) + ln("M0 37V66") + side(1) + side(-1)
                + P("M-51 51H51V59.5H-51Z", fold) + f'<rect x="-6" y="49.4" width="12" height="11.8" rx="1.6" fill="none" stroke="{deep}" stroke-width="2.4"/>'
                + "".join(f'<circle cx="{x}" cy="{y}" r="2.1" fill="{deep}"/>' for x, y in ((-11, 49 - 5), (11, 49 - 5))))
        look = "".join(f'<ellipse cx="{x}" cy="-1.4" rx="5.4" ry="4.4" fill="#fff"/>' for x in (-8, 8)) + f'<g style="animation:lvshifty 3.2s ease-in-out infinite both"><circle cx="-8" cy="-.8" r="2.5" fill="{dark}"/><circle cx="8" cy="-.8" r="2.5" fill="{dark}"/></g>'
        hat = (P("M-18 -12C-19 -26 -17 -37 -9 -38Q-4 -38.6 0 -35Q4 -38.6 9 -38C17 -37 19 -26 18 -12Z", "#6b4d2e") + f'<path d="M-18.4 -19Q0 -15 18.4 -19L18 -11H-18Z" fill="{dark}"/>' + P("M-33 -9.5Q-20 -14 0 -13.4Q20 -14 33 -9.5Q22 -3.2 0 -4.6Q-22 -3.2 -33 -9.5Z", "#7d5b38"))
        return coat + look + hat
    return ""

def extras(st, kind):
    c, h = st["extra"], st["heart"]
    spin_note = lambda inner, d=0: f'<g{A("lvrise", 2, 5, d)}>{inner}</g>'
    pop = lambda inner, d=0: f'<g{A("lvpop", 1.2, None, d, True)}>{inner}</g>'
    tw = lambda inner, d=0: f'<g{A("lvtw", .8, None, d)}>{inner}</g>'
    ink = st["ink"]
    lab = st["lab"] if not str(st["lab"]).startswith("url") else "#E2A54E"
    ln_w = 1.5
    rise = lambda inner, d=0, dur=2: f'<g{A("lvrise", dur, 5, d)}>{inner}</g>'
    two = lambda a_, b_, dur=.4: (f'<g style="animation:lvb2 {dur}s steps(1,end) infinite">{a_}</g><g style="animation:lvb2 {dur}s steps(1,end) infinite {-dur/2:.2f}s">{b_}</g>')
    pulse = lambda inner, d=0, dur=1.0: f'<g style="animation:lvbeat {dur}s steps(1,end) infinite {-d:.2f}s;transform-box:fill-box;transform-origin:center">{inner}</g>'
    drop = lambda x, y: f'<g{A("lvshk", .6)}><path d="M{x} {y}q4 6 0 9q-4 -3 0 -9z" fill="#8fd8ff" stroke="{ink}" stroke-width=".8"/></g>'
    arm_arc = lambda cls_: ""
    if kind in ("headphones", "hpclassic", "hpstudio", "hpfoam", "hpfoam2", "hpfoam3", "hpfoam4", "hppop"):
        nts = rise(note(34, -28, .5, c), 0, 2) + rise(note(-36, -32, .4, c), 1, 2)
        arc = lambda w, col, y=-2, r=55: f'<path d="M{-r} {y}A{r} {r} 0 0 1 {r} {y}" fill="none" stroke="{col}" stroke-width="{w}" stroke-linecap="round"/>'
        shine = lambda x, hh=9: f'<path d="M{x-2} {-hh}v{hh}" stroke="#fff" stroke-opacity=".7" stroke-width="1.4" stroke-linecap="round"/>'
        if kind == "hpstudio":
            cup = lambda x: f'<rect x="{x-8}" y="-18" width="16" height="36" rx="8" fill="{h}" stroke="{ink}" stroke-width="1.8"/><rect x="{x-3.5}" y="-12" width="7" height="24" rx="3.5" fill="{ink}" fill-opacity=".28"/>'
            return arc(9, ink, -2, 54) + arc(5.6, h, -2, 54) + cup(-53.5) + cup(53.5) + nts
        if kind.startswith("hpfoam"):
            pad = lambda x: f'<circle cx="{x}" cy="0" r="9" fill="{lab}" stroke="{ink}" stroke-width="1.6"/><circle cx="{x}" cy="0" r="4.2" fill="{ink}" fill-opacity=".25"/>'
            def cab(d, col): return f'<path d="{d}" fill="none" stroke="{ink}" stroke-width="2.6" stroke-linecap="round" stroke-linejoin="round"/><path d="{d}" fill="none" stroke="{col}" stroke-width="1.1" stroke-linecap="round" stroke-linejoin="round"/>'
            reel = lambda x, y, a: f'<g transform="translate({x} {y}) rotate({a})"><circle r="3" fill="{lab}" stroke="{ink}" stroke-width=".8"/><path d="M-3 0H3" stroke="{ink}" stroke-width=".9"/></g>'
            def player(x0, y0, w, body):
                cx = x0 + w / 2
                return (f'<rect x="{x0}" y="{y0}" width="{w}" height="23" rx="3.2" fill="{body}" stroke="{ink}" stroke-width="1.5"/>'
                        f'<rect x="{x0+3}" y="{y0+3}" width="{w-6}" height="11" rx="2" fill="{ink}" fill-opacity=".88"/>'
                        + two(reel(cx-6, y0+8.5, 0) + reel(cx+6, y0+8.5, 0), reel(cx-6, y0+8.5, 60) + reel(cx+6, y0+8.5, 60), .4)
                        + f'<rect x="{x0+4}" y="{y0+17}" width="5" height="3.4" rx=".8" fill="{ink}"/><rect x="{x0+11}" y="{y0+17}" width="5" height="3.4" rx=".8" fill="{ink}"/><rect x="{x0+w-12}" y="{y0+17}" width="8" height="3.4" rx=".8" fill="{lab}" stroke="{ink}" stroke-width=".6"/>')
            coil = "M54 9" + "".join(f"q{5 if k % 2 == 0 else -5} 2.2 0 4.4" for k in range(6))
            if kind == "hpfoam2":      # both cords straight down, meeting at a player under the record
                g = cab("M-54 9C-60 38 -26 50 -8 45", h) + cab("M54 9C60 38 26 50 8 45", h) + player(-15, 41, 30, h)
            elif kind == "hpfoam3":    # mirrored: player bottom-left, white cord
                g = '<g transform="scale(-1 1)">' + cab("M-54 9C-58 44 -14 66 18 51", "#fff") + cab("M54 9C60 22 52 30 44 36", "#fff") + player(18, 36, 30, lab) + '</g>'
            elif kind == "hpfoam4":    # curly cord on one side
                g = cab("M-54 9C-58 44 -14 66 18 51", c) + cab(coil + "L44 36", c) + player(18, 36, 30, h)
            else:                      # round the back
                g = cab("M-54 9C-58 44 -14 66 18 51", lab) + cab("M54 9C60 22 52 30 44 36", lab) + player(18, 36, 30, c)
            return arc(3.4, ink) + arc(1.4, c) + g + pad(-54) + pad(54) + nts
        if kind == "hppop":
            cup = lambda x, col: f'<rect x="{x-5.5}" y="-13" width="11" height="26" rx="5.5" fill="{col}" stroke="{ink}" stroke-width="1.6"/>' + shine(x)
            return arc(5.4, ink) + arc(2.6, c) + cup(-55, h) + cup(55, c) + nts
        cup = lambda x: f'<rect x="{x-5.5}" y="-13" width="11" height="26" rx="5.5" fill="{c}" stroke="{ink}" stroke-width="1.6"/>'
        return arc(5.4, ink) + arc(2.6, c) + cup(-55) + cup(55) + nts
    if kind == "earbuds":
        bud = lambda x, sx: f'<circle cx="{x}" cy="6" r="5.4" fill="{lab}" stroke="{ink}" stroke-width="1.2"/><circle cx="{x-sx*1.5}" cy="4.4" r="1.4" fill="#fff" fill-opacity=".8"/>'
        cab = "".join(f'<path d="M{sx*47} 11C{sx*52} 30 {sx*40} 48 {sx*22} 52S{sx*6} 62 {-sx*6} 58" fill="none" stroke="{ink}" stroke-width="2.6" stroke-linecap="round"/><path d="M{sx*47} 11C{sx*52} 30 {sx*40} 48 {sx*22} 52S{sx*6} 62 {-sx*6} 58" fill="none" stroke="{lab}" stroke-width="1.2" stroke-linecap="round"/>' for sx in (-1, 1))
        return cab + bud(-47, -1) + bud(47, 1) + rise(note(30, -26, .5, c), 0) + rise(note(-30, -34, .4, c), 1)
    if kind == "bop":
        arcs = lambda o: "".join(f'<path d="M{sx*(55+o)} -12Q{sx*(61+o)} 0 {sx*(55+o)} 12"/>' for sx in (-1, 1))
        return f'<g fill="none" stroke="{c}" stroke-width="1.8" stroke-linecap="round">' + two(arcs(0), arcs(5), .3) + '</g>' + rise(note(32, -26, .55, c), 0) + rise(note(-34, 20, .42, c), 1)
    if kind == "hearts":
        return (pulse(heart(31, -31, 1.0, h)) + rise(heart(-30, 20, .5, h), .2, 1.8) + rise(heart(-37, -6, .34, h), 1.0, 1.8) + rise(heart(40, 22, .4, h), 1.4, 1.8))
    if kind == "hearts2":
        return rise(heart(30, -20, .8, h), 0, 1.6) + rise(heart(-32, -14, .6, h), .5, 1.6) + rise(heart(20, -34, .42, h), 1.1, 1.6) + tw(star(-33, 30, 3, c))
    if kind == "kiss":
        return rise(heart(20, 8, .95, h), 0, 1.5) + rise(heart(27, 0, .62, h), .75, 1.5) + tw(star(-33, -26, 4, c))
    if kind == "hug":
        return tw(star(-35, -30, 4.5, c)) + tw(star(38, 30, 3.5, c), .3) + rise(note(38, -12, .42, c), .4)
    if kind == "coolx":
        return pop(star(-10, -8, 4.5, "#fff"), .4) + tw(star(31, -33, 5, c)) + tw(star(-34, 26, 3, c), .4)
    if kind == "shyx":
        return (f'<g stroke="{c}" stroke-width="1.3" stroke-linecap="round" style="animation:lvb2 .5s steps(1,end) infinite"><path d="M-27 -10l-3 7M-22 -12l-3 7M27 -10l3 7M22 -12l3 7"/></g>'
                + drop(7, -16) + rise(heart(-36, -14, .32, h), .3, 2.2))
    if kind == "sorryx":
        return (f'<g stroke="{ink if ink != st["rec"] else c}" stroke-opacity=".8" stroke-width="1.4" stroke-linecap="round" style="animation:lvb2 .6s steps(1,end) infinite"><path d="M-22 -54v11M-11 -58v14M0 -59v15M11 -58v14M22 -54v11"/></g>' + drop(7, -16))
    if kind == "jump":
        return tw(star(31, -33, 5, c)) + tw(star(-35, -22, 4, c), .2) + tw(star(-32, 30, 3.4, c), .6) + f'<g stroke="{c}" stroke-width="1.3" stroke-linecap="round" style="animation:lvb2 .35s steps(1,end) infinite"><path d="M-30 56l-4 5M-14 58l-2 6M2 58v6M18 58l2 6M34 56l4 5"/></g>'
    if kind == "dl":
        ar = lambda y: f'<g transform="translate(34 {y})"><path d="M-5 -12H5V-3H11L0 11L-11 -3H-5Z" fill="{c}" stroke="{ink}" stroke-width="1.2" stroke-linejoin="round"/></g>'
        return f'<g{A("lvspin", 2.4, 8, 0, True)}><circle r="53" fill="none" stroke="{c}" stroke-width="1.8" stroke-dasharray="8 6"/></g>' + two(ar(-34), ar(-30), .5) + rise(note(-36, 14, .4, c), .3)
    if kind == "dlring":
        return (f'<g transform="rotate(-90)"><circle r="52" fill="none" stroke="{c}" stroke-opacity=".25" stroke-width="2.4"/>'
                f'<circle r="52" fill="none" stroke="{c}" stroke-width="3" stroke-linecap="round" pathLength="100" stroke-dasharray="100" style="animation:lvfill 3s steps(1,end) infinite"/></g>'
                + f'<g style="animation:lvend 3s steps(1,end) infinite"><circle cx="36" cy="-36" r="9" fill="{c}"/><path d="M31 -36l4 4l7 -8" fill="none" stroke="{st["rec"]}" stroke-width="2.4" stroke-linecap="round" stroke-linejoin="round"/></g>'
                + rise(note(-36, 14, .4, c), .3))
    if kind == "dlcloud":
        cl = f'<path d="M-14 6H12Q22 6 22 -2Q22 -9 14 -9Q13 -18 3 -18Q-6 -18 -8 -10Q-18 -10 -18 -2Q-18 6 -14 6Z" fill="{c}" stroke="{ink}" stroke-width="1.2" stroke-linejoin="round"/>'
        arr = lambda y: f'<path transform="translate(0 {y})" d="M-3 -2H3V5H7L0 12L-7 5H-3Z" fill="{h}" stroke="{ink}" stroke-width="1" stroke-linejoin="round"/>'
        return f'<g transform="translate(34 -38)">' + cl + two(arr(2), arr(7), .5) + '</g>' + tw(star(-34, 28, 3.2, c), .2)
    if kind == "dlstack":
        disc = lambda d: f'<g transform="translate(38 -57)"><g style="animation:lvdrop 1.5s steps(5,end) infinite {-d:.2f}s"><circle r="8" fill="{st["rec"]}" stroke="{c}" stroke-width="1.3"/><circle r="3" fill="{lab}"/></g></g>'
        front = (f'<g transform="translate(38 -22)"><rect x="-16" y="-21" width="32" height="5" rx="1.5" fill="{ink}"/>'
                 f'<rect x="-16" y="-16" width="32" height="27" rx="2.5" fill="{c}" stroke="{ink}" stroke-width="1.3"/>'
                 f'<circle cx="0" cy="-3" r="7" fill="none" stroke="{ink}" stroke-opacity=".45" stroke-width="1.2"/><circle cx="0" cy="-3" r="2" fill="{ink}" fill-opacity=".6"/></g>')
        return disc(0) + disc(.5) + disc(1.0) + f'<g{A("lvshk", .5)}>{front}</g>' + tw(star(40, 14, 3.4, c), .2) + rise(note(-36, 14, .4, c), .3)
    if kind in ("shufoff", "endoff", "heartoff"):
        bgc = st["bg"] if not str(st["bg"]).startswith(("linear", "radial", "repeat")) else "#222"
        slash = f'<path d="M-13 -13L13 13" stroke="{h}" stroke-width="3" stroke-linecap="round"/><path d="M-13 -13L13 13" stroke="{ink}" stroke-width=".7" stroke-linecap="round" stroke-opacity=".6" transform="translate(1 1)"/>'
        if kind == "shufoff":
            p = "M-12 6H-5L5 -6H11M7 -10L12 -6L7 -2M-12 -6H-5L5 6H11M7 2L12 6L7 10"
            return f'<g transform="translate(36 -36)"><g{A("lvshk", .8)}><circle r="14" fill="{bgc}" stroke="{c}" stroke-width="1.4" stroke-opacity=".6"/><path d="{p}" fill="none" stroke="{c}" stroke-opacity=".55" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"/>{slash}</g></g>' + rise(note(-36, 12, .4, c), .2, 3)
        if kind == "endoff":
            inf = "M-9 0C-9 -7 -3 -7 0 0C3 7 9 7 9 0C9 -7 3 -7 0 0C-3 7 -9 7 -9 0Z"
            return (f'<g transform="translate(36 -36)"><g{A("lvshk", .8)}><circle r="14" fill="{bgc}" stroke="{c}" stroke-width="1.4" stroke-opacity=".6"/><path d="{inf}" fill="none" stroke="{c}" stroke-opacity=".55" stroke-width="2" stroke-linejoin="round"/>{slash}</g></g>'
                    f'<g fill="{c}" font-family="Space Grotesk, sans-serif" font-weight="700"{A("lvrise", 2.4, 4)}><text x="-34" y="-20" font-size="7">z</text><text x="-40" y="-28" font-size="10">z</text></g>')
        return (f'<g transform="translate(36 -34)"><g{A("lvshk", .8)}><g opacity=".5">{heart(0, -2, 1.3, h)}</g>{slash}</g></g>'
                + rise(f'<path d="M-36 -2q4 6 0 9q-4 -3 0 -9z" fill="#8fd8ff" stroke="{ink}" stroke-width=".8"/>', .2, 2.2))
    if kind == "shuf":
        p = "M-12 6H-5L5 -6H11M7 -10L12 -6L7 -2M-12 -6H-5L5 6H11M7 2L12 6L7 10"
        return (f'<g transform="translate(36 -36)">' + pop(f'<circle r="14" fill="{st["bg"] if not str(st["bg"]).startswith(("linear","radial","repeat")) else "#222"}" stroke="{c}" stroke-width="1.4"/><path d="{p}" fill="none" stroke="{c}" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"/>') + '</g>'
                + rise(note(-36, 10, .45, c), .2))
    if kind == "off":
        arcs = "".join(f'<path d="M{-r*.75:.1f} {-r*.55:.1f}Q0 {-r*1.3:.1f} {r*.75:.1f} {-r*.55:.1f}"/>' for r in (8, 15, 22))
        return (f'<g transform="translate(36 -32)"><g fill="none" stroke="{c}" stroke-width="2" stroke-linecap="round" style="animation:lvb2 .8s steps(1,end) infinite">{arcs}</g><circle cy="6" r="2.4" fill="{c}"/>'
                f'<path d="M-18 -26L20 18" stroke="{h}" stroke-width="2.6" stroke-linecap="round"/></g>' + drop(-9, -16))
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
    return props(st, kind)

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

def back(st, mood):
    k, ink, c, h = mood[0], st["ink"], st["extra"], st["heart"]
    lab = st["lab"] if not str(st["lab"]).startswith("url") else "#E2A54E"
    if k == "hug":
        return f'<g style="animation:lvbeat .8s steps(1,end) infinite;transform-box:fill-box;transform-origin:center"><g transform="translate(0 8) scale(5.8)"><path d="M0 6C-9 0 -11 -6 -6.5 -9C-3.5 -11 -1 -9 0 -7C1 -9 3.5 -11 6.5 -9C11 -6 9 0 0 6z" fill="{h}" stroke="{ink}" stroke-width=".35"/></g></g>'
    if k == "excited":
        return f'<ellipse cx="0" cy="58" rx="36" ry="5" fill="#000" style="animation:lvshade 1.1s steps(1,end) infinite;transform-box:fill-box;transform-origin:center"/>'
    return ""

def bob_wrap(st, inner, mood=None):
    k = mood[0] if mood else ""
    if k == "bopping": return f'<g style="animation:lvbop .6s steps(1,end) infinite;transform-box:fill-box;transform-origin:50% 100%">{inner}</g>'
    if k == "excited": return f'<g style="animation:lvleap 1.1s steps(1,end) infinite;transform-box:fill-box;transform-origin:50% 100%">{inner}</g>'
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
    if st["aero"]:
        body += '<path d="M-39 -23A46 46 0 0 1 39 -23Q0 -33 -39 -23Z" fill="url(#aerogloss)"/>'
    if st["halo"]:
        body = f'<circle r="{46 + st["halo_w"]}" fill="{st["halo"]}"/>' + body
    bub = ""
    if st["aero"]:
        bub = "".join(f'<g style="animation:lvfloat2 {1.4+i*.3:.1f}s steps(1,end) infinite {-i*.4:.1f}s"><circle cx="{x}" cy="{y}" r="{r}" fill="url(#aerobub)" stroke="#fff" stroke-opacity=".8" stroke-width=".7"/><circle cx="{x-r*.35:.1f}" cy="{y-r*.4:.1f}" r="{r*.22:.1f}" fill="#fff"/></g>' for i, (x, y, r) in enumerate(((-37, 34, 5), (41, 30, 3.4), (-44, -26, 3), (46, -6, 2.4))))
    ex = f'<g{flt}>{extras(st, ek)}</g>'
    if ek.startswith("hp"):
        return f'<g{flt}>{back(st, mood)}</g>' + bob_wrap(st, f'<g{flt}>{body}</g>' + ex, mood)
    return f'<g{flt}>{back(st, mood)}</g>' + bob_wrap(st, f'<g{flt}>{body}</g>', mood) + ex

def draw_neon(st, mood):
    _, _, ek, mk, xk = mood
    L, lab = st["rec_line"], st["lab"]
    flt = f' filter="url(#lv-{st["filt"]})"' if st["filt"] else ''
    def rec(i=0):
        d = rough_circle(46, 1.2, 40, seed=50 + i) if st["boil"] else None
        return (f'<path d="{d}"' if d else '<circle r="46"') + f' fill="{st["rec"]}" stroke="{L}" stroke-width="{st["rec_w"]}"/>'
    out = boil_frames(rec) if st["boil"] else rec()
    if st["tron"]:
        out += f'<circle r="31" fill="none" stroke="{L}" stroke-width="1.2" stroke-opacity=".75" stroke-linecap="round" pathLength="100" stroke-dasharray="86 14" transform="rotate(-24)"/>'
    else:
        out += f'<g fill="none" stroke="{st["grooves"]}" stroke-width=".7" stroke-opacity=".5"><circle r="30"/><circle r="38"/></g>'
    out += spinner(st, shine_shape(st))
    def lb(i=0):
        d = rough_circle(20, .9, 26, seed=70 + i) if st["boil"] else None
        return (f'<path d="{d}"' if d else '<circle r="20"') + f' fill="none" stroke="{lab}" stroke-width="1.8"/>'
    out += boil_frames(lb) if st["boil"] else lb()
    out += cheeks(st) + eyes(st, ek, True) + mouth(st, mk, True)
    ex = f'<g{flt}>{extras(st, xk)}</g>'
    if xk.startswith("hp"):
        return f'<g{flt}>{back(st, mood)}</g>' + bob_wrap(st, f'<g{flt}>{out}</g>' + ex, mood)
    return f'<g{flt}>{back(st, mood)}</g>' + bob_wrap(st, f'<g{flt}>{out}</g>', mood) + ex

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

FALLBACK = {"shufoff": "puzzled", "endoff": "sleepy", "heartoff": "puzzled", "hpfoam2": "headphones", "hpfoam3": "headphones", "hpfoam4": "headphones", "hpclassic": "headphones", "hpstudio": "headphones", "hpfoam": "headphones", "hppop": "headphones", "earbuds": "headphones", "bopping": "humming", "heartseyes": "inlove", "kiss": "inlove", "hug": "inlove", "needle": "deck", "platter": "deck",
            "cool": "content", "shy": "content", "sorry": "puzzled", "excited": "discovery", "download": "thinking", "dlring": "thinking", "dlcloud": "thinking", "dlstack": "thinking", "shuffle": "wink", "offline": "puzzled"}
FALLBACK.update({"asleep": "sleepy", "endless": "content", "quote": "singing", "saved": "content", "tick": "content", "swap": "thinking", "friend": "discovery", "sad": "puzzled", "sadalert": "puzzled",
                 "queue": "humming", "breaking": "puzzled", "dusted": "puzzled", "empty": "thinking", "frame": "discovery", "loop": "humming", "loopoff": "sleepy", "pulse": "content", "venn": "thinking",
                 "crate": "thinking", "unplugged": "puzzled", "dust": "sleepy", "yawn": "sleepy", "gift": "discovery", "search": "thinking", "alert": "puzzled", "coolinf": "content", "trench": "wink"})
def draw(st, mood):
    m = st["mode"]
    if m in ("pixel", "glass") and mood[0] in FALLBACK:      # the sprite and the leaded glass only have the original twelve poses
        mood = next(x for x in MOODS if x[0] == FALLBACK[mood[0]])
    inner = {"fill": draw_fill, "neon": draw_neon, "riso": draw_riso, "glass": draw_glass, "pixel": draw_pixel}[m](st, mood)
    over = ""
    if st["overlay"] == "grain":
        over = '<rect x="-64" y="-64" width="128" height="128" filter="url(#lv-grain)"/>'
    elif st["overlay"] == "scan":
        over = '<g opacity=".18">' + "".join(f'<rect x="-64" y="{y}" width="128" height="1" fill="#000"/>' for y in range(-64, 64, 3)) + '</g>'
    return inner + over

_dust = [0]
def crumble(st, inner):
    """All of him turns to dust: a ragged edge sweeps across, and every speck it frees blows away. Plays once and leaves nothing."""
    _dust[0] += 1; mid = f"lv-dust{_dust[0]}"; rnd = random.Random(11)
    START, LONG = .9, 2.3
    edge = "".join(f'<rect x="{x:.1f}" y="{y:.1f}" width="{z:.1f}" height="{z:.1f}" transform="rotate({rnd.randrange(90)} {x:.1f} {y:.1f})"/>'
                   for x, y, z in ((rnd.random() ** 1.7 * 34 - 2, rnd.uniform(-82, 82), rnd.uniform(1.6, 5)) for _ in range(210)))
    lab = st["lab"] if str(st["lab"]).startswith("#") else "#E2A54E"
    tones = ["#a79c90", "#7d736a", "#c9bfb3", "#5f5750"]
    motes, ca, sa = "", math.cos(math.radians(-24)), math.sin(math.radians(-24))
    for _ in range(120):
        a, d = rnd.uniform(0, 2 * math.pi), 46 * math.sqrt(rnd.random())
        x, y = d * math.cos(a), d * math.sin(a)
        along = x * ca + y * sa                                   # when the edge gets here
        wait = START + LONG * (70 - along) / 188 + rnd.uniform(-.05, .12)
        dx, dy = rnd.uniform(16, 52), rnd.uniform(-44, -8)
        col = lab if d < 20 else rnd.choice(tones); z = rnd.uniform(1.3, 3.4)
        still = f' transform="translate({dx*.4:.0f} {dy*.4:.0f})" opacity="{.8 if along > 6 else 0}"'
        motes += (f'<g transform="translate({x:.1f} {y:.1f})"><rect x="{-z/2:.1f}" y="{-z/2:.1f}" width="{z:.1f}" height="{z*rnd.uniform(.6, 1):.1f}" rx=".5" fill="{col}"{still} '
                  f'style="--x:{dx:.0f}px;--y:{dy:.0f}px;--r:{rnd.randrange(-200, 200)}deg;animation:lvmote {rnd.uniform(1, 1.7):.2f}s cubic-bezier(.3,.1,.5,1) {wait:.2f}s both"/></g>')
    return (f'<mask id="{mid}" maskUnits="userSpaceOnUse" x="-64" y="-64" width="128" height="128"><g transform="rotate(-24)" fill="#fff"><g transform="translate(-6 0)" style="animation:lvsweep {LONG}s linear {START}s both">'
            f'<rect x="-400" y="-120" width="400" height="240"/>{edge}</g></g></mask><g mask="url(#{mid})">{inner}</g>{motes}')

def svg(st, mood, size):
    return (f'<svg class="lv" viewBox="-64 -64 128 128" width="{size}" height="{size}" aria-hidden="true" '
            f'style="display:block;overflow:hidden">{crumble(st, draw(st, mood)) if mood[0] == "dusted" else draw(st, mood)}</svg>')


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


# ---- single poses, for toasts, empty states and small spots in the page
POSE_ALL = {m[0]: m for m in MOODS + MOODS_NEW + MOODS_POP}
SPOT_POSES = ("shufoff", "endoff", "heartoff", "sleepy", "discovery", "puzzled", "thinking", "kiss", "inlove", "cool", "shuffle", "offline", "dlstack", "download", "dlring", "dlcloud", "hpclassic", "hpstudio", "hpfoam", "hpfoam2", "hpfoam3", "hpfoam4", "hppop") + tuple(m[0] for m in MOODS_POP) + ("content",)

def pose_set(key, size=48):
    st = BY_KEY.get(key) or BY_KEY["app"]
    same = lambda p: st["mode"] in ("pixel", "glass") and p in FALLBACK and p != "dusted"       # these two draw the original twelve: send each once
    base = tuple(m[0] for m in MOODS if m[0] not in SPOT_POSES) if st["mode"] in ("pixel", "glass") else ()
    return {"style": st["key"], "bg": st["bg"], "poses": {p: "=" + FALLBACK[p] if same(p) else svg(st, POSE_ALL[p], size) for p in SPOT_POSES + base}}

def style_list():
    return [{"key": s["key"], "name": s["name"], "family": s["family"]} for s in STYLES]
