<p align="center">
  <img src="https://cdn.jsdelivr.net/gh/shriduttnaik/shri-reach@main/docs/media/banner.svg" width="100%" alt="SHRI REACH by SHRI LABS - post to YouTube, Instagram and Facebook from one Excel plan">
</p>

<p align="center">
  <img src="https://img.shields.io/badge/Windows-10%20%7C%2011-0078D6?style=for-the-badge&logo=windows&logoColor=white" alt="Windows 10 or 11">
  <img src="https://img.shields.io/badge/Python-3.10%2B-3776AB?style=for-the-badge&logo=python&logoColor=white" alt="Python 3.10 or newer">
  <img src="https://img.shields.io/badge/cost-free-39FF88?style=for-the-badge" alt="Free">
  <img src="https://img.shields.io/badge/license-MIT-4AA8FF?style=for-the-badge" alt="MIT license">
</p>

<p align="center"><b>Shri Reach</b> is an app by <b>Shri Labs</b>, a sister app of
<a href="https://github.com/shriduttnaik/shri-tools">Shri Tools</a>.</p>

<p align="center"><b>Write one row in Excel. Your video goes up on YouTube, Instagram and Facebook at that time,
and every evening its views and likes come back into the same Excel file.</b></p>

No paid service and no middleman: Shri Reach runs on your own Windows PC and only talks to YouTube's and Meta's own
official APIs, with your own free Google project and your own free Meta app.

<p align="center"><img src="https://cdn.jsdelivr.net/gh/shriduttnaik/shri-reach@main/docs/media/app.png" width="90%" alt="The Shri Reach page"></p>

## ✨ What it does

1. **Excel decides.** One row per video in the **Plan** sheet: date, time, video, and which YouTube channel,
   Instagram account and Facebook Page it goes to (drop-down lists).
2. **It posts on time, public.** YouTube (vertical videos up to 3 minutes become Shorts), Instagram Reels, and
   Facebook Reels (vertical, 3 to 90 seconds) or normal Page videos.
3. **Links come back.** Status, the three links and a note are written into the same row.
4. **Daily numbers.** Every day at 21:00 (you choose the time) the **Stats** sheet gets one row per video, platform
   and day with **views** and **likes**.

Safe by design: a row is never posted twice, the same video does not go to the same account twice unless you ask
for it, and late rows (more than 3 days) are not posted by surprise.

## 🚀 Start in 5 steps

**What you need:** Windows 10 or 11, [Python 3.10 or newer](https://www.python.org/downloads/) (tick
*Add python.exe to PATH* when installing) and Microsoft Excel (or any program that opens `.xlsx`).

1. **Download** this repository: green **Code** button → **Download ZIP**, and unzip it to a folder such as
   `D:\ShriReach`.
2. **Start it**: double-click **`Open-ShriReach.bat`**. The first time it installs `openpyxl` (the Excel library) by
   itself. Your Shri Reach page opens at <http://127.0.0.1:7894>.
   Tip: right-click the file → *Send to* → *Desktop (create shortcut)*.
3. **Connect YouTube**: make your free Google key ([setup B](#b-google-key-for-youtube-free-about-10-minutes)) and press
   **Connect a YouTube channel**.
4. **Connect Facebook and Instagram**: make your free Meta app ([setup C](#c-meta-app-for-facebook-and-instagram-free))
   and paste its App ID, App Secret and token.
5. **Plan a video**: put it in the `videos` folder, press **Open Excel plan**, fill one row, save (Ctrl+S) and close
   Excel. Do one test first ([setup D](#d-the-first-test-important)).

## 📋 The Excel plan

| Column | What to write | Filled by |
| --- | --- | --- |
| Date | `02-12-2026` (day-month-year) | you |
| Time | `18:30`. Empty = as soon as that date comes | you |
| Video | the file name, from the drop-down (the **Videos** sheet lists them) | you |
| Title, Caption, Tags | empty = use the text file next to the video | you (optional) |
| YouTube channel / Instagram account / Facebook Page | from the drop-downs; empty = not posted there | you |
| Made for kids | `yes` or `no` (YouTube) | you |
| Status | `posting`, `posted`, `partly posted`, `failed` | Shri Reach |
| YouTube link, Instagram link, Facebook link, Note | the live posts and what happened | Shri Reach |

**Words you can type in Status:** `skip` (hold this row), `retry` (try the platforms that failed in this row
again), `again` (post a video that is already on that account from another row).

**Texts:** a file with the same name as the video (`my video.txt` or `my video_youtube.txt`) gives the title,
caption and tags:

```text
TITLE
My first video

DESCRIPTION
One line about the video.

TAGS
food, travel

HASHTAGS
#shorts
#food
```

**Stats sheet:** Date, Video, Platform, Account, Link, Views, Likes. The numbers are the totals on that day, so
today minus yesterday is the day's growth.

## 🔧 One-time setup

You type every password and verification code yourself, on Google's and Meta's own pages. Shri Reach never sees
your passwords; it only keeps the permissions (tokens) you give it, in its `data` folder.

### A. Accounts

1. A **Gmail** for your brand (2-Step Verification on).
2. A **YouTube channel** on it: [youtube.com/channel_switcher](https://www.youtube.com/channel_switcher) →
   *Create a channel*. Verify the phone at [youtube.com/verify](https://www.youtube.com/verify).
3. A **Facebook profile** in your real name (Meta requires it), then a **Facebook Page** for the brand.
4. An **Instagram** account switched to **Professional → Creator**, linked to the Page
   (Page settings → *Linked accounts* → *Instagram*).

### B. Google key for YouTube (free, about 10 minutes)

1. [console.cloud.google.com/projectcreate](https://console.cloud.google.com/projectcreate): project **Shri Reach** →
   Create. No billing is needed.
2. Enable the [YouTube Data API v3](https://console.cloud.google.com/apis/library/youtube.googleapis.com).
3. [Google Auth Platform](https://console.cloud.google.com/auth/overview) → *Get started*: app name **Shri Reach**,
   your Gmail, audience **External**, Create.
4. *Audience* → *Test users* → add your Gmail.
5. *Clients* → *Create client* → type **Desktop app** → Create → **Download JSON**.
6. On the Shri Reach page: **Choose the Google JSON file** → **Connect a YouTube channel** → pick the channel → on
   "Google hasn't verified this app" press *Advanced* → *Go to Shri Reach* → allow.

While the Google project is in *Testing*, Google signs the channel out every 7 days. To stop that, press
*Audience* → **Publish app** (Google asks for a home page and a privacy policy: [`docs/`](docs) has both, ready for
GitHub Pages).

### C. Meta app for Facebook and Instagram (free)

1. [developers.facebook.com/apps/creation](https://developers.facebook.com/apps/creation/) with your real-name
   profile: name **Shri Reach**, use case *Other*, type *Business*, no business portfolio.
2. Add the products **Instagram** (API setup with Facebook login) and **Facebook Login for Business**.
3. *App settings* → *Basic*: app icon `shrireach_1024.png`; copy the **App ID** and **App Secret** into the page.
4. [Graph API Explorer](https://developers.facebook.com/tools/explorer/): choose the app, add the permissions
   `pages_show_list, pages_read_engagement, pages_manage_posts, read_insights, instagram_basic,
   instagram_content_publish, instagram_manage_insights, business_management`, press **Generate Access Token**,
   allow your Page and Instagram account, paste the token into the page → **Connect**. Shri Reach swaps it for a
   long-lived one and renews it every week.

### D. The first test (important)

Plan one short vertical video for "now" to all three accounts. When the links appear, open each one in a private
window where you are not signed in.

- **Facebook or Instagram post not visible there?** The Meta app is still in *Development mode*: add the privacy
  policy URL (and the same URL with `#delete` as the data deletion URL) in *App settings → Basic*, switch the app to
  **Live**, delete the hidden posts and add a new row with only those columns and `again` in Status.
- **YouTube says the video was made private?** YouTube keeps uploads from new, unchecked Google projects private
  until the project passes YouTube's free API audit. The Note column tells you when this happens.

## 📏 Free limits

| | |
| --- | --- |
| YouTube | your Google project's free daily allowance, roughly 6 uploads a day; it resets at midnight Pacific time. Reading views and likes costs almost nothing. |
| Instagram | about 50 posts a day through the API. Reels 3 seconds to 15 minutes, at most 300 MB. |
| Facebook | vertical 3 to 90 second videos go up as Reels, others as Page videos. |

## 💡 Good to know

- The PC must be on and Shri Reach running at post time. Rows up to 3 days late still go up when it starts.
- Excel must be **closed** for Shri Reach to write results. Until then they wait safely and go in by themselves.
- Keep the workbook plain: Shri Reach rewrites it, so charts or pictures added to it would be lost. Make charts in
  another file that reads from it.
- Videos always go up **public**. For realistic AI videos keep the *altered or synthetic content* label on
  (Settings card), and add a caption line such as "Made with AI tools" if you like.
- If the PC shuts down during a post, a YouTube upload continues where it stopped. A half-done Instagram or
  Facebook post is marked failed: check the account, then type `retry`.

## 🔒 Privacy and safety

- Everything runs on your PC. The page answers only on `127.0.0.1`, and only the page itself can change things.
- Your keys and tokens live in the `data` folder: **never share it or upload it** (it is in `.gitignore`).
- Remove access any time: **Disconnect** on the page, then
  [myaccount.google.com/permissions](https://myaccount.google.com/permissions) and Facebook *Settings → Business
  integrations*.

<details>
<summary><b>How it works inside</b></summary>

| File | Job |
| --- | --- |
| `app.py` | the local web server and page API (standard library) |
| `runner.py` | reads the plan every minute, posts one video at a time, reads stats once a day, writes Excel |
| `sheet.py` | the workbook: Plan, Stats, Videos, Accounts and Help sheets, drop-down lists |
| `youtube.py` | Google sign-in (PKCE), resumable uploads in 8 MB pieces, views and likes |
| `meta.py` | Meta Graph API: Instagram Reels, Facebook Reels and Page videos, insights |
| `videos.py` `mp4info.py` | finds videos and their text files, reads length and shape without ffmpeg |
| `index.html` | the page |

Rows are matched by a signature (video + date + time + accounts), so a post is never repeated even while Excel is
open and the Status cannot be written yet. The only package needed is `openpyxl`.

</details>

## 📄 License

[MIT](LICENSE). Shri Reach uses the official YouTube Data API and Meta Graph API; follow YouTube's, Instagram's and
Facebook's own terms for what you post.
