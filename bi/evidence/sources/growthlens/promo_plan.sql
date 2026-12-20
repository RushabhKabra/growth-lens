select PlanYear as plan_year, Brand as brand, Segment as segment, Market as market, StartWeek as start_week,
       Weeks as weeks, Holiday as holiday, DiscountPct as discount_pct, FundingSharePct as funding_share,
       FundingMinPct as funding_min, FundingMaxPct as funding_max, NetIncrementalUnits as net_incremental_units,
       OurMargin as our_margin, RetailerGain as retailer_gain, JointValue as joint_value
from FactPromoPlan
