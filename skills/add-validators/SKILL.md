---
name: add-validators
description: Install the Tezca quality gate in a native Android project — the `./quality` command (quick, architecture, test, lint, coverage, mutation, snapshots, dependencies, check, ci, weekly, sonar), executable architecture rules (Konsist + Detekt custom rules + module-graph checks mapped to the android-architecture checklist IDs), ktlint formatting, Android Lint on real variants, Kover diff coverage, MutKt mutation testing, Roborazzi Compose snapshots, SonarQube Community, GitHub Actions CI (GitHub-hosted or your own runner), a weekly audit, Dependabot, CODEOWNERS and opt-in Claude Code / Codex / Git hooks — idempotently and without overwriting anything. Use it whenever the user wants to add validators, quality gates, linters, architecture tests, coverage or mutation thresholds, CI checks, pre-commit/pre-push hooks or "force the agents to follow the structure" in an existing Android project, wants to know why a PR is blocked by `quality / required`, or re-runs it to upgrade the gate — even if they only say "make sure the code stays clean". start-android runs it for new projects.
---

# add-validators: install the quality gate

The point is to turn the conventions in `../android-architecture/SKILL.md` into checks that run on
every change, so that agents (and people) find out about a broken rule from a failing command with a
rule ID, a file and a line — not from a reviewer weeks later. The same `./quality` runs locally, in
agent hooks and in CI; hooks are convenience, CI is the barrier.

The deterministic work is done by `scripts/add_validators.py` (copies `assets/templates/`, merges the
version catalog, patches three Gradle files at known places). Your job: inspect, ask what only the user
can decide, run it, merge conflicts by hand, verify, and say plainly what is pending.

## 1. Inspect (read-only)
```bash
python3 -I <this-skill>/scripts/add_validators.py --dest <project> --dry-run
```
The report's `detected` block tells you the mode (native / kmp-sdk), AGP version, modules, existing
workflows and whether the gate is already installed.

- **Not set up by start-android** (`stop` in the report, exit 3): don't impose the rules blindly. Show
  the user how their modules and packages map to the Tezca layout (data/domain/presentation, `:feature:*`,
  `:core:*`), agree on the mapping or on which rules to enforce, then re-run with `--allow-inferred`.
  Existing code gets reviewed **baselines** (step 5), never silent excludes.
- **Already installed**: running again is safe and only adds what is missing (upgrade path).
- **Existing `.github/workflows/ci.yml`**: it shows up as a conflict. Merge so there is one CI that runs
  `./quality ci`; keep the project's other jobs. Don't run validations twice (the CD workflows build
  only SHAs that passed, they don't re-test — `references/ci-and-protection.md`).

## 2. Ask (one AskUserQuestion round)
1. **Hooks** (opt-in, each one separately): Claude Code (`.claude/settings.json`), Codex
   (`.codex/hooks.json`), Git pre-commit/pre-push. Default: none for existing repos; start-android
   proposes Claude + Git. Explain that hooks speed up feedback but CI still enforces.
2. **Code owners** for the protected quality files (`@user` or `@org/team`; an organization alone is
   not a valid owner). No default: without an answer CODEOWNERS keeps a placeholder that the report flags.
3. **CI runner**: GitHub-hosted `ubuntu-latest` (default) or the labels of a self-hosted runner with the
   Android SDK (`--runner-labels self-hosted,linux,x64,<label>`).
4. For an existing project: confirm that today's findings become a baseline with a remediation plan.

Never ask the user for a Sonar token or other secret, and never put one in a file.

## 3. Install
```bash
python3 -I <this-skill>/scripts/add_validators.py --dest <project> --hooks claude,git --codeowners @acme/mobile
```
Show the user the plan from the dry run first if the project isn't brand new. The script never
overwrites: for each **conflict**, diff the existing file against the staged copy (`staging` in the
report) and merge by hand, keeping the project's settings. Read `manual` in the report: every line is a
follow-up you either do now or hand to the user.

What lands in the project (details: `references/tooling.md`):
- `quality` (wrapper), `quality-tools/` (JVM-only Gradle build: Detekt CLI + Tezca rules, Konsist
  architecture tests, fixtures, `scripts/qt.py`, hooks), `config/quality/{rules.json,thresholds.json,protected-paths.txt,architecture-baseline.txt}`, `config/detekt/detekt.yml`
- `build-logic/convention/.../AndroidQuality{,Root}ConventionPlugin.kt` + catalog entries + root plugin
  aliases: Lint, Kover, MutKt, Roborazzi, Sonar wired on the real variants (`devDebug`, `debug`)
- `.github/workflows/{ci,weekly}.yml`, `.github/dependabot.yml`, `.github/CODEOWNERS`, `docs/quality.md`
- `.gitignore` (`quality-reports/`), `gradle.properties` (`tezca.quality.appVariant`, `tezca.sonar.projectKey`),
  `.tezca-android.json` → `"quality"`

## 4. Verify (don't skip)
```bash
./quality quick --fix          # once: ktlint import order depends on the base package
./quality quick                # no Android SDK needed
./quality architecture         # Konsist rules + the validators' self-tests on the fixtures
./quality check                # the full local gate (needs the Android SDK)
python3 -I quality-tools/scripts/qt.py pin-actions   # pin Actions to commit SHAs (network), review the diff
./quality dependencies
```
A freshly generated start-android project passes `architecture` as generated and `quick` after one
`./quality quick --fix` (import order depends on the base package; kmp-sdk: also after the SDK bootstrap
replaces the `tezca-android:sdk-init` placeholder). If `check` fails, fix the
code with the validate-quality / validate-tests skills; never edit the gate to make it green.

Report exactly what ran and what didn't. A step that couldn't run (no SDK, no network, no runner) is
**UNAVAILABLE**, not passed.

## 5. Existing projects: measure, then block
1. Run `./quality check` and keep the summary as the baseline measurement.
2. With the user's approval, create reviewed baselines: `./gradlew -p quality-tools detektBaseline
   -Ptezca.projectRoot=$PWD`, `./quality architecture --baseline`, `lint-baseline.xml` per module,
   `./gradlew :<module>:mutktUpdateBaseline` if mutation is enforced later.
3. Write a remediation plan per baseline (owner, order, size) in the PR description. Baselines are
   protected files: they only shrink.
4. Mutation stays `enforce: false` until the team has measured scores and approves the threshold.

## 6. Hand-offs the agent can't do
Say these to the user as pending, with who does them (`references/ci-and-protection.md` has the steps):
- **Runner**: GitHub-hosted `ubuntu-latest` by default; for a self-hosted runner, pass its labels with
  `--runner-labels` (Android SDK in user space, restricted to the private repos that use it).
- **SonarQube** (admin): project with the stable key, gate *Tezca Mobile*, profile *Tezca Kotlin*,
  `SONAR_TOKEN` secret, `SONAR_HOST_URL` variable. Agents never get admin. No PR analysis on Community.
- **Protection**: ruleset on main/dev requiring `quality / required` + code-owner review, no bypass for
  agents; protected `v*` tags. If the GitHub plan doesn't allow it on private repos, say enforcement
  isn't guaranteed.
- **First real CI run** on the runner: memory, MutKt and Roborazzi on real variants.

## 7. Report
What was installed (created / merged / patched), which hooks, what was verified and how (commands and
their status), the baseline numbers for existing projects, and the pending list from step 6. Offer to
open the PR with the change.
