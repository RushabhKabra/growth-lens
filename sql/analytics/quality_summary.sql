SELECT check_name, severity, source, count(*) AS issues, sum(rows_affected) AS rows_affected,
       any_value(action) AS action
FROM dq_issues GROUP BY 1, 2, 3
ORDER BY CASE severity WHEN 'high' THEN 0 WHEN 'medium' THEN 1 ELSE 2 END, issues DESC;
