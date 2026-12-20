from language import (
    patterns,
    remove_names,
)
from ranking import select


def verify() -> None:
    assert (
        remove_names(
            text="ФЕНИКС и фениксов",
            names={"феникс"},
        )
        == "и фениксов"
    )

    assert (
        patterns(
            texts=["раз два"] * 3,
            stamps=[0, 100, 86400],
        )
        == [set()] * 3
    )

    assert (
        patterns(
            texts=["раз два"] * 3,
            stamps=[0, 86400, 172800],
        )
        == [{("раз", "два")}] * 3
    )

    rows = [((i, i + 1, i + 2), 0.30) for i in range(0, 45, 3)]

    shown = select(
        original=(rows, rows),
        cleaned=(rows, rows),
    )

    assert len(shown["both"]) == 6
    assert len(shown["0.3"]) == 15
    assert not shown["0.35"]


if __name__ == "__main__":
    verify()
