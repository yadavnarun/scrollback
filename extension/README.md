# Scrollback browser extension

Save the page you're on to your self-hosted Scrollback — from the toolbar, the right-click menu or a keyboard shortcut.
One codebase ([WXT](https://wxt.dev) + React + TypeScript + Tailwind v4) builds Chrome/Edge (MV3) and Firefox (MV3).

## Ways to save

| | What gets saved |
| --- | --- |
| **Toolbar popup** | The current tab, plus an optional note. Enter saves (Shift+Enter = new line). If you're in shared vaults, pick where it goes (see *Vaults* below). Shows *Saved* / *Already saved* with an **Open in Scrollback** link (`<server>/reels/<id>`) and which vaults it's in; sharing a profile/channel follows that creator. |
| **Right-click → page** | The page URL. |
| **Right-click → link** | The link's URL. |
| **Right-click → selection** | The page URL, with the selected text (quoted) as the note. |
| **Right-click → image** | The image is downloaded by the extension and uploaded as a screenshot (`POST /api/reels/upload`, multipart `file`; the page title + URL go in the note, so the item links back to the page). AVIF/SVG/etc. are re-encoded to PNG. If the image can't be downloaded (CORS, sign-in-only image), the image's URL is saved instead. |
| **Shortcut** `Alt+Shift+S` (⌥⇧S on macOS) | The current page. A ✓ / ! badge on the icon and a notification confirm it — click the notification to open the item. |

Every save is accepted instantly, even when Scrollback is asleep, the tunnel is down or the extension isn't set up
yet — it waits on this device and uploads later (see *Offline queue*).

## Offline queue

Every save — popup, right-click (page, link, selection, image) and shortcut — is first written to a queue in
`browser.storage.local`, then sent right away. The queue survives browser restarts and service-worker shutdowns.

| When sending… | What happens |
| --- | --- |
| **Works** | Removed from the queue. Popup shows *Saved* with **Open in Scrollback**; menu/shortcut saves flash ✓ and notify. |
| **Network error, timeout (45 s), `5xx` (e.g. `502`/`530` from a tunnel that's down), `429`, `404`** | Kept. Popup shows *Saved on this device — it'll upload when Scrollback is reachable*; the badge shows how many are waiting (e.g. `2`, grey). The rest of the queue isn't tried in the same round (the server is down for all of them). |
| **`401`, or a `403` that doesn't come from Scrollback itself (a proxy/Access wall)** | Kept, badge `!` (amber). Popup and options say the access token needs fixing; **Save & connect** in options uploads them. |
| **Not configured / host permission missing** | Kept, badge `!`; menu/shortcut saves open the options page. Uploaded once you connect. |
| **Refused for good** — `400`, `413`, `415` (unsupported file), `422` (no/invalid URL, unknown vault), and Scrollback's own `403` (a vault you can only view) | Dropped, with a notification naming the item and the server's reason (in the popup, an error under the form). |

**When it retries**: on browser start (`runtime.onStartup`) and install/update, every minute via `browser.alarms` while
anything is waiting (each item backs off 1 → 2 → 4 → 8 → 16 → 30 min, capped at 30), whenever the popup opens, after
**Save & connect** in options, and on **Send now** in the popup's *Waiting to upload (N)* list (which also shows each
item's host, age and last error, with × to remove one). The popup-open, Send now, settings and new-save flushes ignore
backoff. Oldest first; saving the same URL to the same vaults again while it waits doesn't add a second item (a new
note replaces the old one).

**One flush at a time**: only the background changes the queue (the popup and options page send it messages). Flushes
are serialized in memory, plus a 90-second lease in storage (`queueLock`) that the background clears on start — a
service worker killed mid-flush can't leave the queue stuck.

**What's stored per item**: the URL, note/selection, the chosen vault ids (or "last used", resolved when it's sent —
so a menu save made while offline still goes to your last-used vaults, never silently to Personal), a title for the
list, created time, attempts and last error. **Never the access token** — it stays in `settings` and is read at send
time. Right-clicked images up to 2 MB are kept as base64 so they upload even if the page is gone; bigger ones (or once
~6 MB of images are waiting, to stay inside storage.local's 10 MB quota) keep only the image address and are downloaded
again when sent (falling back to saving the address, as before).

Code: `utils/queue.ts` (queue logic, no browser APIs), `utils/queue-browser.ts` (storage, sender, messages),
`entrypoints/background.ts` (alarm, badge, notifications).

## Install from source

```bash
cd extension
npm install
npm run build            # → .output/chrome-mv3/
npm run build:firefox    # → .output/firefox-mv3/
npm run zip              # → .output/scrollback-extension-<version>-chrome.zip
npm run zip:firefox      # → .output/scrollback-extension-<version>-firefox.zip (+ sources zip for AMO)
```

**Chrome / Edge**: open `chrome://extensions` (or `edge://extensions`), switch on **Developer mode**, click
**Load unpacked** and pick `extension/.output/chrome-mv3`.

**Firefox** (128+): open `about:debugging#/runtime/this-firefox`, click **Load Temporary Add-on…** and pick
`extension/.output/firefox-mv3/manifest.json`. Temporary add-ons are removed when Firefox restarts; for a permanent
install, sign the Firefox zip on addons.mozilla.org (unlisted is fine) or use Firefox Developer Edition/Nightly with
`xpinstall.signatures.required = false`.

Development with live reload: `npm run dev` (Chrome) / `npm run dev:firefox` — WXT opens a fresh browser profile with the
extension loaded.

## Configure

Click the toolbar icon → **Open settings** (or right-click the icon → Options):

1. **Address** — where you open Scrollback, e.g. `https://reels.example.com` or `http://localhost:47613`. Paths are
   ignored; `localhost`/LAN addresses default to `http://`, everything else to `https://`.
2. **Access token** — create a personal access token in Scrollback → **Settings → Account → Access tokens** (name it
   e.g. "Browser extension"; it's shown once and starts with `sbp_`) and paste it here. Saves then land in *your*
   library, as you. The owner's access code (`APP_TOKEN` from `backend/.env`) still works too and acts as the
   instance owner. Pasting a whole `Bearer …` header is fine — the prefix and stray whitespace are stripped.
3. **Save & connect** — the browser asks to let the extension reach that address (see below), then it checks
   `GET /api/me` with `Authorization: Bearer <token>`. **Test connection** does the same without saving.

Settings are kept in `browser.storage.local` in this browser profile only. The token is sent only to your
Scrollback server, as a bearer token, and never logged. Requests are made with `credentials: "omit"`, so your
Scrollback login cookie is never used. Revoke a token any time in Settings → Account; the extension then asks for a
new one.

## Vaults

If you're a member of shared vaults you can add to (owner or editor), the popup shows a **Save to** row of chips —
*Personal* plus each shared vault. Toggle any combination (Tab to a chip, Space/Enter toggles it); the last set you
used is remembered (per server and account) and pre-selected next time, minus vaults you've left or can only view.
With only your personal vault — or against an older server without vaults — there's no picker and saves go where they
always did. Right-click and shortcut saves use the same last-used set.

After saving, the popup says which vaults hold the item. *Already saved* means you could already see it; saving
something another member saved earlier counts as a new save for you (and may already be processed).

## Permissions

| Permission | Why |
| --- | --- |
| `activeTab` | Read the current tab's URL/title/icon — only when you click the button, use the shortcut or the menu. No access to browsing history or page contents. |
| `contextMenus` | The right-click “Save … to Scrollback” items. |
| `storage` | Remember your address, access token, last-used vaults and saves waiting to upload. |
| `notifications` | Confirm shortcut/menu saves (“Saved to Scrollback”), and say when waiting saves were uploaded or refused. |
| `alarms` | Retry saves that are waiting to upload, once a minute and only while something is waiting. Chrome/Edge stop the background service worker when idle, so a timer (`setInterval`) wouldn't survive; an alarm wakes it. |
| Optional host permission for **your server only** | Asked at runtime when you press *Save & connect* — e.g. `https://reels.example.com/*`. The manifest declares `optional_host_permissions: http://*/*, https://*/*` only so that any self-hosted address can be requested; nothing is granted at install, and changing the address releases the old one. |

There is no content script and no `<all_urls>`/`tabs` permission.

## How it talks to the backend

- `POST /api/reels` `{ text: <url>, note?, vaults?: [id] }` → `201 { id, status, duplicate: false, vault_ids }`,
  `200 { …, duplicate, vault_ids, added_to }` for something already on the server, or `200 { followed_creator }` for a
  profile/channel URL (`backend/app/api/reels.py`). `vaults` is sent only when the picker is shown.
- `POST /api/reels/upload` multipart `file` (+ `note`, + `vaults` repeated once per vault) for images.
- `GET /api/me` to test the token and, on servers with vaults, list them (`{ user, vaults, personal_vault_id }`). Auth
  is `Authorization: Bearer <sbp_… token or APP_TOKEN>` (`backend/app/auth.py`); see `docs/design/vaults.md`.
- Requests time out after 45 s in the background (8 s for the popup's checks) — a sleeping tunnel can hang instead of
  failing — and count as unreachable.
- Errors become actionable messages: unreachable (“Can't reach host — is Scrollback running?”), `401` (token not
  accepted → settings), not configured / permission missing (→ settings), `403`/`422`/`413` (the server's own reason,
  e.g. a vault you can only view), `404` (“That address doesn't look like Scrollback”).
- The client is plain TypeScript with no browser APIs, so it runs in Node too:
  `import { saveLink } from "./utils/api"` → `saveLink({ server, token }, text, { note?, vaults?, fetch? })`.

**CORS — no backend change needed.** The backend has no CORS middleware, and doesn't need one for the extension: once
the host permission for the server is granted, requests from extension pages (popup, options) and the background
script are exempt from CORS in both Chrome and Firefox — no preflight, and the response is readable. (Content scripts
would be subject to CORS, which is why the extension has none.) The backend doesn't check `Origin`, so the
`chrome-extension://…` / `moz-extension://…` origin header is harmless.

## Chrome vs Firefox

- **Background**: a service worker on Chrome/Edge, an event page (`background.scripts`) on Firefox — WXT generates both.
  Both can be stopped when idle; the queue lives in storage and retries ride on `browser.alarms`, so neither cares.
  Messages use `sendResponse` + `return true` (not a returned Promise), which every Chrome version and Firefox accept.
- **Host permission prompt**: Firefox only shows it during a user gesture, and the gesture ends at the first `await`, so
  the options page calls `permissions.request()` synchronously in the click handler (`Options.tsx`, `connect`).
- **Match patterns**: Firefox rejects patterns with a port, so the permission is requested for `http://localhost/*`
  rather than `http://localhost:47613/*` (Chrome treats both the same).
- **Firefox needs 128+** (`optional_host_permissions` in MV3); the manifest sets a gecko id
  (`scrollback@scrollback.app`) and `data_collection_permissions: none` (data goes only to your own server).
- **Shortcut settings**: Chrome/Edge at `chrome://extensions/shortcuts`; Firefox at about:addons → ⚙ → *Manage Extension
  Shortcuts*. If `Alt+Shift+S` is taken by another extension, the browser leaves it unassigned — set one there.

## Tests

```bash
npm test          # unit tests: URL normalisation, token clean-up, vault picker logic, API client (request shape,
                  # duplicates, vaults, error mapping, timeouts), settings storage, offline queue (enqueue/dedupe,
                  # success removal, retry vs auth vs drop, backoff, flush lock, image storage, last-used vaults)
npm run compile   # type-check
npm run test:e2e  # against a throwaway demo backend (default http://localhost:47699); deletes what it creates.
                  # The queue e2e puts a local TCP proxy in front of it to play "tunnel down", saves twice,
                  # brings it back, flushes and checks both uploaded.
```

Never point `test:e2e` at a real library: it saves (then deletes) test links and an image.

## Layout

```
wxt.config.ts            manifest (permissions, command, Firefox settings)
entrypoints/background.ts context menus, shortcut, offline-queue runner (alarm, flush), badge + notifications
entrypoints/popup/        toolbar popup (Popup.tsx takes its dependencies as props)
entrypoints/options/      settings page
utils/api.ts              API client + error mapping (no browser APIs; usable from Node)
utils/token.ts            access-token clean-up + kind (personal sbp_… vs owner's access code)
utils/vaults.ts           vault picker logic: editable vaults, default/last-used selection, request field
utils/url.ts              address normalisation, permission pattern, link helpers
utils/settings.ts         storage (settings, last-used vaults) + "is it ready?" (config + permission)
utils/queue.ts            offline/retry queue: enqueue/dedupe, flush + lock, error classification, backoff, badge
utils/queue-browser.ts    queue storage, the sender (client + vaults + images), popup/options ↔ background messages
utils/image.ts            right-clicked image → uploadable Blob
assets/app.css            design tokens (subset of frontend/src/app.css)
public/icon/              16/32/48/128 icons rendered from frontend/src/brand/mark.svg
```
