-- title: Call failure rate by model, context below vs at-or-above 150k tokens
-- label: measured
-- min_n: 200
SELECT s.model || CASE WHEN c.ctx_tokens >= 150000 THEN ' >=150k' ELSE ' <150k' END AS label,
  SUM(c.failed) AS k, COUNT(*) AS n
FROM calls c JOIN sessions s USING (session_id_hash)
WHERE c.ctx_tokens IS NOT NULL AND s.model <> 'unknown' GROUP BY label ORDER BY n DESC LIMIT 12;
