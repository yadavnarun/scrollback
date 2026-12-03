from pathlib import Path


class Storage:
    """Media files on local disk under DATA_DIR. Paths stored in the DB are relative to the root."""

    def __init__(self, root: Path):
        self.root = Path(root)
        self.root.mkdir(parents=True, exist_ok=True)

    def reel_dir(self, reel_id: int) -> Path:
        d = self.root / "reels" / str(reel_id)
        d.mkdir(parents=True, exist_ok=True)
        return d

    @property
    def cookies_path(self) -> Path:
        return self.root / "instagram_cookies.txt"

    def relative(self, path: Path) -> str:
        return str(Path(path).resolve().relative_to(self.root.resolve()))

    def absolute(self, rel: str) -> Path:
        return self.root / rel
