select Region as region, HolidayDate as holiday_date, year(HolidayDate) as year, Holiday as holiday,
       HolidayGroup as holiday_group, Kind as kind, ShoppingWeekEnding as shopping_week_ending
from DimHoliday
