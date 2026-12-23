"""Starts the shared curator (server.py) on an iPhone or iPad. The code came inside the app; everything it writes goes to the
app's own data folder. Choosing between that code and newer code downloaded since works as on Android (android_main.py)."""
import os
import sys
import threading


class Log:
    """What the curator prints, kept in a small file (iOS shows it nowhere else)."""
    def __init__(self, path):
        self.path, self.lock = path, threading.Lock()
        try:
            if os.path.getsize(path) > 400_000:
                os.replace(path, path + ".old")
        except OSError:
            pass

    def write(self, text):
        with self.lock:
            try:
                with open(self.path, "a", encoding="utf-8") as f:
                    f.write(text)
            except OSError:
                pass
        return len(text)

    def flush(self):
        pass

    def isatty(self):
        return False


def start():
    data, music = os.environ["CURATOR_IOS_DATA"], os.environ["CURATOR_IOS_MUSIC"]
    os.makedirs(os.path.join(data, "logs"), exist_ok=True)
    sys.stdout = sys.stderr = Log(os.path.join(data, "logs", "curator.log"))
    os.environ["CURATOR_IOS"] = "1"
    threading.stack_size(4 * 1024 * 1024)
    import android_main
    android_main.start(os.path.join(os.environ["CURATOR_BUNDLE"], "app"), data, music)


def wake():
    try:
        import server
        server.listen_again()
    except Exception as e:
        print("Couldn't wake up:", e)
