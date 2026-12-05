import json
import math
import shutil
import subprocess
from pathlib import Path

from sqlalchemy.orm import Session

from app.models import Reel
from app.storage import Storage


def _run(*args: str) -> str:
    return subprocess.run(list(args), capture_output=True, text=True, check=True).stdout


def probe(video: Path) -> dict:
    return json.loads(_run("ffprobe", "-v", "error", "-show_entries", "format=duration:stream=codec_type",
                           "-of", "json", str(video)))


def duration(video: Path) -> float:
    return float(probe(video)["format"].get("duration") or 0)


def has_video(path: Path) -> bool:
    """A real picture stream (an audio file's embedded cover art counts: it makes a thumbnail)."""
    return any(s.get("codec_type") == "video" for s in probe(path).get("streams", []))


def audio_tags(path: Path) -> dict:
    """Title/artist/album/date/comment tags and duration of an audio file (ffprobe); {} if it can't be read."""
    try:
        info = json.loads(_run("ffprobe", "-v", "error", "-show_entries", "format=duration:format_tags", "-of", "json",
                               str(path)))
    except (OSError, subprocess.CalledProcessError, ValueError):
        return {}
    fmt = info.get("format") or {}
    tags = {k.lower(): str(v).strip() for k, v in (fmt.get("tags") or {}).items() if str(v).strip()}
    out = {k: tags[k] for k in ("title", "artist", "album_artist", "album", "date", "comment", "description") if k in tags}
    try:
        out["duration"] = float(fmt["duration"])
    except (KeyError, TypeError, ValueError):
        pass
    return out


def has_audio(video: Path) -> bool:
    return any(s.get("codec_type") == "audio" for s in probe(video).get("streams", []))


def keyframes(video: Path, out_dir: Path, max_frames: int = 8) -> list[Path]:
    """Evenly spaced frames (about one per 4s, at least 3, at most max_frames), JPEG ≤768px wide."""
    out_dir.mkdir(parents=True, exist_ok=True)
    for old in out_dir.glob("*.jpg"):
        old.unlink()
    dur = max(duration(video), 0.1)
    count = max(1, min(max_frames, max(3, math.ceil(dur / 4))))
    frames = []
    for i in range(count):
        t = dur * (i + 0.5) / count
        out = out_dir / f"frame_{i:02d}.jpg"
        subprocess.run(["ffmpeg", "-y", "-loglevel", "error", "-ss", f"{t:.2f}", "-i", str(video), "-frames:v", "1",
                        "-vf", "scale='min(768,iw)':-2", "-q:v", "4", str(out)], check=True)
        if out.exists():
            frames.append(out)
    return frames


def extract_audio(video: Path, out_wav: Path) -> Path | None:
    if not has_audio(video):
        return None
    # full-quality stereo: vocal separation needs it; the transcriber downsamples after separating
    subprocess.run(["ffmpeg", "-y", "-loglevel", "error", "-i", str(video), "-vn", "-ac", "2", "-ar", "44100",
                    "-sample_fmt", "s16", str(out_wav)], check=True)
    return out_wav


def transcode_480p(video: Path, out: Path) -> Path:
    scale = "scale='if(gt(iw,ih),-2,min(480,iw))':'if(gt(iw,ih),min(480,ih),-2)'"
    subprocess.run(["ffmpeg", "-y", "-loglevel", "error", "-i", str(video), "-vf", scale, "-c:v", "libx264",
                    "-preset", "veryfast", "-crf", "28", "-c:a", "aac", "-b:a", "64k", "-movflags", "+faststart",
                    str(out)], check=True)
    return out


def thumbnail(video: Path, out: Path) -> Path:
    t = min(1.0, duration(video) / 2)
    subprocess.run(["ffmpeg", "-y", "-loglevel", "error", "-ss", f"{t:.2f}", "-i", str(video), "-frames:v", "1",
                    "-vf", "scale=360:-2", "-q:v", "5", str(out)], check=True)
    return out


def media_step(session: Session, reel: Reel, storage: Storage, long_video_s: float = 900) -> None:
    if not reel.video_path:
        return  # text/image items have no video
    d = storage.reel_dir(reel.id)
    source = storage.absolute(reel.video_path)  # original download, or video.mp4 on a re-run
    if not source.exists() and (d / "video.mp4").exists():
        source = d / "video.mp4"  # crashed after transcoding but before the DB commit
    if reel.duration_s is None:
        reel.duration_s = duration(source) or None
    if reel.kind == "audio" or not has_video(source):
        _audio_only(reel, storage, source, d)
        session.flush()
        return
    thumbnail(source, d / "thumb.jpg")
    extract_audio(source, d / "audio.wav")
    if source.name != "video.mp4" and (reel.duration_s or 0) <= long_video_s:
        tmp = d / "video.tmp.mp4"
        transcode_480p(source, tmp)
        shutil.move(tmp, d / "video.mp4")
        source.unlink(missing_ok=True)
    if (d / "video.mp4").exists():
        reel.video_path = storage.relative(d / "video.mp4")
    reel.thumb_path = storage.relative(d / "thumb.jpg")
    session.flush()


def _audio_only(reel: Reel, storage: Storage, source: Path, d: Path) -> None:
    """An audio file (podcast, talk, voice memo): keep it as it is, take the audio track for transcription and, when
    it has embedded cover art, a thumbnail."""
    extract_audio(source, d / "audio.wav")
    if has_video(source):  # cover art
        try:
            subprocess.run(["ffmpeg", "-y", "-loglevel", "error", "-i", str(source), "-an", "-frames:v", "1",
                            "-vf", "scale='min(360,iw)':-2", str(d / "thumb.jpg")], check=True)
            reel.thumb_path = storage.relative(d / "thumb.jpg")
        except subprocess.CalledProcessError:
            pass
    reel.video_path = storage.relative(source)
