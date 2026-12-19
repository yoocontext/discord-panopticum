"""Evaluate E5 against saved EmbeddingGemma 2 runs on identical inputs."""

import argparse
import json
from pathlib import Path

import numpy as np
import torch
from dataset import (
    fingerprint,
    load,
    verify,
)
from experiment import (
    corpus,
    score_stages,
)
from transformers import (
    AutoModel,
    AutoTokenizer,
)


def embed(
    *,
    model: Path,
    texts: set,
    device: str,
) -> dict:
    tokenizer = AutoTokenizer.from_pretrained(
        model,
        local_files_only=True,
    )

    encoder = AutoModel.from_pretrained(
        model,
        local_files_only=True,
        attn_implementation="eager",
    )

    encoder.eval()
    encoder.to(device)
    ordered = sorted(texts, key=lambda t: (len(t), t))
    result = {}

    with torch.inference_mode():
        for i in range(0, len(ordered), 48):
            batch = ordered[i : i + 48]

            tokens = tokenizer(
                batch,
                padding=True,
                truncation=True,
                max_length=128,
                return_tensors="pt",
                return_token_type_ids=False,
            )

            tokens = tokens.to(device)
            mask = tokens.attention_mask.unsqueeze(-1)
            hidden = encoder(**tokens).last_hidden_state
            pooled = (hidden * mask).sum(dim=1) / mask.sum(dim=1)

            values = (
                torch.nn.functional.normalize(
                    pooled,
                    dim=-1,
                    p=2,
                )
                .cpu()
                .numpy()
            )

            assert values.shape == (len(batch), 384)
            assert np.allclose(np.linalg.norm(values, axis=1), 1, atol=1e-4)
            result.update(zip(batch, values, strict=True))

    return result


def compare(
    *,
    queries: list,
    docs: dict,
    vectors: dict,
    reference: dict,
) -> dict:
    keys = list(docs)
    matrix = np.stack([vectors["passage: " + s] for s in docs.values()])
    scores = (
        np.stack([vectors["query: " + q["query"]] for q in queries]) @ matrix.T
    )
    ranks = []

    for q, row in zip(queries, scores, strict=True):
        targets = {(q["window"], int(p)) for p in q["targets"].split(",")}
        order = np.argsort(-row, kind="stable")[:100]
        ranks.append(
            next(
                (i for i, j in enumerate(order, 1) if keys[j] in targets), None
            )
        )

    old = reference["ranks"]["message"]
    changes = [(a or 101) <= 5 for a in old]
    hits = [(a or 101) <= 5 for a in ranks]
    pairs = list(zip(changes, hits, strict=True))

    return {
        "google": reference["search"]["message"],
        "e5": {
            "n": len(ranks),
            "hit1": ranks.count(1),
            "hit5": sum(hits),
            "mrr100": round(sum(1 / r for r in ranks if r) / len(ranks), 5),
        },
        "gained": pairs.count((False, True)),
        "lost": pairs.count((True, False)),
        "by_kind": {
            k: sum(
                h for h, q in zip(hits, queries, strict=True) if q["kind"] == k
            )
            for k in ("context", "terms", "meaning")
        },
        "ranks": ranks,
    }


def run(
    *,
    model: Path,
    device: str,
) -> dict:
    root = Path(__file__).resolve().parents[1]
    ref = json.loads((root / "benchmark/results.json").read_text())

    for name, digest in ref["inputs"].items():
        verify(file=root / "benchmark" / name, expected=digest)

    verify(
        file=model / "model.safetensors",
        expected="1a55775f53449dac10a2bcbc312469fac40b96d53198c407081a831f81c98477",
    )

    verify(
        file=model / "tokenizer.json",
        expected="0b44a9d7b51c3c62626640cda0e2c2f70fdacdc25bbbd68038369d14ebdf4c39",
    )

    home = Path.home() / "Downloads"
    pools, _, queries = load(
        old=home / "dump.backup",
        new=home / "open-influence-sldr.backup",
    )

    texts, topics, stages = corpus()
    inputs = {"query: " + s for s in texts}
    inputs.update("query: " + q["query"] for q in queries)
    documents = {}

    for split, pool in pools.items():
        if fingerprint(pool=pool) != ref[split]["fingerprint"]:
            raise ValueError("Pool drift")

        docs = {
            (k, i): m.text
            for k, group in pool.items()
            for i, m in enumerate(group, 1)
            if m.text
        }

        documents[split] = docs
        inputs.update("passage: " + s for s in docs.values())

    vectors = embed(model=model, texts=inputs, device=device)

    output = {
        split: compare(
            queries=[q for q in queries if q["window"] in pools[split]],
            docs=docs,
            vectors=vectors,
            reference=ref[split],
        )
        for split, docs in documents.items()
    }

    output["e5_topics"] = score_stages(
        matrix=np.stack([vectors["query: " + t] for t in texts]).astype(
            np.float64
        ),
        topics=topics,
        stages=stages,
    )

    return output


if __name__ == "__main__":
    cli = argparse.ArgumentParser()
    cli.add_argument("--model", type=Path, required=True)
    cli.add_argument("--device", default="mps", choices=("mps", "cpu"))
    print(json.dumps(run(**vars(cli.parse_args())), indent=2))
