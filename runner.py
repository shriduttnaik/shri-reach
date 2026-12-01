"""The engine: reads the Plan sheet every minute, posts each row when its time has come (one post at a time, in the
background), collects views and likes once a day, and writes results back into the Excel file.

data\\posts.json  every post and its result (the truth; the Excel file shows it)
data\\stats.json  views and likes per day
A row is never posted twice: its "signature" (video + date + time + accounts) is remembered here, even while Excel is
open and Shri Reach cannot write "posted" into the sheet yet.
"""
import datetime
import os
import threading
import time
import traceback
import uuid

import meta
import sheet
import store
import videos
import youtube

LATE_LIMIT = datetime.timedelta(days=3)
LABEL = {"youtube": "YouTube", "instagram": "Instagram", "facebook": "Facebook"}
_lock = threading.RLock()
STATE = {"last_read": "", "sheet_error": "", "problems": [], "excel_busy": False, "excel_written": "",
         "next": None, "waiting": 0, "dirty": True, "videos_key": None, "stats_running": False, "stats_note": "",
         "loop_error": "", "writes": 0}
_worker = {"thread": None}
_wake = threading.Event()
_excel_lock = threading.Lock()   # one writer of the Excel file at a time
_stats_lock = threading.Lock()   # one stats read at a time
_retry_at = {}                   # row signature -> Excel write count when its "retry" was used


# ---------- posts ----------
def posts():
    return store.read_json(store.path("posts.json"), []) or []


def save_job(job):
    with _lock:
        items = posts()
        for i, j in enumerate(items):
            if j["id"] == job["id"]:
                items[i] = job
                break
        else:
            items.append(job)
        store.write_json(store.path("posts.json"), items)
        STATE["dirty"] = True


def job_state(job):
    states = [i["state"] for i in job["items"]]
    if any(s in ("waiting", "running") for s in states):
        return "posting"
    if all(s == "done" for s in states):
        return "posted"
    if all(s == "failed" for s in states):
        return "failed"
    return "partly posted"


def same_file(a, b):
    return bool(a and b) and os.path.normcase(os.path.abspath(a)) == os.path.normcase(os.path.abspath(b))


def already_on(file, platform, account_id, not_job=""):
    """The post where this video file already went to this account, or None ("train" and "train.mp4" are one file)."""
    for j in posts():
        if j["id"] == not_job:
            continue
        for it in j["items"]:
            if it["platform"] == platform and it.get("account_id") == account_id and it["state"] == "done" \
                    and same_file(j.get("file"), file):
                return j
    return None


def resolve_account(platform, name):
    if platform == "youtube":
        ch = youtube.find_channel(name)
        return (ch["id"], ch["title"]) if ch else (None, None)
    if platform == "instagram":
        p = meta.find_instagram(name)
        return (p["id"], "@" + p["ig_username"]) if p else (None, None)
    p = meta.find_page(name)
    return (p["id"], p["name"]) if p else (None, None)


def new_job(r):
    items = []
    for platform in ("youtube", "instagram", "facebook"):
        if r[platform]:
            items.append({"platform": platform, "account": r[platform], "account_id": "", "account_name": r[platform],
                          "state": "waiting", "url": "", "media_id": "", "kind": "", "error": "", "note": "", "progress": 0})
    return {"id": time.strftime("%Y%m%d%H%M%S-") + uuid.uuid4().hex[:6], "sig": r["sig"], "row": r["row"],
            "video": r["video"], "title": r["title"], "caption": r["caption"], "tags": r["tags"], "kids": r["kids"],
            "again": r["status"] == "again", "due": r["due"].strftime("%Y-%m-%d %H:%M"), "added": store.now(),
            "state": "waiting", "items": items}


# ---------- reading the sheet ----------
def plan_tick():
    path = sheet.file_path()
    if not os.path.exists(path):
        sheet.create()
        STATE["dirty"] = True
    try:
        rows, problems = sheet.read_plan()
        STATE.update(sheet_error="", problems=problems, last_read=store.now())
    except PermissionError:
        STATE["sheet_error"] = "Cannot read the Excel file right now (it is being saved). Trying again in a minute."
        return
    except Exception as e:
        STATE["sheet_error"] = f"Cannot read the Excel file: {e}"
        return
    now = datetime.datetime.now()
    by_sig = {j["sig"]: j for j in posts()}
    notes = store.read_json(store.path("notes.json"), {}) or {}
    started, nxt, waiting = False, None, 0
    for r in sorted(rows, key=lambda x: x["due"]):
        job = by_sig.get(r["sig"])
        if job:
            # "retry" counts once: it stays in the cell until Shri Reach can write the new Status (Excel closed),
            # so it is used again only after such a write.
            if r["status"] == "retry" and job_state(job) in ("failed", "partly posted") \
                    and _retry_at.get(r["sig"]) != STATE["writes"]:
                _retry_at[r["sig"]] = STATE["writes"]
                for it in job["items"]:
                    if it["state"] == "failed":
                        it.update(state="waiting", error="", progress=0)
                job["retried"] = store.now()
                save_job(job)
                started = True
            continue
        if r["status"] not in ("", "again", "retry"):
            continue  # posted / failed / skip / anything you typed yourself
        if not (r["youtube"] or r["instagram"] or r["facebook"]):
            if notes.get(r["sig"]) != "no_account":
                notes[r["sig"]] = "no_account"
            continue
        if r["due"] > now:
            waiting += 1
            nxt = nxt or r["due"]
            continue
        if now - r["due"] > LATE_LIMIT:
            notes[r["sig"]] = "too_old"
            continue
        save_job(new_job(r))
        started = True
    if notes != (store.read_json(store.path("notes.json"), {}) or {}):
        store.write_json(store.path("notes.json"), notes)
        STATE["dirty"] = True
    STATE["next"] = nxt.strftime("%d-%m-%Y %H:%M") if nxt else None
    STATE["waiting"] = waiting
    if started or any(j["state"] == "waiting" for j in posts()):
        start_worker()


# ---------- posting ----------
def texts(job, video):
    s = store.settings()
    title = job["title"] or video["title"]
    caption = job["caption"] or video["caption"] or title
    ai = (s.get("ai_line") or "").strip()
    if ai and ai not in caption:
        caption = caption + "\n\n" + ai
    return title, caption, (job["tags"] or video["tags"])


def run_item(job, it):
    video = videos.find_by_name(job["video"])
    if not video:
        raise ValueError(f"No video called '{job['video']}' in the video folders. Put it in {store.INBOX}")
    acc_id, acc_name = resolve_account(it["platform"], it["account"])
    if not acc_id:
        raise ValueError(f"'{it['account']}' is not a connected {LABEL[it['platform']]} account. Choose it from the drop-down list.")
    it.update(account_id=acc_id, account_name=acc_name)
    job["file"] = video["file"]
    if not job.get("again"):
        dup = already_on(video["file"], it["platform"], acc_id, job["id"])
        if dup:
            raise ValueError(f"This video is already on {acc_name} (row of {dup['due']}). Type 'again' in Status to post it anyway.")
    title, caption, tags = texts(job, video)
    s = store.settings()
    if it["platform"] == "youtube":
        meta_ = youtube.metadata(video, title, caption, tags, job.get("kids", False), s.get("synthetic", True))

        def progress(f):
            it["progress"] = round(f * 100)
        it["url"], it["media_id"] = youtube.upload(acc_id, video["file"], meta_, it, lambda: save_job(job), progress)
        it["kind"] = "short" if "#shorts" in meta_["snippet"]["title"].lower() else "video"
    elif it["platform"] == "instagram":
        page = next(p for p in meta.load()["pages"] if p["id"] == acc_id)
        it["url"], it["media_id"] = meta.post_instagram(page, video, caption)
        it["kind"] = "reel"
    else:
        page = next(p for p in meta.load()["pages"] if p["id"] == acc_id)
        it["url"], it["media_id"], it["kind"] = meta.post_facebook(page, video, title, caption)


def friendly(platform, e):
    if platform == "youtube":
        return youtube.friendly(e)
    return meta.friendly(e)


def run(job):
    for it in job["items"]:
        if it["state"] != "waiting":
            continue
        it.update(state="running", error="")
        save_job(job)
        try:
            run_item(job, it)
            it["state"] = "done"
            it.pop("session", None)
        except Exception as e:  # one platform failing must not stop the others
            it.update(state="failed", error=friendly(it["platform"], e))
        save_job(job)
    job.update(state=job_state(job), finished=store.now())
    save_job(job)


def _work():
    while True:
        with _lock:
            job = next((j for j in posts() if any(i["state"] == "waiting" for i in j["items"])), None)
            if not job:
                _worker["thread"] = None
                return
        try:
            run(job)
        except Exception:
            traceback.print_exc()
            time.sleep(5)


def start_worker():
    with _lock:
        if not (_worker["thread"] and _worker["thread"].is_alive()):
            _worker["thread"] = threading.Thread(target=_work, daemon=True)
            _worker["thread"].start()


def recover():
    """After a restart nothing is really running. A YouTube upload continues where it stopped; an Instagram or
    Facebook post that was half done is not sent again by itself (it could appear twice)."""
    with _lock:
        for j in posts():
            changed = False
            for it in j["items"]:
                if it["state"] == "running":
                    if it["platform"] == "youtube":
                        it["state"] = "waiting"
                    else:
                        it.update(state="failed", error="Shri Reach was closed during this post. Check the account; "
                                                        "type retry in Status to post it again.")
                    changed = True
            if changed:
                j["state"] = job_state(j)
                save_job(j)


# ---------- views and likes ----------
def stats_data():
    return store.read_json(store.path("stats.json"), {"days": {}, "last": ""}) or {"days": {}, "last": ""}


def collect_stats():
    """Today's views and likes for every posted video, on every platform. False when a read is already running."""
    if not _stats_lock.acquire(blocking=False):
        return False
    STATE["stats_running"] = True
    try:
        today = datetime.date.today().isoformat()
        got, failed = {}, 0
        done = [(j, it) for j in posts() for it in j["items"] if it["state"] == "done" and it.get("media_id")]
        by_channel = {}
        for j, it in done:
            if it["platform"] == "youtube":
                by_channel.setdefault(it["account_id"], []).append(it["media_id"])
        for cid, ids in by_channel.items():
            try:
                for vid, n in youtube.numbers(cid, ids).items():
                    got["youtube:" + vid] = n
            except Exception:
                failed += len(ids)
        c = meta.load()
        if c:
            meta.user_token(c)  # keeps the Facebook sign-in fresh even on days without posts
        for j, it in done:
            try:
                if it["platform"] == "instagram":
                    got["instagram:" + it["media_id"]] = meta.instagram_numbers(it["account_id"], it["media_id"])
                elif it["platform"] == "facebook":
                    got["facebook:" + it["media_id"]] = meta.facebook_numbers(it["account_id"], it["media_id"], it.get("kind"))
            except Exception:
                failed += 1
        st = stats_data()
        st["days"][today] = got
        st["last"] = today
        st["last_time"] = store.now()
        store.write_json(store.path("stats.json"), st)
        STATE["stats_note"] = f"{len(got)} numbers read {store.now()}" + (f", {failed} could not be read" if failed else "")
        STATE["dirty"] = True
        return True
    finally:
        STATE["stats_running"] = False
        _stats_lock.release()


def stats_due():
    s = store.settings()
    hh, mm = (s.get("stats_time") or "21:00").split(":")
    now = datetime.datetime.now()
    return stats_data().get("last") != now.date().isoformat() and now.time() >= datetime.time(int(hh), int(mm))


def stats_rows():
    rows = []
    items = [(j, it) for j in posts() for it in j["items"] if it["state"] == "done" and it.get("media_id")]
    for day, nums in sorted(stats_data()["days"].items()):
        d = datetime.date.fromisoformat(day)
        for j, it in items:
            n = nums.get(f"{it['platform']}:{it['media_id']}")
            if n:
                rows.append([d, os.path.basename(j.get("file") or j["video"]), LABEL[it["platform"]], it.get("account_name", ""), it.get("url", ""),
                             n.get("views"), n.get("likes")])
    return rows


# ---------- writing into Excel ----------
def results():
    out = {}
    notes = store.read_json(store.path("notes.json"), {}) or {}
    for sig, kind in notes.items():
        out[sig] = {"note": {"too_old": "Not posted: more than 3 days late. Change the Date to post it.",
                             "no_account": "Choose at least one YouTube channel, Instagram account or Facebook Page."}.get(kind, "")}
    for j in posts():
        r = {"status": job_state(j), "note": ""}
        msgs = []
        for it in j["items"]:
            if it.get("url"):
                r[it["platform"]] = it["url"]
            if it.get("error"):
                msgs.append(f"{LABEL[it['platform']]}: {it['error']}")
            if it.get("note"):
                msgs.append(f"{LABEL[it['platform']]}: {it['note']}")
            if it["state"] == "running" and it["platform"] == "youtube" and it.get("progress"):
                msgs.append(f"YouTube: {it['progress']}% sent")
        r["note"] = " | ".join(msgs)
        out[j["sig"]] = r
    return out


def accounts_lists():
    yt = [c["title"] for c in youtube.channels()]
    pages = meta.load().get("pages", [])
    return [yt, ["@" + p["ig_username"] for p in pages if p.get("ig_username")], [p["name"] for p in pages]]


def video_rows():
    return [[os.path.basename(v["file"]), v["shape"], v["seconds"], v["mb"], "yes" if v["has_text"] else "", v["folder"]]
            for v in videos.all_videos()]


def sync_excel():
    with _excel_lock:
        vrows = video_rows()
        key = repr(vrows) + repr(accounts_lists())
        if key != STATE["videos_key"]:
            STATE["dirty"] = True
        if not STATE["dirty"]:
            return
        STATE["dirty"] = False
        try:
            if sheet.write(results(), stats_rows(), vrows, accounts_lists()):
                STATE.update(excel_busy=False, excel_written=store.now(), videos_key=key, writes=STATE["writes"] + 1)
            else:
                STATE["dirty"] = True  # the file kept changing while we worked: try again next minute
        except sheet.SheetBusy:
            STATE.update(excel_busy=True, dirty=True)
        except Exception as e:
            STATE.update(dirty=True, sheet_error=f"Cannot write the Excel file: {e}")


# ---------- the loop ----------
def loop():
    recover()
    while True:
        try:
            plan_tick()
            if stats_due():
                collect_stats()
            sync_excel()
            STATE["loop_error"] = ""
        except Exception as e:
            STATE["loop_error"] = str(e)
            traceback.print_exc()
        _wake.wait(60)
        _wake.clear()


def wake():
    _wake.set()


def start():
    threading.Thread(target=loop, daemon=True).start()
