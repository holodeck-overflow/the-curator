"""Starts the shared curator (server.py) on the phone. The app has already copied the shared code into
code_dir; everything the curator writes goes to data_dir."""
import os
import sys
import threading

_started = False


def start(code_dir, data_dir, music_dir):
    global _started
    if _started:
        return
    _started = True
    os.environ["CURATOR_ANDROID"] = "1"
    os.environ["CURATOR_APP"] = "1"              # no browser to open: the app shows the page itself
    os.environ["CURATOR_DATA"] = data_dir
    os.environ["CURATOR_MUSIC"] = music_dir
    os.environ.setdefault("HOME", data_dir)
    sys.path.insert(0, code_dir)

    def run():
        import server
        server.main()
    threading.Thread(target=run, name="curator", daemon=True).start()
