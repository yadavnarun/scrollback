# Share to Scrollback from iPhone / iPad (Apple Shortcut)

iOS and iPadOS don't support the Web Share Target API, so an installed Scrollback web app never appears in the
share sheet (see `docs/browser-support.md`). An Apple Shortcut does the same job: it shows up in the share sheet,
takes whatever you shared and POSTs it to your Scrollback server.

## The quick way (about a minute)

Open Scrollback on the iPhone, open **Settings → Set up this device** (or the welcome steps), and in **Add the
Scrollback Shortcut**:

1. Tap **Make a key** and copy it.
2. Tap **Get the Shortcut**, then **Add Shortcut**.
3. It asks two things: paste the **address** (shown under the button) and then the **key**.

Now **Share → Scrollback** works in any app. The first time it asks to connect (tap **Always Allow**) and to show notifications (tap **Allow**).

The Shortcut is `frontend/public/Scrollback.shortcut`, served by your own server at `/Scrollback.shortcut`. It holds
no address or key of anyone's: it asks for both when you add it. Build your own instead with the recipe below if you
want extras such as a vault picker.

## What the server expects

`POST <server>/api/reels` (`backend/app/api/reels.py`, `share()`)

| | |
| --- | --- |
| Header | `Authorization: Bearer <token>`: a personal access token (`sbp_…`, from Settings → Account), so saves land in *your* library. The owner's access code (`APP_TOKEN`) still works and saves as the instance owner. Checked in `backend/app/auth.py`, `current_user`. |
| Header | `Content-Type: application/json` (Shortcuts sets it when the body is JSON) |
| Body | `{"text": "<the shared URL or text>", "note": "<optional note>", "vaults": [<optional>]}`. `text` can be a bare URL or a whole message that contains one; the server pulls the link out (`app/sources.py`). `vaults` is an array of vault ids or names, e.g. `["Personal", "Startup crew"]`; leave it out for your personal vault. |
| Responses | `201 {"id", "status", "duplicate": false, "previous_status": null, "retried": false, "vault_ids"}` new save · `200 {..., "duplicate", "previous_status", "retried", "vault_ids", "added_to"}` already on the server · `401` wrong/missing token · `403` a vault you can only view · `422` unsupported link or unknown vault |

`vault_ids` lists every vault of yours that now holds the item; `added_to` (on the `200`) the ones this share just
added it to. `duplicate` is `true` only if *you* could already see it. Sharing something another member saved earlier
is a new save for you: it comes back with `duplicate: false`, and its `status` may already be `ready` (it isn't
processed twice). `retried` is true only when it had failed and this share started it again.

`<server>` is the address you open Scrollback at, e.g. `https://scrollback.your-tailnet.ts.net`. The phone must be able
to reach it (same Wi-Fi/LAN, Tailscale, or a public HTTPS address). Use HTTPS if you can: the token travels in
the header.

## Get a token

In Scrollback, open **Settings → Account → Access tokens**, create one named **iPhone Shortcut**, and copy it. It's
shown once (it starts with `sbp_`); if you lose it, revoke it and make another. A token per device means you can
revoke just this one later without touching anything else.

## Build it yourself (about two minutes)

1. Open the **Shortcuts** app → **+** (new shortcut). Tap the name at the top, call it **Scrollback**, and pick an icon.
2. Tap the **ⓘ** (Details) button at the bottom → turn on **Show in Share Sheet** → Done.
   The first action becomes *"Receive **Any** input from **Share Sheet**"*. Tap **Any** and keep only **URLs** and
   **Text** (add **Safari web pages** too if you want to share from Safari). Set *"If there's no input"* to
   **Get Clipboard**, so running the shortcut from the Home Screen saves whatever link you copied.
3. Add the action **Get Contents of URL**.
   - URL: `<server>/api/reels`
   - Tap **Show More**:
     - **Method**: `POST`
     - **Headers** → Add new header: Key `Authorization`, Value `Bearer <your token>` (one space after `Bearer`,
       e.g. `Bearer sbp_…`).
     - **Request Body**: `JSON` → Add new field → **Text**: Key `text`, Value: tap the variable bar and choose
       **Shortcut Input**.
     - Optional: another Text field `note` → Value **Ask Each Time** if you want to add a note while sharing.
     - Optional: an **Array** field `vaults` → add a **Text** item per vault, e.g. `Personal` and `Startup crew`
       (names or ids). Leave it out to save to your personal vault. For a choice each time, put a **Choose from
       Menu** (or **Choose from List** with *Select Multiple*) before this action and use its result as the item.
4. Add **Get Dictionary Value** → Get **Value** for key `duplicate` in **Contents of URL** (optional; for the message).
5. Add **Show Notification** → text `Saved to Scrollback` (or use an **If** on step 4's value to say
   `Already in Scrollback`).
6. Done. In any app: **Share** → scroll the app row or tap **More**/**Edit Actions** → **Scrollback**. It runs in the
   background and shows the notification.

## Tips and troubleshooting

- **"Allow Scrollback to connect to …?"** The first run asks permission to contact your server. Tap **Always Allow**.
- **Nothing saved, no error:** add a **Quick Look** action after *Get Contents of URL* to see the server's reply.
  `{"detail": "Not signed in"}` means the header is wrong (check the `Bearer ` prefix and the token, and that the
  token hasn't been revoked). A `403` means a vault in `vaults` is one you can only view; a `422` about vaults means a
  name or id it doesn't know (names are matched, ignoring case, against the vaults you're in).
- **Instagram shares text, not a URL** in some versions ("Check out this reel… https://…"). That's fine: send it as
  `text`; the server extracts the link.
- **Screenshots/photos** aren't handled by this recipe. Use the **+** button in the app (Choose a screenshot) for those.
  (A second shortcut could POST the image as `multipart/form-data` (field `file`) to `/api/reels/upload`; not covered
  here. The file type is read from the file itself, so any content type is fine. Images, videos, documents (PDF,
  Word, PowerPoint, Excel, EPUB, OpenDocument, RTF, text, Markdown, CSV, JSON) and audio files are accepted; anything
  else, and old .doc/.xls/.ppt files, gets `415`.)
- **Keep the token private.** Anyone with the shortcut file has your token. Don't share the shortcut via iCloud
  link without removing the header value first. If it leaks, revoke it in Settings → Account and paste a new one.
- Using the owner's access code instead? Changing it on the server means updating the header in the shortcut.

## Why not a share target?

Web Share Target works only on Chromium-based browsers on Android (installed PWA). WebKit (every browser on iOS) does
not implement it; see `docs/browser-support.md` for the sources and current status.

## Rebuilding the shipped Shortcut

`deploy/ios-shortcut/build_shortcut.py` writes the unsigned Shortcut. iOS only imports signed ones, so sign it on a
Mac (`shortcuts sign` contacts Apple; "anyone" mode uses an anonymous Apple certificate, not your name):

```bash
python3 deploy/ios-shortcut/build_shortcut.py /tmp/Scrollback.shortcut
shortcuts sign --mode anyone --input /tmp/Scrollback.shortcut --output frontend/public/Scrollback.shortcut
```

The signing certificate in the current file is valid until January 2028; re-sign before then.
