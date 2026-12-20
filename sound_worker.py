"""The Curator's ears: run as its own process by sound.py, so the heavy libraries stay out of the app.

Reads one JSON request per line on stdin, answers one JSON line on stdout:
  {"cmd": "audio", "path": "…"} or {"cmd": "audio", "url": "…"}   ->  {"feat": {...}, "vec": [...], "clap": [...] | null}
  {"cmd": "text", "words": ["dreamy", ...]}                         ->  {"clap": [...] | null}
  {"cmd": "ping"}                                                   ->  {"ok": true, "clap": bool}

Audio is decoded by ffmpeg (passed as argv[2]) into 22 kHz mono, and only up to 90 seconds from the middle is read.
librosa measures tempo, key, energy, brightness, dynamics and a timbre fingerprint (MFCCs).
CLAP (laion/larger_clap_music, if installed) gives one vector for sound and words together.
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

import numpy as np                          # noqa: E402
import librosa                              # noqa: E402

SR = 22050
KEYS = ["C", "C#", "D", "D#", "E", "F", "F#", "G", "G#", "A", "A#", "B"]
MAJOR = np.array([6.35, 2.23, 3.48, 2.33, 4.38, 4.09, 2.52, 5.19, 2.39, 3.66, 2.29, 2.88])   # Krumhansl–Kessler
MINOR = np.array([6.33, 2.68, 3.52, 5.38, 2.60, 3.53, 2.54, 4.75, 3.98, 2.69, 3.34, 3.17])
clap = None


def load_clap():
    global clap
    if clap is not None:
        return clap
    try:
        import torch  # noqa: F401
        from transformers import ClapModel, ClapProcessor
        name = "laion/larger_clap_music"
        clap = (ClapModel.from_pretrained(name).eval(), ClapProcessor.from_pretrained(name))
    except Exception:
        clap = False
    return clap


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
    y48 = librosa.resample(y[: SR * 30], orig_sr=SR, target_sr=48000)
    with torch.no_grad():
        inp = proc(audios=[y48], sampling_rate=48000, return_tensors="pt")
        v = model.get_audio_features(**inp)[0]
    v = v / (v.norm() + 1e-9)
    return [round(float(x), 5) for x in v]


def clap_text(words):
    m = load_clap()
    if not m:
        return None
    import torch
    model, proc = m
    with torch.no_grad():
        inp = proc(text=[" ".join(words)], return_tensors="pt", padding=True)
        v = model.get_text_features(**inp)[0]
    v = v / (v.norm() + 1e-9)
    return [round(float(x), 5) for x in v]


def handle(req):
    if req.get("cmd") == "ping":
        return {"ok": True, "clap": bool(load_clap()) if req.get("clap") else None}
    if req.get("cmd") == "text":
        return {"clap": clap_text([str(w) for w in req.get("words") or []][:12])}
    if req.get("cmd") == "audio":
        path, tmp = req.get("path"), None
        if not path and req.get("url"):
            fd, tmp = tempfile.mkstemp(suffix=".mp3")
            os.close(fd)
            rq = urllib.request.Request(req["url"], headers={"User-Agent": "TheCurator/1.0 (github.com/holodeck-overflow/the-curator)"})
            with urllib.request.urlopen(rq, timeout=20) as r, open(tmp, "wb") as f:
                f.write(r.read())
            path = tmp
        try:
            y = decode(path, seconds=30 if tmp else 90)
            feat, vec = features(y)
            return {"feat": feat, "vec": vec, "clap": clap_audio(y) if req.get("clap", True) else None}
        finally:
            if tmp:
                try:
                    os.unlink(tmp)
                except OSError:
                    pass
    return {"error": "unknown command"}


def main():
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
