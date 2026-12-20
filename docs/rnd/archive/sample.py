"""Build consecutive, author-local turns before sampling blocks."""

import hashlib
import re
from collections import defaultdict
from datetime import datetime
from pathlib import Path

from corpus import read_channels
from dataset import load
from grouping import continues


def turns(
    *,
    channel: list,
    excluded: set,
) -> list:
    result = []
    previous = None

    for msg in channel:
        if (
            msg.kind not in (0, 19)
            or not msg.author
            or not msg.text
            or msg.key in excluded
            or datetime.fromtimestamp(msg.time).year != 2025
        ):
            previous = None
            continue

        text = re.sub(r"\S+@\S+|@\S+|\d{6,}", "_", msg.text)

        if previous is None or not continues(
            previous=previous,
            current=msg,
            seconds=30,
            guard=True,
        ):
            result.append([])

        result[-1].append((msg, text))
        previous = msg

    return result


def sample(*, offset: int = 0) -> list:
    home = Path.home() / "Downloads"
    old = home / "dump.backup"
    new = home / "open-influence-sldr.backup"

    pools, _, _ = load(
        old=old,
        new=new,
    )

    excluded = {
        m.key for pool in pools.values() for g in pool.values() for m in g
    }
    months = defaultdict(list)

    for channel in read_channels(
        archive=new,
        prefix="ds_",
    ):
        for turn in turns(
            channel=channel,
            excluded=excluded,
        ):
            month = datetime.fromtimestamp(turn[0][0].time).month
            months[month, turn[0][0].channel].append(turn)

    chosen = []

    for month in range(1, 13):
        blocks = []

        for (number, _), items in months.items():
            if number == month:
                blocks.extend(
                    items[j : j + 10] for j in range(0, len(items) - 9, 10)
                )

        blocks.sort(
            key=lambda b: hashlib.sha256(str(b[0][0][0].key).encode()).digest()
        )
        chosen.extend(
            t for block in blocks[offset : offset + 20] for t in block
        )

    return sorted(chosen, key=lambda t: (t[0][0].time, t[0][0].key))


def inputs(
    *,
    data: list,
) -> list:
    return ["\n".join(s for _, s in t) for t in data]
