"""Starts the shared curator (server.py) on the phone. The app has already copied the code that came inside the
APK into code_dir; everything the curator writes goes to data_dir.

Code updates without a new APK: the curator downloads newer code from GitHub into data_dir/ota/<version>/
(updater.py). On start, the newest code wins, whether it came in the APK or was downloaded, unless it needs a
newer app shell than this one (SHELL), or it already failed to start once: a version that starts but never says
it's running (server.py calls code_ok()) is marked bad, and the code in the APK is used instead.
"""
import json
import os
import re
import sys
import threading

SHELL = 2                      # what this app (the Kotlin part) can do; code that needs more waits for a new APK
_started = False
_state = {}


def _numbers(v):
    return tuple(int(x) for x in re.findall(r"\d+", str(v or "")))


def _version_of(folder):
    try:
        with open(os.path.join(folder, "server.py"), encoding="utf-8") as f:
            head = f.read(20000)
        v = re.search(r'^VERSION = "([^"]+)"', head, re.M)
        need = re.search(r"^NEEDS_SHELL = (\d+)", head, re.M)
        return (v.group(1) if v else ""), int(need.group(1)) if need else 1
    except OSError:
        return "", 99


def _read_state(path):
    try:
        with open(path, encoding="utf-8") as f:
            return json.load(f)
    except (OSError, ValueError):
        return {}


def _write_state(path, state):
    tmp = path + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(state, f)
    os.replace(tmp, path)


def pick_code(code_dir, data_dir):
    """Which folder to run: the APK's code, or downloaded code that's newer and hasn't failed."""
    ota = os.path.join(data_dir, "ota")
    os.makedirs(ota, exist_ok=True)
    path = os.path.join(ota, "state.json")
    st = _read_state(path)
    bad = set(st.get("bad") or [])
    # last start ran downloaded code that never said it was running: don't trust it again
    if st.get("trying") and st.get("trying") != st.get("ok"):
        bad.add(st["trying"])
    st["trying"] = ""
    bundled, _ = _version_of(code_dir)
    best, best_v = code_dir, bundled
    for name in os.listdir(ota):
        folder = os.path.join(ota, name)
        if name in bad or not os.path.isfile(os.path.join(folder, ".complete")):
            continue
        v, need = _version_of(folder)
        if v and need <= SHELL and _numbers(v) > _numbers(best_v):
            best, best_v = folder, v
    if best != code_dir:
        st["trying"] = best_v
    st["bad"] = sorted(bad)
    st["running"] = best_v
    st["bundled"] = bundled
    _write_state(path, st)
    _state.update(path=path)
    return best


def code_ok(version):
    """server.py calls this once it's up and answering: the code it runs is good."""
    if not _state.get("path"):
        return
    st = _read_state(_state["path"])
    st["ok"] = version
    _write_state(_state["path"], st)


def start(code_dir, data_dir, music_dir):
    global _started
    if _started:
        return
    _started = True
    os.environ["CURATOR_ANDROID"] = "1"
    os.environ["CURATOR_APP"] = "1"              # no browser to open: the app shows the page itself
    os.environ["CURATOR_DATA"] = data_dir
    os.environ["CURATOR_MUSIC"] = music_dir
    os.environ["CURATOR_SHELL"] = str(SHELL)
    os.environ.setdefault("HOME", data_dir)
    try:
        run_dir = pick_code(code_dir, data_dir)
    except Exception as e:
        print("Couldn't choose the code to run:", e)
        run_dir = code_dir
    os.environ["CURATOR_BUNDLED"] = code_dir
    sys.path.insert(0, run_dir)

    def run():
        import server
        server.main()
    threading.Thread(target=run, name="curator", daemon=True).start()
