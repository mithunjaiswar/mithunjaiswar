# Daily Agent Mapping (context for next session)

When the user says "agent mapping", continue from here.

## Sheets
- Main sheet: "Final Check & Mapping For CRM" https://docs.google.com/spreadsheets/d/1gJBI54C9nazrhKoWeLw8_CFlc6uWerIDMsz0c1-6YdU
- City logic source: https://docs.google.com/spreadsheets/d/1f2AiyXaM37K_7XvjEztUHSnrHA1tz0N-WGncZ0TV7qQ (tab "agent mapping logic")
- SQL registry: 1uKeBnDSiKO1Lyei-vadU66P3nUFfCL_pUemyKq4r7QE, tab collections_queries
  - row 80 = active.sql -> Active_Pilots!A1 (range Q20000), daily 7 + 9 AM
  - row 81 = week.sql -> Week_Allocations!A1 (range L5000), daily 7 + 9 AM

## Tabs (in main sheet)
- Mapping_Logic: steps, city rules, status meanings, daily process. TEAM TABLE in H1:K36 (Key City|Product -> Team).
- Active_Pilots: A:Q SQL data (active pilots till yesterday). R:Y formulas:
  R Team, S Current Agent ID (21th_week col J -> collection_driver_agent_Tabel col F), T Mapped From,
  U Current Agent, V Agent Status, W Allocated This Week, X Final Agent, Y Final Agent ID.
  User wants: show existing mapping as is; only missing get added. No remap of old pilots.
- Week_Allocations: A:L SQL data (allocations Mon..yesterday, one row per pilot). M:V formulas:
  M Team, N Old Agent ID (21th_week; else Tabel unless New Join), O From, P Old Agent,
  Q Status (Same agent / New mapping / New - old agent not in list / not active / other city / EIP/EV mix),
  R Split Group (City|Team, Bangalore adds |SD bucket), S Rank (alloc time order), T New Agent (round robin),
  U Final Agent, V Final Agent ID.
- Agent_Count: A:H agent list from 'City_agent - [Manual]' (A,B,C,F,S), Team, Pool flag.
  I = last week pilots (COUNTIF 21th_week J), J load rank, K pool key, L new this week, M total final,
  N:R per product, S score. City summary U1:AH10.

## Rules
- Product group: EV (vertical or fuel) > EIP (Drive To Earn - EIP) > DTO > OWN NOW > LEASING.
- EIP and EV never mix with DTO / OWN NOW / LEASING.
- Team: Kolkata = ALL; Mumbai/Pune LEASING+DTO+OWN NOW = CORE; else product.
- Agent pool = has id and status not Inactive / On Resignation (blank = active).
- Every Monday: new week tab replaces '21th_week' in formulas (user must create it).

## Numbers on 2026-12-22 (as of 2026-12-21)
- Active 11,547, all mapped, 0 missing; 232 with inactive / not-in-list agent (flagged only).
- Week allocations 485: same agent 277, new mapping 208. Verified against Python.
- Chennai EIP has no active agent (Suriya On Resignation).
