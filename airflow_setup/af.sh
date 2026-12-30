#!/bin/bash
# Airflow helper: login, list DAGs, trigger a DAG, check its runs.
# Needs AF_USER and AF_PASS set in the environment (your own Airflow login).
# Usage:
#   bash af.sh login                 -> saves a token in ~/.af_token
#   bash af.sh list [pattern]        -> lists DAGs (optional name filter)
#   bash af.sh trigger <dag_id>      -> starts a new run
#   bash af.sh runs <dag_id>         -> shows the last 5 runs and their state
set -e
AF=https://af.everestfleet.com
TOK=~/.af_token
CA=${AF_CA:-/root/.ccr/ca-bundle.crt}; [ -f "$CA" ] && C="--cacert $CA" || C=""

login() {
  [ -z "$AF_USER" ] || [ -z "$AF_PASS" ] && { echo "Set AF_USER and AF_PASS first"; exit 1; }
  python3 -c 'import json,os;print(json.dumps({"username":os.environ["AF_USER"],"password":os.environ["AF_PASS"]}))' \
  | curl -s $C --max-time 30 -X POST "$AF/auth/token" -H 'Content-Type: application/json' -d @- \
  | python3 -c 'import json,sys,os;t=json.load(sys.stdin).get("access_token");p=os.path.expanduser("~/.af_token");open(p,"w").write(t);os.chmod(p,0o600);print("login ok")'
}
api() { [ -f $TOK ] || login >/dev/null; curl -s $C -H "Authorization: Bearer $(cat $TOK)" -H 'Content-Type: application/json' "$@"; }

case "$1" in
  login) login ;;
  list) api "$AF/api/v2/dags?limit=200${2:+&dag_id_pattern=$2}" | python3 -c '
import json,sys
for x in json.load(sys.stdin).get("dags",[]): print(x["dag_id"], "| paused" if x.get("is_paused") else "| active")' ;;
  trigger) [ -z "$2" ] && { echo "Give dag_id"; exit 1; }
    api -X POST "$AF/api/v2/dags/$2/dagRuns" -d "{\"logical_date\": null}" | python3 -c '
import json,sys;d=json.load(sys.stdin);print(d.get("dag_run_id"), d.get("state")) if "dag_run_id" in d else print(d)' ;;
  runs) [ -z "$2" ] && { echo "Give dag_id"; exit 1; }
    api "$AF/api/v2/dags/$2/dagRuns?limit=5&order_by=-start_date" | python3 -c '
import json,sys
for r in json.load(sys.stdin).get("dag_runs",[]): print(r["dag_run_id"], r["state"], r.get("start_date"), r.get("end_date"))' ;;
  *) sed -n 2,9p "$0" ;;
esac
