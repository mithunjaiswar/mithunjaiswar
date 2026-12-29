# Standing instructions

## Work task tracker (always do this)
- Tracker: https://claude.ai/artifact/WGjjMWrQGmkYtz1DSs9bEB (artifact slug `ed0b82d9-a394-4327-8c38-9792d41282c4`, db collection `tasks`).
- Every WORK task the user gives (sheets, queries, dashboards, DAGs, reports, mails/messages for work, analysis) must be added
  with `mcp__claude-artifacts__db_write` as soon as the task is asked. Do NOT add normal chat, questions, or personal items.
- One document per task: path `tasks/t<YYYYMMDD>-<short-slug>`.
  Fields: title, status (todo=Open | doing=WIP | done=Closed | pipeline=Pipeline), priority (High | Normal | Low), project, due (YYYY-MM-DD or ""),
  note (sheet id / tab / link), date (IST, YYYY-MM-DD), time (IST, HH:MM), by ("Claude"), doneDate (when done).
- Add as `doing` when work starts, `update` to `done` with doneDate when finished (read the doc first for ifVersion).
- Open follow-ups found during work go in as `todo`. The user adds pipeline items from the page.
- Use IST (UTC+5:30) for date and time.
- Task titles must be clear English (no Hindi/Hinglish), saying WHERE (sheet/dashboard/app/tab) and WHAT was done,
  so an old task is understandable later. Example: "One Agent Dashboard, Agent_Summary: added total conversions and ranking".
- Reminders are NOT tasks. Things the user will do themselves later ("remind", "main baad m karunga", e.g. sharing a sheet)
  go in db collection `reminders`: path `reminders/r<YYYYMMDD>-<short-slug>`, fields title, date, time (IST), by.

## Sheet colour coding (always, unless the user asks for something else)
- Use a simple 3-colour gradient scale: low = red, mid = white, high = green.
- No fixed red/yellow/green threshold bands.
