-- Dollar share by brand by 4-week period, for one segment or the whole category.
WITH s AS (
  SELECT period_4wk, max(week_ending) AS period_end, brand, sum(dollars) AS dollars
  FROM v_sales WHERE ($segment = 'All' OR segment = $segment)
    AND ($region = 'All' OR region = $region)
    AND ($attr_upcs = [''] OR list_contains($attr_upcs, upc))
  GROUP BY 1, 3
)
SELECT period_4wk, max(period_end) OVER (PARTITION BY period_4wk) AS period_end, brand,
       dollars / sum(dollars) OVER (PARTITION BY period_4wk) AS share
FROM s ORDER BY 1, 3;
