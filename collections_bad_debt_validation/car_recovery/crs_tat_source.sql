WITH lg AS MATERIALIZED (
    SELECT sl.recovery_id,
           MIN(sl.datetime) FILTER (WHERE sl.actions = 'create') AS t_create,
           MIN(sl.datetime) FILTER (WHERE sl.actions = 'agent-assigned') AS t_agent,
           MIN(sl.datetime) FILTER (WHERE sl.actions = 'key-collected') AS t_key,
           MIN(sl.datetime) FILTER (WHERE sl.actions = 'audit-complete') AS t_audit,
           MIN(sl.datetime) FILTER (WHERE sl.actions = 'checkin') AS t_chk,
           (ARRAY_AGG(sl.datetime ORDER BY sl.id DESC) FILTER (WHERE sl.recovery_status IN ('complete','failed','cancelled')))[1] AS log_close
    FROM recovery_status_logs sl
    WHERE sl.recovery_id IN (SELECT id FROM recovery_cars WHERE activation_date >= DATE '2026-06-01')
    GROUP BY 1
),
rb AS MATERIALIZED (
    SELECT a.id, a.car_id, a.activation_date,
           COALESCE(l.t_create, a.activation_date) AS t_req, l.t_agent, l.t_key, l.t_audit,
           COALESCE(l.t_chk, cc.activation_date) AS t_chk,
           CASE WHEN a.rec_tags_id = 111 THEN COALESCE(l.log_close, a.updated_at AT TIME ZONE 'Asia/Kolkata') END AS t_close
    FROM recovery_cars a
    JOIN lg l ON l.recovery_id = a.id
    LEFT JOIN car_checkin cc ON cc.id = a.checkin_id
),
tm AS MATERIALIZED (
    SELECT DISTINCT ON (r.id) r.id, fc.name AS city
    FROM rb r
    JOIN fleet_car_team fct ON fct.car_id = r.car_id AND fct.start_date <= r.activation_date
    JOIN fleet_team ft ON ft.id = fct.team_id
    JOIN fleet_city fc ON fc.id = ft.city_id
    ORDER BY r.id, fct.start_date DESC
),
st AS (
    SELECT tm.city, s.stage, s.t_end, EXTRACT(EPOCH FROM (s.t_end - s.t_start)) / 3600.0 AS h
    FROM rb r
    JOIN tm ON tm.id = r.id
    CROSS JOIN LATERAL (VALUES
        ('Request → Agent Assigned', r.t_req, r.t_agent),
        ('Agent Assigned → Key Collected', r.t_agent, r.t_key),
        ('Key Collected → Audit Complete', r.t_key, r.t_audit),
        ('Audit Complete → Check-in', r.t_audit, r.t_chk),
        ('Check-in → Closed', r.t_chk, r.t_close),
        ('Request → Closed', r.t_req, r.t_close)
    ) s(stage, t_start, t_end)
    WHERE s.t_start IS NOT NULL AND s.t_end IS NOT NULL AND s.t_end >= s.t_start
      AND s.t_end >= DATE '2026-09-21'
)
SELECT city,
       TO_CHAR(DATE_TRUNC('week', t_end)::DATE, 'YYYY-MM-DD') AS week,
       stage,
       COUNT(*) AS sample_n,
       ROUND(AVG(h)::NUMERIC, 2) AS avg_hours,
       ROUND((PERCENTILE_CONT(0.9) WITHIN GROUP (ORDER BY h))::NUMERIC, 2) AS p90_hours
FROM st
GROUP BY 1, 2, 3
ORDER BY 1, 2, 3
