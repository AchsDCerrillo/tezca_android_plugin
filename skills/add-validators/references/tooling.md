# Tooling: what each validator is, why it was chosen, and what is still unverified

Versions were looked up on Maven Central and the Gradle Plugin Portal on 2026-12-12 and live in
`assets/catalog/quality.versions.toml` (merged into the project's `gradle/libs.versions.toml`, so
Dependabot updates them with everything else).

| Tool | Version | Runs where | Verified here (2026-12-12) |
|---|---|---|---|
| Detekt CLI + detekt-formatting (ktlint rules) | 1.23.8 | `quality-tools` (JVM, no SDK) | ✅ ran on rendered native-Retrofit, native-Ktor and kmp-sdk projects; Tezca rules pass/fail their fixtures |
| Tezca Detekt rules (`tezca` rule set) | — | same | ✅ fixture tests (`detekt-test`) |
| Konsist | 0.18.1 | `quality-tools/architecture` | ✅ ran on the three rendered projects; fixture self-tests pass |
| Module graph, policy, coverage, mutation and report normalisation (`qt.py`) | — | Python 3 stdlib | ✅ against synthetic Kover XML and a MutKt (Stryker-schema) report |
| Android Lint | AGP's | app build | ❌ not run: no Android SDK / Google Maven in this environment |
| Kover | 0.9.11 | app build | ⚠️ plugin code compiled against the real Kover API; not run on AGP 9 + Robolectric yet |
| MutKt | 0.6.0 | app build | ⚠️ compiled against the real MutKt API; not run on a real variant yet |
| Roborazzi | 1.81.0 | app build | ⚠️ compiled against the real plugin API; renderer not run on the runner yet |
| SonarScanner for Gradle | 7.6.0.18749 | app build | ⚠️ compiled; no analysis against a real SonarQube server from here |

"Compiled" means `AndroidQuality*ConventionPlugin.kt` was compiled against the real plugin jars with the
Android DSL members it touches stubbed (Google Maven is unreachable here). The first real CI run is the
acceptance test for the Android-side pieces: until it passes on the runner, treat them as unproven.

## Choices

- **Detekt through its CLI, not its Gradle plugin.** Detekt 1.23's Gradle plugin predates AGP 9 and its
  type-resolution tasks hook into AGP's old variant API. The CLI over source files needs no Android
  classpath: `./quality quick` runs in seconds, without the SDK, in hooks and on any machine. Detekt 2.0 is
  still alpha (2.0.0-alpha.8); revisit when it's stable.
- **ktlint via detekt-formatting**, one report, one config, autocorrect only in explicit `--fix` mode. The
  standalone ktlint Gradle plugin was left out for the same AGP 9 coupling reason.
- **Konsist for architecture**, rules as plain functions so the same code checks the app and the fixtures.
  ArchUnit works on bytecode and would need the Android build; Konsist reads sources.
- **Module graph in Python** (settings `include(...)` + `project(...)`/`projects.*` in module scripts):
  deterministic, fast and testable. It doesn't see dependencies added by convention plugins, which is fine:
  those only add `:core:*`.
- **Kover over JaCoCo**: one plugin per module with a merged custom variant (`tezca`) in the root, XML in
  JaCoCo format (diff coverage + Sonar). If Kover's agent misbehaves with Robolectric on AGP 9, set
  `tezca.quality.coverageEngine=jacoco` in gradle.properties: Kover switches to the JaCoCo engine with the
  same tasks and reports. Document the switch in the PR if you use it.
- **MutKt** (Apache 2.0) is mandatory: no Arcmutate, no commercial licence. Plugin id
  `io.github.rodrigotimoteo.mutkt` 0.6.0 (0.6.1 exists since 2026-12-02; Dependabot will propose it after
  0.6.0 is proven). DSL used: `mutkt { variant, engines = junit-vintage (JUnit 4 + Robolectric), threads,
  timeoutMs, maxMutantsPerClass, excludedClasses, reports.console }`, task `mutkt`, reports in
  `build/reports/mutkt/mutation-report.{json,html,sarif}` (JSON = Stryker mutation-testing-elements schema:
  `Killed`, `Survived`, `NoCoverage`, `Timeout`, `RuntimeError`, `CompileError`, `Ignored`). Score =
  killed / (killed + survived + no-coverage); timeouts and errors are reported separately, zero mutants is
  N/A, never 100 %. Its incremental history (`build/mutkt/history.json`) is deleted before the weekly run.
  If MutKt can't run on a variant, the step is UNAVAILABLE and escalated — don't swap the tool.
- **Roborazzi over Paparazzi**: the projects already run Robolectric (JDK 21 launcher, SDK 36), so
  Roborazzi reuses that runtime; Paparazzi's AGP 9 line is still 2.0.0-alpha. Goldens live in
  `src/test/snapshots/` (protected), renderer fixed with `robolectric.graphicsMode=NATIVE` and
  `pixelCopyRenderMode=hardware`; tests pin theme, locale, font scale, size and fake data
  (`../../add-tests/references/templates.md`). Recording is explicit and reviewed; CI only verifies.
- **SonarQube Community** analyses `main` after merge and weekly, waiting for the real gate
  (`sonar.qualitygate.wait=true`, timeout from thresholds.json). Detekt XML and Kover XML are imported;
  Lint XML only where the Sonar Kotlin plugin accepts its format.

## Gradle wiring (what add_validators.py patches)

- `gradle/libs.versions.toml`: the keys in `assets/catalog/quality.versions.toml` (missing keys only).
- `build-logic/convention/build.gradle.kts`: `compileOnly(libs.{kover,mutkt,roborazzi,sonarqube}.gradlePlugin)`
  and the registrations of `tezca.android.quality` / `tezca.android.quality.root`.
- Root `build.gradle.kts`: `alias(...) apply false` for kover, mutkt, roborazzi, sonarqube, and
  `alias(libs.plugins.tezca.quality.root)`. Putting the tool plugins in the root plugins block puts them in
  the same classloader as AGP, which MutKt requires.
- `tezca.android.quality.root` applies `tezca.android.quality` to every Android module and exposes
  `qualityCoverage`. Each module gets `qualityTest`, `qualityLint`, `qualityMutation`, `qualitySnapshots`,
  `qualityRecordSnapshots` — stable names the wrapper calls (`./gradlew qualityTest` runs them in every
  module).

Projects without `build-logic`: register the two plugin classes in whatever convention build they have, or
apply the tools in each module by hand; the wrapper only needs the five lifecycle task names.

## Resource limits

Defaults are sized for a small runner that takes one job at a time: Gradle with `--max-workers=2`, no daemon,
512 MB client; `quality-tools` with `-Xmx1g`, Konsist tests with 768 MB; MutKt `threads=2`,
`timeoutMs=30000`, task timeout 40 min (thresholds.json). Raise them only after measuring a real run.

## Known gaps

- Konsist sees imports and declarations, not resolved types; typealias/fully-qualified tricks are review items.
- No emulator, no instrumented tests, no Testcontainers (out of scope by design).
- The Stop hook runs `./quality check`, which needs the Android SDK locally; set `hooks.stopCommand` to
  `quick` in thresholds.json on machines without it (a policy change, reviewed like any other).
- Codex has no PreToolUse guard here; other agents rely on the skills + Git hooks + CI.
