"""Daily Recall: spaced retrieval over insights, scheduled with FSRS (py-fsrs).

Grades map onto FSRS ratings: forgot -> Again, fuzzy -> Hard, good ("Got it") -> Good. Recall is a once-a-day
habit, so the scheduler has no minute-scale learning/relearning steps: every answer schedules the card at least a
day out (a forgotten card comes back tomorrow, as before).

FSRS state lives on the card (`stability`, `difficulty`, `state`, `step`). `interval_days`, `reps`, `lapses` and
`last_reviewed_at` are still kept up to date for the API and the rest of the app; `ease` is legacy (SM-2) and is
only used to seed FSRS for cards reviewed before the switch.
"""
from datetime import datetime, timedelta, timezone
from functools import lru_cache
from zoneinfo import ZoneInfo

from fsrs import Card, Rating, Scheduler, State
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.models import Insight, Reel, ReviewCard

GRADES = ("forgot", "fuzzy", "good")
RATING = {"forgot": Rating.Again, "fuzzy": Rating.Hard, "good": Rating.Good}
DAILY_LIMIT = 5            # default; the config's recall.daily_limit wins (see daily_limit())
DESIRED_RETENTION = 0.9    # default; recall.desired_retention


def daily_limit() -> int:
    from app.config import get_settings

    return get_settings().recall.daily_limit


def _scheduler(fuzz: bool = True) -> Scheduler:
    from app.config import get_settings

    return _scheduler_for(fuzz, get_settings().recall.desired_retention)


@lru_cache(maxsize=8)
def _scheduler_for(fuzz: bool, retention: float) -> Scheduler:
    return Scheduler(desired_retention=retention, learning_steps=(), relearning_steps=(), enable_fuzzing=fuzz)


def seed_difficulty(ease: float | None, lapses: int | None) -> float:
    """FSRS difficulty (1 easy .. 10 hard) for a card that only has SM-2 history. Ease 2.5 -> 5, 1.3 -> 9;
    each lapse nudges it harder. Mirrors the conversion in migration 0016."""
    d = 5 + (2.5 - (ease or 2.5)) * (4 / 1.2) + 0.5 * (lapses or 0)
    return min(10.0, max(1.0, d))


def to_fsrs(card: ReviewCard) -> Card:
    if card.stability is None or card.difficulty is None:
        if (card.reps or 0) > 0:
            # Reviewed under SM-2 (or its FSRS fields were lost when the insight was re-made): seed a Review-state
            # card whose stability is the last interval — at 90% retention FSRS's interval ~= stability.
            return Card(card_id=card.id or 0, state=State.Review, step=None,
                        stability=max(float(card.interval_days or 1), 1.0),
                        difficulty=seed_difficulty(card.ease, card.lapses),
                        due=_utc(card.due_at) or datetime.now(timezone.utc),
                        last_review=_utc(card.last_reviewed_at))
        return Card(card_id=card.id or 0, state=State.Learning, step=0, due=_utc(card.due_at))
    state = State(card.state or State.Review)
    return Card(card_id=card.id or 0, state=state, step=None if state == State.Review else (card.step or 0),
                stability=card.stability, difficulty=card.difficulty, due=_utc(card.due_at),
                last_review=_utc(card.last_reviewed_at))


def _utc(dt: datetime | None) -> datetime | None:
    if dt is None:
        return None
    return (dt if dt.tzinfo else dt.replace(tzinfo=timezone.utc)).astimezone(timezone.utc)


def _days(c: Card, now: datetime) -> float:
    return round((c.due - now).total_seconds() / 86400, 1)


def schedule(card: ReviewCard, grade: str, now: datetime | None = None, *, fuzz: bool = True) -> ReviewCard:
    """Apply one review. `fuzz` False = the exact FSRS interval (for replaying a made-up history reproducibly)."""
    if grade not in GRADES:
        raise ValueError(grade)
    now = _utc(now) or datetime.now(timezone.utc)
    new, _ = _scheduler(fuzz).review_card(to_fsrs(card), RATING[grade], review_datetime=now)
    card.stability, card.difficulty, card.state, card.step = new.stability, new.difficulty, int(new.state), new.step
    card.interval_days = _days(new, now)
    card.due_at = new.due
    card.last_reviewed_at = now
    card.reps = (card.reps or 0) + 1
    if grade == "forgot":
        card.lapses = (card.lapses or 0) + 1
    return card


def preview(card: ReviewCard, now: datetime | None = None) -> dict[str, float]:
    """Days until the card comes back for each grade (for the button labels). Unfuzzed, so the real schedule can
    land a day or so either side of a long interval."""
    now = _utc(now) or datetime.now(timezone.utc)
    current = to_fsrs(card)
    return {g: _days(_scheduler(False).review_card(current, RATING[g], review_datetime=now)[0], now) for g in GRADES}


def ensure_card(insight: Insight, user_id: int) -> ReviewCard:
    """This user's card for the point (made if missing), un-suspended."""
    card = insight.card_of(user_id)
    if card is None:
        card = ReviewCard(user_id=user_id, due_at=datetime.now(timezone.utc), state=int(State.Learning), step=0)
        insight.cards.append(card)
    card.suspended = False
    return card


def auto_recall(insight: Insight) -> bool:
    """Core points with a question go into the saver's Recall automatically (unless marked not useful)."""
    return insight.importance == "core" and bool(insight.question) and insight.feedback != "not_useful"


def seed_cards_for(session: Session, reel: Reel, user_id: int, due_in_days: float = 0) -> int:
    """Someone saved an already-understood item: give them the Recall cards the pipeline gives a saver (their own
    schedule; other members' cards are untouched). Returns how many were made."""
    if reel.status != "ready":
        return 0  # the pipeline seeds them when it finishes
    n = 0
    for ins in reel.insights:
        if auto_recall(ins) and ins.card_of(user_id) is None:
            card = ensure_card(ins, user_id)
            if due_in_days:
                card.due_at = datetime.now(timezone.utc) + timedelta(days=due_in_days)
            n += 1
    session.flush()
    return n


def _local_midnight() -> datetime:
    """Start of today in the owner's timezone (settings.timezone), as an aware datetime."""
    from app.config import get_settings

    try:
        tz = ZoneInfo(get_settings().timezone)
    except Exception:  # noqa: BLE001 — unknown zone name: fall back to the machine's
        tz = None
    now = datetime.now(tz).astimezone(tz) if tz else datetime.now().astimezone()
    return now.replace(hour=0, minute=0, second=0, microsecond=0)


def due_today(session: Session, user_id: int, limit: int | None = None) -> list[ReviewCard]:
    """This user's cards for today: at most `limit` per local day (minus those already reviewed today), most
    overdue first. Only items the user can still see count."""
    from app.vaults import resolve_scope, visible

    limit = daily_limit() if limit is None else limit
    midnight = _local_midnight()
    reviewed = session.scalar(select(func.count()).select_from(ReviewCard)
                              .where(ReviewCard.user_id == user_id, ReviewCard.last_reviewed_at >= midnight)) or 0
    limit = max(0, limit - reviewed)
    if limit == 0:
        return []
    end_of_day = midnight + timedelta(days=1)
    scope = resolve_scope(session, user_id)
    return list(session.scalars(
        select(ReviewCard).join(Insight).join(Reel)
        .where(ReviewCard.user_id == user_id, ReviewCard.suspended.is_(False), ReviewCard.due_at <= end_of_day,
               Reel.status == "ready", Insight.question.is_not(None), visible(scope))
        .order_by(ReviewCard.due_at, ReviewCard.id).limit(limit)))


def streak(session: Session, user_id: int, now: datetime | None = None) -> dict:
    """Days in a row with at least one Recall answer, in the owner's timezone (from the recall_grade events). A streak
    is still alive until a whole day passes without one: `days` counts up to today if you've done Recall today
    (`today` true), else up to yesterday."""
    from app.models import Event

    midnight = _local_midnight() if now is None else now.replace(hour=0, minute=0, second=0, microsecond=0)
    tz = midnight.tzinfo
    since = midnight - timedelta(days=400)
    stamps = session.scalars(select(Event.created_at).where(Event.user_id == user_id, Event.kind == "recall_grade",
                                                             Event.created_at >= since)).all()
    days = {(s if s.tzinfo else s.replace(tzinfo=timezone.utc)).astimezone(tz).date() for s in stamps}
    today = midnight.date()
    done_today = today in days
    day, n = (today if done_today else today - timedelta(days=1)), 0
    while day in days:
        n, day = n + 1, day - timedelta(days=1)
    return {"days": n, "today": done_today}
