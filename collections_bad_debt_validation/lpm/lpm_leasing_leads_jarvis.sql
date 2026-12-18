/* LPM - LEASING pilots (Drive To Earn - Single, Renting Cars) to pitch DTO / Own Now. Jarvis only (MySQL).
   Same format as the DTO query: single car only, In List = tenure left > 427 days and not Defaulter. */
WITH oc AS (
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
      AND p.pm = 2          -- Drive To Earn - Single (leasing)
      AND p.bv = 1          -- Renting Cars (EV leasing excluded)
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
SELECT
    CURRENT_DATE             AS `As Of Date`,
    s.driver_id              AS `Driver ID`,
    s.employee_id            AS `Employee ID`,
    s.name                   AS `Pilot Name`,
    ci.name                  AS `City`,
    fc.car_number            AS `Car Number`,
    'Leasing'                AS `Current Product`,
    ct.tenure_left           AS `Tenure Left (days)`,
    p.payment_habit          AS `Payment Habit`,
    CASE WHEN COALESCE(ct.tenure_left, 0) > 427 AND COALESCE(p.payment_habit, '') <> 'Defaulter'
         THEN 'In List' ELSE 'Excluded' END AS `Status`,
    NULLIF(CONCAT_WS(', ',
        CASE WHEN ct.tenure_left IS NULL THEN 'No car tenure'
             WHEN ct.tenure_left <= 427 THEN 'Tenure left <= 427 days' END,
        CASE WHEN p.payment_habit = 'Defaulter' THEN 'Defaulter' END), '') AS `Excluded Because`
FROM sg s
LEFT JOIN ph p ON p.driver_id = s.driver_id AND p.rn = 1
LEFT JOIN ct ON ct.car_id = s.car_id AND ct.rn = 1
LEFT JOIN fleet_city ci ON ci.id = s.city_id
LEFT JOIN fleet_car fc ON fc.id = s.car_id
ORDER BY `Status` DESC, s.driver_id
