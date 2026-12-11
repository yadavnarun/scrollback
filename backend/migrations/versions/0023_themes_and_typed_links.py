"""themes (emergent clusters), typed connections, tag aliases (docs/graph.md)

Schema:
- themes: per user, found by community detection over their library's graph (meaning, links, shared Deeper nodes,
  shared names); level 1 = broad, level 2 = sub-themes (parent_id). theme_items: which saves are in each.
- reel_links.kind: what kind of connection (same_idea, example_of, builds_on, contradicts, same_subject, related);
  NULL on links made before this (shown as related).
- tag_aliases: near-duplicate tags merged into one spelling (alias -> canonical), applied to new saves too.
- the job_queue view names theme jobs ('build_themes@<user>').

Additive only; downgrade drops them and restores the 0022 view.

Revision ID: 0023
"""
from alembic import op

revision = "0023"
down_revision = "0022"

VIEW = """CREATE OR REPLACE VIEW job_queue AS
SELECT j.id, j.task_name,
       CASE j.task_name
           WHEN 'build_digest' THEN 'digest:' || (j.args->>'week_start') || COALESCE('@' || (j.args->>'vault_id'), '')
           WHEN 'analyse_creator' THEN 'creator_analysis:' || (j.args->>'creator_id')
           WHEN 'synthesize_topic' THEN 'synthesize_topic:' || (j.args->>'topic_id')
                                        || COALESCE('@' || (j.args->>'vault_id'), '')
           WHEN 'build_profile' THEN CASE WHEN (j.args->>'condense')::boolean THEN 'build_profile:condense'
                                          ELSE 'build_profile' END || COALESCE('@' || (j.args->>'user_id'), '')
           WHEN 'research_item' THEN 'research:' || (j.args->>'item_id')
           WHEN 'research_node' THEN 'research_node:' || (j.args->>'node_id')
           WHEN 'build_themes' THEN 'build_themes' || COALESCE('@' || (j.args->>'user_id'), '')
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


def upgrade() -> None:
    op.execute("""CREATE TABLE IF NOT EXISTS themes (
        id SERIAL PRIMARY KEY,
        user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
        parent_id INTEGER REFERENCES themes(id) ON DELETE CASCADE,
        level SMALLINT NOT NULL DEFAULT 1,
        name TEXT NOT NULL,
        description TEXT,
        terms JSONB NOT NULL DEFAULT '[]'::jsonb,
        size INTEGER NOT NULL DEFAULT 0,
        created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
        updated_at TIMESTAMPTZ NOT NULL DEFAULT now())""")
    op.execute("CREATE INDEX IF NOT EXISTS ix_themes_user_id ON themes (user_id)")
    op.execute("""CREATE TABLE IF NOT EXISTS theme_items (
        theme_id INTEGER NOT NULL REFERENCES themes(id) ON DELETE CASCADE,
        reel_id INTEGER NOT NULL REFERENCES reels(id) ON DELETE CASCADE,
        PRIMARY KEY (theme_id, reel_id))""")
    op.execute("CREATE INDEX IF NOT EXISTS ix_theme_items_reel_id ON theme_items (reel_id)")
    op.execute("ALTER TABLE reel_links ADD COLUMN IF NOT EXISTS kind VARCHAR(20)")
    op.execute("""CREATE TABLE IF NOT EXISTS tag_aliases (
        alias VARCHAR(100) PRIMARY KEY,
        canonical VARCHAR(100) NOT NULL,
        created_at TIMESTAMPTZ NOT NULL DEFAULT now())""")
    op.execute(VIEW)


def downgrade() -> None:
    op.execute("DROP TABLE IF EXISTS theme_items")
    op.execute("DROP TABLE IF EXISTS themes")
    op.execute("DROP TABLE IF EXISTS tag_aliases")
    op.execute("ALTER TABLE reel_links DROP COLUMN IF EXISTS kind")
    op.execute("\n".join(line for line in VIEW.splitlines() if "build_themes" not in line))  # the 0022 view
