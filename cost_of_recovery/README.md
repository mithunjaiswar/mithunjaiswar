# Cost of Recovery v2 (context for next session)

Sheet: "Copy of Cost Of Collection (COC) - WIP" https://docs.google.com/spreadsheets/d/19wsFNTRgLp1CVRapAY1PaAQCFAHzumpa2ZakRmWp_7E

## New tabs
- Recovery_Raw: A:K from recovery_raw.sql (registry collections_queries row 82, daily 8 AM, range K100000).
  L Key City|Agent, M Vendor, N Type (Vendor/In-house), O Agency cost predicted (completed only), P start month text, Q close month text.
- Vendor_Rates: City, agent name exactly as in data, vendor, rate, GST 18%, rate with GST. New vendors in rows 18-30.
- Cost_of_Recovery [v2]: B1 city, B2 team (Spend_Cost channel). B:G = last 6 months, H = running month till yesterday,
  I = running month full estimate (x days in month / days done). Rows 7-19 recovery, 22-34 cost, 37-40 per car, 42 estimate flag.
  Estimate rule: cost 0 -> last month (incentive: avg last 3), running month prorated. Agency used = invoice if >0 else predicted.

## User decisions
- GST added, no extra charges, only Completed is paid, vendor name comes in agent assign, other agents in-house,
  Kolkata/Chennai sanjay rate 0 for now, show predicted vs invoice side by side.

## Open items
- Pune (Track Back, S Prime), Chennai (VINKOS, ZYROS, CRD), Kolkata vendor agent names not found in data.
- Invoice >> predicted (S Prime cars not tagged; Ashish ~8.9k/car vs 4k rate). Oct invoice partial -> vendor-wise compare suggested.
- Sheets 19wsF... and 1gJBI... need Editor share with services.account@everestfleet.com for automation (user will do it).
