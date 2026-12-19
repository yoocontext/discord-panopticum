"""Structural dialogue candidates. No training or persistence of chat text."""

import math
import re
from itertools import combinations

from corpus import Message


def overlap(
    *,
    a: Message,
    b: Message,
) -> float:
    x, y = [set(re.findall(r"\w{4,}", m.text.casefold())) for m in (a, b)]

    return len(x & y) / math.sqrt(max(1, len(x) * len(y)))


def active(
    *,
    group: list[Message],
    timeout: int,
    lexical: bool,
) -> list[int]:
    roots = []
    seen = {}

    for i, m in enumerate(group):
        root = i
        best = 0.0

        for j in reversed(range(i)):
            prior = group[j]
            gap = m.time - prior.time

            if gap > timeout:
                break

            score = 1 - gap / timeout - 0.18 * (i - j - 1)
            score += 0.24 * (m.author == prior.author)

            if lexical:
                score += 1.2 * overlap(a=m, b=prior)

            if score > best:
                best = score
                root = roots[j]

        if m.parent:
            root = seen.get(m.parent, i)

        roots.append(root)
        seen[m.key] = root

    return roots


def graph(
    *,
    group: list[Message],
    timeout: int,
) -> list[int]:
    roots = list(range(len(group)))

    for i, j in combinations(range(len(group)), 2):
        a, b = group[i], group[j]
        gap = b.time - a.time
        edge = b.parent == a.key
        edge |= not b.parent and j == i + 1 and gap <= timeout
        edge |= gap <= 300 and overlap(a=a, b=b) >= 0.5

        if edge:
            roots = [roots[i] if root == roots[j] else root for root in roots]

    return roots


def sparse(
    *,
    group: list[Message],
    lexical: bool,
) -> list[int]:
    roots = []
    seen = {}

    for i, m in enumerate(group):
        root = i

        for j in reversed(range(i)):
            prior = group[j]

            if i - j > 5 or m.time - prior.time > 90:
                break

            if prior.author == m.author or (
                lexical
                and overlap(
                    a=m,
                    b=prior,
                )
                >= 0.35
            ):
                root = roots[j]
                break

        if m.parent:
            root = seen.get(m.parent, i)

        roots.append(root)
        seen[m.key] = root

    return roots
