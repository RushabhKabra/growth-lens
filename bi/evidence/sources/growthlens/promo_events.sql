select Brand as brand, Segment as segment, Market as market, StartWeek as start_week, Weeks as weeks,
       DiscountPct as discount_pct, LiftPct as lift_pct, NetLiftPct as net_lift_pct,
       IncrementalUnits as incremental_units, NetIncrementalUnits as net_incremental_units,
       CategoryIncrementalUnits as category_incremental_units, Spend as spend,
       IncrementalMargin as incremental_margin, IncrementalMargin - Spend as our_net, ROI as roi,
       BreakevenFundedPct as breakeven_funded_pct, RetailerGain as retailer_gain,
       RetailerBreakevenFundedPct as retailer_breakeven_funded_pct, WinWin as win_win,
       IncrementalMargin - Spend + RetailerGain as joint_value,
       StartWeek > (select max(WeekEnding) from DimWeek) - interval 364 day as in_l52
from FactPromoEvent
