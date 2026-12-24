-- Uses v_sales_lfl: only market-weeks with data in both the latest and prior 52 weeks.
-- Share L52 vs P52 by brand: gainers and losers. With a product tag ($attr_upcs), share of the tagged products only.
WITH s AS (
  SELECT brand, any_value(manufacturer) AS manufacturer, bool_or(is_ours) AS is_ours,
         sum(dollars) FILTER (WHERE l52_bucket = 'L52') AS d_l52,
         sum(dollars) FILTER (WHERE l52_bucket = 'P52') AS d_p52
  FROM v_sales_lfl WHERE ($segment = 'All' OR segment = $segment)
    AND ($region = 'All' OR region = $region)
    AND ($attr_upcs = [''] OR list_contains($attr_upcs, upc))
  GROUP BY 1
)
SELECT brand, manufacturer, is_ours, d_l52, d_p52,
       d_l52 / sum(d_l52) OVER () AS share_l52,
       d_p52 / sum(d_p52) OVER () AS share_p52,
       (d_l52 / sum(d_l52) OVER () - d_p52 / sum(d_p52) OVER ()) * 100 AS share_chg_pts
FROM s ORDER BY share_chg_pts DESC;
