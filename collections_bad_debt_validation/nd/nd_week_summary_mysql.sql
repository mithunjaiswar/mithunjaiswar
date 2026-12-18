-- ND (non-trip days) per pilot x car x week: last week + current week. Superset "everestfleet-prod-db" (MySQL 8).
-- Same logic as the user's query; only the dates are dynamic:
--   from Monday of last week to yesterday (today's trips are not complete yet).
WITH rng AS (
    SELECT DATE_SUB(CURDATE(), INTERVAL WEEKDAY(CURDATE()) + 7 DAY) AS d_from,
           CURDATE() - INTERVAL 1 DAY                                AS d_to
)
, x AS (SELECT
    DATE_SUB(a.date, INTERVAL WEEKDAY(a.date) DAY) AS week_start,
    CASE WHEN DATE_SUB(a.date, INTERVAL WEEKDAY(a.date) DAY) = DATE_SUB(CURDATE(), INTERVAL WEEKDAY(CURDATE()) DAY)
         THEN 'Current Week' ELSE 'Last Week' END AS week_type,
    fd.employee_id,
    fcar.car_number,
    COUNT(DISTINCT a.date) AS total_days_count,
    COUNT(DISTINCT CASE WHEN te.has_trip = 1 THEN a.date END) AS trip_days_count,
    COUNT(DISTINCT a.date) - COUNT(DISTINCT CASE WHEN te.has_trip = 1 THEN a.date END) AS non_trip_days_count,
    CONVERT_TZ(NOW(), 'UTC', 'Asia/Kolkata') AS last_updated
FROM (
    SELECT d.date, ca.driver_id, ca.car_id
    FROM (
        SELECT ca.car_id, ca.driver_id,
               DATE(ca.allocation_date) AS allocation_date,
               COALESCE(DATE(cd.date), CURDATE()) AS jama_date
        FROM car_allocation ca
        LEFT JOIN car_deallocation cd ON cd.id = ca.deallocation_id
        WHERE ca.deactivation_date IS NULL
    ) ca
    JOIN ef_date_today d ON d.date BETWEEN ca.allocation_date AND ca.jama_date
    WHERE d.date BETWEEN (SELECT d_from FROM rng) AND (SELECT d_to FROM rng)
) a
LEFT JOIN (
    SELECT DATE(date) AS dt, car_id, 1 AS has_trip
    FROM fleet_dailytrip
    WHERE trips > 0 AND car_id IS NOT NULL
      AND date BETWEEN (SELECT d_from FROM rng) AND (SELECT d_to FROM rng)
    UNION
    SELECT DATE(date) AS dt, car_id, 1 AS has_trip
    FROM fleet_ola_dailytrip
    WHERE trips > 0 AND car_id IS NOT NULL
      AND date BETWEEN (SELECT d_from FROM rng) AND (SELECT d_to FROM rng)
) te ON te.car_id = a.car_id AND te.dt = a.date
LEFT JOIN fleet_driver fd ON fd.id = a.driver_id
LEFT JOIN fleet_car fcar ON fcar.id = a.car_id
GROUP BY 1, 2, 3, 4
)
SELECT week_start, week_type,
       COUNT(*) AS pilot_car_rows,
       COUNT(DISTINCT employee_id) AS pilots,
       SUM(total_days_count) AS car_days,
       SUM(trip_days_count) AS trip_days,
       SUM(non_trip_days_count) AS nd_days,
       COUNT(DISTINCT CASE WHEN non_trip_days_count > 0 THEN employee_id END) AS pilots_with_nd,
       COUNT(DISTINCT CASE WHEN trip_days_count = 0 THEN employee_id END) AS pilots_zero_trip_rows
FROM x GROUP BY 1, 2 ORDER BY 1