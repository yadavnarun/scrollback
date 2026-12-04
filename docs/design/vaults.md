# Design: members and shared vaults

Status: accepted (2026-12-04), backend built (2026-12-05) · Owner: maintainers

## Goal

A few people (a family, a founding team, a study group) share one Scrollback server. Each person keeps a private
library, and groups keep **shared vaults**. A save can go to several vaults at once, and Ask/Search/topic summaries can be
scoped to a vault so it works as a **shared context**.

Non-goals (for now): federation between separate servers, public vaults, fine-grained per-item ACLs, SSO.

## Model (as built, migration 0021)

```
users ──< vault_members >── vaults ──< vault_items >── reels (the processed content, shared)
  │                            │
  ├─< sessions / api_tokens    └── context (short text that steers summaries + answers)
  └─< per-user state: user_notes, review_cards, practices, events, profile, conversations, collections,
      push_subscriptions
```

- **users**: `id, name, email (optional, unique), role: owner|member, created_at, disabled_at`. Migration 0021 creates
  the instance owner (`Owner`); every later user is a member.
- **sessions** (signed-in devices) and **api_tokens** (personal access tokens): only the SHA-256 of the random token
  (32 bytes) is stored; both have `last_used_at` (refreshed at most every 5 minutes) and `revoked_at`.
- **invites**: single-use, expiring links. `kind=member` (a new person; optionally joining `vault_id` with `role`) or
  `kind=device` ("sign in another device" for `user_id`). Token stored hashed.
- **vaults**: `id, name, kind: personal|shared, context, created_by, created_at`. Exactly one personal vault per user
  (unique partial index `ux_vaults_personal`; made lazily by `app.vaults.personal_vault` if ever missing).
  **vault_members**: `vault_id, user_id, role: owner|editor|viewer`.
- **vault_items**: `vault_id, reel_id, added_by, note (vault-wide "why we saved this"), added_at`. A reel is processed
  **once** whichever vaults hold it; dedupe by `source_key` stays global.
- **Per-user state**: `user_notes` (replaces `reels.note`), `review_cards.user_id` (unique per insight and user),
  `practices.user_id`, `events.user_id`, `profile` keyed by `user_id`, `conversations.user_id` (+ `scope` they were
  asked in), `collections.user_id` (names unique per user), `push_subscriptions.user_id`.
- **Shared content**: summary, key points (incl. the "not useful" flag), topics, tags, craft, connections, shared
  chunks/embeddings. Note chunks are private: `chunks.user_id` (a user's note) or `chunks.vault_id` (a vault note).
- **Per vault**: `topic_syntheses (topic_id, vault_id, markdown, citations, item_count, built_at)` replaces the
  `topics.synthesis*` columns; `digests.vault_id` (unique per vault and week). A save counts in the digest week it was
  added to that vault.
- `creators.followed_by_id`: a followed creator's new posts go to that user's personal vault (else the owner's).

### Visibility (app/vaults.py)

A user can see a reel iff it is in at least one vault they are a member of. One module owns this:
`resolve_scope(session, user, "all" | "personal" | "vault:<id>")` → `Scope`; `visible(scope)` (SQLAlchemy),
`visible_sql()` + `visible_params()` (text SQL), `get_visible_reel()` (404 when missing *or* invisible, so ids can't
be probed), `writable_reel()` (403 for a viewer), `require_role()`. Search/Ask use `Filters.for_scope(scope)`, which
also hides other people's note chunks. Every router uses these; `tests/test_vaults.py` has an IDOR test per router
(reels, media, search, ask/conversations, today, browse/creators/stats, topics, digests, review, practice,
learning/events/profile, collections, export, vaults, owner-only routes). Citations stored in AI writing (digests,
syntheses, Ask history, creator analyses) are filtered to what the reader can see (`live_citations(..., scope)`);
a creator analysis is shown only when the reader can see every save it cites.

The instance owner has no read access to members' private vaults: their extra powers are users, invites, the AI /
pipeline config, topic renames/merges, reprocess-all and backups.

## Auth (app/auth.py, app/api/members.py)

- `current_user` is the dependency every router uses (`require_auth` is an alias). It accepts:
  1. `Authorization: Bearer <APP_TOKEN>` → the instance owner (back-compat for existing extensions/Shortcuts);
  2. `Authorization: Bearer <personal access token>` (`sbp_…`) → its user;
  3. the `rm_session` cookie: signed `{"s": <session token>}` → that device session. A cookie from before members
     (signed `"owner"`) still works and is transparently replaced by a server-side session on first use.
- `POST /api/login {token: APP_TOKEN, device_name?}` signs the owner in on this device (new session, cookie).
- `POST /api/logout` revokes this device's session server-side and clears the cookie.
- Invite links (`/join/<token>` in the app) and device links are redeemed with `POST /api/invites/redeem`, which
  creates the member + their personal vault (+ vault membership) and a device session. Opened by someone already
  signed in, a vault invite just adds them to the vault.
- Rate limiting: failed logins / redemptions / previews per client address, `members.max_failed_logins` (10) per
  10 minutes, in memory; after that 429 with `Retry-After` (even for the right code). Only failures count.
- Disabling a user (admin) revokes all their sessions and tokens; a disabled user can't authenticate.

## Permissions

| Action | owner | editor | viewer |
|---|---|---|---|
| See items, Ask, Search, digests, topic summaries in vault | ✓ | ✓ | ✓ |
| Own note, Recall stars, practices, collections on its items | ✓ | ✓ | ✓ |
| Add / remove items, edit tags/topics, retry, "not useful" flag, vault-wide note | ✓ | ✓ | – |
| Edit vault context, rename | ✓ | ✓ | – |
| Invite / add / remove members, change roles, delete vault | ✓ | – | – |

A vault always keeps at least one owner; anyone can leave a shared vault; a personal vault can't be shared, left or
deleted. Instance owner only: `/api/admin/*`, server invites (no vault), `/api/config`, `/api/topic-suggestions`,
topic rename/merge/delete, `/api/reels/reprocess-all`, cookies upload.

## Scopes ("shared contexts")

`scope=all|personal|vault:<id>` (default `all`) on `GET /api/reels`, `/api/search`, `/api/today`, `/api/topics`,
`/api/topics/{id}`, `/api/tags`, `/api/sources`, `/api/creators`, `/api/techniques`, `/api/timeline`,
`/api/resurface`, `/api/stats`, `/api/reels/{id}/related`, `/api/export.zip`; `POST /api/ask?scope=…` (or
`scope.vault` in the body). `/api/digests` takes `personal` (default) or `vault:<id>`. A vault the user isn't in → 404.

- **Ask in a vault** retrieves only from that vault and adds the vault's context to the system prompt
  (`ask_answer_system.j2`: `vault_name`, `vault_context`; rendered exactly as before when there is no context). The
  conversation remembers its scope.
- **Topic syntheses and digests** are computed per vault and cite only that vault's items; a shared vault's context
  goes into `synthesis_system.j2`. The personal vault's synthesis/digest is what single-user installs had. The worker
  queues each vault's weekly digest (`digest:<week>@<vault>`) and per-vault synthesis refreshes
  (`synthesize_topic:<topic>@<vault>`); jobs queued before 0021 (no `@`) mean the owner's personal vault.
- **Understanding** (chosen over the lazy per-vault "why it matters here", which isn't built): the item is understood
  once, guided by its *first saver's* note, profile, collections and topic corrections (the owner's, for every
  existing save). When the item is in shared vaults with a context at understand time, those contexts are passed as
  background (`understand.j2`: `vault_contexts`, with an instruction to keep the title and summary neutral). Adding an
  already-processed save to another vault does not reprocess it, so a vault's context only shapes items first
  processed into it (or reprocessed later).

## Per-user state

- **Recall** is personal: each user's own `review_cards` and schedule. Core points go into the Recall of everyone
  who *saved* the item (the pipeline seeds the savers; adding an existing save seeds the new saver at once). Members
  who only see an item through a shared vault star what they want. Reprocessing carries every member's cards and
  practices over to the re-worded points.
- **Notes** (`user_notes`) are private and searchable only by their writer; the vault-wide note is visible and
  searchable by the vault's members. Ask sources include the asker's note and the vault notes of their vaults.
- **Profile, events, collections, conversations, push subscriptions** are per user. Profiles rebuild per user
  (`build_profile@<user>` jobs); each user's evidence is only what they can see and do. Notifications ("filed",
  "couldn't process") go to the item's savers; the Recall reminder is per user.

## Sharing flow

- `POST /api/reels {text, note?, vaults?: [id | name]}` and `POST /api/reels/upload` (form field `vaults`, repeated or
  comma-separated) default to the personal vault (`"personal"` also works as a name). A vault the sharer only views →
  403; an unknown one → 422.
- Dedupe is global: sharing something already on the server adds it to the requested vaults at once
  (`status` is its current status, e.g. `ready`). `duplicate` is `true` only if the sharer could already see it.
- `PUT /api/reels/{id}/vaults {vault_ids}` sets exactly which of the user's *editable* vaults hold the item;
  `DELETE /api/reels/{id}[?vault_id=]` removes it from that vault or from every vault the user can edit. An item in
  no vault is deleted with its files; syntheses/digests of the vaults it left are rewritten or cleared.
- Extension / iOS Shortcut: use a personal access token (`Authorization: Bearer sbp_…`) and pass `vaults`.

## API reference

All JSON. Errors: `{"detail": "…"}` with 401 (not signed in), 403 (role too low), 404 (missing or not visible),
422 (bad input), 429 (rate limited).

### Me, devices, tokens

| Endpoint | Request | Response |
|---|---|---|
| `GET /api/me` | — | `{ok, user: User, vaults: [VaultSummary], personal_vault_id, auth: "session"\|"token"\|"app_token", session_id}` |
| `PATCH /api/me` | `{name}` | `User` |
| `GET /api/me/sessions` | — | `[{id, label, created_at, last_used_at, current}]` |
| `DELETE /api/me/sessions/{id}` | — | 204 |
| `GET /api/me/tokens` | — | `[{id, name, prefix, created_at, last_used_at}]` |
| `POST /api/me/tokens` | `{name}` | 201 `{id, name, prefix, created_at, last_used_at, token}` (token shown once) |
| `DELETE /api/me/tokens/{id}` | — | 204 |
| `POST /api/me/device-link` | — | 201 `Invite` + `{token, path: "/join/<token>"}` (kind `device`, 15 min) |
| `POST /api/login` | `{token, device_name?}` | `{ok, user: {id, name, role}}` + cookie |
| `POST /api/logout` | — | `{ok}` |

`User = {id, name, email, role: "owner"|"member", created_at, disabled}`;
`VaultSummary = {id, name, kind, context, role, created_by, created_at, item_count, member_count}`.

### Invites (links)

| Endpoint | Request | Response |
|---|---|---|
| `POST /api/invites` | `{vault_id?, role?: owner\|editor\|viewer (editor), name?, expires_hours?}` | 201 `Invite` + `{token, path}` |
| `GET /api/invites` | — | `[Invite]` (mine; the instance owner sees all member invites) |
| `DELETE /api/invites/{id}` | — | 204 |
| `GET /api/invites/preview?token=` | no auth | `{kind, inviter, vault_name, role, name, expires_at}` or 404 |
| `POST /api/invites/redeem` | no auth: `{token, name?, device_name?}` | `{ok, user: User, vault_id, joined_existing}` + cookie (unless `joined_existing`) |

`Invite = {id, kind: member|device, vault_id, vault_name, role, name, created_by, created_at, expires_at, used_at,
used_by, status: active|used|expired|revoked}`. A new member needs `name` (from the body or the invite).

### Vaults

| Endpoint | Request | Response |
|---|---|---|
| `GET /api/vaults` | — | `[VaultSummary]` (personal first) |
| `POST /api/vaults` | `{name, context?}` | 201 `VaultDetail` |
| `GET /api/vaults/{id}` | — | `VaultDetail = VaultSummary + {members: [{user_id, name, role, joined_at}]}` |
| `PATCH /api/vaults/{id}` | `{name?, context?}` (editor+) | `VaultDetail` |
| `DELETE /api/vaults/{id}` | owner | 204 |
| `POST /api/vaults/{id}/members` | `{user_id, role}` (owner) | 201 `VaultDetail` |
| `PATCH /api/vaults/{id}/members/{user_id}` | `{role}` (owner) | `VaultDetail` |
| `DELETE /api/vaults/{id}/members/{user_id}` | owner, or yourself | 204 |
| `PATCH /api/vaults/{id}/items/{reel_id}` | `{note}` (editor+) | `{vault_id, reel_id, note}` |
| `PUT /api/reels/{id}/vaults` | `{vault_ids}` | `{deleted, vaults: [VaultRef]}` |
| `GET /api/users` | — | `[{id, name, role}]` (active users, for adding members) |

### Items (changes)

- Share / upload response: `{id, status, duplicate, previous_status, retried, vault_ids, added_to?}`.
- `GET /api/reels/{id}` adds `vaults: [VaultRef]` and `can_edit`; `note`, `insights[].in_recall`,
  `insights[].practicing` and `collections` are the signed-in user's. `VaultRef = {id, name, kind, role, note, added_at}`.
- `PATCH /api/reels/{id}`: `note` (any viewer; private), `tags` / `topic_ids` (editor+).
- `GET /api/topics/{id}` adds `synthesis_vault_id`; `POST /api/topics/{id}/synthesize?vault_id=` → `{queued, vault_id}`.
- `GET /api/digests` items and `GET /api/today`'s `digest` add `vault_id`; `/api/today` adds `scope`.
- `GET /api/conversations` items add `scope`; Ask's `meta` event adds `scope`. `POST /api/messages/{id}/save` takes
  an optional `{vaults}`.

### Admin (instance owner)

| Endpoint | Request | Response |
|---|---|---|
| `GET /api/admin/users` | — | `[User + {sessions, tokens, vaults}]` |
| `PATCH /api/admin/users/{id}` | `{name?, disabled?}` | `User` (disabling signs them out everywhere) |
| `DELETE /api/admin/users/{id}/sessions` | — | 204 (revokes sessions and tokens) |

## Configuration

`members.invite_expiry_hours` (72), `members.device_link_minutes` (15), `members.max_failed_logins` (10) in
`scrollback.yaml` (see [configuration.md](../configuration.md)).

## Migration of existing installs

Migration 0021 (idempotent; forward-only — `downgrade()` refuses):
- creates the owner user and their personal vault, and puts every reel into it (`added_at` = the save's time, so
  digest weeks don't move);
- moves notes to `user_notes`, attaches cards, practices, events, the profile, conversations, collections, push
  subscriptions and followed creators to the owner, and digests / topic syntheses to the personal vault;
- updates the `job_queue` view for `@vault` / `@user` job kinds.
Nothing changes for an install until a second member is invited: the owner keeps signing in with `APP_TOKEN`, old
cookies and Bearer tokens keep working, and every list shows exactly what it showed before.

## Security notes

- All IDs in URLs are checked against visibility (404, never "exists but forbidden" for invisible items); media too.
- Tokens are random 32-byte values stored as SHA-256 (no salt needed at that entropy); sessions are revocable;
  invite links are single-use (row-locked on redeem) with expiry.
- Failed logins and invite redemptions are rate limited per address.
- Known limits: dedupe is global, so sharing a link reveals (by being instant) that someone on the server already
  saved it; the rate limiter is per process; topic *names* are global (a member sees only topics that have items
  visible to them).
