-- APR_Data for [India Collections] Agent Tracking - SSOT (tab APR_Data, A1). Reporting DB (postgres).
-- Agent x day, last 12 weeks (this week + 11 earlier). Same columns as Airflow collections_calling_data -> Agent_Agg.
--   calls        : public.collections_calling_data_raw (collections campaigns only), partners counted by lead_id
--   login / break: analytics.agent_performance_campaign (agent-day level, hours -> seconds)
--                  login matches Agent_Agg exactly; break is the agent's break across all campaigns
with c as (
  select k.date, k.agent_id, k.city,
         count(distinct k.lead_id)                                    as unique_partner_count,
         sum(k.attempt_count)                                         as attempts,
         sum(k.connect_count)                                         as connects,
         sum(k.total_call_duration)                                   as duration,
         count(distinct k.lead_id) filter (where k.attempt_count > 0) as partners_with_attempt,
         count(distinct k.lead_id) filter (where k.connect_count > 0) as partners_with_connect
  from public.collections_calling_data_raw k
  where k.date >= date_trunc('week', current_date)::date - 77
    and coalesce(k.agent_id, '') <> ''
  group by 1, 2, 3
),
s as (
  select a.date, a.agent_id,
         max(a.total_login_hours) * 3600     as total_login_duration,
         max(a.total_breaktime_hours) * 3600 as total_break_duration
  from analytics.agent_performance_campaign a
  where a.date >= date_trunc('week', current_date)::date - 77
  group by 1, 2
)
select c.date                                                              as "ETP",
       c.agent_id,
       c.city,
       c.unique_partner_count,
       c.attempts,
       c.connects,
       c.duration,
       c.partners_with_attempt,
       c.partners_with_connect,
       round(c.attempts::numeric / nullif(c.unique_partner_count, 0), 2)  as attempt_per_partner,
       round(c.connects::numeric / nullif(c.unique_partner_count, 0), 2)  as connect_per_partner,
       round(coalesce(s.total_login_duration, 0)::numeric)                 as total_login_duration,
       round(coalesce(s.total_break_duration, 0)::numeric)                 as total_break_duration,
       to_char(now() at time zone 'Asia/Kolkata', 'YYYY-MM-DD HH24:MI:SS') as last_updated
from c
left join s on s.date = c.date and s.agent_id = c.agent_id
order by c.date, c.city, c.agent_id;
