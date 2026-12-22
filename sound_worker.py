"""The Curator's ears: run as its own process by sound.py, so the heavy libraries stay out of the app.

Reads one JSON request per line on stdin, answers one JSON line on stdout:
  {"cmd": "audio", "path": "…"} or {"cmd": "audio", "url": "…"}   ->  {"feat": {...}, "vec": [...], "clap": [...] | null}
  {"cmd": "text", "words": ["dreamy", ...]}                         ->  {"clap": [...] | null}
  {"cmd": "ping"}                                                   ->  {"ok": true, "clap": bool}

Audio is decoded by ffmpeg (passed as argv[2]) into 22 kHz mono, and only up to 90 seconds from the middle is read.
librosa measures tempo, key, energy, brightness, dynamics and a timbre fingerprint (MFCCs).
CLAP (laion/larger_clap_general, if installed) gives one vector for sound and words together.
"""
import json
import os
import subprocess
import sys
import tempfile
import urllib.request

LIB = sys.argv[1] if len(sys.argv) > 1 else ""
FFMPEG = sys.argv[2] if len(sys.argv) > 2 else "ffmpeg"
if LIB:
    sys.path.insert(0, LIB)                 # works even in Python's embeddable build, which ignores PYTHONPATH
    os.environ.setdefault("HF_HOME", os.path.join(LIB, "hf"))
os.environ.setdefault("DISABLE_SAFETENSORS_CONVERSION", "1")   # don't fetch a second 800 MB copy of the model

import importlib.util                       # noqa: E402
_net = importlib.util.spec_from_file_location("curator_net", os.path.join(os.path.dirname(os.path.abspath(__file__)), "net.py"))
_net_mod = importlib.util.module_from_spec(_net); _net.loader.exec_module(_net_mod)      # by its file, as this runs apart from the app
net_open = _net_mod.urlopen
import numpy as np                          # noqa: E402
import librosa                              # noqa: E402

SR = 22050
KEYS = ["C", "C#", "D", "D#", "E", "F", "F#", "G", "G#", "A", "A#", "B"]
MAJOR = np.array([6.35, 2.23, 3.48, 2.33, 4.38, 4.09, 2.52, 5.19, 2.39, 3.66, 2.29, 2.88])   # Krumhansl–Kessler
MINOR = np.array([6.33, 2.68, 3.52, 5.38, 2.60, 3.53, 2.54, 4.75, 3.98, 2.69, 3.34, 3.17])
# not larger_clap_music: the published copy of that one has untrained weights, so every song came out the same
MODEL = os.environ.get("CURATOR_CLAP") or "laion/larger_clap_general"
clap = None
clap_error = ""


def load_clap():
    global clap, clap_error
    if clap is not None:
        return clap
    try:
        import torch  # noqa: F401
        from transformers import ClapModel, ClapProcessor

        def get(**kw):
            return ClapModel.from_pretrained(MODEL, **kw).eval(), ClapProcessor.from_pretrained(MODEL, **kw)
        try:
            clap = get(local_files_only=True)       # already downloaded: no need to ask the internet
        except Exception:
            clap = get()
    except Exception as e:
        clap_error = f"{type(e).__name__}: {e}"[:300]
        clap = False
    return clap


def tells_apart():
    """Can this model tell different things apart at all? A copy with untrained weights loads and answers without
    any error, but gives nearly the same answer to everything."""
    if os.environ.get("CURATOR_CLAP_ANY"):          # tests, with a stand-in model
        return True
    vs = np.array([clap_text([w]) for w in ("a quiet solo piano", "loud distorted electric guitars", "a person speaking")])
    if float(min(vs[0] @ vs[1], vs[0] @ vs[2], vs[1] @ vs[2])) > .95:
        raise ValueError("this copy of the model can't tell sounds apart")
    return True


def one_vector(out):
    """The model's answer as one unit-length list. Older transformers return the tensor itself, newer ones an
    object holding it."""
    if not hasattr(out, "norm"):
        out = out.pooler_output if getattr(out, "pooler_output", None) is not None else out[0]
    v = out[0]
    v = v / (v.norm() + 1e-9)
    v = [round(float(x), 5) for x in v]
    if not all(x == x for x in v):
        raise ValueError("CLAP gave no usable answer.")
    return v


def decode(path, sr=SR, seconds=90):
    """The middle of the song (where it's most itself), as float samples."""
    try:
        dur = float(subprocess.run([FFMPEG.replace("ffmpeg", "ffprobe"), "-v", "quiet", "-show_entries", "format=duration",
                                    "-of", "csv=p=0", path], capture_output=True, text=True, timeout=30,
                                   creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0)).stdout.strip() or 0)
    except Exception:
        dur = 0
    start = max(0.0, (dur - seconds) / 2) if dur > seconds + 20 else 0.0
    r = subprocess.run([FFMPEG, "-v", "quiet", "-ss", str(start), "-t", str(seconds), "-i", path, "-ac", "1", "-ar", str(sr),
                        "-f", "f32le", "-"], capture_output=True, timeout=120,
                       creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
    y = np.frombuffer(r.stdout, dtype=np.float32)
    if y.size < sr * 5:
        raise ValueError("Too little audio to listen to.")
    return y


def features(y):
    tempo = float(np.atleast_1d(librosa.beat.beat_track(y=y, sr=SR)[0])[0])
    rms = librosa.feature.rms(y=y)[0]
    energy = float(np.mean(rms))
    dyn = float(np.std(rms) / (energy + 1e-9))
    cent = float(np.mean(librosa.feature.spectral_centroid(y=y, sr=SR)[0]))
    flat = float(np.mean(librosa.feature.spectral_flatness(y=y)[0]))
    onset = float(np.mean(librosa.onset.onset_strength(y=y, sr=SR)))
    chroma = librosa.feature.chroma_cqt(y=y, sr=SR).mean(axis=1)
    best = (-2, 0, "major")
    for i in range(12):
        for prof, mode in ((MAJOR, "major"), (MINOR, "minor")):
            r = float(np.corrcoef(chroma, np.roll(prof, i))[0, 1])
            if r > best[0]:
                best = (r, i, mode)
    mfcc = librosa.feature.mfcc(y=y, sr=SR, n_mfcc=13).mean(axis=1)
    feat = {"tempo": round(tempo, 1), "key": f"{KEYS[best[1]]} {best[2]}", "keysure": round(best[0], 2),
            "energy": round(energy, 4), "dynamics": round(dyn, 3), "brightness": round(cent, 1),
            "noisiness": round(flat, 4), "drive": round(onset, 3)}
    # one vector for "how alike do these sound": scaled so no single measure dominates
    vec = [tempo / 200, energy * 8, dyn, cent / 4000, flat * 10, onset / 4] + [float(x) / 100 for x in mfcc[1:]] \
        + [float(x) for x in chroma / (np.max(chroma) + 1e-9) * .3]
    return feat, [round(v, 4) for v in vec]


def clap_audio(y):
    m = load_clap()
    if not m:
        return None
    import torch
    model, proc = m
    y48 = librosa.resample(y, orig_sr=SR, target_sr=48000)
    # CLAP hears 10 seconds at a time, and picks where at random from anything longer: give it set places instead
    # (up to three, spread through what was decoded), so the same song always gets the same answer
    n = 480000
    if len(y48) <= n:
        parts = [y48]
    else:
        k = min(3, 1 + len(y48) // n)
        parts = [y48[int(i * (len(y48) - n) / (k - 1)):][:n] for i in range(k)]
    vs = []
    with torch.no_grad():
        for p in parts:
            try:
                inp = proc(audio=[p], sampling_rate=48000, return_tensors="pt")
            except (TypeError, ValueError):          # transformers before 4.5x called it "audios"
                inp = proc(audios=[p], sampling_rate=48000, return_tensors="pt")
            vs.append(one_vector(model.get_audio_features(**inp)))
    v = np.mean(np.array(vs), axis=0)
    v = v / (np.linalg.norm(v) + 1e-9)
    return [round(float(x), 5) for x in v]


def clap_text(words):
    m = load_clap()
    if not m:
        return None
    import torch
    model, proc = m
    with torch.no_grad():
        inp = proc(text=[" ".join(words)], return_tensors="pt", padding=True)
        return one_vector(model.get_text_features(**inp))


def handle(req):
    if req.get("cmd") == "ping":
        if not req.get("clap"):
            return {"ok": True, "clap": None}
        try:                                       # not just "does it load": really listen to a second of tone, and read a word
            tone = .2 * np.sin(2 * np.pi * 220 * np.arange(SR * 2) / SR).astype(np.float32)
            ok = bool(clap_audio(tone)) and bool(clap_text(["calm"])) and tells_apart()
            return {"ok": True, "clap": ok, "clap_error": clap_error}
        except Exception as e:
            return {"ok": True, "clap": False, "clap_error": f"{type(e).__name__}: {e}"[:300]}
    if req.get("cmd") == "text":
        return {"clap": clap_text([str(w) for w in req.get("words") or []][:12]), "clap_error": clap_error}
    if req.get("cmd") == "audio":
        path, tmp = req.get("path"), None
        if not path and req.get("url"):
            fd, tmp = tempfile.mkstemp(suffix=".mp3")
            os.close(fd)
            rq = urllib.request.Request(req["url"], headers={"User-Agent": "TheCurator/1.0 (github.com/holodeck-overflow/the-curator)"})
            with net_open(rq, timeout=20) as r, open(tmp, "wb") as f:
                f.write(r.read())
            path = tmp
        try:
            y = decode(path, seconds=30 if tmp else 90)
            feat, vec = features(y)
            out = {"feat": feat, "vec": vec, "clap": None}
            if req.get("clap", True):              # if CLAP trips, what librosa measured still counts
                try:
                    out["clap"] = clap_audio(y)
                    out["clap_error"] = clap_error
                except Exception as e:
                    out["clap_error"] = f"{type(e).__name__}: {e}"[:300]
            return out
        finally:
            if tmp:
                try:
                    os.unlink(tmp)
                except OSError:
                    pass
    return {"error": "unknown command"}


def main():
    if len(sys.argv) > 3 and sys.argv[3] == "check":   # download the model if need be, and check it really works
        print("\n" + json.dumps(handle({"cmd": "ping", "clap": True})))
        return
    for line in sys.stdin:
        line = line.strip()
        if not line:
            continue
        try:
            out = handle(json.loads(line))
        except Exception as e:
            out = {"error": f"{type(e).__name__}: {e}"[:300]}
        sys.stdout.write(json.dumps(out) + "\n")
        sys.stdout.flush()


if __name__ == "__main__":
    main()
