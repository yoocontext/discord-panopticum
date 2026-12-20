import re
from collections import deque

from modules.intelligence.application.contracts.analytics import AnalyticsPolicy
from modules.intelligence.application.services.geometry import similarity
from modules.intelligence.application.services.turns import Line


def words(
    *,
    line: Line,
) -> set[str]:
    return set(re.findall(r"[^\W\d_]{3,}", (line.content or "").casefold()))


def evidence(
    *,
    left: Line,
    right: Line,
    policy: AnalyticsPolicy,
) -> str | None:
    if left.vector and right.vector:
        score = similarity(
            left=left.vector,
            right=right.vector,
        )

        if score >= policy.discussion_similarity:
            return "semantic"

    a = words(line=left)
    b = words(line=right)

    if a & b and len(a & b) * 2 >= min(len(a), len(b)):
        return "lexical"

    if (not a or not b) and (right.id >> 22) - (
        left.id >> 22
    ) <= policy.turn_ms:
        return "time"

    return None


def discuss(
    *,
    lines: list[Line],
    policy: AnalyticsPolicy,
) -> None:
    seen: dict[int, Line] = {}
    recent: deque[Line] = deque(maxlen=policy.neighbors)
    previous: Line | None = None

    for line in lines:
        if not line.turn:
            recent.clear()
            previous = None
            continue

        if previous and previous.segment != line.segment:
            recent.clear()

        if line.discussion is None:
            link(
                line=line,
                previous=previous,
                recent=recent,
                seen=seen,
                policy=policy,
            )

        seen[line.id] = line
        recent.appendleft(line)
        previous = line


def link(
    *,
    line: Line,
    previous: Line | None,
    recent: deque[Line],
    seen: dict[int, Line],
    policy: AnalyticsPolicy,
) -> None:
    line.discussion = line.id
    line.reason = "single"

    if previous and previous.turn == line.turn:
        line.discussion = previous.discussion
        line.parent = previous.id
        line.reason = "continuation"
        return

    if line.reply:
        target = seen.get(line.reply)

        if (
            target
            and target.segment == line.segment
            and (line.id >> 22) - (target.id >> 22) <= 86400000
        ):
            line.discussion = target.discussion
            line.parent = target.id
            line.reason = "reply"

        return

    for candidate in recent:
        if (line.id >> 22) - (candidate.id >> 22) > policy.discussion_ms:
            break

        reason = evidence(
            left=candidate,
            right=line,
            policy=policy,
        )

        if reason:
            line.discussion = candidate.discussion
            line.parent = candidate.id
            line.reason = reason
            return
