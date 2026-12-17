"""YouTube search and downloads through yt-dlp used as a Python library, for where there is no yt-dlp.exe
(the Android app). Downloads keep YouTube's own audio-only .m4a stream, so no ffmpeg is needed.
"""
import re


def available():
    try:
        import yt_dlp  # noqa: F401
        return True
    except Exception:
        return False


class _Quiet:
    def __init__(self):
        self.errors = []

    def debug(self, msg):
        pass

    def info(self, msg):
        pass

    def warning(self, msg):
        pass

    def error(self, msg):
        self.errors.append(re.sub(r"^ERROR:\s*(\[[^\]]+\]\s*[\w-]{11}:\s*)?", "", str(msg)))


def search(target):
    """[(id, artist, title)] for a YouTube link or a 'ytsearchN:query'."""
    import yt_dlp
    log = _Quiet()
    opts = {"quiet": True, "no_warnings": True, "skip_download": True, "noplaylist": True, "logger": log}
    with yt_dlp.YoutubeDL(opts) as y:
        info = y.extract_info(target, download=False) or {}
    entries = info.get("entries") if "entries" in info else [info]
    out = []
    for e in entries or []:
        if not e or not e.get("id"):
            continue
        artist = e.get("artist") or e.get("creator") or e.get("uploader") or ""
        title = e.get("track") or e.get("title") or ""
        out.append((e["id"], artist, title))
    return out


def download(vid, outtmpl, progress=None, limit_s=900):
    """Best audio-only .m4a for one video. Returns (ok, error)."""
    import time
    import yt_dlp
    log = _Quiet()
    start = time.time()

    def hook(d):
        if d.get("status") == "downloading" and progress:
            total = d.get("total_bytes") or d.get("total_bytes_estimate") or 0
            if total:
                progress(100.0 * (d.get("downloaded_bytes") or 0) / total)
        if time.time() - start > limit_s:
            raise yt_dlp.utils.DownloadError("Took longer than 15 minutes.")

    opts = {"format": "bestaudio[ext=m4a]/bestaudio", "outtmpl": outtmpl, "noplaylist": True, "nopart": True,
            "updatetime": False, "quiet": True, "no_warnings": True, "logger": log, "progress_hooks": [hook]}
    try:
        with yt_dlp.YoutubeDL(opts) as y:
            code = y.download([f"https://www.youtube.com/watch?v={vid}"])
        return code == 0, (log.errors[-1] if log.errors else "")
    except Exception as e:
        return False, (log.errors[-1] if log.errors else str(e))
