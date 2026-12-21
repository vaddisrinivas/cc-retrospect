-- title: Full-file read within 3 calls of a grep/rg/ls/find/git/cat call, rtk-wrapped vs plain (association, not causation: rtk use differs by date, so it is confounded with model and time; "within-session" keeps only sessions that have both arms of that family)
-- label: measured
-- min_n: 100
-- max_rows: 120
WITH c AS (
  SELECT agent, session_id_hash AS s, seq, is_rtk, is_dump, shape,
         MAX(is_dump) OVER (PARTITION BY session_id_hash ORDER BY seq ROWS BETWEEN 1 FOLLOWING AND 3 FOLLOWING) AS f_dump,
         CASE WHEN is_rtk THEN CASE WHEN shape LIKE 'rtk proxy %' THEN substr(shape, 12) ELSE substr(shape, 5) END ELSE shape END AS inner
  FROM calls),
f AS (
  SELECT agent, s, is_rtk, shape, COALESCE(f_dump, 0) AS fd,
         substr(inner, 1, instr(inner || ' ', ' ') - 1) AS fam
  FROM c),
fam AS (SELECT *, CASE WHEN is_rtk THEN 'rtk' WHEN shape NOT LIKE '% | %' THEN 'plain-eligible' ELSE 'plain-other' END AS grp
  FROM f WHERE fam IN ('grep', 'rg', 'ls', 'find', 'git', 'cat')),
-- plain-eligible = single-segment plain call (no pipe, &&, ;), i.e. what rtk would have wrapped; redirects are not visible in a shape
-- arms: rtk, plain (all plain), eligible (single-segment plain only)
x AS (
  SELECT agent, s, fam, fd, 'rtk' AS arm FROM fam WHERE grp = 'rtk'
  UNION ALL SELECT agent, s, fam, fd, 'plain' FROM fam WHERE grp <> 'rtk'
  UNION ALL SELECT agent, s, fam, fd, 'eligible' FROM fam WHERE grp = 'plain-eligible'),
sess AS (SELECT DISTINCT agent, s, fam, arm FROM x),
u AS (
  SELECT agent, fam, arm, fd, 'all sessions' AS v, arm AS cmp FROM x
  UNION ALL  -- within-session: only sessions with rtk and the compared plain arm of that family; rtk rows appear once per comparison
  SELECT x.agent, x.fam, x.arm, x.fd, 'within-session', c.arm
  FROM x JOIN sess r ON r.agent = x.agent AND r.s = x.s AND r.fam = x.fam AND r.arm = 'rtk'
  JOIN (SELECT 'plain' AS arm UNION ALL SELECT 'eligible') c
  JOIN sess q ON q.agent = x.agent AND q.s = x.s AND q.fam = x.fam AND q.arm = c.arm
  WHERE x.arm IN ('rtk', c.arm)),
pooled AS (
  SELECT agent, 'all families' AS fam, arm, fd, v, cmp FROM u
  UNION ALL SELECT agent, fam, arm, fd, v, cmp FROM u),
rates AS (
  SELECT agent || ' ' || v || ' ' || fam || ': ' || arm || (CASE WHEN v = 'within-session' THEN ' (vs ' || cmp || ')' ELSE '' END)
           || ' followed by full read' AS label,
         SUM(fd) AS k, COUNT(*) AS n, (fam <> 'all families') AS per_fam, agent AS a, v, fam
  FROM pooled GROUP BY agent, v, fam, arm, cmp),
rerun AS (  -- rtk read of a path, then a plain read of the same path hash within 3 calls (path hash exists for reads only)
  SELECT a.agent || ' rtk read re-read without rtk within 3 calls' AS label,
         SUM(EXISTS (SELECT 1 FROM calls b WHERE b.session_id_hash = a.session_id_hash AND b.seq BETWEEN a.seq + 1 AND a.seq + 3
                     AND b.is_rtk = 0 AND b.read_path_hash = a.read_path_hash)) AS k, COUNT(*) AS n,
         0 AS per_fam, a.agent AS a, 'z' AS v, '' AS fam
  FROM calls a WHERE a.is_rtk = 1 AND a.read_path_hash IS NOT NULL GROUP BY a.agent)
SELECT label, k, n FROM (SELECT label, k, n, per_fam, a, v, fam FROM rates UNION ALL SELECT * FROM rerun)
WHERE n > 0 ORDER BY per_fam, a, v, fam, label;
