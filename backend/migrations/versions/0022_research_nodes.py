"""research nodes ("Deeper"): what a save mentions, researched on the web (docs/research.md)

Schema:
- nodes: one researched thing (paper, book, person, tool, concept, claim…) — shared by every save that mentions it,
  deduplicated by `key` (doi:/arxiv:/wiki:/name:…). `body` is a cited explainer (markdown, [n] = sources[n-1]).
- reel_nodes: which saves a node hangs off, what the save says about it (`mention`), how the sources compare with
  that (`check`), and `via_node_id` when it was found by expanding another node ("Go deeper" on a node).
  Visibility follows the save: a node is visible to whoever can see one of its saves.
- the job_queue view names research jobs ('research:<item>', 'research_node:<node>').

Additive only; downgrade drops the two tables and restores the 0021 view.

Revision ID: 0022
"""
from alembic import op

revision = "0022"
down_revision = "0021"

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
    op.execute("""CREATE TABLE IF NOT EXISTS nodes (
        id SERIAL PRIMARY KEY,
        key VARCHAR(300) NOT NULL UNIQUE,
        kind VARCHAR(20) NOT NULL,
        name TEXT NOT NULL,
        summary TEXT,
        body TEXT,
        facts JSONB NOT NULL DEFAULT '[]'::jsonb,
        sources JSONB NOT NULL DEFAULT '[]'::jsonb,
        leads JSONB NOT NULL DEFAULT '[]'::jsonb,
        meta JSONB NOT NULL DEFAULT '{}'::jsonb,
        status VARCHAR(20) NOT NULL DEFAULT 'pending',
        error TEXT,
        researched_at TIMESTAMPTZ,
        created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
        updated_at TIMESTAMPTZ NOT NULL DEFAULT now())""")
    op.execute("""CREATE TABLE IF NOT EXISTS reel_nodes (
        reel_id INTEGER NOT NULL REFERENCES reels(id) ON DELETE CASCADE,
        node_id INTEGER NOT NULL REFERENCES nodes(id) ON DELETE CASCADE,
        position INTEGER NOT NULL DEFAULT 0,
        mention TEXT,
        "check" JSONB,
        via_node_id INTEGER REFERENCES nodes(id) ON DELETE SET NULL,
        created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
        PRIMARY KEY (reel_id, node_id))""")
    op.execute("CREATE INDEX IF NOT EXISTS ix_reel_nodes_node_id ON reel_nodes (node_id)")
    op.execute(VIEW)


def downgrade() -> None:
    op.execute("DROP TABLE IF EXISTS reel_nodes")
    op.execute("DROP TABLE IF EXISTS nodes")
    op.execute("\n".join(line for line in VIEW.splitlines() if "research" not in line))  # the 0021 view
