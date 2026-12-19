-- title: Experiment arms: call failure rate
-- label: measured
-- min_n: 100
SELECT e.arm AS label, SUM(c.failed) AS k, COUNT(*) AS n
FROM calls c JOIN exp e USING (session_id_hash) GROUP BY e.arm;
