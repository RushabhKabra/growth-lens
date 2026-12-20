select Region as region, WeekEnding as week_ending, TempC as temp_c, TempNormalC as temp_normal_c,
       TempVsNormalC as temp_vs_normal_c, PrecipMm as precip_mm, Source as source
from FactWeather
