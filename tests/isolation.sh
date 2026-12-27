#!/usr/bin/env bash
# Two copies of the same track. The names, services, keys and table names intentionally match.
set -euo pipefail
cd "$(dirname "$0")/.."
sandbox=$(mktemp -d)
export POLY_HOME="$sandbox/home"
left="$sandbox/one/social"
right="$sandbox/two/social"

cleanup() {
  for project in "$left" "$right"; do
    if [[ -f "$project/.poly/id" ]]; then
      ./poly --project "$project" uninstall --yes || return 1
    fi
  done
  rm -rf "$sandbox"
}
trap cleanup EXIT

container() {
  local folder=$1 service=$2
  shift 2
  docker exec "poly-$(cat "$folder/.poly/id")-$service-1" "$@"
}
sql() {
  container "$1" postgres psql -v ON_ERROR_STOP=1 -U polygon -d polygon -Atqc "$2"
}
seed() {
  ./poly start social --dir "$1"
  ./poly cache up --project "$1"
  ./poly queue up --project "$1"
  sql "$1" "CREATE TABLE saved (value text); INSERT INTO saved VALUES ('$2')"
  container "$1" valkey valkey-cli set note "$2"
  container "$1" redpanda rpk topic create "topic-$2"
}
verify_left() {
  [[ $(sql "$left" "SELECT value FROM saved") == one ]]
  [[ $(container "$left" valkey valkey-cli get note) == one ]]
  container "$left" redpanda rpk topic list | grep 'topic-one' >/dev/null
}
seed "$left" one &
a=$!
seed "$right" two &
b=$!
rc=0
wait "$a" || rc=1
wait "$b" || rc=1
(( rc == 0 ))
verify_left
[[ $(sql "$right" "SELECT value FROM saved") == two ]]
[[ $(container "$right" valkey valkey-cli get note) == two ]]
container "$right" redpanda rpk topic list | grep 'topic-two' >/dev/null
./poly cache reset --project "$right"
[[ -z $(container "$right" valkey valkey-cli get note) ]]
./poly queue reset --project "$right"
topics=$(container "$right" redpanda rpk topic list)
[[ "$topics" != *topic-two* ]]
verify_left
./poly stop --project "$right"
verify_left
./poly start --project "$right"
[[ $(sql "$right" "SELECT value FROM saved") == two ]]
./poly stop --wipe --project "$right"
verify_left
echo 'Isolation OK: PostgreSQL, Valkey, Redpanda, stop, resume, wipe'
