-- title: Identical retry after failure (next call has the same tool and arguments)
-- label: measured
-- min_n: 100
SELECT agent AS label, SUM(COALESCE(next_sig = sig, 0)) AS k, COUNT(*) AS n FROM (
  SELECT agent, failed, sig, LEAD(sig) OVER (PARTITION BY session_id_hash ORDER BY seq) AS next_sig FROM calls)
WHERE failed GROUP BY agent;
