# CRM collection queries: remove Bhayander (E) and Tilak Nagar pilots

Date: 23-Dec-2026

Goal: pilots whose current car is in a team at Bhayander (E) (loc 93, Talentium) or Tilak Nagar (loc 108, Everest Allied Wheels TBS / EBS) must not come in any CRM collection calling list (Jarvis `collection_category.query`).

Change in each query (`new_<category_id>.sql`):
1. New CTE `locx` at the top: drivers with an open car allocation whose car is in an open `fleet_car_team` row of a `fleet_team` with `loc_id IN (93, 108)`.
2. One line in the final WHERE: `driver_id NOT IN (SELECT driver_id FROM locx)`.

`orig_<id>.sql` = query as it was in Jarvis on 23-Dec-2026.

Test (Jarvis prod, read only, old vs new back to back, 23-Dec evening):

| ID | Category | Old | New | Removed |
|---|---|---|---|---|
| 3 | ELC | 2601 | 2601 | 0 |
| 6 | ND | 0 | 0 | 0 |
| 9 | TPV | 2722 | 2722 | 0 |
| 10 | Critical_Risk | 1937 | 1931 | 6 |
| 11 | Non_Critical_Risk | 6421 | 6401 | 19 (+1 car returned during test) |
| 12 | Upsell_From_DTO | 1990 | 1990 | 0 |
| 13 | Upsell_From_Leasing | 3482 | 3462 | 20 |
| 14 | Urgent_Service | 1990 | 1990 | 0 |
| 15 | Referral | 11074 | 11043 | 31 |
| 16 | GPS Inactive | 707 | 703 | 4 |

0 pilots of these 2 locations are left in any new query output. The order of the rest is unchanged.

Sheet with the queries ready to paste: https://docs.google.com/spreadsheets/d/12gu3A62drGmPRcdc0qx02HAb1CfqbFOibLmaQ0h4_K4

To add another location later, add its id in `ft.loc_id IN (93, 108)` in every query.
