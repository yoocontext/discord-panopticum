from datetime import (
    UTC,
    datetime,
    timedelta,
)

from modules.discord.application.api import Source
from modules.discord.application.services.history_progress import (
    HistoryProgress,
)


def test_minute_window_and_readable_scope() -> None:
    progress = HistoryProgress()
    now = datetime.now(UTC)

    source = Source(
        guild_id=10,
        channel_id=11,
    )

    hidden = Source(
        guild_id=10,
        channel_id=12,
    )

    progress.committed(
        source=hidden,
        messages=50,
        at=now,
    )

    progress.committed(
        source=source,
        messages=100,
        at=now - timedelta(minutes=1),
    )

    progress.committed(
        source=source,
        messages=12,
        at=now,
    )

    progress.rate_limited(source=source)

    result = progress.snapshot(
        sources=frozenset({source}),
        at=now,
    )

    assert set(result) == {source}
    assert result[source].pages == 2
    assert result[source].messages == 112
    assert result[source].pages_last_minute == 1
    assert result[source].messages_last_minute == 12
    assert result[source].rate_limits == 1
