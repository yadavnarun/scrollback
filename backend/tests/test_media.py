import json
import subprocess

from app.pipeline import media
from tests.fakes import make_video


def _short_side(path):
    out = subprocess.run(["ffprobe", "-v", "error", "-select_streams", "v:0", "-show_entries", "stream=width,height",
                          "-of", "json", str(path)], capture_output=True, text=True, check=True).stdout
    st = json.loads(out)["streams"][0]
    return min(st["width"], st["height"])


def test_media_helpers(tmp_path):
    v = make_video(tmp_path / "in.mp4")
    frames = media.keyframes(v, tmp_path / "frames", max_frames=8)
    assert 1 <= len(frames) <= 8 and all(f.exists() and f.suffix == ".jpg" for f in frames)
    assert media.extract_audio(v, tmp_path / "a.wav").exists()
    out = media.transcode_480p(v, tmp_path / "small.mp4")
    assert _short_side(out) == 480 and out.stat().st_size > 0
    assert media.thumbnail(v, tmp_path / "t.jpg").exists()


def test_silent_video_has_no_audio(tmp_path):
    v = make_video(tmp_path / "silent.mp4", audio=False)
    assert media.extract_audio(v, tmp_path / "a.wav") is None
