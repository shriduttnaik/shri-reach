"""Instagram and Facebook: connect your Facebook Page (and the Instagram account linked to it) once, then post Reels
and Page videos, and read their views and likes.

How it works: you make a free Meta app once and copy a sign-in token from Meta's Graph API Explorer (README, step 3).
Shri Reach swaps it for a lasting one and finds your Pages and the Instagram account linked to each. The video goes
straight from this laptop to Meta, so it needs no public web link. Your Facebook password never reaches Shri Reach.

Kept in data\\meta.json (App ID, App Secret, tokens). Built on the uploader of Shri Tools (same authors, MIT).
"""
import http.client, json, os, time, urllib.parse

import store
from youtube import fetch

VERSION = "v27.0"
GRAPH = "https://graph.facebook.com/" + VERSION
GRAPH_VIDEO = "https://graph-video.facebook.com/" + VERSION
RUPLOAD_IG = "https://rupload.facebook.com/ig-api-upload/" + VERSION
RUPLOAD_FB = "https://rupload.facebook.com/video-upload/" + VERSION
IG_MAX_BYTES = 300 * 1000 * 1000
CAPTION_MAX = 2200
LONG_TOKEN_DAYS = 60
REFRESH_AFTER = 7 * 86400
PROCESS_WAIT = 900
PERMISSIONS = ("pages_show_list, pages_read_engagement, pages_manage_posts, read_insights, instagram_basic, "
               "instagram_content_publish, instagram_manage_insights, business_management")


class MetaError(Exception):
    def __init__(self, status, code, message, sub=None):
        super().__init__(message or f"HTTP {status}")
        self.status, self.code, self.sub, self.message = status, code, sub, message or ""


def load():
    return store.read_json(store.path("meta.json"), {}) or {}


def parse(status, data):
    try:
        j = json.loads(data or b"{}")
    except ValueError:
        j = {}
    e = j.get("error") if isinstance(j, dict) else None
    if status >= 400 or e:
        e = e if isinstance(e, dict) else {}
        text = e.get("error_user_msg") or e.get("message") or (data or b"")[:200].decode("utf-8", "replace")
        raise MetaError(status, e.get("code"), text, e.get("error_subcode"))
    return j


def get(url, params, timeout=60):
    status, _, out = fetch("GET", url + "?" + urllib.parse.urlencode(params), timeout=timeout)
    return parse(status, out)


def post(url, params, timeout=120):
    status, _, out = fetch("POST", url, urllib.parse.urlencode(params).encode(),
                           {"Content-Type": "application/x-www-form-urlencoded"}, timeout)
    return parse(status, out)


def friendly(e):
    if isinstance(e, MetaError):
        if e.code == 190:
            return "Meta's sign-in has expired or is wrong. Make a new token in the Graph API Explorer and connect again."
        if e.code in (10, 200) or (isinstance(e.code, int) and 200 <= e.code < 300):
            return f"Meta says a permission is missing: {e.message} Tick every permission in the Graph API Explorer and connect again."
        if e.code in (4, 17, 32, 613):
            return "Meta's posting limit for now is used up. Try again later."
        if e.code == 101 or "client_secret" in e.message or "App Secret" in e.message:
            return "Meta does not accept the App ID or App Secret. Copy them again from App settings > Basic."
        return e.message
    if isinstance(e, (OSError, http.client.HTTPException)):
        return f"No connection to Meta ({e}). Check the internet and try again."
    return str(e)


# ---------- connecting ----------
def read_pages(user_token):
    rows = get(GRAPH + "/me/accounts", {"fields": "id,name,access_token,tasks", "limit": 100, "access_token": user_token}).get("data") or []
    pages = []
    for r in rows:
        token = r["access_token"]
        ig = get(f"{GRAPH}/{r['id']}", {"fields": "instagram_business_account", "access_token": token}).get("instagram_business_account") or {}
        name = get(f"{GRAPH}/{ig['id']}", {"fields": "username", "access_token": token}).get("username", "") if ig.get("id") else ""
        pages.append({"id": r["id"], "name": r.get("name", ""), "token": token,
                      "can_post": "CREATE_CONTENT" in (r.get("tasks") or ["CREATE_CONTENT"]),
                      "ig_id": ig.get("id", ""), "ig_username": name})
    return pages


def connect(app_id, app_secret, token):
    app_id, app_secret, token = (str(x or "").strip() for x in (app_id, app_secret, token))
    if not app_id.isdigit():
        raise ValueError("The App ID is a number. Copy it from your Meta app: App settings > Basic.")
    if not app_secret:
        raise ValueError("Paste the App Secret from App settings > Basic.")
    if not token:
        raise ValueError("Paste the token from the Graph API Explorer.")
    tok = get(GRAPH + "/oauth/access_token", {"grant_type": "fb_exchange_token", "client_id": app_id,
                                              "client_secret": app_secret, "fb_exchange_token": token})
    user = tok["access_token"]
    me = get(GRAPH + "/me", {"fields": "id,name", "access_token": user})
    pages = read_pages(user)
    if not pages:
        raise ValueError("Meta found no Facebook Page. In the Explorer, tick your Page when Meta asks which Pages to allow, then make a new token.")
    now = time.time()
    store.write_json(store.path("meta.json"), {
        "app_id": app_id, "app_secret": app_secret, "user_id": me.get("id", ""), "user_name": me.get("name", ""),
        "user_token": user, "user_expires": now + int(tok.get("expires_in") or LONG_TOKEN_DAYS * 86400),
        "refreshed": now, "pages": pages})


def disconnect():
    if os.path.exists(store.path("meta.json")):
        os.remove(store.path("meta.json"))


def user_token(c):
    """Renewed about once a week, so it does not run out while posts keep going."""
    if time.time() - c.get("refreshed", 0) > REFRESH_AFTER:
        try:
            tok = get(GRAPH + "/oauth/access_token", {"grant_type": "fb_exchange_token", "client_id": c["app_id"],
                                                      "client_secret": c["app_secret"], "fb_exchange_token": c["user_token"]})
            now = time.time()
            c.update(user_token=tok["access_token"], refreshed=now, user_expires=now + int(tok.get("expires_in") or LONG_TOKEN_DAYS * 86400))
            store.write_json(store.path("meta.json"), c)
        except (MetaError, OSError, http.client.HTTPException, KeyError):
            pass
    return c["user_token"]


def status():
    c = load()
    return {"connected": bool(c), "user": c.get("user_name", ""),
            "expires": time.strftime("%Y-%m-%d", time.localtime(c["user_expires"])) if c.get("user_expires") else "",
            "pages": [{k: p.get(k, "") for k in ("id", "name", "can_post", "ig_id", "ig_username")} for p in c.get("pages", [])],
            "permissions": PERMISSIONS}


def find_page(name):
    """A connected Facebook Page by its name (or id)."""
    n = (name or "").strip().lower()
    pages = load().get("pages", [])
    if not n and len(pages) == 1:
        return pages[0]
    return next((p for p in pages if n in (p["name"].lower(), p["id"])), None)


def find_instagram(name):
    """The Page whose linked Instagram account has this username (with or without @)."""
    n = (name or "").strip().lstrip("@").lower()
    pages = [p for p in load().get("pages", []) if p.get("ig_id")]
    if not n and len(pages) == 1:
        return pages[0]
    return next((p for p in pages if n in (p["ig_username"].lower(), p["ig_id"])), None)


# ---------- posting ----------
def is_reel(video):
    """Facebook takes a Page Reel only when it is vertical and 3-90 seconds long; otherwise it becomes a Page video."""
    return video["shape"] == "vertical" and 3 <= video["seconds"] <= 90


def post_facebook(page, video, title, caption):
    file, token = video["file"], page["token"]
    if is_reel(video):
        start = post(f"{GRAPH}/{page['id']}/video_reels", {"upload_phase": "start", "access_token": token})
        vid = start["video_id"]
        size = os.path.getsize(file)
        with open(file, "rb") as f:
            st, _, out = fetch("POST", start.get("upload_url") or f"{RUPLOAD_FB}/{vid}", f,
                               {"Authorization": "OAuth " + token, "offset": "0", "file_size": str(size),
                                "Content-Length": str(size)}, 1800)
        parse(st, out)
        post(f"{GRAPH}/{page['id']}/video_reels", {"upload_phase": "finish", "video_id": vid, "video_state": "PUBLISHED",
                                                   "description": caption, "access_token": token}, 300)
        return f"https://www.facebook.com/reel/{vid}", vid, "reel"
    c = load()
    user = user_token(c)
    session = post(f"{GRAPH}/{c['app_id']}/uploads", {"file_name": os.path.basename(file), "file_length": os.path.getsize(file),
                                                      "file_type": "video/mp4", "access_token": user})
    with open(file, "rb") as f:
        st, _, out = fetch("POST", f"{GRAPH}/{session['id']}", f, {"Authorization": "OAuth " + user, "file_offset": "0",
                                                                   "Content-Length": str(os.path.getsize(file))}, 1800)
    handle = parse(st, out)["h"]
    v = post(f"{GRAPH_VIDEO}/{page['id']}/videos", {"title": title[:255], "description": caption,
                                                     "fbuploader_video_file_chunk": handle, "access_token": token}, 600)
    return f"https://www.facebook.com/{page['id']}/videos/{v['id']}", v["id"], "video"


def post_instagram(page, video, caption):
    """A Reel: make a container, send the file, wait for Instagram to process it, then publish."""
    file, token, ig = video["file"], page["token"], page["ig_id"]
    if video["size"] > IG_MAX_BYTES:
        raise ValueError("This video is over 300 MB, too big for Instagram.")
    box = post(f"{GRAPH}/{ig}/media", {"media_type": "REELS", "upload_type": "resumable", "caption": caption[:CAPTION_MAX],
                                       "share_to_feed": "true", "access_token": token})
    size = os.path.getsize(file)
    with open(file, "rb") as f:
        st, _, out = fetch("POST", box.get("uri") or f"{RUPLOAD_IG}/{box['id']}", f,
                           {"Authorization": "OAuth " + token, "offset": "0", "file_size": str(size),
                            "Content-Length": str(size)}, 1800)
    parse(st, out)
    end = time.time() + PROCESS_WAIT
    while True:
        s = get(f"{GRAPH}/{box['id']}", {"fields": "status_code,status", "access_token": token})
        if s.get("status_code") == "FINISHED":
            break
        if s.get("status_code") in ("ERROR", "EXPIRED"):
            raise ValueError(f"Instagram could not process this video: {s.get('status') or s.get('status_code')}")
        if time.time() > end:
            raise ValueError("Instagram took too long to process this video. Check your Instagram before posting it again.")
        time.sleep(10)
    media = post(f"{GRAPH}/{ig}/media_publish", {"creation_id": box["id"], "access_token": token})["id"]
    link = get(f"{GRAPH}/{media}", {"fields": "permalink", "access_token": token}).get("permalink", "")
    return link, media


# ---------- numbers ----------
def _insight(url, metric, token):
    """One insight number, or None when Meta does not give it."""
    try:
        rows = get(url, {"metric": metric, "access_token": token}).get("data") or []
    except (MetaError, OSError, http.client.HTTPException):
        return None
    for r in rows:
        if r.get("name") == metric:
            if isinstance(r.get("total_value"), dict):
                return r["total_value"].get("value")
            vals = r.get("values") or []
            if vals:
                return vals[-1].get("value")
    return None


def instagram_numbers(page_id, media_id):
    page = next((p for p in load().get("pages", []) if p["id"] == page_id), None)
    if not page:
        raise ValueError("The Facebook Page for this Instagram account is not connected any more.")
    token = page["token"]
    m = get(f"{GRAPH}/{media_id}", {"fields": "like_count", "access_token": token})
    return {"views": _insight(f"{GRAPH}/{media_id}/insights", "views", token), "likes": m.get("like_count")}


def facebook_numbers(page_id, video_id, kind):
    page = next((p for p in load().get("pages", []) if p["id"] == page_id), None)
    if not page:
        raise ValueError("This Facebook Page is not connected any more.")
    token = page["token"]
    views = _insight(f"{GRAPH}/{video_id}/video_insights", "blue_reels_play_count" if kind == "reel" else "total_video_views", token)
    likes = None
    try:
        v = get(f"{GRAPH}/{video_id}", {"fields": "likes.summary(true).limit(0)", "access_token": token})
        likes = ((v.get("likes") or {}).get("summary") or {}).get("total_count")
    except (MetaError, OSError, http.client.HTTPException):
        pass
    return {"views": views, "likes": likes}
