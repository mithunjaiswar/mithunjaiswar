WITH up AS (
 SELECT c.id, c.driver_id, c.agent_id, c.city_id, c.status, c.pushed_at,
  ROW_NUMBER() OVER (PARTITION BY c.city_id ORDER BY c.pushed_at NULLS LAST, c.id) AS upload_seq
 FROM collection_call c
 WHERE c.call_date = CURRENT_DATE AND c.channel = 'tc' AND c.is_deleted = 0
),
ld AS (
 SELECT DISTINCT l.hawkeye_driver_id AS driver_id, l.lead_id FROM crm.lead_driver l
 WHERE l.hawkeye_driver_id IN (SELECT driver_id FROM up)
),
calls AS (
 SELECT 'Connected' AS kind, h.lead_id, h.campaign_id, h.call_start_time, h.telecaller_id FROM crm.lead_callhistory h
 WHERE h.created_at_date = CURRENT_DATE AND h.campaign_id IN (277,290,306,308,309,351,359,399)
 UNION ALL
 SELECT 'Not connected', n.lead_id, n.campaign_id, n.call_start_time, n.telecaller_id FROM crm.lead_callhistory_nc n
 WHERE n.created_at_date = CURRENT_DATE AND n.campaign_id IN (277,290,306,308,309,351,359,399)
),
cu AS (
 SELECT ld.driver_id, COUNT(*) AS calls, COUNT(*) FILTER (WHERE c.kind = 'Connected') AS connected,
  MIN(c.call_start_time) AS first_call, MAX(c.call_start_time) AS last_call
 FROM calls c JOIN ld ON ld.lead_id = c.lead_id GROUP BY 1
),
upr AS (
 SELECT up.*, cu.calls, cu.connected, cu.first_call, cu.last_call,
  CASE WHEN cu.first_call IS NOT NULL THEN ROW_NUMBER() OVER (PARTITION BY up.city_id ORDER BY cu.first_call NULLS LAST, up.upload_seq) END AS call_seq
 FROM up LEFT JOIN cu ON cu.driver_id = up.driver_id
),
outc AS (
 SELECT c.lead_id, MIN(c.campaign_id) AS campaign_id, COUNT(*) AS calls, COUNT(*) FILTER (WHERE c.kind = 'Connected') AS connected,
  MIN(c.call_start_time) AS first_call, MAX(c.call_start_time) AS last_call
 FROM calls c WHERE c.lead_id NOT IN (SELECT lead_id FROM ld) GROUP BY 1
)
SELECT 'In upload' AS type, fc.name AS city, fd.employee_id AS et_id, u.driver_id, NULL::int AS lead_id,
 COALESCE(ag.name, 'No agent') AS agent, u.status AS crm_status, u.upload_seq,
 TO_CHAR(u.pushed_at, 'HH24:MI:SS') AS pushed_at, u.call_seq, TO_CHAR(u.first_call, 'HH24:MI:SS') AS first_call,
 TO_CHAR(u.last_call, 'HH24:MI:SS') AS last_call, COALESCE(u.calls, 0) AS calls, COALESCE(u.connected, 0) AS connected, NULL AS campaign
FROM upr u
LEFT JOIN fleet_city fc ON fc.id = u.city_id
LEFT JOIN fleet_driver fd ON fd.id = u.driver_id
LEFT JOIN everest_employee ag ON ag.id = u.agent_id
UNION ALL
SELECT 'Not in upload', NULL, fd.employee_id, l2.driver_id, o.lead_id, NULL, NULL, NULL, NULL, NULL,
 TO_CHAR(o.first_call, 'HH24:MI:SS'), TO_CHAR(o.last_call, 'HH24:MI:SS'), o.calls, o.connected, lc.name
FROM outc o
LEFT JOIN LATERAL (SELECT l.hawkeye_driver_id AS driver_id FROM crm.lead_driver l WHERE l.lead_id = o.lead_id ORDER BY l.id DESC LIMIT 1) l2 ON TRUE
LEFT JOIN fleet_driver fd ON fd.id = l2.driver_id
LEFT JOIN crm.lead_campaign lc ON lc.id = o.campaign_id
