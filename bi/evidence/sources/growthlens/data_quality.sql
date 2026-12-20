select CheckName as check_name, Severity as severity, Entity as entity, WeekEnding as week_ending,
       Detail as detail, RowsAffected as rows_affected, Status as status, Owner as owner
from FactDataQuality
