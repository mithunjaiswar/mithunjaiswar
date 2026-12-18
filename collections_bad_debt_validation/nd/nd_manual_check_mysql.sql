-- ND manual check: 1-2 pilots, day by day (last week Mon -> yesterday)
-- Employee IDs neeche IN (...) mein daalo
WITH emp AS (
    SELECT id AS driver_id, employee_id
    FROM fleet_driver
    WHERE employee_id IN ('ETM00000', 'ETM00001')
),
rng AS (
    SELECT DATE_SUB(CURDATE(), INTERVAL WEEKDAY(CURDATE()) + 7 DAY) AS d_from,
           CURDATE() - INTERVAL 1 DAY AS d_to
),
alloc AS (
    SELECT ca.driver_id, ca.car_id,
           DATE(ca.allocation_date) AS allocation_date,
           COALESCE(DATE(cd.date), CURDATE()) AS jama_date
    FROM car_allocation ca
    JOIN emp e ON e.driver_id = ca.driver_id
    LEFT JOIN car_deallocation cd ON cd.id = ca.deallocation_id
    WHERE ca.deactivation_date IS NULL
),
days AS (
    SELECT e.driver_id, e.employee_id, d.date
    FROM emp e
    JOIN ef_date_today d ON d.date BETWEEN (SELECT d_from FROM rng) AND (SELECT d_to FROM rng)
),
dc AS (   -- car(s) allocated on that day
    SELECT dy.driver_id, dy.date,
           GROUP_CONCAT(DISTINCT fc.car_number) AS alloc_cars,
           GROUP_CONCAT(DISTINCT al.car_id)     AS alloc_car_ids
    FROM days dy
    JOIN alloc al ON al.driver_id = dy.driver_id AND dy.date BETWEEN al.allocation_date AND al.jama_date
    LEFT JOIN fleet_car fc ON fc.id = al.car_id
    GROUP BY dy.driver_id, dy.date
),
t_car AS (   -- trips on the allocated car(s) that day (any driver)
    SELECT dy.driver_id, dy.date, SUM(t.trips) AS car_trips
    FROM days dy
    JOIN alloc al ON al.driver_id = dy.driver_id AND dy.date BETWEEN al.allocation_date AND al.jama_date
    JOIN fleet_dailytrip t ON t.car_id = al.car_id AND DATE(t.date) = dy.date AND t.trips > 0
    GROUP BY dy.driver_id, dy.date
),
t_drv AS (   -- trips by the pilot that day (any car, incl. car_id NULL)
    SELECT dy.driver_id, dy.date,
           SUM(t.trips) AS driver_trips,
           GROUP_CONCAT(DISTINCT COALESCE(t.car_number, 'NULL')) AS trip_cars
    FROM days dy
    JOIN fleet_dailytrip t ON t.driver_id = dy.driver_id AND DATE(t.date) = dy.date AND t.trips > 0
    GROUP BY dy.driver_id, dy.date
)
SELECT dy.employee_id,
       dy.date,
       DAYNAME(dy.date)                    AS day,
       dc.alloc_cars,
       COALESCE(tc.car_trips, 0)           AS car_trips,
       COALESCE(td.driver_trips, 0)        AS driver_trips,
       td.trip_cars,
       CASE WHEN dc.alloc_cars IS NULL THEN 'No car allocated'
            WHEN dy.date > (SELECT MAX(date) FROM fleet_dailytrip WHERE date >= CURDATE() - INTERVAL 7 DAY)
                 THEN 'Trip data not loaded'
            WHEN COALESCE(tc.car_trips, 0) + COALESCE(td.driver_trips, 0) = 0 THEN 'ND'
            ELSE 'Driven' END              AS status,
       (SELECT MAX(date) FROM fleet_dailytrip WHERE date >= CURDATE() - INTERVAL 7 DAY) AS trip_data_till
FROM days dy
LEFT JOIN dc    ON dc.driver_id = dy.driver_id AND dc.date = dy.date
LEFT JOIN t_car tc ON tc.driver_id = dy.driver_id AND tc.date = dy.date
LEFT JOIN t_drv td ON td.driver_id = dy.driver_id AND td.date = dy.date
ORDER BY dy.employee_id, dy.date;
