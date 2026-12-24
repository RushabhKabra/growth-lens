-- Every item in the category at one retailer, latest 52 weeks: sales, distribution and how hard
-- each point of distribution works. Retailers rank items this way when they cut the shelf.
--   acv          %ACV, regions weighted by the size of their category
--   per_point    dollars a week per point of %ACV (sales per point of distribution)
--   seg_share    the item's share of its segment's dollars at this retailer
-- Params: $banner
WITH m AS (
  SELECT market, sum(dollars) AS cat FROM v_sales_lfl
  WHERE banner = $banner AND l52_bucket = 'L52' GROUP BY 1
), i AS (
  SELECT s.upc, any_value(s.description) AS description, any_value(s.brand) AS brand,
         any_value(s.segment) AS segment, bool_or(s.is_ours) AS is_ours,
         sum(s.dollars) FILTER (WHERE s.l52_bucket = 'L52') AS dollars_l52,
         sum(s.dollars) FILTER (WHERE s.l52_bucket = 'P52') AS dollars_p52,
         sum(s.acv * m.cat) FILTER (WHERE s.l52_bucket = 'L52')
           / sum(m.cat) FILTER (WHERE s.l52_bucket = 'L52') AS acv
  FROM v_sales_lfl s JOIN m USING (market)
  WHERE s.banner = $banner
  GROUP BY s.upc
)
SELECT *,
       dollars_l52 / 52 / nullif(acv, 0) AS per_point,
       dollars_l52 / nullif(dollars_p52, 0) - 1 AS yoy_pct,
       dollars_l52 / sum(dollars_l52) OVER (PARTITION BY segment) AS seg_share,
       count(*) OVER (PARTITION BY segment) AS seg_items,
       rank() OVER (ORDER BY dollars_l52 / 52 / nullif(acv, 0) DESC) AS per_point_rank,
       count(*) OVER () AS items
FROM i
ORDER BY per_point DESC;
