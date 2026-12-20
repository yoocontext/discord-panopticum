-- Only temporary tables in this session. Run with psql -X -v ON_ERROR_STOP=1.
BEGIN;
CREATE TEMP TABLE message (
    channel_id bigint NOT NULL,
    message_id bigint NOT NULL,
    author_id bigint NOT NULL,
    first_seen_at timestamptz NOT NULL,
    edited_at timestamptz,
    reply_to_id bigint,
    kind smallint NOT NULL,
    first_source smallint NOT NULL,
    content text,
    PRIMARY KEY (channel_id, message_id)
);

INSERT INTO message
SELECT 1000 + n % 100,
       1400000000000000000 + n * 4194304::bigint,
       2000 + (n * 17) % 10007,
       now(),
       CASE WHEN n % 20 = 0 THEN now() END,
       CASE WHEN n > 100 AND n % 5 = 0 THEN 1400000000000000000 + (n - 100) * 4194304::bigint END,
       CASE WHEN n > 100 AND n % 5 = 0 THEN 19 ELSE 0 END,
       1,
       repeat('я', 40)
FROM generate_series(1, 1000000) AS s(n);

CREATE TEMP TABLE attachment (
    channel_id bigint NOT NULL,
    message_id bigint NOT NULL,
    attachment_id bigint NOT NULL,
    PRIMARY KEY (channel_id, message_id, attachment_id),
    FOREIGN KEY (channel_id, message_id) REFERENCES message ON DELETE CASCADE
);

INSERT INTO attachment
SELECT channel_id, message_id, message_id + 1
FROM message WHERE (message_id >> 22) % 10 = 0;

ANALYZE message;
EXPLAIN (ANALYZE, COSTS OFF, TIMING OFF)
SELECT message_id, content FROM message
WHERE channel_id = 1042 AND message_id < 1400003000000000000
ORDER BY message_id DESC LIMIT 100;

SELECT pg_table_size('message') AS messages,
       pg_indexes_size('message') AS channel_pk,
       pg_total_relation_size('attachment') AS attachments,
       pg_total_relation_size('message') + pg_total_relation_size('attachment') AS total;

-- Same insertion order, with a filename, byte length and kind per attachment.
CREATE TEMP TABLE attachment_meta (
    channel_id bigint NOT NULL,
    message_id bigint NOT NULL,
    attachment_id bigint NOT NULL,
    size bigint NOT NULL,
    kind smallint NOT NULL,
    filename text NOT NULL,
    PRIMARY KEY (channel_id, message_id, attachment_id),
    FOREIGN KEY (channel_id, message_id) REFERENCES message ON DELETE CASCADE
);

INSERT INTO attachment_meta
SELECT channel_id, message_id, message_id + 1,
       245760, 1, 'image-' || message_id || '.png'
FROM message WHERE (message_id >> 22) % 10 = 0;

SELECT pg_total_relation_size('attachment_meta') AS with_metadata,
       pg_total_relation_size('attachment_meta') - pg_total_relation_size('attachment') AS extra,
       pg_total_relation_size('message') + pg_total_relation_size('attachment_meta') AS new_total;

-- Optional indexes, measured separately.
CREATE UNIQUE INDEX by_id ON message (message_id);
CREATE INDEX by_author ON message (author_id, message_id);
SELECT pg_relation_size('by_id') AS by_id, pg_relation_size('by_author') AS by_author;
ROLLBACK;
