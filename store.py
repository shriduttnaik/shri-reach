"""Files of Shri Reach. Everything stays on this computer, in the data folder next to the app (your keys and tokens too)."""
import json
import os
import threading
import time

HERE = os.path.dirname(os.path.abspath(__file__))
DATA = os.path.join(HERE, "data")
INBOX = os.path.join(HERE, "videos")  # drop videos here (or add more folders on the page)
_lock = threading.RLock()


def path(name):
    return os.path.join(DATA, name)


def read_json(file, default=None):
    try:
        with open(file, encoding="utf-8") as f:
            return json.load(f)
    except (OSError, ValueError):
        return default


def write_json(file, value):
    """Write to a temp file first, then swap it in: a crash never leaves half a file."""
    with _lock:
        os.makedirs(os.path.dirname(file), exist_ok=True)
        tmp = file + ".tmp"
        with open(tmp, "w", encoding="utf-8") as f:
            json.dump(value, f, ensure_ascii=False, indent=1)
        os.replace(tmp, file)


def now():
    return time.strftime("%Y-%m-%d %H:%M:%S")


def settings():
    s = read_json(path("settings.json"), {}) or {}
    s.setdefault("folders", [])          # extra folders to read videos from (read only)
    s.setdefault("ai_line", "")          # added to every caption when not empty
    s.setdefault("synthetic", True)      # YouTube "altered or synthetic content" label
    s.setdefault("kids", False)          # YouTube "made for kids"
    return s


def save_settings(s):
    write_json(path("settings.json"), s)
