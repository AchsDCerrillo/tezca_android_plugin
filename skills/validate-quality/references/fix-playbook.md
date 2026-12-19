# Fix playbook by rule ID

The convention behind each fix is in `../../android-architecture/SKILL.md` (sections in brackets).

| ID | Typical finding | Fix |
|---|---|---|
| S1 | ViewModel injects `XRepository` / `XDataSource` / `XApi` / `XDao` | Create or reuse a use case (`make-usecase`) and inject it; even trivial reads go through one [§2] |
| V5 | ViewModel has `Context`/`Application`/`View`, extends `AndroidViewModel` | Move the Context work to the data layer behind an interface built with `@ApplicationContext`; strings as `UiText` [§7, §9] |
| V1 | `val state = MutableStateFlow(...)` public in a ViewModel | `private val _state` + `val state = _state.asStateFlow()`, or `stateIn(...)`; events through a private `Channel` [§9] |
| V2 | `collectAsState()` | `collectAsStateWithLifecycle()` |
| V4 | `Dispatchers.IO/Main/Default` | Inject `@Dispatcher(AppDispatcher.IO) io: CoroutineDispatcher`; tests pass `mainRule.testDispatcher` [§7] |
| V8 | `XScreen(viewModel: XViewModel)` or `hiltViewModel()` inside `XScreen` | Split: `XRoute` gets the ViewModel and collects; `XScreen(state, onAction, modifier)` is stateless with previews [§9] |
| D2 | `runBlocking` | Make the caller `suspend`; only an OkHttp `Authenticator.authenticate` may bridge |
| D4 | DTO/entity outside `data/`, or imported by domain/presentation | Keep it in `data/remote` / `data/local`, map in `data/mapper` to a domain model [§2, §3] |
| D5 | `catch (e: Exception)` without rethrowing cancellation | `catch (e: CancellationException) { throw e }` first, or use `safeApiCall`/`safeCall`/`localCall` and return `DataResult` [§5] |
| D8 | `preferencesDataStore(` outside `:core:datastore` | Inject the single `DataStore<Preferences>` (make-preferences) |
| D9 | `exportSchema = false` | Export schemas to `schemas/`, add a migration + `MigrationTestHelper` test |
| D10 | `GlobalScope` | `@ApplicationScope` scope from `:core:common`, or WorkManager for deferrable work |
| U1 | Use case with several public functions / `execute()` | Split into single-purpose use cases with `operator fun invoke` [§4] |
| U3 | `android.*`, `androidx.*`, Retrofit, Ktor, Room in `domain/` | Plain Kotlin types; error codes as `AppError.Domain` [§2, §5] |
| S2 | Public class/function in a feature module | `internal`; only NavKeys and `<feature>Entries` stay public [§6] |
| S3 | kmp-sdk app declares DTOs/DAOs/APIs or calls the SDK locator outside `:core:sdk` | Belongs in the SDK (tezca-kmp-development); bridge use cases through `SdkUseCaseModule` [§10] |
| S4 | presentation imports `data.*`, domain imports `data.*`/`presentation.*` | Depend on the domain interface; let Hilt bind the data implementation [§2] |
| B1 | `kapt` | `ksp(...)` |
| B3 | `viewBinding`/`dataBinding = true` | Remove (Compose-only modules) |
| B4 | `implementation("group:artifact:1.2.3")` | Add to `gradle/libs.versions.toml`, use `libs.x` |
| B5 | `:feature:a` depends on `:feature:b` | Callback through `:app` (`aEntries(onOpenB = …)`), shared code to a `:core:*` module [§2] |
| S5 | `:core:*` depends on `:feature:*`/`:app` | Invert: the feature depends on core, core exposes an interface |
| S6 | module cycle | Extract the shared piece into a new `:core:*` module |
| B7 | release not minified | `isMinifyEnabled = true` + keep rules |
| Q1 | activity without `enableEdgeToEdge()` | Call it in `onCreate`; screens use `Scaffold` insets / `imePadding()` [§9] |
| Q4 | `Text("…")`, `contentDescription = "…"` | `stringResource(R.string.<feature>_…)` in every `values-<locale>` [§9] |
| Q5 | `Color(0xFF…)`, `Color.White` | `MaterialTheme.colorScheme.<role>` [§9] |
| Q7 | `allowMainThreadQueries()` | suspend DAO + injected IO dispatcher |
| Q9 | cleartext traffic, committed keystore/service JSON | HTTPS only; remove the file from Git, keep it in secrets |
| Q11 | `XViewModel` / `XUseCase` / `XRepositoryImpl` without `XTest` | add-tests / validate-tests |
| LINT | Android Lint error | Fix the cause; a new lint baseline entry is a policy change |
| FMT | ktlint formatting | `./quality quick --fix`, then wrap long lines by hand |
| DETEKT | complexity, naming, style, generic catch | Refactor (extract functions, smaller classes); boundaries already excluded in config |
| DEP | Actions not pinned, Dependabot missing | `python3 -I quality-tools/scripts/qt.py pin-actions` (policy change: needs review) |
| POL1–3 | protected file / threshold / suppression changed | Revert it, or stop and ask the user: it needs a human review and the `quality-policy-approved` label |
