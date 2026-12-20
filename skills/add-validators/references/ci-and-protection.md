# CI, CD, hooks and protection

## Common factory contract (applies to every Tezca stack)

- **CI Linux**: `runs-on` is chosen at install time with `add_validators.py --runner-labels`: GitHub-hosted
  `ubuntu-latest` by default, or the labels of your own self-hosted runner (e.g.
  `self-hosted,linux,x64,<label>`). Keep runner names, hosts and capacity in private docs, not in this
  plugin. Weekly audits are staggered (each repo gets its own 10-minute slot between 02:00 and 04:50 CDMX
  on Sunday, cron in UTC) so a shared runner takes one at a time. **CD**: GitHub-hosted Ubuntu.
- **SonarQube Community** (self-hosted): private project, stable key per repo, per-project analysis token
  in `SONAR_TOKEN`, server URL in the `SONAR_HOST_URL` repository variable (never in templates). HTTPS with
  TLS validation. Tokens never in templates, hooks or logs (`qt.py` redacts token-looking values).
- **No Sonar PR analysis** on Community: `main` after merge + weekly. The PR gate is linters +
  architecture + diff coverage + mutation, and is **not** equivalent to a Sonar PR analysis — say so. Enable
  PR analysis only after validating a branch plugin compatible with the exact Sonar version (never install
  it automatically).
- **Gates** (thresholds.json, Mobile): new-code coverage 70 %, duplication ≤ 3 %, 0 new issues, hotspots
  reviewed; mutation 60 % measured first, enforced only after approval.
- **Out of scope**: integration tests, Testcontainers, instrumented tests, E2E, CodeQL, secret scanning,
  push protection, Gitleaks, Docker socket, test databases, nightly runs.

## `.github/workflows/ci.yml`

- Triggers: `pull_request` (opened, synchronize, reopened, labeled/unlabeled for the policy label), `push`
  to main and dev (validates the integrated commit, which is what CD ships), `workflow_dispatch`.
- `permissions: contents: read`; `persist-credentials: false`; `fetch-depth: 0` for the diff; timeouts;
  concurrency per PR cancels obsolete runs. Never `pull_request_target`.
- `quality / gate` runs `./quality ci` on the configured runner and uploads `quality-reports/`, Roborazzi
  diffs, MutKt and Lint HTML even when it fails.
- `quality / required` (GitHub-hosted, seconds) fails unless the gate succeeded — skipped or cancelled
  counts as failure. Make it the **only** required check.
- `quality / sonar (main)` after a push to main: `./quality sonar` with the token, waits for the real gate.
- Actions are referenced by tag in the template; `qt.py pin-actions` pins them to commit SHAs (needs
  network) and `./quality dependencies` fails while any `uses:` isn't pinned.
- Policy (POL1-3) is enforced on pull requests (the `quality-policy-approved` label approves it); pushes
  to main/dev skip it, because the approval already happened on the PR and the ruleset blocks direct pushes.
- A self-hosted runner is persistent and not a sandbox: only private repos and trusted workflows, runner
  group restricted to the authorised repos, limited network, and its registration token is never a job
  secret.

## `weekly.yml`

Sunday early morning on main: `./quality weekly` (every test, global coverage as information, every mutant
with no incremental reuse, every snapshot, dependencies) then Sonar; reports uploaded for 30 days. It
reports regressions in the run summary and opens no issues (no duplicate tickets; Orca integration comes
later). No auto-merge, ever.

## CD (`dev.yml`, `release.yml` from start-android)

- `dev.yml` runs on `workflow_run` of **Quality** for branch `dev`, only when it concluded `success` for a
  push, and checks out `workflow_run.head_sha`: the exact commit that passed is what ships.
- `release.yml` (published release) first verifies that the tagged SHA is on main and that its own
  `quality / required` check run succeeded (not just the PR before it), then builds, signs, smoke-checks
  the artifact and uploads. Tests aren't repeated. The `production` environment can require approval.
- For an existing project: remove test steps duplicated by Quality, add the same SHA verification, keep its
  distribution steps. Private deploys use an already-authorised access path; never open ports for CD.

## Hooks: local first, CI enforced

| Agent | File | Events | Notes |
|---|---|---|---|
| Claude Code | `.claude/settings.json` (merged) | SessionStart (rules as context), PreToolUse Edit/Write/MultiEdit (refuses protected files, exit 2), Stop (gate) | `$CLAUDE_PROJECT_DIR`; Stop JSON `{"decision":"block","reason":…}`; `stop_hook_active` guard |
| Codex | `.codex/hooks.json` (merged) | SessionStart, Stop | same Stop contract; the user trusts the hooks once with `/hooks` |
| Others | AGENTS.md / skills + Git hooks | — | no parity promised |
| Git | `install-git-hooks.sh` (opt-in) | pre-commit `quick --changed`, pre-push `check` | honours `core.hooksPath`, keeps existing hooks as `<hook>.local`, never pushes, `--uninstall` |

The Stop hook (`quality-tools/hooks/agent_hook.py stop`):
- does nothing when no source/test/UI/build/policy file changed (questions, docs);
- skips when the hash of (HEAD, diff, untracked relevant files, quality config) already passed — local
  cache only; CI never trusts it;
- one run per worktree (lock in the worktree's git dir), timeout from thresholds.json;
- on failure blocks with the failing findings; after `maxAutoFixRounds` (2) it lets the agent stop and
  tells it to report the failure instead of claiming success.

## Protection (what makes it binding)

1. Ruleset on `main` (and `dev`): pull request required, status check `quality / required`, code-owner
   review required, dismiss stale approvals, **no bypass** for agent/bot accounts.
2. Tag ruleset for `v*`: only maintainers create/update/delete.
3. CODEOWNERS covers the protected paths (wrapper, quality-tools, config, workflows, baselines, goldens,
   hook settings). CODEOWNERS alone doesn't block; the ruleset does.
4. `./quality ci` adds a check that doesn't depend on settings: POL1 (protected file changed), POL2
   (threshold lowered / rule no longer enforced), POL3 (new `@Suppress`, lint ignore, ktlint/detekt
   disable) fail until a person adds the `quality-policy-approved` label after reviewing. An agent with
   write access could add a label too: that's why the code-owner review is the real control.
5. Separate tokens: Sonar analysis token (CI only), agent tokens (no admin, no bypass), release secrets in
   the `production` environment.

If the organisation's GitHub plan doesn't offer rulesets/required reviews on private repositories, say so:
merges stay manual and the gate is advisory, not guaranteed.

## Runner setup checklist (admin)

JDK 17+ (setup-java installs into the tool cache), Android SDK in user space with `ANDROID_HOME`
(cmdline-tools, the project's compileSdk platform, build-tools; licences accepted by the admin), Python 3,
git. No Docker socket, no sudo for jobs. Measure memory on the first `./quality ci` and `./quality weekly`
before raising Gradle workers or MutKt threads (the defaults suit a small runner, one job at a time).

## Acceptance (to tick off on the first real runs)

- New project from start-android: gate installed, `check` green; second `add_validators.py` run changes nothing.
- Existing project: code and config preserved, baseline measured, second run changes nothing.
- Negative PR: ViewModel injecting a repository (S1), hardcoded dispatcher (V4), weak test (mutation
  survivor / diff coverage), altered snapshot (SNAP) → CI rejects with rule IDs and uploads the diff image.
- Policy: lowering a threshold or adding `@Suppress` fails until labelled; skipping hooks with
  `--no-verify` still fails in CI.
- Release for a SHA that never passed `quality / required` is rejected.
- Runner: HTTPS to Sonar works, artifacts upload, Sonar gate result is read back (not just uploaded).
