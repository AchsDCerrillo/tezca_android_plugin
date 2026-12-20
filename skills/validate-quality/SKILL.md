---
name: validate-quality
description: Run the project's quality gate (`./quality quick`, `./quality architecture`, `./quality lint`, `./quality check`) on an Android app that has the Tezca validators, read the reports in quality-reports/ by rule ID, file and line, and fix the code — not the rules — in at most two automatic rounds, then report what is left. Use it after writing or changing code with any make-* skill, new-feature, add-sdk or by hand, before saying a task is done or opening a PR, when a Stop hook or CI blocks with `[S1]`, `[V4]`, `[B5]`, `[FMT]`, `[POL1]`… findings, or when the user asks to "pass the linters", "fix detekt/ktlint/lint", "fix the architecture violations" or "make the gate green" — even if they don't name the skill. For failing tests, coverage, mutation or snapshots use validate-tests.
---

# validate-quality: make the change pass the gate honestly

The gate exists so the architecture in `../android-architecture/SKILL.md` holds without anyone having to
remember it. Your job is to make the code satisfy it. Changing the gate to fit the code defeats the point,
which is why the quality config is protected and CI flags any change to it as a policy change.

## 1. Run
Pick the smallest command that covers your change while iterating, the full gate at the end:
```bash
./quality quick --changed     # detekt + ktlint + module graph on changed files (seconds, no SDK)
./quality architecture        # Konsist rules over the whole app + validator self-tests
./quality lint                # Android Lint on the real variants
./quality check               # everything, as CI will run it (tests/coverage/mutation/snapshots → validate-tests)
```
No `./quality` in the project → it hasn't been set up: offer the add-validators skill instead of guessing.
Exit 3 means another run holds this worktree's lock: wait for it, don't delete the lock.

## 2. Read the findings
Each step writes `quality-reports/<step>/result.json`; the console prints the same lines:
`[RULE] FAIL path:line message`. Group by rule ID and fix one rule at a time. `rules.json` in
`config/quality/` says what each ID means; `references/fix-playbook.md` (this skill) says how to fix it the
Tezca way. Statuses: `FAIL` blocks, `WARN` is reported only, `BASELINED` is accepted debt, `UNAVAILABLE`
means a tool didn't run — that's a failure to investigate (missing SDK, crashed tool), never a pass.

## 3. Fix
- `FMT` (formatting): `./quality quick --fix` applies ktlint's own corrections. It's the only automatic
  edit allowed; review the diff, then fix what it can't (long lines).
- Everything else: change the implementation to follow the convention (move the class, inject a use case,
  make it internal, inject the dispatcher…). Use the make-* skills' templates for replacements.
- Re-run the step that failed, then `./quality check` at the end.

**Never** do these to get green — they are policy changes for a human and CI rejects them (POL1–POL3):
edit `config/quality/**`, `config/detekt/**`, `quality-tools/**`, workflows, `lint-baseline.xml`,
`architecture-baseline.txt`, snapshot goldens or hook settings; add `@Suppress`, `@SuppressLint`,
`tools:ignore`, `ktlint-disable`; lower a threshold; rename a class only to slip past a rule (a
`OrdersStore` that is a repository is still a repository). If you believe a rule is wrong for this case,
stop and explain it to the user with the evidence; they decide.

## 4. Two rounds, then report
Do at most **two** fix-and-rerun rounds on your own. If the same findings survive, stop and report: rule
ID, file:line, what you tried, why it didn't work, and what decision is needed (e.g. "S2: `:app` needs
`OrdersRepository` — move it to `:core:orders` or expose a use case?"). Don't claim success with a failing
or UNAVAILABLE step; say which steps ran and their status (`quality-reports/summary.md`).

## 5. Report
Steps run and status, findings fixed (grouped by ID), anything left with the decision it needs. If you
opened or updated a PR, mention that CI's `quality / required` is the binding result.
