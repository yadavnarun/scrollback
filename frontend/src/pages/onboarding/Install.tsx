import { useState } from "react";
import { Check, ChevronDown, Download, Info, Keyboard, KeyRound, Lock, MonitorSmartphone } from "lucide-react";
import { Button } from "@/components/ui/button";
import { Aside, Chip, CopyField, errorText, Kbd, toast, useApi } from "@/components/kit";
import { membersApi } from "@/lib/vaults";
import { api } from "@/lib/api";
import { currentDeployment, httpsDocsUrl, insecureContext } from "@/lib/deployment";
import { BROWSER_NAME, isStandalone, promptInstall, useInstallPrompt, type Platform, type PlatformKey } from "@/lib/platform";
import { cn } from "@/lib/utils";
import { AndroidMenuArt, AndroidShareArt, DesktopInstallArt, ExtensionArt, IosAddArt, IosShareArt, MENU_ICONS, type MenuSpec } from "./art";
import { Move, StepHead } from "./parts";

const LABEL: Record<PlatformKey, string> = { android: "Android", ios: "iPhone & iPad", "firefox-android": "Firefox Android", desktop: "Computer" };

/** Step 2 — get Scrollback onto this device, tailored to the platform, with a switcher for other devices. */
export function Install({ platform, detected, onPlatform }: { platform: Platform; detected: Platform; onPlatform: (k: PlatformKey) => void }) {
  const standalone = isStandalone();
  const title = { android: "Put it in your share sheet", ios: "Put it on your Home Screen", "firefox-android": "Put it on your Home screen", desktop: "Save from your browser" }[platform.key];
  const intro = {
    android: "Install Scrollback once and it shows up when you tap Share in Instagram, YouTube or anywhere else.",
    ios: "Add it to your Home Screen so it opens like an app. Then a small Shortcut puts it in the share sheet.",
    "firefox-android": "Firefox can install Scrollback, but can't put it in the share sheet yet. Here's the honest setup.",
    desktop: "A browser button saves the page you're on. Installing the app is optional.",
  }[platform.key];

  return (
    <div>
      <StepHead eyebrow={platform.key === detected.key ? `This device · ${BROWSER_NAME[detected.browser]}` : `Setting up · ${LABEL[platform.key]}`} title={title}>{intro}</StepHead>
      {insecureContext() && <HttpsNote />}

      <div className="mb-7">
        <div className="mb-2 text-meta font-medium text-muted-foreground">Setting up a different device?</div>
        {/* four short chips: wrap rather than scroll, so none is cut off at the edge */}
        <div className="flex flex-wrap gap-2">
          {(Object.keys(LABEL) as PlatformKey[]).map((k) => (
            <Chip key={k} size="sm" pressed={platform.key === k} onClick={() => onPlatform(k)}>{LABEL[k]}</Chip>
          ))}
        </div>
      </div>

      {platform.key === "android" && <AndroidSetup platform={platform} standalone={standalone} />}
      {platform.key === "ios" && <IosSetup platform={platform} standalone={standalone} />}
      {platform.key === "firefox-android" && <FirefoxAndroidSetup standalone={standalone} />}
      {platform.key === "desktop" && <DesktopSetup platform={platform} standalone={standalone} />}
    </div>
  );
}

/* ------------------------------------------------------------------------------------------------ pieces */

/** On plain HTTP (http://192.168.x.x) browsers won't install the app, list it in Share or send notifications. Say so
 *  first, with the setup page for how this server runs, rather than steps that can't work. */
function HttpsNote() {
  const settings = useApi(["settings"], () => api.settings());
  const d = settings.data?.deployment ?? currentDeployment();
  const host = typeof location !== "undefined" ? location.host : "this address";
  return (
    <Aside icon={<Lock />} className="mb-7">
      <p role="status"><b>Phone sharing and installing need HTTPS.</b> This page is on <b>http://{host}</b>, so phones won't install
        Scrollback, show it in Share or send notifications. Saving from this browser still works.</p>
      <p className="mt-2"><a href={httpsDocsUrl(d)} target="_blank" rel="noreferrer"
        className="font-semibold text-foreground underline decoration-border underline-offset-2">
        {d === "native" ? "Set up HTTPS with a free Cloudflare Tunnel" : "Set up HTTPS (Cloudflare Tunnel or Caddy)"}</a>, then open the https:// address on your phone.</p>
    </Aside>
  );
}

function InstalledNote() {
  return (
    <p className="flex items-center gap-2 font-semibold text-foreground">
      <span className="grid size-6 place-items-center rounded-full bg-success/15 text-success"><Check className="size-3.5" strokeWidth={3} /></span>
      Installed. You're in the app right now.
    </p>
  );
}

/** One-tap install when the browser handed us its prompt; otherwise nothing (the menu steps cover it). */
function InstallButton({ className }: { className?: string }) {
  const { available, installed } = useInstallPrompt();
  if (installed) return <div className={className}><InstalledNote /></div>;
  if (!available) return null;
  return (
    <Button size="lg" className={cn("w-full sm:w-auto", className)} onClick={async () => {
      const r = await promptInstall();
      if (r === "dismissed") toast("No problem. The menu steps below work any time.");
    }}>
      <MonitorSmartphone />Install Scrollback
    </Button>
  );
}

function MenuSteps({ spec, path, children }: { spec: MenuSpec; path: React.ReactNode; children?: React.ReactNode }) {
  const { available } = useInstallPrompt();
  return (
    <details className="group mt-4" open={!available}>
      <summary className={cn("flex h-11 cursor-pointer list-none items-center gap-1.5 text-[15px] font-semibold text-foreground [&::-webkit-details-marker]:hidden", !available && "hidden")}>
        Or do it from the menu<ChevronDown className="size-4 transition-transform duration-200 group-open:rotate-180" />
      </summary>
      <p>{path}</p>
      {children}
      <div className="mt-4"><AndroidMenuArt spec={spec} /></div>
    </details>
  );
}

const ANDROID_MENUS: Record<"chrome" | "edge" | "samsung", { spec: MenuSpec; path: React.ReactNode }> = {
  chrome: {
    spec: { where: "top", trigger: "dots", target: "Add to Home screen", items: [{ label: "New tab", icon: MENU_ICONS.plus }, { label: "Downloads", icon: MENU_ICONS.download }, { label: "Add to Home screen", icon: MENU_ICONS.home }, { label: "Settings" }] },
    path: <>Tap <Kbd>⋮</Kbd> at the top right, then <b>Add to Home screen</b> and choose <b>Install</b>. (Some versions call it <b>Install app</b>.)</>,
  },
  edge: {
    spec: { where: "bottom", trigger: "menu", target: "Add to phone", items: [{ label: "Favourites" }, { label: "History" }, { label: "Add to phone", icon: MENU_ICONS.home }, { label: "Settings" }] },
    path: <>Tap <Kbd>☰</Kbd> in the bottom bar, then <b>Add to phone</b> and <b>Install</b>.</>,
  },
  samsung: {
    spec: { where: "bottom", trigger: "menu", target: "Add page to", items: [{ label: "Bookmarks" }, { label: "Add page to", icon: MENU_ICONS.home }, { label: "Downloads" }, { label: "Settings" }] },
    path: <>Tap the install icon in the address bar if you see one. Otherwise tap <Kbd>☰</Kbd>, then <b>Add page to</b> → <b>Home screen</b>.</>,
  },
};

/* ------------------------------------------------------------------------------------------------ Android */

function AndroidSetup({ platform, standalone }: { platform: Platform; standalone: boolean }) {
  const menu = ANDROID_MENUS[platform.browser === "edge" ? "edge" : platform.browser === "samsung" ? "samsung" : "chrome"];
  return (
    <div>
      <Move n={1} title={standalone ? "Installed" : "Install the app"}>
        {standalone ? <InstalledNote /> : <>
          <p>It takes a second and doesn't use the Play Store.</p>
          <InstallButton className="mt-4" />
          <MenuSteps spec={menu.spec} path={menu.path} />
        </>}
      </Move>
      <Move n={2} title={<>Then: Share → Scrollback</>} art={<AndroidShareArt />}>
        <p>In Instagram, YouTube, Reddit, X or your browser, tap <b>Share</b> and pick <b>Scrollback</b>. That's the whole habit.</p>
        <p>The first time, it may be at the end of the app row. Long-press it to pin it to the front.</p>
        {platform.browser === "edge" && <Aside className="mt-4" icon={<Info />}>
          Edge on Android may add a plain shortcut instead of installing the app, and then Scrollback won't show up in Share. If that happens, install it from <b>Chrome</b> or <b>Samsung Internet</b> instead.
        </Aside>}
      </Move>
    </div>
  );
}

/* ------------------------------------------------------------------------------------------------ iOS */

function IosSetup({ platform, standalone }: { platform: Platform; standalone: boolean }) {
  const safari = platform.browser === "safari";
  const origin = typeof location !== "undefined" ? location.origin : "https://your-server";
  return (
    <div>
      <Move n={1} title={standalone ? "On your Home Screen" : "Add to Home Screen"}
        art={standalone ? undefined : <div className="flex flex-wrap gap-3"><IosShareArt browser={safari ? "safari" : "other"} /><IosAddArt /></div>}>
        {standalone ? <InstalledNote /> : safari
          ? <p>Tap <b>Share</b> in Safari's toolbar (on newer iPhones it's inside the <Kbd>⋯</Kbd> button), scroll down, tap <b>Add to Home Screen</b>, then <b>Add</b>.</p>
          : <p>In {BROWSER_NAME[platform.browser]}, tap <b>Share</b> (<Kbd>⎙</Kbd> in the address bar, or inside the <Kbd>⋯</Kbd> menu). In the sheet that opens, <b>scroll down the list of actions</b> to <b>Add to Home Screen</b>, then tap <b>Add</b>. Not in the list? Tap <b>Edit Actions…</b> at the very bottom and add it, or open this page in Safari and do it there.</p>}
      </Move>

      <Move n={2} title="Add the Scrollback Shortcut">
        <p>iPhone doesn't let web apps into the share sheet, so a ready-made Apple Shortcut does it: whatever you share goes straight to your library.</p>
      </Move>
      <ShortcutSteps origin={origin} />
    </div>
  );
}

const STEP = "grid grid-cols-[18px_1fr] gap-2";
const LETTER = "tabular font-display font-semibold text-subtle-foreground";
const STEPS = "-mt-2 mb-2 ml-[42px] space-y-4 text-[15px] leading-6 text-muted-foreground [&_b]:font-semibold [&_b]:text-foreground";

function Lettered({ l, children }: { l: string; children: React.ReactNode }) {
  return <li className={STEP}><span className={LETTER}>{l}</span><div className="min-w-0 space-y-2">{children}</div></li>;
}

/** A "Make a key" button that turns into the new access token (shown once). */
function MakeKey({ name }: { name: string }) {
  const [key, setKey] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  async function makeKey() {
    setBusy(true);
    try { setKey((await membersApi.createToken(name)).token); }
    catch (e) { toast(`Couldn't make a key — ${errorText(e)}`); }
    finally { setBusy(false); }
  }
  return key ? <CopyField label="Key (shown once)" value={key} />
    : <div><Button size="sm" variant="secondary" disabled={busy} onClick={makeKey}><KeyRound />{busy ? "Making…" : "Make a key"}</Button></div>;
}

/** Make a key, get the signed Shortcut (frontend/public/Scrollback.shortcut), paste two answers when it asks. */
function ShortcutSteps({ origin }: { origin: string }) {
  return (
    <ol className={STEPS}>
      <Lettered l="a">
        <span>Make a key for this iPhone. It lets the Shortcut save to your library, and you can revoke it in <b>Settings → Account</b>.</span>
        <MakeKey name="iPhone Shortcut" />
      </Lettered>
      <Lettered l="b">
        <span>Get the Shortcut and tap <b>Add Shortcut</b>.</span>
        <div><Button size="sm" asChild><a href="/Scrollback.shortcut"><Download />Get the Shortcut</a></Button></div>
      </Lettered>
      <Lettered l="c">
        <span>When it asks, paste the address, then the key.</span>
        <CopyField label="Address" value={origin} />
      </Lettered>
      <li className={STEP}><span className={LETTER}>d</span><span>Done. In any app, tap <b>Share → Scrollback</b>. The first time it asks to connect and to show notifications: allow both.</span></li>
      <li className="pt-1"><Aside icon={<Info />}>Rather build it yourself, or save into shared vaults? The steps are in <b>docs/ios-shortcut.md</b>.</Aside></li>
    </ol>
  );
}

/** The browser extension, from the latest GitHub release (the release workflow uploads version-less copies). */
const EXTENSION_ZIP = (b: "chrome" | "firefox") =>
  `https://github.com/yadavnarun/scrollback/releases/latest/download/scrollback-extension-${b}.zip`;

function ExtensionSteps({ which, origin }: { which: "chromium" | "firefox"; origin: string }) {
  const chrome = which === "chromium";
  return (
    <ol className={cn(STEPS, "ml-0 mt-4")}>
      <Lettered l="a">
        <span>{chrome ? <>Download the extension and unzip it. It isn't in the Chrome Web Store yet, so it's loaded by hand.</>
          : <>Download the extension. It isn't on Firefox Add-ons yet, so it's loaded by hand.</>}</span>
        <div><Button size="sm" asChild><a href={EXTENSION_ZIP(chrome ? "chrome" : "firefox")}><Download />Download for {chrome ? "Chrome & Edge" : "Firefox"}</a></Button></div>
      </Lettered>
      <Lettered l="b">
        {chrome
          ? <span>Open <b>chrome://extensions</b> (or <b>edge://extensions</b>), turn on <b>Developer mode</b>, click <b>Load unpacked</b> and pick the unzipped folder.</span>
          : <span>Open <b>about:debugging</b>, click <b>This Firefox</b>, then <b>Load Temporary Add-on</b> and pick the downloaded zip. Firefox removes it when it restarts, so you'll repeat this step after a restart.</span>}
      </Lettered>
      <Lettered l="c">
        <span>Connect it: in its settings (they open when you add it, or from its toolbar button), paste the address and a key, then click <b>Save &amp; connect</b>.</span>
        <CopyField label="Address" value={origin} />
        <MakeKey name={chrome ? "Browser extension" : "Firefox extension"} />
      </Lettered>
    </ol>
  );
}

/* ------------------------------------------------------------------------------------------------ Firefox Android */

function FirefoxAndroidSetup({ standalone }: { standalone: boolean }) {
  return (
    <div>
      <Move n={1} title={standalone ? "On your Home screen" : "Add it to your Home screen"}
        art={standalone ? undefined : <AndroidMenuArt spec={{ where: "top", trigger: "dots", target: "Add app to Home screen", items: [{ label: "New tab", icon: MENU_ICONS.plus }, { label: "Bookmarks" }, { label: "Add app to Home screen", icon: MENU_ICONS.home }, { label: "Settings" }] }} />}>
        {standalone ? <InstalledNote /> : <p>Tap <Kbd>⋮</Kbd>, then <b>Add app to Home screen</b> (or <b>Add to Home screen</b>). It opens full-screen like an app.</p>}
      </Move>
      <Move n={2} title="Saving from other apps">
        <p>Firefox doesn't support share targets, so Scrollback won't appear when you tap Share. Instead: <b>Copy link</b> in the app you're in, open Scrollback, tap <Kbd>+</Kbd> and <b>Paste</b>.</p>
        <Aside className="mt-4" icon={<Info />}>
          Want one-tap sharing? Open this page in <b>Chrome</b>, <b>Edge</b> or <b>Samsung Internet</b> and install it from there. You can keep Firefox for everything else.
        </Aside>
      </Move>
    </div>
  );
}

/* ------------------------------------------------------------------------------------------------ Desktop */

function DesktopSetup({ platform, standalone }: { platform: Platform; standalone: boolean }) {
  const [which, setWhich] = useState<"chromium" | "firefox" | "safari">(
    platform.browser === "firefox" ? "firefox" : platform.browser === "safari" ? "safari" : "chromium");
  const mac = platform.os === "mac";
  const origin = typeof location !== "undefined" ? location.origin : "https://your-server";
  const chromium = platform.browser === "chrome" || platform.browser === "edge" || platform.browser === "opera";
  return (
    <div>
      <Move n={1} title="Add the browser button" art={<ExtensionArt />}>
        <p>Click it on any reel, video, thread or article and it's saved. No copying links.</p>
        <div className="mt-3 flex flex-wrap gap-2">
          {([["chromium", "Chrome & Edge"], ["firefox", "Firefox"], ["safari", "Safari"]] as const).map(([k, l]) => (
            <Chip key={k} size="sm" pressed={which === k} onClick={() => setWhich(k)}>{l}</Chip>
          ))}
        </div>
        <div className="mt-3">
          {which !== "safari" && <ExtensionSteps which={which} origin={origin} />}
          {which === "safari" && <p>Safari only runs extensions wrapped in a Mac app built with Xcode, so there's no Safari button yet. Use <b>File → Add to Dock</b> below and paste links instead.</p>}
        </div>
      </Move>

      <Move n={2} title={standalone ? "Installed" : "Install the app (optional)"} art={!standalone && chromium ? <DesktopInstallArt /> : undefined}>
        {standalone ? <InstalledNote /> : chromium ? <>
          <p>It gets its own window and Dock / taskbar icon.</p>
          <InstallButton className="mt-4" />
          <p className="mt-3">Or click the install icon at the right of the address bar. In Edge: <b>…</b> → <b>Apps</b> → <b>Install this site as an app</b>.</p>
        </> : platform.browser === "safari" && mac
          ? <p>In Safari choose <b>File → Add to Dock</b>. Scrollback opens in its own window.</p>
          : platform.browser === "firefox" && platform.os === "windows"
            ? <p>Firefox 143+ on Windows can pin it to the taskbar as a web app: look for the pin icon in the address bar. Or install it from Chrome or Edge.</p>
            : <p>{BROWSER_NAME[platform.browser]} keeps Scrollback in a tab, which works fine. For an app window, open this page in Chrome or Edge and install it there.</p>}
      </Move>

      <Move n={3} title="A shortcut worth knowing">
        <p className="leading-7"><Keyboard className="mr-1.5 inline size-4 align-[-3px]" />Copy a link, click <b>Save something</b> (or <b>+</b>), then <Kbd>{mac ? "⌘" : "Ctrl"}</Kbd><Kbd>V</Kbd> and <Kbd>↵</Kbd>.</p>
      </Move>
    </div>
  );
}
