-- Weekly units, prices and promo flag for one brand x segment x banner (summed over regions).
SELECT week_ending,
       sum(units) AS units, sum(dollars) AS dollars,
       sum(base_price * units) / nullif(sum(units), 0) AS base_price,
       sum(dollars) / nullif(sum(units), 0) AS price,
       bool_or(on_promo) AS on_promo
FROM v_sales
WHERE brand = $brand AND segment = $segment AND banner = $banner
GROUP BY 1 ORDER BY 1;
