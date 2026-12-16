"""Fill an EMPTY database with a small, made-up demo library (for screenshots and trying the UI).

Every creator, handle and item here is fictional sample content (app/sample_content.py); thumbnails are free stock
photos (app/sample_assets, credited in CREDITS.md there) or generated abstract artwork. Search works for real: chunks are embedded with the configured local model (no AI provider is
called). Everything belongs to the instance owner (made by the migrations; sign in with APP_TOKEN) and is filed in
their personal vault. To try it inside your own library instead, use "Explore with a sample library" in the app's
welcome steps (app/sample.py); that one can be removed again from Settings.

From backend/, with a throwaway database:
    docker compose -f ../docker-compose.dev.yml exec db createdb -U reel reel_demo
    export DATABASE_URL=postgresql+psycopg://reel:reel@localhost:5433/reel_demo DATA_DIR=../data-demo
    uv run alembic upgrade head && uv run python scripts/seed_demo.py

Refuses to run on a database that already has items, so it can't mix into a real library.
"""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))  # backend/, for `app` (run as scripts/seed_demo.py)

from app.sample import NotEmpty, screenshot, seed_demo_database as seed, thumb  # noqa: E402,F401
from app.sample_content import ITEMS  # noqa: E402


def main() -> None:
    from app.config import get_settings
    from app.db import session_factory
    from app.deps import get_embedder

    settings = get_settings()
    with session_factory()() as s:
        try:
            seed(s, get_embedder(), settings.data_dir)
        except NotEmpty as e:
            sys.exit(str(e))
        s.commit()
    print(f"Seeded {len(ITEMS)} demo items into {settings.database_url.rsplit('@', 1)[-1]}")


if __name__ == "__main__":
    main()
