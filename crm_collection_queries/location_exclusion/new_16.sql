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
)
SELECT DISTINCT ca.driver_id
FROM car_allocation ca
LEFT JOIN (
    SELECT DISTINCT g.car_id
    FROM fleet_gpsdata g
    WHERE g.date >= CURDATE() - INTERVAL 1 DAY
      AND g.date <= CURDATE()
      AND g.is_deleted = 0
) gok ON gok.car_id = ca.car_id
LEFT JOIN (
    SELECT DISTINCT d.car_id
    FROM car_dead_km d
    WHERE d.date = CURDATE() - INTERVAL 1 DAY
      AND d.gps_status = 1
) bad ON bad.car_id = ca.car_id
LEFT JOIN (
    SELECT fct.car_id, MAX(fct.id) AS fct_id
    FROM fleet_car_team fct
    WHERE fct.end_date IS NULL
    GROUP BY fct.car_id
) lt ON lt.car_id = ca.car_id
LEFT JOIN fleet_car_team t ON t.id = lt.fct_id
LEFT JOIN fleet_team ft ON ft.id = t.team_id
WHERE ca.deallocation_id IS NULL
  AND ca.deactivation_date IS NULL
  AND ca.car_id IS NOT NULL
  AND ca.driver_id IS NOT NULL
  AND (gok.car_id IS NULL OR bad.car_id IS NOT NULL)
  AND COALESCE(ft.bv_pm_map_id, 0) NOT IN (6, 13, 14, 21, 11, 12, 19, 20, 23)
  AND ca.driver_id NOT IN (SELECT driver_id FROM eipx)
  AND ca.driver_id NOT IN (SELECT driver_id FROM locx)
ORDER BY ca.driver_id