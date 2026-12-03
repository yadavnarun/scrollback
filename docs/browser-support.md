# Browser support

Last verified: 2026-12-03

**What this means for Scrollback.** Android with a Chromium browser that mints a real app (Chrome, Samsung Internet) is the
best case. You install the PWA and Scrollback shows up in the Android share sheet, so sharing a reel takes one tap.
On iPhone/iPad, Safari can install Scrollback and (since iOS 16.4) send push notifications to the installed app, but
iOS has **no Web Share Target**. The share-sheet route there is an Apple Shortcut (see `docs/ios-shortcut.md`).
Firefox (Android and desktop) and all Safari versions lack Background Sync and `beforeinstallprompt`. On those browsers
our replay-on-open/online/visibilitychange fallback does the syncing, and install has to go through the browser menu.
Desktop is a reading and triage surface. Install works on Chrome, Edge, Safari macOS (Add to Dock) and, since Firefox 143,
Firefox on Windows. Paste-from-clipboard works everywhere, but every engine asks for consent in its own way.

Legend: ✅ supported · ⚠️ partial / caveat · ❌ not supported · ? unverified. Numbers in [brackets] point to **Sources**.

## Matrix

| Feature | Chrome Android | Samsung Internet | Edge Android | Firefox Android | Safari iOS/iPadOS | Chrome desktop | Edge desktop | Firefox desktop | Safari macOS |
|---|---|---|---|---|---|---|---|---|---|
| 1. PWA install | ✅ WebAPK [7][8] | ✅ ᵃ [10][11] | ⚠️ shortcut only ᵇ [12] | ⚠️ home-screen app ᶜ [13] | ✅ Share → Add to Home Screen [14][15] | ✅ [7][9] | ✅ [16] | ⚠️ Windows only, 143+ [17][18] | ✅ macOS 14+ Add to Dock [19] |
| 2. Web Share Target | ✅ (76+) [1][20] | ✅ ᵃ [1][10][21] | ? ᵇ [1][12] | ❌ parses, no effect [1][22] | ❌ [21][23] | ⚠️ ᵈ [1] | ⚠️ Windows ᵈ [24] | ❌ [1] | ❌ [1] |
| 3. Web Push | ✅ [2] | ✅ [2] | ✅ ᵉ [2] | ✅ (48+) [2] | ⚠️ 16.4+, installed app only [2][25] | ✅ [2] | ✅ [2] | ✅ (44+) [2] | ✅ Safari 16+, macOS 13+ [2] |
| 4. Background Sync | ✅ [3][26] | ✅ [3][26] | ✅ ᵉ [3] | ❌ [3][26] | ❌ [3][26] | ✅ (49+) [3] | ✅ (79+) [26] | ❌ [3] | ❌ [3] |
| 5. Service worker / offline | ✅ [4] | ✅ [4] | ✅ [4] | ✅ [4] | ✅ (11.1+) [4] | ✅ (40+) [4] | ✅ [4] | ✅ (44+) ᶠ [4] | ✅ (11.1+) [4] |
| 6. `beforeinstallprompt` | ✅ [5] | ✅ (8.0+) [5] | ⚠️ ᵇ [5][12] | ❌ [5] | ❌ [5] | ✅ (61+) [5] | ✅ [5] | ❌ [5] | ❌ [5] |
| 7. `clipboard.readText()` | ⚠️ permission [6] | ⚠️ permission [6] | ⚠️ permission [6] | ⚠️ paste prompt [6][27] | ⚠️ Paste callout [6][28] | ⚠️ permission (66+) [6] | ⚠️ permission [6] | ⚠️ paste prompt (125+) [6][27] | ⚠️ Paste menu (13.1+) [6][28] |
| 8. View Transitions (same-doc) | ✅ [29][30] | ✅ (23+) [30] | ✅ ᵉ [29] | ✅ ᵍ [29][30] | ✅ (18+) [29][30] | ✅ (111+) [29] | ✅ (111+) [29] | ✅ (144+) [29][30] | ✅ (18+) [29] |
| 9. `navigator.vibrate` | ✅ user gesture [31] | ✅ [31][32] | ✅ ᵉ [31] | ❌ no-op ʰ [31] | ❌ [31][32] | n/a (no motor) | n/a | ❌ removed in 129 [31][33] | ❌ [31] |
| 10. Browser extensions | ❌ [34] | ? | ⚠️ curated list [34] | ✅ open since Dec 2023 [35] | ⚠️ via App Store app ⁱ [38][39] | ✅ MV3 [36] | ✅ MV3 (Chromium) | ✅ MV3 ʲ [36][37] | ✅ via app packaging ⁱ [38][39] |

Footnotes:
- ᵃ Samsung Internet makes a WebAPK on Galaxy devices. On non-Samsung devices it reportedly only adds a plain home-screen shortcut, which would mean no share target there [10]. A 2021 bug where TWAs did not receive shared files was reported as fixed in 14.2.1 [21]. Not re-tested in 2026.
- ᵇ Edge for Android: users reported in 2024–2025 that "install" only creates a badged home-screen shortcut, with no entry in the app drawer [12]. MDN marks Edge Android as following Chrome for the APIs themselves, but without a real installed app the share target and the install prompt probably do nothing. **Unverified.**
- ᶜ Firefox Android adds the site as a home-screen web app, not a WebAPK. The exact current menu wording is unverified because support.mozilla.org would not load for us [13].
- ᵈ MDN lists desktop Chrome 89+ for `share_target` without saying which OS [1]. Edge's docs describe receiving shares through the Windows share dialog [24]. Which desktop OSes actually receive shares is **unverified**, so don't rely on it.
- ᵉ MDN marks Edge Android as mirroring Chrome. We found no separate Edge-specific test.
- ᶠ Firefox before 139 had no service worker in private windows [4].
- ᵍ caniuse lists Firefox for Android only at its current version (161) [30].
- ʰ Firefox Android 79+ returns `true` from `vibrate()` but nothing vibrates [31].
- ⁱ Safari extensions ship inside an app from the App Store (macOS and iOS). Chrome, Edge and Firefox on iOS run no extensions (an inference from how iOS works, not confirmed by a source).
- ʲ Firefox MV3 runs background **scripts** (an event page) and does not support `background.service_worker` [36].

## Per-feature notes

### 1. Installing Scrollback
- **Chrome Android:** ⋮ → **Add to Home screen** → **Install app**, or tap the install prompt [7]. Chrome builds a WebAPK, which shows up in the app drawer and can register a share target [8].
- **Samsung Internet:** menu (☰, bottom right) → **Add page to** → **Home screen**. Installable PWAs also get an install/“+” icon in the address bar [10][11]. Wording comes from third-party guides and the Samsung dev hub.
- **Edge Android:** menu → **Add to phone** → Install / Create shortcut (older report [12], current label unverified). Expect a shortcut, not a real app.
- **Firefox Android:** ⋮ → **Add to Home screen** (some builds say "Add app to Home screen"). Exact wording is unverified [13].
- **Safari iOS/iPadOS:** Share → **Add to Home Screen**. **Changed in iOS 26 (2025):** every site added this way opens as a web app by default. The "Open as Web App" toggle in that dialog turns it off [14]. Since iOS 16.4, **Chrome, Edge and Firefox on iOS** can also offer Add to Home Screen from their Share menu [15]. They all use WebKit. In the EU, Apple's docs on browsers built on other engines say nothing about Home Screen web apps, so that case is **unverified** [40].
- **Chrome desktop:** install icon in the address bar, or ⋮ → **Cast, save, and share** → **Install page as app…** (older Chrome builds label it "Save and share") [7][9].
- **Edge desktop:** **App available** icon in the address bar → **Install** [16]. To manage installed apps: … → More tools → Apps → View apps, or `edge://apps` [16]. The "… → Apps → Install this site as an app" menu path is **unverified** (it isn't in the current doc).
- **Firefox desktop:** **New in 2025.** Firefox 143 (Sept 16 2025) added web apps ("Taskbar Tabs") on **Windows only**. You install with the web-apps button in the address bar, which pins the site to the taskbar [17][18]. This doesn't work for Microsoft Store installs or private windows. As of this check, no shipped macOS/Linux version was found.
- **Safari macOS:** **File → Add to Dock**, or Share → Add to Dock. Needs macOS Sonoma 14+ [19]. Any site opens as a web app whether or not it has a manifest [14].

### 2. Web Share Target (Scrollback in the OS share sheet)
This works only for an **installed** PWA [1][24], which in practice means Chrome Android (WebAPK) and Samsung Internet on Galaxy.
- **iPhone/iPad:** not supported (WebKit bug 194593 is still open) [23]. Use the Apple Shortcut in `docs/ios-shortcut.md`.
- **Firefox Android:** not supported (Mozilla bug 1476515 is open) [22]. Copy the link, open Scrollback, tap **+**, then paste. The Paste button helps here.
- **Edge Android:** treat it as unsupported until tested. Point those users to Chrome.
- **Desktop:** not a focus. Use drag-and-drop or paste.

### 3. Web Push
- Supported on Android and desktop Chromium, on Firefox (desktop 44+, Android 48+), and on Safari macOS 16+ (Ventura) [2].
- **iOS:** supported from 16.4, but **only in a web app saved to the Home Screen**. A tab in Safari can't subscribe [2][25]. The permission request must come from a user tap. Hide the "Enable notifications" button unless the app is running standalone.
- **Declarative Web Push** works on iOS/iPadOS 18.4 and in the macOS 15.5 beta, and needs no service worker [25]. It's optional for us, since Workbox-based push already works.

### 4. Background Sync
`SyncManager` exists only in Chromium browsers (Chrome 49+, Edge 79+, Samsung 5+) [3][26]. Firefox and Safari don't have it, so on iOS, Firefox and Safari macOS queued shares are sent **only when Scrollback is opened, the device comes back online, or the tab becomes visible**. In the UI, say "Will send when you open Scrollback", not "will send in the background".

### 5. Service workers / offline
Supported in every target browser [4]. On iOS the storage of an installed Home Screen app is separate from Safari's, so a user who installs and also uses Safari has two separate queues. This is a known WebKit behaviour but **unverified** here, so re-check it.

### 6. `beforeinstallprompt`
Chromium only (Chrome 61+, Edge, Samsung 8.0+). Firefox and Safari have none [5]. Show the custom Install button only once the event fires. Everywhere else, show text with the menu path from section 1.

### 7. Clipboard read for the Paste button
- **Chromium:** needs the `clipboard-read` permission, and the user sees a permission prompt [6].
- **Firefox 125+:** must run inside a user gesture. A small **Paste** prompt appears unless the clipboard content came from the same origin [6][27].
- **Safari 13.1+:** must run inside a user gesture. iOS shows a **Paste** callout and macOS a context-menu item; tapping anywhere else rejects the call [28].
- Secure context (HTTPS) is required everywhere [6][28], which matters on LAN. Over plain `http://192.168…` the API is undefined. Always keep a fallback text field, and catch `NotAllowedError`.

### 8. View Transitions (same-document)
Supported in Chrome/Edge 111+, Safari 18+ (macOS and iOS), Firefox 144+ (143 had it behind a flag) and Samsung 23+ [29][30]. **Firefox 144 (late 2025)** completed cross-browser support. Still feature-detect `document.startViewTransition`.

### 9. Vibration
Only Chromium on Android does anything (Chrome 60+ requires a user gesture) [31]. Safari has never supported it on any platform, Firefox desktop removed it in 129, and Firefox Android silently no-ops [31][33]. Use haptics as a bonus only and never to carry information. The Firefox Android no-op returns `true`, so feature detection alone won't tell you it failed.

### 10. Browser extensions (optional "Send to Scrollback" button)
- **One MV3 codebase:** set `"background": {"scripts": ["bg.js"], "service_worker": "bg.js"}`. Chrome 121+ uses the service worker and ignores `scripts`. Firefox uses `scripts` as an event page. Safari uses `scripts` by default [36].
- **Firefox** needs `browser_specific_settings.gecko.id` to sign MV3 extensions. New AMO submissions since **3 Nov 2025** must also declare `gecko.data_collection_permissions` [37].
- **Firefox Android** runs the same extension: the open extension ecosystem has existed since Dec 14 2023 [35]. **Edge Android** has offered a small curated list since v134 (Mar 2025), with no sideloading of our own [34]. **Chrome Android** has no extensions [34]. **Samsung Internet** extension support is **unverified**.
- **Safari:** the extension must be wrapped in an app, either with `xcrun safari-web-extension-converter` in Xcode or with Apple's **Safari Web Extension Packager** in App Store Connect. The Packager was announced at WWDC25; it runs on Xcode Cloud, distributes through TestFlight and the App Store, and needs no Mac [14][38]. Forum reports from 2025–2026 describe missing upload sections and failed exports [39]. Either way you need a paid Apple Developer account for distribution (implied by App Store distribution).

## Unverified / to re-check
- Edge Android: whether it now makes a real installed app (WebAPK) and receives shares. No Microsoft statement found [12].
- Samsung Internet on non-Galaxy phones: does it make a WebAPK, and does the share target work there [10]?
- Exact current menu wording in Firefox Android and Samsung Internet (support.mozilla.org would not load for us).
- Which desktop OSes deliver Web Share Target for Chrome/Edge (ChromeOS? Windows? macOS?) [1][24].
- Edge desktop "… → Apps → Install this site as an app" menu path.
- iOS in the EU: what browsers on non-WebKit engines do with Home Screen web apps [40].
- Firefox desktop web apps on macOS/Linux: not shipped as far as we found (Mozilla Connect posts only).
- Chrome Android 2025–2026 install-flow changes: no developer.chrome.com post found. Chrome 143–148 ran a Web Install API origin trial on desktop; Android is listed as future work [41].
- Samsung Internet extensions, and whether iOS PWA storage is separate from Safari's.
- caniuse version numbers for the mobile columns reflect only the current release (e.g. Chrome Android 158, Firefox Android 161).

## Sources
1. MDN BCD `manifests/webapp/share_target.json` — https://github.com/mdn/browser-compat-data/blob/main/manifests/webapp/share_target.json ; MDN page https://developer.mozilla.org/en-US/docs/Web/Progressive_web_apps/Manifest/Reference/share_target
2. MDN BCD `api/PushManager.json` — https://github.com/mdn/browser-compat-data/blob/main/api/PushManager.json
3. MDN BCD `api/SyncManager.json` — https://github.com/mdn/browser-compat-data/blob/main/api/SyncManager.json
4. MDN BCD `api/Navigator.json` (serviceWorker) — https://github.com/mdn/browser-compat-data/blob/main/api/Navigator.json
5. MDN BCD `api/Window.json` (beforeinstallprompt_event) — https://github.com/mdn/browser-compat-data/blob/main/api/Window.json ; https://developer.mozilla.org/en-US/docs/Web/API/Window/beforeinstallprompt_event
6. MDN BCD `api/Clipboard.json` (readText) — https://github.com/mdn/browser-compat-data/blob/main/api/Clipboard.json ; https://developer.mozilla.org/en-US/docs/Web/API/Clipboard/readText
7. Chrome — How Chrome helps users install the apps they value — https://developer.chrome.com/blog/how_chrome_helps_users_install_the_apps_they_value
8. web.dev — WebAPKs on Android — https://web.dev/articles/webapks
9. Google Chrome Help — Use web apps — https://support.google.com/chrome/answer/9658361
10. Samsung Developer Forum — Regarding PWA / non-Samsung devices — https://forum.developer.samsung.com/t/regarding-pwa/35587 , https://forum.developer.samsung.com/t/samsung-internet-browser-and-pwa-on-not-samsung-devices/13623
11. Samsung Internet Dev Hub — Home screen — https://samsunginternet.github.io/docs/homescreen
12. Microsoft Tech Community — Edge Android does not truly install PWA — https://techcommunity.microsoft.com/discussions/edgeinsiderdiscussions/edge-android-does-not-truly-install-pwa/4108248 ; MSPowerUser — https://mspoweruser.com/edge-on-android-will-soon-let-you-install-a-pwa-or-create-shortcuts-for-supported-sites
13. Mozilla Support — Use web apps on Firefox for Android — https://support.mozilla.org/kb/use-web-apps-firefox-android (did not load; steps taken from search snippets)
14. WebKit — News from WWDC25 (Safari 26 beta) — https://webkit.org/blog/16993/news-from-wwdc25-web-technology-coming-this-fall-in-safari-26-beta/
15. WebKit — Web Push for Web Apps on iOS and iPadOS — https://webkit.org/blog/13878/web-push-for-web-apps-on-ios-and-ipados/
16. Microsoft Learn — Use PWAs in Microsoft Edge — https://learn.microsoft.com/en-us/microsoft-edge/progressive-web-apps/ux
17. Firefox 143.0 release notes — https://www.firefox.com/en-US/firefox/143.0/releasenotes/
18. Mozilla Support — Use web apps in Firefox for Windows — https://support.mozilla.org/kb/web-apps-firefox-windows ; tracking bug https://bugzilla.mozilla.org/show_bug.cgi?id=1915736
19. Apple Support — Use Safari web apps on Mac — https://support.apple.com/en-us/104996
20. web.dev — Web Share Target — https://web.dev/web-share-target
21. caniuse — Share targets — https://caniuse.com/wf-app-share-targets ; Samsung forum TWA bug — https://forum.developer.samsung.com/t/bug-share-target-api-doesn-t-receive-files-in-twas/13001
22. Mozilla Bugzilla — Web Share Target meta — https://bugzilla.mozilla.org/show_bug.cgi?id=1476515 , https://bugzilla.mozilla.org/show_bug.cgi?id=1586364
23. WebKit Bugzilla — Add support for Web Share Target API — https://bugs.webkit.org/show_bug.cgi?id=194593
24. Microsoft Learn — Share content with other apps — https://learn.microsoft.com/en-us/microsoft-edge/progressive-web-apps/how-to/share
25. WebKit — Meet Declarative Web Push — https://webkit.org/blog/16535/meet-declarative-web-push/
26. caniuse — Background Sync — https://caniuse.com/background-sync
27. MDN — Firefox 125 for developers — https://developer.mozilla.org/docs/Mozilla/Firefox/Releases/125 ; https://www.mozilla.org/firefox/125.0/releasenotes
28. WebKit — Async Clipboard API — https://webkit.org/blog/10855/async-clipboard-api/
29. MDN BCD `api/Document.json` (startViewTransition) — https://github.com/mdn/browser-compat-data/blob/main/api/Document.json
30. caniuse — View Transitions API (single-document) — https://caniuse.com/view-transitions
31. MDN BCD `api/Navigator.json` (vibrate) — https://github.com/mdn/browser-compat-data/blob/main/api/Navigator.json
32. caniuse — Vibration API — https://caniuse.com/vibration
33. MDN — Firefox 129 for developers — https://developer.mozilla.org/docs/Mozilla/Firefox/Releases/129 ; https://bugzilla.mozilla.org/show_bug.cgi?id=1900037
34. Android Authority — Edge extensions on Android — https://www.androidauthority.com/microsoft-edge-extensions-android-3535402 ; Windows Latest — https://windowslatest.com/2025/03/14/microsoft-edge-beats-google-chrome-gets-extensions-store-web-on-android/
35. Mozilla blog — open extension ecosystem on Firefox for Android — https://blog.mozilla.org/en/mozilla/new-extensions-youll-love-now-available-on-firefox-for-android/
36. MDN — manifest.json `background` — https://developer.mozilla.org/en-US/docs/Mozilla/Add-ons/WebExtensions/manifest.json/background
37. MDN — manifest.json `browser_specific_settings` — https://developer.mozilla.org/en-US/docs/Mozilla/Add-ons/WebExtensions/manifest.json/browser_specific_settings
38. Apple — Packaging and distributing Safari web extensions with App Store Connect — https://developer.apple.com/documentation/safariservices/packaging-and-distributing-safari-web-extensions-with-app-store-connect ; Packaging a web extension for Safari — https://developer.apple.com/documentation/safariservices/packaging-a-web-extension-for-safari
39. Apple Developer Forums — Safari Web Extension Packager issues — https://developer.apple.com/forums/thread/845036 , https://developer.apple.com/forums/thread/853964
40. Apple — Using alternative browser engines in the EU — https://developer.apple.com/support/alternative-browser-engines/
41. blink-dev — Intent to Experiment: Web Install API — https://groups.google.com/a/chromium.org/g/blink-dev/c/KCpVX8F6yh8
