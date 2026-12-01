"""Which videos can be posted: every .mp4/.mov in the videos folder plus the extra folders you add (read only).

Texts: a file next to the video named "<video name>_youtube.txt" or "<video name>.txt" fills in the title, caption and
tags. It can have the sections TITLE / DESCRIPTION / TAGS / HASHTAGS (one word per line, like Shri Tools writes them);
without sections the first line is the title and the rest is the caption.
"""
import hashlib
import os
import re
import threading

import mp4info
import store

EXT = (".mp4", ".mov", ".m4v")
_cache = {}
_lock = threading.Lock()


def vid_id(full):
    return hashlib.sha1(os.path.normcase(os.path.abspath(full)).encode("utf-8")).hexdigest()[:12]


def folders():
    out = [store.INBOX]
    for f in store.settings()["folders"]:
        if f and os.path.normcase(os.path.abspath(f)) not in (os.path.normcase(x) for x in out):
            out.append(os.path.abspath(f))
    return out


def sidecar(full):
    base = os.path.splitext(full)[0]
    for name in (base + ".txt", base + "_youtube.txt"):  # your own edits (.txt) win
        if os.path.exists(name):
            try:
                with open(name, encoding="utf-8-sig") as f:
                    return parse_text(f.read())
            except OSError:
                pass
    return {}


def parse_text(text):
    heads = ("TITLE", "DESCRIPTION", "TAGS", "HASHTAGS")
    parts, cur = {}, None
    lines = text.replace("\r\n", "\n").split("\n")
    if any(l.strip() in heads for l in lines):
        for l in lines:
            if l.strip() in heads:
                cur = l.strip().lower()
                parts[cur] = []
            elif cur:
                parts[cur].append(l)
        t = {k: "\n".join(v).strip() for k, v in parts.items()}
        return {"title": t.get("title", "").split("\n")[0].strip(), "caption": t.get("description", ""),
                "tags": [x.strip() for x in re.split(r"[,\n]", t.get("tags", "")) if x.strip()],
                "hashtags": t.get("hashtags", "")}
    first, _, rest = text.strip().partition("\n")
    return {"title": first.strip(), "caption": rest.strip(), "tags": [], "hashtags": ""}


def describe(full):
    st = os.stat(full)
    key = (full, st.st_size, st.st_mtime)
    with _lock:
        meta = _cache.get(key)
    if meta is None:
        meta = mp4info.info(full)
        with _lock:
            _cache[key] = meta
    w, h, sec = meta["width"], meta["height"], meta["seconds"]
    texts = sidecar(full)
    name = os.path.splitext(os.path.basename(full))[0]
    return {"id": vid_id(full), "file": full, "name": name, "folder": os.path.dirname(full),
            "size": st.st_size, "mb": round(st.st_size / 1e6, 1), "t": st.st_mtime,
            "seconds": sec, "width": w, "height": h,
            "shape": "vertical" if h > w else ("wide" if w > h else ("square" if w else "unknown")),
            "title": texts.get("title") or name, "caption": with_tags(texts.get("caption", ""), texts.get("hashtags", "")),
            "tags": texts.get("tags", []), "has_text": bool(texts)}


def with_tags(caption, hashtags):
    hashtags = (hashtags or "").strip()
    return (caption + "\n\n" + hashtags).strip() if hashtags and hashtags not in caption else caption


def all_videos():
    out = []
    for d in folders():
        if not os.path.isdir(d):
            continue
        for n in os.listdir(d):
            full = os.path.join(d, n)
            if n.lower().endswith(EXT) and os.path.isfile(full):
                try:
                    out.append(describe(full))
                except OSError:
                    pass
    out.sort(key=lambda v: v["t"], reverse=True)
    return out


def find(vid):
    return next((v for v in all_videos() if v["id"] == vid), None)


def find_by_name(name):
    """A video by the name written in the Excel sheet: file name with or without .mp4, or a full path."""
    n = (name or "").strip().strip('"')
    if os.path.isabs(n):
        return describe(n) if n.lower().endswith(EXT) and os.path.isfile(n) else None
    low = n.lower()
    for v in all_videos():
        base = os.path.basename(v["file"]).lower()
        if low in (base, os.path.splitext(base)[0]):
            return v
    return None


def safe_name(name):
    name = os.path.basename(name or "")
    stem, ext = os.path.splitext(name)
    stem = re.sub(r'[<>:"/\\|?*\x00-\x1f]', "_", stem).strip(" .") or "video"
    ext = ext.lower() if ext.lower() in EXT else ".mp4"
    return stem[:120] + ext


def add(name, stream, length):
    """Copy a video the page sends into the videos folder (never over an existing file)."""
    os.makedirs(store.INBOX, exist_ok=True)
    target = os.path.join(store.INBOX, safe_name(name))
    stem, ext = os.path.splitext(target)
    i = 2
    while os.path.exists(target):
        target = f"{stem} ({i}){ext}"
        i += 1
    tmp = target + ".part"
    left = length
    with open(tmp, "wb") as f:
        while left > 0:
            piece = stream.read(min(left, 1024 * 1024))
            if not piece:
                break
            f.write(piece)
            left -= len(piece)
    if left:
        os.remove(tmp)
        raise ValueError("The video did not arrive completely. Try again.")
    os.replace(tmp, target)
    return describe(target)


def save_text(vid, title, caption, tags):
    """Keep edited texts next to the video, so they come back next time (only for videos in Shri Reach's own folder)."""
    v = find(vid)
    if not v:
        raise ValueError("This video is not there any more.")
    if os.path.normcase(v["folder"]) != os.path.normcase(os.path.abspath(store.INBOX)):
        return False  # other folders are read only
    base = os.path.splitext(v["file"])[0]
    with open(base + ".txt", "w", encoding="utf-8") as f:
        f.write("TITLE\n" + title.strip() + "\n\nDESCRIPTION\n" + caption.strip() + "\n\nTAGS\n" + ", ".join(tags) + "\n")
    return True
