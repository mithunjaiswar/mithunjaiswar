# Zero & Low Deposit Monitoring Dashboard: full documentation

Last checked: 22-Dec-2026 (raw_v2 refresh 22-Dec 15:22 IST)
Owner: Mithun Jaiswar

---

## 0. Quick links

| What | Link |
|---|---|
| Dashboard (main file) | https://docs.google.com/spreadsheets/d/1zsGMzqah8XCVfDM7f7R-BeNmK5DU5MxqTJ89xPJ25Sw/edit |
| Action_List (Pan India) | https://docs.google.com/spreadsheets/d/1zsGMzqah8XCVfDM7f7R-BeNmK5DU5MxqTJ89xPJ25Sw/edit#gid=36873380 |
| BLR_Action List | …/edit#gid=1710039523 |
| Mum_Action_List | …/edit#gid=1985213156 |
| CHN_Action List | …/edit#gid=431298388 |
| KOL_Action_List | …/edit#gid=2103648168 |
| Pune_Action_List | …/edit#gid=1367801670 |
| raw_v2 (main data) | …/edit#gid=685129498 |
| 0 DP \| Week to Date. | …/edit#gid=173820001 |
| 0 DP \| Weekly | …/edit#gid=173820002 |
| Leadership \| 0 DP (v2) | …/edit#gid=777119373 |
| Daily_Trend | …/edit#gid=329745867 |
| Weekly Performance | …/edit#gid=1911262207 |
| SQL registry (SQL query Automation) | https://docs.google.com/spreadsheets/d/1uKeBnDSiKO1Lyei-vadU66P3nUFfCL_pUemyKq4r7QE/edit (tab `collections_queries`) |
| Superset (query runner) | https://reports.everestfleet.com |

City Calling_Masterlist sheets (City_sheet script writes here, reads collated by the DAG):

| City | Link |
|---|---|
| Bangalore | https://docs.google.com/spreadsheets/d/1cqtYRXzgrfT9C32oPo50JY0jUDbd0j2LGIHgXAaDv3g/edit?gid=1439706716 |
| Chennai | https://docs.google.com/spreadsheets/d/192b4gADIm3KfvshyjeuEvP0DGgVgIPzGehe_uChnE4I/edit?gid=451566495 |
| Hyderabad | https://docs.google.com/spreadsheets/d/1GLzLpDT8enQgXEjmxkuRAypxbToBY8UYiMxnocERGjE/edit?gid=451566495 |
| Kolkata | https://docs.google.com/spreadsheets/d/1vPodl3Ds77tyFT7FAk4F7fYAu9A5RSdC8NRF5Y2MmZI/edit?gid=451566495 |
| Mumbai | https://docs.google.com/spreadsheets/d/1sGaKUCpf1JCqgvoBulZ21oZ8mKWnKbHpJwRGvyfeQGw/edit?gid=451566495 |
| Pune | https://docs.google.com/spreadsheets/d/1YLqE7H-itBtb76LRTOKCAmR28ttQwzu_pNkplAweiso/edit?gid=596010010 |
| Delhi NCR | https://docs.google.com/spreadsheets/d/1EgvSmWCBriuIhZWg3XNI5_Smz-U3YwIS4xZ5ohtZIDc/edit?gid=451566495 |

---

## 1. What the dashboard is for

- Tracks pilots who are on **0 deposit or low deposit**, and every pilot that needs a collections action this week.
- Tells agents **who to call and what action to take** (P0 / P1 / P2), city-wise.
- Gives leadership daily, week-to-date and weekly numbers: active pilots, rent, collection %, critical pilots, car recovery, bad debt, churn.
- Week = Monday to Sunday (Hissab week). D1 = Monday … D7 = Sunday.

---

## 2. Data flow (end to end)

```
Reporting PG (Postgres)                          SQL registry (collections_queries)
  analytics.collections_bad_debt_mv   ┐            row 4  -> raw_v2!A4        (every 1 hour)
  analytics.ssot_alloc_dealloc_full   │            row 7  -> raw_v2!A15001    (Mon 7:15 + 13:15, last week)
  hissab_driver_live_os               │  SQL  ->   row 8  -> Comms!A3         (9,10,11 AM,12 PM)
  mv_daily_recovery, mv_deposits_raw  │            row 38 -> Current_BadDebt!A1 (Mon & Tue 8 AM, 8 PM)
  car_allocation, recovery_cars ...   ┘
                                                         |
                                                         v
                               raw_v2 / Comms / Current_BadDebt tabs (pasted values)
                                                         |
                         calc + lists (helpers, dropdown options, selected week)
                                                         |
          Action_List + city Action lists, Leadership, Daily_Trend, Weekly Performance (formulas)
                                                         |
                City_sheet Apps Script -> writes cols BV:CH in each city Calling_Masterlist
                                                         |
     Airflow DAG collections_calling_masterlist_collate (23:00 IST) -> public.mv_collections_calling_masterlist
                         (read back by the raw_v2 SQL for Agent, Actioning Type, Yesterday Remarks)
```

Older tabs (0 DP | Week to Date., 0 DP | Weekly, 0_performance_dash, Recovery Source, Allocation Source, 0dp_raw) use separate saved source tabs that are **not refreshing now** (see Known issues).

---

## 3. SQL registry rows (source of the data)

Registry: `SQL query Automation` → tab `collections_queries`. Runner columns: C Clear, D Output sheet id, E Tab, F Start cell, G Run (TRUE/FALSE), H Clear range, I Last run, J Message, K Owner, L Run time.

| Reg row | No | Output tab | Start | Clear range | Run | Schedule | Last run status (22-Dec) |
|---|---|---|---|---|---|---|---|
| 4 | 2 | raw_v2 | A4 | FW15000 | TRUE | Every 1 hour | 15:26 SUCCESS, 13,612 rows (2.56 min) |
| 7 | 5 | raw_v2 | A15001 | FW45000 | FALSE (runs on its Monday schedule) | Monday 7:15 + 13:15 (last week block) | 14-Dec 07:52 SUCCESS, 14,357 rows |
| 8 | 6 | Comms | A3 | V5000 | FALSE (4x morning) | 9, 10, 11 AM, 12 PM | 22-Dec 11:59 SUCCESS, 1,834 rows |
| 38 | 36 | Current_BadDebt | A1 | J | TRUE | Mon & Tue 8 AM, 8 PM | 22-Dec 15:36 SUCCESS, 12,150 rows |

- Row 4 and row 7 are the **same query**. Row 7 only changes the look-back from `-7` to `-14` days so it writes the previous week below the current week (header at raw_v2 row 15001, data from 15002).
- Local copies of the SQL (scratchpad): `zdp/q_row4.sql`, `q_row7.sql`, `q_row8.sql`, `q_row38.sql`.

### 3.1 Safety guard in every query
The final `WHERE` has checks like `(select 1 / (count(*) / 5000) from lod ...) is not null`. If a source table is half-loaded (count below the limit), integer division gives 0 → `1/0` → the query **fails on purpose**, so the sheet is never overwritten with partial data.

raw_v2 guards:
- `rec_day` yesterday ≥ 100 rows
- `hissab_driver_live_os` (yesterday+today) ≥ 5,000 drivers
- `ssot_alloc_dealloc_full` subset ≥ 1,000 rows
- `mv_deposits_raw` totals ≥ 100,000 pilots
- `rec_day` last 7 days has all 7 dates
- `collections_bad_debt_mv` last week ≥ 5,000 pilots

Comms guards: live OS ≥ 5,000, active-car pilots ≥ 5,000, mvw ≥ 5,000, mv_deposits_raw ≥ 1,000,000 rows.
Current_BadDebt guard: current_data ≥ 5,000 rows. Week used = latest hissab_week in the MV up to this IST week (28-Dec fix: on Monday the new week is not in the MV yet, and the old `DATE_TRUNC(week, CURRENT_DATE)` (UTC) made the guard fail with "division by zero").

### 3.2 Source tables used by the raw_v2 query

| Table | Used for |
|---|---|
| analytics.collections_bad_debt_mv (`for_collections = 1`, last 4 weeks) | Weekly OS (dash), city, product, payment habit, tenure, lead id, collection_pct (L2W tag) |
| hissab_driver_live_os (`is_active = 1`, from Mon-8 days) | Daily live OS, recovery, daily rent, weekly_os_live |
| fleet_driver | employee_id ↔ driver_id, name |
| car_allocation (`deallocation_id is null and deactivation_date is null`) | Has car now |
| analytics.ssot_alloc_dealloc_full | Joins (New Join / Rejoin / Resurrection), sd_amount, car_id, jama_date, first allocation |
| mv_daily_recovery (from 2026-09-01, last 56 days) | Collections: razorpay, phonepe, other_positive, positive_adjustment, deposit_to_os |
| mv_deposits_raw (excl. OWNNOW_TO_OWNNOW, SD_TO_OWNNOW) | Deposit now, deposit as of any day, OS_TO_DEPOSIT top-ups |
| public.collections_calling_data_raw (Mumbai only campaigns 277, 456) | Attempts, connects, last attempt / connect time, last sub-disposition |
| public.mv_collections_calling_masterlist (last 4 weeks) | Agent, actioning type, yesterday remarks |
| recovery_cars + recovery_status_logs | Car recovery start / close (closed if rec_tags_id in 111,112,113; close date = last complete/failed/cancelled log) |
| car_dead_km | GPS km, Uber km, dead km, week-start GPS |
| fleet_dailytrip, fleet_ola_dailytrip | Trips, fare + tip, cash, subscription, acceptance |
| account_ledger + fleet_leasing_total_os | Last week closing OS |
| garage_jobcard + garage_garage_status (status ≠ 23, open, last 30 days) | Car in garage |
| fleet_car, fleet_car_model | Car number, car model |
| crm.lead_driver | Lead ID fallback |

### 3.3 Who is in raw_v2 (population `pop`)
Union of:
1. Pilots in collections_bad_debt_mv for this week or last week.
2. Pilots with an active car now (current week).
3. Pilots with a live OS row this week or last week.
4. New Join / Rejoin / Resurrection allocations from last Monday to today.

---

## 4. raw_v2 tab

- Size 29,762 × 180 columns (A to FW).
- Row 1: section headers. Row 2: column headers. Row 3: definitions. Data: row 4 onward (this week).
- Row 15001: header again, row 15002 onward: **last week** block (registry row 7).
- B column = Data Refreshed At (IST).

### 4.1 Sections

| Start col | Section |
|---|---|
| A | 1. Pilot |
| Q | 2. Action To Take |
| S | 3. Join & Deposit |
| AD | 4. Weekly OS & Collection |
| AT | 5. Rent |
| AW | 6. RISK |
| BG | 7. Car Recovery & Jama |
| BP | 8. Uber & Driving |
| CH | 9. Calling |
| CQ | 10. Day-wise (D1 = Mon … D7 = Sun) |
| FW | CAR IN GARAGE |

### 4.2 Column dictionary (with logic)

**1. Pilot (A–P)**

| Col | Header | Logic |
|---|---|---|
| A | Week (Mon) | Monday of the Hissab week |
| B | Data Refreshed At | now() IST |
| C | Employee ID | ETM / partner id |
| D | Lead ID | from collections_bad_debt_mv, else crm.lead_driver (latest) |
| E | Pilot Name | fleet_driver.name |
| F | City | MV city → last MV city → last allocation city |
| G | Product | `<product> - EIP` if EIP; `Leasing - Single` if Leasing; else product (EV_Leasing, EV_D2O, D2O, Own Now, Revenue Share, Fixed Pay …). EV + D2O + eip_tag=1 = EV_Leasing |
| H | ELC / Non-ELC | ELC if tenure < 30 days, else Non_ELC, Unknown if no tenure |
| I | Tenure Days | MV tenure, else (week end − first allocation date) |
| J | Car Numbers (now) | active allocations, comma separated |
| K | Car Model (now) | latest allocation's model |
| L | Cars Held This Week | distinct cars during the week |
| M | Has Car Now | Active / Inactive (open car_allocation) |
| N | Agent (this week) | latest agent from Calling_Masterlist up to this week, else Unassigned |
| O | Actioning Type | D2O only; latest masterlist actioning type, default Penalty |
| P | Rank in City | row_number per week+city ordered by product key, then most negative weekly OS |

**2. Action (Q–R)**

Q **Action To Take** (checked in this order):
1. **P0 - Critical (In car recovery)** / **P0 - Critical (Not in car recovery)**: pilot is critical at EOD (ct=1) AND (recovery open OR no join date OR 2+ days since join).
2. **P1 - Cancel the car recovery (OFC)**: recovery open AND deposit − dues > 0 (pilot now owes less than deposit).
3. **P1 - Near surpass (<=1 day rent to deposit)**: owes > 0 AND deposit − dues ≤ daily rent.
4. **P2 - OS not collected**: owes today > 0 OR weekly OS left > 0.
5. else **No action**.
- If the car is in garage, ` - (Car in Garage)` is added at the end.

R **Stage Today**: 6. Car Recovery Closed → 5. In Car Recovery → 0. Not Active (no live OS today) → 4. Owes >= Deposit - START RECOVERY → 3. Critical → 2. Owes - not critical yet → 1. Paid Up.

**Critical rule (Risk)** — per day, `dp` = current deposit, `rr` = daily rent, `oa` = dues after that day's collection (morning), `oe` = dues at EOD:

| Product key | Critical when |
|---|---|
| Own Now | dues ≥ 30,000 |
| D2O | deposit > 0 and dues ≥ 70% of deposit |
| SINGLE (Leasing) / EV | deposit − dues ≤ 1 day rent |
| Revenue Share / Fixed Pay | deposit > 0 and dues ≥ deposit |
| EIP | dues ≥ 25,000 |
| any | dues ≤ 0 → not critical; also critical if owes ≥ deposit (surpass) |

Morning risk also flags `dues > 0 and dues ≥ deposit`.
Cutoff day `co` = today's weekday if today's live OS exists, else yesterday (min 1). Past weeks = 7.

**3. Join & Deposit (S–AC)**

| Col | Header | Logic |
|---|---|---|
| S | Last Join Type | New Join / Rejoin / Resurrection (latest join ≤ week end) |
| T | Last Join Date | allocation date of that join |
| U | Joined This Week | New Join / Rejoin (Rejoin includes Resurrection) if join in this week, else Existing |
| V | Days Since Join | cutoff day − join date |
| W | Deposit at Allocation | max(deposit balance on join date, sd_amount) |
| X | Deposit Bucket at Allocation | Unknown / 0 Deposit (≤0) / 1-3K / 3-5K / 5K+ |
| Y | Deposit Now | current deposit (min 0) |
| Z | Deposit Bucket Now | same buckets on Y |
| AA | Deposit for Dash | **max deposit in 14 days**: joined this week → max of last 14 days to cutoff; else max of the 14 days before the week. Becomes 0 if own deposit (excl. OS_TO_DEPOSIT top-ups) ≤ 0 AND total ≤ 1,000 (8-Dec rule: small OS_TO_DEPOSIT top-ups ≤1000 still count as 0 DP) |
| AB | Deposit Bucket for Dash | buckets on AA — **this is the main cohort filter of the dashboard** |
| AC | Joined This Week at 0 Deposit | Yes if U ≠ Existing and X = 0 Deposit |

**4. Weekly OS & Collection (AD–AS)**

| Col | Header | Logic |
|---|---|---|
| AD | Last Week Closing OS | account_ledger + fleet_leasing_total_os for last week |
| AE | Weekly OS to Collect | collections_bad_debt_mv total_os (negative = owes) |
| AF | Weekly OS incl. Live-only Pilots | −abs(min(MV weekly OS, or Monday weekly_os_live, 0)) |
| AG | OS Bucket | 0-500, 500-1K, 1-2K, 2-3K, 3-5K, 5-10K, 10-15K, 15-20K, 20-25K, 25-30K, 30K+ |
| AH | Collected This Week | all recovery types sum |
| AI / AJ / AK / AL / AM | Razorpay / PhonePe / Other Payment / Positive Adjustment / Deposit to OS | split of AH |
| AN | Weekly OS Collected (100% cap) | daily collection applied only up to weekly OS (no over-count) |
| AO | Weekly OS Left | AE + min(AH, abs(AE)) |
| AP | Collection % | min(AH, abs(AE)) / abs(AE), 0 if AE = 0 |
| AQ | Collection Status | blank if not in collections dash; Full Paid (or left < ₹100); Partial Paid; Not Paid |
| AR | Last Week OS + Recovery | max(0, AD + AH) |
| AS | Last Paid Date | last razorpay / phonepe / other_positive payment |

**5. Rent (AT–AV)**: AT Days Rented This Week, AU Rent This Week (negative), AV Daily Rent.

**6. Risk (AW–BF)**

| Col | Header | Logic |
|---|---|---|
| AW | Live OS Now | latest live OS in the week (D7…D1) |
| AX | Live OS + Deposit | AW + deposit (negative = loss if pilot leaves) |
| AY | Risk - Morning | Yes/No (critical rule on morning dues) |
| AZ | Risk - That Day (EOD) | Yes/No |
| BA | Morning List Status | Still Critical / Out of Critical (only if morning critical) |
| BB | Owes >= Deposit (that day) | surpass flag on cutoff day |
| BC | First Surpass Date | first day of week with surpass |
| BD | New Surpass Date | BC, but blank if already surpassed on last Sunday |
| BE | Payment Habit | from MV |
| BF | L2W Payment Tag | `L2W: 0%` if 0% collection both last 2 weeks; `L2W: 1%-80%` if 1–80% both weeks |

**7. Car Recovery & Jama (BG–BO)**: BG In Car Recovery (No / Open / Closed), BH Start, BI Close (only if closed this week), BJ Recovery Pending Days (today − start for open cases), BK Surpassed After Last Join, BL Recovery Raised After Last Join, BM Recovered After Last Join (1/0), BN Last Jama Date (4 weeks, only pilots without a car now), BO Last Jama Date (this + last week).

**8. Uber & Driving (BP–CG)**: BP Uber Earnings (fare + tip), BQ Cash Collected, BR Uber Subscription, BS Uber Trips, BT Trips Last Week, BU Acceptance Rate (accepted / dispatched), BV GPS km, BW Uber km, BX Dead km, BY Days With Car, BZ Not-Driven Days (car days with 0 trips), CA/CB same for last week, CC Not Driven Yesterday (`ND` if car yesterday and 0 Uber+Ola trips), CD GPS Yesterday (GPS>0 / GPS=0 for D2O, Own Now, Leasing-Single), CE Week Start GPS (No Car / GPS Active / GPS Inactive), CF Allocation Type (D2O new join/resurrection ≥ 17-Aug), CG Trip Tier (D2O slabs by last week trips, others Base Tier).

D2O trip slabs:

| City | Tiers |
|---|---|
| Mumbai | 0-14, 15-29, Base ≥30 |
| Pune, Chennai, Kolkata | 0-14, 15-39, Base ≥40 |
| Hyderabad | 0-14, 15-40, Base ≥41 |
| Delhi NCR | 0-14, 15-34, Base ≥35 |
| Bangalore | 0-14, 15-44, Base ≥45 |

**9. Calling (CH–CP)**: CH/CI Calls Attempted/Connected (week), CJ/CK Today, CL Last Attempt Time, CM Last Connect Time, CN Last Disposition (latest non-blank sub-disposition), CO Yesterday Remarks (masterlist snapshot: Remarks, Follow-up Date, Call Status, Collections / ND / Critical Risk Disposition, Driver Confirmation, Min Uber Trips Pitch), CP In Collections Dash (1/0).

**10. Day-wise (CQ–FV)**, 7 columns each (D1..D7):

| Cols | Metric |
|---|---|
| CQ–CW | Live OS |
| CX–DD | Collection |
| DE–DK | Weekly OS Collected (100% cap) |
| DL–DR | Risk Morning (1/0) |
| DS–DY | Risk That Day (1/0) |
| DZ–EF | Owes >= Deposit (1/0) |
| EG–EM | Calls Attempted |
| EN–ET | Calls Connected |
| EU–FA | Bad Debt Type (1 = active pilot owes above deposit, 2 = left / no car, live OS + deposit < 0) |
| FB–FH | Bad Debt (Rs) |
| FI–FO | Rent (rent posted next day, shifted back 1 day) |
| FP–FV | Days Not Paid (days since last payment or join, max 60) |

**FW** Car in Garage: `Yes - <status> (since DD-Mon)` or No.

---

## 5. calc tab (helper)

| Cell | Content |
|---|---|
| B1 | Selected week. Formula (fixed 22-Dec): `=IFERROR(INDEX(SORT(UNIQUE(FILTER(INDIRECT("raw_v2!A4:A"&calc!$N$1),INDIRECT("raw_v2!A4:A"&calc!$N$1)<>"",INDIRECT("raw_v2!A4:A"&calc!$N$1)<>"Week (Mon)")),1,FALSE),IF(calc!$F$2="Last week",2,1)),"")` → latest week (or 2nd latest when F2 = Last week) |
| B2 | Date of B1 |
| N1 | `=ROWS(INDIRECT("raw_v2!A:A"))` (29,762) |
| F2:F3 | This week / Last week |
| G2 | City list (UNIQUE) |
| H2 | Product list (UNIQUE) |
| I2:I6 | Deposit: All / 0 Deposit / <=3K (incl. 0) / 3-5K / 5K+ |
| J2:J5 | Join: All / Joined this week at 0 Deposit / Joined this week (any deposit) / Existing pilots |
| K2:K7 | Action: All / P0 - Critical (Not in car recovery) / P0 - Critical (In car recovery) / P1 - Cancel the car recovery (OFC) / P1 - Near surpass (<=1 day rent to deposit) |
| L2:L4 | Called: All / NOT called today / Called today |
| M2:M7 | Joined: All / Joined today / yesterday / last 3 days / last 7 days |
| A4 | Row mask on raw_v2 F (city), G (product), AB (deposit for dash), AC + U (join) |
| B4 | Action needed (Q ≠ "No action") |
| C4 | B4 AND CJ = 0 (not called today) |
| D4 | P0 rows |

---

## 6. Action_List tabs (agent call list)

Tabs: Action_List (Pan India), BLR_Action List, Mum_Action_List, CHN_Action List, KOL_Action_List, Pune_Action_List. All have the same structure.

Row 2 filters (dropdowns):

| Cell | Filter | Options from |
|---|---|---|
| B2 | Employee ID (type one ID → only that pilot) | free text |
| E2 | Action | calc!K2:K7 |
| G2 | Called today | calc!L2:L4 |
| I2 | City | calc!G2:G40 |
| K2 | Joined | calc!M2:M7 |
| M2 | Deposit (dash) | calc!I2:I7 |
| O2 | Product | calc!H2:H40 |

- A4 = refresh time text. Row 5 = headers (Mum_Action_List L5 = "Action To Take", fixed 22-Dec).
- A6 = one FILTER formula. Columns pulled from raw_v2, in order:
  C Employee ID, E Name, J Car No, F City, M Has Car, G Product, N Agent, T Join Date, U Joined This Week, V Days Since Join, W Deposit at Alloc, Q Action, R Stage, AW Live OS, Y Deposit Now, AX Live OS + Deposit, AO Weekly OS Left, AE Weekly OS, AH Collected, BS Trips, BP Earnings, BZ Not-Driven Days, CC ND Yesterday, CJ Calls Today, CH Calls Week, CN Last Dispo, BG In Car Recovery, AS Last Paid, CO Yesterday Remarks.
- Conditions: Week = calc!B1 AND Q ≠ "No action" AND all filters.
- Sort: Action (col 12) A→Z, Join Date (col 8) newest first, Live OS (col 14) most negative first.

---

## 7. Comms tab (WhatsApp dues message data)

Source: registry row 8 → Comms!A3 (4 times every morning).
Who is included: product SINGLE (Leasing - Single), deposit now ≤ 3,000, Overall Due (live OS) < 0, has a live OS row this week (car now, or ran this week and last car shown).

| Placeholder | Field |
|---|---|
| {{1}} | Date (today) |
| {{2}} | Vehicle No |
| {{3}} | Earnings |
| {{4}} | Subscription Fee |
| {{5}} | Cash Collection |
| {{6}} | Uber Transfer (A-B-C) |
| {{7}} | Current Deposit |
| {{8}} | Rent Days |
| {{9}} | Last Week Pending Arrears |
| {{10}} | Rent Amount (Current Week) |
| {{11}} | Uber Transfer |
| {{12}} | Pending Arrears (A+B+C) = last week arrears − rent this week + Uber transfer |
| {{13}} | Recovered Amount (Current Week) = Overall due − pending arrears |
| {{14}} | Overall Due (D+E) = live OS now |

Columns after the placeholders (O–V): partner_et_id, partner_name, lead_id, city, product, car_status, live_os_row_date, last_updated. Sorted by city, then most negative due.

---

## 8. Current_BadDebt tab

Source: registry row 38 → A1:J (Mon & Tue 8 AM, 8 PM). Current Hissab week, `for_collections = 1`.

| Col | Field | Logic |
|---|---|---|
| A | partner_et_id | |
| B | city | |
| C | product_type | |
| D | net_os | total_os + total_collected_100_pct |
| E | deposit | week_end_deposit |
| F | bad_debt | Own Now and no active car → min(net_os, 0); else if net_os + deposit < 0 → net_os + deposit; else 0 |
| G | attrition | Yes if jama last week and no active allocation now |
| H | joined_at_0_deposit | Yes if deposit at last join (last 49 days) = 0 |
| I | last_join_date | |
| J | last_updated_at | IST |

- L1 = filter on joined_at_0_deposit.
- N3:T6 = SUMIFS of bad debt (negative OS) by city × product.
- The SQL text is also kept in V1.

---

## 9. Leadership | 0 DP (v2) and v1

Filters: A5 Reporting date (cutoff, "Latest completed day" option), C5 Focus city, E5 Deposit at allocation (uses raw_v2 **X**), G5 Product, I5 Payment habit, K5 Tenure, D8 Driver status.
Helpers Q1:Q9; big LET in T4; helper blocks T5:AE150 that pick the right D1..D7 column with CHOOSE by weekday.
v1 = same layout, A5 = Latest completed day, C5 = Pan India.

**Daily block (row 11+)** metrics:
Active drivers · Prior-day rent posted¹ · Gross collected on reporting date · Collected against weekly dues · Rent paid %¹ · Active drivers critical at EOD / latest · Active AM critical drivers not called² · Active drivers in car recovery · Active owing ≥ deposit, recovery not started³ · Active drivers in recovery for more than 2 days · Bad debt exposure • active · Bad debt exposure • inactive · Total bad debt exposure · Drivers with live dues, no payment for >2 days⁴.

**Week to date block** ("WEEK TO DATE | 21 Dec – 22 Dec 2026"):
Unique active drivers WTD · WOS - Monday opening · New OS (Daily Rent) - WTD · Collected - week to date · Rent paid - WTD · Opening weekly dues collection % · Collection % - WTD · critical / not called / recovery / bad debt / no payment rows as above (cutoff snapshot).

**Footnotes (on sheet):**
1. New OS is rent posted through the reporting cutoff, using Daily_Trend's booking dates. WTD collections include receipts applied to opening dues and to new OS.
2. Daily uses Daily_Trend's AM critical and call flags. WTD counts drivers active at cutoff who were AM-critical and had no call attempt during the period.
3. Recovery uses the day's live OS record for active status. The gap counts active drivers owing at least their current deposit with no recorded recovery start by cutoff.
4. Source: Daily_Trend non-payment bands (3+ days, drivers with outstanding dues at cutoff).
- WTD drivers count each driver with a live OS record once. Critical, recovery, bad debt and payment ageing use the cutoff snapshot.
- Amounts in ₹ lakh. **WTD Collection % = WTD collected ÷ (Monday opening WOS + new OS from daily rent).** Both tables use Deposit at Allocation.

**Weekly close block** ("WEEKLY CLOSE | CHURN, COLLECTIONS & BAD DEBT"): Completed week selector; Unique drivers active during week · Drivers who churned and remain inactive · Monday opening WOS · New OS from posted rent · Gross collected · Collection % · Critical drivers at Sunday cutoff …

Snapshot 22-Dec (partial day): Pan India active 1,337.

---

## 10. Daily_Trend tab

Filters: B1 City, B2 Product, B3 SD Bucket, B4 Payment Habit, B5 ELC (dropdowns from `lists`). Rows 7–9 = day header; A9 = "Data: <refresh time>".

Metrics (per day column):

| Group | Metrics |
|---|---|
| Pilots & Joins | Active pilots · Active pilots - 0 deposit · New joins (incl. rejoins, Ress) · of which 0 Deposit · of which allocated, no Live OS yet · of which 0 Deposit & no Live OS yet |
| Rent vs Paid | Daily Rent -(1) · Daily Rent (Advance pay) · Rent paid % - day · Rent due - WTD · Rent paid - WTD · Rent paid % - WTD |
| Collection | WOS - Monday opening · New OS (Daily Rent) - WTD · Total OS · Collected that day · Collected - WTD · Collection % of Total OS (With Advanced) · WOS collected - day (100% logic) · WOS recovery % - WTD (100% logic) · Pending OS - EOD |
| Critical & Calling | Critical pilots - Morning · Critical pilots - EOD · Critical resolved % · Critical - Attempted · Critical - Connected · Critical - Not called (Action need) |
| Car Recovery | Opening (active pilots) · New · Closed · Recovery TAT (avg days) · Pending EOD · Pending ageing 0-2 / 3-5 / 6-7 / 8-14 / 15+ days (Action need) · Inactive pilots still in car recovery (Action: remove) |
| Os Surpass | Surpass pilots (OS ≥ deposit) · recovery raised · no recovery (Action need) · Recovery Raised % |
| Bad Debt | 1. Active bad debt (Live OS ≥ deposit) pilots · amount · % of total OS · per driver · per day · 2. Non-active bad debt (left, owes above deposit) pilots · amount · % · per driver · per day · Total bad debt amount |
| Not Paying | Not paid 1-2 / 3-5 / 6-7 days: pilots · attempted · connected … |

---

## 11. Weekly Performance tab

Completed-week city scorecard. Filters: A5 Week, C5 City, E5 Deposit, G5 Product, I5 Driver status. Big LET in V4 using CHOOSECOLS on raw_v2.

Metrics: Unique drivers active during week · Drivers churned and still inactive · Monday opening WOS · New OS from posted rent · Total dues · Gross collected · Collection % · Critical drivers at Sunday close · Open recovery at Sunday close · Bad debt exposure active / inactive / total · Bad debt on churned drivers · Churned drivers with bad debt exposure.

Week-by-week trend table + Saved weekly history (first saved week 16-Nov, 0 Deposit · Leasing - Single · All drivers; money in rupees).

Definitions on sheet:
- Churn = car returns in the selected week where the driver is still inactive in the latest feed (rejoined drivers excluded).
- Bad debt = Sunday exposure above deposit before financial close. Money in ₹ lakh.
- raw_v2 keeps a rolling history; saved rows keep the exact selection.

Snapshot (week ending 20-Dec, Pan India): active 1,546 · churned 591 · collection 62.7% · total bad debt ₹38.28 L.

---

## 12. 0 DP | Week to Date. / 0 DP | Weekly (older scorecards)

Note: the tab name "0 DP | Week to Date. " has a dot and a trailing space.

Filters (WTD): B3 Cutoff (options from Recovery Source K2:K20), D3 Product, F3 Deposit bucket (uses AB, AA is the amount), H3 Focus city, B5 Habit, D5 Tenure, F5 Driver status, H5 Drop-off date. B4 = As of, D4 = Week begins. Weekly: B3 "Latest closed week".
Helpers: K:BA (big LET in K2, AK2, AQ2:BA2) using '0 DP | Allocation Source', '0 DP | Recovery Source', 0dp_raw. Hard-coded dates inside: DATE(2026,11,25), 11-29, 12-2, 11-9, 11-16.

Sections and rows:
- **01 COLLECTIONS**: Total drivers in cohort · Active at cutoff · with negative live OS · under recovery · Churn this week (incl. undated inactive) – Recovery / Voluntary · Prior churn still on list · Churned total · Total net dues · Less prior-week closing credits · Net opening OS · New dues from posted rent WTD · Total gross received WTD · applied to opening dues · beyond opening · Collection % · Last week closing OS · Current week live OS · Outstanding at cutoff.
- **02 OUTREACH**: Drivers with dues · owing > ₹1,000 · % owing > ₹1,000 · without dues · OS unavailable · attempted · reached · not reached · not attempted · Outstanding on not attempted.
- **03 RECOVERY**: Under recovery at cutoff · Cases raised WTD · Open at cutoff · Raised this week still open · Closed WTD · Closed on payment · Vehicle recovered · Cancelled · Failed · Active above deposit, recovery not initiated · same with dues > ₹1,000 · Active above deposit · Recovery pending > 2 days · Active unpaid > 2 days · Outstanding unpaid > 2 days.
- **04 BAD DEBT**: Probable bad debt if active leave (AX) · Active with negative OS after deposit · Total inactive bad debt · inactive drivers · with bad debt · Prior carryover (AF) · This week (AX).
- **City-wise bad debt & active risk** table, then Driver Action Queue.

"Reading the scorecard" notes on sheet:
- Cohort = raw_v2 AB (Deposit Bucket for Dash), 14-day max rule.
- Active = has a car at cutoff. Blank product labels use same-week match from 0dp_raw.
- Collection % = gross receipts Mon→cutoff ÷ (net Monday opening OS + posted rent). Net opening OS deducts prior-week closing credits. Receipts include adjustments and deposit offsets.
- Outreach = negative live OS and zero attempts in the period.
- Recovery not initiated = cases raised by cutoff since latest allocation.
- Exposure = negative AX (active + this week inactive); prior inactive = negative AF.
- Booked rent example (Tue 24 Nov): Monday opening OS + Monday rent posted Tuesday; receipts Mon + Tue.

**Current state: both tabs show "—" and "Source gap • Select a date with verified coverage"** because Recovery Source coverage ends 27-Nov / 02-Dec (see Known issues).

### 0 DP | WTD Raw Formulas
A working version of WTD built straight on raw_v2 (this one **works**, as of 21-Dec). Same 4 sections + **05 CITY RISK**.
Source guide on sheet:
- Cohort: AB = deposit cohort, F = city, G = product.
- Driver status = raw_v2 M at refresh.
- Churn uses BN (Last Jama Date); undated inactive drivers count in this week. No vehicle-return reason in raw, so the two churn splits show "—".
- Collections: Net Monday opening OS (AE, CP, less positive AD credits once) + posted rent FI:FO. Receipts CX:DD ÷ net dues. Latest uses AW; date-specific live OS uses CQ:CW.
- Outreach: calls EG:EM, connects EN:ET, unpaid days FP:FV, pending recovery age = BJ.
- Recovery rows 44–51 count cases from the case ledger (0 DP | Live Recovery Ledger); others use BG (Open), BG = No + AX < 0 (not raised), numeric BJ.
- Bad debt: negative AX (current), negative AF (prior carryover).

Snapshot 21-Dec Pan India: cohort 2,185 · negative OS 1,455 · under recovery 291 · churn this week 210 · collection 19.7% · outstanding ₹50.38 L · active exposure ₹31.34 L · inactive bad debt ₹47.73 L.

---

## 13. 0_performance_dash

Filters B1 City, B2 Product, B3 Join Type. Source 0dp_raw (**stale, refreshed 02-Dec 07:15**). Weeks C7:E7 (16-Nov, 23-Nov, 30-Nov), days G7:M7.
Metrics rows 8–27: 0 DP pilots with car · joins · joined at 0 · New / Rejoin / Resurrection · 0-dep join % · left · OS left · left % · active · active % · OS owed active · collected · collection % · RC raised / closed / recovered / amount · recovery closed %.
Definition (A32): *0 DP pilot = CURRENT deposit 0: deposit balance at the end of a day the pilot had a car is 0. A pilot who LEFT counts as 0 DP only if deposit was 0 the day before exit AND 7 days before exit (deposit moved to OS just before leaving is not 0 DP).*

---

## 14. Other tabs

| Tab | sheetId | What it holds |
|---|---|---|
| lists | 2048322688 | Product, City, SD Bucket, Payment Habit, ELC, Join Type, Stage lists; excluded-row stats I:M |
| Column Guide | 360085132 | Column help — **stale, 2 columns behind from AA onward** |
| 0dp_raw | 1625663113 | Old raw (PILOT / JOIN / 0 DEPOSIT / LEFT / OS / CAR RECOVERY + daily blocks Y:DE) |
| 0 DP \| Recovery Source | 173820003 | Recovery case list A:E; option lists J (drop-off dates), K (daily), M (weekly), O (products); Q:R allocation; S2:S9 coverage dates; U:X daily flags |
| 0 DP \| Allocation Source | 173820004 | Keyed ledgers in row bands (2, 4001, 5001, 5998, 6001, 10001, 17500, 18000, 19025, 22500, 26901 …); Jama class 1 recovery, 2 driver exit, 3 other |
| 0 DP \| Live Recovery Ledger | 173820013 | case id, employee, raised, closed, outcome; verified to 21-Dec (46377.99), first date 46366 |
| 0 DP \| Churn Drivers | 173820006 | Churn driver detail; B3 city, D3 exit period; A2 shows #REF! |
| Single Leasing \| Churn | 173820010 | 12-week churn % by city. Churn = qualifying Jama in the week AND not active at Sunday close; denominator = all driver-weeks (50,787 / 11,129 churns) |
| Single Leasing \| Churn Raw | 173820011 | week, city, DB driver id, employee id, Jama date, active at Sunday |
| City_sheet | 711555719 | Config + status for the Apps Script that pushes data into each city Calling_Masterlist |
| Mithun_Notes | 857706130 | Task list 1–14 (done) + change notes (row 980 = 22-Dec fix) |
| Sheet22 / Sheet23 | 1030444651 / 1630763890 | Scratch |

### City_sheet (Apps Script config)
- Writes columns **BV:CH** (from row 4) in each city's Calling_Masterlist; rank order D2..D8 (Bangalore 2 … Delhi 8).
- Reads raw_v2 current week rows for that city.
- Status col K. Last status seen: Bangalore "FAIL - raw_v2 me "bangalore" ki current week (Week (Mon)) ki koi row nahi"; other cities SKIP; K3:K8 had "SQL: FAILED - relation "analytics.ssot_alloc_dealloc_full" does not exist LINE 45".

---

## 15. Product mapping (bv_pm_map_id)

| bv_pm_map_id | Product |
|---|---|
| 11, 12, 13, 19 | EV |
| 20, 21 | EV D2O |
| 23 | EV Own Now |
| 6, 14 | EIP |
| 7 | D2O |
| 18 | Own Now |
| 1, 22 | Rev Share |
| 3, 8, 9, 10 | Fixed Pay |
| 2, 4, 5 | SINGLE |

---

## 16. Change log

| Date | Change |
|---|---|
| 08-Dec | Deposit for Dash: OS_TO_DEPOSIT top-ups ≤ 1,000 still count as 0 DP |
| 22-Dec | calc!B1 fixed — it was picking the text "Week (Mon)" from the second header row (raw_v2 row 15001), so all Action lists were blank. Now excludes that text → returns 21-Dec |
| 22-Dec | Mum_Action_List L5 header set to "Action To Take" |
| 22-Dec | City_sheet Apps Script (`sync_all_city_masterlists.gs`, `readSource_`): current week picked only from real dates. Before, the text "Week (Mon)" in raw_v2 row 15001 sorted after the dates and was picked as the current week → every city FAIL "koi row nahi" |

---

## 17. Known issues / to fix

1. **0 DP | Week to Date., 0 DP | Weekly, 0_performance_dash are stale.** Recovery Source coverage (S2:S9) stops at 27-Nov / 02-Dec; 0dp_raw last refreshed 02-Dec. Use **0 DP | WTD Raw Formulas** and Leadership v2 instead, or refresh the source tabs.
2. **Column Guide** is 2 columns behind from AA (missing AA/AB Deposit for Dash and FW).
3. **0 DP | Churn Drivers A2 = #REF!**
4. **City_sheet script failing**: Bangalore likely hits the same "Week (Mon)" header row bug; other cities skip after the SQL error. This script writes BV:CH in the city Calling_Masterlist, so it is a likely cause of the Mumbai column shift.
5. **collections_calling_masterlist_collate DAG** 21-Dec run failed with "integer out of range" → Agent / remarks for that day may be missing.
6. Hard-coded Nov dates inside the WTD / Weekly helper formulas.
7. CRM disposition table `collection_call_disposition` is not in reporting PG yet (requested to tech).

---

## 18. How to check / debug

- **Action list blank?** Check calc!B1 shows a date (not blank / text). Check raw_v2!B4 refresh time. Check registry row 4 message.
- **Numbers look old?** Look at raw_v2 B column and registry row 4 col I/J. If SQL FAILED with division by zero → a source table was not loaded yet (guard in section 3.1); wait for the next hourly run.
- **Pilot missing?** Search raw_v2 col C. If not there, the pilot isn't in the population (section 3.3).
- **Why is a pilot in the 0 DP list?** Check AA/AB (Deposit for Dash) and Q (Action). A pilot with deposit can still show when the Deposit filter = All and Q is P0/P1/P2.
