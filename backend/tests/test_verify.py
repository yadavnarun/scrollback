from datetime import datetime, timedelta, timezone

import pytest

from app.models import Reel, ReviewCard
from app.pipeline.steps import process_reel
from app.pipeline.understand import build_prompt, understand_step
from app.pipeline.verify import InsightCheck, QualityCheck, check_schema, needs_retry, verify_step
from app.storage import Storage
from tests.fakes import FakeAnalyzer, analysis, make_deps

TRANSCRIPT = ("Losses feel about twice as strong as equal gains. So frame your discount as avoiding a loss. "
              "Also anchor with a higher price first.")


def qc(verdicts, score=90, critique="", **flags):
    return QualityCheck(
        insights=[InsightCheck(index=n, supported=v, specific="no" if v == "vague" else "yes",
                               issue="" if v == "yes" else f"problem {n}")
                  for n, v in enumerate(verdicts)],
        title_ok=flags.get("title_ok", True), summary_ok=flags.get("summary_ok", True),
        tags_ok=flags.get("tags_ok", True), score=score, critique=critique)


class FakeChecker:
    def __init__(self, *results):
        self.results, self.calls, self.notes = list(results), 0, []

    def check(self, *, sources, notes):
        self.calls += 1
        self.notes.append(notes)
        r = self.results.pop(0)
        if isinstance(r, Exception):
            raise r
        return r


THREE = ["Losses feel about twice as strong as equal gains.", "Frame discounts as avoiding a loss.",
         "Anchor with a higher price first."]


def _ready(s, tmp_path, insights=THREE, key="V1"):
    r = Reel(source_key=key, url=f"https://www.instagram.com/reel/{key}/", status="processing",
             transcript_original=TRANSCRIPT, transcript_lang="en")
    s.add(r); s.flush()
    understand_step(s, r, Storage(tmp_path), FakeAnalyzer(analysis(insights=insights)))
    s.flush()
    return r


def test_schema_is_strict():
    sc = check_schema()
    assert sc["additionalProperties"] is False and set(sc["required"]) == set(sc["properties"])
    assert sc["properties"]["insights"]["items"]["properties"]["supported"]["enum"] == ["yes", "partly", "no", "visual"]


def test_feedback_block_in_prompt():
    p = build_prompt(frame_names=[], transcript="t", transcript_en="", caption=None, note=None, screen_text="",
                     existing_topics=[], feedback="Insight 2 invents a number.")
    assert "<reviewer_feedback>" in p and "invents a number" in p and "only state what the sources support" in p
    assert "<reviewer_feedback>" not in build_prompt(frame_names=[], transcript="t", transcript_en="", caption=None,
                                                     note=None, screen_text="", existing_topics=[])


def test_drops_unsupported_without_retry(db_session, tmp_path):
    r = _ready(db_session, tmp_path, insights=THREE + ["Price ends in 9 feel cheaper."])
    analyzer = FakeAnalyzer()
    checker = FakeChecker(qc(["yes", "no", "yes", "yes"], score=88))  # 25% unsupported, score fine: no retry
    verify_step(db_session, r, Storage(tmp_path), checker, analyzer)
    assert [i.text for i in r.insights] == [THREE[0], THREE[2], "Price ends in 9 feel cheaper."]
    assert [i.position for i in r.insights] == [0, 1, 2]
    q = r.features["quality"]
    assert q["score"] == 88 and q["dropped"] == 1 and q["retried"] is False and q["checked_at"]
    assert analyzer.calls == 0 and checker.calls == 1
    assert "Insights:" in checker.notes[0] and "[1] Frame discounts" in checker.notes[0]


def test_never_drops_all(db_session, tmp_path):
    r = _ready(db_session, tmp_path)
    verify_step(db_session, r, Storage(tmp_path), FakeChecker(qc(["no", "no", "no"], score=30)), None)
    assert len(r.insights) == 3 and r.features["quality"]["dropped"] == 0


def test_needs_retry_rules():
    # audit: verify re-ran the costly `understand` on 3 of 5 items (~25 s each) for problems fixed in place
    assert needs_retry(qc(["yes", "yes", "yes"], score=54), 3)  # misleading notes: re-write
    assert not needs_retry(qc(["yes", "yes", "yes"], score=69), 3)  # minor problems: fixed in place
    assert needs_retry(qc(["yes", "no", "no"], score=95), 3)  # 2/3 invented
    assert not needs_retry(qc(["yes", "vague", "vague"], score=95), 3)  # vague ones are just trimmed
    assert not needs_retry(qc(["yes", "yes", "yes", "no"], score=95), 4)  # 25% bad


def test_retry_once_with_feedback_and_keeps_better(db_session, tmp_path):
    r = _ready(db_session, tmp_path)
    better = analysis(title="Losses loom larger than gains", insights=THREE[:2])
    analyzer = FakeAnalyzer(better)
    checker = FakeChecker(qc(["yes", "no", "no"], score=50, critique="Two insights are invented."),
                          qc(["yes", "yes"], score=85))
    verify_step(db_session, r, Storage(tmp_path), checker, analyzer)
    assert analyzer.calls == 1 and checker.calls == 2
    fb = analyzer.last_kwargs["feedback"]
    assert "Two insights are invented." in fb and "Anchor with a higher price first." in fb
    assert r.title == "Losses loom larger than gains" and len(r.insights) == 2
    assert r.features["quality"]["retried"] is True and r.features["quality"]["score"] == 85


def test_retry_worse_keeps_first_draft(db_session, tmp_path):
    r = _ready(db_session, tmp_path)
    analyzer = FakeAnalyzer(analysis(title="Worse title", insights=["Something vague."]))
    checker = FakeChecker(qc(["yes", "yes", "partly"], score=50), qc(["no"], score=40))
    verify_step(db_session, r, Storage(tmp_path), checker, analyzer)
    db_session.flush()
    assert r.title == "Loss aversion in pricing" and [i.text for i in r.insights] == THREE
    q = r.features["quality"]
    assert q["score"] == 50 and q["retried"] is True and q["dropped"] == 0
    assert analyzer.calls == 1  # only one retry, ever


def test_never_fails(db_session, tmp_path):
    r = _ready(db_session, tmp_path)
    db_session.commit()  # in the pipeline, understand's work is committed before verify runs
    verify_step(db_session, r, Storage(tmp_path), FakeChecker(RuntimeError("claude down")), FakeAnalyzer())
    r = db_session.get(Reel, r.id)
    assert len(r.insights) == 3 and "quality" not in (r.features or {})


def test_retry_error_keeps_first_draft(db_session, tmp_path):
    r = _ready(db_session, tmp_path)
    checker = FakeChecker(qc(["yes", "yes", "yes"], score=50))
    verify_step(db_session, r, Storage(tmp_path), checker, FakeAnalyzer(error=RuntimeError("boom")))
    assert [i.text for i in r.insights] == THREE
    assert r.features["quality"]["score"] == 50 and r.features["quality"]["retried"] is False


def test_skips_without_sources_or_checker(db_session, tmp_path):
    r = _ready(db_session, tmp_path)
    verify_step(db_session, r, Storage(tmp_path), None, None)
    r.transcript_original = ""
    checker = FakeChecker()
    verify_step(db_session, r, Storage(tmp_path), checker, None)
    assert checker.calls == 0 and "quality" not in (r.features or {})


def _review(insight):
    if not insight.cards:
        insight.cards = [ReviewCard()]
    c = insight.cards[0]
    c.reps, c.interval_days = 3, 6
    c.last_reviewed_at = datetime.now(timezone.utc) - timedelta(days=2)
    c.due_at = datetime.now(timezone.utc) + timedelta(days=4)


def test_reviewed_insight_is_never_dropped(db_session, tmp_path):
    r = _ready(db_session, tmp_path)
    _review(r.insights[1])
    db_session.flush()
    verify_step(db_session, r, Storage(tmp_path), FakeChecker(qc(["yes", "no", "no"], score=80)), None)
    assert [i.text for i in r.insights] == THREE[:2] and r.insights[1].cards[0].reps == 3
    assert r.features["quality"]["dropped"] == 1


def test_retry_preserves_review_history(db_session, tmp_path):
    r = _ready(db_session, tmp_path)
    _review(r.insights[2])  # reviewed card on an insight the retry won't reproduce
    _review(r.insights[0])  # and one the retry rewords slightly (carried over by understand_step)
    db_session.flush()
    retry = analysis(title="Better", insights=["Losses feel roughly twice as strong as equal gains.",
                                               "Discount framing works best as loss avoidance."])
    checker = FakeChecker(qc(["yes", "no", "yes"], score=40), qc(["yes", "yes", "yes"], score=90))
    verify_step(db_session, r, Storage(tmp_path), checker, FakeAnalyzer(retry))
    db_session.flush()
    assert r.title == "Better"
    reviewed = {i.text: i.cards[0].reps for i in r.insights if i.cards and i.cards[0].reps}
    assert reviewed == {"Losses feel roughly twice as strong as equal gains.": 3, THREE[2]: 3}


def test_pipeline_runs_verify(db_session, tmp_path):
    r = Reel(source_key="VP", url="https://www.instagram.com/reel/VP/", status="queued", current_step="fetch")
    db_session.add(r); db_session.flush()
    checker = FakeChecker(qc(["yes", "yes"], score=92))
    process_reel(db_session, r.id, make_deps(tmp_path, verifier=checker))
    db_session.refresh(r)
    assert r.status == "ready" and r.features["quality"]["score"] == 92 and checker.calls == 1


def _notes(texts, importance="supporting"):
    from app.models import Insight
    r = Reel(source_key="T", url="u")
    r.insights = [Insight(position=n, text=t, importance=importance) for n, t in enumerate(texts)]
    return r


def test_vague_points_trimmed_only_while_three_remain():
    from app.pipeline.verify import drop_unsupported
    r = _notes(["A concrete point about anchoring prices", "The creator shares tips", "Frame discounts as loss",
                "This is important", "Use a decoy option to steer choices"])
    assert drop_unsupported(r, qc(["yes", "vague", "yes", "vague", "yes"])) == 2
    assert [i.text for i in r.insights] == ["A concrete point about anchoring prices", "Frame discounts as loss",
                                           "Use a decoy option to steer choices"]
    r = _notes(["Good point one about pricing", "The creator shares tips", "Another good point on framing"])
    assert drop_unsupported(r, qc(["yes", "vague", "yes"])) == 0   # would leave fewer than 3


def test_near_duplicates_are_merged_keeping_the_first():
    from app.pipeline.verify import DUP_SIMILARITY, drop_unsupported, similarity
    a = "Losses feel about twice as strong as equivalent gains in pricing"
    b = "Losses feel about twice as strong as gains in pricing decisions"
    assert similarity(a, b) >= DUP_SIMILARITY
    r = _notes([a, "Anchor with a higher price first", b, "Frame discounts as avoiding a loss"])
    assert drop_unsupported(r, qc(["yes"] * 4)) == 1
    assert [i.text for i in r.insights] == [a, "Anchor with a higher price first", "Frame discounts as avoiding a loss"]


@pytest.mark.parametrize("a,b", [
    ("Anchor with a higher price first so the real price looks cheaper",
     "Show a higher anchor price first so the real price looks cheap"),           # reordered + reworded
    ("Use a decoy option to steer buyers toward the premium plan",
     "A decoy option steers buyers toward the premium plan"),
    ("Cold showers raise dopamine levels by up to 250%", "Cold showers can raise dopamine by up to 250%"),
])
def test_similarity_flags_rewordings(a, b):
    from app.pipeline.verify import DUP_SIMILARITY, similarity
    assert similarity(a, b) >= DUP_SIMILARITY


@pytest.mark.parametrize("a,b", [
    ("Anchor with a higher price first", "Frame discounts as avoiding a loss"),
    ("Good point one about pricing", "Another good point on framing"),
    ("Use a decoy option to steer buyers toward the premium plan",
     "Price the premium plan close to the decoy to make it look like a bargain"),  # same topic, different point
    ("Cold showers raise dopamine levels by up to 250%", "Cold showers raise norepinephrine, which sharpens focus"),
    ("Press Cmd+Shift+4 to screenshot a region on a Mac", "Press Cmd+Shift+5 to record the screen on a Mac"),
    ("Anchor with a higher price first", "Anchor with a higher price first, then reveal the discount at checkout"),
    ("", "Anything"),
])
def test_similarity_keeps_distinct_points(a, b):
    from app.pipeline.verify import DUP_SIMILARITY, similarity
    assert similarity(a, b) < DUP_SIMILARITY


def test_checker_sees_where_the_item_came_from(db_session, tmp_path):
    """Audit: HN item scored 72 with "the sources never mention Hacker News… attribute it to the dhouston handle"."""
    from app.models import Creator
    from app.pipeline.verify import source_blocks

    r = _ready(db_session, tmp_path, key="V9")
    r.kind, r.url = "hn", "https://news.ycombinator.com/item?id=8863"
    r.creator = Creator(platform="hn", handle="dhouston", display_name="Drew Houston")
    r.posted_at = datetime(2007, 4, 4, tzinfo=timezone.utc)
    db_session.flush()
    item = source_blocks(r)["item"]
    assert "Hacker News" in item and "news.ycombinator.com/item?id=8863" in item and "@dhouston (Drew Houston)" in item
    assert "2007-04-04" in item
    checker = FakeChecker(qc(["yes", "yes", "yes"], score=90))
    verify_step(db_session, r, Storage(tmp_path), checker, FakeAnalyzer())
    assert checker.calls == 1


def test_item_facts_alone_are_not_enough_to_check(db_session, tmp_path):
    r = Reel(source_key="V10", url="https://example.com/a-very-long-url-that-is-not-content/" + "x" * 80,
             kind="web", status="processing")
    db_session.add(r); db_session.flush()
    understand_step(db_session, r, Storage(tmp_path), FakeAnalyzer(analysis(insights=THREE)))
    checker = FakeChecker(qc(["yes"] * 3))
    verify_step(db_session, r, Storage(tmp_path), checker, FakeAnalyzer())
    assert checker.calls == 0  # nothing to check against: the <item> block isn't source text


def test_minor_problems_are_fixed_in_place_without_a_rewrite(db_session, tmp_path):
    """Audit: the retry "improved" item 32 but left the flagged topic "Science"; fix labels directly instead."""
    from app.models import Topic

    r = _ready(db_session, tmp_path, key="V11")
    r.tags = ["loss aversion", "tips", "pricing"]
    r.topics = [Topic(name="Psychology V11"), Topic(name="Science V11")]
    db_session.flush()
    analyzer = FakeAnalyzer()
    check = qc(["yes", "vague", "yes"], score=68, tags_ok=False)
    check.bad_tags, check.bad_topics = ["tips"], ["science v11"]
    verify_step(db_session, r, Storage(tmp_path), FakeChecker(check), analyzer)
    assert analyzer.calls == 0  # no 25 s re-write
    assert r.tags == ["loss aversion", "pricing"] and [t.name for t in r.topics] == ["Psychology V11"]
    q = r.features["quality"]
    assert "tags needs work" not in q["issues"]  # fixed, so not reported


def test_issues_skip_insights_that_were_dropped(db_session, tmp_path):
    r = _ready(db_session, tmp_path, key="V12", insights=THREE + ["Price ends in 9 feel cheaper."])
    check = qc(["yes", "no", "yes", "yes"], score=88)
    verify_step(db_session, r, Storage(tmp_path), FakeChecker(check), FakeAnalyzer())
    assert r.features["quality"]["dropped"] == 1
    assert not any("problem 1" in i for i in r.features["quality"]["issues"])


def test_retry_is_time_capped(db_session, tmp_path):
    from app.pipeline.verify import RETRY_TIMEOUT_S

    r = _ready(db_session, tmp_path, key="V13")
    analyzer = FakeAnalyzer()
    verify_step(db_session, r, Storage(tmp_path), FakeChecker(qc(["yes"] * 3, score=40), qc(["yes"] * 2, score=80)),
                analyzer)
    assert analyzer.calls == 1 and analyzer.last_kwargs["timeout"] == RETRY_TIMEOUT_S

def _fix(n, **kw):
    return InsightCheck(index=n, specific="yes", issue="x", **{"supported": "partly", **kw})


def _check(points, **kw):
    return QualityCheck(**{"insights": points, "title_ok": True, "summary_ok": True, "tags_ok": True, "score": 72,
                           "critique": "Fix the numbers.", **kw})


def test_partly_wrong_points_are_corrected_in_place(db_session, tmp_path):
    r = _ready(db_session, tmp_path, insights=["Losses feel about five times as strong as equal gains.", *THREE[1:]])
    ids = [i.id for i in r.insights]
    check = _check([_fix(0, fixed_text=THREE[0])], summary_ok=False,
                   fixed_summary="People fear losses more than gains.")
    verify_step(db_session, r, Storage(tmp_path), FakeChecker(check), FakeAnalyzer())
    assert [i.text for i in r.insights] == THREE and [i.id for i in r.insights] == ids  # same rows: Recall cards stay
    assert r.summary == "People fear losses more than gains."
    q = r.features["quality"]
    assert q["corrected"] == 2 and q["issues"] == [] and q["retried"] is False


def test_a_correction_with_new_facts_is_refused(db_session, tmp_path):
    r = _ready(db_session, tmp_path)
    check = _check([_fix(0, fixed_text="Losses feel about 2.25 times as strong as equal gains."),
                    _fix(1, fixed_text="Frame discounts as avoiding a loss, says Kahneman.")])
    verify_step(db_session, r, Storage(tmp_path), FakeChecker(check), FakeAnalyzer())
    assert [i.text for i in r.insights] == THREE
    assert r.features["quality"]["corrected"] == 0 and len(r.features["quality"]["issues"]) == 3  # still reported


def test_points_from_the_images_are_left_alone(db_session, tmp_path):
    r = _ready(db_session, tmp_path)
    verify_step(db_session, r, Storage(tmp_path), FakeChecker(_check([_fix(0, supported="visual", fixed_text="Losses hurt.")])),
                FakeAnalyzer())
    assert [i.text for i in r.insights] == THREE and r.features["quality"]["issues"] == []


def test_checker_reads_a_long_transcript_whole():
    from app.pipeline.verify import source_blocks

    r = Reel(kind="youtube", source_key="L", url="https://y/l", transcript_original="word " * 9000 + "the ending")
    assert source_blocks(r)["transcript"].endswith("the ending")


@pytest.mark.parametrize("draft,fixed,ok", [
    ("It flags unsafe work (e.g. an unsecured ladder) and people.", "It flags unsafe work and people.", True),
    ("The 35 accounts prove the formula works everywhere.", "The creator says the 35 accounts prove the formula works.", True),
    ("It runs at 65 FPS.", "It runs at 60 FPS.", True),  # the number the sources give
    ("It runs at 65 FPS.", "It runs at 90 FPS.", False),
    # A real one: the draft was right and the checker's "correction" wrong. Rewordings are never taken.
    ("Tilting a flat metal plate so its edges sit 45 degrees from the radar axis lowered the peak return to 19 dB.",
     "Tilting a flat metal plate so its edge faces the radar head-on lowered the peak return to 19 dB.", False),
    ("The prompt ran 14 searches, found 89 videos and picked 6. Two of the six were strong content ideas: making $3,000, "
     "editing 129 videos in a month, and building a website with AI.", "Two of the six were strong content ideas.", False),
    ("A long point with several useful details in it that matter.", "A point.", False),
])
def test_corrections_only_take_out_or_soften(draft, fixed, ok):
    from app.pipeline.verify import safe_fix

    assert safe_fix(fixed, draft, "It renders at 60 FPS. The plate at 45 degrees gives 19 dB.") is ok


def test_a_wrong_recall_answer_alone_is_corrected(db_session, tmp_path):
    r = _ready(db_session, tmp_path)
    i = r.insights[0]
    i.question, i.answer = "How much stronger do losses feel?", "Twice as strong, in every culture"
    verify_step(db_session, r, Storage(tmp_path), FakeChecker(_check([_fix(0, fixed_answer="Twice as strong")])), FakeAnalyzer())
    assert (i.text, i.answer) == (THREE[0], "Twice as strong") and r.features["quality"]["issues"] == []
