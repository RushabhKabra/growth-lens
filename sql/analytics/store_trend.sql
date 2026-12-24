-- One store's weekly sales of our items, latest 52 weeks, against the same week a year earlier.
-- A week the store sent no data at all is null (a feed gap), not zero.
WITH latest AS (SELECT max(week_ending) AS w FROM fact_pos),
weeks AS (SELECT week_ending FROM dim_week, latest WHERE week_ending > w - INTERVAL 728 DAY AND week_ending <= w),
s AS (SELECT week_ending, sum(dollars) AS dollars, sum(units) AS units FROM fact_pos WHERE store = $store GROUP BY 1),
x AS (SELECT w.week_ending, s.dollars, s.units FROM weeks w LEFT JOIN s USING (week_ending))
SELECT a.week_ending, a.dollars, a.units, ya.dollars AS dollars_ya
FROM x a LEFT JOIN x ya ON ya.week_ending = a.week_ending - INTERVAL 364 DAY, latest
WHERE a.week_ending > latest.w - INTERVAL 364 DAY
ORDER BY 1;
