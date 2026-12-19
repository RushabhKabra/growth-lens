-- Average shelf price paid and regular (base) price by brand by week, one segment.
SELECT week_ending, brand,
       sum(dollars) / nullif(sum(units), 0) AS avg_price,
       sum(base_price * units) / nullif(sum(units), 0) AS base_price
FROM v_sales WHERE segment = $segment
GROUP BY 1, 2 ORDER BY 1, 2;
