-- Uses v_sales_lfl: only market-weeks with data in both the latest and prior 52 weeks.
-- $ and units by a chosen dimension, L52 vs P52, with YoY % and contribution to total change.
-- $attr_upcs limits it to one product tag ([''] = no filter). With $dim = 'attribute' each
-- product counts once per tag it carries (untagged products show as 'No tag'), so rows can
-- overlap; contribution is still measured against the true prior-year total.
WITH tags AS (SELECT unnest($tag_upcs) AS upc, unnest($tag_names) AS attribute),
base AS (
  SELECT * FROM v_sales_lfl
  WHERE ($scope = 'all' OR is_ours)
    AND ($attr_upcs = [''] OR list_contains($attr_upcs, upc))
),
total AS (SELECT sum(dollars) FILTER (WHERE l52_bucket = 'P52') AS p52 FROM base),
d AS (
  SELECT CASE $dim WHEN 'brand' THEN b.brand WHEN 'banner' THEN b.banner WHEN 'region' THEN b.region
                   WHEN 'segment' THEN b.segment WHEN 'attribute' THEN coalesce(t.attribute, 'No tag')
                   ELSE b.description END AS name,
         sum(dollars) FILTER (WHERE l52_bucket = 'L52') AS dollars_l52,
         sum(dollars) FILTER (WHERE l52_bucket = 'P52') AS dollars_p52,
         sum(units)   FILTER (WHERE l52_bucket = 'L52') AS units_l52,
         sum(units)   FILTER (WHERE l52_bucket = 'P52') AS units_p52
  FROM base b LEFT JOIN tags t ON $dim = 'attribute' AND t.upc = b.upc
  GROUP BY 1
)
SELECT name, dollars_l52, dollars_p52, units_l52, units_p52,
       dollars_l52 / dollars_p52 - 1 AS yoy_pct,
       dollars_l52 - dollars_p52 AS change,
       (dollars_l52 - dollars_p52) / (SELECT p52 FROM total) AS contribution_pct
FROM d ORDER BY dollars_l52 DESC;
