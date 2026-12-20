-- Weekly sales by brand, segment and market, with the flags the pages filter on.
select f.WeekEnding as week_ending, w.L52Bucket as l52_bucket, p.Brand as brand, p.Segment as segment,
       p.IsOurs as is_ours, p.IsPrivateLabel as is_private_label, m.Banner as banner, m.Region as region,
       f.Market as market, sum(f.Dollars) as dollars, sum(f.Units) as units
from FactMarketSales f
join DimProduct p using (UPC)
join DimMarket m using (Market)
join DimWeek w using (WeekEnding)
group by all
