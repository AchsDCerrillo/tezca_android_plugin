---
name: validate-tests
description: Run and interpret the test side of the Tezca quality gate on an Android app — `./quality test` (JVM unit tests on the real variants), `./quality coverage` (diff coverage of changed executable lines, Kover), `./quality mutation` (MutKt mutation score on changed modules), `./quality snapshots` (Roborazzi Compose snapshots) — and fix it by fixing the code or writing stronger tests, never by weakening assertions, deleting tests, re-recording goldens or lowering thresholds; at most two automatic rounds, then report. Use it whenever tests fail, coverage or mutation is below threshold, surviving mutants or snapshot diffs are reported, a Stop hook or CI blocks with `[TEST]`, `[COV]`, `[MUT]` or `[SNAP]`, or the user asks to "make the tests pass", "raise coverage", "kill the mutants", "check the snapshots" — and after add-tests or any make-* skill that added logic, before declaring it done.
---

# validate-tests: tests that actually catch bugs

Coverage says a line ran; mutation testing says a test would notice if the line were wrong. The gate uses
both, on the lines you changed, so new code arrives with tests that check behaviour. Test conventions are
in `../add-tests/SKILL.md` and `../android-architecture/SKILL.md` §11.

## 1. Run what applies
```bash
./quality test               # all JVM unit tests (devDebug for :app, debug for libraries)
./quality coverage           # diff coverage vs the merge-base with main (threshold: thresholds.json, Mobile 70 %)
./quality mutation           # MutKt on modules with changed production code (Mobile 60 %; measure-first until enforced)
./quality snapshots          # Roborazzi verify when UI sources/resources changed (N/A otherwise, with the reason)
./quality check              # all of it plus the static checks (validate-quality)
```
The base is `TEZCA_BASE_REF` (default `origin/main`). Reports: `quality-reports/{test,coverage,mutation,snapshots}/result.json`,
diff images under `<module>/build/outputs/roborazzi/`, mutants in `<module>/build/reports/mutkt/mutation-report.html`.

## 2. Interpret
- **TEST** — a failing test is either a real bug (fix the code, tell the user) or a wrong expectation
  (fix the test, and say why the old expectation was wrong). A flaky test (dispatchers, real time, shared
  state) is fixed with `MainDispatcherRule`, injected dispatchers and fakes, not with retries or `@Ignore`.
- **COV** — the finding lists the uncovered changed lines. Test the behaviour those lines implement (the
  error branch, the empty state, the cancellation path), not the line. "No changed executable lines" is
  NOT_APPLICABLE, which is fine.
- **MUT** — score = killed / (killed + survived + no coverage). For each `Survived` mutant: what assertion
  would have failed if that operator/return/call were changed? Add it. `NoCoverage` means no test reached
  the code. Timeouts and errors are listed separately and are not passes; zero mutants is N/A, not 100 %.
  `references/test-strength.md` maps common mutators to the missing assertion.
- **SNAP** — a changed snapshot is either an intended UI change or a regression. Look at the diff image.
  If it's a regression, fix the UI. If it's intended, **don't record it yourself in CI or to silence the
  gate**: tell the user which goldens changed and why; recording (`./quality snapshots --record`) and
  committing goldens is a reviewed, explicit step. A `SNAP` **WARN** saying the project has no snapshot
  test yet doesn't block: add one for the screen you changed (add-tests, Snapshots) when it makes sense.
- **UNAVAILABLE** — a tool didn't run (no SDK, MutKt incompatible with a variant, no Roborazzi output), or
  Gradle failed with no finding that explains it (often a module that doesn't compile: read the Gradle
  output). It fails the gate. Find out why; for MutKt incompatibility report it with the error — don't
  switch tools.

## 3. Rules for fixing
- Write tests with the add-tests templates: fakes over mocks, `MainDispatcherRule` + `runTest` + Turbine,
  MockWebServer/MockEngine, in-memory Room under Robolectric, stateless `Screen` tests.
- Assert outcomes: state values, emitted events, returned `DataResult`/`AppError`, stored data. A test
  without a meaningful assertion, or one that only checks "no exception", is a trivial test — it raises
  coverage and leaves mutants alive.
- Never: delete or `@Ignore` failing tests, loosen assertions to match wrong output, catch exceptions in
  tests to make them pass, exclude classes from coverage/mutation, edit thresholds.json, mutkt or lint
  baselines, or goldens. Those are policy changes (POL1–POL3) for a human.

## 4. Two rounds, then report
At most **two** automatic fix-and-rerun rounds. Then report: steps and status, coverage % and score with
the counts, surviving mutants you couldn't kill and why (possibly equivalent mutants — they're excluded
only with a justification the user approves), snapshot diffs needing a human decision. Never present a
failing or UNAVAILABLE step as done.
