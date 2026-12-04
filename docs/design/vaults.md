# Design: members and shared vaults

Status: accepted (2026-12-04) · Owner: maintainers

## Goal

A few people (a family, a founding team, a study group) share one Scrollback server. Each person keeps a private
library, and groups keep **shared vaults**. A save can go to several vaults at once, and Ask/Search/topic summaries can be
scoped to a vault so it works as a **shared context**.

Non-goals (for now): federation between separate servers, public vaults, fine-grained per-item ACLs, SSO.

## Model

```
users ──< vault_members >── vaults ──< vault_items >── reels (the processed content, shared)
  │                            │
  ├─< sessions / api_tokens    └── context (short text that steers summaries + answers)
  └─< per-user state: notes, stars (review_cards), practices, events, profile, conversations
```

- **users**: `id, name, email (optional), role: owner|member, created_at`. The first user is the instance owner.
- **auth**: passwordless.
  - The owner creates **invite links** (single use, expiring). Opening one on a device creates the member and a long-lived
    device session (signed cookie, server-side `sessions` row so it can be revoked).
  - **Personal access tokens** (hashed, named, revocable) for the browser extension and iOS Shortcut.
  - The legacy `APP_TOKEN` keeps working as the owner's login and token (back-compat for existing installs).
  - Members can add another device from Settings ("Sign in another device" → one-time link/QR).
- **vaults**: `id, name, kind: personal|shared, context (text, optional), created_by, created_at`. Every user gets exactly
  one personal vault. **vault_members**: `vault_id, user_id, role: owner|editor|viewer`.
- **vault_items**: `vault_id, reel_id, added_by, note (vault-wide "why we saved this"), added_at`.
  A reel is processed **once** no matter how many vaults hold it (dedupe by `source_key` stays global).
- Visibility rule: a user can see a reel iff it is in at least one vault they are a member of. Every read path filters by
  this (one SQL helper, tested).
- **Per-user state** gets a `user_id`: notes (`reels.note` moves to `user_notes`), review cards / FSRS schedule, practices,
  events (learning signals), profile, conversations, collections (personal organisation). Recall is always personal.
- **Shared content**: summary, key points, topics, tags, craft, connections, chunks/embeddings.
- **Topics**: one global taxonomy; lists and counts are computed over the items visible in the current scope.
- **Topic syntheses / digests**: computed per vault (a synthesis only cites items in that vault).

## Scopes ("shared contexts")

- The app has a **scope switcher** (All my vaults · Personal · each shared vault). Today, Browse, Search and Ask respect
  it; the item page shows which vaults hold the save.
- **Ask in a vault** retrieves only from that vault and includes the vault's `context` in the system prompt.
- **Understanding**: when an item is added to a shared vault with a context, the vault context is passed to the
  understand step as extra background (the base summary stays neutral; vault-specific takeaways go in a short
  per-vault "Why it matters here" field computed lazily).

## Sharing flow

- Share sheet / + sheet / extension: a **vault picker** (multi-select chips), defaulting to the last used set.
  The extension and iOS Shortcut accept `vaults: [...]` (ids or names); default = personal.
- Adding an existing save to another vault is instant (no reprocessing).
- Removing from a vault removes visibility there; the reel is deleted only when it is in no vault.

## Permissions

| Action | owner | editor | viewer |
|---|---|---|---|
| See items, Ask, Search in vault | ✓ | ✓ | ✓ |
| Add / remove items | ✓ | ✓ | – |
| Edit vault context, rename | ✓ | ✓ | – |
| Invite / remove members, delete vault | ✓ | – | – |

Instance owner additionally manages users, invites, AI/pipeline settings and backups.

## Migration of existing installs

- Create the owner user (from `APP_TOKEN`), their personal vault, and put every existing reel into it.
- Move per-user state (notes, cards, practices, events, profile, conversations, collections) to the owner.
- Zero behaviour change until a second member is invited.

## Security notes

- All IDs in URLs are checked against visibility (no IDOR); tests per router.
- Media endpoints check visibility too.
- Tokens are stored hashed (argon2 or sha256+salt); sessions revocable; invite links single-use with expiry.
- Rate-limit invite redemption and login.
