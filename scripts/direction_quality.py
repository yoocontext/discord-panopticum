"""Compare direction coverage and cross-period agreement per build."""

import argparse
import asyncio
from collections import Counter
from itertools import combinations
from statistics import median

import numpy as np
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncEngine

from bootstrap.ioc.container import create_container
from modules.intelligence.application.contracts.analytics import TopicEvidence
from modules.intelligence.application.services.directions import directions
from modules.intelligence.infra.queries.directions import evidence


def score(
    *,
    rows: list[TopicEvidence],
    volumes: dict[int, int],
    similarity: float,
    support: float,
    neighbors: int,
) -> None:
    membership = directions(
        evidence=rows,
        similarity=similarity,
        support=support,
        neighbors=neighbors,
    )
    sizes = Counter(membership.values())
    pairs = []

    for left, right in combinations(
        [r for r in rows if r.topic in membership], 2
    ):
        if membership[left.topic] != membership[right.topic]:
            continue

        pairs.append(
            min(
                cosine(left=left.early, right=right.late),
                cosine(left=left.late, right=right.early),
            )
        )

    print(
        similarity,
        support,
        len(sizes),
        len(membership),
        sum(volumes[t] for t in membership),
        len(pairs),
        round(median(pairs), 3) if pairs else None,
        sum(p <= 0 for p in pairs),
        max(sizes.values(), default=0),
    )


def cosine(*, left: list[float], right: list[float]) -> float:
    return float(
        np.dot(left, right) / (np.linalg.norm(left) * np.linalg.norm(right))
    )


async def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--build", type=int, required=True)
    parser.add_argument("--neighbors", type=int, default=12)
    args = parser.parse_args()
    container = create_container()

    try:
        engine = await container.get(AsyncEngine)

        async with engine.connect() as conn:
            volumes = {
                r.topic: int(r.turns)
                for r in await conn.execute(
                    text("""
                SELECT topic,sum(turns) turns FROM intelligence.discussion
                WHERE build=:build GROUP BY topic
            """),
                    dict(build=args.build),
                )
            }
            print("total turns", sum(volumes.values()))

            for words in (2, 3, 4):
                data = await conn.execute(
                    text(evidence), dict(build=args.build, words=words)
                )
                rows = [TopicEvidence(**r) for r in data.mappings()]
                print("words", words, "eligible", len(rows))
                print("cos min groups topics turns pairs median nonpos max")

                for similarity in (0.28, 0.30, 0.32, 0.34):
                    for support in (0.12, 0.16, 0.20):
                        score(
                            rows=rows,
                            volumes=volumes,
                            similarity=similarity,
                            support=support,
                            neighbors=args.neighbors,
                        )

    finally:
        await container.close()


if __name__ == "__main__":
    asyncio.run(main())
