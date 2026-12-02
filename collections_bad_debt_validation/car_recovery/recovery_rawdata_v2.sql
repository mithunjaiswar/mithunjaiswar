-- Central Car Recovery Dash -> RawData (registry collections_queries row 18)
-- 02-Dec: same logic as recovery_rawdata_old.sql. Only change: TAT of a closed tag (111/112/113) with no close log
--   ends at updated_at (was today -> 159 Cancelled cases kept growing). Keep-filter unchanged (close log based).
-- Perf only: 5 per-case LATERAL lookups -> set-based joins computed once; recovery_status_logs read once (GROUP BY) instead of 2 laterals per case; filter before per-case lookups.
WITH logs AS MATERIALIZED (
    SELECT
        sl.recovery_id,
        (ARRAY_AGG(sl.datetime ORDER BY sl.id DESC)
            FILTER (WHERE sl.recovery_status IN ('complete','failed','cancelled')))[1] AS log_close,
        MIN(sl.datetime) FILTER (WHERE sl.actions = 'create')                 AS created_at,
        MAX(sl.datetime) FILTER (WHERE sl.recovery_status = 'agent-assigned') AS agent_assigned_at,
        MAX(sl.datetime) FILTER (WHERE sl.recovery_status = 'key-collected')  AS key_collected_at,
        COUNT(*) FILTER (WHERE sl.actions = 'attempt-log')                    AS attempt_count
    FROM recovery_status_logs sl
    GROUP BY 1
),
base AS MATERIALIZED (
    SELECT x.* FROM (
        SELECT a.*,
               l.log_close, l.created_at AS l_created_at, l.agent_assigned_at AS l_agent_assigned_at, l.key_collected_at AS l_key_collected_at, l.attempt_count AS l_attempts,
               CASE WHEN a.rec_tags_id IN (111,112,113)
                    THEN COALESCE(l.log_close, (a.updated_at AT TIME ZONE 'Asia/Kolkata')) END AS l_closed_ts,
               -- keep-filter date: closed tag -> close date; open tag -> close log (same as before)
               CASE WHEN a.rec_tags_id IN (111,112,113)
                    THEN COALESCE(l.log_close, (a.updated_at AT TIME ZONE 'Asia/Kolkata'))
                    ELSE l.log_close END AS l_keep_close
        FROM recovery_cars a
        LEFT JOIN logs l ON l.recovery_id = a.id
    ) x
    WHERE x.log_close IS NULL
       OR x.log_close::DATE >= DATE_TRUNC('week', CURRENT_DATE)::DATE - INTERVAL '63 days'
),
team_pick AS MATERIALIZED (   -- latest car team on/before the case start
    SELECT DISTINCT ON (a.id) a.id, fct.team_id
    FROM base a
    JOIN fleet_car_team fct ON fct.car_id = a.car_id
         AND fct.start_date <= a.activation_date
         AND fct.start_date <= COALESCE(fct.end_date, CURRENT_DATE)
    ORDER BY a.id, fct.start_date DESC
),
ra_pick AS MATERIALIZED (     -- latest audit of the case
    SELECT DISTINCT ON (ra.recovery_id) ra.recovery_id, ra.datetime AS audit_dt
    FROM recovery_audit ra
    WHERE ra.recovery_id IN (SELECT id FROM base)
    ORDER BY ra.recovery_id, ra.id DESC
),
drh_pick AS MATERIALIZED (    -- latest payment habit 2+ weeks before the case week
    SELECT DISTINCT ON (a.id) a.id, drh.payment_habit
    FROM base a
    JOIN driver_repayment_habit drh ON drh.driver_id = a.driver_id
         AND drh.week_start_date <= DATE_TRUNC('week', a.activation_date) - INTERVAL '14 days'
    ORDER BY a.id, drh.id DESC
),
sd_pick AS MATERIALIZED (     -- deposit before the case week
    SELECT a.id, SUM(a2.amount) AS sd_amount
    FROM base a
    JOIN mv_deposits_raw a2 ON a2.driver_id = a.driver_id
         AND a2.deposit_type NOT IN ('OWNNOW_TO_OWNNOW', 'SD_TO_OWNNOW')
         AND a2.date::DATE < DATE_TRUNC('week', a.activation_date)::DATE
    GROUP BY a.id
),
alloc_pick AS MATERIALIZED (  -- latest allocation of the car on/before the case start
    SELECT DISTINCT ON (a.id) a.id,
        COALESCE(cd.date::DATE, DATE_TRUNC('week', CURRENT_DATE)::DATE + INTERVAL '7 days')::TEXT AS jama_date, ca.driver_id
    FROM base a
    JOIN car_allocation ca ON ca.car_id = a.car_id
         AND ca.deactivation_date IS NULL AND ca.driver_id IS NOT NULL
         AND ca.allocation_date <= a.activation_date
    LEFT JOIN car_deallocation cd ON cd.id = ca.deallocation_id
    ORDER BY a.id, ca.id DESC
),
pp AS MATERIALIZED (          -- partner of the case (case driver, else car's allocated driver)
    SELECT a.id, a.car_id, a.activation_date, a.rec_status_id, a.updated_at, a.log_close,
           COALESCE(fd.id, fd2.id) AS pid, fd.employee_id AS emp_case
    FROM base a
    LEFT JOIN fleet_driver fd ON fd.id = a.driver_id
    LEFT JOIN alloc_pick al ON al.id = a.id
    LEFT JOIN fleet_driver fd2 ON fd2.id = al.driver_id
),
last_log AS MATERIALIZED (    -- latest status log (Amount_Data end date)
    SELECT DISTINCT ON (sl.recovery_id) sl.recovery_id,
           CASE WHEN sl.recovery_status IN ('complete','failed','cancelled') THEN sl.datetime END AS close_date
    FROM recovery_status_logs sl
    WHERE sl.recovery_id IN (SELECT id FROM base)
    ORDER BY sl.recovery_id, sl.id DESC
),
amt AS MATERIALIZED (         -- collected_amount = Amount_Data query logic (pilot's daily recovery, case start -> case end)
    SELECT p.id, SUM(m.amount) AS collected_amount
    FROM pp p
    LEFT JOIN last_log ll ON ll.recovery_id = p.id
    JOIN (SELECT employee_id, date, SUM(amount) AS amount
          FROM mv_daily_recovery
          WHERE recovery_type IN ('razorpay_recovery','phonepe_recovery','other_positive_recovery')
            AND date >= (SELECT MIN(activation_date)::DATE FROM base)
            AND employee_id IN (SELECT emp_case FROM pp)
          GROUP BY 1, 2) m
         ON m.employee_id = p.emp_case
        AND m.date BETWEEN p.activation_date::DATE AND (
             CASE WHEN p.rec_status_id IN (112,113)
                  THEN (p.updated_at AT TIME ZONE 'UTC' AT TIME ZONE 'Asia/Kolkata')::DATE
                  ELSE COALESCE(ll.close_date::DATE, (DATE_TRUNC('week', CURRENT_DATE)::DATE + 6)) END)
    GROUP BY p.id
),
gps AS MATERIALIZED (         -- car moved (distance > 0) in each of last 12 weeks (w0 = current week)
    SELECT g.car_id,
           ((DATE_TRUNC('week', CURRENT_DATE)::DATE - DATE_TRUNC('week', g.date)::DATE) / 7) AS wk_ago
    FROM fleet_gpsdata g
    WHERE g.date >= DATE_TRUNC('week', CURRENT_DATE)::DATE - 77
      AND g.disance_km > 0
      AND g.car_id IN (SELECT car_id FROM base)
    GROUP BY 1, 2
),
gw AS MATERIALIZED (
    SELECT car_id,
        MAX(CASE WHEN wk_ago = 11 THEN 1 ELSE 0 END) AS w11, MAX(CASE WHEN wk_ago = 10 THEN 1 ELSE 0 END) AS w10,
        MAX(CASE WHEN wk_ago = 9 THEN 1 ELSE 0 END) AS w9,   MAX(CASE WHEN wk_ago = 8 THEN 1 ELSE 0 END) AS w8,
        MAX(CASE WHEN wk_ago = 7 THEN 1 ELSE 0 END) AS w7,   MAX(CASE WHEN wk_ago = 6 THEN 1 ELSE 0 END) AS w6,
        MAX(CASE WHEN wk_ago = 5 THEN 1 ELSE 0 END) AS w5,   MAX(CASE WHEN wk_ago = 4 THEN 1 ELSE 0 END) AS w4,
        MAX(CASE WHEN wk_ago = 3 THEN 1 ELSE 0 END) AS w3,   MAX(CASE WHEN wk_ago = 2 THEN 1 ELSE 0 END) AS w2,
        MAX(CASE WHEN wk_ago = 1 THEN 1 ELSE 0 END) AS w1,   MAX(CASE WHEN wk_ago = 0 THEN 1 ELSE 0 END) AS w0
    FROM gps GROUP BY car_id
),
flt AS MATERIALIZED (          -- weekly OS rows of case partners (one pass; table is a hypertable, per-partner lookups are slow)
    SELECT o.partner_id, o.week_start_date, o.id, o.total_os
    FROM fleet_leasing_total_os o
    WHERE o.week_start_date >= DATE '2025-01-01'
      AND o.week_start_date <= DATE_TRUNC('week', CURRENT_DATE)::DATE
      AND (o.partner_id + 0) IN (SELECT pid FROM pp)   -- +0: force one hash pass, not per-chunk index probes
),
os_init AS MATERIALIZED (      -- OS at case week (latest week <= case week)
    SELECT DISTINCT ON (p.id) p.id, f.total_os
    FROM pp p JOIN flt f ON f.partner_id = p.pid AND f.week_start_date <= DATE_TRUNC('week', p.activation_date)::DATE
    ORDER BY p.id, f.week_start_date DESC, f.id DESC
),
os_cur AS MATERIALIZED (       -- latest OS
    SELECT DISTINCT ON (f.partner_id) f.partner_id, f.total_os
    FROM flt f
    ORDER BY f.partner_id, f.week_start_date DESC, f.id DESC
),
os_pick AS MATERIALIZED (
    SELECT p.id, oi.total_os AS os_init, oc.total_os AS os_cur
    FROM pp p LEFT JOIN os_init oi ON oi.id = p.id LEFT JOIN os_cur oc ON oc.partner_id = p.pid
)

SELECT
    a.id AS recovery_id,
    DATE_TRUNC('week', a.activation_date)::DATE AS week_start,
    COALESCE(DATE_TRUNC('week', a.l_closed_ts)::DATE, (DATE_TRUNC('week', CURRENT_DATE)::DATE + INTERVAL '7 days')::DATE) AS close_week,
    a.activation_date::DATE AS start_date,
    COALESCE(a.l_closed_ts::DATE, (DATE_TRUNC('week', CURRENT_DATE)::DATE + INTERVAL '7 days')::DATE) AS close_date,
    (COALESCE(a.log_close::DATE, a.l_closed_ts::DATE, CURRENT_DATE) - a.activation_date::DATE) AS tat_days,
    EXTRACT(EPOCH FROM (COALESCE(a.log_close, a.l_closed_ts, NOW()) - a.activation_date)) AS tat_seconds,
    fcity.name AS city,
    COALESCE(fcl.location, '') AS location,
    CASE
        WHEN fcar.model_id IN (8,16,20,40,41,42,43,52,53,54,55) THEN 'EV'
        ELSE 'CNG'
    END AS fuel_type,
    CASE
        WHEN ft.bv_pm_map_id IN (11,12,13,19) THEN 'EV'
        WHEN ft.bv_pm_map_id IN (14,6) THEN 'EIP'
        WHEN ft.bv_pm_map_id IN (7) THEN 'D2O'
        WHEN ft.bv_pm_map_id IN (18) THEN 'Own Now'
        WHEN ft.bv_pm_map_id IN (1) THEN 'Revenue Share'
        WHEN ft.bv_pm_map_id IN (3) THEN 'Fixed Pay'
        WHEN ft.bv_pm_map_id IN (8) THEN 'ETS'
        WHEN ft.bv_pm_map_id IN (9) THEN 'Intercity'
        WHEN ft.bv_pm_map_id IN (10) THEN 'Last Mile Delivery'
        ELSE 'SINGLE'
    END AS product_type,
    COALESCE(drh.payment_habit, 'Good') AS payment_habit,
    ROUND(COALESCE(sd.sd_amount, 0), 0) AS sd_amount,
    CASE
        WHEN COALESCE(sd.sd_amount, 0) <= 0 THEN '<1'
        WHEN COALESCE(sd.sd_amount, 0) BETWEEN 1 AND 2000 THEN '1 - 2000'
        WHEN COALESCE(sd.sd_amount, 0) BETWEEN 2001 AND 5000 THEN '2001 - 5000'
        WHEN COALESCE(sd.sd_amount, 0) BETWEEN 5001 AND 10000 THEN '5001 - 10000'
        WHEN COALESCE(sd.sd_amount, 0) BETWEEN 10001 AND 20000 THEN '10001 - 20000'
        WHEN COALESCE(sd.sd_amount, 0) > 20000 THEN '20000+'
        ELSE NULL
    END AS sd_bucket,
    COALESCE(fd.employee_id, fd2.employee_id) AS partner_etid,
    fcar.car_number,
    au.username AS created_by,
    COALESCE(ee.name, '') AS agent_name,
    COALESCE(a.reason, '') AS reason,
    COALESCE(a.remarks, '') AS remarks,
    CASE
        WHEN a.rec_tags_id = 111 THEN 'Completed'
        WHEN a.rec_tags_id IN (112,113) THEN 'Cancelled'
        ELSE 'Pending'
    END AS final_status,
    COALESCE(a.cancel_reason, a.payment_reason, '') AS finalstatus_reason,
    COALESCE(TO_CHAR(ra.audit_dt::TIMESTAMP, 'YYYY-MM-DD HH24:MI:SS'), '') AS audit_dt,
    COALESCE(TO_CHAR(cc.activation_date::TIMESTAMP, 'YYYY-MM-DD HH24:MI:SS'), '') AS checkin_dt,
    COALESCE(TO_CHAR(alloc.jama_date::TIMESTAMP, 'YYYY-MM-DD HH24:MI:SS'), '') AS jama_date,
    COALESCE(TO_CHAR(a.l_created_at,     'YYYY-MM-DD HH24:MI:SS'), '') AS created_at,
    COALESCE(TO_CHAR(a.l_agent_assigned_at, 'YYYY-MM-DD HH24:MI:SS'), '') AS agent_assigned_at,
    COALESCE(TO_CHAR(a.l_key_collected_at,  'YYYY-MM-DD HH24:MI:SS'), '') AS key_collected_at,
    COALESCE(TO_CHAR(a.l_closed_ts, 'YYYY-MM-DD HH24:MI:SS'),
             TO_CHAR((DATE_TRUNC('week', CURRENT_DATE)::DATE + INTERVAL '7 days')::TIMESTAMP, 'YYYY-MM-DD HH24:MI:SS')) AS closed_at,
    CASE
        WHEN a.rec_tags_id = 111 THEN GREATEST(COALESCE(a.l_attempts, 0), 1)
        ELSE COALESCE(a.l_attempts, 0)
    END AS attempt_count,
    TO_CHAR(NOW() AT TIME ZONE 'Asia/Kolkata', 'YYYY-MM-DD HH24:MI:SS') AS last_updated,
    -- AF:AY (product_type_v2 = sheet formula in AZ, old flag moved to BA)
    EXTRACT(EPOCH FROM (DATE_TRUNC('second', COALESCE(a.l_closed_ts, (DATE_TRUNC('week', CURRENT_DATE)::DATE + 7)::TIMESTAMP)) - DATE_TRUNC('second', a.l_agent_assigned_at)))::BIGINT AS agent_to_complete_tat_seconds,
    ROUND(COALESCE(amt.collected_amount, 0)::NUMERIC, 2) AS collected_amount,
    COALESCE(gw.w11,0) AS gps_w11, COALESCE(gw.w10,0) AS gps_w10, COALESCE(gw.w9,0) AS gps_w9, COALESCE(gw.w8,0) AS gps_w8,
    COALESCE(gw.w7,0) AS gps_w7,   COALESCE(gw.w6,0) AS gps_w6,   COALESCE(gw.w5,0) AS gps_w5, COALESCE(gw.w4,0) AS gps_w4,
    COALESCE(gw.w3,0) AS gps_w3,   COALESCE(gw.w2,0) AS gps_w2,   COALESCE(gw.w1,0) AS gps_w1, COALESCE(gw.w0,0) AS gps_w0,
    1 AS "A",
    CASE
        WHEN tatd < 3  THEN 'Pending <3 days'
        WHEN tatd < 8  THEN 'Pending 3-7 Days'
        WHEN tatd < 16 THEN 'Pending 08-16 Days'
        WHEN tatd < 30 THEN 'Pending 16-30 Days'
        ELSE 'Pending > 30 Days'
    END AS cohort,
    ''::text AS total_os,
    ROUND(COALESCE(op.os_init, 0), 2) AS os_at_initiation,
    ROUND(COALESCE(op.os_cur, 0), 2) AS current_os,
    ROUND(COALESCE(op.os_init, 0) + COALESCE(amt.collected_amount, 0)::NUMERIC, 2) AS os_init_plus_recovered
FROM base a
LEFT JOIN fleet_car fcar ON fcar.id = a.car_id
LEFT JOIN fleet_driver fd ON fd.id = a.driver_id
LEFT JOIN team_pick team ON team.id = a.id
LEFT JOIN fleet_team ft ON ft.id = team.team_id
LEFT JOIN fleet_company_loc fcl ON fcl.id = ft.loc_id
LEFT JOIN fleet_city fcity ON fcity.id = ft.city_id
LEFT JOIN auth_user au ON au.id = a.created_by
LEFT JOIN everest_employee ee ON a.recovery_agent_id = ee.id
LEFT JOIN ra_pick ra ON ra.recovery_id = a.id
LEFT JOIN drh_pick drh ON drh.id = a.id
LEFT JOIN sd_pick sd ON sd.id = a.id
LEFT JOIN car_checkin cc ON cc.id = a.checkin_id
LEFT JOIN alloc_pick alloc ON alloc.id = a.id
LEFT JOIN fleet_driver fd2 ON fd2.id = alloc.driver_id
LEFT JOIN pp ON pp.id = a.id
LEFT JOIN amt ON amt.id = a.id
LEFT JOIN gw ON gw.car_id = a.car_id
LEFT JOIN os_pick op ON op.id = a.id
CROSS JOIN LATERAL (SELECT (COALESCE(a.log_close::DATE, a.l_closed_ts::DATE, CURRENT_DATE) - a.activation_date::DATE) AS tatd) t
ORDER BY 1
