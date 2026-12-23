WITH locx AS (
    SELECT DISTINCT ca.driver_id
    FROM car_allocation ca
    JOIN fleet_car_team fct ON fct.car_id = ca.car_id AND fct.end_date IS NULL
    JOIN fleet_team ft ON ft.id = fct.team_id
    WHERE ca.deallocation_id IS NULL
      AND ca.deactivation_date IS NULL
      AND ft.loc_id IN (93, 108)
),
eipx AS (
    SELECT ca.driver_id
    FROM car_allocation ca
    JOIN deposit_plan dp ON dp.driver_id = ca.driver_id AND dp.car_id = ca.car_id
    JOIN common_utils_payment_model_types pmt ON pmt.id = dp.payment_model_id
    WHERE ca.deallocation_id IS NULL
      AND ca.deactivation_date IS NULL
      AND dp.status = 'allocated'
      AND dp.deactivation_date IS NULL
      AND pmt.name = 'Drive To Earn - EIP'
    UNION
    SELECT ca.driver_id
    FROM car_allocation ca
    JOIN fleet_car_team fct ON fct.car_id = ca.car_id
    JOIN fleet_team ft ON ft.id = fct.team_id
    WHERE ca.deallocation_id IS NULL
      AND ca.deactivation_date IS NULL
      AND ft.bv_pm_map_id IN (6, 13, 14, 21)
      AND fct.id = (SELECT MAX(f2.id) FROM fleet_car_team f2 WHERE f2.car_id = ca.car_id AND f2.end_date IS NULL)
    UNION
    SELECT ca.driver_id
    FROM car_allocation ca
    JOIN deposit_plan dp ON dp.driver_id = ca.driver_id AND dp.car_id = ca.car_id
    JOIN common_utils_payment_model_types pmt ON pmt.id = dp.payment_model_id
    JOIN (
        SELECT c2.driver_id
        FROM car_allocation c2
        WHERE c2.deallocation_id IS NULL
          AND c2.deactivation_date IS NULL
          AND c2.car_id IS NOT NULL
        GROUP BY c2.driver_id
        HAVING COUNT(DISTINCT c2.car_id) >= 2
    ) mc ON mc.driver_id = ca.driver_id
    WHERE ca.deallocation_id IS NULL
      AND ca.deactivation_date IS NULL
      AND dp.status = 'allocated'
      AND dp.deactivation_date IS NULL
      AND pmt.name IN ('Own Now', 'Drive To Own')
),
rng AS (
    SELECT DATE_SUB(CURDATE(), INTERVAL WEEKDAY(CURDATE()) DAY) AS cw_start,
           LEAST(CURDATE() - INTERVAL 1 DAY,
                 (SELECT date FROM fleet_dailytrip
                  WHERE date >= CURDATE() - INTERVAL 7 DAY AND trips > 0
                  ORDER BY date DESC LIMIT 1)) AS d_to,
           CASE WHEN (SELECT COUNT(*) FROM hissab_driver_live_os h
                      WHERE h.date = CURDATE() AND h.is_active = 1) > 5000
                THEN CURDATE() ELSE CURDATE() - INTERVAL 1 DAY END AS los_day
),
los AS (
    SELECT DISTINCT h.driver_id
    FROM hissab_driver_live_os h
    WHERE h.is_active = 1 AND h.date = (SELECT los_day FROM rng)
),
cars AS (
    SELECT ca.driver_id, MIN(ca.car_id) AS car_id,
           GREATEST(MIN(DATE(ca.allocation_date)), (SELECT cw_start FROM rng)) AS from_date
    FROM los l
    JOIN car_allocation ca ON ca.driver_id = l.driver_id
    WHERE ca.deallocation_id IS NULL
      AND ca.deactivation_date IS NULL
      AND ca.car_id IS NOT NULL
    GROUP BY ca.driver_id
    HAVING COUNT(DISTINCT ca.car_id) = 1
       AND from_date <= (SELECT d_to FROM rng)
),
team AS (
    SELECT fct.car_id, fct.loc_id, fct.team_id,
           ROW_NUMBER() OVER (PARTITION BY fct.car_id ORDER BY fct.created_at DESC, fct.id DESC) AS rn
    FROM fleet_car_team fct
    JOIN (SELECT DISTINCT car_id FROM cars) c ON c.car_id = fct.car_id
    WHERE fct.end_date IS NULL
),
guide AS (
    SELECT LOWER(g.car_type) AS car_type, g.loc_id, g.vertical_payment_id, g.min_trips, g.rent,
           MAX(g.rent) OVER (PARTITION BY LOWER(g.car_type), g.loc_id, g.vertical_payment_id) AS top_rent
    FROM fleet_leasing_rentalguide g
    WHERE g.max_trips >= g.min_trips
      AND g.start_date <= (SELECT cw_start FROM rng)
      AND (g.end_date IS NULL OR g.end_date >= (SELECT cw_start FROM rng))
),
target AS (
    SELECT car_type, loc_id, vertical_payment_id, MIN(min_trips) AS target_trips
    FROM guide
    WHERE rent < top_rent
    GROUP BY car_type, loc_id, vertical_payment_id
),
car_target AS (
    SELECT c.driver_id, c.car_id, c.from_date, tg.target_trips
    FROM cars c
    JOIN team tm ON tm.car_id = c.car_id AND tm.rn = 1
    JOIN fleet_team ft ON ft.id = tm.team_id
    JOIN fleet_leasing_car_model cm ON cm.car_id = c.car_id AND cm.end_date IS NULL
    JOIN target tg
      ON tg.vertical_payment_id = ft.bv_pm_map_id
     AND tg.loc_id = tm.loc_id
     AND tg.car_type = LOWER(cm.model_type)
    WHERE ft.bv_pm_map_id NOT IN (6, 13, 14, 21, 11, 12, 19, 20, 23)
),
done AS (
    SELECT ct.driver_id, SUM(t.trips) AS trips
    FROM car_target ct
    JOIN fleet_dailytrip t ON t.car_id = ct.car_id AND t.date >= ct.from_date
    WHERE t.trips > 0
      AND t.date BETWEEN (SELECT cw_start FROM rng) AND (SELECT d_to FROM rng)
    GROUP BY ct.driver_id
)
SELECT ct.driver_id
FROM car_target ct
CROSS JOIN rng r
LEFT JOIN done d ON d.driver_id = ct.driver_id
WHERE COALESCE(d.trips, 0) * (7 - DATEDIFF(ct.from_date, r.cw_start))
      < ct.target_trips * (DATEDIFF(r.d_to, ct.from_date) + 1)
  AND ct.driver_id NOT IN (SELECT driver_id FROM eipx)
  AND ct.driver_id NOT IN (SELECT driver_id FROM locx)
ORDER BY ct.driver_id