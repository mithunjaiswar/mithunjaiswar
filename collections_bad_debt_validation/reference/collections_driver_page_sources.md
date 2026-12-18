# Collections driver page (telecaller) - data sources (from Vishesh doc, 2-Dec-2026)

API: GET /car_recovery/collections/drivers/<driver_id>?call_id=<id> (jarvis apps/car_recovery/views/collections/calls.py).
All values read live from jarvis on page load.

| Page value | Source | Rule |
|---|---|---|
| Name, ET ID, city, joining date | fleet_driver | joining date falls back to first car_allocation date |
| Category tags | collection_call.tags + collection_category | today's run |
| Plan / hub / vehicle | car_allocation -> deposit_plan -> common_utils_payment_model_types; fleet_company_loc; fleet_car | newest open allocation (deallocation_id null, deactivation_date null) |
| Cash block | driver_cashblock_details | latest row status BLOCK |
| GPS | fleet_gpsdata, car_dead_km | active if GPS data yesterday/today and car_dead_km.gps_status != 1 |
| Service | car_service + common_utils_status_lookup | uri service-due / urgent-service |
| Agent / sticky agent | collection_call.agent_id, collection_driver_agent + everest_employee | |
| Total OS (card) | Hawkeye hisaab SQL["DRIVER HISAAB"]["EIP"]["META"] (jarvis_api/apps/new_reports/sql.py) | total_os + recovery + car_qrcode_amount, last completed Mon-Sun week |
| Weekly OS | same | weekly_os + recovery + car_qrcode_amount |
| Recovery | same (fleet_leasing_recovery) | payments in that week |
| Deposit | driver_security_deposit | total_amount, balance_amount, paid_amount, total_adjustments_amount |
| Adjustments | fleet_leasing_adjustment | sum per type, is_active=1, is_deleted=0 |
| Live OS | hissab_driver_live_os | newest row live_os |

Sign: positive OS = driver owes -> shown -₹X red; <=0 -> ₹X green "Nothing due".

Pill (first match): Paid ₹X today (Leasing Rent + BANK_TRANSFER_RENT > 0) -> Nothing due (live OS <= 0) -> No payment yet.

14-day strip: rent day = active leasing allocation (not rev-share); green when same-day rent payments >= daily rent - 1
(daily rent = plan daily EMI else rent guide rate).

Paid today (fleet_leasing_recovery, date = today, is_active = 1) - two signals disagree:

| type | Payment received badge (collected.today, LEASING_RECOVERY_TYPES) | Paid ₹X pill / strip (dues.paid_today, RENT_PAYMENT_TYPES) |
|---|---|---|
| Leasing Rent | yes | yes |
| BANK_TRANSFER_RENT | no | yes |
| DEPOSIT_TO_OS | yes | no |
| OS_TO_DEPOSIT | yes | no |

Open question with ops: which types count as "paid today" on both.
