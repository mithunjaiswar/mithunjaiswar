# Daily Agent Mapping (context for next session)

When the user says "agent mapping", continue from here.

## Sheets
- Main sheet: "Final Check & Mapping For CRM" https://docs.google.com/spreadsheets/d/1gJBI54C9nazrhKoWeLw8_CFlc6uWerIDMsz0c1-6YdU
- City logic source: https://docs.google.com/spreadsheets/d/1f2AiyXaM37K_7XvjEztUHSnrHA1tz0N-WGncZ0TV7qQ (tab "agent mapping logic")
- SQL registry: 1uKeBnDSiKO1Lyei-vadU66P3nUFfCL_pUemyKq4r7QE, tab collections_queries
  - row 80 = active.sql -> Active_Pilots!A1 (range Q20000), daily 7 + 9 AM
  - row 81 = week.sql -> Week_Allocations!A1 (range L5000), daily 7 + 9 AM

## Tabs (in main sheet)
- Mapping_Logic: 3 rules + one row per city (teams, special rule). Text only; no formula reads it (since 23-Dec).
- Active_Pilots: A:Q SQL data (active pilots till yesterday). R:Y formulas:
  R Team, S Current Agent ID (21th_week col J -> collection_driver_agent_Tabel col F), T Mapped From,
  U Current Agent, V Agent Status, W Allocated This Week, X Final Agent, Y Final Agent ID.
  User wants: show existing mapping as is; only missing get added. No remap of old pilots.
- Week_Allocations: A:L SQL data (allocations Mon..yesterday, one row per pilot). M:V formulas:
  M Team, N Old Agent ID (21th_week; else Tabel unless New Join), O From, P Old Agent,
  Q Status (Same agent / New mapping / New - old agent not in list / not active / other city / EIP/EV mix),
  R Split Group (City|Team, Bangalore adds |SD bucket), S Rank (alloc time order), T New Agent (round robin),
  U Final Agent, V Final Agent ID.
- Agent_Count: removed 23-Dec. Its helper columns now live in 'City_agent - [Manual]' Y:AL (Team, City|Team, Gets new pilots, Last week pilots, Score, Load rank, Pool key, New this week, Total final, EIP/EV/LEASING/DTO/OWN NOW) and the city summary in AN1:BA10.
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

## 23-Dec change
- Mapping_Logic's team table had been removed, so Week_Allocations!M and Active_Pilots!R showed "Check team" and new pilots got "No agent in team".
- Team is now a direct formula: Kolkata = ALL; Mumbai/Pune Leasing, DTO, Own Now = CORE; else the product.
- Week_Allocations P,Q,T,V and Active_Pilots U,V,Y read 'City_agent - [Manual]' (B3:B, S3:S, Y3:Y, Z3:Z, AA3:AA, AE3:AE, A3:A, F3:F).
- Check after the move: totals same as before (485 / 277 / 208, 0 "No agent in team").

## 23-Dec: daily view in City_agent - [Manual]
- Removed AH:BA (product split and city summary). Y:AG kept (Week_Allocations and Active_Pilots read them).
- AH1:AP: this week Mon-Sun. AI2 = TODAY()-WEEKDAY(TODAY(),3) (Monday), next days +1. Rows 3+: COUNTIFS(Week_Allocations!U = agent B, Week_Allocations!A = that day). AP = week total, row 1 = day totals.

## 23-Dec: Hyderabad = allocation username
- week.sql now returns alloc_username (analytics.ssot_alloc_dealloc_full.username) as column M; registry row 81 updated, clear range M5000.
- Week_Allocations: inserted column M; formulas now N Team .. W Final Agent ID.
- R Status: Hyderabad with a username = "Hyd - allocation user"; S Split Group blank for it; V Final Agent = M (username).
- City_agent: 5 columns had been deleted by the user, so refs shifted (id = N, Team = T, City|Team = U, pool = V, pool key = Z). Product split removed; daily view now AC:AK.
- Registry rows 80/81 fail on GSHEET with 403: the runner's service account has no edit access to this sheet. Loaded 21-22 Dec by hand (876 rows).
