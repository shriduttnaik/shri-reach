"""The Excel workbook that runs Shri Reach ("Shri Reach.xlsx" in the Shri Reach folder).

Sheets
  Plan      one row per video: date, time, video, texts, and where it goes (YouTube channel / Instagram / Facebook
            Page, chosen from drop-down lists). Shri Reach fills Status, the links and Note.
  Stats     one row per posted video, platform and day: views and likes (added once a day).
  Videos    the videos Shri Reach can see (file names for the Video column).
  Accounts  the connected channels, Instagram accounts and Pages (names for the drop-down lists).
  Help      how to use it.

Shri Reach reads the last SAVED version (press Ctrl+S in Excel). It can only write while Excel has the file closed;
until then the results wait in data\\ and go in later by themselves.
"""
import datetime
import os
import re
import time

import openpyxl
from openpyxl.styles import Alignment, Font, PatternFill
from openpyxl.worksheet.datavalidation import DataValidation

import store

PLAN_COLS = ["Date", "Time", "Video", "Title", "Caption", "Tags", "YouTube channel", "Instagram account",
             "Facebook Page", "Made for kids", "Status", "YouTube link", "Instagram link", "Facebook link", "Note"]
WIDTHS = [12, 8, 34, 34, 44, 26, 22, 22, 22, 9, 16, 30, 30, 30, 50]
APP_COLS = ("Status", "YouTube link", "Instagram link", "Facebook link", "Note")  # filled by Shri Reach
STATS_COLS = ["Date", "Video", "Platform", "Account", "Link", "Views", "Likes"]
HEAD_FILL = PatternFill("solid", fgColor="1F2430")
APP_FILL = PatternFill("solid", fgColor="EEF1F5")
STATE_FILL = {"posted": "D9F2E3", "failed": "FBDADA", "partly posted": "FFF1CC", "posting": "DCEBFF", "skipped": "EEEEEE"}
HELP = [
    "How Shri Reach uses this file",
    "",
    "1. Plan sheet: one row per video. Date (e.g. 02-12-2026) and Time (e.g. 18:30) say when it goes up.",
    "   An empty Time means: as soon as that date has come.",
    "2. Video: the file name from the Videos sheet (drop-down). Put new videos in the videos folder.",
    "3. Title / Caption / Tags: leave empty to use the text file next to the video (name_youtube.txt or name.txt).",
    "4. YouTube channel / Instagram account / Facebook Page: choose from the drop-down. Leave empty = not there.",
    "5. Made for kids: yes or no (YouTube). Videos always go up PUBLIC.",
    "6. Save the file (Ctrl+S). Shri Reach reads it every minute and posts each row when its time has come.",
    "7. Grey columns are filled by Shri Reach: Status, links, Note. Close Excel so it can write them.",
    "",
    "Status words you can type yourself:",
    "   skip   = do not post this row",
    "   retry  = try the platforms that failed in this row again",
    "   again  = post even though this video is already on that account (from another row)",
    "",
    "Safety: a row is never posted twice. Rows older than 3 days that were never posted are not posted (change the date).",
    "Stats sheet: every day at the stats time (Shri Reach page), one row per video and platform with that day's totals.",
    "",
    "Keep this file plain: Shri Reach rewrites it, so charts, pictures or pivot tables added here would be lost.",
    "Make charts in a separate Excel file that reads from this one.",
]


def file_path():
    return store.settings().get("sheet") or os.path.join(store.HERE, "Shri Reach.xlsx")


def _head(ws, cols, widths=None):
    for i, name in enumerate(cols, 1):
        c = ws.cell(row=1, column=i, value=name)
        c.font = Font(bold=True, color="FFFFFF")
        c.fill = HEAD_FILL
        c.alignment = Alignment(vertical="center")
        if widths:
            ws.column_dimensions[c.column_letter].width = widths[i - 1]
    ws.freeze_panes = "A2"


def create():
    """A new workbook with the five sheets (only when the file does not exist yet)."""
    path = file_path()
    if os.path.exists(path):
        return path
    wb = openpyxl.Workbook()
    ws = wb.active
    ws.title = "Plan"
    _head(ws, PLAN_COLS, WIDTHS)
    _head(wb.create_sheet("Stats"), STATS_COLS, [12, 34, 11, 22, 34, 11, 11])
    _head(wb.create_sheet("Videos"), ["Video", "Shape", "Seconds", "MB", "Has text", "Folder"], [40, 10, 9, 8, 9, 50])
    _head(wb.create_sheet("Accounts"), ["YouTube channels", "Instagram accounts", "Facebook Pages"], [30, 30, 30])
    h = wb.create_sheet("Help")
    h.column_dimensions["A"].width = 120
    for i, line in enumerate(HELP, 1):
        h.cell(row=i, column=1, value=line).font = Font(bold=(i == 1), size=13 if i == 1 else 11)
    os.makedirs(os.path.dirname(path), exist_ok=True)
    wb.save(path)
    return path


# ---------- reading the plan ----------
def _date(v):
    if isinstance(v, datetime.datetime):
        return v.date()
    if isinstance(v, datetime.date):
        return v
    if isinstance(v, (int, float)) and 20000 < v < 80000:  # an Excel day number
        return (datetime.datetime(1899, 12, 30) + datetime.timedelta(days=int(v))).date()
    s = str(v or "").strip()
    for fmt in ("%d-%m-%Y", "%d/%m/%Y", "%d.%m.%Y", "%Y-%m-%d", "%d-%m-%y", "%d/%m/%y", "%d %b %Y", "%d %B %Y"):
        try:
            return datetime.datetime.strptime(s, fmt).date()
        except ValueError:
            pass
    return None


def _time(v):
    if v is None or v == "":
        return datetime.time(0, 0), True
    if isinstance(v, datetime.datetime):
        return v.time().replace(second=0, microsecond=0), False
    if isinstance(v, datetime.time):
        return v.replace(second=0, microsecond=0), False
    if isinstance(v, (int, float)) and 0 <= v < 1:  # an Excel fraction of a day
        m = int(round(v * 24 * 60))
        return datetime.time(m // 60 % 24, m % 60), False
    s = str(v).strip().upper().replace(".", ":")
    for fmt in ("%H:%M", "%I:%M %p", "%I:%M%p", "%I %p", "%H:%M:%S"):
        try:
            return datetime.datetime.strptime(s, fmt).time(), False
        except ValueError:
            pass
    return None, False


def _text(v):
    if v is None:
        return ""
    if isinstance(v, float) and v.is_integer():
        v = int(v)
    return str(v).strip()


def signature(r):
    """What makes a row 'the same post': video, when, and where to."""
    return "|".join([r["video"].lower(), r["date"].isoformat() if r["date"] else "", r["time"].strftime("%H:%M") if r["time"] else "",
                     r["youtube"].lower(), r["instagram"].lower().lstrip("@"), r["facebook"].lower()])


def read_plan():
    """The Plan rows: [{"row", "date", "time", "video", ... "status"}] and a list of problems found."""
    path = file_path()
    wb = openpyxl.load_workbook(path, data_only=True, read_only=True)
    try:
        if "Plan" not in wb.sheetnames:
            raise ValueError("The workbook has no sheet called Plan.")
        ws = wb["Plan"]
        rows = list(ws.iter_rows(values_only=True))
    finally:
        wb.close()
    if not rows:
        return [], []
    head = [_text(h).lower() for h in rows[0]]
    idx = {name: head.index(name.lower()) for name in PLAN_COLS if name.lower() in head}
    missing = [n for n in ("Date", "Video", "Status") if n not in idx]
    if missing:
        raise ValueError("The Plan sheet is missing the column(s): " + ", ".join(missing))

    def cell(row, name):
        i = idx.get(name)
        return row[i] if i is not None and i < len(row) else None

    out, problems = [], []
    for n, row in enumerate(rows[1:], start=2):
        video = _text(cell(row, "Video"))
        if not video:
            continue
        d = _date(cell(row, "Date"))
        t, no_time = _time(cell(row, "Time"))
        r = {"row": n, "date": d, "time": t, "no_time": no_time, "video": video,
             "title": _text(cell(row, "Title")), "caption": _text(cell(row, "Caption")),
             "tags": [x.strip() for x in re.split(r"[,\n]", _text(cell(row, "Tags"))) if x.strip()],
             "youtube": _text(cell(row, "YouTube channel")), "instagram": _text(cell(row, "Instagram account")),
             "facebook": _text(cell(row, "Facebook Page")),
             "kids": _text(cell(row, "Made for kids")).lower() in ("yes", "y", "true", "1", "haan"),
             "status": _text(cell(row, "Status")).lower()}
        if not d:
            problems.append(f"Row {n}: the Date is missing or not a date (write it like 02-12-2026).")
            continue
        if t is None:
            problems.append(f"Row {n}: the Time is not a time (write it like 18:30).")
            continue
        r["due"] = datetime.datetime.combine(d, t)
        r["sig"] = signature(r)
        out.append(r)
    return out, problems


# ---------- writing results ----------
class SheetBusy(Exception):
    """Excel has the file open (Windows locks it), so nothing can be written now."""


def _apply_lists(wb):
    ws = wb["Plan"]
    ws.data_validations.dataValidation = []
    col = {name: openpyxl.utils.get_column_letter(i) for i, name in enumerate(PLAN_COLS, 1)}
    lists = [("Video", "=Videos!$A$2:$A$1000"), ("YouTube channel", "=Accounts!$A$2:$A$100"),
             ("Instagram account", "=Accounts!$B$2:$B$100"), ("Facebook Page", "=Accounts!$C$2:$C$100"),
             ("Made for kids", '"yes,no"')]
    for name, formula in lists:
        dv = DataValidation(type="list", formula1=formula, allow_blank=True, showErrorMessage=False)
        dv.add(f"{col[name]}2:{col[name]}1000")
        ws.add_data_validation(dv)
    for name in APP_COLS:
        ws[f"{col[name]}1"].fill = PatternFill("solid", fgColor="4A5163")
    ws.column_dimensions[col["Date"]].number_format = "DD-MM-YYYY"


def _put(cell, value):
    """Write a value as plain data: a text that starts with '=' (a file or account name) never becomes a formula."""
    cell.value = value
    if isinstance(value, str) and value.startswith("="):
        cell.data_type = "s"
    return cell


def _fill_list(ws, rows):
    ws.delete_rows(2, ws.max_row + 1)
    for i, r in enumerate(rows, 2):
        for j, v in enumerate(r, 1):
            _put(ws.cell(row=i, column=j), v)


def write(results, stats_rows, videos, accounts):
    """results: {sig: {"status", "youtube", "instagram", "facebook", "note"}} for Plan rows.
    Rewrites Stats, Videos and Accounts completely. Raises SheetBusy while Excel has the file open."""
    path = file_path()
    for attempt in range(3):
        before = os.path.getmtime(path)
        try:
            wb = openpyxl.load_workbook(path)
        except PermissionError:
            raise SheetBusy()
        for name, cols in (("Stats", STATS_COLS), ("Videos", None), ("Accounts", None)):
            if name not in wb.sheetnames:
                ws = wb.create_sheet(name)
                _head(ws, cols or [])
        ws = wb["Plan"]
        head = [_text(c.value).lower() for c in ws[1]]
        # columns Shri Reach fills: add any that the user deleted
        for name in APP_COLS:
            if name.lower() not in head:
                ws.cell(row=1, column=len(head) + 1, value=name).font = Font(bold=True, color="FFFFFF")
                head.append(name.lower())
        ci = {name: head.index(name.lower()) + 1 for name in PLAN_COLS if name.lower() in head}
        for row in range(2, ws.max_row + 1):
            vals = {name: ws.cell(row=row, column=ci[name]).value for name in PLAN_COLS if name in ci}
            if not _text(vals.get("Video")):
                continue
            d = _date(vals.get("Date"))
            t, _ = _time(vals.get("Time"))
            if not d or t is None:
                continue
            sig = signature({"video": _text(vals["Video"]), "date": d, "time": t,
                             "youtube": _text(vals.get("YouTube channel")), "instagram": _text(vals.get("Instagram account")),
                             "facebook": _text(vals.get("Facebook Page"))})
            res = results.get(sig)
            if not res:
                continue
            for name, key in (("Status", "status"), ("YouTube link", "youtube"), ("Instagram link", "instagram"),
                              ("Facebook link", "facebook"), ("Note", "note")):
                if "status" not in res and key != "note":
                    continue  # a row that was not posted only gets its Note: your Status word stays
                c = _put(ws.cell(row=row, column=ci[name]), res.get(key) or None)
                if key in ("youtube", "instagram", "facebook") and res.get(key):
                    c.hyperlink = res[key]
                    c.font = Font(color="1155CC", underline="single")
                if key == "status":
                    c.fill = PatternFill("solid", fgColor=STATE_FILL.get(res.get("status"), "FFFFFF"))
            if isinstance(vals.get("Date"), (datetime.date, datetime.datetime)):
                ws.cell(row=row, column=ci["Date"]).number_format = "DD-MM-YYYY"
        st = wb["Stats"]
        _fill_list(st, stats_rows)
        for row in range(2, st.max_row + 1):
            st.cell(row=row, column=1).number_format = "DD-MM-YYYY"
            link = st.cell(row=row, column=5)
            if link.value:
                link.hyperlink = link.value
                link.font = Font(color="1155CC", underline="single")
        st.auto_filter.ref = f"A1:G{max(st.max_row, 1)}"
        _fill_list(wb["Videos"], videos)
        acc = wb["Accounts"]
        acc.delete_rows(2, acc.max_row + 1)
        for i, col in enumerate(accounts, 1):
            for j, name in enumerate(col, 2):
                _put(acc.cell(row=j, column=i), name)
        _apply_lists(wb)
        if os.path.getmtime(path) != before:
            wb.close()
            time.sleep(1)
            continue  # you saved the file while we were working: start again with your version
        try:
            wb.save(path)
        except PermissionError:
            raise SheetBusy()
        return True
    return False
