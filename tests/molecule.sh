#!/usr/bin/env bash
set -euo pipefail

usage() {
  echo "usage: $0 [<role> [<scenario>] | <extensions scenario>]" >&2
  echo "  no arguments: every role scenario, then every extensions/molecule scenario" >&2
  exit 2
}

root=$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)
[ $# -le 2 ] || usage
case "${1:-}" in -h|--help) usage ;; esac

run() {
  local dir=$1 scenario=${2:-}
  [ -d "$dir/molecule${scenario:+/$scenario}" ] || {
    echo "error: no molecule scenario at $dir/molecule${scenario:+/$scenario}" >&2
    exit 1
  }
  if [ -n "$scenario" ]; then
    (cd "$dir" && molecule test -s "$scenario")
  else
    (cd "$dir" && molecule test --all)
  fi
}

T=$(mktemp -d)
trap 'rm -rf "$T"' EXIT
mkdir -p "$T/ansible_collections/piricloud"
ln -s "$root" "$T/ansible_collections/piricloud/toolbox"
export ANSIBLE_COLLECTIONS_PATH=$T

if [ $# -eq 0 ]; then
  for role in "$root"/roles/*/; do
    run "${role%/}"
  done
  run "$root/extensions"
elif [ -d "$root/roles/$1" ]; then
  run "$root/roles/$1" "${2:-}"
elif [ $# -eq 1 ] && [ -d "$root/extensions/molecule/$1" ]; then
  run "$root/extensions" "$1"
else
  echo "error: '$1' is neither a role in roles/ nor a scenario in extensions/molecule/" >&2
  usage
fi
