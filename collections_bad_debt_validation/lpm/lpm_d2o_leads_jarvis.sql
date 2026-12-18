/* LPM D2O_Leads - JARVIS ONLY (MySQL everestfleet-prod-db), for PHP.
   No crm tables: lead_id + calling filters (Not Interested in 10 days, callback date passed,
   >2 attempt days this week, Interested/Follow Up) are applied on the CRM side using driver_id / employee_id.
   Here: active single pilots (DTO / Own Now / leasing, CNG, not EIP). Own Now always included;
   DTO / leasing only when tenure_left > 427 days (sheet "valid" = 0) and payment habit is not Defaulter. */
WITH oa AS (   -- open allocations now
  SELECT ca.id, ca.driver_id, ca.car_id, ca.allocation_date, ca.loc_id, ca.deposit_plan_id
  FROM car_allocation ca
  WHERE ca.deallocation_id IS NULL AND ca.deactivation_date IS NULL
    AND ca.allocation_date < CURRENT_DATE + INTERVAL 1 DAY
),
oa_p AS (
  SELECT oa.*, pm.name AS payment_model, bv.name AS business_vertical, mp.fuel_type,
         ROW_NUMBER() OVER (PARTITION BY oa.driver_id ORDER BY oa.allocation_date DESC, oa.id DESC) AS rn,
         COUNT(*) OVER (PARTITION BY oa.driver_id) AS open_cars,
         MAX(CASE WHEN pm.name LIKE '%EIP%' THEN 1 ELSE 0 END) OVER (PARTITION BY oa.driver_id) AS any_eip
  FROM oa
  LEFT JOIN deposit_plan dp ON dp.id = oa.deposit_plan_id
  LEFT JOIN common_utils_payment_model_types pm ON pm.id = dp.payment_model_id
  LEFT JOIN common_utils_business_vertical bv ON bv.id = dp.business_vertical_id
  LEFT JOIN common_utils_business_vertical_and_payment_model_mapping mp
         ON mp.business_vertical_id = dp.business_vertical_id AND mp.payment_model_id = dp.payment_model_id
),
sg AS (        -- one row per pilot: latest open car, single (not EIP / not >1 car), LPM products, CNG
  SELECT p.driver_id, p.car_id, p.loc_id,
         CASE WHEN p.payment_model = 'Drive To Own' THEN 'DTO'
              WHEN p.payment_model = 'Own Now' THEN 'Own Now'
              WHEN p.payment_model = 'Drive To Earn - Single' THEN 'leasing' END AS product_type,
         p.fuel_type
  FROM oa_p p
  WHERE p.rn = 1 AND p.open_cars = 1 AND p.any_eip = 0
    AND p.payment_model IN ('Drive To Own', 'Own Now', 'Drive To Earn - Single')
    AND p.fuel_type = 'CNG'
),
car AS (
  SELECT s.driver_id, fc.car_number, cm.car_type_name,
         (SELECT YEAR(MIN(a.allocation_date)) FROM car_allocation a WHERE a.car_id = s.car_id) AS model_year,
         ct.name AS city
  FROM sg s
  JOIN fleet_car fc ON fc.id = s.car_id
  LEFT JOIN fleet_car_model cm ON cm.id = fc.model_id
  LEFT JOIN fleet_company_loc l ON l.id = s.loc_id
  LEFT JOIN fleet_city ct ON ct.id = l.city_id
),
ten AS (
  SELECT t.car_id, t.total_tenure, t.car_max_tenure,
         ROW_NUMBER() OVER (PARTITION BY t.car_id ORDER BY COALESCE(t.updated_at, t.created_at) DESC, t.id DESC) AS rn
  FROM car_tenure t
  WHERE t.car_id IN (SELECT car_id FROM sg)
),
ph AS (
  SELECT h.driver_id, h.payment_habit,
         ROW_NUMBER() OVER (PARTITION BY h.driver_id ORDER BY h.week_start_date DESC, h.updated_at DESC, h.id DESC) AS rn
  FROM driver_repayment_habit h
  WHERE h.driver_id IN (SELECT driver_id FROM sg)
    AND h.payment_habit IS NOT NULL AND h.deactivation_date IS NULL
    AND h.week_start_date >= CURRENT_DATE - INTERVAL 56 DAY
),
sd AS (
  SELECT x.driver_id, SUM(x.amt) AS current_sd
  FROM (
    SELECT sd2.driver_id, a.amount AS amt
    FROM driver_security_deposit_transactions a
    JOIN driver_security_deposit sd2 ON sd2.id = a.driver_security_deposit_id
    WHERE a.approved_by_id IS NOT NULL AND a.payment_order_id IS NOT NULL AND a.amount > 0
      AND sd2.driver_id IN (SELECT driver_id FROM sg)
    UNION ALL
    SELECT dsa.driver_id, dsa.amount
    FROM driver_security_deposit_adjustment dsa
    WHERE dsa.deactivation_date IS NULL AND dsa.driver_id IN (SELECT driver_id FROM sg)
  ) x
  GROUP BY x.driver_id
),
rg AS (        -- rent guide, active rates, min_trips = 0, SINGLE; model key = car_type without '-'
  SELECT city, model_key, business_vertical, SUM(rent) AS current_rent
  FROM (
    SELECT DISTINCT ctn.name AS city, REPLACE(r.car_type, '-', '') AS model_key, r.rent, bv.name AS business_vertical
    FROM fleet_leasing_rentalguide r
    LEFT JOIN fleet_company_loc fc ON fc.id = r.loc_id
    LEFT JOIN fleet_city ctn ON ctn.id = fc.city_id
    LEFT JOIN common_utils_business_vertical_and_payment_model_mapping m ON m.id = r.vertical_payment_id
    LEFT JOIN common_utils_business_vertical bv ON bv.id = m.business_vertical_id
    WHERE r.end_date IS NULL AND r.min_trips = 0 AND r.driver_type = 'SINGLE'
  ) z
  GROUP BY city, model_key, business_vertical
),
onr AS (       -- Own_Now_Rental sheet, column "Wagon R 2023"
  SELECT 'Mumbai' AS city, 975 AS on_rent UNION ALL SELECT 'Pune', 950 UNION ALL SELECT 'Chennai', 1000
  UNION ALL SELECT 'Kolkata', 975 UNION ALL SELECT 'Hyderabad', 1000 UNION ALL SELECT 'Bangalore', 950
  UNION ALL SELECT 'Delhi NCR', 950
),
amy AS (       -- Ameyo Lead Ids sheet
  SELECT 'Bangalore' AS city, 31239 AS ameyo_lead_id, 907 AS ameyo_campaign_id
  UNION ALL SELECT 'Chennai', 31245, 651 UNION ALL SELECT 'Delhi NCR', 31240, 843
  UNION ALL SELECT 'Hyderabad', 31241, 523 UNION ALL SELECT 'Kolkata', 31242, 903
  UNION ALL SELECT 'Mumbai', 31243, 886 UNION ALL SELECT 'Pune', 31244, 905
),
rf AS (        -- referral_cohorts
  SELECT r.driver_id, DATE(r.created_at) AS ref_date,
         (SELECT MAX(a.allocation_date) FROM car_allocation a WHERE a.driver_id = r.onboarded_driver_id) AS conv_alloc
  FROM referral_driver_referrals r
  WHERE r.entity_type = 'DRIVER' AND r.driver_id IN (SELECT driver_id FROM sg)
),
ragg AS (
  SELECT driver_id,
         SUM(ref_date <  CURRENT_DATE - INTERVAL 15 DAY) AS before_15d,
         SUM(ref_date >= CURRENT_DATE - INTERVAL 15 DAY) AS last_15d,
         SUM(ref_date >= CURRENT_DATE - INTERVAL 15 DAY AND conv_alloc >= ref_date) AS conv_15d
  FROM rf GROUP BY driver_id
),
calc AS (
  SELECT s.driver_id, fd.employee_id, fd.name, c.city, s.product_type, c.car_number,
         CONCAT(c.car_type_name, ' ', c.model_year) AS model_key,
         GREATEST(COALESCE(sd.current_sd, 0), 0) AS current_sd,
         p.payment_habit,
         CASE WHEN s.product_type = 'Own Now' THEN NULL ELSE t.car_max_tenure - t.total_tenure END AS tenure_left,
         CASE WHEN s.product_type = 'Own Now' THEN NULL
              WHEN c.city IN ('Mumbai', 'Delhi NCR') THEN 40000 ELSE 50000 END AS max_deposit,
         CASE WHEN s.product_type = 'Own Now' THEN NULL ELSE rg.current_rent END AS current_rent,
         CASE WHEN s.product_type = 'Own Now' THEN NULL ELSE onr.on_rent END AS on_rent,
         CASE WHEN g.driver_id IS NULL THEN 'Never ever referred'
              WHEN g.before_15d > 0 AND g.last_15d = 0 THEN 'Referred earlier but not in last 15 days'
              WHEN g.last_15d > 0 AND g.conv_15d = 0 THEN 'Referred in last 15 days but not yet converted'
              WHEN g.last_15d > 0 AND g.conv_15d > 0 THEN 'Referred in last 15 days and converted'
         END AS referral_category
  FROM sg s
  JOIN fleet_driver fd ON fd.id = s.driver_id
  JOIN car c ON c.driver_id = s.driver_id
  LEFT JOIN ten t ON t.car_id = s.car_id AND t.rn = 1
  LEFT JOIN ph p ON p.driver_id = s.driver_id AND p.rn = 1
  LEFT JOIN sd ON sd.driver_id = s.driver_id
  LEFT JOIN rg ON rg.city = c.city AND rg.model_key = CONCAT(c.car_type_name, ' ', c.model_year)
              AND rg.business_vertical = CASE s.product_type WHEN 'DTO' THEN 'D2O' WHEN 'leasing' THEN 'Renting Cars' END
  LEFT JOIN onr ON onr.city = c.city
  LEFT JOIN ragg g ON g.driver_id = s.driver_id
),
fin AS (
  SELECT c.*,
         CONCAT(c.product_type, ' Leads') AS category,
         c.max_deposit - c.current_sd AS sd_topup,
         ROUND(c.current_rent * c.tenure_left - ROUND(14 * 30.4 * c.on_rent)) AS rental_saving,
         CASE WHEN COALESCE(c.tenure_left, 0) > 427 THEN 0 ELSE 1 END AS valid
  FROM calc c
)
SELECT CURRENT_DATE AS lead_generation_date,
       f.name,
       f.driver_id,          -- CRM side: lead_driver.hawkeye_driver_id = driver_id -> lead_id
       f.employee_id,
       'na' AS referral_name,
       f.city AS locality,
       'CNG' AS product,
       amy.ameyo_lead_id,
       amy.ameyo_campaign_id,
       ROW_NUMBER() OVER (PARTITION BY f.city ORDER BY f.product_type, f.employee_id) AS fetch_order_seq,
       CONCAT(f.employee_id, ' - ', f.category, ' - ', COALESCE(f.referral_category, '')) AS notes,
       f.product_type, f.car_number, f.payment_habit, f.current_sd, f.max_deposit, f.sd_topup,
       f.tenure_left, f.current_rent, f.on_rent, f.rental_saving, f.valid
FROM fin f
LEFT JOIN amy ON amy.city = f.city
WHERE f.product_type = 'Own Now'                                   -- Own Now: always (sheet final_exclude = 0)
   OR (f.valid = 0 AND COALESCE(f.payment_habit, '') <> 'Defaulter')
ORDER BY f.city, f.product_type, f.employee_id
