from sqlalchemy import func, select

from app.models import Reel, Topic
from app.pipeline.understand import NewTopic, ReelAnalysis, build_prompt, reel_schema, understand_step
from app.storage import Storage
from tests.fakes import FakeAnalyzer, analysis


def _reel(s, **kw):
    from app.models import UserNote

    fields = dict(transcript_original="", transcript_en="", caption="cap") | kw
    note = fields.pop("note", None)
    r = Reel(source_key=fields.pop("code", "U1"), url="u", **fields)
    if note:
        r.user_notes = [UserNote(note=note)]  # the owner's (tests/conftest.py)
    s.add(r); s.flush()
    return r


def test_maps_topic_case_insensitively(db_session, tmp_path):
    db_session.add(Topic(name="Psychology")); db_session.flush()
    r = _reel(db_session)
    understand_step(db_session, r, Storage(tmp_path), FakeAnalyzer())
    assert [t.name for t in r.topics] == ["Psychology"]
    assert db_session.scalar(select(func.count()).select_from(Topic)) == 1
    assert r.title == "Loss aversion in pricing" and r.tags == ["pricing", "loss aversion"]
    assert r.features["entities"] == ["Daniel Kahneman"]
    assert r.features["hook"].startswith("Why") and r.screen_text == "LOSS AVERSION"


def test_creates_new_topic_with_description(db_session, tmp_path):
    r = _reel(db_session)
    a = analysis(topics=["Content Creation"], new_topics=[NewTopic(name="Content Creation", description="Making content")])
    understand_step(db_session, r, Storage(tmp_path), FakeAnalyzer(a))
    t = db_session.scalar(select(Topic).where(Topic.name == "Content Creation"))
    assert t.description == "Making content" and r.topics == [t]


def test_caps_topics_at_two(db_session, tmp_path):
    r = _reel(db_session)
    understand_step(db_session, r, Storage(tmp_path), FakeAnalyzer(analysis(topics=["A", "B", "C", "D"])))
    assert len(r.topics) == 2


def test_reuses_existing_tag_spellings_and_passes_vocabulary(db_session, tmp_path):
    _reel(db_session, code="OLD", tags=["video hooks", "job search"])
    r = _reel(db_session, tags=["stale own tag"])
    fa = FakeAnalyzer(analysis(tags=["video hook", "Job-Search", "tips", "retention", "retention", "Perpetual Planet"],
                               entities=["Rolex"]))
    understand_step(db_session, r, Storage(tmp_path), fa)
    assert r.tags == ["video hooks", "job search", "retention"]
    assert r.features["entities"] == ["Rolex", "Perpetual Planet"]
    vocab = dict(fa.last_kwargs["existing_tags"])
    assert vocab == {"video hooks": 1, "job search": 1}  # the item's own old tags don't count


def test_prompt_lists_topic_counts_and_tags():
    p = build_prompt(frame_names=[], transcript="", transcript_en="", caption=None, note=None, screen_text="",
                     existing_topics=[{"name": "Careers", "description": "Jobs", "count": 4}], kind="web",
                     existing_tags=[("job search", 3)])
    assert "- Careers (4 items) — Jobs" in p and "job search (3)" in p


def test_allows_twelve_insights(db_session, tmp_path):
    r = _reel(db_session)
    understand_step(db_session, r, Storage(tmp_path), FakeAnalyzer(analysis(insights=[f"i{n}" for n in range(15)])))
    assert len(r.insights) == 12


def test_rerun_replaces_insights(db_session, tmp_path):
    r = _reel(db_session)
    st, fa = Storage(tmp_path), FakeAnalyzer()
    understand_step(db_session, r, st, fa)
    understand_step(db_session, r, st, fa)
    assert [i.text for i in r.insights] == [i.text for i in analysis().insights]
    assert [i.position for i in r.insights] == [0, 1]


def test_fills_english_transcript_for_non_english(db_session, tmp_path):
    r = _reel(db_session, transcript_original="yeh loss aversion hai", transcript_lang="hi")
    understand_step(db_session, r, Storage(tmp_path), FakeAnalyzer())
    assert r.transcript_en == "this is loss aversion"


def test_keeps_whisper_english_transcript(db_session, tmp_path):
    r = _reel(db_session, transcript_original="hello", transcript_lang="en")
    r.transcript_en = "hello"
    understand_step(db_session, r, Storage(tmp_path), FakeAnalyzer())
    assert r.transcript_en == "hello"


def test_passes_inputs_and_frames(db_session, tmp_path):
    db_session.add(Topic(name="History")); db_session.flush()
    st = Storage(tmp_path)
    r = _reel(db_session, note="roman roads", transcript_original="namaste", screen_text="OCR TEXT")
    frames = st.reel_dir(r.id) / "frames"
    frames.mkdir()
    (frames / "frame_00.jpg").write_bytes(b"x")
    r.frames_dir = st.relative(frames)
    fa = FakeAnalyzer()
    understand_step(db_session, r, st, fa)
    kw = fa.last_kwargs
    assert kw["existing_topics"] == [{"name": "History", "description": None, "count": 0}] and kw["note"] == "roman roads"
    assert kw["transcript"] == "namaste" and kw["screen_text"] == "OCR TEXT"
    assert kw["kind"] == "instagram" and kw["body_text"] == "" and kw["source_title"] is None
    assert [p.name for p in kw["frames"]] == ["frame_00.jpg"]


def test_build_prompt_contains_inputs():
    text = build_prompt(frame_names=["frame_00.jpg"], transcript="namaste", transcript_en="", caption="cap",
                        note="my note", screen_text="OCR",
                        existing_topics=[{"name": "History", "description": "Past events"}, {"name": "Psychology", "description": None}],
                        kind="reddit", source_title="Why did Rome fall?", body_text="Top comments: plague")
    for needle in ["frame_00.jpg", "namaste", "cap", "my note", "OCR", "History — Past events", "Psychology",
                   "Reddit post", "Why did Rome fall?", "Top comments: plague"]:
        assert needle in text


def test_build_prompt_text_item_does_not_mention_speech():
    text = build_prompt(frame_names=[], transcript="", transcript_en="", caption=None, note=None, screen_text="",
                        existing_topics=[], kind="web", source_title="T", body_text="article body")
    assert "no speech" not in text.lower() and "article body" in text


def test_long_content_allows_more_insights():
    long = build_prompt(frame_names=[], transcript="", transcript_en="", caption=None, note=None, screen_text="",
                        existing_topics=[], kind="web", source_title="T", body_text="x " * 3000)
    assert "1-12 discrete" in long


def test_build_prompt_without_speech_says_so():
    text = build_prompt(frame_names=[], transcript="", transcript_en="", caption=None, note=None,
                        screen_text="", existing_topics=[], kind="instagram")
    assert "no speech" in text.lower() and "1-8 discrete" in text


def test_schema_is_closed_and_inlined():
    schema = reel_schema()
    assert "$defs" not in str(schema) and "$ref" not in str(schema)
    assert schema["additionalProperties"] is False
    assert schema["properties"]["features"]["additionalProperties"] is False
    ReelAnalysis.model_validate(analysis().model_dump())


def test_empty_topics_are_removed_after_reassignment(db_session, tmp_path):
    old = Topic(name="Online Video History")
    db_session.add(old); db_session.flush()
    r = _reel(db_session)
    r.topics = [old]; db_session.flush()
    understand_step(db_session, r, Storage(tmp_path), FakeAnalyzer(analysis(topics=["Content Creation"],
                    new_topics=[NewTopic(name="Content Creation", description="Making content")])))
    assert db_session.scalar(select(Topic).where(Topic.name == "Online Video History")) is None


def test_topic_still_used_elsewhere_is_kept(db_session, tmp_path):
    keep = Topic(name="History")
    db_session.add(keep); db_session.flush()
    other = _reel(db_session, code="U9"); other.topics = [keep]
    r = _reel(db_session); r.topics = [keep]; db_session.flush()
    understand_step(db_session, r, Storage(tmp_path), FakeAnalyzer())
    assert db_session.scalar(select(Topic).where(Topic.name == "History")) is not None


# ---------- carry-over matching (RapidFuzz; audit: hand-rolled SequenceMatcher+Jaccard at 0.55) ----------

import pytest  # noqa: E402

REWORDED = [  # one insight, re-written by a later understand run
    ("Losses feel about twice as strong as equal gains.",
     "Losing something feels roughly twice as bad as gaining the same thing feels good."),
    ("Frame discounts as avoiding a loss.", "Present a discount as a way to avoid losing money, not as a gain."),
    ("Anchor with a higher price first.", "Show a higher anchor price first so the real price looks cheaper."),
    ("Use a decoy option to steer buyers toward the premium plan", "A decoy option steers buyers toward the premium plan"),
    ("Cold showers raise dopamine levels by up to 250%", "Cold showers can raise dopamine by up to 250%"),
    ("The rule of 72: divide 72 by the interest rate to estimate years to double.",
     "Divide 72 by the annual return to estimate how many years money takes to double (rule of 72)."),
    ("A J-cut lets the next shot's audio start before its video.",
     "In a J-cut the audio of the next clip begins before the picture cuts."),
    ("Salt pasta water so it tastes like the sea.", "Pasta water should be salted until it tastes like seawater."),
    ("Hook viewers in the first 3 seconds with a bold claim.",
     "Open with a bold claim in the first three seconds to hook viewers."),
    ("Zone 2 cardio is exercise where you can still hold a conversation.",
     "Zone 2 training means working out at an intensity where you can still talk."),
    ("Anchor with a higher price first", "Anchor with a higher price first, then reveal the discount at checkout"),
]
CLEARLY_DIFFERENT = [  # different points (some of one item) that must never be taken for each other
    ("Anchor with a higher price first", "Frame discounts as avoiding a loss"),
    ("Losses feel about twice as strong as equal gains.", "Frame discounts as avoiding a loss."),
    ("Hook viewers in the first 3 seconds with a bold claim.", "End the video with a question to drive comments."),
    ("Zone 2 cardio is exercise where you can still hold a conversation.", "Zone 2 cardio improves mitochondrial efficiency."),
    ("The rule of 72: divide 72 by the interest rate to estimate years to double.",
     "At 10% interest money doubles in about 7 years."),
    ("Something the new run dropped entirely about tax brackets.", "A brand-new point about sleep hygiene."),
    ("Frame discounts as avoiding a loss.", "Show a higher anchor price first so the real price looks cheaper."),
    ("Use a decoy option to steer buyers toward the premium plan", "Losses feel about twice as strong as equal gains."),
    ("", "Anything"),
]
NEAR = [  # different points that share most of their words: told apart by the one-to-one matching, not the score
    ("Use a decoy option to steer buyers toward the premium plan",
     "Price the premium plan close to the decoy to make it look like a bargain"),
    ("Cold showers raise dopamine levels by up to 250%", "Cold showers raise norepinephrine, which sharpens focus"),
    ("Press Cmd+Shift+4 to screenshot a region on a Mac", "Press Cmd+Shift+5 to record the screen on a Mac"),
    ("Salt pasta water so it tastes like the sea.", "Add starchy pasta water to the sauce to make it glossy."),
]


@pytest.mark.parametrize("a,b", REWORDED)
def test_reworded_insight_keeps_its_card(a, b):
    from app.pipeline.understand import CARRY_OVER_SIMILARITY, carry_similarity
    assert carry_similarity(a, b) >= CARRY_OVER_SIMILARITY


@pytest.mark.parametrize("a,b", CLEARLY_DIFFERENT)
def test_different_point_does_not_inherit_a_card(a, b):
    from app.pipeline.understand import CARRY_OVER_SIMILARITY, carry_similarity
    assert carry_similarity(a, b) < CARRY_OVER_SIMILARITY


def test_wratio_pathology_is_avoided():
    """WRatio scores any two different-length texts sharing one word ("new") at 0.85."""
    from app.pipeline.understand import carry_similarity
    assert carry_similarity("Something the new run dropped entirely about tax brackets.",
                            "A brand-new point about sleep hygiene.") < 0.5


def test_similar_points_pair_with_their_own_rewording():
    from app.pipeline.understand import match_insights
    for a, b in NEAR:
        ra = next((r for o, r in REWORDED if o == a), None)
        old = [a, b]
        new = [b + " (reworded slightly)", ra or a.replace(" a ", " the ")]
        assert match_insights(old, new) == {0: 1, 1: 0}


def test_match_insights_pairs_each_rewording_with_its_original():
    from app.pipeline.understand import match_insights
    old = [a for a, _ in REWORDED[:4]] + ["Something the new run dropped entirely about tax brackets."]
    new = [b for _, b in reversed(REWORDED[:4])] + ["A brand-new point about sleep hygiene."]
    assert match_insights(old, new) == {0: 3, 1: 2, 2: 1, 3: 0}
