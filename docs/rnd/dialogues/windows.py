"""Fixed busy-channel sample chosen without text topics or reply labels."""

from collections.abc import Iterator
from pathlib import Path

from corpus import (
    Message,
    read_channels,
)


def offsets(
    *,
    group: list[Message],
    excluded: set[int],
    width: int,
    pause: int,
) -> list[int]:
    result = []
    start = 0

    for index, msg in enumerate(group):
        if msg.key in excluded or msg.kind not in (0, 19) or not msg.text:
            start = index + 1
            continue

        if index and msg.time - group[index - 1].time > pause:
            start = index

        if index + 1 - start == width:
            result.append(start)
            start = index + 1

    return result


def sample_set(
    *,
    older: list[list[Message]],
    recent: list[list[Message]],
    broad: bool,
    used: set[int],
) -> Iterator[tuple[str, list[Message]]]:
    excluded = {m.key for group in older for m in group}

    for tag, groups, count in (("A", older, 2), ("B", recent, 4)):
        for channel, group in enumerate(groups, start=1):
            starts = offsets(
                group=group,
                excluded=(excluded | used) if tag == "B" else used,
                width=16,
                pause=900 if broad else 120,
            )

            if broad:
                tag_name = tag.lower()
                starts = [
                    i
                    for i in starts
                    if any(
                        group[j].time - group[j - 1].time > 120
                        for j in range(i + 1, i + 16)
                    )
                ]
            else:
                tag_name = tag

            for part in range(count):
                begin = starts[(2 * part + 1) * len(starts) // (2 * count)]

                yield f"{tag_name}{channel}.{part}", group[begin : begin + 16]


def samples(
    *,
    old: Path,
    new: Path,
) -> Iterator[tuple[str, list[Message]]]:
    older = read_channels(
        archive=old,
        prefix="",
    )
    recent = read_channels(
        archive=new,
        prefix="ds_",
    )
    used = set()

    for broad in (False, True):
        for label, group in sample_set(
            older=older,
            recent=recent,
            broad=broad,
            used=used,
        ):
            assert len(group) == 16 and not used.intersection(
                m.key for m in group
            )
            used.update(m.key for m in group)

            yield label, group
