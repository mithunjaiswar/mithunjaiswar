WITH dl AS MATERIALIZED (
    SELECT ca.id AS alloc_id, ca.driver_id, ca.car_id, ca.allocation_date, ca.deposit_plan_id,
           d.id AS dealloc_id, d.date AS dropoff_date, d.created_at + INTERVAL '330 minute' AS entry_ts,
           d.created_by AS dropoff_by, d.reason
    FROM car_deallocation d
    JOIN car_allocation ca ON ca.deallocation_id = d.id AND ca.deactivation_date IS NULL
    WHERE d.deactivation_date IS NULL
      AND d.created_at >= '2026-10-01'
),
lastout AS MATERIALIZED (
    SELECT dl.dealloc_id, MAX(co.checkout_timestamp) AS last_out
    FROM dl
    JOIN car_checkout_details co ON co.car_id = dl.car_id
     AND co.deactivation_date IS NULL
     AND co.checkout_timestamp >= dl.allocation_date
     AND co.checkout_timestamp <= dl.entry_ts
    GROUP BY dl.dealloc_id
),
ret AS MATERIALIZED (
    SELECT DISTINCT ON (dl.dealloc_id) dl.dealloc_id, cd.checkin_timestamp, cd.reason_id, cd.created_by
    FROM dl
    LEFT JOIN lastout lo ON lo.dealloc_id = dl.dealloc_id
    JOIN car_checkin_details cd ON cd.car_id = dl.car_id
     AND cd.deactivation_date IS NULL
     AND cd.checkin_timestamp >= COALESCE(lo.last_out, dl.allocation_date)
     AND cd.checkin_timestamp >= dl.allocation_date
     AND cd.checkin_timestamp <= dl.entry_ts + INTERVAL '5 minute'
    ORDER BY dl.dealloc_id, cd.checkin_timestamp
),
base AS MATERIALIZED (
    SELECT dl.*, r.checkin_timestamp, r.reason_id AS checkin_reason_id, r.created_by AS checkin_by,
           r.checkin_timestamp::date AS checkin_date, dl.entry_ts::date AS entry_date
    FROM dl
    JOIN ret r ON r.dealloc_id = dl.dealloc_id
    WHERE dl.entry_ts::date > r.checkin_timestamp::date
)
SELECT (b.entry_date - EXTRACT(ISODOW FROM b.entry_date)::int + 1) AS week_start,
       b.driver_id,
       fc.car_number,
       fcity.name AS city,
       CASE WHEN pmt.name = 'Drive To Earn - EIP' THEN 'EIP'
            WHEN pmt.name = 'Own Now' THEN 'Own Now'
            WHEN pmt.name = 'Drive To Own' AND bv.name = 'EV' THEN 'EV_D2O'
            WHEN pmt.name = 'Drive To Own' THEN 'D2O'
            WHEN pmt.name = 'Drive To Earn - Single' AND bv.name = 'EV' THEN 'EV'
            WHEN pmt.name = 'Drive To Earn - Single' THEN 'SINGLE'
            ELSE COALESCE(pmt.name, 'Unknown') END AS product,
       b.checkin_date,
       lk.name AS checkin_reason,
       COALESCE(e1.name, TRIM(CONCAT(u1.first_name, ' ', u1.last_name))) AS checkin_by,
       b.dropoff_date::date AS dropoff_date,
       b.entry_date AS dropoff_entry_date,
       COALESCE(e2.name, TRIM(CONCAT(u2.first_name, ' ', u2.last_name))) AS dropoff_by,
       b.reason AS dropoff_reason,
       (b.entry_date - b.checkin_date) AS late_days,
       COALESCE(rt.rent_days, 0) AS rent_days_charged,
       COALESCE(rt.rent_amt, 0) AS rent_charged
FROM base b
LEFT JOIN LATERAL (
    SELECT COUNT(*) FILTER (WHERE h.total_rent > 0) AS rent_days,
           ROUND(SUM(h.total_rent / (1 + (
               SELECT COUNT(DISTINCT o.car_id)
               FROM car_allocation o
               LEFT JOIN car_deallocation od ON od.id = o.deallocation_id
               WHERE o.driver_id = b.driver_id
                 AND o.deactivation_date IS NULL
                 AND o.car_id <> b.car_id
                 AND o.allocation_date::date <= h.date
                 AND (o.deallocation_id IS NULL OR od.date::date >= h.date)
           )))::numeric, 0) AS rent_amt
    FROM hissab_driver_live_os h
    WHERE h.driver_id = b.driver_id
      AND h.date > b.checkin_date
      AND h.date <= b.entry_date
      AND h.is_active = 1
) rt ON TRUE
LEFT JOIN fleet_car fc ON fc.id = b.car_id
LEFT JOIN fleet_driver fd ON fd.id = b.driver_id
LEFT JOIN fleet_city fcity ON fcity.id = fd.city_id
LEFT JOIN deposit_plan dp ON dp.id = b.deposit_plan_id
LEFT JOIN common_utils_payment_model_types pmt ON pmt.id = dp.payment_model_id
LEFT JOIN common_utils_business_vertical bv ON bv.id = dp.business_vertical_id
LEFT JOIN car_checkin_lookup lk ON lk.id = b.checkin_reason_id
LEFT JOIN everest_employee e1 ON e1.auth_user_id = b.checkin_by
LEFT JOIN auth_user u1 ON u1.id = b.checkin_by
LEFT JOIN everest_employee e2 ON e2.auth_user_id = b.dropoff_by
LEFT JOIN auth_user u2 ON u2.id = b.dropoff_by
ORDER BY b.entry_date DESC, late_days DESC, b.driver_id
