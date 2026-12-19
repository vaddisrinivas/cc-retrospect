-- title: Unpriced token share by agent and model (no public price: cost above counts these as $0, never guessed)
-- label: measured
-- min_n: 1
SELECT agent || ' / ' || model AS label, SUM(unpriced_tokens) * 1.0 / NULLIF(SUM(total_tokens), 0) AS value, COUNT(*) AS n
FROM sessions GROUP BY agent, model HAVING SUM(unpriced_tokens) > 0 ORDER BY SUM(unpriced_tokens) DESC;
