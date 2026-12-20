#!/usr/bin/env bash
# Fresh native project + quality gate + an `orders` feature, then the case's own files on top.
set -eu
here="$(cd "$(dirname "$0")" && pwd)"; skills="$(cd "$here/../../.." && pwd)"
python3 -I "$skills/start-android/scripts/scaffold.py" --dest . --mode native --network retrofit \
  --base-package com.acme.shop --app-name "Acme Shop" >/dev/null
git init -q && git add -A && git -c user.name=eval -c user.email=eval@example.com commit -qm "scaffold"
python3 -I "$skills/add-validators/scripts/add_validators.py" --dest . --hooks none --codeowners @acme >/dev/null
python3 -I "$skills/new-feature/scripts/new_feature.py" --project . --name checkout >/dev/null
git add -A && git -c user.name=eval -c user.email=eval@example.com commit -qm "quality gate + checkout feature"
cp -R "$here/files/." .
