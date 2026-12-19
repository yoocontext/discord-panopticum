"""Check interrupted conversations, external replies and pair counts."""

from types import SimpleNamespace

import numpy as np
from partition import (
    metrics,
    online,
)


def verify() -> None:
    data = []

    for key, parent, time in [
        (1, None, 0),
        (2, 99, 1),
        (3, 1, 400),
        (4, None, 401),
    ]:
        message = SimpleNamespace(
            key=key, parent=parent, time=time, kind=19 if parent else 0
        )
        data.append([(message, "")])

    for mode in ("reply", "recent", "parallel"):
        groups = online(data=data, vectors=np.eye(4), mode=mode)
        assert groups[0][:2] == [0, 2]
        assert groups[1] == [1]

    scores = metrics(groups=[[0, 2, 3], [1]], gold=[[0, 2], [1, 3]])
    assert scores["resumed"] == [1, 2]
    assert scores["f1"] == 0.4


if __name__ == "__main__":
    verify()
