-- ND count per live OS pilot x car: current week vs last week. Superset "everestfleet-prod-db" (MySQL 8).
-- Pilots = in hissab_driver_live_os on the as-of day (today if loaded, else yesterday).
-- ND day = car with the pilot that day and 0 trips (fleet_dailytrip + fleet_ola_dailytrip). Range ends yesterday.
WITH rng AS (
    SELECT DATE_SUB(CURDATE(), INTERVAL WEEKDAY(CURDATE()) + 7 DAY) AS d_from,
           DATE_SUB(CURDATE(), INTERVAL WEEKDAY(CURDATE()) DAY)     AS cw_start,
           CURDATE() - INTERVAL 1 DAY                               AS d_to,
           CASE WHEN (SELECT COUNT(*) FROM hissab_driver_live_os h
                      WHERE h.date = CURDATE() AND h.is_active = 1) > 5000
                THEN CURDATE() ELSE CURDATE() - INTERVAL 1 DAY END   AS los_day
),
los AS (
    SELECT DISTINCT h.driver_id
    FROM hissab_driver_live_os h
    WHERE h.is_active = 1 AND h.date = (SELECT los_day FROM rng)
),
a AS (
    SELECT d.date, ca.driver_id, ca.car_id
    FROM (
        SELECT ca.car_id, ca.driver_id,
               DATE(ca.allocation_date) AS allocation_date,
               COALESCE(DATE(cd.date), CURDATE()) AS jama_date
        FROM car_allocation ca
        JOIN los l ON l.driver_id = ca.driver_id
        LEFT JOIN car_deallocation cd ON cd.id = ca.deallocation_id
        WHERE ca.deactivation_date IS NULL
    ) ca
    JOIN ef_date_today d ON d.date BETWEEN ca.allocation_date AND ca.jama_date
    WHERE d.date BETWEEN (SELECT d_from FROM rng) AND (SELECT d_to FROM rng)
),
te AS (
    SELECT DATE(date) AS dt, car_id
    FROM fleet_dailytrip
    WHERE trips > 0 AND car_id IS NOT NULL
      AND date BETWEEN (SELECT d_from FROM rng) AND (SELECT d_to FROM rng)
    UNION
    SELECT DATE(date) AS dt, car_id
    FROM fleet_ola_dailytrip
    WHERE trips > 0 AND car_id IS NOT NULL
      AND date BETWEEN (SELECT d_from FROM rng) AND (SELECT d_to FROM rng)
),
nd AS (
    SELECT a.driver_id, a.car_id,
           COUNT(DISTINCT CASE WHEN te.car_id IS NULL AND a.date >= (SELECT cw_start FROM rng) THEN a.date END) AS cw_nd,
           COUNT(DISTINCT CASE WHEN te.car_id IS NULL AND a.date <  (SELECT cw_start FROM rng) THEN a.date END) AS lw_nd
    FROM a
    LEFT JOIN te ON te.car_id = a.car_id AND te.dt = a.date
    GROUP BY a.driver_id, a.car_id
)
SELECT
    fd.employee_id          AS `Employee ID`,
    fc.car_number           AS `Car No`,
    COALESCE(nd.cw_nd, 0)   AS `Current Week ND Count`,
    COALESCE(nd.lw_nd, 0)   AS `Last Week ND Count`
FROM los l
JOIN fleet_driver fd ON fd.id = l.driver_id
LEFT JOIN nd ON nd.driver_id = l.driver_id
LEFT JOIN fleet_car fc ON fc.id = nd.car_id
ORDER BY fd.employee_id, fc.car_number;
