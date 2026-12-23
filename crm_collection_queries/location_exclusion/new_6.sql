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
                 (SELECT MAX(date) FROM fleet_dailytrip
                  WHERE date >= CURDATE() - INTERVAL 7 DAY AND trips > 0)) AS d_to,
           CASE WHEN (SELECT COUNT(*) FROM hissab_driver_live_os h
                      WHERE h.date = CURDATE() AND h.is_active = 1) > 5000
                THEN CURDATE() ELSE CURDATE() - INTERVAL 1 DAY END AS los_day
),
act0 AS (
    SELECT DISTINCT ca.driver_id, ca.car_id
    FROM hissab_driver_live_os h
    JOIN car_allocation ca ON ca.driver_id = h.driver_id
    WHERE h.is_active = 1
      AND h.date = (SELECT los_day FROM rng)
      AND ca.deallocation_id IS NULL
      AND ca.deactivation_date IS NULL
      AND ca.allocation_date < CURDATE() + INTERVAL 1 DAY
),
team AS (
    SELECT fct.car_id, fct.team_id,
           ROW_NUMBER() OVER (PARTITION BY fct.car_id ORDER BY fct.created_at DESC, fct.id DESC) AS rn
    FROM fleet_car_team fct
    JOIN (SELECT DISTINCT car_id FROM act0 WHERE car_id IS NOT NULL) c ON c.car_id = fct.car_id
    WHERE fct.end_date IS NULL
),
excl AS (
    SELECT DISTINCT a0.driver_id
    FROM act0 a0
    JOIN team tm ON tm.car_id = a0.car_id AND tm.rn = 1
    JOIN fleet_team ft ON ft.id = tm.team_id
    WHERE ft.bv_pm_map_id IN (6, 13, 14, 21, 11, 12, 19, 20, 23)
),
act AS (
    SELECT DISTINCT a0.driver_id
    FROM act0 a0
    LEFT JOIN excl x ON x.driver_id = a0.driver_id
    WHERE x.driver_id IS NULL
),
alloc AS (
    SELECT ca.driver_id, ca.car_id,
           DATE(ca.allocation_date) AS allocation_date,
           COALESCE(DATE(cd.date), CURDATE()) AS jama_date
    FROM act k
    JOIN car_allocation ca ON ca.driver_id = k.driver_id
    LEFT JOIN car_deallocation cd ON cd.id = ca.deallocation_id
    WHERE ca.deactivation_date IS NULL
      AND ca.allocation_date < (SELECT d_to FROM rng) + INTERVAL 1 DAY
      AND (cd.date IS NULL OR cd.date >= (SELECT cw_start FROM rng))
),
a AS (
    SELECT DISTINCT d.date, al.driver_id, al.car_id
    FROM ef_date_today d
    JOIN alloc al ON d.date BETWEEN al.allocation_date AND al.jama_date
    WHERE d.date BETWEEN (SELECT cw_start FROM rng) AND (SELECT d_to FROM rng)
),
te AS (
    SELECT DATE(date) AS dt, car_id, driver_id
    FROM fleet_dailytrip
    WHERE trips > 0
      AND date BETWEEN (SELECT cw_start FROM rng) AND (SELECT d_to FROM rng)
    UNION
    SELECT DATE(date) AS dt, car_id, driver_id
    FROM fleet_ola_dailytrip
    WHERE trips > 0
      AND date BETWEEN (SELECT cw_start FROM rng) AND (SELECT d_to FROM rng)
),
te_car AS (
    SELECT DISTINCT dt, car_id FROM te WHERE car_id IS NOT NULL
),
te_drv AS (
    SELECT DISTINCT dt, driver_id FROM te WHERE driver_id IS NOT NULL
),
pd AS (
    SELECT a.driver_id, a.date,
           MAX(CASE WHEN tc.car_id IS NOT NULL OR tdv.driver_id IS NOT NULL THEN 1 ELSE 0 END) AS driven
    FROM a
    LEFT JOIN te_car tc ON tc.car_id = a.car_id AND tc.dt = a.date
    LEFT JOIN te_drv tdv ON tdv.driver_id = a.driver_id AND tdv.dt = a.date
    GROUP BY a.driver_id, a.date
)
SELECT driver_id
FROM pd
WHERE driven = 0
  AND driver_id NOT IN (SELECT driver_id FROM eipx)
  AND driver_id NOT IN (SELECT driver_id FROM locx)
GROUP BY driver_id
HAVING COUNT(*) > 2