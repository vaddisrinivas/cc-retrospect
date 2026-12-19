-- title: Experiment arms: calls per session
-- label: measured
-- min_n: 20
SELECT e.arm AS label, AVG(s.n_calls) AS value, COUNT(*) AS n
FROM sessions s JOIN exp e USING (session_id_hash) GROUP BY e.arm;
