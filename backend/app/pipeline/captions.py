"""Creator-made subtitles (YouTube): more accurate than speech recognition and instant for long videos."""
import html
import re

_TS = re.compile(r"(\d+):(\d{2}):(\d{2})[.,](\d{3})\s*-->\s*(\d+):(\d{2}):(\d{2})[.,](\d{3})")


def _secs(h, m, s, ms) -> float:
    return round(int(h) * 3600 + int(m) * 60 + int(s) + int(ms) / 1000, 2)


def parse_vtt(text: str) -> list[dict]:
    out: list[dict] = []
    for block in re.split(r"\n\s*\n", text.replace("\r", "")):
        lines = [l for l in block.strip().split("\n") if l.strip()]
        idx = next((i for i, l in enumerate(lines) if _TS.search(l)), None)
        if idx is None:
            continue
        m = _TS.search(lines[idx])
        body = " ".join(lines[idx + 1:])
        body = html.unescape(re.sub(r"<[^>]+>", "", body)).strip()
        if not body:
            continue
        if out and out[-1]["text"] == body:  # rolling/auto captions repeat lines
            continue
        out.append({"start": _secs(*m.groups()[:4]), "end": _secs(*m.groups()[4:]), "text": body})
    return out


def pick_caption_track(info: dict) -> tuple[str, str, str] | None:
    """Best manual subtitle track: the video's own language first, then English. Auto-captions are skipped
    (our speech recognition is better than YouTube's automatic ones)."""
    subs = info.get("subtitles") or {}
    if not subs:
        return None
    lang = (info.get("language") or "").split("-")[0]
    keys = sorted(subs, key=lambda k: (not (lang and k.split("-")[0] == lang), k.split("-")[0] != "en", k))
    for key in keys:
        vtt = next((f for f in subs[key] if f.get("ext") == "vtt" and f.get("url")), None)
        if vtt:
            return key, vtt["url"], "manual"
    return None
