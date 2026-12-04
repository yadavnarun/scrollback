"""Migration 0021 (members and vaults) on an install with data: the owner and their personal vault appear, every
reel goes into it, every per-user row is attached to the owner — and running it again changes nothing."""
from alembic import command
from sqlalchemy import text

from tests.test_migrations import _config, _upgrade, scratch_db  # noqa: F401  (fixture)

LEGACY = """
INSERT INTO reels (id, source_key, url, kind, status, title, note, created_at)
  VALUES (1, 'ig:A', 'u', 'instagram', 'ready', 'A', 'my note on A', '2026-01-02T10:00:00Z'),
         (2, 'web:B', 'u', 'web', 'failed', 'B', NULL, '2026-02-03T10:00:00Z'),
         (3, 'web:C', 'u', 'web', 'ready', 'C', '   ', '2026-03-04T10:00:00Z');
INSERT INTO insights (id, reel_id, position, text) VALUES (10, 1, 0, 'point');
INSERT INTO review_cards (insight_id, reps) VALUES (10, 3);
INSERT INTO practices (insight_id, week_start) VALUES (10, '2026-11-30');
INSERT INTO events (kind, reel_id) VALUES ('item_open', 1), ('ask', NULL);
INSERT INTO profile (id, markdown, prompt_context) VALUES (1, 'I like ESP32s', 'Likes ESP32s.');
INSERT INTO conversations (id, title) VALUES (5, 'q');
INSERT INTO collections (id, name) VALUES (7, 'Test shelf');
INSERT INTO reel_collections (reel_id, collection_id, source) VALUES (1, 7, 'user');
INSERT INTO digests (week_start, markdown, citations) VALUES ('2026-11-23', 'week', '[{"n": 1, "reel_id": 1}]');
INSERT INTO topics (id, name, synthesis, synthesis_citations, synthesis_item_count)
  VALUES (4, 'Hardware', '- solder [1]', '[{"n": 1, "reel_id": 1}]', 1);
INSERT INTO reel_topics (reel_id, topic_id) VALUES (1, 4);
INSERT INTO push_subscriptions (endpoint, p256dh, auth) VALUES ('https://push/1', 'k', 'a');
INSERT INTO creators (id, platform, handle, followed) VALUES (8, 'youtube', 'chan', true), (9, 'youtube', 'other', false);
INSERT INTO chunks (reel_id, kind, text) VALUES (1, 'note', 'my note on A'), (1, 'summary', 'A');
"""


def _state(conn) -> dict:
    q = lambda sql: conn.execute(text(sql)).all()  # noqa: E731
    return {
        "users": q("SELECT id, name, role FROM users"),
        "vaults": q("SELECT id, name, kind, created_by FROM vaults"),
        "members": q("SELECT vault_id, user_id, role FROM vault_members"),
        "items": q("SELECT vault_id, reel_id, added_by, added_at FROM vault_items ORDER BY reel_id"),
        "notes": q("SELECT user_id, reel_id, note FROM user_notes"),
        "cards": q("SELECT insight_id, user_id, reps FROM review_cards"),
        "practices": q("SELECT user_id FROM practices"),
        "events": q("SELECT user_id FROM events"),
        "profile": q("SELECT user_id, markdown FROM profile"),
        "conversations": q("SELECT id, user_id, scope FROM conversations"),
        "collections": q("SELECT id, user_id, name FROM collections"),
        "digests": q("SELECT vault_id, week_start FROM digests"),
        "syntheses": q("SELECT topic_id, vault_id, markdown, item_count FROM topic_syntheses"),
        "push": q("SELECT user_id FROM push_subscriptions"),
        "creators": q("SELECT id, followed_by_id FROM creators ORDER BY id"),
        "chunks": q("SELECT kind, user_id, vault_id FROM chunks ORDER BY kind"),
    }


def test_existing_install_moves_to_the_owner_and_rerunning_changes_nothing(scratch_db):  # noqa: F811
    eng = scratch_db()
    _upgrade(eng, "0020")
    with eng.begin() as conn:
        conn.execute(text(LEGACY))
    _upgrade(eng)
    with eng.connect() as conn:
        s = _state(conn)
    (owner, name, role), = s["users"]
    assert (name, role) == ("Owner", "owner")
    (vault, vname, kind, by), = s["vaults"]
    assert (vname, kind, by) == ("Personal", "personal", owner) and s["members"] == [(vault, owner, "owner")]
    assert [(v, r, a) for v, r, a, _ in s["items"]] == [(vault, 1, owner), (vault, 2, owner), (vault, 3, owner)]
    assert s["items"][0][3].isoformat().startswith("2026-01-02T10:00")  # saved-at kept (digest weeks stay put)
    assert s["notes"] == [(owner, 1, "my note on A")]  # blank notes are not carried over
    assert s["cards"] == [(10, owner, 3)] and s["practices"] == [(owner,)] and s["events"] == [(owner,), (owner,)]
    assert s["profile"] == [(owner, "I like ESP32s")]
    assert s["conversations"] == [(5, owner, "all")] and (7, owner, "Test shelf") in s["collections"]
    assert {u for _, u, _ in s["collections"]} == {owner}  # the ones 0014 seeded too
    assert [d[0] for d in s["digests"]] == [vault] and s["syntheses"] == [(4, vault, "- solder [1]", 1)]
    assert s["push"] == [(owner,)] and s["creators"] == [(8, owner), (9, None)]
    assert s["chunks"] == [("note", owner, None), ("summary", None, None)]
    with eng.connect() as conn:
        assert conn.execute(text("SELECT count(*) FROM information_schema.columns WHERE table_name = 'reels' "
                                 "AND column_name = 'note'")).scalar() == 0

    # Idempotent: running 0021 again (e.g. after a partial upgrade) finds everything done.
    with eng.connect() as conn:
        command.stamp(_config(conn), "0020")
    _upgrade(eng)
    with eng.connect() as conn:
        assert _state(conn) == s
