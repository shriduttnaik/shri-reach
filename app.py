"""Shri Reach - post your videos to YouTube, Instagram and Facebook from an Excel plan, and keep daily views and likes.

    python app.py   ->  http://127.0.0.1:7894   (Open-ShriReach.bat starts it and opens the window)

Free: YouTube's official API (your own free Google Cloud project) and Meta's official API (your own free Meta app).
Nothing is sent anywhere else. A sister app of Shri Tools (github.com/shriduttnaik/shri-tools), but fully separate.
"""
import html
import json
import os
import threading
import urllib.parse
import webbrowser
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import meta
import runner
import sheet
import store
import videos
import youtube

PORT = 7894
HOST = "127.0.0.1"
REDIRECT = f"http://{HOST}:{PORT}/oauth/google"
MAX_VIDEO = 4 * 1024 * 1024 * 1024


def status():
    st = runner.STATE
    jobs = list(reversed(runner.posts()[-40:]))
    for j in jobs:
        j["status"] = runner.job_state(j)
        for it in j["items"]:
            it.pop("session", None)
    s = store.settings()
    return {
        "youtube": {"client": youtube.client_info(), "channels": youtube.channels(), "redirect": REDIRECT},
        "meta": meta.status(),
        "sheet": {"path": sheet.file_path(), "exists": os.path.exists(sheet.file_path()), "last_read": st["last_read"],
                  "error": st["sheet_error"] or st["loop_error"], "problems": st["problems"][:20],
                  "busy": st["excel_busy"], "written": st["excel_written"], "next": st["next"], "waiting": st["waiting"]},
        "stats": {"last": runner.stats_data().get("last_time", ""), "note": st["stats_note"], "running": st["stats_running"],
                  "time": s.get("stats_time") or "21:00"},
        "posts": jobs,
        "videos": [{k: v[k] for k in ("name", "file", "folder", "mb", "seconds", "shape", "has_text")} for v in videos.all_videos()[:200]],
        "folders": videos.folders(),
        "settings": {k: s.get(k) for k in ("ai_line", "synthetic", "stats_time", "folders")},
    }


PAGE_DONE = """<!doctype html><meta charset="utf-8"><title>Shri Reach</title>
<body style="font:16px 'Segoe UI',sans-serif;background:#0e1015;color:#e8eaf0;display:grid;place-items:center;height:90vh">
<div style="text-align:center"><h2>{title}</h2><p>{text}</p><p style="color:#98a1b3">You can close this tab.</p></div>"""


class H(BaseHTTPRequestHandler):
    def log_message(self, *a):
        pass

    def _send(self, code, body, ctype="application/json; charset=utf-8"):
        b = body if isinstance(body, bytes) else (body.encode("utf-8") if isinstance(body, str) else
                                                  json.dumps(body, ensure_ascii=False, default=str).encode("utf-8"))
        self.send_response(code)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(b)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(b)

    def _file(self, name, ctype):
        try:
            with open(os.path.join(store.HERE, name), "rb") as f:
                self._send(200, f.read(), ctype)
        except OSError:
            self._send(404, {"error": "not found"})

    def _host_ok(self):
        """Only answer for 127.0.0.1 / localhost, so a website that points its own name at this computer
        (DNS rebinding) cannot read or change anything."""
        port = self.server.server_address[1]
        if (self.headers.get("Host") or "").lower() in (f"127.0.0.1:{port}", f"localhost:{port}"):
            return True
        self._send(403, {"error": "not allowed"})
        return False

    def _done(self, title, text):
        """The small page Google's sign-in comes back to. Every text is escaped: the address can be made by anyone."""
        return self._send(200, PAGE_DONE.format(title=html.escape(title), text=text), "text/html; charset=utf-8")

    def _ours(self):
        """Only the Shri Reach page may change things (another website cannot send this header)."""
        if self.headers.get("X-Shri-Reach") != "1":
            self._send(403, {"error": "not allowed"})
            return False
        return True

    def _body(self):
        n = int(self.headers.get("Content-Length") or 0)
        if n < 0 or n > 2 * 1024 * 1024:
            raise ValueError("too big")
        raw = self.rfile.read(n) if n else b""
        return json.loads(raw or b"{}")

    def do_GET(self):
        if not self._host_ok():
            return
        u = urllib.parse.urlparse(self.path)
        q = {k: v[0] for k, v in urllib.parse.parse_qs(u.query).items()}
        if u.path in ("/", "/index.html"):
            return self._file("index.html", "text/html; charset=utf-8")
        if u.path == "/favicon.ico":
            return self._file("shrireach.ico", "image/x-icon")
        if u.path in ("/logo.svg", "/icon.svg"):
            return self._file(u.path[1:], "image/svg+xml")
        if u.path == "/api/status":
            return self._send(200, status())
        if u.path == "/oauth/google":
            if q.get("error"):
                return self._done("Not connected", "Google said: " + html.escape(q["error"]))
            try:
                ch = youtube.finish_auth(q.get("state", ""), q.get("code", ""))
                runner.STATE["dirty"] = True
                return self._done("YouTube channel connected", f"<b>{html.escape(ch['title'])}</b> is connected to Shri Reach.")
            except Exception as e:
                msg = youtube.friendly(e) if isinstance(e, youtube.YTError) else str(e)
                return self._done("Not connected", html.escape(msg))
        self._send(404, {"error": "not found"})

    def do_PUT(self):
        u = urllib.parse.urlparse(self.path)
        q = {k: v[0] for k, v in urllib.parse.parse_qs(u.query).items()}
        if not (self._host_ok() and self._ours()):
            return
        if u.path == "/api/video":
            n = int(self.headers.get("Content-Length") or 0)
            if not n or n > MAX_VIDEO:
                return self._send(400, {"error": "Choose a video file (at most 4 GB)."})
            try:
                v = videos.add(q.get("name", "video.mp4"), self.rfile, n)
                runner.STATE["dirty"] = True
                runner.wake()
                return self._send(200, {"ok": True, "name": os.path.basename(v["file"])})
            except Exception as e:
                return self._send(400, {"error": str(e)})
        self._send(404, {"error": "not found"})

    def do_POST(self):
        u = urllib.parse.urlparse(self.path)
        if not (self._host_ok() and self._ours()):
            return
        try:
            b = self._body()
            p = u.path
            if p == "/api/youtube/client":
                youtube.save_client(b.get("text", ""))
            elif p == "/api/youtube/connect":
                url = youtube.auth_url(REDIRECT)
                webbrowser.open(url)
                return self._send(200, {"ok": True, "url": url})
            elif p == "/api/youtube/remove":
                youtube.remove_channel(b.get("id", ""))
                runner.STATE["dirty"] = True
            elif p == "/api/meta/connect":
                try:
                    meta.connect(b.get("app_id"), b.get("app_secret"), b.get("token"))
                except meta.MetaError as e:
                    raise ValueError(meta.friendly(e))
                runner.STATE["dirty"] = True
            elif p == "/api/meta/disconnect":
                meta.disconnect()
                runner.STATE["dirty"] = True
            elif p == "/api/sheet/open":
                sheet.create()
                os.startfile(sheet.file_path())
            elif p == "/api/sheet/check":
                runner.STATE["dirty"] = True
                runner.wake()
            elif p == "/api/stats/now":
                def go():
                    if runner.collect_stats():
                        runner.sync_excel()
                threading.Thread(target=go, daemon=True).start()
            elif p == "/api/folder/open":
                os.makedirs(store.INBOX, exist_ok=True)
                os.startfile(store.INBOX)
            elif p == "/api/settings":
                s = store.settings()
                if "ai_line" in b:
                    s["ai_line"] = str(b["ai_line"] or "")[:300]
                if "synthetic" in b:
                    s["synthetic"] = bool(b["synthetic"])
                if "stats_time" in b:
                    t = str(b["stats_time"] or "21:00")[:5]
                    hh, _, mm = t.partition(":")
                    if not (hh.isdigit() and mm.isdigit() and int(hh) < 24 and int(mm) < 60):
                        raise ValueError("Write the stats time like 21:00.")
                    s["stats_time"] = f"{int(hh):02d}:{int(mm):02d}"
                if "add_folder" in b:
                    f = os.path.abspath(str(b["add_folder"] or "").strip().strip('"'))
                    if not os.path.isdir(f):
                        raise ValueError("That folder does not exist.")
                    if f not in s["folders"]:
                        s["folders"].append(f)
                if "remove_folder" in b:
                    s["folders"] = [f for f in s["folders"] if f != b["remove_folder"]]
                store.save_settings(s)
                runner.STATE["dirty"] = True
                runner.wake()
            else:
                return self._send(404, {"error": "not found"})
            return self._send(200, {"ok": True})
        except (youtube.YTError,) as e:
            return self._send(400, {"error": youtube.friendly(e)})
        except Exception as e:
            return self._send(400, {"error": str(e)})


def main():
    os.makedirs(store.DATA, exist_ok=True)
    os.makedirs(store.INBOX, exist_ok=True)
    sheet.create()
    runner.start()
    srv = ThreadingHTTPServer((HOST, PORT), H)
    print(f"Shri Reach: http://{HOST}:{PORT}")
    srv.serve_forever()


if __name__ == "__main__":
    main()
