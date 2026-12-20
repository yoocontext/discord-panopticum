BEGIN;
CREATE TEMP TABLE sample (LIKE discord.message INCLUDING DEFAULTS);
ALTER TABLE sample ADD PRIMARY KEY(channel_id,message_id);
INSERT INTO sample(channel_id,message_id,author_id,first_seen_at,kind,first_source,content,reply_to_id)
SELECT 1,i,i%500,now(),0,1,
    CASE WHEN i%5000=0 THEN 'проверка уведомлений E_42%' ELSE 'тест сообщения '||i END,
    CASE WHEN i%10=1 THEN i-1 END FROM generate_series(1,200000) i;
ANALYZE sample;
\set fts 'EXPLAIN (ANALYZE, BUFFERS) SELECT message_id FROM sample WHERE channel_id=1 AND to_tsvector(''russian'',content) @@ plainto_tsquery(''russian'',''уведомление'') ORDER BY ts_rank_cd(to_tsvector(''russian'',content),plainto_tsquery(''russian'',''уведомление'')) DESC,message_id DESC LIMIT 20;'
\set narrow 'EXPLAIN (ANALYZE, BUFFERS) SELECT message_id FROM sample WHERE channel_id=1 AND message_id BETWEEN 99900 AND 100100 AND to_tsvector(''russian'',content) @@ plainto_tsquery(''russian'',''уведомление'');'
\set replies 'EXPLAIN (ANALYZE, BUFFERS) SELECT message_id FROM sample WHERE channel_id=1 AND reply_to_id=100000 AND content IS NOT NULL;'
\set exact 'EXPLAIN (ANALYZE, BUFFERS) SELECT message_id FROM sample WHERE channel_id=1 AND strpos(content,''E_42%'')>0 ORDER BY message_id DESC LIMIT 20;'
:fts
:narrow
:replies
:exact
CREATE INDEX words ON sample USING gin(to_tsvector('russian',content));
CREATE INDEX replies ON sample(channel_id,reply_to_id,message_id) WHERE reply_to_id IS NOT NULL AND content IS NOT NULL;
ANALYZE sample;
:fts
:narrow
:replies
SELECT pg_size_pretty(pg_relation_size('words')),pg_size_pretty(pg_relation_size('replies'));
ROLLBACK;
