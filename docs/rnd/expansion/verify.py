import numpy as np
from discovery import (
    exemplars,
    expand,
)
from grading import summarize


def verify() -> None:
    stamps = np.array([0, 86399, 86400, 172800, 259200, 345600, 432000])
    matrix = np.ones((7, 7))

    core = exemplars(
        group=list(range(4)),
        scores=matrix,
        stamps=stamps,
        weights=np.ones(7),
    )

    assert core == (0, 2, 3)

    matrix[:4, 4:] = [
        [1.0, 0.30, 0.45],
        [0, 0, 0],
        [0.1, 0.30, 0.45],
        [0, 0.30, 0.01],
    ]

    proposals = expand(
        core=core,
        scores=matrix,
        stamps=stamps,
    )

    assert proposals["top"] == [4, 6, 5]
    assert proposals["moderate"] == [6, 5]
    assert proposals["strict"] == [6]

    stats = summarize(
        keys=[core],
        grades={core: ("T", {4: 0, 5: 1, 6: 1})},
        additions={core: proposals},
    )

    assert stats["top"]["clean_extensions"] == 0
    assert stats["moderate"]["clean_extensions"] == 1


if __name__ == "__main__":
    verify()
