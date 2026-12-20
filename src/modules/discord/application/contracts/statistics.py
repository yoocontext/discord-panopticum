from dataclasses import dataclass
from datetime import (
    UTC,
    date,
    datetime,
    time,
    timedelta,
)
from typing import Literal
from zoneinfo import ZoneInfo


@dataclass(
    frozen=True,
    slots=True,
    kw_only=True,
)
class Period:
    start: datetime
    end: datetime
    timezone: str = "UTC"

    def __post_init__(self) -> None:
        ZoneInfo(self.timezone)

        for key in ("start", "end"):
            value: datetime = getattr(self, key)

            if value.utcoffset() is None:
                raise ValueError("Timezone required")

            object.__setattr__(self, key, value.astimezone(UTC))

        if self.end <= self.start:
            raise ValueError("Empty reporting period")

    @classmethod
    def calendar(
        cls,
        *,
        day: date,
        unit: Literal["day", "week", "month", "year"],
        timezone: str = "UTC",
    ) -> Period:
        match unit:
            case "day":
                end = day + timedelta(days=1)
            case "week":
                day -= timedelta(days=day.weekday())
                end = day + timedelta(days=7)
            case "month":
                day = day.replace(day=1)
                end = (day + timedelta(days=32)).replace(day=1)
            case "year":
                day = day.replace(
                    month=1,
                    day=1,
                )
                end = day.replace(year=day.year + 1)

        zone = ZoneInfo(timezone)

        return cls(
            start=datetime.combine(day, time.min, zone),
            end=datetime.combine(end, time.min, zone),
            timezone=timezone,
        )


@dataclass(
    frozen=True,
    slots=True,
    kw_only=True,
)
class Activity:
    channel_id: int
    day: date
    messages: int
    files: int


@dataclass(
    frozen=True,
    slots=True,
    kw_only=True,
)
class Population:
    at: datetime
    total: int
    approximate: bool


@dataclass(
    frozen=True,
    slots=True,
    kw_only=True,
)
class Load:
    observed: timedelta
    incomplete: bool
    current: int | None
    peak: int | None
    average: float | None
    verified_at: datetime | None


@dataclass(
    frozen=True,
    slots=True,
    kw_only=True,
)
class Standing:
    rank: int
    user_id: int
    name: str
    duration: timedelta
    active_days: int
