"""Small deterministic checks using invented inputs only."""

import unittest
from collections import Counter

from bench import search_metrics
from compare import changes
from corpus import Message
from dialogue import (
    precision_recall,
    utterances,
)
from retrieval import (
    documents,
    preview,
)


def sample() -> list:
    return [
        Message(
            key=i,
            time=10 * i,
            text=text,
            author=1,
            channel=2,
            kind=19 if reply else 0,
            parent=reply,
        )
        for i, (text, reply) in enumerate(
            [
                ("a", None),
                ("b", None),
                ("c", 1),
                ("d", 99),
                ("", None),
                ("e", None),
            ],
            1,
        )
    ]


class BenchmarkTests(unittest.TestCase):
    def test_context_does_not_cross_gaps_or_missing_replies(self):
        group = sample()
        group[1].time += 180
        plain, pairs = documents(pool={"x": group})

        self.assertNotIn(("x", 5), plain)
        self.assertEqual(pairs["x", 2], "b")
        self.assertEqual(pairs["x", 3], "a\nc")
        self.assertEqual(pairs["x", 4], "d")
        self.assertEqual(pairs["x", 6], "e")

    def test_preview_spends_a_slot_and_deduplicates(self):
        order = [("x", i) for i in (1, 2, 3, 4, 6)]
        result = preview(
            pool={"x": sample()},
            order=order,
            limit=1,
        )

        self.assertEqual(result[:2], [("x", 1), ("x", 3)])
        self.assertCountEqual(result, order)

    def test_reply_guard_and_blank_lines(self):
        scores = {}
        utterances(
            group=sample(),
            joins={2},
            scores=scores,
        )

        self.assertEqual(scores["join30"]["tp"], 1)
        self.assertEqual(scores["join30"]["fp"], 0)
        self.assertEqual(scores["unguarded"]["fp"], 2)

    def test_misses_stay_in_denominator(self):
        rows = [{"ranks": {"x": r}} for r in (1, 5, 6, None)]
        result = search_metrics(rows=rows)["x"]

        self.assertEqual(result["hit5"], 2)
        self.assertAlmostEqual(
            result["mrr100"], (1 + 1 / 5 + 1 / 6) / 4, places=5
        )
        self.assertEqual(
            changes(
                before=[5, None, 1],
                after=[6, 1, 1],
            ),
            [-1, 1, 0],
        )

    def test_one_big_group_does_not_get_perfect_macro_f1(self):
        stats = precision_recall(
            counts=Counter(
                tp=8,
                fp=2,
            )
        )

        self.assertLess(stats["macro_f1"], 0.5)


if __name__ == "__main__":
    unittest.main()
