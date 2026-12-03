import shutil
import subprocess
from pathlib import Path

from app.pipeline.fetch import DownloadResult


def make_video(path: Path, seconds: int = 6, audio: bool = True) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    cmd = ["ffmpeg", "-y", "-loglevel", "error", "-f", "lavfi", "-i", f"testsrc=size=720x1280:rate=24:duration={seconds}"]
    if audio:
        cmd += ["-f", "lavfi", "-i", f"sine=frequency=440:duration={seconds}", "-shortest"]
    cmd += ["-pix_fmt", "yuv420p", str(path)]
    subprocess.run(cmd, check=True)
    return path


class FakeDownloader:
    def __init__(self, handle="some.creator", audio=True, error: Exception | None = None):
        self.handle, self.audio, self.error, self.calls = handle, audio, error, 0

    def download(self, url, dest_dir, cookies):
        self.calls += 1
        if self.error:
            raise self.error
        video = make_video(Path(dest_dir) / "original.mp4", audio=self.audio)
        return DownloadResult(
            video_path=video, caption="Caption about #psychology", uploader_handle=self.handle,
            uploader_name="Some Creator", posted_at=None, duration_s=6.0,
            view_count=1000, like_count=100, comment_count=10, raw={"id": "x"},
        )


from app.pipeline.transcribe import Transcript  # noqa: E402


class FakeTranscriber:
    def __init__(self, result: Transcript | None = None):
        self.result = result or Transcript(text="yeh loss aversion hai", language="hi", text_en="this is loss aversion")
        self.calls = 0

    def transcribe(self, wav):
        self.calls += 1
        return self.result


from app.pipeline.understand import InsightOut, NewTopic, ReelAnalysis, ReelFeatures  # noqa: E402


def insight(text: str, importance: str = "supporting") -> InsightOut:
    return InsightOut(text=text, importance=importance, question=f"What about: {text[:40]}?", answer=text[:60])


def analysis(**over) -> ReelAnalysis:
    base = dict(
        title="Loss aversion in pricing", summary="People fear losses more than they value gains.",
        insights=["Losses feel about twice as strong as equal gains.", "Frame discounts as avoiding a loss."],
        topics=["psychology"], new_topics=[], tags=["pricing", "loss aversion"], entities=["Daniel Kahneman"],
        screen_text="LOSS AVERSION", transcript_en="this is loss aversion", features=ReelFeatures(hook="Why you hate losing 100 rupees", format="talking head",
                                                            language="hi", has_speech=True, call_to_action=None),
    )
    base.update(over)
    base["insights"] = [insight(i, "core" if n == 0 else "supporting") if isinstance(i, str) else i
                        for n, i in enumerate(base["insights"])]
    return ReelAnalysis(**base)


class FakeAnalyzer:
    def __init__(self, result: ReelAnalysis | None = None, error: Exception | None = None):
        self.result, self.error, self.calls, self.last_kwargs = result or analysis(), error, 0, None

    def analyze(self, **kwargs):
        self.calls += 1
        self.last_kwargs = kwargs
        if self.error:
            err, self.error = self.error, None  # fail once
            raise err
        return self.result


class FakeShotDetector:
    def __init__(self, shots=None):
        self.shots = shots

    def detect(self, video):
        from app.pipeline.media import duration

        return self.shots or [(0.0, duration(video))]


class FakeOcr:
    """Returns lines by frame index order: the n-th call gets script[n] (or [] when exhausted)."""

    def __init__(self, script=None):
        self.script, self.calls = list(script or []), 0

    def read(self, image):
        lines = self.script[self.calls] if self.calls < len(self.script) else []
        self.calls += 1
        return lines


import hashlib  # noqa: E402
import math  # noqa: E402

from app.models import EMBED_DIM  # noqa: E402


class FakeEmbedder:
    """Bag-of-words hashing embedder: texts sharing words get similar vectors. `synonyms` maps words to a shared token."""

    def __init__(self, synonyms: dict[str, str] | None = None):
        self.synonyms = synonyms or {}

    def _vec(self, text):
        v = [0.0] * EMBED_DIM
        for w in text.lower().split():
            w = self.synonyms.get(w.strip(".,!?"), w.strip(".,!?"))
            v[int(hashlib.md5(w.encode()).hexdigest(), 16) % EMBED_DIM] += 1.0
        n = math.sqrt(sum(x * x for x in v)) or 1.0
        return [x / n for x in v]

    def embed(self, texts, kind="passage"):
        return [self._vec(t) for t in texts]


def make_deps(tmp_path, **over):
    from app.pipeline.steps import Deps
    from app.storage import Storage

    downloader = over.pop("downloader", None) or FakeDownloader()
    fetchers = {"instagram": downloader, "youtube": downloader, "web": FakeTextFetcher(), "image": ImageNoopFake(),
                "video": ImageNoopFake(), "note": ImageNoopFake()}
    fetchers.update(over.pop("fetchers", {}))
    base = dict(storage=Storage(tmp_path), fetchers=fetchers, transcriber=FakeTranscriber(),
                shots=FakeShotDetector(), ocr=FakeOcr([["LOSS AVERSION"]]), analyzer=FakeAnalyzer(),
                embedder=FakeEmbedder())
    base.update(over)
    return Deps(**base)


class FakeTextFetcher:
    def __init__(self, body="Rome fell because of plague and debasement. " * 5, images=0):
        self.body, self.images, self.calls = body, images, 0

    def download(self, url, dest_dir, cookies):
        from PIL import Image

        self.calls += 1
        paths = []
        for i in range(self.images):
            p = Path(dest_dir) / f"image_{i}.jpg"
            Image.new("RGB", (400, 300), (200, 30 * i, 30)).save(p)
            paths.append(p)
        return DownloadResult(video_path=None, title="Why Rome Fell", body_text=self.body, image_paths=paths,
                              uploader_handle="example.com", uploader_name="Mary Beard")


class ImageNoopFake:
    def download(self, url, dest_dir, cookies):
        return DownloadResult(video_path=None)


_PSTATUS = {"pending": "todo", "running": "doing", "done": "succeeded", "failed": "failed"}


def set_job_state(session, job_id: int, status: str, attempts: int | None = None, worker_id=None) -> None:
    """Simulate a queue job's progress (as a Procrastinate worker would), using the old status names."""
    from sqlalchemy import text

    session.execute(text("UPDATE procrastinate_jobs SET status = CAST(:s AS procrastinate_job_status), "
                         "attempts = COALESCE(:a, attempts), worker_id = :w WHERE id = :id"),
                    {"s": _PSTATUS[status], "a": attempts, "w": worker_id, "id": job_id})
    session.flush()
