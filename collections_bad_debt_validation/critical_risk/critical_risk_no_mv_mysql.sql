-- =====================================================================================
-- Critical Risk list for Superset SQL Lab, database "everestfleet-prod-db" (MySQL 8). No mv_* / analytics tables.
-- Same Critical rule as zero sheet raw_v2 "Risk - That Day (EOD)" (raw_v2_unified.sql, r2.eod):
--   owed = -live_os on the as-of day (today if today's live OS is loaded for > 5000 pilots, else yesterday)
--   Own Now               : owed >= 30,000
--   owed <= 0             : never critical (all other products)
--   D2O                   : deposit > 0 and owed >= 70% of deposit
--   SINGLE / EV           : deposit - owed <= daily rent (1 day of rent left before the deposit is used up)
--   Rev Share / Fixed Pay : deposit > 0 and owed >= deposit
--   EIP                   : owed >= 25,000
--   + always critical when owed >= deposit (Current OS Surpass SD = Yes)
-- Population = pilots with an open car allocation now.
-- Product = active deposit_plan on the current car (payment model + business vertical).
--   An EIP plan on any current car -> EIP rule (raw_v2 does the same).
--   Difference vs raw_v2: D2O-EIP / Own Now-EIP come from collections_bad_debt_mv there; here they follow the
--   plan's payment model, so a few EIP pilots get the D2O / Own Now rule.
-- =====================================================================================
WITH asof AS (
    SELECT CASE WHEN (SELECT COUNT(*) FROM hissab_driver_live_os h
                      WHERE h.date = CURRENT_DATE AND h.is_active = 1) > 5000
                THEN CURRENT_DATE ELSE CURRENT_DATE - INTERVAL 1 DAY END AS d
),
wk AS (
    SELECT d, DATE_SUB(d, INTERVAL WEEKDAY(d) DAY) AS week_start FROM asof
),
act AS (   -- open car allocations now
    SELECT ca.driver_id, ca.car_id
    FROM car_allocation ca
    WHERE ca.deallocation_id IS NULL AND ca.deactivation_date IS NULL
      AND DATE(ca.allocation_date) <= CURRENT_DATE
),
act_drv AS (SELECT DISTINCT driver_id FROM act),
cars AS (
    SELECT a.driver_id,
           COUNT(DISTINCT a.car_id) AS car_count,
           GROUP_CONCAT(DISTINCT fc.car_number ORDER BY fc.car_number SEPARATOR ', ') AS car_numbers,
           GROUP_CONCAT(DISTINCT fcm.name ORDER BY fcm.name SEPARATOR ', ') AS car_model
    FROM act a
    LEFT JOIN fleet_car fc ON fc.id = a.car_id
    LEFT JOIN fleet_car_model fcm ON fcm.id = fc.model_id
    GROUP BY a.driver_id
),
dplan_all AS (
    SELECT dp.driver_id, dp.city_id, pmt.name AS payment_model, bv.name AS business_vertical,
           MAX(CASE WHEN pmt.name = 'Drive To Earn - EIP' AND a.car_id IS NOT NULL THEN 1 ELSE 0 END)
               OVER (PARTITION BY dp.driver_id) AS is_eip,
           ROW_NUMBER() OVER (PARTITION BY dp.driver_id
                              ORDER BY (a.car_id IS NULL), dp.activation_date DESC, dp.id DESC) AS rn   -- plan on the current car first
    FROM deposit_plan dp
    JOIN act_drv ad ON ad.driver_id = dp.driver_id
    LEFT JOIN act a ON a.driver_id = dp.driver_id AND a.car_id = dp.car_id
    LEFT JOIN common_utils_payment_model_types pmt ON pmt.id = dp.payment_model_id
    LEFT JOIN common_utils_business_vertical bv ON bv.id = dp.business_vertical_id
    WHERE dp.status = 'allocated' AND dp.deactivation_date IS NULL
      AND DATE(dp.activation_date) <= CURRENT_DATE
),
dplan AS (SELECT * FROM dplan_all WHERE rn = 1),
dep_raw AS (   -- deposit ledger (same rows as mv_deposits_raw)
    SELECT sd.driver_id, sdt.type AS deposit_type, ROUND(sdt.amount, 0) AS amount
    FROM driver_security_deposit_transactions sdt
    JOIN driver_security_deposit sd ON sd.id = sdt.driver_security_deposit_id
    WHERE sdt.driver_security_deposit_id IS NOT NULL AND sdt.approved_by_id IS NOT NULL
      AND sdt.payment_order_id IS NOT NULL AND sdt.deactivation_date IS NULL
    UNION ALL
    SELECT dsa.driver_id, dsa.type, ROUND(dsa.amount, 0)
    FROM driver_security_deposit_adjustment dsa
    WHERE dsa.deactivation_date IS NULL
),
dep AS (
    SELECT r.driver_id, SUM(r.amount) AS deposit_now
    FROM dep_raw r
    JOIN act_drv ad ON ad.driver_id = r.driver_id
    WHERE r.deposit_type NOT IN ('OWNNOW_TO_OWNNOW', 'SD_TO_OWNNOW')
    GROUP BY r.driver_id
),
los AS (   -- this week's live OS rows up to the as-of day
    SELECT h.driver_id,
           MAX(CASE WHEN h.date = (SELECT d FROM wk) THEN h.live_os END) AS live_os,
           MAX(h.total_rent) AS daily_rent,                                         -- raw_v2 "Daily Rent" = max day rent of the week
           COUNT(DISTINCT CASE WHEN COALESCE(h.total_rent, 0) <> 0 THEN h.date END) AS current_week_rented_days,
           SUM(COALESCE(h.total_rent, 0)) AS current_week_lease_rent
    FROM hissab_driver_live_os h
    JOIN act_drv ad ON ad.driver_id = h.driver_id
    WHERE h.is_active = 1
      AND h.date >= (SELECT week_start FROM wk)
      AND h.date <= (SELECT d FROM wk)
    GROUP BY h.driver_id
),
p AS (
    SELECT
        fd.employee_id,
        fd.name AS pilot_name,
        fcity.name AS city,
        dpl.payment_model,
        dpl.business_vertical,
        CASE WHEN dpl.is_eip = 1 THEN 'EIP'
             WHEN dpl.payment_model = 'Own Now' THEN 'Own Now'
             WHEN dpl.payment_model = 'Drive To Own' AND dpl.business_vertical = 'EV' THEN 'EV'   -- raw_v2: EV_D2O uses the EV rule
             WHEN dpl.payment_model = 'Drive To Own' THEN 'D2O'
             WHEN dpl.payment_model = 'Drive To Earn - Single' AND dpl.business_vertical = 'EV' THEN 'EV'
             WHEN dpl.payment_model = 'Drive To Earn - Single' THEN 'SINGLE'
             WHEN dpl.payment_model = 'Rev Share' THEN 'Revenue Share'
             WHEN dpl.payment_model = 'Fixed Pay' THEN 'Fixed Pay'
             ELSE 'Unknown' END AS rule_product,
        c.car_count, c.car_numbers, c.car_model,
        GREATEST(COALESCE(dp.deposit_now, 0), 0) AS deposit_now,
        l.live_os,
        -l.live_os AS owed,
        COALESCE(l.daily_rent, 0) AS daily_rent,
        COALESCE(l.current_week_rented_days, 0) AS current_week_rented_days,
        COALESCE(l.current_week_lease_rent, 0) AS current_week_lease_rent
    FROM cars c
    JOIN fleet_driver fd ON fd.id = c.driver_id
    LEFT JOIN dplan dpl ON dpl.driver_id = c.driver_id
    LEFT JOIN fleet_city fcity ON fcity.id = dpl.city_id
    LEFT JOIN dep dp ON dp.driver_id = c.driver_id
    LEFT JOIN los l ON l.driver_id = c.driver_id
),
r AS (
    SELECT p.*,
        CASE WHEN p.live_os IS NULL THEN NULL
             WHEN p.live_os < 0 AND p.owed >= p.deposit_now THEN 'Yes' ELSE 'No' END AS current_os_surpass_sd,
        CASE WHEN p.live_os IS NULL THEN NULL
             WHEN (CASE WHEN p.rule_product = 'Own Now' THEN p.owed >= 30000
                        WHEN p.owed <= 0 THEN 0
                        WHEN p.rule_product = 'D2O' THEN p.deposit_now > 0 AND p.owed >= 0.7 * p.deposit_now
                        WHEN p.rule_product IN ('SINGLE', 'EV') THEN (p.deposit_now - p.owed) <= p.daily_rent
                        WHEN p.rule_product IN ('Revenue Share', 'Fixed Pay') THEN p.deposit_now > 0 AND p.owed >= p.deposit_now
                        WHEN p.rule_product = 'EIP' THEN p.owed >= 25000
                        ELSE 0 END) = 1
                  OR (p.live_os < 0 AND p.owed >= p.deposit_now)
             THEN 'Critical_Risk' ELSE 'Not Critical' END AS risk_type,
        CASE WHEN p.rule_product = 'Own Now' THEN 'Owed >= 30,000'
             WHEN p.rule_product = 'D2O' THEN 'Owed >= 70% of deposit'
             WHEN p.rule_product IN ('SINGLE', 'EV') THEN 'Deposit - owed <= 1 day rent'
             WHEN p.rule_product IN ('Revenue Share', 'Fixed Pay') THEN 'Owed >= deposit'
             WHEN p.rule_product = 'EIP' THEN 'Owed >= 25,000'
             ELSE 'Owed >= deposit only' END AS rule_used
    FROM p
)
SELECT
    (SELECT d FROM wk)              AS `As Of Date`,
    employee_id                     AS `Employee ID`,
    pilot_name                      AS `Pilot Name`,
    city                            AS `City`,
    payment_model                   AS `Payment Model`,
    business_vertical               AS `Business Vertical`,
    rule_product                    AS `Product (rule)`,
    car_count                       AS `Car Count`,
    car_numbers                     AS `Car Numbers`,
    car_model                       AS `Car Model`,
    ROUND(deposit_now)              AS `Current Deposit`,
    ROUND(live_os)                  AS `Live OS`,
    ROUND(GREATEST(COALESCE(owed, 0), 0)) AS `Owed`,
    ROUND(daily_rent)               AS `Daily Rent`,
    current_week_rented_days        AS `Current Week Rented Days`,
    ROUND(current_week_lease_rent)  AS `Current Week Lease Rent`,
    current_os_surpass_sd           AS `Current OS Surpass SD`,
    rule_used                       AS `Critical Rule`,
    risk_type                       AS `Risk Type`
FROM r
ORDER BY (risk_type = 'Critical_Risk') DESC, city, (owed IS NULL), owed DESC;
