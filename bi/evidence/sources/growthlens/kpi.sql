select LatestWeek as latest_week, OurSalesL52 as our_sales_l52, OurSalesYoY as our_yoy, CategoryYoY as cat_yoy,
       OurShare as our_share, OurShareChgPts as our_share_chg_pts, PrivateLabelShare as pl_share,
       PrivateLabelShareChgPts as pl_share_chg_pts, PromoEventsL52 as promo_events, TradeSpendL52 as trade_spend,
       PromoNetL52 as promo_net, PromoNetL52Low95 as promo_net_low, PromoNetL52High95 as promo_net_high,
       PromoEventsCouldPayBack as events_could_pay_back, RetailerGainL52 as retailer_gain, MedianLift as median_lift,
       MedianNetLift as median_net_lift, Plan2027Events as plan_events, Plan2027OurMargin as plan_our_margin,
       Plan2027RetailerGain as plan_retailer_gain, Basis as basis
from KpiOverview
