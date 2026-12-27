#!/usr/bin/env bash
# The polygon with real containers: every engine starts, and every incident is still broken; the monitoring sees the DB.
#
#     tests/smoke.sh uses disposable project directories and namespaces.
# An incident as it is given must fail its checks, but not the first step ("nothing is broken": the tests can run at all).
# tests/release.py also exercises a working and a subtly broken repair of incident 04.
set -euo pipefail
cd "$(dirname "$0")/.."

sandbox=$(mktemp -d)
export POLY_HOME="$sandbox/home"
output="$sandbox/output"
cleanup() {
  local code=$?
  if (( code != 0 )); then
    tail -n 80 "$POLY_HOME"/projects/*/log/poly.log || true
  fi
  for project in "$sandbox"/work/*; do
    if [[ -f "$project/.poly/id" ]]; then
      ./poly --project "$project" uninstall --yes || return 1
    fi
  done
  rm -rf "$sandbox"
}
trap cleanup EXIT

fail() { echo "smoke: $*" >&2; exit 1; }

social="$sandbox/work/social"
for engine in mongo mysql postgres; do
  echo "=== $engine"
  ./poly start social/01 "$engine" --dir "$social"
  ./poly --project "$social" db status | grep "engine: $engine (healthy)" >/dev/null || fail "$engine is not healthy"
done

for folder in tracks/incidents/[0-9]*/; do
  lab=incidents/$(basename "$folder")
  echo "=== $lab"
  project="$sandbox/work/${lab#*/}"
  ./poly start "$lab" --dir "$project"
  ./poly --project "$project" app reset
  code=0
  ./poly --project "$project" check "$lab" >"$output" 2>&1 || code=$?
  cat "$output"
  [ "$code" = 1 ] || fail "$lab: the broken service has passed (exit $code)"
  grep -q "✓ 1 " "$output" || fail "$lab: the first step has to pass on the given service"
  grep -q "← you are here" "$output" || fail "$lab: no step is red, something else went wrong"
  # A stopped service or a broken test tool must not count as reproducing the incident.
  record="$POLY_HOME/projects/$(cat "$project/.poly/id")/state"
  reason=$(awk -F= -v key="reason-$lab" '$1 == key {print $2}' "$record")
  step=$(awk -F= -v key="attempt-$lab" '$1 == key {print $2}' "$record")
  case "$lab" in
    incidents/01-*) expected="slow assertion" ;;
    incidents/02-*) expected="crowd assertion" ;;
    incidents/03-*) expected="ordinary read_budget" ;;
    incidents/04-*) expected="rollout load" ;;
    *) expected="" ;;
  esac
  if [[ -n "$expected" ]]; then
    if [[ "$step" != 1/* || "$reason" != "${expected#* }" ]] || ! grep -q "✗ 2 ${expected%% *} " "$output"; then
      fail "$lab: expected $expected at step 2, got $step $reason"
    fi
  else
    [[ "$reason" =~ ^(assertion|read_budget|load)$ ]] || fail "$lab: unexpected failure $reason"
  fi
  case "$lab" in
    incidents/01-*) grep -Eq '(Timed request|Slowest of [0-9]+ timed requests) .*target < 1,000' "$output" || fail "$lab: missing HTTP deadline" ;;
    incidents/02-*) if grep -q '  target ' "$output"; then fail "$lab: unexpected performance score"; fi ;;
    incidents/03-*) grep -q 'Database reads .*pages/request' "$output" || fail "$lab: missing read budget" ;;
    incidents/04-*) grep -q 'Release p99 .*target < 1,000' "$output" || fail "$lab: missing k6 summary" ;;
  esac
  ./poly --project "$project" app down
  ./poly --project "$social" db status | grep 'engine: postgres (healthy)' >/dev/null || fail "social was stopped"
  [[ -z $(git -C "$project" ls-files) ]] || fail "$lab: files were staged or committed"
  if [[ "$lab" == incidents/04-* ]]; then
    monitor_project="$project"
  else
    ./poly --project "$project" stop
  fi
done
echo "=== monitoring"
project="$monitor_project"
./poly --project "$project" monitor up --telemetry
port() {
  python3 -c 'import sys,json; print(json.load(open(sys.argv[1]))["ports"][sys.argv[2]])' \
    "$POLY_HOME/projects/$(cat "$project/.poly/id")/project.json" "$1"
}
# the DB of incident 04 is watched; what a service sends arrives
curl -sf -X POST "http://localhost:$(port POLY_OTLP_PORT)/v1/traces" -H "Content-Type: application/json" -d "{\"resourceSpans\": [{\"resource\": {\"attributes\": [
  {\"key\": \"service.name\", \"value\": {\"stringValue\": \"smoke\"}}]}, \"scopeSpans\": [{\"spans\": [{\"name\": \"GET /smoke\", \"kind\": 2,
  \"traceId\": \"5b8efff798038103d269b633813fc60c\", \"spanId\": \"eee19b7ec3c1b174\",
  \"startTimeUnixNano\": \"$(date +%s)000000000\", \"endTimeUnixNano\": \"$(date +%s)100000000\"}]}]}]}" >/dev/null || fail "the collector takes no traces"
for query in 'pg_stat_user_tables_n_live_tup{datname="incident_04"}' 'pg_stat_statements_query_id' 'node_memory_MemAvailable_bytes' \
             'traces_span_metrics_calls_total{service_name="smoke"}'; do
  for _ in $(seq 30); do
    curl -sfG "http://localhost:$(port POLY_PROMETHEUS_PORT)/api/v1/query" --data-urlencode "query=$query" >"$output"
    grep -q '"value"' "$output" && break
    sleep 2
  done
  grep -q '"value"' "$output" || fail "Prometheus has no $query"
done
curl -sf "http://localhost:$(port POLY_JAEGER_PORT)/api/v3/services" | grep smoke >/dev/null || fail "Jaeger has no trace"
curl -sf "http://localhost:$(port POLY_GRAFANA_PORT)/api/dashboards/uid/postgres" >/dev/null || fail "Grafana has no dashboard"
echo "=== smoke: all as expected"
