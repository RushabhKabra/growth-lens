-- Drill-down: weekly units by source for one banner x region.
SELECT week_ending, syn_units, pos_units, ship_units, pos_to_ship, pos_to_ship_norm,
       syn_to_pos, flag_pos_vs_ship, flag_syn_vs_pos
FROM recon_weekly WHERE banner = $banner AND region = $region ORDER BY 1;
