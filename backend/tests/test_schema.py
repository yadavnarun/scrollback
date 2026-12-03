from sqlalchemy import inspect, text

EXPECTED = {
    "creators", "reels", "insights", "topics", "reel_topics", "chunks",
    "metrics_snapshots", "procrastinate_jobs", "conversations", "messages",
}


def test_tables_exist(engine):
    assert EXPECTED <= set(inspect(engine).get_table_names())


def test_vector_dim(db_session):
    from app.models import EMBED_DIM

    dim = db_session.execute(
        text("SELECT atttypmod FROM pg_attribute WHERE attrelid='chunks'::regclass AND attname='embedding'")
    ).scalar()
    assert dim == EMBED_DIM == 1024
