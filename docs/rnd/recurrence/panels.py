import hashlib
import re
from collections import defaultdict
from pathlib import Path

from corpus import read_channels
from sample import (
    inputs,
    turns,
)


def histories(
    *,
    start: int = 0,
    count: int = 3,
) -> list:
    channels = read_channels(
        archive=Path.home() / "Downloads/open-influence-sldr.backup",
        prefix="ds_",
    )

    authors = defaultdict(list)

    for channel in channels:
        for turn in turns(
            channel=channel,
            excluded=set(),
        ):
            authors[turn[0][0].author].append(turn)

    return sorted(
        authors.values(),
        key=len,
        reverse=True,
    )[start : start + count]


def candidates(
    *,
    texts: list,
    author: int,
) -> list:
    patterns = [
        r"спат|сплю|спал|сон\b|сна\b|сном|сне\b|засн|усну|прос[ын]|высп|будиль|бессон|кросс?ау|кросыч|кросс?ыч|crossout|кросач",
        r"ховер|hover|хавер|рандом|пошли|пойд[её]м|пойд[её]ш|\bго\b|катн|гоу|сыгра",
        r"аниме|анимэ|тайтл|манг[ауи]|дубляж|озвуч|серий|сери[июя]|сезон|посмотр|смотр[еию]|глян|глянул|мульт|фильм|кино",
    ]

    return [
        i for i, t in enumerate(texts) if re.search(patterns[author], t, re.I)
    ]


def indices(
    *,
    texts: list,
    author: int,
) -> list:
    patterns = [
        r"ложусь|лягу|встал|вставать|дрем|посп|бодр|будит|встаю|выруб|бессон|кросаут|кросс\b|рейд|рандом|красаут",
        r"войс|\bдс\b|гс\b|рнд|ранд[ао]|погнал|полет|летат|высот|нерф",
        r"кросс?ау|crossout|красаут|кросс\b|рейд|рандом|механи|ховер|дот[ауые]|персонаж|япон|наруто",
    ]
    first = candidates(texts=texts, author=author)
    rest = [i for i in range(len(texts)) if i not in first]
    extra = [i for i in rest if re.search(patterns[author], texts[i], re.I)]
    random = sorted(
        set(rest) - set(extra),
        key=lambda i: hashlib.sha256(str(i).encode()).digest(),
    )[:40]

    return first + extra + random


def select(
    *,
    histories_data: list,
) -> list:
    panels = []

    for author, data in enumerate(histories_data):
        data.sort(key=lambda t: (t[0][0].time, t[0][0].key))
        ix = indices(
            texts=inputs(data=data),
            author=author,
        )
        panels.append([data[i] for i in ix])

    return panels
