# Share to Scrollback from iPhone / iPad (Apple Shortcut)

iOS and iPadOS don't support the Web Share Target API, so an installed Scrollback web app never appears in the
share sheet (see `docs/browser-support.md`). An Apple Shortcut does the same job: it shows up in the share sheet,
takes whatever you shared and POSTs it to your Scrollback server.

## What the server expects

`POST <server>/api/reels` (`backend/app/api/reels.py`, `share()`)

| | |
| --- | --- |
| Header | `Authorization: Bearer <access code>`: the same access code you sign in with (`APP_TOKEN`; checked in `backend/app/auth.py`, `require_auth`) |
| Header | `Content-Type: application/json` (Shortcuts sets it when the body is JSON) |
| Body | `{"text": "<the shared URL or text>", "note": "<optional note>"}`. `text` can be a bare URL or a whole message that contains one; the server pulls the link out (`app/sources.py`). |
| Responses | `201 {"id", "status", "duplicate": false, "previous_status": null, "retried": false}` new save · `200 {..., "duplicate": true, "previous_status", "retried"}` already saved (`retried` is true only when it had failed and this share started it again) · `401` wrong/missing code · `422` unsupported link |

`<server>` is the address you open Scrollback at, e.g. `https://scrollback.your-tailnet.ts.net`. The phone must be able
to reach it (same Wi-Fi/LAN, Tailscale, or a public HTTPS address). Use HTTPS if you can: the access code travels in
the header.

## Build it (about two minutes)

1. Open the **Shortcuts** app → **+** (new shortcut). Tap the name at the top, call it **Scrollback**, and pick an icon.
2. Tap the **ⓘ** (Details) button at the bottom → turn on **Show in Share Sheet** → Done.
   The first action becomes *"Receive **Any** input from **Share Sheet**"*. Tap **Any** and keep only **URLs** and
   **Text** (add **Safari web pages** too if you want to share from Safari). Set *"If there's no input"* to
   **Get Clipboard**, so running the shortcut from the Home Screen saves whatever link you copied.
3. Add the action **Get Contents of URL**.
   - URL: `<server>/api/reels`
   - Tap **Show More**:
     - **Method**: `POST`
     - **Headers** → Add new header: Key `Authorization`, Value `Bearer <your access code>` (one space after `Bearer`).
     - **Request Body**: `JSON` → Add new field → **Text**: Key `text`, Value: tap the variable bar and choose
       **Shortcut Input**.
     - Optional: another Text field `note` → Value **Ask Each Time** if you want to add a note while sharing.
4. Add **Get Dictionary Value** → Get **Value** for key `duplicate` in **Contents of URL** (optional; for the message).
5. Add **Show Notification** → text `Saved to Scrollback` (or use an **If** on step 4's value to say
   `Already in Scrollback`).
6. Done. In any app: **Share** → scroll the app row or tap **More**/**Edit Actions** → **Scrollback**. It runs in the
   background and shows the notification.

## Tips and troubleshooting

- **"Allow Scrollback to connect to …?"** The first run asks permission to contact your server. Tap **Always Allow**.
- **Nothing saved, no error:** add a **Quick Look** action after *Get Contents of URL* to see the server's reply.
  `{"detail": "Not signed in"}` means the header is wrong (check the `Bearer ` prefix and the code).
- **Instagram shares text, not a URL** in some versions ("Check out this reel… https://…"). That's fine: send it as
  `text`; the server extracts the link.
- **Screenshots/photos** aren't handled by this recipe. Use the **+** button in the app (Choose a screenshot) for those.
  (A second shortcut could POST the image as `multipart/form-data` (field `file`) to `/api/reels/upload`; not covered
  here. The file type is read from the file itself, so any content type is fine; anything that isn't an image or video
  gets `415`.)
- **Keep the code private.** Anyone with the shortcut file has your access code. Don't share the shortcut via iCloud
  link without removing the header value first.
- Changing the access code on the server means updating the header in the shortcut.

## Why not a share target?

Web Share Target works only on Chromium-based browsers on Android (installed PWA). WebKit (every browser on iOS) does
not implement it; see `docs/browser-support.md` for the sources and current status.
