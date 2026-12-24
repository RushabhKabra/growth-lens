-- Possible out-of-stocks from store POS: store-item-weeks that sold far below what the store
-- normally sells, while the store still sent sales for its other items (so it isn't a feed gap).
--
-- Expected units = the store's normal share of the item's sales in the retailer's other stores
-- in the same region (median over the previous 13 weeks) x what those stores sold this week.
-- Promotions, holidays and seasons hit every store at once, so they cancel out.
-- Flagged when expected >= $min_expected units and actual < $max_ratio x expected.
WITH active AS (               -- store-weeks the feed covers: the store sent at least one item
  SELECT DISTINCT banner, region, store, week_ending FROM fact_pos
), pairs AS (                  -- store-items the store carries, from their first sale on
  SELECT banner, region, store, upc, min(week_ending) AS first_week FROM fact_pos GROUP BY ALL
), grid AS (
  SELECT p.banner, p.region, p.store, p.upc, a.week_ending,
         coalesce(f.units, 0) AS units, coalesce(f.dollars, 0) AS dollars
  FROM pairs p
  JOIN active a ON a.banner = p.banner AND a.region = p.region AND a.store = p.store AND a.week_ending >= p.first_week
  LEFT JOIN fact_pos f ON f.store = p.store AND f.upc = p.upc AND f.week_ending = a.week_ending
), mkt AS (
  SELECT *, sum(units) OVER (PARTITION BY banner, region, upc, week_ending) - units AS others
  FROM grid
), hist AS (
  SELECT *,
         median(units / nullif(others, 0)) OVER w AS normal_ratio,
         count(*) FILTER (WHERE units > 0) OVER w AS weeks_selling,
         sum(dollars) OVER w / nullif(sum(units) OVER w, 0) AS unit_price
  FROM mkt
  WINDOW w AS (PARTITION BY store, upc ORDER BY week_ending ROWS BETWEEN 13 PRECEDING AND 1 PRECEDING)
), scored AS (
  SELECT *, normal_ratio * others AS expected FROM hist WHERE weeks_selling >= 10
)
SELECT s.banner, s.region, s.store, s.upc, p.description, p.brand, p.segment, s.week_ending,
       s.units, round(s.expected, 1) AS expected,
       CASE WHEN s.units = 0 THEN 'empty' ELSE 'low' END AS kind,
       s.expected - s.units AS lost_units,
       (s.expected - s.units) * s.unit_price AS lost_dollars
FROM scored s JOIN dim_product p USING (upc)
WHERE s.expected >= $min_expected AND s.units < $max_ratio * s.expected
ORDER BY s.week_ending, s.banner, s.store, s.upc;
