import asyncio
from dataclasses import (
    dataclass,
    replace,
)
from random import Random
from typing import Literal

from sqlalchemy.ext.asyncio import AsyncSession

from modules.discord.application.api import (
    CatalogCm,
    CatalogUc,
    Filters,
    Match,
    Record,
    Source,
)
from modules.intelligence.application.contracts.embedding import Profile
from modules.intelligence.application.contracts.selection import (
    Group,
    Point,
    Selection,
    Snapshot,
)
from modules.intelligence.application.interfaces.queries.embeddings import (
    IEmbeddings,
)
from modules.intelligence.application.interfaces.queries.selection import (
    ISelectionQueries,
)
from modules.intelligence.application.services.geometry import (
    centroid,
    clusters,
    similarity,
)
from modules.intelligence.application.services.snapshots import Snapshots
from seedwork.application.command import BaseCm
from seedwork.application.result import BaseRs
from seedwork.application.use_case import BaseUc


@dataclass(
    frozen=True,
    slots=True,
    kw_only=True,
)
class SelectionCm(BaseCm):
    selection: Selection
    action: Literal[
        "select", "read", "sample", "compare", "aggregate", "cluster", "similar"
    ] = "select"
    by: Literal["day", "month", "channel", "guild"] = "day"
    sample: Literal["first", "latest", "random", "central", "edge"] = "latest"
    seed: int = 0
    limit: int = 10
    offset: int = 0
    target: Filters = Filters()


@dataclass(
    frozen=True,
    slots=True,
    kw_only=True,
)
class SelectionRs(BaseRs):
    ref: str | None
    size: int
    indexed: int
    records: tuple[Record, ...] = ()
    groups: tuple[Group, ...] = ()
    total_groups: int = 0
    noise: int = 0
    overlap: int | None = None
    other_indexed: int | None = None
    other_size: int | None = None
    cosine: float | None = None
    matches: tuple[Match, ...] = ()
    more: bool = False
    missing: int = 0
    unsupported: int = 0


@dataclass(kw_only=True)
class SelectionUc(BaseUc[SelectionCm, SelectionRs]):
    _session: AsyncSession
    _catalog: CatalogUc
    _queries: ISelectionQueries
    _profile: Profile
    _store: Snapshots
    _embeddings: IEmbeddings

    async def act(
        self,
        *,
        command: SelectionCm,
    ) -> SelectionRs:
        s = command.selection
        snapshots = [self._store.get(ref=r) for r in (s.ref, s.other) if r]
        versions = {
            k: v for snap in snapshots for k, v in snap.versions.items()
        }

        if len(versions) > self._store.limit:
            raise OverflowError

        access = await self._catalog.act(
            command=CatalogCm(
                sources=s.sources,
                filters=s.filters,
            )
        )

        if not access.catalog or any(
            not x.sources <= access.sources for x in snapshots
        ):
            raise PermissionError

        reading = command.action == "read"
        limit = command.limit if reading else self._store.limit
        channels: frozenset[Source] = (
            self._profile.sources if self._profile.enabled else frozenset()
        )

        async with self._session.begin():
            points = await self._queries.points(
                catalog=access.catalog,
                ids=frozenset(versions) if snapshots else s.ids,
                contains=None if snapshots else s.contains,
                limit=limit + 1,
                channels=[x.channel_id for x in channels],
                profile=self._profile.text_key,
                before=s.before,
            )

        if len(points) > limit and not reading:
            raise OverflowError

        current = {p.id: p.stamp for p in points}

        if any(
            current.get(k) != v
            for x in snapshots
            for k, v in x.versions.items()
        ):
            raise PermissionError

        if s.ids and not snapshots and not s.ids <= current.keys():
            raise PermissionError

        scope = Snapshot(
            sources=frozenset(p.record.source for p in points),
            versions=current,
            members=frozenset(current),
        )
        result = await self._evaluate(
            command=command,
            points=points,
            scope=scope,
            snapshots=snapshots,
        )
        checked = await self._catalog.act(
            command=CatalogCm(sources=access.sources)
        )

        if checked.sources != access.sources:
            raise PermissionError

        return result

    async def _evaluate(
        self,
        *,
        command: SelectionCm,
        points: list[Point],
        scope: Snapshot,
        snapshots: list[Snapshot],
    ) -> SelectionRs:
        s = command.selection
        members = scope.members if not snapshots else snapshots[0].members
        other: frozenset[int] = (
            snapshots[1].members if len(snapshots) == 2 else frozenset()
        )

        if s.operation:
            members = {
                "intersection": members & other,
                "difference": members - other,
                "union": members | other,
            }[s.operation]

        pool = [
            p
            for p in points
            if p.id in members
            and (
                not s.ref
                or not s.contains
                or s.contains in (p.record.message.content or "")
            )
        ]
        indexed = sum(p.vector is not None for p in pool)

        if command.action == "read":
            return SelectionRs(
                ref=None,
                size=min(command.limit, len(pool)),
                indexed=sum(bool(p.vector) for p in pool[: command.limit]),
                records=tuple(p.record for p in pool[: command.limit]),
                more=len(pool) > command.limit,
            )

        ref = (
            s.ref
            if s.ref and not s.operation and not s.contains
            else self._save(
                scope=scope,
                points=pool,
            )
        )
        result = SelectionRs(
            ref=ref,
            size=len(pool),
            indexed=indexed,
        )

        match command.action:
            case "aggregate" | "cluster":
                return await self._groups(
                    command=command,
                    scope=scope,
                    points=pool,
                    result=result,
                )
            case "sample":
                return _sample(
                    command=command,
                    points=pool,
                    result=result,
                )
            case "compare":
                left = centroid(points=pool)
                right = centroid(points=[p for p in points if p.id in other])

                return replace(
                    result,
                    overlap=len(members & other),
                    other_size=len(other),
                    other_indexed=sum(
                        p.vector is not None for p in points if p.id in other
                    ),
                    cosine=similarity(
                        left=left,
                        right=right,
                    )
                    if left and right
                    else None,
                )
            case "similar":
                return await self._similar(
                    command=command,
                    points=pool,
                    result=result,
                )
            case _:
                return result

    def _save(
        self,
        *,
        scope: Snapshot,
        points: list[Point],
    ) -> str:
        return self._store.save(
            snapshot=replace(
                scope,
                members=frozenset(p.id for p in points),
            )
        )

    async def _similar(
        self,
        *,
        command: SelectionCm,
        points: list[Point],
        result: SelectionRs,
    ) -> SelectionRs:
        vector = centroid(points=points)

        if not vector:
            raise ValueError("no_vectors")

        target = await self._catalog.act(
            command=CatalogCm(
                sources=self._profile.sources & command.selection.sources,
                filters=command.target,
            )
        )

        if not target.catalog:
            raise PermissionError

        ids = {p.id for p in points}

        async with self._session.begin():
            ranked = await self._embeddings.rank(
                catalog=target.catalog,
                profile=self._profile,
                vector=vector,
                limit=command.limit + len(ids),
                kinds=frozenset({0, 1, 3}),
            )

        hits = tuple(
            m for m in ranked.matches if m.record.message.message_id not in ids
        )

        return replace(
            result,
            matches=hits[: command.limit],
            missing=ranked.missing,
            unsupported=ranked.unsupported,
            more=len(hits) > command.limit,
        )

    async def _groups(
        self,
        *,
        command: SelectionCm,
        scope: Snapshot,
        points: list[Point],
        result: SelectionRs,
    ) -> SelectionRs:
        groups: dict[str, list[Point]] = {}
        noise = 0

        if command.action == "cluster":
            groups = await asyncio.to_thread(clusters, points=points)
            noise = result.indexed - sum(map(len, groups.values()))
            keys = sorted(groups, key=lambda k: -len(groups[k]))

        else:
            for p in points:
                key = {
                    "day": str(p.at.date()),
                    "month": p.at.strftime("%Y-%m"),
                    "channel": str(p.record.source.channel_id),
                    "guild": str(p.record.source.guild_id),
                }[command.by]
                groups.setdefault(key, []).append(p)

            keys = sorted(groups)

        end = command.offset + command.limit
        rows = tuple(
            _describe(
                key=k,
                points=groups[k],
                ref=self._save(
                    scope=scope,
                    points=groups[k],
                ),
            )
            for k in keys[command.offset : end]
        )

        return replace(
            result,
            groups=rows,
            noise=noise,
            total_groups=len(groups),
            more=end < len(groups),
        )


def _describe(
    *,
    key: str,
    points: list[Point],
    ref: str,
) -> Group:
    center = centroid(points=points)
    scores = sorted(
        (
            (
                similarity(
                    left=center,
                    right=p.vector,
                ),
                str(p.id),
            )
            for p in points
            if center and p.vector
        ),
        reverse=True,
    )

    return Group(
        key=key,
        size=len(points),
        ref=ref,
        participants=len({p.record.message.author_id for p in points}),
        active_days=len({p.at.date() for p in points}),
        first_at=min(p.at for p in points),
        mean_length=sum(len(p.record.message.content or "") for p in points)
        / len(points),
        indexed=sum(p.vector is not None for p in points),
        anchors=tuple(mid for _, mid in scores[:3]),
        spread=1 - sum(s for s, _ in scores) / len(scores) if scores else None,
    )


def _sample(
    *,
    command: SelectionCm,
    points: list[Point],
    result: SelectionRs,
) -> SelectionRs:
    if command.sample == "first":
        points.reverse()

    elif command.sample == "random":
        Random(command.seed).shuffle(points)

    elif command.sample in ("central", "edge"):
        center = centroid(points=points)

        if not center:
            raise ValueError("no_vectors")

        ordered = sorted(
            (
                (
                    similarity(
                        left=center,
                        right=p.vector,
                    ),
                    p.id,
                    p,
                )
                for p in points
                if p.vector
            ),
            reverse=command.sample == "central",
        )
        points = [p for _, _, p in ordered]

    end = command.offset + command.limit

    return replace(
        result,
        records=tuple(p.record for p in points[command.offset : end]),
        more=end < len(points),
    )
