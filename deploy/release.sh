#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")/.."
[[ ${1:-} =~ ^[0-9a-f]{40}$ ]] || { echo "Expected full revision"; exit 2; }
export TAG="$1"
config=/etc/poseintel/production.env
test -r "$config"
stack=(docker compose -p poseintel --env-file "$config" -f compose.yaml -f compose.deploy.yaml)
if [[ ${2:-} == pool || -f /etc/poseintel/enable-pool ]]; then
  stack+=(--profile pool)
elif [[ -n ${2:-} ]]; then
  exit 2
fi
"${stack[@]}" config --quiet
if [[ ${ROLLBACK:-0} != 1 ]]; then
  "${stack[@]}" pull postgres redis
  "${stack[@]}" build
fi
"${stack[@]}" up --no-build --pull never --wait --wait-timeout 240
"${stack[@]}" ps
