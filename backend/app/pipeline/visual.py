"""Keyframes and on-screen text.

TransNetV2 (a neural shot-boundary model) splits the reel into shots. We sample candidate frames
per shot, OCR each one (RapidOCR, plus EasyOCR for Devanagari), and keep the frames that show new text or a new look.

Speed (measured on the owner's reels, Apple M-series): TransNetV2 runs on the GPU (MPS) with its 3D convolutions
rewritten as 2D ones (PyTorch's CPU/MPS conv3d is a slow fallback; output identical), candidate frames are decoded in
parallel, frames that are pixel-identical to the one before skip OCR, RapidOCR reads several frames at once, and
EasyOCR's Hindi sampling runs on the GPU alongside it.

Device: `pipeline.steps.visual.device` (auto | cpu | cuda | mps; see app.pipeline.devices). The conv3d→conv2d rewrite
is applied only on Apple hardware (MPS, or the CPU of a Mac); on Linux CPUs and NVIDIA GPUs the stock layers are fast.
"""
import json
import logging
import re
import shutil
import subprocess
import sys
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass, field
from pathlib import Path
from threading import Lock
from typing import Any, Protocol

from sqlalchemy.orm import Session

from app.models import Reel
from app.pipeline.media import duration
from app.storage import Storage

HASH_DISTANCE_NEW = 10  # pHash hamming distance above which a frame counts as a new look
DUP_BLOCK_DIFF = 4.0  # max mean |Δ| (0-255) over 8x8 blocks of a 128-px-wide thumbnail: below it, frames are identical
EXTRACT_WORKERS = 4
RAPID_WORKERS = 3

log = logging.getLogger("reel.visual")


class ShotDetector(Protocol):
    def detect(self, video: Path) -> list[tuple[float, float]]: ...


class OcrEngine(Protocol):
    def read(self, image: Path) -> list[str]: ...


@dataclass
class Candidate:
    t: float
    path: Path | None
    hash: Any
    lines: list[str] = field(default_factory=list)
    shot: int = 0


END_MARGIN_S = 0.3


def candidate_times(shots: list[tuple[float, float]], max_candidates: int = 40) -> list[float]:
    times: set[float] = set()
    for start, end in shots:
        times.add(round((start + end) / 2, 2))
        if end - start > 3:
            t = start + 1
            while t < end:
                times.add(round(t, 2))
                t += 2
    # Never ask for a frame in the last instant of the video: there may be no frame left to decode.
    last = max((end for _, end in shots), default=0.0)
    ordered = sorted({min(t, round(max(0.0, last - END_MARGIN_S), 2)) for t in times})
    if len(ordered) > max_candidates:
        step = (len(ordered) - 1) / (max_candidates - 1)
        ordered = [ordered[round(i * step)] for i in range(max_candidates)]
    return ordered


def _norm(line: str) -> str:
    return re.sub(r"\s+", " ", line).strip()


def _key(line: str) -> str:
    return re.sub(r"[^\w]+", "", line.lower())


def _is_noise(line: str) -> bool:
    return line.startswith("@") or len(_key(line)) < 2


def merge_lines(frames_lines: list[list[str]]) -> str:
    seen, out = set(), []
    for lines in frames_lines:
        for line in lines:
            line = _norm(line)
            if _is_noise(line) or _key(line) in seen:
                continue
            seen.add(_key(line))
            out.append(line)
    return "\n".join(out)


def select_keyframes(cands: list[Candidate], max_frames: int = 10) -> list[Candidate]:
    kept: list[Candidate] = []
    seen_text: set[str] = set()
    for c in cands:
        keys = {_key(l) for l in c.lines if not _is_noise(_norm(l))}
        new_text = bool(keys - seen_text)
        new_look = not kept or min(c.hash - k.hash for k in kept) > HASH_DISTANCE_NEW
        if not kept or new_text or new_look:
            kept.append(c)
        seen_text |= keys
    if len(kept) > max_frames:
        step = (len(kept) - 1) / (max_frames - 1)
        kept = [kept[round(i * step)] for i in range(max_frames)]
    return kept


def extract_frame(video: Path, t: float, out: Path) -> Path | None:
    """One frame at t seconds. A frame that can't be decoded is skipped (None), never fatal for the item."""
    for at in (t, t - 0.5, t - 1.5):
        if at < 0:
            break
        out.unlink(missing_ok=True)
        done = subprocess.run(["ffmpeg", "-y", "-loglevel", "error", "-ss", f"{at:.2f}", "-i", str(video), "-frames:v", "1",
                               "-update", "1", "-vf", "scale='min(768,iw)':-2", "-q:v", "3", str(out)],
                              capture_output=True)
        if done.returncode == 0 and out.exists() and out.stat().st_size > 0:
            return out
    return None


def extract_frames(video: Path, times: list[float], work: Path, workers: int = EXTRACT_WORKERS) -> list[tuple[float, Path]]:
    """extract_frame for every time, several ffmpeg processes at once; same frames, same order, undecodable ones skipped."""
    with ThreadPoolExecutor(max(1, workers)) as pool:
        paths = list(pool.map(lambda it: extract_frame(video, it[1], work / f"c_{it[0]:03d}.jpg"), enumerate(times)))
    return [(t, p) for t, p in zip(times, paths) if p is not None]


def _thumb_gray(path: Path, width: int = 128, block: int = 8):
    import numpy as np
    from PIL import Image

    with Image.open(path) as im:
        g = im.convert("L")
        h = max(block, round(g.height * width / g.width / block) * block)
        return np.asarray(g.resize((width, h), Image.BILINEAR), dtype=np.float32)


def same_frame(a, b, block: int = 8, threshold: float = DUP_BLOCK_DIFF) -> bool:
    """True when two thumbnails are the same picture up to compression noise. Block-wise (not a global average or a
    pHash) so a changed caption line — a small part of the frame — always counts as different."""
    if a is None or b is None or a.shape != b.shape:
        return False
    d = abs(a - b)
    h, w = d.shape
    return float(d.reshape(h // block, block, w // block, block).mean(axis=(1, 3)).max()) < threshold


def dedupe_frames(paths: list[Path]) -> list[int]:
    """For each frame, the index of the frame whose OCR it can reuse: itself, or the earlier frame it is identical to."""
    src: list[int] = []
    rep, rep_img = -1, None
    for i, p in enumerate(paths):
        try:
            img = _thumb_gray(p)
        except Exception:  # noqa: BLE001 — unreadable thumbnail: just OCR it
            img = None
        if rep >= 0 and same_frame(rep_img, img):
            src.append(rep)
            continue
        rep, rep_img = i, img
        src.append(i)
    return src


def _conv3d_as_2d(conv):
    """TransNetV2's Conv3d layers are separable — (1,3,3) spatial or (3,1,1) dilated temporal — so each is exactly a
    Conv2d on a reshaped tensor. PyTorch has no fast conv3d on Apple CPUs/MPS; conv2d runs ~6x faster on MPS."""
    import torch
    import torch.nn.functional as F

    kt, kh, kw = conv.kernel_size
    spatial = kt == 1
    temporal = kh == kw == 1 and conv.padding[1:] == (0, 0)
    if not ((spatial and conv.dilation[1:] == (1, 1) and conv.padding[0] == 0) or temporal) or conv.groups != 1 \
            or conv.stride != (1, 1, 1) or conv.padding_mode != "zeros":
        return conv  # not a shape we can rewrite exactly: keep the original layer

    class Conv3dAs2d(torch.nn.Module):
        def __init__(self):
            super().__init__()
            w = conv.weight.detach()
            self.weight = torch.nn.Parameter(w[:, :, 0] if spatial else w[:, :, :, 0, 0].unsqueeze(-1), requires_grad=False)
            self.bias = conv.bias

        def forward(self, x):
            n, c, t, h, w = x.shape
            if spatial:
                y = F.conv2d(x.transpose(1, 2).reshape(n * t, c, h, w), self.weight, self.bias, padding=conv.padding[1:])
                return y.reshape(n, t, -1, h, w).transpose(1, 2)
            y = F.conv2d(x.reshape(n, c, t, h * w), self.weight, self.bias, padding=(conv.padding[0], 0),
                         dilation=(conv.dilation[0], 1))
            return y.reshape(n, -1, t, h, w)

    return Conv3dAs2d()


def _split_conv3d(model) -> None:
    import torch

    for module in list(model.modules()):
        for name, child in list(module.named_children()):
            if isinstance(child, torch.nn.Conv3d):
                setattr(module, name, _conv3d_as_2d(child))


def _best_torch_device(preference: str | None = None) -> str:
    from app.pipeline.devices import torch_device

    try:
        return torch_device(preference)
    except Exception:  # noqa: BLE001
        return "cpu"


def _wants_conv2d(device: str) -> bool:
    """The conv3d→conv2d rewrite pays off only where PyTorch's conv3d is a slow fallback: MPS and Apple CPUs."""
    return device == "mps" or sys.platform == "darwin"


class TransNetShotDetector:
    _models: dict = {}  # rewritten (conv2d) or stock -> the loaded model, shared by every detector in the process
    _lock = Lock()

    def __init__(self, device: str | None = None):
        self.device = device  # None / "auto" = best available (pipeline.steps.visual.device)

    def _load(self, conv2d: bool = True):
        with self._lock:
            if conv2d not in TransNetShotDetector._models:
                from transnetv2_pytorch import TransNetV2

                model = TransNetV2(device="cpu")
                model.eval()
                if conv2d:
                    _split_conv3d(model)
                TransNetShotDetector._models[conv2d] = model
        return TransNetShotDetector._models[conv2d]

    def _predict(self, model, frames, device: str):
        import torch

        if str(model.device) != device:
            model.to(device)
            model.device = torch.device(device)
        with torch.no_grad():
            single, _ = model.predict_frames(torch.from_numpy(frames.copy()).to(device), quiet=True)
        return single.cpu().numpy()

    def detect(self, video: Path) -> list[tuple[float, float]]:
        import numpy as np

        fps_out = subprocess.run(["ffprobe", "-v", "error", "-select_streams", "v:0", "-show_entries",
                                  "stream=avg_frame_rate", "-of", "default=nw=1:nk=1", str(video)],
                                 capture_output=True, text=True, check=True).stdout.strip()
        num, _, den = fps_out.partition("/")
        fps = float(num) / float(den or 1) if float(den or 1) else 25.0
        raw = subprocess.run(["ffmpeg", "-loglevel", "error", "-i", str(video), "-f", "rawvideo", "-pix_fmt", "rgb24",
                              "-s", "48x27", "pipe:"], capture_output=True, check=True).stdout
        frames = np.frombuffer(raw, np.uint8).reshape([-1, 27, 48, 3])
        if len(frames) == 0:
            return [(0.0, duration(video))]
        device = _best_torch_device(self.device)
        model = self._load(_wants_conv2d(device))
        with self._lock:
            try:
                single = self._predict(model, frames, device)
            except Exception:  # noqa: BLE001 — a GPU hiccup must not fail the item: same model on the CPU
                if device == "cpu":
                    raise
                log.warning("shot detection on %s failed; retrying on cpu", device, exc_info=True)
                single = self._predict(model, frames, "cpu")
        scenes = model.predictions_to_scenes(single)
        return [(float(s) / fps, float(e + 1) / fps) for s, e in scenes]


class EasyOcrEngine:
    _readers: dict = {}
    _lock = Lock()

    def __init__(self, languages: list[str], min_confidence: float = 0.4, device: str | None = None):
        self.languages, self.min_confidence, self.device = languages, min_confidence, device

    def read(self, image: Path) -> list[str]:
        import easyocr

        device = _best_torch_device(self.device)  # MPS: same text, ~2x faster than the CPU
        key = (tuple(self.languages), device)
        with self._lock:
            if key not in self._readers:
                from app.model_warmup import model_lock

                with model_lock("easyocr"):  # the worker's warm-up may be downloading these very files
                    self._readers[key] = easyocr.Reader(list(self.languages), gpu=False if device == "cpu" else device,
                                                        verbose=False)
            results = self._readers[key].readtext(str(image), detail=1, paragraph=False)
        results.sort(key=lambda r: (min(p[1] for p in r[0]), min(p[0] for p in r[0])))  # top-to-bottom, left-to-right
        return [text for _, text, conf in results if conf >= self.min_confidence and text.strip()]


_DEVANAGARI_LETTER = re.compile(r"[\u0904-\u0939\u0958-\u0961]")


def is_devanagari_line(line: str) -> bool:
    """True when the line has real Devanagari letters (not just digits EasyOCR misreads in English text)."""
    return len(_DEVANAGARI_LETTER.findall(line)) >= 2


def _aspect(box) -> float:
    """Width / height of a RapidOCR text box (4 corner points)."""
    xs, ys = [p[0] for p in box], [p[1] for p in box]
    return (max(xs) - min(xs)) / max(1.0, max(ys) - min(ys))


class RapidOcrEngine:
    """PaddleOCR models via ONNX (RapidOCR): accurate and fast for Latin text."""

    _engine = None
    _lock = Lock()

    def read_scored(self, image: Path) -> list[tuple[str, float, float]]:
        from rapidocr_onnxruntime import RapidOCR

        with self._lock:
            if RapidOcrEngine._engine is None:
                RapidOcrEngine._engine = RapidOCR()
        # No lock around the call: ONNX Runtime sessions are thread-safe and RapidOCR keeps no per-call state when
        # called without kwargs, so several frames can be read at once (~1.7x throughput, identical text).
        res, _ = RapidOcrEngine._engine(str(image))
        return [(t, float(c), _aspect(box)) for box, t, c in (res or []) if t.strip()]


class HybridOcr:
    """RapidOCR (PaddleOCR models) for Latin text; EasyOCR's Hindi model only for reels that show Devanagari.

    Measured on the owner's reels: RapidOCR is ~9x faster and reads English cleanly, but returns nothing or CJK
    gibberish for Hindi; EasyOCR's Hindi model reads Devanagari but garbles English digits ("२x").
    """

    _CJK = re.compile(r"[\u3040-\u30ff\u4e00-\u9fff]")
    # RapidOCR reads UI glyphs as single CJK characters (☰ menu → 三, ✳ sparkle → 米, arrows → 个) in a square-ish box;
    # Devanagari words come out as CJK too, but in a wide box ('哭' at 2.6:1). Measured on the owner's reels: glyphs
    # alone sent EasyOCR over 15-18 of 40 frames of screen-recording/explainer reels, and never found Devanagari.
    GLYPH_MAX_ASPECT = 1.5

    def __init__(self, rapid=None, easy=None, min_conf: float = 0.85, workers: int = RAPID_WORKERS):
        self.rapid, self.easy, self.min_conf, self.workers = rapid or RapidOcrEngine(), easy, min_conf, workers
        self.hindi = False

    @staticmethod
    def _sample(images: list) -> list:
        step = max(1, len(images) // 3)
        return images[::step][:3]

    def _sample_hindi(self, images: list, cache: dict) -> bool:
        """EasyOCR on 3 frames spread over the reel; True as soon as one shows Devanagari."""
        for img in self._sample(images):
            lines = self.easy.read(img)
            cache[str(img)] = lines
            if any(is_devanagari_line(l) for l in lines):
                return True
        return False

    def prepare(self, images: list[Path]) -> None:
        """Per reel: sample 3 frames with EasyOCR; if any show Devanagari, read Hindi on every frame."""
        self._easy_cache: dict = {}
        self.hindi = False if self.easy is None or not images else self._sample_hindi(images, self._easy_cache)

    def _is_glyph(self, item: tuple) -> bool:
        text = re.sub(r"\s+", "", item[0])
        return len(item) > 2 and len(text) == 1 and item[2] < self.GLYPH_MAX_ASPECT

    def _unsure(self, scored: list[tuple]) -> bool:
        """An unreadable script (RapidOCR turns Devanagari into CJK gibberish), not just blurry text or a menu icon.
        Items are (text, confidence) or (text, confidence, box width/height)."""
        return any(it[1] < 0.5 or (self._CJK.search(it[0]) and not self._is_glyph(it)) for it in scored)

    def _combine(self, image, scored: list[tuple], cache: dict) -> list[str]:
        lines = [it[0] for it in scored if it[1] >= self.min_conf and not self._CJK.search(it[0])]
        if self.easy is not None and (self.hindi or self._unsure(scored)):
            try:
                easy_lines = cache.pop(str(image)) if str(image) in cache else self.easy.read(image)
            except Exception:  # noqa: BLE001 — losing Hindi lines on one frame beats failing the item
                log.warning("EasyOCR failed on %s", image, exc_info=True)
                easy_lines = []
            lines += [l for l in easy_lines if is_devanagari_line(l)]
        return lines

    def read(self, image: Path) -> list[str]:
        return self._combine(image, self.rapid.read_scored(image), getattr(self, "_easy_cache", {}))

    def read_many(self, images: list[Path]) -> list[list[str]]:
        """prepare + read for a whole reel, faster: RapidOCR reads several frames at once on the CPU while EasyOCR's
        Hindi sampling runs alongside (on the GPU when there is one). Same lines as prepare() then read() per frame."""
        self._easy_cache, self.hindi = {}, False
        if not images:
            return []
        with ThreadPoolExecutor(1) as side, ThreadPoolExecutor(max(1, self.workers)) as pool:
            sampling = side.submit(self._sample_hindi, images, self._easy_cache) if self.easy is not None else None
            scored = list(pool.map(self.rapid.read_scored, images))
            if sampling is not None:
                try:
                    self.hindi = sampling.result()
                except Exception:  # noqa: BLE001 — Hindi sampling is a bonus; English text still comes through
                    log.warning("EasyOCR Hindi sampling failed", exc_info=True)
        return [self._combine(img, sc, self._easy_cache) for img, sc in zip(images, scored)]


def _phash(path: Path):
    import imagehash
    from PIL import Image

    with Image.open(path) as im:
        return imagehash.phash(im)


def _to_jpeg(src: Path, out: Path) -> Path | None:
    from PIL import Image, ImageOps

    try:
        import pillow_heif

        pillow_heif.register_heif_opener()
    except ImportError:
        pass
    try:
        with Image.open(src) as im:
            im = ImageOps.exif_transpose(im).convert("RGB")
            im.thumbnail((1600, 1600 * 4))  # keep tall screenshots readable
            im.save(out, "JPEG", quality=88)
        return out
    except Exception:  # noqa: BLE001 — unreadable image is skipped, not fatal
        return None


def _thumb_from(image: Path, out: Path) -> None:
    from PIL import Image

    with Image.open(image) as im:
        im = im.convert("RGB")
        im.thumbnail((360, 640))
        im.save(out, "JPEG", quality=80)


def ocr_frames(ocr: OcrEngine, paths: list[Path]) -> list[list[str]]:
    """Lines for every frame. Frames identical to the one before reuse its lines instead of being read again."""
    src = dedupe_frames(paths)
    uniq = sorted(set(src))
    if hasattr(ocr, "read_many"):
        read = ocr.read_many([paths[i] for i in uniq])
    else:
        if hasattr(ocr, "prepare"):
            ocr.prepare([paths[i] for i in uniq])
        read = [ocr.read(paths[i]) for i in uniq]
    by_index = dict(zip(uniq, read))
    return [list(by_index[s]) for s in src]


@dataclass
class VisualResult:
    """What visual_compute found, for visual_apply to write onto the item."""
    lines: list[list[str]]                  # OCR lines of every candidate frame
    shots: list[tuple[float, float]]
    kept: int                               # frames written to frames/
    thumb: Path | None = None               # a thumbnail made from the first image (when the item had none)


def visual_inputs(reel: Reel, storage: Storage, max_frames: int = 10) -> dict:
    """Plain values for visual_compute, read from the item on the job thread (the compute itself never touches the
    database, so it can run on the side lane)."""
    return {"d": storage.reel_dir(reel.id),
            "video": storage.absolute(reel.video_path) if reel.video_path else None,
            "images": [storage.absolute(rel) for rel in (reel.images or [])[:max_frames]],
            "kind": reel.kind, "need_thumb": not reel.thumb_path, "max_frames": max_frames}


def visual_compute(d: Path, video: Path | None, images: list[Path], kind: str, need_thumb: bool, shots: ShotDetector,
                   ocr: OcrEngine, max_frames: int = 10) -> VisualResult:
    """Shots, candidate frames, OCR and the kept keyframes (files under d/frames). No database access."""
    work, frames_dir = d / "candidates", d / "frames"
    for p in (work, frames_dir):
        shutil.rmtree(p, ignore_errors=True)
        p.mkdir(parents=True)

    cands: list[Candidate] = []
    shot_list: list[tuple[float, float]] = []
    thumb = None
    if video is not None:
        shot_list = shots.detect(video) or [(0.0, duration(video))]
        extracted = extract_frames(video, candidate_times(shot_list), work)
        all_lines = ocr_frames(ocr, [p for _, p in extracted])
        for (t, path), lines in zip(extracted, all_lines):
            shot = next((n for n, (s, e) in enumerate(shot_list) if s <= t < e), len(shot_list) - 1)
            cands.append(Candidate(t=t, path=path, hash=_phash(path), lines=lines, shot=shot))
        kept = select_keyframes(cands, max_frames=max_frames)
    else:
        converted = [p for p in (_to_jpeg(src, work / f"c_{i:03d}.jpg") for i, src in enumerate(images[:max_frames]))
                     if p is not None]
        if kind == "image" and images and not converted:
            from app.pipeline.steps import UnreadableMedia  # an uploaded "image" that isn't one: fail, don't make junk

            raise UnreadableMedia("Couldn't open this image — the file may be damaged or not really an image. "
                                  "Delete it and upload the screenshot again.")
        for i, (path, lines) in enumerate(zip(converted, ocr_frames(ocr, converted))):
            cands.append(Candidate(t=float(i), path=path, hash=None, lines=lines, shot=i))
        kept = cands
        if kept and need_thumb:
            thumb = d / "thumb.jpg"
            _thumb_from(kept[0].path, thumb)

    meta = []
    for n, c in enumerate(kept):
        name = f"frame_{n:02d}.jpg"
        shutil.copy(c.path, frames_dir / name)
        meta.append({"file": name, "t": c.t, "shot": c.shot, "text": [_norm(l) for l in c.lines]})
    (frames_dir / "frames.json").write_text(json.dumps(meta, ensure_ascii=False, indent=1))
    shutil.rmtree(work, ignore_errors=True)
    return VisualResult(lines=[c.lines for c in cands], shots=shot_list, kept=len(kept), thumb=thumb)


def visual_apply(session: Session, reel: Reel, storage: Storage, res: VisualResult, long_video_s: float = 900) -> None:
    """Write what visual_compute found onto the item (job thread)."""
    d = storage.reel_dir(reel.id)
    if res.thumb is not None and not reel.thumb_path:
        reel.thumb_path = storage.relative(res.thumb)
    reel.frames_dir = storage.relative(d / "frames") if res.kept else None
    text = merge_lines(res.lines)
    if text or res.lines:
        reel.screen_text = text
    if res.shots:
        reel.features = {**(reel.features or {}), "shot_count": len(res.shots),
                         "shots": [[round(s, 2), round(e, 2)] for s, e in res.shots]}
    if reel.thumb_path and storage.absolute(reel.thumb_path).exists():
        from PIL import Image

        with Image.open(storage.absolute(reel.thumb_path)) as im:
            aspect = "portrait" if im.height > im.width else "landscape"
        reel.features = {**(reel.features or {}), "thumb_aspect": aspect}
    if reel.video_path and (reel.duration_s or 0) > long_video_s:
        storage.absolute(reel.video_path).unlink(missing_ok=True)  # long videos: keep frames + thumb, link out
        reel.video_path = None
    session.flush()


def visual_step(session: Session, reel: Reel, storage: Storage, shots: ShotDetector, ocr: OcrEngine,
                max_frames: int = 10, long_video_s: float = 900, pending=None) -> None:
    """`pending`: a Future of visual_compute started early on the side lane (VisualStep.begin); None = compute here."""
    res = pending.result() if pending is not None else visual_compute(
        **visual_inputs(reel, storage, max_frames), shots=shots, ocr=ocr)
    visual_apply(session, reel, storage, res, long_video_s)
