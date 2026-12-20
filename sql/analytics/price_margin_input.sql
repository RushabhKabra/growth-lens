-- Regular (non-promo) weeks for one brand x segment, all markets: weekly units and the
-- unit-weighted regular shelf price, 26 weeks either side of a price-change date.
SELECT CASE WHEN week_ending < CAST($change_week AS DATE) THEN 'before' ELSE 'after' END AS period,
       week_ending,
       sum(units) AS units,
       sum(base_price * units) / nullif(sum(units), 0) AS reg_price
FROM v_sales
WHERE brand = $brand AND segment = $segment AND NOT on_promo
  AND week_ending >= CAST($change_week AS DATE) - INTERVAL 182 DAY
  AND week_ending <  CAST($change_week AS DATE) + INTERVAL 182 DAY
GROUP BY ALL ORDER BY week_ending;
