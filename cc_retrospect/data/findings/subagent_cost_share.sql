-- title: Sub-agent share of cost (n = root sessions; children are rolled into their parent; costs exclude unpriced models)
-- label: measured
-- min_n: 30
SELECT agent AS label, SUM(CASE WHEN is_subagent THEN cost_usd ELSE 0 END) / NULLIF(SUM(cost_usd), 0) AS value,
  SUM(CASE WHEN parent_hash IS NULL OR parent_hash NOT IN (SELECT session_id_hash FROM sessions) THEN 1 ELSE 0 END) AS n
FROM sessions GROUP BY agent;
