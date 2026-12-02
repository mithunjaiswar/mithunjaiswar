-- Central Car Recovery Dash -> RawData (registry collections_queries row 18)
-- 02-Dec fix + perf:
--  1. TAT: closed cases (rec_tags 111/112/113) end at the close date = last close log, else updated_at
--     (was: only the close log, so 159 Cancelled cases with no close log counted TAT till today).
--  2. Keep-filter uses the same close date (closed > 63 days ago drop out, like every other closed case).
--  3. recovery_status_logs read ONCE (one GROUP BY) instead of 2 lateral lookups per case,
--     and cases are filtered BEFORE the per-case lookups (team, audit, habit, deposit, allocation).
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
    WHERE x.l_keep_close IS NULL
       OR x.l_keep_close::DATE >= DATE_TRUNC('week', CURRENT_DATE)::DATE - INTERVAL '63 days'
)
SELECT
    a.id AS recovery_id,
    DATE_TRUNC('week', a.activation_date)::DATE AS week_start,
    COALESCE(DATE_TRUNC('week', a.l_closed_ts)::DATE, (DATE_TRUNC('week', CURRENT_DATE)::DATE + INTERVAL '7 days')::DATE) AS close_week,
    a.activation_date::DATE AS start_date,
    COALESCE(a.l_closed_ts::DATE, (DATE_TRUNC('week', CURRENT_DATE)::DATE + INTERVAL '7 days')::DATE) AS close_date,
    (COALESCE(a.l_closed_ts::DATE, CURRENT_DATE) - a.activation_date::DATE) AS tat_days,
    EXTRACT(EPOCH FROM (COALESCE(a.l_closed_ts, NOW()) - a.activation_date)) AS tat_seconds,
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
    TO_CHAR(NOW() AT TIME ZONE 'Asia/Kolkata', 'YYYY-MM-DD HH24:MI:SS') AS last_updated
FROM base a
LEFT JOIN fleet_car fcar ON fcar.id = a.car_id
LEFT JOIN fleet_driver fd ON fd.id = a.driver_id
LEFT JOIN LATERAL (
    SELECT fct.team_id
    FROM fleet_car_team fct
    WHERE fct.car_id = a.car_id
        AND fct.start_date <= a.activation_date
        AND fct.start_date <= COALESCE(fct.end_date, CURRENT_DATE)
    ORDER BY fct.start_date DESC
    LIMIT 1
) team ON TRUE
LEFT JOIN fleet_team ft ON ft.id = team.team_id
LEFT JOIN fleet_company_loc fcl ON fcl.id = ft.loc_id
LEFT JOIN fleet_city fcity ON fcity.id = ft.city_id
LEFT JOIN auth_user au ON au.id = a.created_by
LEFT JOIN everest_employee ee ON a.recovery_agent_id = ee.id
LEFT JOIN LATERAL (
    SELECT ra.datetime AS audit_dt
    FROM recovery_audit ra
    WHERE ra.recovery_id = a.id
    ORDER BY ra.id DESC
    LIMIT 1
) ra ON TRUE
LEFT JOIN LATERAL (
    SELECT drh.payment_habit
    FROM driver_repayment_habit drh
    WHERE drh.driver_id = a.driver_id
        AND drh.week_start_date <= DATE_TRUNC('week', a.activation_date) - INTERVAL '14 days'
    ORDER BY drh.id DESC
    LIMIT 1
) drh ON TRUE
LEFT JOIN LATERAL (
    SELECT SUM(a2.amount) AS sd_amount
    FROM mv_deposits_raw a2
    WHERE a2.driver_id = a.driver_id
        AND a2.deposit_type NOT IN ('OWNNOW_TO_OWNNOW', 'SD_TO_OWNNOW')
        AND a2.date::DATE < DATE_TRUNC('week', a.activation_date)::DATE
) sd ON TRUE
LEFT JOIN car_checkin cc ON cc.id = a.checkin_id
LEFT JOIN LATERAL (
    SELECT
        COALESCE(cd.date::DATE, DATE_TRUNC('week', CURRENT_DATE)::DATE + INTERVAL '7 days')::TEXT AS jama_date, ca.driver_id
    FROM car_allocation ca
    LEFT JOIN car_deallocation cd ON cd.id = ca.deallocation_id
    WHERE ca.deactivation_date IS NULL
        AND ca.driver_id IS NOT NULL
        AND ca.car_id = a.car_id
        AND ca.allocation_date <= a.activation_date
    ORDER BY ca.id DESC
    LIMIT 1
) alloc ON TRUE
LEFT JOIN fleet_driver fd2 ON fd2.id = alloc.driver_id
ORDER BY 1
