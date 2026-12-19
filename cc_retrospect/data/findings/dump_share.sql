-- title: Whole-file dump share of file reads (Read without range, cat, sed -n '1,200+p')
-- label: measured
-- min_n: 100
SELECT agent AS label, SUM(is_dump) AS k, COUNT(*) AS n FROM calls
WHERE is_read AND read_path_hash IS NOT NULL GROUP BY agent;
