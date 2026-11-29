-- =====================================================================================
-- Critical Risk list WITHOUT any mv_* / analytics tables (for Superset SQL Lab).
-- Same Critical rule as zero sheet raw_v2 "Critical Now (EOD)" (raw_v2_unified.sql, r2.eod):
--   owed = -live_os on the as-of day (today if today's live OS is loaded, else yesterday)
--   Own Now        : owed >= 30,000
--   D2O            : deposit > 0 and owed >= 70% of deposit
--   SINGLE / EV    : deposit - owed <= daily rent   (1 day of rent left before the deposit is used up)
--   Rev Share / Fixed Pay : deposit > 0 and owed >= deposit
--   EIP            : owed >= 25,000
--   owed <= 0      : never critical
--   + always critical when owed >= deposit (Current OS Surpass SD)
-- Population = pilots with an open car allocation now.
-- Sources: car_allocation, fleet_driver, fleet_car, fleet_car_model, fleet_city, deposit_plan,
--          common_utils_payment_model_types, common_utils_business_vertical, hissab_driver_live_os,
--          driver_security_deposit_transactions, driver_security_deposit, driver_security_deposit_adjustment.
-- Difference vs raw_v2: product comes from the active deposit_plan (payment model), not collections_bad_debt_mv,
--   so EIP = 'Drive To Earn - EIP' only (D2O-EIP / Own Now-EIP from the MV are not visible here).
-- =====================================================================================
WITH asof AS (   -- as-of day: today if today's live OS is loaded for most pilots, else yesterday
    SELECT CASE WHEN (SELECT COUNT(*) FROM hissab_driver_live_os h WHERE h.date = CURRENT_DATE AND h.is_active = 1) > 5000
                THEN CURRENT_DATE ELSE CURRENT_DATE - 1 END AS d
),
act AS (   -- open car allocations now
    SELECT ca.driver_id, ca.car_id
    FROM car_allocation ca
    WHERE ca.deallocation_id IS NULL AND ca.deactivation_date IS NULL
      AND ca.allocation_date::date <= CURRENT_DATE
),
cars AS (
    SELECT a.driver_id,
           COUNT(DISTINCT a.car_id) AS car_count,
           STRING_AGG(DISTINCT fc.car_number, ', ') AS car_numbers,
           STRING_AGG(DISTINCT fcm.name, ', ') AS car_model
    FROM act a
    LEFT JOIN fleet_car fc ON fc.id = a.car_id
    LEFT JOIN fleet_car_model fcm ON fcm.id = fc.model_id
    GROUP BY 1
),
dplan AS (   -- active deposit plan of the pilot (plan on the current car first): product / city; EIP plan on a current car -> EIP rule
    SELECT driver_id, city_id, payment_model, business_vertical, is_eip FROM (
        SELECT dp.driver_id, dp.city_id, pmt.name AS payment_model, bv.name AS business_vertical,
               BOOL_OR(pmt.name = 'Drive To Earn - EIP' AND a.car_id IS NOT NULL) OVER (PARTITION BY dp.driver_id) AS is_eip,
               ROW_NUMBER() OVER (PARTITION BY dp.driver_id
                                  ORDER BY (a.car_id IS NULL), dp.activation_date DESC, dp.id DESC) AS rn   -- plan on the current car first, else latest plan
        FROM deposit_plan dp
        LEFT JOIN act a ON a.driver_id = dp.driver_id AND a.car_id = dp.car_id
        LEFT JOIN common_utils_payment_model_types pmt ON pmt.id = dp.payment_model_id
        LEFT JOIN common_utils_business_vertical bv ON bv.id = dp.business_vertical_id
        WHERE dp.status = 'allocated' AND dp.deactivation_date IS NULL
          AND dp.activation_date::date <= CURRENT_DATE
          AND dp.driver_id IN (SELECT driver_id FROM act)
    ) x WHERE rn = 1
),
dep_raw AS (   -- deposit ledger (same as mv_deposits_raw)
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
    SELECT driver_id, SUM(amount) AS deposit_now
    FROM dep_raw
    WHERE deposit_type NOT IN ('OWNNOW_TO_OWNNOW', 'SD_TO_OWNNOW')
      AND driver_id IN (SELECT driver_id FROM act)
    GROUP BY 1
),
los_wk AS (   -- live OS rows of this week up to the as-of day
    SELECT h.driver_id, h.date, h.live_os, h.total_rent
    FROM hissab_driver_live_os h
    WHERE h.is_active = 1
      AND h.date >= DATE_TRUNC('week', (SELECT d FROM asof))::date
      AND h.date <= (SELECT d FROM asof)
      AND h.driver_id IN (SELECT driver_id FROM act)
),
los AS (
    SELECT driver_id,
           MAX(live_os) FILTER (WHERE date = (SELECT d FROM asof)) AS live_os,
           MAX(total_rent) AS daily_rent,                                  -- raw_v2 "Daily Rent" = max day rent of the week
           COUNT(DISTINCT date) FILTER (WHERE COALESCE(total_rent, 0) <> 0) AS current_week_rented_days,
           SUM(COALESCE(total_rent, 0)) AS current_week_lease_rent
    FROM los_wk
    GROUP BY 1
),
p AS (
    SELECT
        fd.employee_id,
        TRIM(COALESCE(fd.first_name, '') || ' ' || COALESCE(fd.last_name, '')) AS pilot_name,
        fcity.name AS city,
        dpl.payment_model,
        dpl.business_vertical,
        CASE WHEN dpl.is_eip THEN 'EIP'                                                              -- raw_v2: every EIP pilot uses the EIP rule
             WHEN dpl.payment_model = 'Own Now' THEN 'Own Now'
             WHEN dpl.payment_model = 'Drive To Own' AND dpl.business_vertical = 'EV' THEN 'EV'        -- raw_v2: EV_D2O uses the EV rule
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
                        WHEN p.owed <= 0 THEN FALSE
                        WHEN p.rule_product = 'D2O' THEN p.deposit_now > 0 AND p.owed >= 0.7 * p.deposit_now
                        WHEN p.rule_product IN ('SINGLE', 'EV') THEN (p.deposit_now - p.owed) <= p.daily_rent
                        WHEN p.rule_product IN ('Revenue Share', 'Fixed Pay') THEN p.deposit_now > 0 AND p.owed >= p.deposit_now
                        WHEN p.rule_product = 'EIP' THEN p.owed >= 25000
                        ELSE FALSE END)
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
    (SELECT d FROM asof)            AS as_of_date,
    employee_id                     AS "Employee ID",
    pilot_name                      AS "Pilot Name",
    city                            AS "City",
    payment_model                   AS "Payment Model",
    business_vertical               AS "Business Vertical",
    rule_product                    AS "Product (rule)",
    car_count                       AS "Car Count",
    car_numbers                     AS "Car Numbers",
    car_model                       AS "Car Model",
    ROUND(deposit_now)              AS "Current Deposit",
    ROUND(live_os)                  AS "Live OS",
    ROUND(GREATEST(owed, 0))        AS "Owed",
    ROUND(daily_rent)               AS "Daily Rent",
    current_week_rented_days        AS "Current Week Rented Days",
    ROUND(current_week_lease_rent)  AS "Current Week Lease Rent",
    current_os_surpass_sd           AS "Current OS Surpass SD",
    rule_used                       AS "Critical Rule",
    risk_type                       AS "Risk Type"
FROM r
ORDER BY (risk_type = 'Critical_Risk') DESC, city, owed DESC NULLS LAST;
