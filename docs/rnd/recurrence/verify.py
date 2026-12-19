import numpy as np
from methods import (
    anchored,
    retrieve,
    strongest,
)
from repeat import unique


def verify() -> None:
    ix = unique(
        texts=["Go!", "go", "game", "!!!"],
        stamps=np.array([20, 10, 30, 40]),
    )

    assert ix == [1, 2]

    groups = [{0, 1, 2}]
    gold = {0, 1, 3}
    best = strongest(
        groups=groups,
        gold=gold,
    )

    assert best["extra"] == best["missed"] == 1

    rows = anchored(
        groups=groups,
        gold=gold,
    )

    assert rows["empty"] == 1
    assert rows["hits"] == rows["extra"] == 2
    assert rows["missed"] == 4

    found = retrieve(
        gold={0, 1, 2, 4},
        stamps=np.array([0, 1, 86400, 172799, 172800]),
        texts=["alpha", "beta", "gamma", "delta", "omega"],
        scores={"test": np.eye(5)},
    )

    assert found["pool"] == found["target"] == 1
    assert found["methods"]["test"]["hits"] == 1


if __name__ == "__main__":
    verify()
