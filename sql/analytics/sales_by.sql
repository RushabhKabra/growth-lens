-- Uses v_sales_lfl: only market-weeks with data in both the latest and prior 52 weeks.
-- $ and units by a chosen dimension, L52 vs P52, with YoY % and contribution to total change.
WITH d AS (
  SELECT CASE $dim WHEN 'brand' THEN brand WHEN 'banner' THEN banner WHEN 'region' THEN region
                   WHEN 'segment' THEN segment ELSE description END AS name,
         sum(dollars) FILTER (WHERE l52_bucket = 'L52') AS dollars_l52,
         sum(dollars) FILTER (WHERE l52_bucket = 'P52') AS dollars_p52,
         sum(units)   FILTER (WHERE l52_bucket = 'L52') AS units_l52,
         sum(units)   FILTER (WHERE l52_bucket = 'P52') AS units_p52
  FROM v_sales_lfl WHERE ($scope = 'all' OR is_ours)
  GROUP BY 1
)
SELECT name, dollars_l52, dollars_p52, units_l52, units_p52,
       dollars_l52 / dollars_p52 - 1 AS yoy_pct,
       dollars_l52 - dollars_p52 AS change,
       (dollars_l52 - dollars_p52) / sum(dollars_p52) OVER () AS contribution_pct
FROM d ORDER BY dollars_l52 DESC;
