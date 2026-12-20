-- UPC-A helpers. A retailer feed often drops the check digit (11 digits);
-- syndicated data always carries all 12. We normalize everything to 12.
CREATE OR REPLACE MACRO upc_digits(s) AS regexp_replace(CAST(s AS VARCHAR), '[^0-9]', '', 'g');

CREATE OR REPLACE MACRO upc_check_digit(s11) AS
  (10 - ((
      (CAST(s11[1] AS INT) + CAST(s11[3] AS INT) + CAST(s11[5] AS INT) + CAST(s11[7] AS INT)
     + CAST(s11[9] AS INT) + CAST(s11[11] AS INT)) * 3
     + CAST(s11[2] AS INT) + CAST(s11[4] AS INT) + CAST(s11[6] AS INT) + CAST(s11[8] AS INT)
     + CAST(s11[10] AS INT)) % 10)) % 10;

CREATE OR REPLACE MACRO upc12(s) AS
  CASE
    WHEN length(upc_digits(s)) = 12 THEN upc_digits(s)
    WHEN length(upc_digits(s)) = 11 THEN upc_digits(s) || CAST(upc_check_digit(upc_digits(s)) AS VARCHAR)
    ELSE lpad(upc_digits(s), 12, '0')
  END;

CREATE OR REPLACE MACRO province_region(p) AS
  CASE upper(p)
    WHEN 'ON' THEN 'Ontario' WHEN 'QC' THEN 'Quebec'
    WHEN 'AB' THEN 'West' WHEN 'BC' THEN 'West' WHEN 'SK' THEN 'West' WHEN 'MB' THEN 'West'
    WHEN 'NS' THEN 'Atlantic' WHEN 'NB' THEN 'Atlantic' WHEN 'PE' THEN 'Atlantic' WHEN 'NL' THEN 'Atlantic'
  END;

-- Our items that trade shoppers between them (a promo on one pulls sales from the others).
CREATE OR REPLACE MACRO sibling_group(seg) AS
  CASE
    WHEN seg IN ('Hamburger Buns', 'Hot Dog Buns') THEN 'buns'
    WHEN seg IN ('White Loaf', 'Whole Wheat Loaf', 'Multigrain Loaf') THEN 'loaves'
    WHEN seg IN ('Bagels', 'English Muffins') THEN 'breakfast'
    ELSE seg
  END;
