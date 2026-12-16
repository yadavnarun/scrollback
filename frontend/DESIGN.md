# Scrollback design language

**Witty, warm, precise.** Saved ideas are set like a well-edited magazine; the chrome stays quiet. One loud thing per
screen. Every tap answers instantly. This is the style guide for every page: when you build or change a page, follow it
and reuse the kit before you write anything new.

Stack: Tailwind v4 (`src/app.css` tokens) · shadcn/ui on Radix (`src/components/ui/*`, brand-customised) ·
TanStack Query (`src/lib/query.ts`) · lucide-react icons · sonner toasts · vaul drawers.
Kit: `src/components/kit.tsx` (import everything from there).

---

## 1. Tokens

| Role | Token / utility | Use for |
| --- | --- | --- |
| Paper | `bg-background` | the page |
| Raised paper | `bg-card` / `bg-popover` | cards, sheets, the desktop dock |
| Quiet fill | `bg-muted`, `bg-secondary` | chips, inputs, pressed rows, skeletons |
| Ink | `text-foreground` | titles, body |
| Secondary ink | `text-muted-foreground` | summaries, meta |
| Faint ink | `text-subtle-foreground` | separators, counts, placeholders, timestamps (AA: 5.0:1 on paper, 4.6:1 on muted) |
| Hairline | `border-border` | dividers (always 1px) |
| **Signal (coral)** | `bg-primary`, `text-brand-ink` | the ONE primary action, the brand, progress dots/bars. Nothing else (see "One coral" below). |
| **Marker (yellow)** | `bg-marker`, `bg-marker-soft`, `.marker`, `text-marker-ink` | only what the user chose to remember: highlighted key points, Recall stars, `<mark>` in search |
| Topic hues | `tc-<hue>` → `bg-(--tc)`, `bg-(--tc)/16`, `text-(--tc-ink)` | small accents: dots, chips, specimen-tile tabs |
| Danger / success | `text-destructive`, `bg-destructive/10`, `text-success` | errors, "done" |

Hues: `coral tangerine lime mint cyan sky iris orchid rose slate`. **Coral is the brand and is never a topic or source
hue.** Get a topic's hue with `topicHue(name)` (kit) and put `tc-${hue}` on the element; `--tc` is the raw hue (fills,
dots), `--tc-ink` is the hue mixed toward ink (≥4.5:1 on paper and on a 16% tint, both themes). Never use a hue as a page
or card background, and never for large text.

- **Topic hues are allocated, not hashed** (`lib/ux.ts` `allocateHues`). The shell loads `["topics"]` and calls
  `registerTopics()`; each topic gets the least-used of the 9 topic hues (palette order, slate last) and keeps it on this
  device (localStorage). Up to 9 topics never share a hue; beyond that the doubles go to the smallest topics.
  Never hard-code `tc-sky` for a topic (e.g. onboarding mocks): call `topicHue(name)`.
- **Source hues** (`.k-<kind>` → `--kh`): instagram orchid · youtube rose · tiktok plum · x slate · reddit tangerine ·
  hn lime · bluesky azure · web sky · image mint · video iris · note marker · answer cyan. No two sources share one.

### One coral per screen

Coral marks the single thing to do next. Concretely:
- Default `<Button>` = coral. Use it once per screen; everything else is `secondary`, `ghost`, `outline` or `ink`.
- The phone/tablet `<Fab>` turns **ink** by itself while another coral CTA (`.cta-primary`, i.e. any default
  `<Button>`/`buttonVariants()`, or `[data-primary-cta]`) is on screen. The desktop rail's "Save something" is ink.
- Not coral: processing labels (`<StatusLine>` label is muted; the step dots carry the coral), eyebrows ("Try it",
  "Recreate it" → `.eyebrow` default muted), decorative icons (sparkles, ↔ link reasons → `text-subtle-foreground`),
  "suggested" markers (`<Chip tone="suggested">` is a dashed ink outline), warning dots (`bg-t-tangerine`),
  "Waiting its turn" status text (use `text-muted-foreground`).
- Buttons on a tinted panel (e.g. a failed item's destructive panel): `ink`, not coral.

### Contrast (light theme, measured)

`--primary` fill is oklch(0.58 0.195 33) (#d53b1d): white labels 4.5:1. The logo tile keeps its brighter #f04d2d
(it's a fixed brand asset, not a token). `--subtle-foreground` 0.53 (5.0:1), `--success` 0.5 (5.4:1),
`--destructive` 0.54 (5.2:1), `--brand-ink` 5.7:1. Dark theme already passes. Re-check with axe `color-contrast`
after touching tokens.

Never write raw colours (`#fff`, `oklch(...)`) in pages. Dark mode is automatic (tokens flip with the system); do not
add `dark:` variants except for real exceptions (borders on dark surfaces).

### Type

| Style | Classes | Where |
| --- | --- | --- |
| Display | `font-display text-display font-bold` | the one masthead title per top-level page (`<PageHeader>`) |
| Title | `font-display text-title font-semibold` | sub-page titles, sheet headings, item title |
| Heading | `font-display text-heading font-semibold` | card headings, empty-state titles |
| Section label | `<SectionLabel>` (display 16/22 semibold, sentence case) | sections inside a page |
| Row title | `font-display text-[17px] leading-[22px] font-semibold tracking-[-0.014em]` | list rows |
| UI body | `font-sans text-[15px]` (default) | controls, short copy |
| Reading | `font-serif text-reading` | summaries, key points, answers, notes — anything you *read* |
| Meta | `text-meta text-muted-foreground font-medium` | "topic · @handle · 2h ago" (use `<Dots>`) |
| Eyebrow | `.eyebrow` (11px caps, tracked) | dates and tiny context above a display title only |

Funnel Display = headlines and the wordmark (tight negative tracking is built into `text-display/title/heading`).
Funnel Sans = UI. Literata = reading. Hindi text (`lang="hi"`) falls back to Noto Devanagari; for row titles switch to
`font-sans` (ItemRow does `[&:lang(hi)]:font-sans`). Use `tabular` on changing numbers.

### Space, shape, motion

- Page side padding is `--gutter` (20px, 16px under 380px). Full-bleed rows/strips cancel it with `-mx-(--gutter)` and
  re-pad with `px-(--gutter)` (`<List>`, `<ChipRow>` do this).
- Content column: `max-w-(--content-w)` = 720px. The shell sets it; pages never add their own max-width wrapper.
  On desktop (≥1280) the column is centred in the **stage** — the space right of the rail (`--rail-w`, 248px; 0 below
  xl and on bare screens). Fixed UI that must line up with the column uses `inset-x-stage` (left: rail, right: 0) or
  `left-stage-center` / `var(--stage-center)`; never hard-code 248 or 312. A frame wider than the column (the item
  page's two-column hero) is `w-(--wide)` with `ml-[calc((var(--content-w)-2*var(--gutter)-var(--wide))/2)]`.
- Vertical rhythm: sections `mt-9`; label → content `mb-2.5`; inside a block 8–12px.
- Radius: rows/thumbs 10px, inputs & buttons `rounded-xl`, cards `rounded-2xl`, sheets 28px top, chips `rounded-full`.
- Touch targets ≥ 44px (`size-11`, `h-11`). Things that look smaller keep a 44px hit area with an invisible `::after`:
  built into `chipVariants` (36px → 48), `<TagChips>` (32 → 44), `<Button size="sm"|"xs"|"icon-sm"|"icon-xs">`,
  `<Switch>` (28×46 + halo), `<TopicTag>` (24px box for axe's target-size + a larger halo). Inline text links in meta
  lines: `relative -my-[3px] py-[3px] after:absolute after:-inset-y-2 after:content-['']`.
- Motion: `ease-out-quint`, 140–300ms, decelerating, no bounce. Press = `press` utility (scale .97) or `active:scale-[0.97]`
  (built into `<Button>`). Entrances: `animate-rise` (420ms), stagger with `style={{animationDelay}}` ≤ 24ms/item, only on
  cold loads. Everything is disabled under `prefers-reduced-motion` (global rule).
- Safe areas: top bars add `pt-[env(safe-area-inset-top)]`; anything fixed to the bottom adds `env(safe-area-inset-bottom)`.
  Fixed-bottom page UI (e.g. the Ask composer) sits at `bottom: var(--tabbar-h)`; `--tabbar-h` is 64 / 84 (dock) / 0 (desktop rail).
- A page's own sticky bottom action bar (Recall grades, Share View/Done, Welcome Continue) is a `<BottomBar>` (or
  `useBottomBar()` on your element): it reports `--bottom-bar-h` so toasts sit above it. Bare screens assume 76px until
  they adopt it.
- Text wrap: `text-balance` for short headings, `text-pretty` for short paragraphs/cards, plain `wrap` for long reading
  (Markdown answers/digests) — `pretty` + glued citation pills leaves ragged ~30% short lines.

---

## 2. Shell (App.tsx) — already done

- Phone (<768): full-width bottom tab bar (blurred paper, hairline top, active tab = ink + soft pill behind the icon).
- Tablet (768–1279): the same tabs as a floating dock.
- Desktop (≥1280): left rail with the `<Logo>`, tabs, a coral "Save something" button (opens `AddSheet`) and Settings.
  The `.fab` hides at this size.
- Desktop rail button is **ink** (the screen's own CTA gets the coral). The column is centred right of the rail.
- `/login`, `/share`, `/recall`, `/welcome`, `/join/:token` are "bare" (`data-shell="bare"`): no tab bar, no rail.
- Unknown routes render `<NotFoundPage>` (logo, "Nothing lives here", Today/Browse) — never Home.
- Phones: `<html data-kb>` is set while the on-screen keyboard is up (`watchKeyboard()` in `lib/ux.ts`, visualViewport
  heuristic). The tab bar hides **only** then; tablets/desktops keep navigation while a search box is focused.
  Read it with `useKeyboardOpen()`.
- Providers (main.tsx): `PersistQueryClientProvider` (offline cache, §8), `TooltipProvider`, `<Toaster>`,
  `<ConfirmHost>` (for `confirmDialog`/`promptDialog`). The router has the v7 future flags on.

## 3. Page anatomy

```tsx
// top-level tab page
<PageHeader eyebrow={dateOverline()} title="Today">
  <IconButton label="Settings" asChild><Link to="/settings"><Settings /></Link></IconButton>
</PageHeader>

// sub-page (Back = previous in-app screen, or Today on a cold deep link — never another site)
<TopBar back title="Settings">
  <IconButton label="More" onClick={...}><Ellipsis /></IconButton>
</TopBar>

<SectionLabel count={12} more={{ to: "/list?status=failed" }}>Just understood</SectionLabel>
```

- One `<PageHeader>` **or** one `<TopBar>` per page, never both.
- The masthead title is the only display-size text on the screen.
- Login and empty-library states show `<Logo size="lg" />`.

## 4. Lists, not cards

Library content is a **list of rows**, not a grid of cards.

```tsx
<List>{items.map((r) => <ItemRow key={r.id} r={r} onChanged={feed.reload} />)}</List>
<div ref={feed.sentinel} />
{feed.loading && <SkeletonRows n={2} />}
```

- `<ItemRow>`: 60×80 `<Thumb>` · 2-line row title · one line of context (summary / snippet / link reason) · `<Dots>` meta.
  Dividers are hairlines inset past the thumb, drawn by the row itself.
- `<Thumb>` with no picture is a *specimen tile*: the title typeset in Literata on paper tinted by the source hue, with a
  small hue tab on top. Resize with utilities: `<Thumb className="w-[42px] h-14" r={...} />`.
- Rows group under day/section labels, not inside boxes.

**Surfaces.** Use a card (`rounded-2xl bg-card shadow-card border border-border dark:border-transparent`) only for a
self-contained interactive unit (the Today card, a Recall card, a connection). Never nest cards, never put list rows
inside a card, never lay out identical cards in a grid (topics/collections → rows or chips with hue dots).
Horizontal strips (e.g. "Just understood") may use small cards, max ~260px wide.

## 5. Controls

- `<Button>` (shadcn, customised). Variants: `default` (coral — the one primary action), `secondary`, `outline`, `ghost`,
  `ink` (strong non-brand action), `marker` (remember: add to Recall / star), `destructive` (tinted, not solid), `link`.
  Sizes: `default` 44px, `sm` 36, `xs` 28 (inline in rows), `lg` 52 (full-width CTAs: `className="w-full"`), `icon` 44 round.
- `<IconButton label="...">` for every icon-only control (label = aria-label, required).
- `<Input>` / `<Textarea>`: 48px, 16px text (no iOS zoom), coral focus ring.
- `<Chip pressed={on}>` for filters/toggles (muted → ink when pressed); `tone="topic"` + `tc-<hue>` for topic chips;
  `tone="suggested"` (dashed ink outline) for AI suggestions not yet accepted; `tone="ghost"` for "+ New".
  Scroll rows: `<ChipRow>`; give long rows a right-edge fade (`mask-image`) or wrap them on desktop.
- `<Switch>` is 28×46 (touch size); `size="sm"` only inside dense desktop tables.
- `<Kbd>` key caps (`hint` = only on keyboard+pointer devices), `<CopyField label value>`, `<Aside icon>` (quiet tip),
  `<Glyph kind round?>` (source glyph on its hue tile) — all in the kit.
- `<TagChips tags entities>` for concept tags (`#tag`) and entities (outlined).
- `<TopicTag t>`: hue dot + name in `--tc-ink`; links to the topic.
- Segmented controls: shadcn `<ToggleGroup>` or `<Tabs>`, styled like chips (muted track, card thumb).
- `<Fab onClick hidden>` only on Home (it goes ink by itself while a coral CTA is visible).
- `<IconButton>`, `<Input>`, `<Textarea>` forward refs (usable as Radix `asChild` triggers). `<Textarea>` never shows
  a resize grabber (it grows with `field-sizing-content`).

## 6. Sheets, menus, toasts

```tsx
{menu && (
  <Sheet onClose={() => setMenu(false)} label="Item options">
    <SheetOption icon={<Share />} onClick={share}>Share</SheetOption>
    <SheetOption icon={<Trash2 />} danger onClick={remove}>Delete</SheetOption>
  </Sheet>
)}
```

- `<Sheet>` = vaul bottom drawer (drag to dismiss, Esc, tap outside, phone back gesture). Mount to open; it calls
  `onClose` after its exit animation. Add `<SheetHeading>` when it needs a visible title; `label` is the accessible name
  (if the sheet has a visible `<SheetHeading>`, keep `label` identical so it isn't announced twice differently).
- Focus: the sheet takes focus (first focusable) and traps it; Esc closes; focus returns to the trigger.
- History: a sheet adds exactly one entry (so the phone's Back closes it). Closing consumes it; navigating from inside
  the sheet ("Open", "Save") *replaces* it (router patch in main.tsx), so leaving the page never needs two Backs.
  Don't call `history.back()`/`nav(-1)` from inside a sheet to close it — just call `onClose`.
- `desktop="dialog"`: on ≥1280 render as a centred dialog (forms like "Save something"). Otherwise on desktop it stays
  a bottom sheet capped at 720px, centred in the stage. For menus attached to a button on desktop use `<DropdownMenu>`.
- `<CitationSheet c noun?>` (kit): the [n] source preview used by Ask, Digest and topic "What you know".
- Toasts: `import { toast } from "@/components/kit"` → `toast("Saved")`, `toast("Couldn't save", { action: { label: "Retry", onClick } })`.
  They're inverted ink slips above the tab bar, the phone FAB, and any `<BottomBar>` — never on top of a primary button.
  Drop the `<Toast msg onDone>` component + state when you migrate a page; it's only a compatibility wrapper.
- Confirmations: `await confirmDialog({ title, body, confirm: "Delete", danger: true })` and
  `await promptDialog({ title: "Rename topic", value })` (kit; shadcn AlertDialog underneath). Never `window.confirm`/
  `prompt`. Prefer optimistic + "Undo" toast over a confirmation when the action is reversible.

## 7. States

- Loading: shape-matched skeletons (`<SkeletonRows>`, or `<Skeleton className="h-4 w-3/5" />`), never a bare spinner for
  content. `<Spinner>` only for tiny inline waits.
- Empty: `<Empty title="Nothing saved yet" icon={<Inbox />}>one warm sentence + maybe a <Button></Empty>`. Titles are
  short and human ("All clear", "Nothing matches"), never "No data".
- Error: `<ErrorState error={q.error} onRetry={q.refetch} notFound={{ title: "This save was deleted" }} />`. It picks
  the copy: offline / "Can't reach your Mac" / not found (no retry, Today + Browse instead) / server trouble. Never show
  raw transport text ("Failed to fetch") or backend wording ("Reel not found"); `errorText(e)` gives the human line.
- Missing entity (topic/item/creator/conversation id that 404s): `<NotFound title="That topic was merged or removed" />`
  — never an endless skeleton. Check `isNotFound(q.error)` before showing a skeleton for "name unknown".
- Have cached data but the refetch failed? Show the data plus `<OfflineNote error={q.error} />`, not an error screen.
- Processing items: `<StatusLine>` (8 step dots in coral, muted label). `STEPS` / `STEP_LABEL` are exported from the kit.
- Optimistic UI everywhere: update the cache first, roll back + toast on failure.

## 8. Data

```ts
import { useApi } from "@/components/kit";        // or "@/lib/query"
const topics = useApi(["topics"], () => api.topics());
// topics.data, topics.isPending, topics.error?.message, topics.refetch()

const qc = useQueryClient();                      // optimistic update
qc.setQueryData(["reel", id], (r) => r && { ...r, note });
```

- Keys: `["topics"]`, `["reel", id]`, `["related", id]`, `["stats"]`, `["collections"]`, … Same key = shared cache, so
  Browse → Topic → back is instant. Defaults: staleTime 30s, gcTime 24h, retry once (never for 4xx), refetch on focus,
  `networkMode: "offlineFirst"` (a query runs even when the browser claims to be offline, so you get data or a clear error).
- **Offline reading**: the cache is persisted to localStorage (`persistOptions` in `lib/query.ts`, 7 days): today,
  topics/collections/sources/creators/tags/timeline/digests/conversations, the 40 most recent `["reel", id]`/`related`,
  and the 8 most recent `["paged", …]`/`creator` lists. Use `useApi` with these keys and a page works offline for free.
  Sign-in / a 401 clears it. `useAsync` data is never persisted (prefer `useApi`).
- `useAsync(fn, deps)` and `usePaged(query, key)` still exist with their old return shapes (now on TanStack Query).
  `useAsync` is per-component (no sharing, no refetch on focus) — prefer `useApi` in migrated code. `usePaged` is the
  library list hook (infinite query + sentinel + `refreshFirst`).
- Mutations: call `api.*` directly or `useMutation`; never change `lib/*.ts` logic (tests cover it).
- **Library scope** (members & vaults, `lib/scope.ts`): keys whose root is in `SCOPED_ROOTS` (today, paged, stats, topics,
  topic, tags, techniques, sources, creators, timeline, resurface, related, search, digests, ask) are cached per scope —
  `useApi` / `usePaged` append `{ scope }` to the key and run the fetch inside `runInScope`, and `req()` adds `?scope=` to
  the scoped GETs (`SCOPED_PATHS`). Write `useApi(["topics"], …)` as before; to edit such an entry use
  `qc.setQueryData(scopedKey(KEY, scope), …)`; `invalidateQueries({ queryKey: ["topics"] })` still hits every scope. Pin a
  key to one scope by ending it with `{ scope: "all" }` (App's topic-hue list). Per-user data (reel detail, Recall,
  conversations, collections, profile) is not scoped.

## 9. Implementation notes (read before migrating)

- **Cascade layers**: `theme < base < components < utilities`. The legacy layer (`styles.css`, `styles/*.css`) and the
  old token bridge (`--ink`, `--surface-2`, `--signal` …) are gone; only tokens in `app.css` exist. The kit still
  emits a few marker classes (`.opt`, `.iconbtn`, `.dots`, `.topic-tag`, `.thumb`, `.fab`, `.composer`, `.searchbar`,
  `.backdrop`) that app.css or page code hooks into — keep them.
- Specimen tiles (`<Thumb>` with no picture) size their text with container queries: just resize the tile
  (`className="h-16 w-12"`); do not override `.spec` font sizes (11px is the floor). Put badges (citation numbers)
  outside the tile.
- **React 19**: `ref` is a regular prop, so components take it from props (spread `...props` onto the element, or
  destructure `ref` when you need to merge it — see `BottomBar`). Don't add `React.forwardRef`; shadcn components
  pulled with the CLI already follow this pattern. Ref callbacks may return a cleanup function, so write them as
  block bodies (`ref={(el) => { … }}`), never as an expression that returns a value.
- Hooks in the kit: `useBack()` (in-app back with a Today fallback; uses React Router's `history.state.idx`, never
  `history.length`), `useMediaQuery(q)` / `useDesktop()`, `useKeyboardOpen()`, `useBottomBar()`, `useTopicHueVersion()`.
- `cn` lives in `@/lib/utils` and knows the custom text sizes (`text-display` etc.); always import it from there.
- Icons: `import { Search } from "lucide-react"` (stroke 1.75 is the house weight; 2–2.25 for active/emphasis).
  `<Icon name>` remains for data-driven names (`kind`, `platform`) because it includes brand glyphs
  (instagram, youtube, tiktok, x, reddit, hn, bluesky).

## 10. Members & vaults

Kit: `src/components/vaults.tsx` (+ `ShareLink` / `QrCode` in `src/components/ShareLink.tsx`); logic in `lib/vaults.ts`
(API, roles, picker defaults, words) and `lib/scope.ts`. Design: `docs/design/vaults.md`.

- **Nothing changes for one person.** Every vault control renders nothing until the user is in a shared vault
  (`hasShared(me.vaults)`): no switcher, no picker, no "In vaults" row. `useMe()` (["me"]) is the source of truth.
- **Vault identity** = `<VaultDot vault>`: a filled dot in the vault's hue for shared vaults (`vaultHue(id)`: iris, cyan,
  rose, lime, sky, orchid, mint by id, so every member sees the same colour), an ink ring for Personal. Dots are
  **round** (topics are 2px-radius squares) so the two never read as each other. Never coral, marker or tangerine.
- **People** = `<Avatar name id>` (initials on an 18% tint of `personHue(id)`) and `<AvatarStack members max>`
  (decorative; always pair with a text count like "2 people · 4 saves" from `vaultCounts`).
- **Scope switcher**: phone/tablet `<ScopeSwitcher />` — a muted pill (dot · name · ⇅) in the page header of Today,
  Browse and Search; it opens `<ScopeSheet>` (radio rows: Everything · Personal · each shared vault with its avatars;
  "New shared vault" / "Manage vaults"). Desktop: `<RailScope />` in the rail ("Library" radio list) and the pill hides
  (`xl:hidden`). Ask shows the same pill in its chip row ("Answer from: …"), and a static outlined chip once a
  conversation has a scope. The pill is never coral or pressed-ink: it's navigation, not an action.
- `<ScopeNote>` / Ask's context line: one muted meta line with the vault's dot, name and its context in italics.
- **Empty scope**: `<ScopeEmpty onAdd>` ("Nothing in Startup crew yet", the context in italics, one coral "Save
  something here" for editors, "Invite people"/"About this vault", ghost "Show everything").
- **Vault picker**: `<VaultPicker vaults value onChange label="Save to">` — chips, ink when on (with a check), dot when
  off; personal first; the last chip can't be turned off. Default from `defaultVaults()`: the shared vault being viewed
  (if you can add to it), else the last set (`rememberVaults`), else Personal. Used by AddSheet, Share ("Saved to",
  changes it live with `PUT /api/reels/{id}/vaults`), onboarding Try it, the extension popup.
- **Read-only**: when `reel.can_edit === false` (viewer everywhere it lives) hide topic editing, "not useful", Process
  again and Remove; stars, notes, collections and Recall stay (they're yours).
- **Private vs shared words**: "Why I saved this" is always yours — in a shared vault add "Only you can see this" (lock
  icon). The vault-wide note is "Why we saved this — the whole vault sees it".
- **Links**: invite / sign-in links go through `<ShareLink url label note>` (CopyField, OS share sheet, QR toggle).
  Say how long it works ("Works once, in 3 days") with `expiresIn()`.
- Roles read Owner / Editor / Viewer with `ROLE_BLURB` beside them; destructive vault actions (leave, delete, remove
  someone, revoke a token, turn off an account) always go through `confirmDialog` and name the consequence.
- Owner-only UI (instance owner: `me.user.role === "owner"`): Settings › Members, Pipeline & AI, cookie upload,
  re-run all, topic rename/merge/delete, topic tidy suggestions. Members never see these controls.

## 11. Words

One noun for the things people keep: **save / saves** ("2 saves", "Save not found", "Everything you saved").
Not item, reel, post or entry in UI copy (code and API names may still say `reel`). A source-specific noun is fine when
it *is* that thing ("Open on Instagram", "this video"). Counts state their rule when it differs from the obvious one
("2 saves · 1 still processing"). The note on a save is "Why I saved this" everywhere (Share and the item page).
The library is "your library"; Claude-written answers are "answers"; Recall units are "cards".
Members & vaults: a **vault** is a library kept with other people ("shared vault"); yours alone is **Personal**; all of
them together is **Everything**. People are "people" ("2 people"), not users/members, in vault UI; "Members" is only the
owner's admin screen. A login link for yourself is a "sign-in link"; for someone new it's an "invite link".

## 12. Do / don't

Do
- Let content carry the page: titles in Funnel Display, reading text in Literata, chrome in muted sans.
- Keep coral to one element per screen; keep yellow for remembered things only.
- Use topic hues as dots, tiny tabs and tinted chips.
- Write copy like a sharp, kind friend: short, specific, a little wink ("All caught up", "It'll be understood and filed for you").

Don't (hard bans)
- Side-stripe borders thicker than 1px (`border-l-4` accents on cards, quotes, callouts). Use a tinted fill, a hue dot or a hairline.
- Gradient text, purple-blue gradients, glow.
- Glassmorphism cards (blur is allowed only on the sticky top bar and the phone tab bar).
- Nested cards; rows inside cards; identical card grids.
- Hero metrics / dashboard tiles ("42 saves this week" in a big box).
- Bounce/spring easing, motion > 400ms on interaction, animating layout properties.
- Raw colours, `dark:` overrides for colours, custom fonts outside the three families.
- Icon-only buttons without a `label`, touch targets under 44px, text under 11px.
