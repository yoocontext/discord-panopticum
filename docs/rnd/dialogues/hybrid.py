"""Use an isolated local Postgres socket. SQL returns only ranking positions."""

import base64
import subprocess
from collections import Counter
from pathlib import Path


def encoded(
    *,
    text: str,
) -> str:
    return base64.b64encode(text.encode()).decode("ascii")


def lexical(
    *,
    socket: Path,
    queries: list,
    docs: dict,
) -> list[list]:
    assert socket.is_absolute()
    command = [
        "psql",
        "-X",
        "-qAt",
        "-h",
        str(socket),
        "-d",
        "postgres",
        "-v",
        "ON_ERROR_STOP=1",
    ]
    doc_lines = "\n".join(
        f"{i}\t{encoded(text=text)}" for i, text in enumerate(docs.values())
    )
    query_lines = "\n".join(
        f"{i}\t{encoded(text=row['query'])}" for i, row in enumerate(queries)
    )

    sql = f"""
    BEGIN;
    CREATE TEMP TABLE docs(i int, body text);
    CREATE TEMP TABLE questions(i int, body text);
    COPY docs FROM STDIN;
{doc_lines}
\\.
    COPY questions FROM STDIN;
{query_lines}
\\.
    WITH documents AS MATERIALIZED (
        SELECT i, to_tsvector('russian',
            convert_from(decode(body, 'base64'), 'UTF8')) AS doc
        FROM docs
    ), terms AS MATERIALIZED (
        SELECT i, to_tsquery('russian', array_to_string(
            tsvector_to_array(to_tsvector('russian',
                convert_from(decode(body, 'base64'), 'UTF8'))), ' | ')) AS q
        FROM questions
    )
    SELECT t.i,d.i FROM documents d JOIN terms t ON d.doc @@ t.q
    ORDER BY t.i, ts_rank_cd(d.doc,t.q) DESC, d.i;
    ROLLBACK;
    """

    rows = subprocess.run(
        command,
        input=sql,
        capture_output=True,
        text=True,
        check=True,
    )

    ordered = list(docs)
    results = [[] for _ in queries]

    for line in rows.stdout.splitlines():
        q, i = map(int, line.split("|"))
        results[q].append(ordered[i][0])

    return results


def fuse(
    *,
    lists: list[list],
) -> list:
    scores = Counter()

    for ranked in lists:
        for index, key in enumerate(ranked[:30], start=1):
            scores[key] += 1 / (60 + index)

    return [key for key, _ in scores.most_common()]
