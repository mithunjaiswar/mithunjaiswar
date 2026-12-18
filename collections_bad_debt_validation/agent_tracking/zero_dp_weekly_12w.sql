-- ZeroDP_Weekly for [India Collections] Agent Tracking - SSOT (tab ZeroDP_Weekly, A1). Reporting DB (postgres).
-- 0 DP pilot of a week = the MAX deposit balance over the 14 days ending on the week's Sunday (today for the
-- current week) is 0 or less, i.e. the pilot had no deposit on any of those 14 days.
-- Deposit balance = running sum of mv_deposits_raw (excl. OWNNOW_TO_OWNNOW / SD_TO_OWNNOW), same as the deposit queries.
-- Pilots = collections pilots of the week (analytics.collections_bad_debt_mv, for_collections = 1), last 12 weeks.
-- Only 0 DP pilot-weeks are output. key = week serial (Sheets date number) || partner, for COUNTIFS / XLOOKUP.
with p as (
  select date_trunc('week', current_date)::date - 77 as w0,
         date_trunc('week', current_date)::date - 77 - 7 as d0      -- first day of the first 14-day window
),
pw as materialized (
  select distinct m.hissab_week as wk, m.partner_etm as etm, m.city
  from analytics.collections_bad_debt_mv m
  where m.for_collections = 1 and m.hissab_week >= (select w0 from p)
),
pil as materialized (select distinct etm from pw),
dep as materialized (
  select d.employee_id as etm, d.date::date as d, sum(d.amount) as amt
  from mv_deposits_raw d
  join pil on pil.etm = d.employee_id
  where d.deposit_type not in ('OWNNOW_TO_OWNNOW', 'SD_TO_OWNNOW')
  group by 1, 2
),
base as materialized (   -- balance at the end of the day before d0
  select etm, sum(amt) as bal0 from dep where d < (select d0 from p) group by 1
),
runbal as materialized (   -- balance after each deposit day inside the range
  select dp.etm, coalesce(b.bal0, 0) + sum(dp.amt) over (partition by dp.etm order by dp.d) as bal
  from dep dp left join base b on b.etm = dp.etm
  where dp.d >= (select d0 from p)
),
cand as materialized (     -- perf: only pilots whose balance is 0 or less at some point can be 0 DP
  select pil.etm
  from pil
  left join base b on b.etm = pil.etm
  left join (select etm, min(bal) as mb from runbal group by 1) r on r.etm = pil.etm
  where least(coalesce(b.bal0, 0), coalesce(r.mb, coalesce(b.bal0, 0))) <= 0
),
days as materialized (
  select c.etm, g.d::date as d,
         coalesce(b.bal0, 0) + coalesce(sum(dp.amt) over (partition by c.etm order by g.d rows unbounded preceding), 0) as bal
  from cand c
  cross join generate_series((select d0 from p), current_date, interval '1 day') g(d)
  left join base b on b.etm = c.etm
  left join dep dp on dp.etm = c.etm and dp.d = g.d::date
),
r14 as materialized (   -- rolling 14-day max balance ending each day
  select etm, d, max(bal) over (partition by etm order by d rows between 13 preceding and current row) as max14
  from days
),
w as (
  select pw.wk, pw.etm, pw.city, r.max14 as max_dep_14d
  from pw
  join r14 r on r.etm = pw.etm and r.d = least(pw.wk + 6, current_date)
)
select w.wk                                         as week,
       w.etm                                        as partner_et_id,
       w.city,
       round(w.max_dep_14d)                         as max_deposit_14d,
       (w.wk - date '1899-12-30')::text || w.etm    as key
from w
where w.max_dep_14d <= 0
order by w.wk, w.city, w.etm;
