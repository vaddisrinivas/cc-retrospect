-- title: Experiment arms: mean cost per session (USD; excludes unpriced models)
-- label: measured
-- min_n: 20
SELECT e.arm AS label, AVG(s.cost_usd) AS value, COUNT(*) AS n
FROM sessions s JOIN exp e USING (session_id_hash) GROUP BY e.arm;
