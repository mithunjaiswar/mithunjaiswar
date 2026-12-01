-- Dead KM per live OS pilot: current week vs last week (one row per pilot, all his cars added)
-- Source: jarvis.car_dead_km (1 row per car per day, loads next morning ~09:50)
-- Only days the car was with the pilot; only positive dead_km; GPS no-signal days (gps_status = 1) left out
WITH rng AS (
    SELECT DATE_SUB(CURDATE(), INTERVAL WEEKDAY(CURDATE()) + 7 DAY) AS d_from,
           DATE_SUB(CURDATE(), INTERVAL WEEKDAY(CURDATE()) DAY)     AS cw_start,
           -- last day loaded in car_dead_km
           LEAST(CURDATE() - INTERVAL 1 DAY,
                 (SELECT MAX(date) FROM jarvis.car_dead_km
                  WHERE date >= CURDATE() - INTERVAL 7 DAY)) AS d_to,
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
    SELECT DISTINCT d.date, al.driver_id, al.car_id
    FROM alloc al
    JOIN ef_date_today d ON d.date BETWEEN al.allocation_date AND al.jama_date
    WHERE d.date BETWEEN (SELECT d_from FROM rng) AND (SELECT d_to FROM rng)
),
dk AS (
    SELECT k.date AS dt, k.car_id,
           SUM(k.gps_km) AS gps_km,
           SUM(COALESCE(k.uber_km, 0) + COALESCE(k.ola_km, 0)) AS trip_km,
           SUM(GREATEST(k.dead_km, 0)) AS dead_km
    FROM jarvis.car_dead_km k
    WHERE k.is_active = 1 AND k.is_deleted = 0 AND COALESCE(k.gps_status, 0) = 0
      AND k.date BETWEEN (SELECT d_from FROM rng) AND (SELECT d_to FROM rng)
    GROUP BY k.date, k.car_id
),
x AS (
    SELECT a.driver_id,
           SUM(CASE WHEN a.date >= (SELECT cw_start FROM rng) THEN dk.gps_km  END) AS cw_gps,
           SUM(CASE WHEN a.date >= (SELECT cw_start FROM rng) THEN dk.trip_km END) AS cw_trip,
           SUM(CASE WHEN a.date >= (SELECT cw_start FROM rng) THEN dk.dead_km END) AS cw_dead,
           SUM(CASE WHEN a.date <  (SELECT cw_start FROM rng) THEN dk.gps_km  END) AS lw_gps,
           SUM(CASE WHEN a.date <  (SELECT cw_start FROM rng) THEN dk.trip_km END) AS lw_trip,
           SUM(CASE WHEN a.date <  (SELECT cw_start FROM rng) THEN dk.dead_km END) AS lw_dead
    FROM a
    LEFT JOIN dk ON dk.car_id = a.car_id AND dk.dt = a.date
    GROUP BY a.driver_id
)
SELECT
    fd.employee_id                  AS `Employee ID`,
    fc.car_number                   AS `Car No`,
    ROUND(COALESCE(x.cw_gps, 0))    AS `Current Week GPS KM`,
    ROUND(COALESCE(x.cw_trip, 0))   AS `Current Week Trip KM`,
    ROUND(COALESCE(x.cw_dead, 0))   AS `Current Week Dead KM`,
    ROUND(COALESCE(x.lw_gps, 0))    AS `Last Week GPS KM`,
    ROUND(COALESCE(x.lw_trip, 0))   AS `Last Week Trip KM`,
    ROUND(COALESCE(x.lw_dead, 0))   AS `Last Week Dead KM`,
    (SELECT d_to FROM rng)          AS `Data Till`
FROM los l
JOIN fleet_driver fd ON fd.id = l.driver_id
LEFT JOIN cur_car cc ON cc.driver_id = l.driver_id
LEFT JOIN fleet_car fc ON fc.id = cc.car_id
LEFT JOIN x ON x.driver_id = l.driver_id
ORDER BY fd.employee_id;
