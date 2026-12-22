"""Craft: HOW a video was made — editing, camera, VFX, AI generation, pacing — not what it's about.

Still keyframes can't show motion, so this step gives the model:
  * filmstrips: 5 frames across each ~3 s window, laid out in rows on a few contact sheets;
  * measured signals per second: global pan/zoom/rotation, *parallax* (flow a flat 2D move can't explain,
    i.e. a 3D camera move through a scene), pixel change, cuts, audio onsets/tempo and cut-on-beat ratio.
A failure here never fails the item: it's an enhancement on top of understanding.
"""
from __future__ import annotations

import logging
import subprocess
from pathlib import Path
from typing import Protocol

import numpy as np
from pydantic import BaseModel
from sqlalchemy.orm import Session

from app.models import Reel
from app.pipeline.comments import comment_lines
from app.storage import Storage

log = logging.getLogger("reel.craft")

MAX_WINDOWS = 20
# Defaults nearly every video has: they don't distinguish a style, so they never become technique tags.
DEFAULT_STYLE = {"hard cuts", "hard cut", "cuts", "vertical video", "vertical format", "9:16", "music", "background music",
                 "captions", "text overlay", "handheld", "phone footage", "handheld phone footage", "handheld footage",
                 "static caption overlay", "burned-in captions", "voiceover"}
STRIP_FRAMES = 5
STRIPS_PER_SHEET = 5  # ≤ 4 sheets per video, so every sheet actually gets read


class Technique(BaseModel):
    name: str
    category: str      # camera | transition | vfx | 3d | ai | compositing | typography | color | audio | editing | capture
    start_s: float     # where it's clearest; -1 if throughout
    evidence: str
    confidence: str    # high | medium | low
    how_to: str


class CraftAnalysis(BaseModel):
    how_its_made: str
    techniques: list[Technique]
    pacing: str
    style_tags: list[str]
    difficulty: str    # easy | medium | hard


# ---------- signals ----------

def _frames(video: Path, fps: float, width: int):
    import cv2

    cap = cv2.VideoCapture(str(video))
    src_fps = cap.get(cv2.CAP_PROP_FPS) or 30
    step, i, out = max(1, round(src_fps / fps)), 0, []
    while cap.grab():
        if i % step == 0:
            ok, f = cap.retrieve()
            if ok:
                h = int(f.shape[0] * width / f.shape[1])
                out.append((i / src_fps, cv2.cvtColor(cv2.resize(f, (width, h), interpolation=cv2.INTER_AREA), cv2.COLOR_BGR2GRAY)))
        i += 1
    cap.release()
    return out


def fit_similarity(fx: np.ndarray, fy: np.ndarray, px: np.ndarray, py: np.ndarray) -> tuple[float, float, float, float, float]:
    """Least-squares u = tx + s·x − r·y, v = ty + r·x + s·y. Returns (tx, ty, s, r, mean residual)."""
    A = np.zeros((2 * len(px), 4))
    A[0::2] = np.c_[np.ones_like(px), np.zeros_like(px), px, -py]
    A[1::2] = np.c_[np.zeros_like(px), np.ones_like(px), py, px]
    b = np.empty(2 * len(px))
    b[0::2], b[1::2] = fx, fy
    sol, *_ = np.linalg.lstsq(A, b, rcond=None)
    resid = float(np.abs(b - A @ sol).mean())
    return float(sol[0]), float(sol[1]), float(sol[2]), float(sol[3]), resid


def motion_profile(video: Path) -> list[dict]:
    import cv2

    fr = _frames(video, 6, 160)
    rows = []
    for (_, a), (t1, b) in zip(fr, fr[1:]):
        flow = cv2.calcOpticalFlowFarneback(a, b, None, 0.5, 3, 15, 3, 5, 1.2, 0)
        h, w = a.shape
        ys, xs = np.mgrid[0:h:4, 0:w:4]
        tx, ty, s, r, resid = fit_similarity(flow[::4, ::4, 0].ravel(), flow[::4, ::4, 1].ravel(),
                                             xs.ravel() - w / 2, ys.ravel() - h / 2)
        rows.append({"t": round(t1, 2), "pan": round(float(np.hypot(tx, ty)), 2), "zoom": round(s * 100, 2),
                     "rot": round(r * 100, 2), "parallax": round(resid, 2),
                     "change": round(float(np.abs(a.astype(np.int16) - b).mean()), 1)})
    return rows


def audio_onsets(video: Path, sr: int = 22050) -> tuple[list[float], float]:
    """Onset times in seconds and a tempo estimate in BPM, via librosa; ([], 0) when there's no (audible) audio.

    ffmpeg decodes the soundtrack to mono float PCM (it reads any container, unlike librosa.load's backends); librosa
    computes the spectral-flux onset envelope, peak-picks onsets on it and estimates tempo from the same envelope."""
    raw = subprocess.run(["ffmpeg", "-v", "error", "-i", str(video), "-vn", "-ac", "1", "-ar", str(sr), "-f", "f32le", "-"],
                         capture_output=True).stdout
    x = np.frombuffer(raw, dtype=np.float32)
    if len(x) < sr or not np.any(x):
        return [], 0.0
    import librosa  # lazy: only the craft step needs it

    hop = 512
    env = librosa.onset.onset_strength(y=x, sr=sr, hop_length=hop)
    onsets = librosa.onset.onset_detect(onset_envelope=env, sr=sr, hop_length=hop, units="time")
    if len(onsets) == 0:
        return [], 0.0  # librosa still "finds" its prior tempo in silence/noise without onsets
    bpm = float(librosa.feature.tempo(onset_envelope=env, sr=sr, hop_length=hop, max_tempo=180)[0])
    return [round(float(t), 3) for t in onsets], round(bpm, 1)


def windows(shots: list[tuple[float, float]], max_windows: int = MAX_WINDOWS) -> list[tuple[float, float]]:
    """Time windows to show as filmstrips: each shot, long shots split into ~3 s pieces, evenly capped."""
    segs: list[tuple[float, float]] = []
    for s, e in shots:
        n = max(1, round((e - s) / 3))
        segs += [(s + (e - s) * k / n, s + (e - s) * (k + 1) / n) for k in range(n)]
    if len(segs) > max_windows:
        idx = np.linspace(0, len(segs) - 1, max_windows).round().astype(int)
        segs = [segs[i] for i in idx]
    return segs


def summarize(rows: list[dict], shots: list[tuple[float, float]], onsets: list[float], bpm: float, duration: float) -> str:
    cuts = [s for s, _ in shots[1:]]
    on_beat = sum(any(abs(c - b) < 0.09 for b in onsets) for c in cuts)
    lens = [e - s for s, e in shots] or [duration]
    lines = [f"Duration {duration:.1f}s; {len(shots)} shots; {len(cuts) / max(duration, 1) * 60:.0f} cuts/min; "
             f"median shot {float(np.median(lens)):.2f}s; audio tempo ~{bpm or 'n/a'} BPM; "
             f"{on_beat}/{len(cuts)} cuts within 90 ms of an audio onset.",
             "Per second: pan (px/step), zoom and rot (%/step), parallax (flow a flat 2D move can't explain — high and "
             "smooth suggests a 3D camera move through a scene), change (mean pixel change); CUT marks a cut."]
    for sec in range(int(duration) + 1):
        rr = [r for r in rows if sec <= r["t"] < sec + 1]
        if not rr:
            continue
        m = {k: round(float(np.mean([r[k] for r in rr])), 2) for k in ("pan", "zoom", "rot", "parallax", "change")}
        cut = " CUT" if any(sec <= c < sec + 1 for c in cuts) else ""
        lines.append(f"{sec:>4}s pan {m['pan']:>5} zoom {m['zoom']:>6} rot {m['rot']:>6} parallax {m['parallax']:>5} "
                     f"change {m['change']:>5}{cut}")
    return "\n".join(lines)


def contact_sheets(video: Path, segs: list[tuple[float, float]], out_dir: Path) -> list[Path]:
    import cv2
    from PIL import Image, ImageDraw

    out_dir.mkdir(parents=True, exist_ok=True)
    for old in out_dir.glob("sheet_*.jpg"):
        old.unlink()
    cap = cv2.VideoCapture(str(video))
    rows = []
    for s, e in segs:
        row = []
        for k in range(STRIP_FRAMES):
            t = s + (e - s) * (k + 0.5) / STRIP_FRAMES
            cap.set(cv2.CAP_PROP_POS_MSEC, t * 1000)
            ok, f = cap.read()
            if not ok:
                continue
            f = cv2.cvtColor(f, cv2.COLOR_BGR2RGB)
            h = 300
            row.append((t, Image.fromarray(cv2.resize(f, (max(1, int(f.shape[1] * h / f.shape[0])), h)))))
        if row:
            rows.append(((s, e), row))
    cap.release()
    paths = []
    for si in range(0, len(rows), STRIPS_PER_SHEET):
        chunk = rows[si:si + STRIPS_PER_SHEET]
        width = max(sum(im.width + 4 for _, im in row) for _, row in chunk) + 90
        sheet = Image.new("RGB", (width, len(chunk) * 312), (20, 20, 20))
        d = ImageDraw.Draw(sheet)
        for r, ((s, e), row) in enumerate(chunk):
            y = r * 312 + 6
            d.text((6, y + 140), f"{s:.1f}-\n{e:.1f}s", fill=(255, 220, 80))
            x = 90
            for t, im in row:
                sheet.paste(im, (x, y))
                d.text((x + 4, y + 4), f"{t:.1f}s", fill=(255, 255, 0))
                x += im.width + 4
        p = out_dir / f"sheet_{si // STRIPS_PER_SHEET:02d}.jpg"
        sheet.save(p, quality=82)
        paths.append(p)
    return paths


# ---------- analysis ----------

# Prompts: app/prompts/craft*.j2 (overridable with prompts.dir).


def craft_schema() -> dict:
    from app.pipeline.understand import _close

    raw = CraftAnalysis.model_json_schema()
    return _close(raw, raw.get("$defs", {}))


class CraftAnalyst(Protocol):
    def analyze(self, *, sheet_dir: Path, sheets: list[str], signals: str, caption: str, transcript: str,
                vocabulary: list[tuple[str, int]] | None = None) -> CraftAnalysis: ...


class LLMCraftAnalyst:
    uses_comments = True  # analyze() takes comments=[prompt lines]

    def __init__(self, model: str | None = None):
        self.model = model  # None = the provider's model for the "pipeline" task

    def analyze(self, *, sheet_dir, sheets, signals, caption, transcript, vocabulary=None, comments=None):
        from app.ai import structured

        from app.prompts import render

        prompt = render("craft", caption=caption or "", transcript=transcript or "", signals=signals or "",
                        sheets=list(sheets), vocabulary=list(vocabulary or []), comments=list(comments or []))
        data = structured(prompt, craft_schema(), task="pipeline", model=self.model, system=render("craft_system"),
                          images=[Path(sheet_dir) / s for s in sheets])
        return CraftAnalysis.model_validate(data)


def technique_vocabulary(session: Session, exclude_reel_id: int | None = None, limit: int = 150) -> list[tuple[str, int]]:
    """Technique tags already used across the library, most used first."""
    from sqlalchemy import text

    rows = session.execute(text("""
        SELECT tech, count(*) AS n FROM reels,
               jsonb_array_elements_text(coalesce(features->'craft'->'style_tags', '[]'::jsonb)) AS tech
        WHERE id <> :ex GROUP BY tech ORDER BY n DESC, tech LIMIT :lim"""), {"ex": exclude_reel_id or -1, "lim": limit}).all()
    return [(r.tech, r.n) for r in rows]


def _input_key(video: Path, caption: str, transcript: str) -> str:
    """Fingerprint of what the analysis reads: the video file and the words. Same key = same analysis, so
    reprocessing a save's notes (which now runs craft again, as it comes after understand) doesn't pay for it twice."""
    import hashlib

    st = video.stat()
    return hashlib.sha1(f"{st.st_size}:{st.st_mtime_ns}\0{caption}\0{transcript}".encode()).hexdigest()[:16]


def craft_inputs(session: Session, reel: Reel, storage: Storage, analyst: CraftAnalyst | None,
                 shots_detector=None) -> dict | None:
    """Plain values for craft_compute, read on the job thread. None = nothing to do: no analyst, no video, or it was
    already analysed from exactly these inputs."""
    if analyst is None or not reel.video_path or not storage.absolute(reel.video_path).exists():
        return None
    video = storage.absolute(reel.video_path)
    feats = reel.features or {}
    caption, transcript = reel.caption or "", reel.transcript_en or reel.transcript_original or ""
    said = comment_lines(feats) if getattr(analyst, "uses_comments", False) else []
    key = _input_key(video, "\n".join([caption, *said]), transcript)
    if feats.get("craft") and not feats.get("craft_error") and feats.get("craft_key") == key:
        return None
    return {"video": video, "duration": float(reel.duration_s or 0),
            "shots": [tuple(s) for s in feats.get("shots") or []], "sheet_dir": storage.reel_dir(reel.id) / "craft",
            "caption": caption, "transcript": transcript, "comments": said, "key": key, "analyst": analyst,
            "vocab": technique_vocabulary(session, exclude_reel_id=reel.id), "shots_detector": shots_detector}


def craft_compute(*, video: Path, duration: float, shots: list, sheet_dir: Path, caption: str, transcript: str,
                  vocab: list[tuple[str, int]], key: str, analyst: CraftAnalyst, shots_detector=None,
                  comments: list[str] | None = None) -> dict:
    """Motion, audio onsets, contact sheets and the craft AI call — no database access, so it can run on the side lane
    while the notes are written. Never raises: {"craft": {...}, "key": ...} or {"error": "..."}."""
    try:
        if not shots and shots_detector is not None:
            shots = shots_detector.detect(video) or []
        if not shots:
            shots = [(0.0, duration)]
        rows = motion_profile(video)
        onsets, bpm = audio_onsets(video)
        signals = summarize(rows, shots, onsets, bpm, duration or (rows[-1]["t"] if rows else 0))
        sheets = contact_sheets(video, windows(shots), sheet_dir)
        a = analyst.analyze(sheet_dir=sheet_dir, sheets=[p.name for p in sheets], signals=signals,
                            caption=caption, transcript=transcript, vocabulary=vocab,
                            **({"comments": comments} if comments else {}))
        from app.tagging import normalize_tags

        craft = a.model_dump()
        craft["style_tags"] = normalize_tags([t for t in a.style_tags if t.strip().lower() not in DEFAULT_STYLE],
                                             [t for t, _ in vocab], limit=5)
        craft["cuts_per_min"] = round((len(shots) - 1) / max(duration, 1) * 60, 1)
        return {"craft": craft, "key": key}
    except Exception as e:  # noqa: BLE001 — never fail the item over craft
        return {"error": str(e)[:300]}


def craft_step(session: Session, reel: Reel, storage: Storage, analyst: CraftAnalyst | None, shots_detector=None,
               pending=None) -> None:
    """Videos only. Never raises: craft is an extra layer, the item stays useful without it. `pending`: a Future of
    craft_compute started on the side lane while the notes were written (CraftStep.begin); None = compute here."""
    if pending is not None:
        try:
            out = pending.result()
        except Exception as e:  # noqa: BLE001
            out = {"error": str(e)[:300]}
    else:
        inputs = craft_inputs(session, reel, storage, analyst, shots_detector)
        if inputs is None:
            return
        out = craft_compute(**inputs)
    feats = dict(reel.features or {})
    if "craft" in out:
        feats["craft"], feats["craft_key"] = out["craft"], out["key"]
        feats.pop("craft_error", None)
    else:
        log.warning("craft failed for reel %s: %s", reel.id, out["error"])
        feats["craft_error"] = out["error"]
        feats.pop("craft_key", None)
    reel.features = feats
    session.flush()
