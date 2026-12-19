-- title: Poll share of calls (sleep loops, empty stdin, wait/status checks)
-- label: measured
-- min_n: 200
SELECT agent AS label, SUM(is_poll) AS k, COUNT(*) AS n FROM calls GROUP BY agent;
