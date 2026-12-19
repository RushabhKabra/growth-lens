-- Analysis-ready view: syndicated sales with every dimension attached.
CREATE OR REPLACE VIEW v_sales AS
SELECT f.week_ending, w.year, w.week_of_year, w.period_4wk, w.l52_bucket,
       f.market, m.banner, m.region,
       f.upc, p.description, p.brand, p.manufacturer, p.segment, p.category,
       p.is_ours, p.is_private_label,
       f.dollars, f.units, f.avg_price, f.base_price, f.acv, f.on_promo
FROM fact_market_sales f
JOIN dim_product p USING (upc)
JOIN dim_market m USING (market)
JOIN dim_week w USING (week_ending);
