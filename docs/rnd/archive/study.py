import json
from pathlib import Path

import numpy as np
from local_model import encode
from sample import (
    inputs,
    sample,
)


def run() -> dict:
    data = sample()
    texts = inputs(data=data)

    vectors = encode(
        texts=set(texts),
        model=Path.home() / "models/embeddinggemma-2",
        device="mps",
        prefix="title: none | text: ",
        max_length=128,
    )

    matrix = np.stack([vectors[t] for t in texts]).astype(np.float64)

    from scoring import evaluate

    return evaluate(
        matrix=matrix,
        data=data,
    )


if __name__ == "__main__":
    print(json.dumps(run(), indent=2))
