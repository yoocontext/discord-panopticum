import numpy as np
from measures import support
from recovery import (
    recovery,
    substitute,
)


def verify() -> None:
    core = (0, 1, 2)
    draws = [
        ({0, 1, 2}, {core}, {(0, 1)}),
        ({1, 2, 4}, {(1, 2, 4)}, {(1, 2)}),
        ({0, 1, 5}, set(), set()),
        ({0, 3, 5}, set(), set()),
    ]

    assert recovery(
        core=core,
        draws=draws,
    ) == (1, 1, 2, 1)

    assert (
        substitute(
            core=core,
            draws=draws,
        )
        == 4
    )

    scores = np.full((7, 7), 0.25)
    scores[:2, 6] = 0.24

    assert (
        support(
            core=core,
            scores=scores,
            stamps=np.array([0, 1, 2, 2.5, 3, 3.5, 5]) * 86400,
            weights=np.full(7, 0.65),
        )
        == 1
    )
