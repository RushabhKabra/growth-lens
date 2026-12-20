-- Premium (Hearthstone): sales growth by segment, latest 52 vs prior 52 (like-for-like),
-- and average distribution by region over the latest 13 weeks.
WITH g AS (
  SELECT segment,
         sum(dollars) FILTER (WHERE l52_bucket = 'L52') AS l52,
         sum(dollars) FILTER (WHERE l52_bucket = 'P52') AS p52
  FROM v_sales_lfl WHERE brand = 'Hearthstone' GROUP BY 1
), d AS (
  SELECT segment, region, avg(acv) AS acv FROM v_sales
  WHERE brand = 'Hearthstone' AND week_ending > (SELECT max(week_ending) FROM v_sales) - INTERVAL 91 DAY
  GROUP BY ALL
)
SELECT g.segment, g.l52, g.l52 / g.p52 - 1 AS yoy, d.region, d.acv
FROM g JOIN d USING (segment) ORDER BY g.segment, d.region;
