"""members and shared vaults (docs/design/vaults.md)

Schema:
- users, sessions (signed-in devices), api_tokens (personal access tokens), invites (single-use sign-in links);
- vaults (one 'personal' per user, plus 'shared' ones), vault_members (owner/editor/viewer), vault_items (which
  vaults hold a reel; a reel is still processed once, dedupe by source_key stays global);
- per-user state gets a user_id: review_cards, practices, events, profile (one row per user, keyed by user_id),
  conversations (+ the vault scope they were asked in), collections, push_subscriptions; notes move from
  reels.note to user_notes; note chunks carry the user (or vault) they belong to;
- topic syntheses move from topics.synthesis* to topic_syntheses (one per topic and vault); digests get a vault_id;
- creators.followed_by_id: whose personal vault a followed creator's new posts go to;
- the job_queue view shows the vault/user of per-vault and per-user jobs ('digest:2026-11-30@3').

Data (idempotent; a no-op where already done): the instance owner user ('Owner', role owner) and their personal
vault are created if missing; every reel that is in no vault goes into the owner's personal vault (added_at =
the reel's created_at), and every existing per-user row (notes, cards, practices, events, profile, conversations,
collections, push subscriptions, digests, topic syntheses, followed creators) is attached to the owner / their
personal vault. Nothing changes for an install until a second member is invited.

Forward-only: downgrade() refuses (notes, profile ids and the single-row digests/syntheses can't be put back
without losing what other members added). See docs/upgrading.md#rolling-back.

Revision ID: 0021
"""
from alembic import op

revision = "0021"
down_revision = "0020"

# A frozen copy of the job_queue view as of this migration (0017 made the first one).
VIEW = """CREATE OR REPLACE VIEW job_queue AS
SELECT j.id, j.task_name,
       CASE j.task_name
           WHEN 'build_digest' THEN 'digest:' || (j.args->>'week_start') || COALESCE('@' || (j.args->>'vault_id'), '')
           WHEN 'analyse_creator' THEN 'creator_analysis:' || (j.args->>'creator_id')
           WHEN 'synthesize_topic' THEN 'synthesize_topic:' || (j.args->>'topic_id')
                                        || COALESCE('@' || (j.args->>'vault_id'), '')
           WHEN 'build_profile' THEN CASE WHEN (j.args->>'condense')::boolean THEN 'build_profile:condense'
                                          ELSE 'build_profile' END || COALESCE('@' || (j.args->>'user_id'), '')
           ELSE j.task_name
       END AS kind,
       (j.args->>'reel_id')::integer AS reel_id,
       CASE j.status
           WHEN 'todo' THEN 'pending' WHEN 'doing' THEN 'running' WHEN 'aborting' THEN 'running'
           WHEN 'succeeded' THEN 'done' ELSE j.status::text
       END AS status,
       j.attempts,
       j.scheduled_at AS run_after,
       (SELECT min(e.at) FROM procrastinate_events e WHERE e.job_id = j.id) AS created_at
FROM procrastinate_jobs j"""


def _has_column(table: str, column: str) -> str:
    return (f"EXISTS (SELECT 1 FROM information_schema.columns WHERE table_schema = 'public' "
            f"AND table_name = '{table}' AND column_name = '{column}')")


def _constraint(table: str, name: str, definition: str) -> str:
    return f"""DO $$ BEGIN
        IF NOT EXISTS (SELECT 1 FROM pg_constraint WHERE conrelid = '{table}'::regclass AND conname = '{name}') THEN
            ALTER TABLE {table} ADD CONSTRAINT {name} {definition};
        END IF;
    END $$"""


def _owned_by_owner(table: str, column: str = "user_id", value: str = "(SELECT id FROM _owner)",
                    on_delete: str = "CASCADE", ref: str = "users") -> None:
    """Add a NOT NULL `column` referencing `ref`, filled with `value` on existing rows."""
    op.execute(f"ALTER TABLE {table} ADD COLUMN IF NOT EXISTS {column} INTEGER "
               f"REFERENCES {ref}(id) ON DELETE {on_delete}")
    op.execute(f"UPDATE {table} SET {column} = {value} WHERE {column} IS NULL")
    op.execute(f"ALTER TABLE {table} ALTER COLUMN {column} SET NOT NULL")


def upgrade() -> None:
    # ---- new tables ----
    op.execute("""CREATE TABLE IF NOT EXISTS users (
        id SERIAL PRIMARY KEY, name VARCHAR(80) NOT NULL, email VARCHAR(200) UNIQUE,
        role VARCHAR(10) NOT NULL DEFAULT 'member', created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
        disabled_at TIMESTAMPTZ)""")
    op.execute("""CREATE TABLE IF NOT EXISTS sessions (
        id SERIAL PRIMARY KEY, user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
        token_hash VARCHAR(64) NOT NULL UNIQUE, label VARCHAR(200), created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
        last_used_at TIMESTAMPTZ, revoked_at TIMESTAMPTZ)""")
    op.execute("CREATE INDEX IF NOT EXISTS ix_sessions_user_id ON sessions (user_id)")
    op.execute("""CREATE TABLE IF NOT EXISTS api_tokens (
        id SERIAL PRIMARY KEY, user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
        name VARCHAR(80) NOT NULL, token_hash VARCHAR(64) NOT NULL UNIQUE, prefix VARCHAR(16) NOT NULL,
        created_at TIMESTAMPTZ NOT NULL DEFAULT now(), last_used_at TIMESTAMPTZ, revoked_at TIMESTAMPTZ)""")
    op.execute("CREATE INDEX IF NOT EXISTS ix_api_tokens_user_id ON api_tokens (user_id)")
    op.execute("""CREATE TABLE IF NOT EXISTS vaults (
        id SERIAL PRIMARY KEY, name VARCHAR(80) NOT NULL, kind VARCHAR(10) NOT NULL DEFAULT 'shared',
        context TEXT, created_by INTEGER REFERENCES users(id) ON DELETE SET NULL,
        created_at TIMESTAMPTZ NOT NULL DEFAULT now())""")
    op.execute("CREATE UNIQUE INDEX IF NOT EXISTS ux_vaults_personal ON vaults (created_by) WHERE kind = 'personal'")
    op.execute("""CREATE TABLE IF NOT EXISTS vault_members (
        vault_id INTEGER NOT NULL REFERENCES vaults(id) ON DELETE CASCADE,
        user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
        role VARCHAR(10) NOT NULL DEFAULT 'viewer', created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
        PRIMARY KEY (vault_id, user_id))""")
    op.execute("CREATE INDEX IF NOT EXISTS ix_vault_members_user ON vault_members (user_id)")
    op.execute("""CREATE TABLE IF NOT EXISTS vault_items (
        vault_id INTEGER NOT NULL REFERENCES vaults(id) ON DELETE CASCADE,
        reel_id INTEGER NOT NULL REFERENCES reels(id) ON DELETE CASCADE,
        added_by INTEGER REFERENCES users(id) ON DELETE SET NULL, note TEXT,
        added_at TIMESTAMPTZ NOT NULL DEFAULT now(), PRIMARY KEY (vault_id, reel_id))""")
    op.execute("CREATE INDEX IF NOT EXISTS ix_vault_items_reel ON vault_items (reel_id)")
    op.execute("CREATE INDEX IF NOT EXISTS ix_vault_items_added ON vault_items (vault_id, added_at)")
    op.execute("""CREATE TABLE IF NOT EXISTS invites (
        id SERIAL PRIMARY KEY, token_hash VARCHAR(64) NOT NULL UNIQUE, kind VARCHAR(10) NOT NULL DEFAULT 'member',
        created_by INTEGER REFERENCES users(id) ON DELETE SET NULL,
        user_id INTEGER REFERENCES users(id) ON DELETE CASCADE,
        vault_id INTEGER REFERENCES vaults(id) ON DELETE CASCADE, role VARCHAR(10), name VARCHAR(80),
        created_at TIMESTAMPTZ NOT NULL DEFAULT now(), expires_at TIMESTAMPTZ NOT NULL, used_at TIMESTAMPTZ,
        used_by INTEGER REFERENCES users(id) ON DELETE SET NULL, revoked_at TIMESTAMPTZ)""")
    op.execute("""CREATE TABLE IF NOT EXISTS user_notes (
        user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
        reel_id INTEGER NOT NULL REFERENCES reels(id) ON DELETE CASCADE, note TEXT NOT NULL,
        created_at TIMESTAMPTZ NOT NULL DEFAULT now(), updated_at TIMESTAMPTZ NOT NULL DEFAULT now(),
        PRIMARY KEY (user_id, reel_id))""")
    op.execute("CREATE INDEX IF NOT EXISTS ix_user_notes_reel ON user_notes (reel_id)")
    op.execute("""CREATE TABLE IF NOT EXISTS topic_syntheses (
        topic_id INTEGER NOT NULL REFERENCES topics(id) ON DELETE CASCADE,
        vault_id INTEGER NOT NULL REFERENCES vaults(id) ON DELETE CASCADE, markdown TEXT NOT NULL, citations JSONB,
        item_count INTEGER NOT NULL DEFAULT 0, built_at TIMESTAMPTZ, PRIMARY KEY (topic_id, vault_id))""")

    # ---- the instance owner and their personal vault ----
    op.execute("""INSERT INTO users (name, role) SELECT 'Owner', 'owner'
                  WHERE NOT EXISTS (SELECT 1 FROM users WHERE role = 'owner')""")
    op.execute("CREATE TEMP TABLE IF NOT EXISTS _owner ON COMMIT DROP AS "
               "SELECT min(id) AS id FROM users WHERE role = 'owner'")
    op.execute("""INSERT INTO vaults (name, kind, created_by) SELECT 'Personal', 'personal', id FROM _owner
                  WHERE NOT EXISTS (SELECT 1 FROM vaults v WHERE v.kind = 'personal' AND v.created_by = _owner.id)""")
    op.execute("CREATE TEMP TABLE IF NOT EXISTS _personal ON COMMIT DROP AS "
               "SELECT v.id FROM vaults v JOIN _owner o ON v.created_by = o.id WHERE v.kind = 'personal'")
    op.execute("""INSERT INTO vault_members (vault_id, user_id, role)
                  SELECT (SELECT id FROM _personal), id, 'owner' FROM _owner ON CONFLICT DO NOTHING""")
    op.execute("""INSERT INTO vault_items (vault_id, reel_id, added_by, added_at)
                  SELECT (SELECT id FROM _personal), r.id, (SELECT id FROM _owner), r.created_at FROM reels r
                  WHERE NOT EXISTS (SELECT 1 FROM vault_items vi WHERE vi.reel_id = r.id)""")

    # ---- notes: reels.note -> user_notes (the owner's) ----
    op.execute(f"""DO $$ BEGIN
        IF {_has_column('reels', 'note')} THEN
            INSERT INTO user_notes (user_id, reel_id, note, created_at, updated_at)
            SELECT (SELECT id FROM _owner), id, note, created_at, updated_at FROM reels
            WHERE note IS NOT NULL AND btrim(note) <> '' ON CONFLICT DO NOTHING;
            ALTER TABLE reels DROP COLUMN note;
        END IF;
    END $$""")
    op.execute("ALTER TABLE chunks ADD COLUMN IF NOT EXISTS user_id INTEGER REFERENCES users(id) ON DELETE CASCADE")
    op.execute("ALTER TABLE chunks ADD COLUMN IF NOT EXISTS vault_id INTEGER REFERENCES vaults(id) ON DELETE CASCADE")
    op.execute("UPDATE chunks SET user_id = (SELECT id FROM _owner) WHERE kind = 'note' AND user_id IS NULL "
               "AND vault_id IS NULL")

    # ---- per-user state ----
    _owned_by_owner("review_cards")
    op.execute("ALTER TABLE review_cards DROP CONSTRAINT IF EXISTS review_cards_insight_id_key")
    op.execute(_constraint("review_cards", "review_cards_insight_id_user_id_key", "UNIQUE (insight_id, user_id)"))
    op.execute("DROP INDEX IF EXISTS ix_review_cards_due")
    op.execute("CREATE INDEX ix_review_cards_due ON review_cards (user_id, due_at) WHERE NOT suspended")

    _owned_by_owner("practices")
    op.execute("ALTER TABLE practices DROP CONSTRAINT IF EXISTS practices_insight_id_week_start_key")
    op.execute(_constraint("practices", "practices_user_id_insight_id_week_start_key",
                           "UNIQUE (user_id, insight_id, week_start)"))

    _owned_by_owner("events")
    op.execute("CREATE INDEX IF NOT EXISTS ix_events_user_id ON events (user_id)")

    _owned_by_owner("conversations")
    op.execute("CREATE INDEX IF NOT EXISTS ix_conversations_user_id ON conversations (user_id)")
    op.execute("ALTER TABLE conversations ADD COLUMN IF NOT EXISTS scope VARCHAR(40) NOT NULL DEFAULT 'all'")

    _owned_by_owner("collections")
    op.execute("ALTER TABLE collections DROP CONSTRAINT IF EXISTS collections_name_key")
    op.execute(_constraint("collections", "collections_user_id_name_key", "UNIQUE (user_id, name)"))

    _owned_by_owner("push_subscriptions")
    op.execute("CREATE INDEX IF NOT EXISTS ix_push_subscriptions_user_id ON push_subscriptions (user_id)")

    # profile: one row per user, keyed by user_id (was a single row, id = 1)
    op.execute(f"""DO $$ BEGIN
        IF {_has_column('profile', 'id')} THEN
            ALTER TABLE profile ADD COLUMN IF NOT EXISTS user_id INTEGER REFERENCES users(id) ON DELETE CASCADE;
            DELETE FROM profile WHERE id <> (SELECT min(id) FROM profile);
            UPDATE profile SET user_id = (SELECT id FROM _owner) WHERE user_id IS NULL;
            ALTER TABLE profile DROP CONSTRAINT IF EXISTS profile_id_check;
            ALTER TABLE profile DROP CONSTRAINT IF EXISTS profile_pkey;
            ALTER TABLE profile DROP COLUMN id;
            ALTER TABLE profile ALTER COLUMN user_id SET NOT NULL;
            ALTER TABLE profile ADD CONSTRAINT profile_pkey PRIMARY KEY (user_id);
        END IF;
    END $$""")

    # ---- per-vault writing ----
    _owned_by_owner("digests", column="vault_id", value="(SELECT id FROM _personal)", ref="vaults")
    op.execute("ALTER TABLE digests DROP CONSTRAINT IF EXISTS digests_week_start_key")
    op.execute(_constraint("digests", "digests_vault_id_week_start_key", "UNIQUE (vault_id, week_start)"))

    op.execute(f"""DO $$ BEGIN
        IF {_has_column('topics', 'synthesis')} THEN
            INSERT INTO topic_syntheses (topic_id, vault_id, markdown, citations, item_count, built_at)
            SELECT id, (SELECT id FROM _personal), synthesis, synthesis_citations, COALESCE(synthesis_item_count, 0),
                   synthesis_at
            FROM topics WHERE synthesis IS NOT NULL ON CONFLICT DO NOTHING;
        END IF;
    END $$""")
    for col in ("synthesis", "synthesis_citations", "synthesis_item_count", "synthesis_at"):
        op.execute(f"ALTER TABLE topics DROP COLUMN IF EXISTS {col}")

    op.execute("ALTER TABLE creators ADD COLUMN IF NOT EXISTS followed_by_id INTEGER "
               "REFERENCES users(id) ON DELETE SET NULL")
    op.execute("UPDATE creators SET followed_by_id = (SELECT id FROM _owner) WHERE followed AND followed_by_id IS NULL")

    op.execute(VIEW)
    op.execute("DROP TABLE IF EXISTS _personal")
    op.execute("DROP TABLE IF EXISTS _owner")


def downgrade() -> None:
    raise NotImplementedError(
        "0021 (members and shared vaults) is forward-only: per-user notes, cards and profiles and per-vault digests "
        "can't be folded back into one owner without losing data. Restore the backup taken before upgrading "
        "(docs/upgrading.md#rolling-back).")
