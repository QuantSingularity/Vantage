#!/bin/sh
# Fails unless every package declares the same version, optionally a given one.
set -eu
cd "$(dirname "$0")/.."

python_version=$(sed -n 's/^version = "\(.*\)"/\1/p' middleware/python/pyproject.toml)
expected="${1:-$python_version}"
status=0

check() {
  if [ "$2" != "$expected" ]; then
    echo "$1 is $2, expected $expected" >&2
    status=1
  fi
}

check pyproject.toml "$python_version"
check vantage_py.__version__ "$(sed -n 's/^__version__ = "\(.*\)"/\1/p' middleware/python/src/vantage_py/__init__.py)"
check package.json "$(sed -n 's/^  "version": "\(.*\)",/\1/p' middleware/node/package.json)"
check Chart.yaml-appVersion "$(sed -n 's/^appVersion: "\(.*\)"/\1/p' helm/Chart.yaml)"

[ "$status" -eq 0 ] && echo "All versions are $expected"
exit "$status"
