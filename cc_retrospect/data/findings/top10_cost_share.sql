-- title: Share of total cost from the 10 costliest sessions (sub-agents rolled into their parent; costs exclude unpriced models)
-- label: measured
-- min_n: 30
WITH RECURSIVE root(id, root_id, depth) AS (
  SELECT session_id_hash, session_id_hash, 0 FROM sessions
  WHERE parent_hash IS NULL OR parent_hash NOT IN (SELECT session_id_hash FROM sessions)
  UNION ALL
  SELECT s.session_id_hash, r.root_id, r.depth + 1 FROM sessions s JOIN root r ON s.parent_hash = r.id WHERE r.depth < 10),
rolled AS (SELECT root_id, SUM(s.cost_usd) AS cost FROM root JOIN sessions s ON s.session_id_hash = root.id GROUP BY root_id),
agent_of AS (SELECT s.session_id_hash AS root_id, s.agent FROM sessions s WHERE s.session_id_hash IN (SELECT root_id FROM root))
SELECT a.agent AS label,
  (SELECT SUM(cost) FROM (SELECT r2.cost FROM rolled r2 JOIN agent_of a2 USING (root_id) WHERE a2.agent = a.agent ORDER BY r2.cost DESC LIMIT 10))
    / NULLIF(SUM(r.cost), 0) AS value, COUNT(*) AS n
FROM rolled r JOIN agent_of a USING (root_id) GROUP BY a.agent;
