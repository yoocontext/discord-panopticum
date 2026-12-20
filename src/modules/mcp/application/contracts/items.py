from datetime import datetime
from typing import (
    Annotated,
    Literal,
)

from pydantic import (
    AfterValidator,
    BaseModel,
    ConfigDict,
    Field,
)

from modules.discord.application.api import (
    Filters,
    Period,
)
from modules.intelligence.application.api import SearchMode


def snowflake(value: str) -> str:
    if int(value) >= 2**63:
        raise ValueError("Invalid ID")

    return value


Id = Annotated[
    str, Field(pattern=r"^[1-9][0-9]{0,18}$"), AfterValidator(snowflake)
]
Ids = Annotated[
    list[Id],
    Field(
        min_length=1,
        max_length=50,
    ),
]
Ref = Annotated[
    str,
    Field(
        min_length=1,
        max_length=64,
    ),
]
Term = Annotated[
    str,
    Field(
        min_length=1,
        max_length=512,
        pattern=r"^[^\x00]+$",
    ),
]


class Input(BaseModel):
    model_config = ConfigDict(
        extra="forbid",
        strict=True,
    )


class Window(Input):
    start: datetime
    end: datetime

    def period(self) -> Period:
        return Period(
            start=self.start,
            end=self.end,
        )


class Item(Input):
    key: Ref


class Page(Item):
    limit: int = Field(
        default=10,
        ge=1,
        le=50,
    )
    offset: int = Field(
        default=0,
        ge=0,
        le=100000,
    )


class SyncStatus(Page):
    guild_id: Id


class Channels(Page):
    guild_ids: Ids | None = None


class Resolve(Channels):
    name: Term


class Scope(Input):
    guild_ids: Ids | None = None
    channel_ids: Ids | None = None
    period: Window | None = None
    author_id: Id | None = None
    pinned: bool | None = None
    has_files: bool | None = None
    has_replies: bool | None = None
    filename: Term | None = None

    def filters(self) -> Filters:
        return Filters(
            guild_ids=frozenset(map(int, self.guild_ids))
            if self.guild_ids
            else None,
            channel_ids=frozenset(map(int, self.channel_ids))
            if self.channel_ids
            else None,
            author_id=int(self.author_id) if self.author_id else None,
            period=self.period.period() if self.period else None,
            has_files=self.has_files,
            has_replies=self.has_replies,
            pinned=self.pinned,
            filename=self.filename,
        )


class Search(Page):
    query: Term
    mode: SearchMode
    scope: Scope = Scope()
    materials: list[Literal["text", "image", "video"]] = Field(
        default=["text", "image", "video"],
        min_length=1,
        max_length=3,
    )


class Channel(Item):
    guild_id: Id
    channel_id: Id
    period: Window | None = None


class Read(Channel):
    before_id: Id | None = None
    limit: int = Field(
        default=10,
        ge=1,
        le=50,
    )


class Context(Channel):
    message_id: Id


class Stats(Item):
    guild_id: Id
    period: Window
    channel_ids: Ids | None = None


class Periods(Stats):
    previous: Window


class Select(Item):
    scope: Scope | None = None
    message_ids: Ids | None = None
    contains: Term | None = None
    selection_ref: Ref | None = None
    other_ref: Ref | None = None
    operation: Literal["union", "intersection", "difference"] | None = None


class Compare(Item):
    selection_ref: Ref
    other_ref: Ref


class Cluster(Page):
    selection_ref: Ref


class Aggregate(Cluster):
    by: Literal["day", "month", "guild", "channel"]


class Sample(Cluster):
    method: Literal["first", "latest", "random", "central", "edge"] = "latest"
    seed: int = 0


class Similar(Item):
    selection_ref: Ref | None = None
    message_ids: Ids | None = None
    target: Scope = Scope()
    limit: int = Field(
        default=10,
        ge=1,
        le=50,
    )


class AnalyticsStatus(Item):
    guild_id: Id


class TopicWindow(AnalyticsStatus):
    period: Window
    bucket: Literal["month", "day"] = "month"


class ServerOverview(TopicWindow):
    compare_to: Literal["previous_period"] | None = None
    limit: int = Field(default=10, ge=1, le=20)


class TopicEvolution(AnalyticsStatus):
    period: Window
    topic_id: Id


class TopicDetails(TopicWindow):
    topic_id: Id
    seed: int | None = Field(default=None, ge=0, le=2**53 - 1)


class ReviewWindow(AnalyticsStatus):
    period: Window
    limit: int = Field(
        default=3,
        ge=1,
        le=10,
    )
    status: Literal[
        "pending", "needs_review", "unlabelled", "deferred", "mixed", "labelled"
    ] = "pending"
    cursor: Ref | None = None
    sample_cursor: Ref | None = None


class Decision(AnalyticsStatus):
    expected_revision: int = Field(
        ge=1,
        lt=2**63,
    )
    action: Literal["label", "mixed", "defer"]
    title: str | None = Field(
        default=None,
        min_length=1,
        max_length=120,
        pattern=r"^[^\x00-\x1f]+$",
    )


class ReviewTopics(ReviewWindow):
    topic_id: Id | None = None


class ReviewDirections(ReviewWindow):
    direction_id: Id | None = None


class LabelTopic(Decision):
    topic_id: Id


class LabelDirection(Decision):
    direction_id: Id


class DirectionEvolution(AnalyticsStatus):
    period: Window
    direction_id: Id


class DirectionDetails(TopicWindow):
    direction_id: Id
    seed: int | None = Field(default=None, ge=0, le=2**53 - 1)


class UserConstellation(AnalyticsStatus):
    period: Window
    user_id: Id
    limit: int = Field(
        default=10,
        ge=1,
        le=20,
    )


class UserEvolution(UserConstellation):
    pass


class SimilarUsers(UserConstellation):
    rank_by: Literal["topics", "vector", "style"] = "topics"


class TrendOrigins(AnalyticsStatus):
    period: Window
    topic_id: Id | None = None
    limit: int = Field(default=10, ge=1, le=20)
