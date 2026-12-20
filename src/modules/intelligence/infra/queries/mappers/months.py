from datetime import date
from typing import Any

from sqlalchemy import RowMapping

from modules.intelligence.application.contracts.evolution import (
    TopicMonth,
    Transition,
)


def transitions(*, rows: list[list[Any]] | None) -> list[Transition]:
    return [
        Transition(
            month=date.fromisoformat(month),
            topic=topic,
            kind=kind,
            distance=distance,
        )
        for month, topic, kind, distance in rows or []
    ]


def month(*, row: RowMapping) -> TopicMonth:
    return TopicMonth(
        members=tuple(row.get("members") or ()),
        month=row.month,
        topic=row.topic,
        status=row.status,
        title=row.title,
        revision=row.revision,
        published_at=row.published_at,
        total=row.total,
        noise=row.noise,
        covered=row.covered,
        turns=row.turns or 0,
        days=row.days or 0,
        indexed=row.indexed or 0,
        samples=row.samples or 0,
        spread=row.spread,
        day_spread=row.day_spread,
        parents=transitions(rows=row.parents),
        children=transitions(rows=row.children),
    )
