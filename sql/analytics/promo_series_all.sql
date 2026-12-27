-- promo_series.sql for every brand x segment x market at once: one pass over the sales instead of one per series.
-- The rules must stay the same as there; tests/test_faster_planner.py compares the two on every series.
WITH item AS (
  SELECT market, segment, brand, week_ending, sum(units) AS units, sum(dollars) AS dollars,
         sum(base_price * units) / nullif(sum(units), 0) AS base_price,
         sum(dollars) / nullif(sum(units), 0) AS price,
         sum(acv * units) / nullif(sum(units), 0) AS acv,
         bool_or(on_promo) AS on_promo,
         coalesce(bool_or(on_promo) FILTER (WHERE is_ours), false) AS our_promo
  FROM v_sales GROUP BY ALL
), segment_week AS (          -- how many brands were on promo
  SELECT market, segment, week_ending, count(*) FILTER (WHERE on_promo) AS n FROM item GROUP BY ALL
), group_week AS (            -- how many of our items were
  SELECT market, sibling_group(segment) AS grp, week_ending, count(*) FILTER (WHERE our_promo) AS n FROM item GROUP BY ALL
), series AS (
  SELECT DISTINCT market, segment, brand FROM item
)
SELECT s.brand, s.segment, s.market, w.week_ending, i.units, i.dollars, i.base_price, i.price, i.acv,
       coalesce(i.on_promo, false) AS on_promo,
       coalesce(c.n, 0) - CAST(coalesce(i.on_promo, false) AS INT) > 0 AS competitor_promo,
       coalesce(g.n, 0) - CAST(coalesce(i.our_promo, false) AS INT) > 0 AS sibling_promo,
       (i.units IS NULL) AS missing_week
FROM series s CROSS JOIN dim_week w
LEFT JOIN item i ON i.market = s.market AND i.segment = s.segment AND i.brand = s.brand AND i.week_ending = w.week_ending
LEFT JOIN segment_week c ON c.market = s.market AND c.segment = s.segment AND c.week_ending = w.week_ending
LEFT JOIN group_week g ON g.market = s.market AND g.grp = sibling_group(s.segment) AND g.week_ending = w.week_ending
ORDER BY 1, 2, 3, 4;
