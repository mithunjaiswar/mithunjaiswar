WITH calls AS (
 SELECT 'Connected' AS call_result, h.lead_id, h.campaign_id, h.call_start_time, h.telecaller_id FROM crm.lead_callhistory h
 WHERE h.created_at_date = CURRENT_DATE AND h.campaign_id IN (277,290,306,308,309,351,359,399)
 UNION ALL
 SELECT 'Not connected', n.lead_id, n.campaign_id, n.call_start_time, n.telecaller_id FROM crm.lead_callhistory_nc n
 WHERE n.created_at_date = CURRENT_DATE AND n.campaign_id IN (277,290,306,308,309,351,359,399)
),
ld AS (
 SELECT DISTINCT ON (l.lead_id) l.lead_id, l.hawkeye_driver_id AS driver_id FROM crm.lead_driver l
 WHERE l.lead_id IN (SELECT lead_id FROM calls) ORDER BY l.lead_id, l.id DESC
),
cc AS (
 SELECT c.driver_id, STRING_AGG(DISTINCT c.channel, ',') AS ch FROM collection_call c
 WHERE c.call_date = CURRENT_DATE AND c.is_deleted = 0 AND c.driver_id IN (SELECT driver_id FROM ld) GROUP BY 1
)
SELECT CASE c.campaign_id WHEN 277 THEN 'Mumbai' WHEN 306 THEN 'Pune' WHEN 308 THEN 'Kolkata' WHEN 309 THEN 'Delhi NCR'
  WHEN 351 THEN 'Chennai' WHEN 359 THEN 'Bangalore' WHEN 399 THEN 'Hyderabad' WHEN 290 THEN 'Bangalore' END AS city,
 c.campaign_id, lc.name AS campaign, c.call_result, c.lead_id, ld.driver_id,
 TO_CHAR(c.call_start_time, 'YYYY-MM-DD HH24:MI:SS') AS call_time, c.telecaller_id,
 COALESCE(cc.ch, 'Not in collection_call today') AS todays_collection_call_channel
FROM calls c
LEFT JOIN ld ON ld.lead_id = c.lead_id
LEFT JOIN cc ON cc.driver_id = ld.driver_id
LEFT JOIN crm.lead_campaign lc ON lc.id = c.campaign_id
ORDER BY 1, c.call_start_time
