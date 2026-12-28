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
fc AS (
    SELECT c.id AS car_id
    FROM fleet_car c
    WHERE c.purchase_date >= '2026-04-01'
),
trip AS (
    SELECT t.car_id, SUM(t.trips) AS trips
    FROM fleet_dailytrip t
    JOIN fc ON fc.car_id = t.car_id
    WHERE t.trips > 0
    GROUP BY t.car_id
)
SELECT DISTINCT ca.driver_id, fc_c.name AS city , 'FT200 Pending' as primary_category
FROM car_allocation ca
LEFT JOIN fleet_driver fd_c ON fd_c.id = ca.driver_id
LEFT JOIN fleet_city fc_c ON fc_c.id = fd_c.city_id
JOIN fc ON fc.car_id = ca.car_id
LEFT JOIN trip tr ON tr.car_id = ca.car_id
WHERE ca.deactivation_date IS NULL
  AND ca.deallocation_id IS NULL
  AND DATE(ca.allocation_date) <= CURDATE()
  AND tr.trips > 0 AND tr.trips < 200
  AND ca.driver_id NOT IN (SELECT driver_id FROM eipx)
  AND ca.driver_id NOT IN (SELECT driver_id FROM locx)
ORDER BY ca.driver_id