# Quality gate

This project uses the Tezca quality gate (installed by the `add-validators` skill of
tezca-android-development). The same command runs for people, coding agents, Git hooks and CI:

```bash
./quality quick --changed     # seconds: detekt (Tezca rules + ktlint) and the module graph, no Android SDK
./quality architecture        # Konsist architecture rules + the validators' own self-tests
./quality check               # before a PR: quick, architecture, tests, lint, diff coverage, mutation, snapshots, dependencies
./quality quick --fix         # explicit fix mode: ktlint auto-corrections only (never in CI)
./quality snapshots --record  # explicit: new goldens, reviewed by a person before committing
```

Reports land in `quality-reports/` (ignored by Git): `<step>/result.json` with a common schema
(status PASS / FAIL / NOT_APPLICABLE / UNAVAILABLE, rule ID, path, line, evidence), plus
`summary.md`. UNAVAILABLE on a mandatory step fails the gate: a tool that didn't run is never a pass.
Each step deletes its old reports before Gradle runs, and a Gradle failure that no finding explains (a
module that didn't compile) makes the step UNAVAILABLE, so a broken build can't look green.

## Rules

`config/quality/rules.json` is the catalog. IDs D/U/V/B/Q come from the android-architecture quality
checklist, S are structure rules (ViewModels inject use cases only, feature modules are internal, layers
point inward, no feature → feature or core → feature dependencies, no cycles, kmp-sdk keeps no app-side
data layer). `enforce: false` rules are reported only: they need human review or are being measured
first. Automated through:

| Tool | What | Where |
|---|---|---|
| Detekt 1.23 (CLI) + Tezca rules | V2, V4, D2, D5, Q4, Q5, D10, complexity/naming/style | `config/detekt/detekt.yml`, `quality-tools/detekt-rules` |
| ktlint (detekt-formatting) | formatting (FMT) | same run; `--fix` applies corrections |
| Konsist | S1–S4, V1, V5, V8, D4, D8, D9, U1, U3, Q1, Q7, Q11 | `quality-tools/architecture` |
| Module graph (`qt.py graph`) | B1, B3, B4, B5, B7, Q9, S5, S6 | `quality-tools/scripts/qt.py` |
| Android Lint | LINT, B6, Q4 (XML), accessibility | real variants (`lintDevDebug`, `lintDebug`) |
| JUnit + Robolectric | TEST | `qualityTest` per module |
| Kover | COV: diff coverage of changed executable lines ≥ 70 % | `quality-reports/coverage/coverage.xml` |
| MutKt | MUT: killed / (killed + survived + no coverage) ≥ 60 %, measure-first | `build/reports/mutkt/` |
| Roborazzi | SNAP: Compose snapshots vs committed goldens | `src/test/snapshots/` |
| SonarQube Community | Tezca Mobile gate on `main` and weekly | the server in the `SONAR_HOST_URL` variable |

The validators test themselves: `quality-tools/fixtures` holds code that must fail each rule and code
that must pass. If a rule stops catching its fixture, `./quality architecture` fails.

## Thresholds and policy

`config/quality/thresholds.json` (Mobile profile): diff coverage 70 %, mutation 60 % (reported, not
enforced until the team approves after measuring), Sonar gate Tezca Mobile (new code: 70 % coverage,
≤ 3 % duplication, 0 new issues, hotspots reviewed).

Protected files (`config/quality/protected-paths.txt`): the wrapper, quality-tools, config, workflows,
baselines, goldens and hook settings. `./quality ci` fails (POL1) when a PR changes them, (POL2) when a
threshold goes down or a rule stops being enforced, and (POL3) when a PR adds `@Suppress`, lint ignores or
ktlint/detekt disables — until a person reviews and adds the `quality-policy-approved` label. Agents never
lower a gate to get green.

## Existing projects: baselines

Measure first, then block. Findings that already exist go into reviewed baselines with a remediation
plan, never into silent excludes: `config/detekt/baseline.xml` (`./gradlew -p quality-tools detektBaseline
-Ptezca.projectRoot=$PWD`), `config/quality/architecture-baseline.txt` (`./quality architecture --baseline`),
`lint-baseline.xml` per module (Android Lint creates it on the first run when the file is configured),
`mutkt-baseline.json` per module (`./gradlew :<module>:mutktUpdateBaseline`). New code is always held to the
full rules: diff coverage and mutation look only at changed lines/modules.

## Hooks (opt-in)

- Claude Code: `.claude/settings.json` (SessionStart loads the rules, Stop runs `./quality check` when code
  changed and sends failures back to the agent, PreToolUse refuses edits to protected files).
- Codex: `.codex/hooks.json` (SessionStart + Stop; trust them once with `/hooks`). No PreToolUse guard.
- Other agents: AGENTS.md / the skills, plus Git hooks. No parity is promised.
- Git: `quality-tools/hooks/install-git-hooks.sh` → pre-commit `quick --changed`, pre-push `check`. Keeps
  existing hooks as `<hook>.local`, honours `core.hooksPath`, `--uninstall` restores them.

Hooks are convenience, not the barrier: `git push --no-verify` skips them, CI doesn't.

## CI

- `.github/workflows/ci.yml`: PRs and pushes to main/dev on `__RUNS_ON__`; artifacts uploaded even on failure;
  `quality / required` is the single required check. Sonar analyses `main` after merge and waits for the
  real gate result (`sonar.qualitygate.wait=true`).
- `.github/workflows/weekly.yml`: Sunday early morning (staggered per repo): full suite, global coverage
  (informational), every mutant (no incremental reuse), every snapshot, dependencies, Sonar.
- `.github/dependabot.yml`: Gradle (version catalog) + GitHub Actions weekly, no auto-merge.
- `dev.yml` / `release.yml` (CD on GitHub-hosted runners) only ship a SHA whose Quality run passed.

### Runner setup (admin, once)

JDK 17+, Android SDK in user space (`ANDROID_HOME`; `cmdline-tools`, the compileSdk platform and
build-tools, licenses accepted by the admin), `python3`, `git`. No Docker socket, no sudo for jobs. Limit
the runner group to the private repositories that should use it. The gate uses `--max-workers=2` and a
512 MB Gradle client, sized for a small runner; measure real memory before raising MutKt threads.

### SonarQube provisioning (admin, once per repository)

Create the private project with a stable key (`tezca.sonar.projectKey` in gradle.properties), assign the
gate **Tezca Mobile** and the profile **Tezca Kotlin** (inherits *Sonar way extended*), confirm the
new-code period, generate a project analysis token and store it as the `SONAR_TOKEN` secret; set
`SONAR_HOST_URL` as a repository variable. Agents never get Sonar admin rights. Community edition has no
PR analysis: the PR gate is linters + architecture + diff coverage + mutation, which is **not** equivalent
to a Sonar PR analysis.

### Protection

Create a ruleset on `main` (and `dev`): require a PR, the `quality / required` status check, code-owner
review, and no bypass for agent accounts; protect `v*` tags. CODEOWNERS alone doesn't block. If the
GitHub plan doesn't allow rulesets on private repositories, merges stay manual and enforcement is not
guaranteed — say so instead of assuming it.

## Not covered on purpose

Integration tests, Testcontainers, instrumented/emulator tests, E2E, CodeQL, secret scanning, Gitleaks,
Docker. Existing integration tests stay in the repo and outside the mandatory gate.
