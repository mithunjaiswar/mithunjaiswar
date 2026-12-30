# Standing instructions

## Work task tracker (always do this)
- Tracker: https://claude.ai/artifact/WGjjMWrQGmkYtz1DSs9bEB (artifact slug `ed0b82d9-a394-4327-8c38-9792d41282c4`, db collection `tasks`).
- Every WORK task the user gives (sheets, queries, dashboards, DAGs, reports, mails/messages for work, analysis) must be added
  with `mcp__claude-artifacts__db_write` as soon as the task is asked. Do NOT add normal chat, questions, or personal items.
- One document per task: path `tasks/t<YYYYMMDD>-<short-slug>`.
  Fields: title, status (todo=Open | doing=WIP | done=Closed | pipeline=Pipeline), priority (High | Normal | Low), project, due (YYYY-MM-DD or ""),
  note (sheet id / tab / link), date (IST, YYYY-MM-DD), time (IST, HH:MM), by ("Claude"), doneDate (when done).
- Every task also needs `main` (the main task it belongs to; the page groups sub-tasks under it, day by day).
  Reuse an existing main name: One Agent Dashboard, Agent mapping, Collection CRM & dispositions, Call Details / Recording app,
  FT / F200 calling, Collections calling (Ameyo / Jarvis), Zero & Low Deposit Dashboard, Bad debt & India Collections,
  Collections Monthly View, Collections SSOT, Central Car Recovery Dash, Cost of Recovery / COC,
  Dashboard health (Dash_Update & registry), Goals & KPI, Task tracker, Other analysis. Make a new main only for a genuinely new project.
- Every task also needs `link`: the full URL of the working file (sheet with #gid of the tab, doc, app, Airflow DAG page),
  so the user can open it from the tracker. If none, leave "" and the page falls back to the main task link (db `mains/<slug>`, fields name, link).
  For a new main task, add its `mains` doc with the main file link.
- Add as `doing` when work starts, `update` to `done` with doneDate when finished (read the doc first for ifVersion).
- Open follow-ups found during work go in as `todo`. The user adds pipeline items from the page.
- Use IST (UTC+5:30) for date and time.
- Task titles must be clear English (no Hindi/Hinglish), saying WHERE (sheet/dashboard/app/tab) and WHAT was done,
  so an old task is understandable later. Example: "One Agent Dashboard, Agent_Summary: added total conversions and ranking".
- Reminders are NOT tasks. Things the user will do themselves later ("remind", "main baad m karunga", e.g. sharing a sheet)
  go in db collection `reminders`: path `reminders/r<YYYYMMDD>-<short-slug>`, fields title, date, time (IST), by.
- Discussion topics / questions the user wants to discuss or note go in db collection `discussions`:
  path `discussions/d<YYYYMMDD>-<short-slug>`, fields title, with (person, optional), notes, status (open | done), date, time (IST), by, doneDate.

## Tracker hub: queries and Monday steps (always do this)
- The tracker is the user's single work hub. Besides tasks, keep these db collections up to date in the same artifact:
  - `queries/r<registry row>` (or `queries/q<YYYYMMDD>-<slug>` for queries not in the registry): every query I create or change
    for a dashboard/sheet. Fields: dashboard (sheet name), sheetId, tab, cell, regNo, regRow, run, schedule, owner, query (full SQL),
    note (what changed, in English), session (IST date of this change, YYYY-MM-DD), by "Claude". Update `session` and `note` on every change.
    For big queries use db_write_files with a JSON file under /home/user/mithunjaiswar/.trkdb/ (git-ignored).
  - `monday/s<NN>`: the Monday refresh steps (order, section, sectionTitle, task, where, how, tables, dag, check, ok).
    If the Monday process changes, update the step here too. Weekly ticks live in `mondayRuns/w<YYYYMMDD>` (written by the page).
- Dashboard freshness is read live by the page from Dash_Update (sheet 1VtMSVD2nUsTjxGDiOvfV_r03oMxRKRW4_LOPzFdXmQI); keep that tab correct.

## Sheet colour coding (always, unless the user asks for something else)
- Use a simple 3-colour gradient scale: low = red, mid = white, high = green.
- No fixed red/yellow/green threshold bands.
