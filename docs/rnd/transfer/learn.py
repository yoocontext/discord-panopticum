import argparse
import json
from pathlib import Path

from core_scores import (
    calibration,
    fit,
    select,
)
from holdout import (
    holdout,
    review,
)
from signals import (
    read,
    summarize,
)
from stability import benchmark


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--cache", required=True, type=Path)
    parser.add_argument("--review", action="store_true")
    args = parser.parse_args()
    authors, texts, keys, signature = holdout(cache=args.cache / "test")

    if args.review:
        review(texts=texts, keys=keys, signature=signature)

        return

    training = benchmark(cache=args.cache)
    assert training is not None
    _, old, labels = training
    model, counts = fit(authors=old, grades=labels)
    selections = [select(rows=r, model=model) for r in authors]
    grades = read(path=Path("labels.txt"), keys=keys, signature=signature)

    for selection in selections:
        for name, group in selection.items():
            assert len(set(group)) == len(group)
            assert set(group) <= set(selection["all"])

            if name.endswith("_matched"):
                assert len(group) == len(selection["stable"])

    report = {
        "calibration": calibration(
            authors=authors,
            grades=grades,
            model=model,
            counts=counts,
        ),
        "train": counts,
        "sizes": list(map(len, texts)),
        "methods": summarize(selections=selections, grades=grades),
    }

    print(json.dumps(report, indent=2))


if __name__ == "__main__":
    main()
