-- title: Read-only calls that could be batched (runs of 2+ adjacent read-only calls; a run is a ceiling: about half are search-then-read)
-- label: measured
-- min_n: 100
WITH o AS (
  SELECT agent, session_id_hash AS s, is_readonly AS ro,
         SUM(1 - is_readonly) OVER (PARTITION BY session_id_hash ORDER BY seq) AS grp
  FROM calls),
runs AS (SELECT agent, COUNT(*) AS len FROM o WHERE ro = 1 GROUP BY agent, s, grp HAVING COUNT(*) >= 2),
tot AS (SELECT agent, COUNT(*) AS n FROM calls GROUP BY agent),
agg AS (SELECT agent, SUM(len) AS in_runs, SUM(len - 1) AS saved FROM runs GROUP BY agent)
SELECT t.agent || ': calls in read-only runs' AS label, COALESCE(a.in_runs, 0) AS k, t.n AS n FROM tot t LEFT JOIN agg a USING (agent)
UNION ALL
SELECT t.agent || ': round trips saved if batched', COALESCE(a.saved, 0), t.n FROM tot t LEFT JOIN agg a USING (agent)
ORDER BY 1;
