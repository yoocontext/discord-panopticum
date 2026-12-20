"""Offline demo on generated fixtures, real SDK seam, pgvector and Gemma."""

import asyncio
import resource
import subprocess
import time
from collections import defaultdict
from dataclasses import replace
from io import BytesIO
from unittest.mock import AsyncMock

import pytest
import torch
from ioc.database import isolated
from PIL import (
    Image,
    ImageDraw,
)
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncEngine

from bootstrap.ioc.container import create_container
from modules.discord.infra.sdk.history import DiscordHistory
from modules.intelligence.application.api import (
    IndexCm,
    IndexUc,
    Material,
    SearchCm,
    SearchMode,
    SearchUc,
)
from modules.intelligence.application.interfaces.encoder import (
    InvalidMediaError,
)
from modules.intelligence.infra.embedding.media import Decoder

texts = [
    ("Не приходят уведомления после обновления", "куда пропали пуши"),
    ("Ремонт велосипеда, замена цепи", "слетела цепь на велосипеде"),
    ("Закваска для домашнего хлеба", "выпечка в духовке"),
    ("Настройка подключения к базе PostgreSQL", "ошибка соединения с базой"),
    ("Котёнок уснул на подушке", "спящая кошка"),
    ("Сколько стоят билеты на поезд", "цена поездки по железной дороге"),
]
pictures = [
    ("red", "ellipse", "красный круг на белом фоне"),
    ("blue", "rectangle", "синий квадрат"),
    ("green", "triangle", "зелёный треугольник"),
    ("orange", "ellipse", "оранжевый круг"),
    ("purple", "rectangle", "фиолетовый квадрат"),
    ("black", "triangle", "чёрный треугольник"),
]
clips = [
    ("yellow", "жёлтый экран"),
    ("magenta", "ярко-розовый фон"),
    ("cyan", "бирюзовый экран"),
    ("black", "полностью чёрный экран"),
    ("white", "белый экран"),
    ("blue", "однотонный синий фон"),
]


def fixtures():
    media = {}
    for key, (color, shape, _) in enumerate(pictures, 7):
        image = Image.new("RGB", (320, 320), "white")
        draw = ImageDraw.Draw(image)

        if shape == "triangle":
            draw.polygon([(160, 20), (20, 300), (300, 300)], fill=color)
        else:
            getattr(draw, shape)((40, 40, 280, 280), fill=color)

        stream = BytesIO()
        image.save(stream, format="PNG")
        media[key] = stream.getvalue()

    for key, (color, _) in enumerate(clips, 13):
        media[key] = subprocess.check_output(
            [
                "ffmpeg",
                "-v",
                "error",
                "-f",
                "lavfi",
                "-i",
                f"color={color}:s=320x240:d=4",
                "-c:v",
                "libx264",
                "-movflags",
                "frag_keyframe+empty_moov",
                "-f",
                "mp4",
                "pipe:1",
            ]
        )

    media[21] = subprocess.check_output(
        [
            "ffmpeg",
            "-v",
            "error",
            "-f",
            "lavfi",
            "-i",
            "color=white:s=320x320:d=4,drawbox=x=50:y=50:w=220:h=220:"
            "color=red:t=fill,fade=t=in:st=0:d=1",
            "-c:v",
            "libx264",
            "-movflags",
            "frag_keyframe+empty_moov",
            "-f",
            "mp4",
            "pipe:1",
        ]
    )

    return media


async def seed(*, engine, media):
    async with engine.begin() as conn:
        await conn.execute(
            text("INSERT INTO discord.guild VALUES (10,'demo',1)")
        )
        await conn.execute(
            text("""
            INSERT INTO discord.channel(channel_id,guild_id,kind)
            VALUES(11,10,0)
        """)
        )
        await conn.execute(
            text("""
            INSERT INTO discord.message(channel_id,message_id,author_id,
                first_seen_at,kind,first_source,content)
            VALUES(11,:id,101,now(),0,1,:content)
        """),
            [
                dict(id=i, content=doc)
                for i, doc in enumerate(
                    [x[0] for x in texts] + [""] * len(media), 1
                )
            ],
        )
        await conn.execute(
            text("""
            INSERT INTO discord.attachment
            VALUES(11,:id,:attachment,:size,:kind,:name)
        """),
            [
                dict(
                    id=i,
                    attachment=100 + i,
                    size=len(data),
                    kind=1 if i <= 12 else 3,
                    name=str(i),
                )
                for i, data in media.items()
            ],
        )


class Files:
    def __init__(self, media):
        self.media = media

    async def read(self, *, message_id, **kwargs):
        return self.media[message_id]


async def compare(*, search):
    questions = (
        [q for _, q in texts]
        + [q for _, _, q in pictures]
        + [q for _, q in clips]
    )
    totals = defaultdict(list)

    for key, q in enumerate(questions, 1):
        kind = (
            Material.TEXT
            if key <= 6
            else Material.IMAGE
            if key <= 12
            else Material.VIDEO
        )
        sem = await search.act(
            command=SearchCm(
                query=q,
                mode=SearchMode.SEMANTIC,
            )
        )
        lex = await search.act(
            command=SearchCm(
                query=q,
                mode=SearchMode.FTS,
            )
        )
        assert not sem.missing and len(sem.matches) == 18
        ids = [h.record.message.message_id for h in sem.matches]
        rrf = defaultdict(float)

        for result in (sem, lex):
            for i, h in enumerate(result.matches, 1):
                rrf[h.record.message.message_id] += 1 / (60 + i)

        fused = sorted(rrf, key=rrf.get, reverse=True)
        same = [i for i in ids if (i - 1) // 6 == (key - 1) // 6]
        files = [h.best_file for h in sem.matches]
        assert key <= 6 or files.index(key + 100) == ids.index(key)
        totals[kind.name].append(ids.index(key) + 1)
        totals[kind.name + " only"].append(same.index(key) + 1)
        totals["combined"].append(ids.index(key) + 1)
        totals["rrf"].append(fused.index(key) + 1)

    for label, ranks in totals.items():
        print(
            label,
            "top1",
            ranks.count(1),
            "top5",
            sum(i <= 5 for i in ranks),
            ranks,
        )


async def shared(
    *,
    engine,
    media,
    extra,
    index,
    search,
):
    media.update(extra)

    async with engine.begin() as conn:
        await conn.execute(
            text("""
            INSERT INTO discord.message(channel_id,message_id,author_id,
                first_seen_at,kind,first_source,content)
            VALUES(11,19,101,now(),0,1,'Яркая алая фигура на белом фоне'),
                (11,21,101,now(),0,1,'')
        """)
        )
        await conn.execute(
            text("""
            INSERT INTO discord.attachment VALUES (11,21,121,:size,3,'21')
        """),
            dict(size=len(extra[21])),
        )

    while not (await index.act(command=IndexCm())).done:
        pass

    result = await search.act(
        command=SearchCm(
            query="красная фигура на белом фоне",
            mode=SearchMode.SEMANTIC,
        )
    )
    ids = [m.record.message.message_id for m in result.matches]
    print(
        "shared topic ranks text/image/video",
        [ids.index(k) + 1 for k in (19, 7, 21)],
    )
    assert not result.missing and {19, 7, 21} <= set(ids[:5])
    start = time.monotonic()
    hint = await index.act(command=IndexCm(hint=(11, 19)))
    assert not hint.saved

    while not (await index.act(command=IndexCm())).done:
        pass

    print("unchanged sweep plus hint", round(time.monotonic() - start, 3))


def limits(
    *,
    decoder,
    media,
):
    for video, data, config in [
        (True, b"corrupt", decoder),
        (False, b"corrupt", decoder),
        (True, media[13], replace(decoder, max_seconds=1)),
        (False, media[7], replace(decoder, max_pixels=256)),
    ]:
        with pytest.raises(InvalidMediaError):
            config.images(
                data=data,
                video=video,
            )


async def measure(*, monkeypatch, database):
    media = fixtures()
    extra = {i: media.pop(i) for i in (21,)}

    for area in ("DISCORD", "EMBEDDING"):
        monkeypatch.setenv(area + "__SOURCES", '{"10":[11]}')

    monkeypatch.setenv("DISCORD__ENABLED", "false")
    monkeypatch.setenv("DISCORD__READER_ID", "101")
    monkeypatch.setenv("DISCORD__MESSAGE_CONTENT", "true")
    monkeypatch.setenv("DISCORD__RETENTION_DAYS", "36500")
    monkeypatch.setenv("EMBEDDING__ENABLED", "true")
    monkeypatch.setenv("EMBEDDING__PAGE_SIZE", "6")
    monkeypatch.setattr(DiscordHistory, "channel", AsyncMock())
    monkeypatch.setattr(DiscordHistory, "media", Files(media).read)
    container = create_container()

    try:
        engine = await container.get(AsyncEngine)
        assert engine.url.database == database
        limits(
            decoder=await container.get(Decoder),
            media=media,
        )
        await seed(
            engine=engine,
            media=media,
        )

        async with container() as request:
            index = await request.get(IndexUc)

            for group in ("text", "image", "video", "end", "recheck"):
                start = time.monotonic()
                result = await index.act(command=IndexCm())
                print(
                    group,
                    result,
                    round(time.monotonic() - start, 3),
                    flush=True,
                )

            async with engine.connect() as conn:
                print(
                    "index bytes",
                    await conn.scalar(
                        text(
                            "SELECT pg_total_relation_size("
                            "'intelligence.embedding')"
                        )
                    ),
                )
            search = await request.get(SearchUc)
            await compare(search=search)
            await shared(
                engine=engine,
                media=media,
                extra=extra,
                index=index,
                search=search,
            )
            print(
                "peak RSS", resource.getrusage(resource.RUSAGE_SELF).ru_maxrss
            )
            if torch.cuda.is_initialized():
                print("CUDA device", torch.cuda.get_device_name())
                print("CUDA peak bytes", torch.cuda.max_memory_allocated())
            elif torch.backends.mps.is_available():
                print("MPS driver bytes", torch.mps.driver_allocated_memory())

    finally:
        await container.close()


if __name__ == "__main__":
    with pytest.MonkeyPatch.context() as patch:
        asyncio.run(
            isolated(
                monkeypatch=patch,
                scenario=measure,
            )
        )
