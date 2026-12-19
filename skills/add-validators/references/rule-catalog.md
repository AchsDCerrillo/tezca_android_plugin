# Rule catalog

Generated from `assets/templates/config/quality/rules.json` (the copy in each project is the source of truth there).
IDs D/U/V/B/Q are the rows of `../../android-architecture/references/quality-checklist.md`; S are structure rules from
android-architecture §2, §6 and §10; the rest are gates. **Method** says what checks it: `konsist` (quality-tools/architecture),
`detekt:<rule>` (quality-tools/detekt-rules or Detekt's own), `graph` (`qt.py graph` over settings + module scripts), `lint`
(Android Lint), `kover`, `mutkt`, `roborazzi`, `qt` (policy/dependency checks) or `human` (review only: not every rule is
automatable, and the gate doesn't pretend otherwise). **Enforced** rules fail `./quality check`/`ci`; the others are reported.

| ID | Rule | Sev | Method | Enforced |
|---|---|---|---|---|
| D1 | Data layer is the single source of truth; reads are observable | P1 | human | no |
| D2 | Repositories are main-safe; no runBlocking outside an OkHttp Authenticator | P0 | detekt:tezca.RunBlockingUsage | yes |
| D3 | Multi-step writes are atomic (@Transaction / withTransaction) | P0 | human | no |
| D4 | DTOs and entities stay in data packages and are never imported outside them | P1 | konsist | yes |
| D5 | Errors are typed; generic catches never swallow CancellationException | P1 | detekt:tezca.SwallowedCancellation | yes |
| D6 | Non-idempotent requests are not retried automatically | P0 | human | no |
| D7 | Secrets and tokens are not logged (debug-only HTTP logging) | P0 | human | no |
| D8 | One DataStore instance per file (delegate only in :core:datastore) | P0 | konsist | yes |
| D9 | Room schemas exported (no exportSchema = false); migrations tested | P1 | konsist | yes |
| D10 | Background work is structured (no GlobalScope) | P1 | konsist+detekt:coroutines.GlobalCoroutineUsage | yes |
| U1 | A use case has one responsibility: a single public operator fun invoke | P2 | konsist | yes |
| U2 | Business rules live in domain/ViewModel, not in composables | P1 | human | no |
| U3 | Domain has no Android, Compose, Room, DataStore, Retrofit, OkHttp or Ktor imports | P1 | konsist | yes |
| U4 | Loading is UI state, not a domain concept | P2 | human | no |
| V1 | ViewModels keep mutable state private and expose StateFlow | P1 | konsist | yes |
| V2 | Lifecycle-aware collection (collectAsStateWithLifecycle) | P1 | detekt:tezca.CollectAsStateWithoutLifecycle | yes |
| V3 | No stale-request races (flatMapLatest for changing queries) | P1 | human | no |
| V4 | No hardcoded dispatchers outside DispatchersModule/ObserveAsEvents | P1 | detekt:tezca.HardcodedDispatcher | yes |
| V5 | ViewModels hold no Context/Activity/View and don't extend AndroidViewModel | P1 | konsist | yes |
| V6 | One-off events go through a Channel, not boolean flags in state | P2 | human | no |
| V7 | Loading starts on subscription (onStart + stateIn), not in init | P2 | human | no |
| V8 | Route/Screen split: *Screen composables are stateless | P2 | konsist | yes |
| B1 | KSP, not kapt | P2 | graph | yes |
| B2 | Shared build configuration lives in build-logic convention plugins | P2 | human | no |
| B3 | No dataBinding/viewBinding in Compose modules | P2 | graph | yes |
| B4 | Versions come from the version catalog (no hardcoded coordinates in module scripts) | P2 | graph | yes |
| B5 | Features never depend on other features | P1 | graph | yes |
| B6 | targetSdk meets Play's requirement (Android Lint ExpiredTargetSdkVersion) | P0 | lint | yes |
| B7 | Release builds are minified | P2 | graph | yes |
| Q1 | Edge-to-edge: activities call enableEdgeToEdge(); screens apply insets | P1 | konsist | yes |
| Q2 | Back navigation is predictable | P1 | human | no |
| Q3 | State survives configuration change and process death | P1 | human | no |
| Q4 | User-facing text comes from string resources in every locale | P1 | detekt:tezca.HardcodedComposeText+lint | yes |
| Q5 | Colors come from MaterialTheme.colorScheme (dark theme works) | P1 | detekt:tezca.HardcodedColor | yes |
| Q6 | Accessibility: content descriptions, 48dp targets, scalable text | P1 | lint+human | no |
| Q7 | No main-thread database queries (allowMainThreadQueries) | P0 | konsist | yes |
| Q8 | Permissions requested in context, minimum set | P1 | lint+human | no |
| Q9 | Secure transport and storage (no cleartext traffic, no committed keystores/service JSON) | P0 | graph | yes |
| Q10 | Foreground services typed; WorkManager for deferrable work | P1 | lint+human | no |
| Q11 | ViewModels, use cases and repository implementations have unit tests | P2 | konsist | yes |
| S1 | ViewModels inject use cases only (no repositories, data sources, APIs, DAOs) | P1 | konsist | yes |
| S2 | Feature modules are internal except NavKeys and <feature>Entries | P1 | konsist | yes |
| S3 | kmp-sdk mode: no app-side data layer; SDK locator only in :core:sdk | P1 | konsist | yes |
| S4 | Layer imports point inward (presentation → domain ← data) | P1 | konsist | yes |
| S5 | :core modules never depend on :feature or :app modules | P1 | graph | yes |
| S6 | No module dependency cycles | P1 | graph | yes |
| FMT | ktlint formatting (detekt-formatting); fix with ./quality quick --fix | P2 | detekt:formatting | yes |
| DETEKT | Other Detekt findings (complexity, naming, style, exceptions) | P2 | detekt | yes |
| LINT | Android Lint errors on the real variants | P1 | lint | yes |
| TEST | Unit tests pass | P0 | gradle | yes |
| COV | Diff coverage of changed executable lines >= threshold (Mobile 70%) | P1 | kover | yes |
| MUT | Mutation score on changed code >= threshold (Mobile 60%); measure first, enforce after approval | P1 | mutkt | no |
| SNAP | Compose snapshots match the approved goldens | P1 | roborazzi | yes |
| DEP | Dependabot config covers gradle + github-actions; GitHub Actions pinned to commit SHAs | P1 | qt | yes |
| POL1 | Changes to protected quality files need human approval (label quality-policy-approved + CODEOWNERS) | P0 | qt | yes |
| POL2 | Thresholds are never lowered and rules never disabled without approval | P0 | qt | yes |
| POL3 | New @Suppress / lint ignores / baseline entries need approval | P1 | qt | yes |

## Detekt rule → catalog ID

| Detekt rule | ID |
|---|---|
| HardcodedDispatcher | V4 |
| CollectAsStateWithoutLifecycle | V2 |
| SwallowedCancellation | D5 |
| RunBlockingUsage | D2 |
| HardcodedComposeText | Q4 |
| HardcodedColor | Q5 |
| GlobalCoroutineUsage | D10 |

Formatting findings (ktlint via detekt-formatting) are `FMT`; any other Detekt finding is `DETEKT`.

## Precision notes

- Konsist reads sources, not bytecode: an import through a typealias or a fully-qualified call without import isn't seen by
  the import rules (U3, S4, D4). The fixtures cover the direct forms; anything subtler is a review item.
- S1 matches constructor parameter types by suffix (`Repository`, `DataSource`, `Api`, `Dao`, …). A data class renamed to
  dodge it is still a violation of the rule's intent: validate-quality treats it as one.
- Detekt runs without type resolution (no Android classpath), so its rules work on PSI. That keeps `quick` fast and
  SDK-free; type-aware checks (e.g. Detekt's InjectDispatcher) stay off and V4 is covered by the Tezca rule instead.
- Q11 only asks that a `<Name>Test` exists; how strong the tests are is measured by diff coverage and mutation score.
