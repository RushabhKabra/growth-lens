-- Model input: weekly rows per UPC x market for one brand and segment.
SELECT week_ending, week_of_year,
       datediff('week', (SELECT min(week_ending) FROM dim_week), week_ending) AS t,
       upc || '|' || market AS series,
       units, avg_price AS price, base_price, on_promo
FROM v_sales WHERE brand = $brand AND segment = $segment
ORDER BY series, week_ending;
