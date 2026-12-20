import re
import unicodedata
from collections import defaultdict
from pathlib import Path

from corpus import rows


def aliases() -> set:
    names = set()

    for row in rows(
        archive=Path.home() / "Downloads/open-influence-sldr.backup",
        table="ds_message_authors",
    ):
        for field in ("username", "global_name"):
            raw = unicodedata.normalize("NFKC", row[field]).casefold()
            parts = re.findall(r"[^\W\d_]+", raw)

            if len(parts) != 1 or len(parts[0]) < 4:
                continue

            name = parts[0]
            names.add(name)

            if re.fullmatch("[a-z]+", name):
                for pair, letter in zip(
                    ("sh", "ch", "zh", "ya", "yu", "yo", "kh"),
                    "шчжяюёх",
                    strict=True,
                ):
                    name = name.replace(pair, letter)

                name = (
                    name.replace("ay", "ай")
                    .replace("ey", "ей")
                    .replace("ky", "кай")
                )
                names.add(
                    name.translate(
                        str.maketrans(
                            "abcdefghijklmnopqrstuvwxyz",
                            "абкдефгхижклмнопкрстуввхыз",
                        )
                    )
                )

    return names


def remove_names(
    *,
    text: str,
    names: set,
) -> str:
    pieces = re.split(r"(\w+)", text)
    kept = [
        p
        for p in pieces
        if unicodedata.normalize("NFKC", p).casefold() not in names
    ]

    if len(kept) == len(pieces):
        return text

    return " ".join("".join(kept).split())


def patterns(
    *,
    texts: list,
    stamps: list,
) -> list:
    days = defaultdict(set)
    phrases = []

    for text, stamp in zip(texts, stamps, strict=True):
        tokens = re.findall(r"[^\W_]+", text.casefold())
        pairs = set(zip(tokens, tokens[1:], strict=False))
        phrases.append(pairs)

        for pair in pairs:
            days[pair].add(int(stamp // 86400))

    return [{p for p in row if len(days[p]) >= 3} for row in phrases]
