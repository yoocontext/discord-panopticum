"""Small deterministic checks for reply isolation and time boundaries."""

import numpy as np
from compare import allowed_pairs
from corpus import Message
from units import (
    Unit,
    segment,
)


def verify_replies() -> None:
    data = []

    for i, (channel, stamp, parent) in enumerate(
        [(1, 0, None), (2, 1, None), (1, 2, 99), (1, 3, 0), (1, 181, 0)],
    ):
        message = Message(
            key=i,
            channel=channel,
            author=i + 1,
            time=stamp,
            parent=parent,
            kind=19 if parent is not None else 0,
            text="test",
        )

        data.append([(message, message.text)])

    groups = segment(
        data=data,
        vectors=np.eye(len(data)),
    )

    assert groups == [[0, 3], [1], [2], [4]]


def verify_intervals() -> None:
    panel = [
        Unit(
            anchor=f"four words in {i}",
            context="",
            discussion="",
            own="",
            others="",
            start=start,
            end=start + 60,
        )
        for i, start in enumerate([0, 86400, 86460])
    ]

    pairs = allowed_pairs(panel=panel)

    assert not pairs[0, 1] and pairs[0, 2]
    assert np.array_equal(pairs, pairs.T)


if __name__ == "__main__":
    verify_replies()
    verify_intervals()
