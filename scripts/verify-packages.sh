#!/bin/sh
# Builds both packages, installs them into empty projects and uses them.
set -eu
root=$(cd "$(dirname "$0")/.." && pwd)
work=$(mktemp -d)
trap 'rm -rf "$work"' EXIT

cp -R "$root/middleware/python" "$work/python-src"
rm -rf "$work/python-src/.venv" "$work/python-src/build" "$work"/python-src/src/*.egg-info
python3 -m venv "$work/build"
"$work/build/bin/pip" install -q build twine
"$work/build/bin/python" -m build --outdir "$work/dist" "$work/python-src" >/dev/null
"$work/build/bin/twine" check --strict "$work"/dist/*

python3 -m venv "$work/app"
wheel=$(ls "$work"/dist/*.whl)
"$work/app/bin/pip" install -q "vantage-py[all] @ file://$wheel"
(cd "$work" && "$work/app/bin/python" -c '
from fastapi import FastAPI
from vantage_py import Vantage
Vantage("package-check").instrument(FastAPI())
') >/dev/null
echo "Python wheel installs and instruments an app"

(cd "$root/middleware/node" && npm pack --silent --pack-destination "$work") >/dev/null
mkdir "$work/consumer"
cd "$work/consumer"
npm init -y >/dev/null
npm install --silent "$work"/vantage-node-*.tgz express >/dev/null
VANTAGE_SERVICE_NAME=package-check node -r vantage-node/register -e '
const { Vantage } = require("vantage-node");
const express = require("express");
Vantage.fromEnv().instrument(express());
process.exit(0);
' >/dev/null
echo "Node tarball installs and instruments an app"
