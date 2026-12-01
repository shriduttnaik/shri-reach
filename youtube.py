"""YouTube: connect a channel once (Google sign-in in your own browser) and upload videos to it, public.

You give Shri Reach a Google "Desktop app" OAuth client file once (README, step 2). "Connect a YouTube channel" opens
Google's sign-in; Google sends you back to http://127.0.0.1:7894/oauth/google and Shri Reach keeps the channel's upload
permission (a refresh token) in data\\youtube_channels.json. Your Google password never reaches Shri Reach.
Uploads are resumable (8 MB pieces), so a dropped connection continues where it stopped.

Plain standard library, built on the uploader of Shri Tools (same authors, MIT); Shri Tools itself is not needed.
"""
import base64, hashlib, http.client, json, os, re, secrets, threading, time, urllib.parse

import store

OAUTH = "https://accounts.google.com/o/oauth2/v2/auth"
TOKEN = "https://oauth2.googleapis.com/token"
REVOKE = "https://oauth2.googleapis.com/revoke"
API = "https://www.googleapis.com/youtube/v3"
UPLOAD = "https://www.googleapis.com/upload/youtube/v3"
SCOPES = ["https://www.googleapis.com/auth/youtube.force-ssl"]
CHUNK = 8 * 1024 * 1024

_lock = threading.RLock()
_tokens = {}
_pending = {}


class YTError(Exception):
    def __init__(self, status, reason, message):
        super().__init__(message or reason or f"HTTP {status}")
        self.status, self.reason, self.message = status, reason or "", message or ""


# ---------- files ----------
def client():
    c = (store.read_json(store.path("youtube_client.json")) or {}).get("installed") or {}
    return (c["client_id"], c["client_secret"]) if c.get("client_id") and c.get("client_secret") else None


def save_client(text):
    try:
        raw = json.loads(text) if isinstance(text, str) else text
    except (ValueError, TypeError):
        raise ValueError("That is not a JSON file. Download the client's JSON from Google Cloud and choose it here.")
    if not isinstance(raw, dict):
        raise ValueError("That is not a Google OAuth client file.")
    if "web" in raw and "installed" not in raw:
        raise ValueError("This client is a 'Web application'. Make a new client of type 'Desktop app' and use its file.")
    c = raw.get("installed") or {}
    if not (c.get("client_id") and c.get("client_secret")):
        raise ValueError("No client_id / client_secret in this file. It must be an OAuth client of type 'Desktop app'.")
    store.write_json(store.path("youtube_client.json"), {"installed": c})
    return client_info()


def client_info():
    c = (store.read_json(store.path("youtube_client.json")) or {}).get("installed") or {}
    if not c.get("client_id"):
        return None
    return {"project": c.get("project_id", "")}


def channels(with_tokens=False):
    items = store.read_json(store.path("youtube_channels.json"), []) or []
    return items if with_tokens else [{k: v for k, v in c.items() if k != "refresh_token"} for c in items]


def channel(cid):
    return next((c for c in channels(True) if c["id"] == cid), None)


def set_channel(cid, **kw):
    with _lock:
        items = channels(True)
        for c in items:
            if c["id"] == cid:
                c.update(kw)
        store.write_json(store.path("youtube_channels.json"), items)


# ---------- HTTP ----------
def fetch(method, url, body=None, headers=None, timeout=60):
    """One request, no redirects followed: (status, headers with lower-case names, body bytes).
    body can be bytes or an open file (sent in 1 MB pieces; then give Content-Length in headers)."""
    u = urllib.parse.urlsplit(url)
    conn = (http.client.HTTPSConnection if u.scheme == "https" else http.client.HTTPConnection)(
        u.netloc, timeout=timeout, blocksize=1024 * 1024)
    try:
        conn.request(method, u.path + ("?" + u.query if u.query else ""), body=body, headers=headers or {})
        r = conn.getresponse()
        return r.status, {k.lower(): v for k, v in r.getheaders()}, r.read()
    finally:
        conn.close()


def error_of(status, data):
    reason, msg = "", ""
    try:
        j = json.loads(data or b"{}")
        e = j.get("error")
        if isinstance(e, dict):
            first = (e.get("errors") or [{}])[0]
            reason, msg = first.get("reason") or e.get("status") or "", e.get("message") or first.get("message") or ""
        elif isinstance(e, str):
            reason, msg = e, j.get("error_description") or e
    except (ValueError, AttributeError):
        msg = (data or b"")[:300].decode("utf-8", "replace")
    return YTError(status, reason, msg)


def friendly(e):
    r, m = getattr(e, "reason", ""), str(e)
    if r == "invalid_grant":
        return ("This channel's sign-in has expired or was removed. Press Connect a YouTube channel and sign in again. "
                "(If it happens every 7 days: in Google Cloud > Audience press 'Publish app' so it says 'In production'.)")
    if r in ("quotaExceeded", "uploadLimitExceeded", "rateLimitExceeded", "dailyLimitExceeded"):
        return ("YouTube's daily limit for your Google project is used up. It resets at midnight Pacific time "
                "(about 12:30-13:30 IST). Press Retry then.")
    if r in ("accessNotConfigured", "SERVICE_DISABLED") or "has not been used in project" in m:
        return "Turn on 'YouTube Data API v3' in your Google Cloud project (APIs & Services > Library), then press Retry."
    if r == "youtubeSignupRequired":
        return "This Google account has no YouTube channel yet. Create the channel on youtube.com first."
    if r in ("invalid_client", "unauthorized_client"):
        return "Google does not accept the client file. Download the Desktop app client's JSON again and choose it here."
    if r == "invalidTitle":
        return "YouTube does not accept this title (at most 100 characters, no < or >)."
    if r == "invalidDescription":
        return "YouTube does not accept this description (at most 5000 characters, no < or >)."
    if isinstance(e, (OSError, http.client.HTTPException)):
        return f"No connection to YouTube ({e}). Check the internet and press Retry."
    return m


def call(method, url, cid=None, data=None, form=None, timeout=60):
    for attempt in range(2):
        headers, body = {}, None
        if cid:
            headers["Authorization"] = "Bearer " + access_token(cid, force=attempt > 0)
        if form is not None:
            body = urllib.parse.urlencode(form).encode()
            headers["Content-Type"] = "application/x-www-form-urlencoded"
        elif data is not None:
            body = json.dumps(data).encode()
            headers["Content-Type"] = "application/json; charset=UTF-8"
        status, _, out = fetch(method, url, body, headers, timeout)
        if status == 401 and cid and attempt == 0:
            continue
        if status >= 400:
            raise error_of(status, out)
        return json.loads(out) if out.strip() else {}


# ---------- sign-in (OAuth for desktop apps, with PKCE) ----------
def auth_url(redirect):
    cl = client()
    if not cl:
        raise ValueError("Choose the Google client file first (YouTube, step 1).")
    state = secrets.token_urlsafe(24)
    verifier = secrets.token_urlsafe(64)
    challenge = base64.urlsafe_b64encode(hashlib.sha256(verifier.encode()).digest()).rstrip(b"=").decode()
    with _lock:
        for k in [k for k, v in _pending.items() if time.time() - v["t"] > 1800]:
            _pending.pop(k, None)
        _pending[state] = {"verifier": verifier, "redirect": redirect, "t": time.time()}
    return OAUTH + "?" + urllib.parse.urlencode({
        "client_id": cl[0], "redirect_uri": redirect, "response_type": "code", "scope": " ".join(SCOPES),
        "access_type": "offline", "prompt": "consent select_account", "include_granted_scopes": "true",
        "state": state, "code_challenge": challenge, "code_challenge_method": "S256"})


def finish_auth(state, code):
    with _lock:
        p = _pending.pop(state, None)
    if not p:
        raise ValueError("This sign-in link is old or was already used. Press Connect a YouTube channel again.")
    cl = client()
    if not cl:
        raise ValueError("The Google client file is missing. Choose it again (YouTube, step 1).")
    tok = call("POST", TOKEN, form={"code": code, "client_id": cl[0], "client_secret": cl[1], "redirect_uri": p["redirect"],
                                    "grant_type": "authorization_code", "code_verifier": p["verifier"]})
    if not tok.get("refresh_token"):
        raise ValueError("Google gave no lasting permission. Remove the app at myaccount.google.com/permissions and connect again.")
    granted = set((tok.get("scope") or "").split())
    if granted and not set(SCOPES) & granted:
        raise ValueError("The YouTube permission was not ticked on Google's page. Connect again and allow it.")
    access = tok["access_token"]
    status, _, out = fetch("GET", API + "/channels?" + urllib.parse.urlencode({"part": "snippet", "mine": "true"}),
                           headers={"Authorization": "Bearer " + access})
    if status >= 400:
        raise error_of(status, out)
    items = json.loads(out).get("items") or []
    if not items:
        raise YTError(403, "youtubeSignupRequired", "no channel")
    ch = items[0]
    sn = ch.get("snippet") or {}
    entry = {"id": ch["id"], "title": sn.get("title", ""), "handle": sn.get("customUrl", ""),
             "thumb": ((sn.get("thumbnails") or {}).get("default") or {}).get("url", ""),
             "refresh_token": tok["refresh_token"], "connected": store.now(), "ok": True, "error": ""}
    with _lock:
        others = [c for c in channels(True) if c["id"] != ch["id"]]
        store.write_json(store.path("youtube_channels.json"), others + [entry])
        _tokens[ch["id"]] = {"token": access, "exp": time.time() + int(tok.get("expires_in", 3600)) - 120}
    return {k: v for k, v in entry.items() if k != "refresh_token"}


def access_token(cid, force=False):
    with _lock:
        t = _tokens.get(cid)
        if t and not force and t["exp"] > time.time():
            return t["token"]
    ch, cl = channel(cid), client()
    if not ch:
        raise ValueError("This YouTube channel is not connected any more.")
    if not cl:
        raise ValueError("The Google client file is missing. Choose it again (YouTube, step 1).")
    status, _, out = fetch("POST", TOKEN, urllib.parse.urlencode({
        "client_id": cl[0], "client_secret": cl[1], "refresh_token": ch["refresh_token"],
        "grant_type": "refresh_token"}).encode(), {"Content-Type": "application/x-www-form-urlencoded"})
    if status >= 400:
        e = error_of(status, out)
        if e.reason == "invalid_grant":
            set_channel(cid, ok=False, error=friendly(e))
        raise e
    tok = json.loads(out)
    with _lock:
        _tokens[cid] = {"token": tok["access_token"], "exp": time.time() + int(tok.get("expires_in", 3600)) - 120}
    if not ch.get("ok", True):
        set_channel(cid, ok=True, error="")
    return tok["access_token"]


def remove_channel(cid):
    ch = channel(cid)
    if ch:
        try:
            fetch("POST", REVOKE, urllib.parse.urlencode({"token": ch["refresh_token"]}).encode(),
                  {"Content-Type": "application/x-www-form-urlencoded"}, timeout=15)
        except Exception:
            pass
    store.write_json(store.path("youtube_channels.json"), [c for c in channels(True) if c["id"] != cid])
    _tokens.pop(cid, None)


# ---------- texts YouTube accepts ----------
def clean(text, limit):
    t = re.sub(r"[<>]", "", text or "").strip()
    while len(t.encode("utf-8")) > limit:
        t = t[:-1]
    return t.strip()


def clean_title(t):
    t = re.sub(r"\s+", " ", re.sub(r"[<>]", "", t or "")).strip()
    return t[:100].strip() or "Untitled video"


def clean_tags(tags):
    out, total = [], 0
    for t in tags or []:
        t = re.sub(r"[<>,\"#]", "", str(t)).strip()
        if not t or t.lower() in (x.lower() for x in out):
            continue
        n = len(t) + (2 if " " in t else 0) + (1 if out else 0)
        if total + n > 500:
            break
        out.append(t)
        total += n
    return out


def metadata(video, title, caption, tags, kids, synthetic):
    """snippet + status: always public (Shri Reach never uploads private or scheduled videos)."""
    title = clean_title(title)
    if video["shape"] == "vertical" and 0 < video["seconds"] <= 180 and "#shorts" not in title.lower() \
            and "#shorts" not in caption.lower():
        title = clean_title(title[:91].rstrip() + " #Shorts")
    status = {"privacyStatus": "public", "selfDeclaredMadeForKids": bool(kids), "embeddable": True, "license": "youtube"}
    if synthetic:
        status["containsSyntheticMedia"] = True
    return {"snippet": {"title": title, "description": clean(caption, 4900), "tags": clean_tags(tags), "categoryId": "22"},
            "status": status}


# ---------- the upload (resumable) ----------
def start_session(cid, meta, size):
    url = UPLOAD + "/videos?" + urllib.parse.urlencode({"uploadType": "resumable", "part": "snippet,status"})
    for attempt in range(2):
        status, hdr, out = fetch("POST", url, json.dumps(meta).encode(), {
            "Authorization": "Bearer " + access_token(cid, force=attempt > 0),
            "Content-Type": "application/json; charset=UTF-8", "X-Upload-Content-Type": "video/mp4",
            "X-Upload-Content-Length": str(size)})
        if status == 401 and attempt == 0:
            continue
        if status >= 400:
            raise error_of(status, out)
        if not hdr.get("location"):
            raise YTError(status, "noSession", "YouTube did not start the upload (no session address).")
        return hdr["location"]


def ask_offset(session, size):
    status, hdr, out = fetch("PUT", session, b"", {"Content-Range": f"bytes */{size}", "Content-Length": "0"})
    if status in (200, 201):
        return size, json.loads(out)
    if status == 308:
        m = re.match(r"bytes=0-(\d+)", hdr.get("range", ""))
        return (int(m.group(1)) + 1 if m else 0), None
    if status in (404, 410):
        return None, None
    raise error_of(status, out)


def upload(cid, file, meta, item, save, progress):
    """Send the file in pieces. item["session"] lets a retry continue the same upload. Returns the video's link."""
    size = os.path.getsize(file)
    session, offset, fails, chunk = item.get("session"), 0, 0, CHUNK
    done = None
    if session:
        try:
            offset, done = ask_offset(session, size)
            if offset is None:
                session = None
        except (OSError, http.client.HTTPException):
            session = None
    if not session and not done:
        session, offset = start_session(cid, meta, size), 0
        item["session"] = session
        save()
    with open(file, "rb") as f:
        while not done:
            f.seek(offset)
            piece = f.read(chunk)
            end = offset + len(piece) - 1
            try:
                status, hdr, out = fetch("PUT", session, piece, {
                    "Content-Length": str(len(piece)), "Content-Type": "video/mp4",
                    "Content-Range": f"bytes {offset}-{end}/{size}"}, timeout=300)
            except (OSError, http.client.HTTPException):
                status, hdr, out = 0, {}, b""
            if status in (200, 201):
                done = json.loads(out)
                break
            if status == 308:
                m = re.match(r"bytes=0-(\d+)", hdr.get("range", ""))
                offset, fails = (int(m.group(1)) + 1 if m else 0), 0
                progress(offset / size)
                continue
            if status in (0, 500, 502, 503, 504, 429):
                fails += 1
                if status == 0 and chunk > 1024 * 1024:
                    chunk //= 2
                if fails > 8:
                    raise OSError("the connection kept breaking (tried 8 times)")
                time.sleep(min(60, 2 ** fails))
                try:
                    o, d = ask_offset(session, size)
                except (OSError, http.client.HTTPException):
                    continue
                if d:
                    done = d
                    break
                if o is None:
                    session, offset = start_session(cid, meta, size), 0
                    item["session"] = session
                    save()
                else:
                    if o > offset:
                        fails = 0
                    offset = o
                progress(offset / size)
                continue
            if status in (404, 410):
                session, offset = start_session(cid, meta, size), 0
                item["session"] = session
                save()
                continue
            raise error_of(status, out)
    progress(1.0)
    vid = done.get("id", "")
    privacy = (done.get("status") or {}).get("privacyStatus", "")
    if privacy and privacy != "public":
        item["note"] = (f"YouTube made this video '{privacy}'. A Google project that Google has not checked can only upload "
                        "private videos: make it public in YouTube Studio, or ask Google to check the project (README).")
    return "https://youtu.be/" + vid, vid


def numbers(cid, video_ids):
    """{video id: {"views", "likes"}} for up to 50 videos in one call (1 unit of the daily limit)."""
    out = {}
    ids = [v for v in video_ids if v]
    for i in range(0, len(ids), 50):
        r = call("GET", API + "/videos?" + urllib.parse.urlencode({"part": "statistics", "id": ",".join(ids[i:i + 50])}), cid)
        for it in r.get("items") or []:
            st = it.get("statistics") or {}
            out[it["id"]] = {k: (int(st[f]) if f in st else None) for k, f in
                             (("views", "viewCount"), ("likes", "likeCount"))}
    return out


def find_channel(name):
    """A connected channel by its name, @handle or id (empty name = the only connected channel)."""
    n = (name or "").strip().lower()
    chs = channels()
    if not n and len(chs) == 1:
        return chs[0]
    return next((c for c in chs if n in (c["title"].lower(), c["id"].lower(), c.get("handle", "").lower(),
                                         c.get("handle", "").lower().lstrip("@"))), None)
