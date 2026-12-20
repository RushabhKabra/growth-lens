-- Weekly series for one brand x segment in ONE market (banner x region), on the full
-- weekly calendar: weeks with no data come back as NULL units, so "the week after a
-- promo" is the next calendar week (Council 2 fixes 2 and 3).
-- competitor_promo = another brand in the same segment and market was on promo that week;
-- the baseline skips those weeks (Council 2 fix 6).
-- sibling_promo = another of OUR items in the same group (buns, loaves, breakfast) and market was
-- on promo; it pulls sales from this one, so those weeks are kept out of the baseline too.
WITH ours AS (
  SELECT week_ending, sum(units) AS units, sum(dollars) AS dollars,
         sum(base_price * units) / nullif(sum(units), 0) AS base_price,
         sum(dollars) / nullif(sum(units), 0) AS price,
         bool_or(on_promo) AS on_promo,
         sum(acv * units) / nullif(sum(units), 0) AS acv
  FROM v_sales
  WHERE brand = $brand AND segment = $segment AND market = $market
  GROUP BY 1
), comp AS (
  SELECT week_ending, bool_or(on_promo) AS competitor_promo
  FROM v_sales
  WHERE brand <> $brand AND segment = $segment AND market = $market
  GROUP BY 1
), sib AS (
  SELECT week_ending, bool_or(on_promo) AS sibling_promo
  FROM v_sales
  WHERE is_ours AND market = $market AND sibling_group(segment) = sibling_group($segment)
    AND NOT (brand = $brand AND segment = $segment)
  GROUP BY 1
)
SELECT w.week_ending, o.units, o.dollars, o.base_price, o.price, o.acv,
       coalesce(o.on_promo, false) AS on_promo,
       coalesce(c.competitor_promo, false) AS competitor_promo,
       coalesce(sb.sibling_promo, false) AS sibling_promo,
       (o.units IS NULL) AS missing_week
FROM dim_week w
LEFT JOIN ours o USING (week_ending)
LEFT JOIN comp c USING (week_ending)
LEFT JOIN sib sb USING (week_ending)
ORDER BY 1;
