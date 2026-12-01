WITH rng AS (
    SELECT DATE_SUB(CURDATE(), INTERVAL WEEKDAY(CURDATE()) + 7 DAY) AS d_from,
           DATE_SUB(CURDATE(), INTERVAL WEEKDAY(CURDATE()) DAY)     AS cw_start,
           -- last day that is actually loaded in fleet_dailytrip (loads next day ~10:30)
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
cur_car AS (   -- latest car of the pilot (for Car No column)
    SELECT driver_id, car_id FROM (
        SELECT driver_id, car_id,
               ROW_NUMBER() OVER (PARTITION BY driver_id ORDER BY alloc_ts DESC) AS rn
        FROM alloc) x
    WHERE rn = 1
),
a AS (   -- pilot x allocated day x car
    SELECT d.date, al.driver_id, al.car_id
    FROM alloc al
    JOIN ef_date_today d ON d.date BETWEEN al.allocation_date AND al.jama_date
    WHERE d.date BETWEEN (SELECT d_from FROM rng) AND (SELECT d_to FROM rng)
),
te AS (   -- trip days: by car OR by driver (some trip rows have car_id NULL)
    SELECT DATE(date) AS dt, car_id, driver_id
    FROM fleet_dailytrip
    WHERE trips > 0
      AND date BETWEEN (SELECT d_from FROM rng) AND (SELECT d_to FROM rng)
    UNION
    SELECT DATE(date) AS dt, car_id, driver_id
    FROM fleet_ola_dailytrip
    WHERE trips > 0
      AND date BETWEEN (SELECT d_from FROM rng) AND (SELECT d_to FROM rng)
),
te_car AS (SELECT DISTINCT dt, car_id    FROM te WHERE car_id    IS NOT NULL),
te_drv AS (SELECT DISTINCT dt, driver_id FROM te WHERE driver_id IS NOT NULL),
pd AS (   -- pilot x day: driven if ANY allocated car or the pilot has a trip
    SELECT a.driver_id, a.date,
           MAX(CASE WHEN tc.car_id IS NOT NULL OR tdv.driver_id IS NOT NULL THEN 1 ELSE 0 END) AS driven
    FROM a
    LEFT JOIN te_car tc  ON tc.car_id    = a.car_id    AND tc.dt  = a.date
    LEFT JOIN te_drv tdv ON tdv.driver_id = a.driver_id AND tdv.dt = a.date
    GROUP BY a.driver_id, a.date
),
nd AS (
    SELECT driver_id,
           SUM(CASE WHEN driven = 0 AND date >= (SELECT cw_start FROM rng) THEN 1 ELSE 0 END) AS cw_nd,
           SUM(CASE WHEN driven = 0 AND date <  (SELECT cw_start FROM rng) THEN 1 ELSE 0 END) AS lw_nd
    FROM pd
    GROUP BY driver_id
)
SELECT
    fd.employee_id          AS `Employee ID`,
    fc.car_number           AS `Car No`,
    COALESCE(nd.cw_nd, 0)   AS `Current Week ND Count`,
    COALESCE(nd.lw_nd, 0)   AS `Last Week ND Count`,
    (SELECT d_to FROM rng)  AS `Trip Data Till`
FROM los l
JOIN fleet_driver fd ON fd.id = l.driver_id
LEFT JOIN cur_car cc ON cc.driver_id = l.driver_id
LEFT JOIN fleet_car fc ON fc.id = cc.car_id
LEFT JOIN nd ON nd.driver_id = l.driver_id
ORDER BY fd.employee_id;
