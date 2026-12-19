-- title: Re-read share of file reads (same file read again, no edit in between)
-- label: measured
-- min_n: 100
SELECT agent AS label, SUM(is_reread) AS k, COUNT(*) AS n FROM calls
WHERE is_read AND read_path_hash IS NOT NULL GROUP BY agent;
