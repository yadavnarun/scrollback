# Importing what you already saved

Search, Ask, connections and themes get useful once a library has a few hundred saves. If you've been saving things
elsewhere, bring them in at once: **Settings › Import many**, or **Import many…** at the bottom of the Save sheet.

1. Paste links (any text with links in it, or a YouTube playlist link), or upload an export file.
2. Scrollback shows what it found before saving anything: how many links are new, how many you already have, a
   breakdown by source, and how many AI calls processing them will make.
3. Choose which sources and which vault, and **Understand everything** or **Quick import**, then start.

Imported saves wait behind anything you share: a link you share while an import runs is processed first. Progress
("312 imported · 40 ready · 272 waiting") is on the same page, with **Pause**, **Resume** and **Cancel the rest**.
Cancelling removes the saves that haven't started; everything already imported stays. Imported saves don't send a
notification each.

## What it costs

A fully processed save makes about 10 AI calls when Deeper research runs automatically: notes, a fact check, "how it
was made" for videos, connections and the research itself. With Deeper set to **manual** (Settings › Pipeline ›
`research.mode`) it's about half. The preview shows the estimate for your import and your settings before you start.

**Quick import** makes no AI calls now. Each save is downloaded and indexed (title, caption or page text, YouTube
subtitles, a thumbnail), so it shows up in search within minutes. Later, tap **Understand these** on the import to
process them all, or **Understand this** on one save when you open it.

## Limits

- One import queues at most **2,000** new saves. For a bigger export, import the same file again when the first batch
  is done: what's already saved is skipped, so it picks up the rest.
- Upload size: 20 MB. Zip files are read, but only the files that matter (see below).
- Only `http(s)` links are imported. Links to your own network (`localhost`, `192.168.…`, `*.local`) are left out, and
  profile or channel links are skipped (share one on its own to follow that creator).
- The same link saved twice, or a link someone else on your server already saved, is never processed twice.

## Getting your export

### Instagram saved posts

1. Instagram app › your profile › ☰ › **Accounts Center** › **Your information and permissions** › **Download your
   information**.
2. Choose **Some of your information**, tick **Saved** (under Your Instagram activity), pick **Download to device**,
   format **JSON** (HTML works too), date range **All time**. Media quality doesn't matter.
3. When the email arrives, download the zip. Upload the zip as it is, or just
   `your_instagram_activity/saved/saved_posts.json` (and `saved_collections.json` for posts in collections).

Instagram reels download only with your Instagram cookies set up (Settings › Instagram cookies).

### YouTube

- **A playlist:** paste its link (`https://www.youtube.com/playlist?list=…`). Up to five playlists per import.
- **Watch Later / Liked videos** are private. Either upload a cookies.txt that also holds `youtube.com` cookies in
  Settings (the same file as your Instagram cookies), then paste `https://www.youtube.com/playlist?list=WL`; or use
  Google Takeout:
- **Google Takeout:** [takeout.google.com](https://takeout.google.com) › deselect all › **YouTube and YouTube Music** ›
  *All YouTube data included* › only **playlists**. Upload the zip, or the CSV for one list from
  `Takeout/YouTube and YouTube Music/playlists/` (for example `Watch later-videos.csv`).

### Browser bookmarks

- **Chrome / Edge / Brave:** Bookmarks manager (⌘⇧O / Ctrl+Shift+O) › ⋮ › **Export bookmarks**.
- **Firefox:** Bookmarks › Manage bookmarks › Import and Backup › **Export Bookmarks to HTML…**
- **Safari:** File › **Export › Bookmarks…**

Upload the `.html` file. Folders are flattened; bookmarklets and browser-internal pages are skipped.

### Pocket

Pocket's export (getpocket.com/export, before the service closed) is an HTML file, or a zip with `part_000000.csv`.
Upload either.

### Raindrop.io

Settings › **Backups** › **Export** › CSV (or HTML). Upload the file; the `url` column is used, cover images are not.

### Readwise Reader

Reader › Preferences › **Export** › *Export library (CSV)*. Upload the CSV; the `URL` column is used.

### Anything else

Any CSV with a `url` or `link` column works, as does any text or JSON file with links in it.
