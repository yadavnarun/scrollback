"""YouTube subtitles: creator-made ones are more accurate than speech recognition and instant for long videos; for
long videos without them, YouTube's automatic captions save minutes of Whisper (pipeline.steps.fetch.
youtube_auto_captions_over_s)."""
import html
import re

_TS = re.compile(r"(\d+):(\d{2}):(\d{2})[.,](\d{3})\s*-->\s*(\d+):(\d{2}):(\d{2})[.,](\d{3})")


def _secs(h, m, s, ms) -> float:
    return round(int(h) * 3600 + int(m) * 60 + int(s) + int(ms) / 1000, 2)


def _clean(line: str) -> str:
    return html.unescape(re.sub(r"<[^>]+>", "", line)).strip()


def parse_vtt(text: str, auto: bool = False) -> list[dict]:
    """[{start, end, text}] from a WebVTT file. `auto`: YouTube's automatic captions, which roll — each cue repeats
    the line before it and adds the next — so only lines not seen in the previous cue are kept."""
    out: list[dict] = []
    if auto:
        return _parse_auto(text)
    for block in re.split(r"\n\s*\n", text.replace("\r", "")):
        lines = [l for l in block.strip().split("\n") if l.strip()]
        idx = next((i for i, l in enumerate(lines) if _TS.search(l)), None)
        if idx is None:
            continue
        m = _TS.search(lines[idx])
        start, end = _secs(*m.groups()[:4]), _secs(*m.groups()[4:])
        body = _clean(" ".join(lines[idx + 1:]))
        if not body:
            continue
        if out and out[-1]["text"] == body:  # rolling/auto captions repeat lines
            continue
        out.append({"start": start, "end": end, "text": body})
    return out


def _parse_auto(text: str) -> list[dict]:
    """Rolling automatic captions, cue by cue (a cue's first line is often a lone space, so blank lines don't separate
    cues here: timestamp lines do). Each line is kept once, at the cue that first shows it."""
    cues: list[tuple[re.Match, list[str]]] = []
    for line in text.replace("\r", "").split("\n"):
        if m := _TS.search(line):
            if cues and cues[-1][1] and cues[-1][1][-1].strip().isdigit():
                cues[-1][1].pop()  # a cue number belongs to the next cue, not the text
            cues.append((m, []))
        elif cues:
            cues[-1][1].append(line)
    out: list[dict] = []
    prev: list[str] = []
    for m, lines in cues:
        cue = [c for c in (_clean(l) for l in lines) if c]
        for line in cue:
            if line not in prev and (not out or out[-1]["text"] != line):
                out.append({"start": _secs(*m.groups()[:4]), "end": _secs(*m.groups()[4:]), "text": line})
        prev = cue or prev
    return out


def _vtt(tracks: list[dict]) -> dict | None:
    return next((f for f in tracks if f.get("ext") == "vtt" and f.get("url")), None)


def pick_caption_track(info: dict, allow_auto: bool = False) -> tuple[str, str, str] | None:
    """Best subtitle track as (language key, url, "manual" | "auto"): the creator's own, in the video's language first,
    then English. Automatic captions only when `allow_auto` (long videos) and there are no manual ones: our speech
    recognition is more accurate than YouTube's, but on an hour-long video it costs minutes; then only the track in
    the spoken language (YouTube's `<lang>-orig`, else `<lang>`), never its machine translations."""
    subs = info.get("subtitles") or {}
    lang = (info.get("language") or "").split("-")[0]
    keys = sorted(subs, key=lambda k: (not (lang and k.split("-")[0] == lang), k.split("-")[0] != "en", k))
    for key in keys:
        if vtt := _vtt(subs[key]):
            return key, vtt["url"], "manual"
    if not allow_auto:
        return None
    auto = info.get("automatic_captions") or {}
    origs = [k for k in auto if k.endswith("-orig")]
    wanted = ([f"{lang}-orig", lang] if lang else []) + origs[:1]
    for key in wanted:
        if key in auto and (vtt := _vtt(auto[key])):
            return key, vtt["url"], "auto"
    return None
