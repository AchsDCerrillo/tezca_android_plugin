#!/usr/bin/env bash
# Renders a fresh native start-android project (as start-android would) into the working directory.
set -eu
skills="$(cd "$(dirname "$0")/../../.." && pwd)"
python3 -I "$skills/start-android/scripts/scaffold.py" --dest . --mode native --network retrofit \
  --base-package com.acme.shop --app-name "Acme Shop" --ci >/dev/null
git init -q
