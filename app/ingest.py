from collections import defaultdict

from sqlalchemy import select
from sqlalchemy.orm import Session

from app import alerts
from app.models import Alert, AlertRule, Reading, utcnow
from app.schemas import IngestResult, ReadingIn

MAX_CONSECUTIVE = 20
HISTORY_SIZE = alerts.BASELINE_SIZE + MAX_CONSECUTIVE


def ingest(db: Session, batch: list[ReadingIn]) -> IngestResult:
    """Store a batch and apply alert rules to it, in one transaction.

    History is loaded once per machine and metric, not once per reading, so a
    batch of 1,000 readings from one sensor needs a handful of queries.
    """
    now = utcnow()
    groups: dict[tuple[int, str], list[Reading]] = defaultdict(list)
    for item in batch:
        groups[item.equipment_id, item.metric].append(
            Reading(
                equipment_id=item.equipment_id,
                metric=item.metric,
                value=item.value,
                recorded_at=item.recorded_at or now,
            )
        )

    opened = resolved = 0
    for (equipment_id, metric), readings in groups.items():
        readings.sort(key=lambda reading: reading.recorded_at)
        o, r = _apply_rules(db, equipment_id, metric, readings)
        opened += o
        resolved += r
        db.add_all(readings)

    db.commit()
    return IngestResult(accepted=len(batch), alerts_opened=opened, alerts_resolved=resolved)


def _apply_rules(
    db: Session, equipment_id: int, metric: str, readings: list[Reading]
) -> tuple[int, int]:
    rules = db.scalars(
        select(AlertRule)
        .where(AlertRule.equipment_id == equipment_id, AlertRule.metric == metric)
        .order_by(AlertRule.id)
        .with_for_update()  # serialises concurrent batches on PostgreSQL
    ).all()
    if not rules:
        return 0, 0

    earlier = db.execute(
        select(Reading.value, Reading.recorded_at)
        .where(Reading.equipment_id == equipment_id, Reading.metric == metric)
        .order_by(Reading.recorded_at.desc(), Reading.id.desc())
        .limit(HISTORY_SIZE)
    ).all()
    # Late readings are stored, but old data must not change the current alert state.
    if earlier:
        readings = [r for r in readings if r.recorded_at >= earlier[0].recorded_at]
    past = [row.value for row in reversed(earlier)]

    open_alerts = {
        alert.rule_id: alert
        for alert in db.scalars(
            select(Alert).where(
                Alert.rule_id.in_([rule.id for rule in rules]), Alert.resolved_at.is_(None)
            )
        )
    }

    opened = resolved = 0
    for rule in rules:
        history = list(past)
        current = open_alerts.get(rule.id)
        for reading in readings:
            history.append(reading.value)
            action = alerts.decide(
                rule.condition,
                rule.threshold,
                rule.consecutive,
                history[-HISTORY_SIZE:],
                is_open=current is not None,
            )
            if action == "open":
                current = Alert(
                    rule_id=rule.id,
                    equipment_id=equipment_id,
                    message=alerts.describe(rule.condition, metric, rule.threshold, reading.value),
                    opened_at=reading.recorded_at,
                )
                db.add(current)
                opened += 1
            elif action == "resolve":
                current.resolved_at = reading.recorded_at
                # Written now so a new alert for the same rule cannot collide with it.
                db.flush()
                current = None
                resolved += 1
    return opened, resolved
