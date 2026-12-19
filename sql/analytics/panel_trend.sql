-- Household panel, Total Canada: penetration, buy rate and trips by brand by 4-week period.
-- Penetration is rebuilt from buyers and households so regions add up correctly.
WITH r AS (
  SELECT brand, period, period_end, region, buyers_000,
         buyers_000 / nullif(penetration_pct / 100, 0) AS households_000,
         buy_rate, trips_per_buyer
  FROM fact_panel
)
SELECT brand, period, max(period_end) AS period_end,
       100 * sum(buyers_000) / sum(households_000) AS penetration_pct,
       sum(buy_rate * buyers_000) / sum(buyers_000) AS buy_rate,
       sum(trips_per_buyer * buyers_000) / sum(buyers_000) AS trips_per_buyer
FROM r GROUP BY 1, 2 ORDER BY 2, 1;
