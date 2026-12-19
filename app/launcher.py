"""The Curator — the desktop app.

A small shell around the curator: it starts the curator's server (server.py, beside this app in
Music/Curator) with no console window, and shows the curator in its own window using Microsoft
WebView2, the same Chromium-based engine a Tauri build would use on Windows.

The curator itself (server.py, curator.html) stays outside the app, so updates to it apply
without rebuilding the app. Settings and browser storage are kept in %APPDATA%\\Curator.
"""
import json
import os
import shutil
import subprocess
import sys
import threading
import time
import urllib.request
from pathlib import Path

PORT = 8778
URL = f"http://127.0.0.1:{PORT}/curator.html"
APP_DIR = Path(sys.executable).resolve().parent if getattr(sys, "frozen", False) else Path(__file__).resolve().parent
# The app lives in Music/Curator/app/Curator/; the curator's own files are in Music/Curator.
CURATOR = next((p for p in (APP_DIR, APP_DIR.parent, APP_DIR.parent.parent) if (p / "server.py").is_file()),
               Path.home() / "Music" / "Curator")
DATA = Path(os.environ.get("APPDATA", Path.home())) / "Curator"     # browser storage (your settings)
LOGS = CURATOR / "app" / "logs"                                     # launcher.log and server.log
NO_WINDOW = getattr(subprocess, "CREATE_NO_WINDOW", 0)


def alive():
    try:
        with urllib.request.urlopen(f"http://127.0.0.1:{PORT}/api/version", timeout=1) as r:
            return bool(json.loads(r.read()).get("version"))
    except Exception:
        return False


def python_cmd():
    """The Python that came with the installer (Curator/runtime) first; otherwise the PC's own Python."""
    for name in ("pythonw.exe", "python.exe"):
        bundled = CURATOR / "runtime" / name
        if bundled.is_file():
            return [str(bundled)]
    for exe, args in (("pyw", ["-3"]), ("py", ["-3"]), ("pythonw", []), ("python", []), ("python3", [])):
        path = shutil.which(exe)
        if path:
            return [path, *args]
    return None


class Server:
    """Starts server.py hidden, restarts it when it updates itself (exit code 3), stops it on quit."""

    def __init__(self):
        self.proc = None
        self.ours = False
        self.stopping = False

    def start(self):
        if alive():                      # already running (e.g. from Start curator.bat): just use it
            return True
        cmd = python_cmd()
        if not cmd:
            return False
        LOGS.mkdir(parents=True, exist_ok=True)
        log = open(LOGS / "server.log", "a", encoding="utf-8")
        env = dict(os.environ, CURATOR_APP="1", PYTHONIOENCODING="utf-8", PYTHONUNBUFFERED="1")
        self.proc = subprocess.Popen(cmd + [str(CURATOR / "server.py")], cwd=str(CURATOR), env=env,
                                     stdout=log, stderr=log, creationflags=NO_WINDOW)
        self.ours = True
        threading.Thread(target=self.watch, daemon=True).start()
        for _ in range(100):             # up to 10 s for it to answer
            if alive():
                return True
            if self.proc.poll() is not None and self.proc.returncode != 3:
                return False
            time.sleep(.1)
        return alive()

    def watch(self):
        """Keep the curator running while the window is open: run the new version after an update
        (exit code 3), and start it again if it ever stops unexpectedly (at most 5 times in 2 minutes)."""
        crashes = []
        while not self.stopping:
            code = self.proc.wait()
            if self.stopping:
                return
            if code != 3:
                crashes = [t for t in crashes if time.time() - t < 120] + [time.time()]
                note(f"the curator stopped unexpectedly (exit code {code}); starting it again")
                if len(crashes) > 5:
                    note("it keeps stopping, so I've left it; see server.log")
                    return
                time.sleep(2)
                if alive():              # another copy is already serving (Start curator.bat): use that
                    return
            try:
                env = dict(os.environ, CURATOR_APP="1", CURATOR_RESTARTED="1", PYTHONIOENCODING="utf-8", PYTHONUNBUFFERED="1")
                log = open(LOGS / "server.log", "a", encoding="utf-8")
                self.proc = subprocess.Popen(python_cmd() + [str(CURATOR / "server.py")], cwd=str(CURATOR), env=env,
                                             stdout=log, stderr=log, creationflags=NO_WINDOW)
            except Exception as e:
                note(f"couldn't start the curator again: {e}")
                return

    def stop(self):
        self.stopping = True
        if self.ours and self.proc and self.proc.poll() is None:
            self.proc.terminate()
            try:
                self.proc.wait(5)
            except Exception:
                self.proc.kill()


class WindowApi:
    """What the page's own title-bar buttons call (the window has no Windows frame).
    Keep every attribute private (leading underscore): pywebview hands public attributes,
    and the objects inside them, to the page, and walking into the window object crashes it."""

    def __init__(self):
        self._win = None
        self._maxed = False

    def minimize(self):
        self._win.minimize()

    def toggle_maximize(self):
        if self._maxed:
            self._win.restore()
        else:
            self._win.maximize()
        self._maxed = not self._maxed
        return self._maxed

    def is_maximized(self):
        return self._maxed

    def close(self):
        self._win.destroy()

    def bounds(self):
        w = self._win
        return [w.x, w.y, w.width, w.height]

    def set_bounds(self, x, y, width, height):
        """Resizing by the edges: the page works out the new size, the window follows."""
        w = self._win
        width, height = max(900, int(width)), max(640, int(height))
        if (int(x), int(y)) != (w.x, w.y):
            w.move(int(x), int(y))
        if (width, height) != (w.width, w.height):
            w.resize(width, height)


PROBLEM = """<!doctype html><meta charset=utf-8><body style="margin:0;height:100vh;display:grid;place-items:center;
background:#050404;color:#e9e2d6;font:15px/1.5 'Segoe UI',sans-serif"><div style="max-width:460px">
<h2 style="font-weight:400">The Curator couldn't start</h2><p>{msg}</p>
<p style="color:#8a837a;font-size:13px">Details are in {log}</p></div>"""


def taskbar_minimise(window):
    """A window without Windows' frame loses the 'can be minimised' flag, so clicking its taskbar icon does
    nothing. Put the flag back (and the system menu, for right-click on the taskbar), without the frame."""
    if sys.platform != "win32":
        return
    try:
        import ctypes
        user32 = ctypes.windll.user32
        user32.FindWindowW.restype = ctypes.c_void_p
        user32.GetWindowLongW.argtypes = [ctypes.c_void_p, ctypes.c_int]
        user32.SetWindowLongW.argtypes = [ctypes.c_void_p, ctypes.c_int, ctypes.c_long]
        hwnd = None
        try:
            hwnd = int(window.native.Handle.ToInt64())
        except Exception:
            hwnd = user32.FindWindowW(None, "The Curator")
        if not hwnd:
            return
        GWL_STYLE, WS_MINIMIZEBOX, WS_SYSMENU = -16, 0x00020000, 0x00080000
        style = user32.GetWindowLongW(hwnd, GWL_STYLE)
        user32.SetWindowLongW(hwnd, GWL_STYLE, style | WS_MINIMIZEBOX | WS_SYSMENU)
    except Exception as e:
        note(f"couldn't set the taskbar minimise flag: {e}")


def edge_window(server):
    """Fallback if the window library isn't available: Edge in app mode (no tabs or address bar),
    with its own profile so it stays a separate window. The app closes the curator when it closes."""
    ok = server.start()
    edge = next((p for p in (Path(os.environ.get("PROGRAMFILES(X86)", "")) / "Microsoft/Edge/Application/msedge.exe",
                             Path(os.environ.get("PROGRAMFILES", "")) / "Microsoft/Edge/Application/msedge.exe")
                 if p.is_file()), None)
    if not (ok and edge):
        server.stop()
        return
    proc = subprocess.Popen([str(edge), f"--app={URL}", f"--user-data-dir={DATA / 'edge'}",
                             "--window-size=1440,900", "--no-first-run", "--autoplay-policy=no-user-gesture-required"])
    proc.wait()
    server.stop()


def main():
    server = Server()
    if "--server-only" in sys.argv:      # for testing: start the server and wait
        ok = server.start()
        print("server", "up" if ok else "failed", "from", CURATOR)
        try:
            while ok:
                time.sleep(1)
        except KeyboardInterrupt:
            pass
        server.stop()
        return
    try:
        import webview                    # pywebview: WebView2 on Windows
    except Exception:
        return edge_window(server)
    ok = server.start()
    api = WindowApi()
    if ok:
        # No Windows frame: the page draws its own minimise / maximise / close buttons and drag bar
        window = webview.create_window("The Curator", URL, width=1440, height=900, min_size=(900, 640),
                                       background_color="#050404", text_select=True, js_api=api,
                                       frameless=True, easy_drag=False, shadow=True, resizable=True)
        window.events.shown += lambda: taskbar_minimise(window)
    else:
        msg = ("Python wasn't found on this PC." if not python_cmd()
               else f"server.py didn't answer. Is the Curator folder at {CURATOR}?")
        window = webview.create_window("The Curator", html=PROBLEM.format(msg=msg, log=LOGS / "server.log"),
                                       width=720, height=420, background_color="#050404")
    api._win = window
    window.events.closed += server.stop
    DATA.mkdir(parents=True, exist_ok=True)
    # private_mode off + a fixed storage folder: your settings (sliders, etc.) survive restarts
    try:
        webview.start(private_mode=False, storage_path=str(DATA / "webview"))
    except Exception:
        import traceback
        note("window failed, using Edge instead:\n" + traceback.format_exc())
        return edge_window(server)
    server.stop()


def note(msg):
    try:
        LOGS.mkdir(parents=True, exist_ok=True)
        with open(LOGS / "launcher.log", "a", encoding="utf-8") as f:
            f.write(time.strftime("%Y-%m-%d %H:%M:%S ") + msg.rstrip() + "\n")
    except OSError:
        pass


def run():
    import faulthandler
    import traceback
    try:
        LOGS.mkdir(parents=True, exist_ok=True)
        faulthandler.enable(open(LOGS / "crash.log", "a"))   # even hard crashes leave a trace
    except OSError:
        pass
    note(f"start: curator folder {CURATOR}")
    try:
        main()
        note("closed normally")
    except Exception:
        note("crashed:\n" + traceback.format_exc())
        raise


if __name__ == "__main__":
    # The built app runs the launcher.py beside it when there is one, so fixes to it apply
    # without rebuilding. If that file has an error, the copy built into the app runs instead.
    live = CURATOR / "app" / "launcher.py"
    if getattr(sys, "frozen", False) and live.is_file():
        try:
            code = compile(live.read_text(encoding="utf-8"), str(live), "exec")
        except Exception as e:
            note(f"launcher.py beside the app has an error ({e}); using the built-in copy")
            code = None
        if code:
            scope = {"__name__": "curator_live", "__file__": str(live)}
            exec(code, scope)
            scope["run"]()
            sys.exit()
    run()
