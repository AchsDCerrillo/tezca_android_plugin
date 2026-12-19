#!/usr/bin/env bash
# Opt-in: installs the tezca-quality pre-commit and pre-push hooks for this clone (and its worktrees).
# - Honours core.hooksPath (never changes it) through `git rev-parse --git-path hooks`.
# - An existing hook that isn't ours is kept as <hook>.local and still runs first.
# - Re-running is a no-op; --uninstall restores the previous hooks.
set -euo pipefail
root="$(git rev-parse --show-toplevel)"
hooks="$(git rev-parse --git-path hooks)"
case "$hooks" in /*) ;; *) hooks="$root/$hooks" ;; esac
mkdir -p "$hooks"
src="$root/quality-tools/hooks/git-hook"
for h in pre-commit pre-push; do
  dest="$hooks/$h"
  if [ "${1:-}" = "--uninstall" ]; then
    if grep -q 'tezca-quality git hook' "$dest" 2>/dev/null; then rm -f "$dest"; [ -f "$dest.local" ] && mv "$dest.local" "$dest"; echo "removed $h"; fi
    continue
  fi
  if cmp -s "$src" "$dest"; then echo "already $h"; continue; fi
  if [ -f "$dest" ] && ! grep -q 'tezca-quality git hook' "$dest"; then
    [ -e "$dest.local" ] && { echo "! $dest.local already exists; leaving $h alone" >&2; continue; }
    mv "$dest" "$dest.local"; echo "kept your existing $h as $h.local (it runs first)"
  fi
  cp "$src" "$dest"; chmod +x "$dest"; echo "installed $h"
done
