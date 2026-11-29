-- TPV (trips per vehicle per day) per live OS pilot x car: current week vs last week. Superset "everestfleet-prod-db" (MySQL 8).
-- Same population / car days as nd_live_os_pilots_mysql.sql.
-- Trips = SUM(trips) of fleet_dailytrip + fleet_ola_dailytrip on the days the car was with the pilot.
-- TPV = trips / car days (days the car was with the pilot). Range ends yesterday.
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
a AS (   -- one row per pilot x car x day the car was with the pilot
    SELECT DISTINCT d.date, ca.driver_id, ca.car_id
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
te AS (   -- trips per car per day
    SELECT dt, car_id, SUM(trips) AS trips FROM (
        SELECT DATE(date) AS dt, car_id, trips
        FROM fleet_dailytrip
        WHERE trips > 0 AND car_id IS NOT NULL
          AND date BETWEEN (SELECT d_from FROM rng) AND (SELECT d_to FROM rng)
        UNION ALL
        SELECT DATE(date) AS dt, car_id, trips
        FROM fleet_ola_dailytrip
        WHERE trips > 0 AND car_id IS NOT NULL
          AND date BETWEEN (SELECT d_from FROM rng) AND (SELECT d_to FROM rng)
    ) t
    GROUP BY dt, car_id
),
x AS (
    SELECT a.driver_id, a.car_id,
           SUM(CASE WHEN a.date >= (SELECT cw_start FROM rng) THEN COALESCE(te.trips, 0) ELSE 0 END) AS cw_trips,
           SUM(CASE WHEN a.date >= (SELECT cw_start FROM rng) THEN 1 ELSE 0 END)                     AS cw_days,
           SUM(CASE WHEN a.date <  (SELECT cw_start FROM rng) THEN COALESCE(te.trips, 0) ELSE 0 END) AS lw_trips,
           SUM(CASE WHEN a.date <  (SELECT cw_start FROM rng) THEN 1 ELSE 0 END)                     AS lw_days
    FROM a
    LEFT JOIN te ON te.car_id = a.car_id AND te.dt = a.date
    GROUP BY a.driver_id, a.car_id
)
SELECT
    fd.employee_id                                       AS `Employee ID`,
    fc.car_number                                        AS `Car No`,
    COALESCE(x.cw_trips, 0)                              AS `Current Week Trips`,
    COALESCE(x.cw_days, 0)                               AS `Current Week Car Days`,
    ROUND(x.cw_trips / NULLIF(x.cw_days, 0), 1)          AS `Current Week TPV`,
    COALESCE(x.lw_trips, 0)                              AS `Last Week Trips`,
    COALESCE(x.lw_days, 0)                               AS `Last Week Car Days`,
    ROUND(x.lw_trips / NULLIF(x.lw_days, 0), 1)          AS `Last Week TPV`
FROM los l
JOIN fleet_driver fd ON fd.id = l.driver_id
LEFT JOIN x ON x.driver_id = l.driver_id
LEFT JOIN fleet_car fc ON fc.id = x.car_id
ORDER BY fd.employee_id, fc.car_number;
