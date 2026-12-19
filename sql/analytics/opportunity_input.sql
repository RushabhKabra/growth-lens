-- Our UPC x market, latest 13 weeks: distribution, sales rate and price index vs segment competitors.
WITH l13 AS (
  SELECT * FROM v_sales
  WHERE week_ending > (SELECT max(week_ending) FROM v_sales) - INTERVAL 91 DAY
), ours AS (
  SELECT upc, description, brand, segment, market, banner, region,
         avg(acv) AS acv, sum(dollars) / 13 AS dollars_per_week,
         sum(base_price * units) / nullif(sum(units), 0) AS reg_price
  FROM l13 WHERE is_ours GROUP BY ALL
), comp AS (
  SELECT segment, market, sum(base_price * units) / nullif(sum(units), 0) AS comp_price
  FROM l13 WHERE NOT is_ours GROUP BY ALL
)
SELECT o.*, o.dollars_per_week / nullif(o.acv, 0) AS velocity,
       100 * o.reg_price / c.comp_price AS price_index
FROM ours o LEFT JOIN comp c USING (segment, market);
