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
oc AS (
    SELECT DISTINCT ca.driver_id, ca.car_id
    FROM car_allocation ca
    WHERE ca.deallocation_id IS NULL
      AND ca.deactivation_date IS NULL
      AND ca.allocation_date < CURRENT_DATE + INTERVAL 1 DAY
),
cnt AS (
    SELECT driver_id, COUNT(*) AS n_cars, MIN(car_id) AS car_id
    FROM oc
    GROUP BY driver_id
),
pl AS (
    SELECT c.driver_id, c.car_id, dp.payment_model_id AS pm, dp.business_vertical_id AS bv,
           ROW_NUMBER() OVER (PARTITION BY c.driver_id
                              ORDER BY (dp.car_id = c.car_id) DESC, dp.activation_date DESC, dp.id DESC) AS rn
    FROM cnt c
    JOIN deposit_plan dp ON dp.driver_id = c.driver_id
    WHERE c.n_cars < 2
      AND dp.status = 'allocated'
      AND dp.deactivation_date IS NULL
),
sg AS (
    SELECT p.driver_id, p.car_id, fd.employee_id, fd.name, fd.city_id
    FROM pl p
    JOIN fleet_driver fd ON fd.id = p.driver_id
    WHERE p.rn = 1
      AND p.pm = 6
      AND p.bv IN (1, 6)
      AND fd.employee_id IS NOT NULL
),
ph AS (
    SELECT dr.driver_id, dr.payment_habit,
           ROW_NUMBER() OVER (PARTITION BY dr.driver_id
                              ORDER BY dr.week_start_date DESC, dr.updated_at DESC, dr.id DESC) AS rn
    FROM sg s
    JOIN driver_repayment_habit dr ON dr.driver_id = s.driver_id
    WHERE dr.created_at >= CURRENT_DATE - INTERVAL 56 DAY
      AND dr.payment_habit IS NOT NULL
      AND dr.deactivation_date IS NULL
      AND dr.week_start_date >= CURRENT_DATE - INTERVAL 56 DAY
),
ct AS (
    SELECT t.car_id, t.car_max_tenure - t.total_tenure AS tenure_left,
           ROW_NUMBER() OVER (PARTITION BY t.car_id ORDER BY COALESCE(t.updated_at, t.created_at) DESC) AS rn
    FROM car_tenure t
    JOIN (SELECT DISTINCT car_id FROM sg) sc ON sc.car_id = t.car_id
)
SELECT s.driver_id
FROM sg s
LEFT JOIN ph p ON p.driver_id = s.driver_id AND p.rn = 1
LEFT JOIN ct ON ct.car_id = s.car_id AND ct.rn = 1
WHERE COALESCE(ct.tenure_left, 0) > 427
  AND COALESCE(p.payment_habit, '') <> 'Defaulter'
  AND s.driver_id NOT IN (SELECT driver_id FROM eipx)
  AND s.driver_id NOT IN (SELECT driver_id FROM locx)
ORDER BY s.driver_id