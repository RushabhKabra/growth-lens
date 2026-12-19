-- Promo calendar: which brand was on promo, where, in the latest 26 weeks.
-- avg_discount is measured over the items on promo only.
SELECT week_ending, banner, brand,
       count(DISTINCT upc) FILTER (WHERE on_promo) AS upcs_on_promo,
       round(1 - sum(dollars) FILTER (WHERE on_promo) / nullif(sum(base_price * units) FILTER (WHERE on_promo), 0), 3) AS avg_discount
FROM v_sales
WHERE week_ending > (SELECT max(week_ending) FROM v_sales) - INTERVAL 182 DAY
GROUP BY ALL HAVING count(DISTINCT upc) FILTER (WHERE on_promo) > 0
ORDER BY 1, 2, 3;
