SELECT 'collections_calling_masterlist_collate' AS source, TO_CHAR(MAX(loaded_at) + INTERVAL '5 hours 30 minutes', 'YYYY-MM-DD HH24:MI:SS') AS last_update_ist FROM mv_collections_calling_masterlist WHERE snapshot_date >= CURRENT_DATE - 3
UNION ALL SELECT 'collections_calling_data', TO_CHAR(MAX(last_updated), 'YYYY-MM-DD HH24:MI:SS') FROM collections_calling_data_raw WHERE date >= CURRENT_DATE - 3
UNION ALL SELECT 'collections_bad_debt_mv', TO_CHAR(MAX(last_updated), 'YYYY-MM-DD HH24:MI:SS') FROM analytics.collections_bad_debt_mv WHERE hissab_week >= CURRENT_DATE - 14
UNION ALL SELECT 'jarvis_live_os_tables_incremental_sync', TO_CHAR(MAX(last_sync_time), 'YYYY-MM-DD HH24:MI:SS') FROM hissab_driver_live_os WHERE date >= CURRENT_DATE - 2
UNION ALL SELECT 'mv_daily_recovery', TO_CHAR(MAX(synced_at), 'YYYY-MM-DD HH24:MI:SS') FROM mv_daily_recovery WHERE id >= 44272207
UNION ALL SELECT 'jarvis_parking_tables_incremental_sync', TO_CHAR(MAX(synced_at) AT TIME ZONE 'UTC', 'YYYY-MM-DD HH24:MI:SS') FROM recovery_cars WHERE id >= 60000
