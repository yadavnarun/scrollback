import { lazy, Suspense, useEffect, useState } from "react";
import { NavLink, Route, Routes, useLocation } from "react-router-dom";
import { House, LayoutGrid, MessageCircle, Plus, Search as SearchIcon, Settings as SettingsIcon, type LucideIcon } from "lucide-react";
import { useQueryClient } from "@tanstack/react-query";
import { AddSheet } from "./components/AddSheet";
import { NotFoundPage, useTopicHueVersion } from "./components/kit";
import { Logo } from "./components/Logo";
import { api, type Topic } from "./lib/api";
import { clearPersisted, useApi } from "./lib/query";
import { cn } from "./lib/utils";
import { registerTopics, smooth, watchKeyboard } from "./lib/ux";
import { getScope, reconcileScope, setScope } from "./lib/scope";
import { RailScope, useMe } from "./components/vaults";
import Ask from "./pages/Ask";
import Browse from "./pages/Browse";
import Home from "./pages/Home";
import ItemList from "./pages/ItemList";
import ReelPage from "./pages/Reel";
import Search from "./pages/Search";
import { OutboxProvider } from "./state/outbox";
import { FirstRunGate } from "./pages/onboarding/FirstRunGate";
import { pendingGrades, replayPendingGrades } from "./lib/recall";

const Creator = lazy(() => import("./pages/Creator"));
const NodePage = lazy(() => import("./pages/Node"));
const GraphPage = lazy(() => import("./pages/Graph"));
const ThemePage = lazy(() => import("./pages/Theme"));
const Digest = lazy(() => import("./pages/Digest"));
const Login = lazy(() => import("./pages/Login"));
const Recall = lazy(() => import("./pages/Recall"));
const Settings = lazy(() => import("./pages/Settings"));
const PipelineSettings = lazy(() => import("./pages/settings/Pipeline"));
const Share = lazy(() => import("./pages/Share"));
const Welcome = lazy(() => import("./pages/onboarding/Welcome"));
const Join = lazy(() => import("./pages/Join"));
const VaultPage = lazy(() => import("./pages/Vault"));
const VaultsSettings = lazy(() => import("./pages/settings/Vaults"));
const AccountSettings = lazy(() => import("./pages/settings/Account"));
const MembersSettings = lazy(() => import("./pages/settings/Members"));
const ImportPage = lazy(() => import("./pages/Import"));

const HUE_TOPICS = ["topics", { scope: "all" }];

const TABS: { to: string; label: string; icon: LucideIcon }[] = [
  { to: "/", label: "Home", icon: House },
  { to: "/browse", label: "Browse", icon: LayoutGrid },
  { to: "/search", label: "Search", icon: SearchIcon },
  { to: "/ask", label: "Ask", icon: MessageCircle },
];

/**
 * App shell.
 * - phone (<768): full-width bottom tab bar
 * - tablet (768–1279): the same tabs as a floating dock
 * - desktop (≥1280): a left rail (`--rail-w`) with the wordmark, tabs and a Save button; the content column is
 *   centred in the space right of the rail (the "stage")
 * Content is always one 720px column (`--content-w`) with `--gutter` side padding.
 */
export default function App() {
  const { pathname } = useLocation();
  const bare = /^\/(login|share|recall|welcome|join)(\/|$)/.test(pathname);
  const publicPage = pathname.startsWith("/login") || pathname.startsWith("/join");
  const [adding, setAdding] = useState(false);
  const qc = useQueryClient();

  // Topic hues are allocated across the whole topic list, so load it once on tab screens and re-render on change.
  useTopicHueVersion();
  // Load topics on every screen (incl. bare ones like Share/Recall) so hues match everywhere; login is the only exception.
  // Always the whole library ("all"), whatever the scope, so a topic keeps its hue when you switch vaults.
  useApi<Topic[]>(HUE_TOPICS, () => api.topics(), { enabled: !publicPage });
  useEffect(() => {
    const feed = () => { const t = qc.getQueryData<Topic[]>(HUE_TOPICS); if (t?.length) registerTopics(t); };
    feed();
    return qc.getQueryCache().subscribe((e) => { if (e.query.queryHash === JSON.stringify(HUE_TOPICS)) feed(); });
  }, [qc]);

  // Who's signed in and their vaults. A stored scope for a vault they've left (or a one-vault install) → "all".
  const me = useMe(!publicPage);
  const vaults = me.data?.vaults;
  useEffect(() => { if (vaults) { const s = reconcileScope(getScope(), vaults); if (s !== getScope()) setScope(s); } }, [vaults]);

  // Recall answers a previous visit couldn't confirm (the page closed mid-send): send them now, once signed in.
  const userId = me.data?.user.id;
  useEffect(() => {
    if (userId == null) return;
    pendingGrades.forUser(userId);
    // Only Today's counts can change; an open Recall session keeps its deck (refetching it mid-session would skip cards).
    replayPendingGrades().then((n) => { if (n) qc.invalidateQueries({ queryKey: ["today"] }); }).catch(() => {});
  }, [userId, qc]);

  // Phones: <html data-kb> while the on-screen keyboard is up (the tab bar steps aside only then).
  useEffect(() => watchKeyboard(), []);

  // Signing in (again): forget the offline copy of the previous session.
  useEffect(() => { if (pathname === "/login") { clearPersisted(); qc.removeQueries(); } }, [pathname, qc]);

  const tabClick = (to: string) => (e: React.MouseEvent) => {
    if (pathname === to) { e.preventDefault(); window.scrollTo({ top: 0, behavior: smooth() }); }
  };
  return (
    <OutboxProvider>
      <main data-shell={bare ? "bare" : "tabs"}
        className={cn("app mx-auto min-h-dvh w-full max-w-(--content-w) px-(--gutter) xl:ml-[calc(var(--rail-w)+max(0px,(100%-var(--rail-w)-var(--content-w))/2))]",
          bare ? "pb-8" : "pb-[calc(var(--tabbar-h)+96px+env(safe-area-inset-bottom))] xl:pb-24")}>
        <FirstRunGate />
        <Suspense fallback={null}>
        <Routes>
          <Route path="/" element={<Home />} />
          <Route path="/login" element={<Login />} />
          <Route path="/share" element={<Share />} />
          <Route path="/recall" element={<Recall />} />
          <Route path="/browse" element={<Browse />} />
          <Route path="/digest" element={<Digest />} />
          <Route path="/creators/:id" element={<Creator />} />
          <Route path="/nodes/:id" element={<NodePage />} />
          <Route path="/graph" element={<GraphPage />} />
          <Route path="/themes/:id" element={<ThemePage />} />
          <Route path="/list" element={<ItemList />} />
          <Route path="/topics/:id" element={<ItemList />} />
          <Route path="/reels/:id" element={<ReelPage />} />
          <Route path="/search" element={<Search />} />
          <Route path="/ask" element={<Ask />} />
          <Route path="/ask/:cid" element={<Ask />} />
          <Route path="/settings" element={<Settings />} />
          <Route path="/settings/pipeline" element={<PipelineSettings />} />
          <Route path="/welcome" element={<Welcome />} />
          <Route path="/join/:token" element={<Join />} />
          <Route path="/vaults/:id" element={<VaultPage />} />
          <Route path="/settings/vaults" element={<VaultsSettings />} />
          <Route path="/settings/account" element={<AccountSettings />} />
          <Route path="/settings/members" element={<MembersSettings />} />
          <Route path="/import" element={<ImportPage />} />
          <Route path="*" element={<NotFoundPage />} />
        </Routes>
        </Suspense>
      </main>

      {!bare && <>
        {/* phone + tablet: tab bar / dock */}
        <div data-slot="tabbar"
          className={cn("fixed inset-x-0 bottom-0 z-30 xl:hidden",
            "border-t border-border bg-background/90 pb-[env(safe-area-inset-bottom)] backdrop-blur-xl backdrop-saturate-150",
            "md:inset-x-auto md:bottom-[calc(16px+env(safe-area-inset-bottom))] md:left-1/2 md:-translate-x-1/2 md:rounded-[22px] md:border md:bg-popover md:p-1.5 md:shadow-float md:backdrop-blur-none")}>
          <nav aria-label="Main" className="mx-auto grid h-16 max-w-(--content-w) grid-cols-4 md:flex md:h-auto md:gap-1">
            {TABS.map((t) => (
              <NavLink key={t.to} to={t.to} end={t.to === "/"} viewTransition onClick={tabClick(t.to)}
                className={({ isActive }) => cn(
                  "group/tab relative isolate flex flex-col items-center justify-center gap-[3px] text-[11px] font-semibold tracking-[0.01em] transition-colors duration-200",
                  "md:h-11 md:flex-row md:gap-2 md:rounded-2xl md:px-4 md:text-sm md:tracking-normal",
                  isActive ? "text-foreground" : "text-muted-foreground hover:text-foreground")}>
                {({ isActive }) => <>
                  <span aria-hidden className={cn("absolute top-[7px] -z-10 h-[30px] w-14 rounded-[11px] bg-secondary transition-[opacity,transform] duration-300 ease-out-quint",
                    "md:inset-0 md:h-auto md:w-auto md:rounded-2xl",
                    isActive ? "scale-100 opacity-100" : "scale-75 opacity-0")} />
                  <t.icon className="size-6 transition-transform duration-150 ease-out-quint group-active/tab:scale-90 md:size-5" strokeWidth={isActive ? 2.1 : 1.75} />
                  {t.label}
                </>}
              </NavLink>
            ))}
          </nav>
        </div>

        {/* desktop: left rail */}
        <aside className="fixed inset-y-0 left-0 z-30 hidden w-(--rail-w) flex-col px-5 py-7 xl:flex">
          <NavLink to="/" onClick={tabClick("/")} className="mb-8 ml-2 w-fit rounded-lg press" aria-label="Scrollback home"><Logo /></NavLink>
          <nav aria-label="Main" className="flex flex-col gap-0.5">
            {TABS.map((t) => (
              <NavLink key={t.to} to={t.to} end={t.to === "/"} viewTransition onClick={tabClick(t.to)}
                className={({ isActive }) => cn("flex h-11 items-center gap-3 rounded-xl px-3 text-[15px] font-semibold press",
                  isActive ? "bg-secondary text-foreground" : "text-muted-foreground hover:bg-muted/60 hover:text-foreground")}>
                {({ isActive }) => <><t.icon className="size-5" strokeWidth={isActive ? 2.1 : 1.75} />{t.label}</>}
              </NavLink>
            ))}
          </nav>
          {/* ink, not coral: the rail is on every screen, and each screen's own primary action gets the coral */}
          <button type="button" onClick={() => setAdding(true)}
            className="mt-6 flex h-11 items-center justify-center gap-2 rounded-xl bg-foreground px-4 text-[15px] font-semibold text-background press hover:bg-foreground/88">
            <Plus className="size-[18px]" strokeWidth={2.25} />Save something
          </button>
          <RailScope />
          <span className="flex-1" />
          <NavLink to="/settings" className={({ isActive }) => cn("flex h-11 items-center gap-3 rounded-xl px-3 text-[15px] font-semibold press",
            isActive ? "bg-secondary text-foreground" : "text-muted-foreground hover:bg-muted/60 hover:text-foreground")}>
            <SettingsIcon className="size-5" strokeWidth={1.75} />Settings
          </NavLink>
        </aside>
        {adding && <AddSheet onClose={() => setAdding(false)} />}
      </>}
    </OutboxProvider>
  );
}
