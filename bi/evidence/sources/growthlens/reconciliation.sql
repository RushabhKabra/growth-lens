select Market as market, WeekEnding as week_ending, POSUnits as pos_units, ShipmentUnits as shipment_units,
       SyndicatedUnits as syndicated_units, POSToShipRatio as pos_to_ship, POSToShipNorm as pos_to_ship_norm,
       FlagPOSvsShip as flagged
from FactReconciliation
where POSUnits is not null
