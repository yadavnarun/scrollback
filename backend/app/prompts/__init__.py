"""Every prompt Scrollback sends to an AI, as Jinja2 templates (`app/prompts/*.j2`).

`render("understand", **variables)` renders a template. A folder set in `prompts.dir` (scrollback.yaml) is searched
first, so a file there with the same name replaces the built-in one; includes (`{% include "…" %}`) are looked up the
same way, so you can override just `understand_instructions.j2` and keep the rest. Overrides are re-read when they
change (no restart). Templates render with StrictUndefined: a misspelt variable is an error, not empty text.

TEMPLATES documents each template and its variables (also shown in Settings › Pipeline and docs/configuration.md).
Whitespace: blocks trim their own line (`trim_blocks`, `lstrip_blocks`); trailing newlines of the result are dropped.
"""
from __future__ import annotations

from functools import lru_cache
from pathlib import Path

from jinja2 import ChoiceLoader, Environment, FileSystemLoader, StrictUndefined

BUILTIN_DIR = Path(__file__).resolve().parent

_SYSTEM = "System prompt (no variables)."
TEMPLATES: dict[str, dict] = {
    "understand_system": {"used_by": "understand", "description": _SYSTEM, "variables": {}},
    "understand_instructions": {
        "used_by": "understand", "description": "What to write for a save (title, summary, key points, topics, tags, …). Included by understand.j2.",
        "variables": {"max_key_points": "most key points to write (pipeline.steps.understand.max_key_points / _long)"}},
    "understand": {
        "used_by": "understand", "description": "The user prompt: instructions + everything known about the save.",
        "variables": {
            "max_key_points": "most key points for this save", "owner": "what the app learned about the owner ('' if nothing)",
            "kind": "kind of save (instagram, youtube, web, …)", "kind_label": "kind in words (\"YouTube video\")",
            "is_video": "true for Instagram/YouTube/TikTok", "source_title": "the original title or None",
            "existing_topics": "list of {name, count, description}", "corrections": "list of the owner's recent topic fixes (text)",
            "collections": "list of {name, description, examples: [titles]}", "existing_tags": "list of (tag, count)",
            "frame_names": "image file names in the working folder", "caption": "caption or None", "body_text": "article/post text",
            "screen_text": "OCR text", "segments": "list of {start, text} (timed transcript) or None",
            "transcript": "transcript in the spoken language", "transcript_en": "English transcript",
            "craft": "the craft step's 'how it's made' or None", "note": "the owner's note or None",
            "comments": "top comments under the post as text lines (optional; [] when there are none)",
            "feedback": "the checker's critique when re-writing, else None",
            "vault_contexts": "list of {name, context} of the shared vaults holding the save (optional; empty/undefined for a personal save)",
            "long_document": "for long documents summarised in parts: {parts, pages, page_unit, chars} (optional; undefined/None otherwise) — body_text then holds the opening and the notes on each part"}},
    "understand_part_system": {"used_by": "understand (long documents)", "description": _SYSTEM, "variables": {}},
    "understand_part": {
        "used_by": "understand (long documents)",
        "description": "Notes on one part of a long document (summarised part by part before the final write-up).",
        "variables": {"index": "this part's number (1-based)", "total": "how many parts", "where": "pages/slides/section it covers ('' if unknown)",
                      "title": "the document's title or None", "kind_label": "kind in words", "max_points": "most points per part",
                      "text": "the part's text (with [Page N] / [Slide N] markers when the document has pages)"}},
    "verify_system": {"used_by": "verify", "description": _SYSTEM, "variables": {}},
    "verify_instructions": {"used_by": "verify", "description": "How to fact-check notes. Included by verify.j2.", "variables": {}},
    "verify": {"used_by": "verify", "description": "The user prompt for the fact check.",
               "variables": {"sources": "dict of block name -> text (item, transcript, caption, …)", "notes": "the notes as text"}},
    "craft_system": {"used_by": "craft", "description": _SYSTEM, "variables": {}},
    "craft": {"used_by": "craft", "description": "How a video was made.",
              "variables": {"caption": "caption", "transcript": "transcript", "signals": "measured motion/rhythm text",
                            "sheets": "contact-sheet file names", "vocabulary": "list of (technique tag, count)",
                            "comments": "top comments as text lines (optional; [] when there are none)"}},
    "ask_plan_system": {"used_by": "Ask", "description": _SYSTEM, "variables": {}},
    "ask_plan": {"used_by": "Ask", "description": "Turn a question into search queries.",
                 "variables": {"question": "the question", "history": "list of {role, content}",
                               "conversation": "the history as 'role: text' lines"}},
    "ask_answer_system": {"used_by": "Ask", "description": "System prompt.",
                          "variables": {"vault_name": "the vault asked in (optional)",
                                        "vault_context": "that shared vault's context (optional; undefined/empty otherwise)"}},
    "ask_answer": {"used_by": "Ask", "description": "Answer from numbered sources.",
                   "variables": {"question": "the question", "sources": "list of {n, title, creator_handle, text}",
                                 "history": "list of {role, content}", "conversation": "the history as text",
                                 "owner": "what the app learned about the asker, or None"}},
    "connect_system": {"used_by": "connections", "description": _SYSTEM, "variables": {}},
    "connect": {"used_by": "connections", "description": "How a new save relates to earlier ones.",
                "variables": {"item": "{id, title, summary}", "neighbours": "list of {id, title, summary}"}},
    "synthesis_system": {"used_by": "topic summaries, weekly digest", "description": "System prompt.",
                         "variables": {"vault_name": "the shared vault written for (optional)",
                                       "vault_context": "its context (optional; undefined/empty otherwise)"}},
    "synthesis": {"used_by": "topic summaries, weekly digest", "description": "'What you know' about a topic / a week.",
                  "variables": {"topic": "topic name or digest label", "sources": "list of {n, title, text}"}},
    "research_plan_system": {"used_by": "Deeper", "description": _SYSTEM, "variables": {}},
    "research_plan": {"used_by": "Deeper", "description": "Pick what a save mentions that is worth looking up.",
                      "variables": {"item": "the save as text (title, summary, key points, transcript/text)",
                                    "max_nodes": "most picks", "parent": "{name, kind} when expanding a node, else None"}},
    "research_node_system": {"used_by": "Deeper", "description": _SYSTEM, "variables": {}},
    "research_node": {"used_by": "Deeper", "description": "A cited note about one thing, from web sources.",
                      "variables": {"seed": "{name, kind, mention}", "sources": "list of {title, url, text}"}},
    "themes_system": {"used_by": "themes", "description": _SYSTEM, "variables": {}},
    "themes": {"used_by": "themes", "description": "Name the clusters found in the library.",
               "variables": {"clusters": "list of {n, titles, tags, names}"}},
    "tag_merge_system": {"used_by": "tag tidy-up", "description": _SYSTEM, "variables": {}},
    "tag_merge": {"used_by": "tag tidy-up", "description": "Confirm which near-duplicate tags are the same idea.",
                  "variables": {"groups": "list of lists of {tag, n}"}},
    "tidy_system": {"used_by": "topic tidy-up", "description": _SYSTEM, "variables": {}},
    "tidy": {"used_by": "topic tidy-up", "description": "Suggest topic merges.", "variables": {"topics": "list of {name, count, description}"}},
    "creator_system": {"used_by": "creator analysis", "description": _SYSTEM, "variables": {}},
    "creator": {"used_by": "creator analysis", "description": "What works for a creator.",
                "variables": {"handle": "creator handle", "items": "list of {views, likes, comments, duration_s, format, hook, title}"}},
    "profile_system": {"used_by": "your profile", "description": _SYSTEM, "variables": {}},
    "profile_write": {"used_by": "your profile", "description": "Learn the owner's profile.", "variables": {"evidence": "behaviour summary text"}},
    "profile_condense": {"used_by": "your profile", "description": "Condense an edited profile.", "variables": {"profile": "the owner's markdown"}},
    "translate_query_system": {"used_by": "search", "description": _SYSTEM, "variables": {}},
    "translate_query": {"used_by": "search", "description": "Hinglish search query to English.", "variables": {"query": "the query"}},
    "repair_json": {"used_by": "every structured call", "description": "Retry after a reply that wasn't valid JSON.",
                    "variables": {"prompt": "the original prompt", "reply": "the invalid reply", "problem": "what was wrong"}},
}


@lru_cache(maxsize=8)
def _env(override_dir: str | None) -> Environment:
    loaders = [FileSystemLoader(override_dir)] if override_dir else []
    env = Environment(loader=ChoiceLoader(loaders + [FileSystemLoader(str(BUILTIN_DIR))]), undefined=StrictUndefined,
                      trim_blocks=True, lstrip_blocks=True, keep_trailing_newline=False, autoescape=False,
                      auto_reload=True)
    env.filters["pyrepr"] = repr
    return env


def override_dir() -> Path | None:
    from app.config import get_settings

    return get_settings().prompts.resolved_dir()


def render(name: str, **variables) -> str:
    """Render prompt template `name` (without .j2), preferring the prompts.dir override."""
    d = override_dir()
    return _env(str(d) if d else None).get_template(f"{name}.j2").render(**variables).rstrip("\n")


def catalog() -> list[dict]:
    """Every template with its variables and whether prompts.dir overrides it."""
    d = override_dir()
    out = []
    for name, meta in TEMPLATES.items():
        custom = d is not None and (d / f"{name}.j2").is_file()
        out.append({"name": name, "file": f"{name}.j2", "customized": custom, **meta,
                    "path": str((d / f"{name}.j2") if custom else BUILTIN_DIR / f"{name}.j2")})
    return out
