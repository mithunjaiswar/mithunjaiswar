-- TPV = week ke total trips / week mein pilot ke paas jitni cars thi
WITH rng AS (
    SELECT DATE_SUB(CURDATE(), INTERVAL WEEKDAY(CURDATE()) + 7 DAY) AS d_from,
           DATE_SUB(CURDATE(), INTERVAL WEEKDAY(CURDATE()) DAY)     AS cw_start,
           -- last day loaded in fleet_dailytrip (loads next day ~10:30)
           LEAST(CURDATE() - INTERVAL 1 DAY,
                 (SELECT MAX(date) FROM fleet_dailytrip
                  WHERE date >= CURDATE() - INTERVAL 7 DAY AND trips > 0)) AS d_to,
           CASE WHEN (SELECT COUNT(*) FROM hissab_driver_live_os h
                      WHERE h.date = CURDATE() AND h.is_active = 1) > 5000
                THEN CURDATE() ELSE CURDATE() - INTERVAL 1 DAY END   AS los_day
),
los AS (
    SELECT DISTINCT h.driver_id
    FROM hissab_driver_live_os h
    WHERE h.is_active = 1 AND h.date = (SELECT los_day FROM rng)
),
alloc AS (
    SELECT ca.car_id, ca.driver_id, ca.allocation_date AS alloc_ts,
           DATE(ca.allocation_date) AS allocation_date,
           COALESCE(DATE(cd.date), CURDATE()) AS jama_date
    FROM car_allocation ca
    JOIN los l ON l.driver_id = ca.driver_id
    LEFT JOIN car_deallocation cd ON cd.id = ca.deallocation_id
    WHERE ca.deactivation_date IS NULL
),
cur_car AS (   -- latest car (for Car No column)
    SELECT driver_id, car_id FROM (
        SELECT driver_id, car_id,
               ROW_NUMBER() OVER (PARTITION BY driver_id ORDER BY alloc_ts DESC) AS rn
        FROM alloc) z
    WHERE rn = 1
),
a AS (   -- pilot x allocated day x car
    SELECT DISTINCT d.date, al.driver_id, al.car_id,
           CASE WHEN d.date >= (SELECT cw_start FROM rng) THEN 'CW' ELSE 'LW' END AS wk
    FROM alloc al
    JOIN ef_date_today d ON d.date BETWEEN al.allocation_date AND al.jama_date
    WHERE d.date BETWEEN (SELECT d_from FROM rng) AND (SELECT d_to FROM rng)
),
cars AS (   -- cars the pilot had in each week
    SELECT driver_id,
           COUNT(DISTINCT CASE WHEN wk = 'CW' THEN car_id END) AS cw_cars,
           COUNT(DISTINCT CASE WHEN wk = 'LW' THEN car_id END) AS lw_cars
    FROM a GROUP BY driver_id
),
te AS (   -- trip rows (car_id can be NULL, so keep driver_id too)
    SELECT CONCAT('u', id) AS rid, DATE(date) AS dt, car_id, driver_id, trips
    FROM fleet_dailytrip
    WHERE trips > 0 AND date BETWEEN (SELECT d_from FROM rng) AND (SELECT d_to FROM rng)
    UNION ALL
    SELECT CONCAT('o', id), DATE(date), car_id, driver_id, trips
    FROM fleet_ola_dailytrip
    WHERE trips > 0 AND date BETWEEN (SELECT d_from FROM rng) AND (SELECT d_to FROM rng)
),
tr AS (   -- each trip row counted once per pilot: on his allocated car OR by him (UNION removes dup)
    SELECT a.driver_id, a.wk, te.rid, te.trips
    FROM a JOIN te ON te.dt = a.date AND te.car_id = a.car_id
    UNION
    SELECT a.driver_id, a.wk, te.rid, te.trips
    FROM a JOIN te ON te.dt = a.date AND te.driver_id = a.driver_id
),
trips AS (
    SELECT driver_id,
           SUM(CASE WHEN wk = 'CW' THEN trips ELSE 0 END) AS cw_trips,
           SUM(CASE WHEN wk = 'LW' THEN trips ELSE 0 END) AS lw_trips
    FROM tr GROUP BY driver_id
)
SELECT
    fd.employee_id                                         AS `Employee ID`,
    fc.car_number                                          AS `Car No`,
    COALESCE(t.cw_trips, 0)                                AS `Current Week Trips`,
    COALESCE(c.cw_cars, 0)                                 AS `Current Week Cars`,
    ROUND(COALESCE(t.cw_trips, 0) / NULLIF(c.cw_cars, 0), 1) AS `Current Week TPV`,
    COALESCE(t.lw_trips, 0)                                AS `Last Week Trips`,
    COALESCE(c.lw_cars, 0)                                 AS `Last Week Cars`,
    ROUND(COALESCE(t.lw_trips, 0) / NULLIF(c.lw_cars, 0), 1) AS `Last Week TPV`,
    (SELECT d_to FROM rng)                                 AS `Trip Data Till`
FROM los l
JOIN fleet_driver fd ON fd.id = l.driver_id
LEFT JOIN cur_car cc ON cc.driver_id = l.driver_id
LEFT JOIN fleet_car fc ON fc.id = cc.car_id
LEFT JOIN cars c ON c.driver_id = l.driver_id
LEFT JOIN trips t ON t.driver_id = l.driver_id
ORDER BY fd.employee_id;
