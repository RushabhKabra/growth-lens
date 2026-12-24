-- Weekly $ for the selected scope (and product tag, [''] = all) this year vs the same week a year ago (52 weeks back).
WITH w AS (
  SELECT week_ending, sum(dollars) AS dollars, sum(units) AS units
  FROM v_sales
  WHERE ($scope = 'all' OR is_ours) AND ($brand = 'All' OR brand = $brand)
    AND ($attr_upcs = [''] OR list_contains($attr_upcs, upc))
  GROUP BY 1
)
SELECT a.week_ending, a.dollars, a.units, ya.dollars AS dollars_ya, ya.units AS units_ya
FROM w a LEFT JOIN w ya ON ya.week_ending = a.week_ending - INTERVAL 364 DAY
WHERE a.week_ending > (SELECT max(week_ending) FROM w) - INTERVAL 364 DAY
ORDER BY 1;
