WITH locx AS (
    SELECT DISTINCT ca.driver_id
    FROM car_allocation ca
    JOIN fleet_car_team fct ON fct.car_id = ca.car_id AND fct.end_date IS NULL
    JOIN fleet_team ft ON ft.id = fct.team_id
    WHERE ca.deallocation_id IS NULL
      AND ca.deactivation_date IS NULL
      AND ft.loc_id IN (93, 108)
),
wk AS (
    SELECT x.d, DATE_SUB(x.d, INTERVAL WEEKDAY(x.d) DAY) AS week_start
    FROM (
        SELECT CASE WHEN (SELECT COUNT(*) FROM hissab_driver_live_os h
                          WHERE h.date = CURRENT_DATE AND h.is_active = 1) > 5000
                    THEN CURRENT_DATE ELSE CURRENT_DATE - INTERVAL 1 DAY END AS d
    ) x
),
act AS (
    SELECT DISTINCT ca.driver_id, ca.car_id
    FROM car_allocation ca
    WHERE ca.deallocation_id IS NULL
      AND ca.deactivation_date IS NULL
      AND ca.allocation_date < CURRENT_DATE + INTERVAL 1 DAY
),
los AS (
    SELECT h.driver_id,
           MAX(CASE WHEN h.date = (SELECT d FROM wk) THEN h.live_os END) AS os_now,
           COALESCE(MAX(h.total_rent), 0) AS daily_rent,
           MAX(CASE WHEN h.date = (SELECT d FROM wk) THEN h.weekly_os END) AS weekly_os,
           COALESCE(SUM(h.recovery), 0) AS week_recovery
    FROM hissab_driver_live_os h
    JOIN (SELECT DISTINCT driver_id FROM act) ad ON ad.driver_id = h.driver_id
    WHERE h.is_active = 1
      AND h.date >= (SELECT week_start FROM wk)
      AND h.date <= (SELECT d FROM wk)
    GROUP BY h.driver_id
    HAVING MAX(CASE WHEN h.date = (SELECT d FROM wk) THEN h.live_os END) < 0
),
eip AS (
    SELECT DISTINCT a.driver_id
    FROM act a
    JOIN fleet_car_team fct ON fct.car_id = a.car_id
    JOIN fleet_team ft ON ft.id = fct.team_id
    JOIN common_utils_business_vertical_and_payment_model_mapping mp ON mp.id = ft.bv_pm_map_id
    JOIN common_utils_payment_model_types pm ON pm.id = mp.payment_model_id
    WHERE pm.name = 'Drive To Earn - EIP'
      AND fct.id = (SELECT MAX(f2.id) FROM fleet_car_team f2 WHERE f2.car_id = a.car_id)
),
multi AS (
    SELECT driver_id
    FROM act
    GROUP BY driver_id
    HAVING COUNT(DISTINCT car_id) >= 2
),
plan_all AS (
    SELECT dp.driver_id, pmt.name AS payment_model, bv.name AS business_vertical,
           MAX(CASE WHEN pmt.name = 'Drive To Earn - EIP' AND a.car_id IS NOT NULL THEN 1 ELSE 0 END)
               OVER (PARTITION BY dp.driver_id) AS is_eip,
           MAX(CASE WHEN bv.name = 'EV' AND a.car_id IS NOT NULL THEN 1 ELSE 0 END)
               OVER (PARTITION BY dp.driver_id) AS is_ev,
           MAX(CASE WHEN pmt.name = 'Own Now' AND a.car_id IS NOT NULL THEN 1 ELSE 0 END)
               OVER (PARTITION BY dp.driver_id) AS is_ownnow,
           ROW_NUMBER() OVER (PARTITION BY dp.driver_id
                              ORDER BY (a.car_id IS NULL), dp.activation_date DESC, dp.id DESC) AS rn
    FROM los l
    JOIN deposit_plan dp ON dp.driver_id = l.driver_id
    LEFT JOIN act a ON a.driver_id = dp.driver_id AND a.car_id = dp.car_id
    LEFT JOIN common_utils_payment_model_types pmt ON pmt.id = dp.payment_model_id
    LEFT JOIN common_utils_business_vertical bv ON bv.id = dp.business_vertical_id
    WHERE dp.status = 'allocated'
      AND dp.deactivation_date IS NULL
      AND dp.activation_date < CURRENT_DATE + INTERVAL 1 DAY
),
cand0 AS (
    SELECT l.driver_id, l.os_now, -l.os_now AS owed, l.daily_rent,
           CASE WHEN COALESCE(l.weekly_os, 0) >= 0 OR l.week_recovery >= -l.weekly_os THEN 1 ELSE 0 END AS weekly_paid,
           COALESCE(pl.is_eip, 0) AS is_eip,
           COALESCE(pl.is_ev, 0) AS is_ev,
           CASE WHEN pl.payment_model = 'Drive To Earn - EIP' THEN 'EIP'
                WHEN pl.business_vertical = 'EV' THEN 'EV'
                WHEN pl.is_ownnow = 1 THEN 'Own Now'
                WHEN pl.payment_model = 'Own Now' THEN 'Own Now'
                WHEN pl.payment_model = 'Drive To Own' THEN 'D2O'
                WHEN pl.payment_model = 'Drive To Earn - Single' THEN 'SINGLE'
                WHEN pl.payment_model = 'Rev Share' THEN 'Revenue Share'
                WHEN pl.payment_model = 'Fixed Pay' THEN 'Fixed Pay'
                ELSE 'Unknown' END AS rule_product
    FROM los l
    LEFT JOIN plan_all pl ON pl.driver_id = l.driver_id AND pl.rn = 1
),
cand AS (
    SELECT c.driver_id, c.os_now, c.owed, c.daily_rent, c.weekly_paid, c.rule_product
    FROM cand0 c
    WHERE c.is_eip = 0
      AND c.is_ev = 0
      AND c.rule_product NOT IN ('EIP', 'EV')
      AND c.driver_id NOT IN (SELECT driver_id FROM eip)
      AND NOT (c.rule_product IN ('Own Now', 'D2O') AND c.driver_id IN (SELECT driver_id FROM multi))
),
hab AS (
    SELECT z.driver_id, z.payment_habit
    FROM (
        SELECT h.driver_id, h.payment_habit,
               ROW_NUMBER() OVER (PARTITION BY h.driver_id ORDER BY h.week_start_date DESC, h.id DESC) AS rn
        FROM driver_repayment_habit h
        WHERE h.week_start_date < (SELECT week_start FROM wk)
          AND h.week_start_date >= (SELECT week_start FROM wk) - INTERVAL 35 DAY
          AND h.driver_id IN (SELECT driver_id FROM cand)
    ) z
    WHERE z.rn = 1
),
dep AS (
    SELECT t.driver_id, SUM(t.amount) AS deposit_sum
    FROM (
        SELECT sd.driver_id, ROUND(sdt.amount, 0) AS amount
        FROM cand k
        JOIN driver_security_deposit sd ON sd.driver_id = k.driver_id
        JOIN driver_security_deposit_transactions sdt ON sdt.driver_security_deposit_id = sd.id
        WHERE sdt.approved_by_id IS NOT NULL
          AND sdt.payment_order_id IS NOT NULL
          AND sdt.deactivation_date IS NULL
          AND sdt.type NOT IN ('OWNNOW_TO_OWNNOW', 'SD_TO_OWNNOW')
        UNION ALL
        SELECT dsa.driver_id, ROUND(dsa.amount, 0) AS amount
        FROM cand k
        JOIN driver_security_deposit_adjustment dsa ON dsa.driver_id = k.driver_id
        WHERE dsa.deactivation_date IS NULL
          AND dsa.type NOT IN ('OWNNOW_TO_OWNNOW', 'SD_TO_OWNNOW')
    ) t
    GROUP BY t.driver_id
),
p AS (
    SELECT k.*, GREATEST(COALESCE(d.deposit_sum, 0), 0) AS deposit_now,
           COALESCE(hb.payment_habit, 'Good') AS payment_habit,
           CASE COALESCE(hb.payment_habit, 'Good')
                WHEN 'Defaulter' THEN 1 WHEN 'Average' THEN 2 WHEN 'Good' THEN 3
                WHEN 'Very Good' THEN 4 WHEN 'Excellent' THEN 5 ELSE 3 END AS habit_rank
    FROM cand k
    LEFT JOIN dep d ON d.driver_id = k.driver_id
    LEFT JOIN hab hb ON hb.driver_id = k.driver_id
),
crit AS (
    SELECT p.driver_id
    FROM p
    WHERE p.owed >= p.deposit_now
       OR (p.rule_product = 'Own Now' AND p.owed >= 30000)
       OR (p.rule_product = 'D2O' AND p.deposit_now > 0 AND p.owed >= 0.7 * p.deposit_now)
       OR (p.rule_product = 'SINGLE' AND (p.deposit_now - p.owed) <= p.daily_rent)
)
SELECT p.driver_id
FROM p
LEFT JOIN crit c ON c.driver_id = p.driver_id
WHERE c.driver_id IS NULL
  AND p.driver_id NOT IN (SELECT driver_id FROM locx)
  AND NOT (p.rule_product IN ('Own Now', 'D2O') AND p.weekly_paid = 1 AND p.deposit_now >= 10000)
ORDER BY GREATEST(p.owed - p.deposit_now, 0) DESC, p.owed DESC, p.habit_rank, p.driver_id