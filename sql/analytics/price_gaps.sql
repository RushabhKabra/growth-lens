-- Price gap: our regular price vs each competitor's, same segment and market, latest 13 weeks.
-- Index 100 = parity. Weighted by units.
WITH r AS (
  SELECT segment, market, brand, is_ours,
         sum(base_price * units) / nullif(sum(units), 0) AS reg_price
  FROM v_sales
  WHERE week_ending > (SELECT max(week_ending) FROM v_sales) - INTERVAL 91 DAY
  GROUP BY ALL
)
SELECT o.segment, o.brand AS our_brand, c.brand AS competitor,
       avg(o.reg_price) AS our_price, avg(c.reg_price) AS competitor_price,
       100 * avg(o.reg_price / c.reg_price) AS price_index
FROM r o JOIN r c ON c.segment = o.segment AND c.market = o.market AND NOT c.is_ours
WHERE o.is_ours
GROUP BY ALL ORDER BY 1, 2, 3;
