package dev.tezca.quality.architecture

import com.lemonappdev.konsist.api.Konsist
import com.lemonappdev.konsist.api.container.KoScope
import com.lemonappdev.konsist.api.declaration.KoClassDeclaration
import com.lemonappdev.konsist.api.declaration.KoFileDeclaration
import java.io.File

/** One finding. `key` (rule + file + symbol, no line number) is what baselines store. */
data class Violation(val ruleId: String, val path: String, val line: Int, val symbol: String, val message: String) {
    val key: String get() = "$ruleId\t$path\t$symbol"
}

/**
 * The project being checked: its root, its Kotlin files (build outputs and tooling excluded) and
 * its `.tezca-android.json` mode. Rules are plain functions over this model so the same code runs
 * against the real app (ArchitectureTest) and against the fixtures (FixtureTest).
 */
class Project(val root: File) {
    private val ignored = listOf("/build/", "/.gradle/", "/quality-tools/", "/build-logic/", "/.claude/", "/.agents/", "/buildSrc/")

    val scope: KoScope = Konsist.scopeFromExternalDirectory(root.absolutePath)
    val files: List<KoFileDeclaration> = scope.files.filter { f -> ignored.none { "/${rel(f.path)}".contains(it) } }.toList()
    val mainFiles = files.filter { "/src/test/" !in it.path && "/src/androidTest/" !in it.path }
    val testFiles = files.filter { "/src/test/" in it.path || "/src/androidTest/" in it.path }

    private val config: String = File(root, ".tezca-android.json").takeIf { it.exists() }?.readText().orEmpty()
    val mode: String = Regex("\"mode\"\\s*:\\s*\"([^\"]+)\"").find(config)?.groupValues?.get(1) ?: "native"
    /** kmp-sdk: how the app reaches the SDK (e.g. `SdkLocator.get<T>()`); only `:core:sdk` may call it. */
    val sdkLocator: String? = Regex("\"locator\"\\s*:\\s*\"([^\"]+)\"").find(config)?.groupValues?.get(1)
        ?.substringBefore('<')?.substringBefore('(')?.takeIf { it.isNotBlank() }

    fun rel(path: String): String = path.removePrefix(root.absolutePath).removePrefix("/")

    fun line(location: String): Int = location.split(':').getOrNull(location.split(':').size - 2)?.toIntOrNull() ?: 0

    fun classesIn(files: List<KoFileDeclaration>): List<KoClassDeclaration> = files.flatMap { it.classes(includeNested = false) }
}

private fun pkg(file: KoFileDeclaration): String = file.packagee?.name.orEmpty()
private val coreDataModules = listOf("/core/database/", "/core/network/", "/core/datastore/")
private fun inLayer(file: KoFileDeclaration, layer: String) =
    ".$layer." in "${pkg(file)}." || (layer == "data" && coreDataModules.any { it in file.path })
private fun isViewModel(c: KoClassDeclaration) = c.name.endsWith("ViewModel") || c.parents().any { it.name == "ViewModel" || it.name == "AndroidViewModel" }

/** Constructor parameters a ViewModel may never receive (S1/V5). */
private val dataTypeSuffixes = listOf("Repository", "RepositoryImpl", "DataSource", "DataSourceImpl", "Dao", "Database", "Api", "HttpClient", "Retrofit", "OkHttpClient")
private val androidTypes = setOf("Context", "Application", "Activity", "ComponentActivity", "View", "Fragment", "Resources")

typealias Rule = (Project) -> List<Violation>

object ArchitectureRules {

    /** S1: a ViewModel depends on use cases only (plus SavedStateHandle, navigation keys, dispatchers, Navigator). */
    val S1: Rule = { p ->
        p.classesIn(p.mainFiles).filter(::isViewModel).flatMap { vm ->
            vm.primaryConstructor?.parameters.orEmpty()
                .filter { param -> dataTypeSuffixes.any { param.type.name.substringBefore('<').endsWith(it) } }
                .map { param ->
                    Violation("S1", p.rel(vm.path), p.line(param.location), "${vm.name}.${param.name}",
                        "${vm.name} injects ${param.type.name}: ViewModels reach data only through use cases.")
                }
        }
    }

    /** V5: no Context/Activity/View in ViewModels, no AndroidViewModel. */
    val V5: Rule = { p ->
        p.classesIn(p.mainFiles).filter(::isViewModel).flatMap { vm ->
            val params = vm.primaryConstructor?.parameters.orEmpty()
                .filter { it.type.name.substringBefore('<') in androidTypes }
                .map { Violation("V5", p.rel(vm.path), p.line(it.location), "${vm.name}.${it.name}", "${vm.name} holds ${it.type.name}: keep Android types in the data layer, use UiText for strings.") }
            val parent = if (vm.parents().any { it.name == "AndroidViewModel" }) {
                listOf(Violation("V5", p.rel(vm.path), p.line(vm.location), vm.name, "${vm.name} extends AndroidViewModel."))
            } else emptyList()
            params + parent
        }
    }

    /** V1: mutable state/event holders in ViewModels are private. */
    val V1: Rule = { p ->
        val mutable = listOf("MutableStateFlow", "MutableSharedFlow", "Channel", "MutableLiveData", "MutableState", "SnapshotStateList")
        p.classesIn(p.mainFiles).filter(::isViewModel).flatMap { vm ->
            vm.properties(includeNested = false).filter { prop ->
                val type = prop.type?.name ?: prop.text.substringAfter("=").trim()
                mutable.any { type.startsWith(it) } && !prop.hasPrivateModifier
            }.map { Violation("V1", p.rel(vm.path), p.line(it.location), "${vm.name}.${it.name}", "${vm.name}.${it.name} exposes mutable state: make it private and expose StateFlow/Flow.") }
        }
    }

    /** D4: DTOs and entities live in data packages, and nothing outside data imports them. */
    val D4: Rule = { p ->
        val declared = p.classesIn(p.mainFiles)
            .filter { (it.name.endsWith("Dto") || it.hasAnnotationWithName("Entity")) && !inLayer(it.containingFile, "data") }
            .map { Violation("D4", p.rel(it.path), p.line(it.location), it.name, "${it.name} is a DTO/entity outside a data package.") }
        val imported = p.mainFiles.filter { !inLayer(it, "data") }.flatMap { file ->
            file.imports.filter { imp -> imp.name.substringAfterLast('.').let { it.endsWith("Dto") || it.endsWith("Entity") } && ".data." in imp.name }
                .map { Violation("D4", p.rel(file.path), p.line(it.location), it.name, "${it.name} imported outside the data layer: map it to a domain model in data/mapper.") }
        }
        declared + imported
    }

    /** U3: domain is plain Kotlin: no Android, Compose, Room, DataStore, Retrofit, OkHttp or Ktor. */
    val U3: Rule = { p ->
        val forbidden = listOf("android.", "androidx.", "retrofit2.", "okhttp3.", "io.ktor.", "com.google.android.", "com.google.firebase.")
        val allowed = listOf("androidx.annotation.")
        p.mainFiles.filter { inLayer(it, "domain") }.flatMap { file ->
            file.imports.filter { imp -> forbidden.any { imp.name.startsWith(it) } && allowed.none { imp.name.startsWith(it) } }
                .map { Violation("U3", p.rel(file.path), p.line(it.location), it.name, "Domain imports ${it.name}: keep framework types out of domain/.") }
        }
    }

    /** S4: layers point inward: domain never imports data/presentation; presentation never imports data. */
    val S4: Rule = { p ->
        p.mainFiles.flatMap { file ->
            val banned = when {
                inLayer(file, "domain") -> listOf(".data.", ".presentation.")
                inLayer(file, "presentation") -> listOf(".data.")
                else -> emptyList()
            }
            file.imports.filter { imp -> banned.any { it in imp.name } }
                .map { Violation("S4", p.rel(file.path), p.line(it.location), it.name, "${pkg(file)} imports ${it.name}: dependencies point inward (presentation → domain ← data).") }
        }
    }

    /** U1: a use case has one public `operator fun invoke` and nothing else public. */
    val U1: Rule = { p ->
        p.classesIn(p.mainFiles).filter { it.name.endsWith("UseCase") && !it.hasAbstractModifier }.mapNotNull { uc ->
            val public = uc.functions(includeNested = false).filter { !it.hasPrivateModifier && !it.hasProtectedModifier }
            val ok = public.size == 1 && public.single().name == "invoke" && public.single().hasOperatorModifier
            if (ok) null else Violation("U1", p.rel(uc.path), p.line(uc.location), uc.name,
                "${uc.name} must expose exactly one `operator fun invoke` (found: ${public.map { it.name }}).")
        }
    }

    /** S2: inside a feature module everything is internal except NavKeys and the `<feature>Entries` function. */
    val S2: Rule = { p ->
        p.mainFiles.filter { "/feature/" in "/${p.rel(it.path)}" }.flatMap { file ->
            val classes = file.classes(includeNested = false).filter { c ->
                !c.hasInternalModifier && !c.hasPrivateModifier && c.parents().none { it.name == "NavKey" }
            }.map { Violation("S2", p.rel(file.path), p.line(it.location), it.name, "${it.name} is public in a feature module: make it internal (only NavKeys and *Entries are public).") }
            val objects = file.objects(includeNested = false).filter { o ->
                !o.hasInternalModifier && !o.hasPrivateModifier && o.parents().none { it.name == "NavKey" }
            }.map { Violation("S2", p.rel(file.path), p.line(it.location), it.name, "${it.name} is public in a feature module: make it internal.") }
            val interfaces = file.interfaces(includeNested = false).filter { !it.hasInternalModifier && !it.hasPrivateModifier }
                .map { Violation("S2", p.rel(file.path), p.line(it.location), it.name, "${it.name} is public in a feature module: make it internal.") }
            val functions = file.functions(includeNested = false, includeLocal = false).filter { f ->
                !f.hasInternalModifier && !f.hasPrivateModifier && !f.name.endsWith("Entries")
            }.map { Violation("S2", p.rel(file.path), p.line(it.location), it.name, "${it.name} is public in a feature module: make it internal.") }
            classes + objects + interfaces + functions
        }
    }

    /** V8: `*Screen` composables are stateless: no ViewModel parameter, no hiltViewModel()/viewModel() inside. */
    val V8: Rule = { p ->
        p.mainFiles.flatMap { file -> file.functions(includeNested = true, includeLocal = false) }
            .filter { it.name.endsWith("Screen") && it.hasAnnotationWithName("Composable") }
            .filter { f -> f.parameters.any { it.type.name.endsWith("ViewModel") } || Regex("\\b(hiltViewModel|viewModel)\\s*[<(]").containsMatchIn(f.text) }
            .map { Violation("V8", p.rel(it.path), p.line(it.location), it.name, "${it.name} is stateful: take state + onAction, keep the ViewModel in the Route.") }
    }

    /** D8 / D9 / Q7 / D10: text-level rules that need no type information. */
    val textRules: Rule = { p ->
        p.mainFiles.flatMap { file ->
            val rel = p.rel(file.path)
            buildList {
                file.text.lines().forEachIndexed { i, line ->
                    val code = line.substringBefore("//")
                    if ("preferencesDataStore(" in code && "/core/datastore/" !in "/$rel") add(Violation("D8", rel, i + 1, "preferencesDataStore", "DataStore delegate outside :core:datastore: inject the single DataStore<Preferences>."))
                    if (Regex("exportSchema\\s*=\\s*false").containsMatchIn(code)) add(Violation("D9", rel, i + 1, "exportSchema", "Room schema export disabled: migrations can't be verified."))
                    if ("allowMainThreadQueries" in code) add(Violation("Q7", rel, i + 1, "allowMainThreadQueries", "Database queries on the main thread."))
                    if (Regex("\\bGlobalScope\\b").containsMatchIn(code)) add(Violation("D10", rel, i + 1, "GlobalScope", "GlobalScope: use the injected @ApplicationScope scope or WorkManager."))
                }
            }
        }
    }

    /** Q1: the app's activities call enableEdgeToEdge(). */
    val Q1: Rule = { p ->
        p.classesIn(p.mainFiles).filter { c -> c.parents().any { it.name == "ComponentActivity" || it.name == "AppCompatActivity" } }
            .filter { "enableEdgeToEdge(" !in it.text }
            .map { Violation("Q1", p.rel(it.path), p.line(it.location), it.name, "${it.name} doesn't call enableEdgeToEdge().") }
    }

    /** Q11: ViewModels, use cases and repository implementations have a matching `<Name>Test`. */
    val Q11: Rule = { p ->
        val tested = p.testFiles.map { it.name.removeSuffix(".kt") }.toSet()
        p.classesIn(p.mainFiles)
            .filter { c -> !c.hasAbstractModifier && (isViewModel(c) || c.name.endsWith("UseCase") || c.name.endsWith("RepositoryImpl")) }
            .filter { "${it.name}Test" !in tested }
            .map { Violation("Q11", p.rel(it.path), p.line(it.location), it.name, "${it.name} has no ${it.name}Test: add-tests covers it.") }
    }

    /** S3 (kmp-sdk only): the app keeps no data layer of its own and reaches the SDK only through :core:sdk. */
    val S3: Rule = { p ->
        if (p.mode != "kmp-sdk") emptyList() else {
            val dataTypes = p.classesIn(p.mainFiles).filter { c -> listOf("Dto", "Dao", "Api", "RemoteDataSource", "LocalDataSource").any { c.name.endsWith(it) } || c.hasAnnotationWithName("Entity") }
                .map { Violation("S3", p.rel(it.path), p.line(it.location), it.name, "${it.name}: in kmp-sdk mode the data layer belongs to the SDK.") }
            val locator = p.sdkLocator?.let { loc ->
                p.mainFiles.filter { "/core/sdk/" !in "/${p.rel(it.path)}" && loc in it.text }
                    .map { Violation("S3", p.rel(it.path), 0, loc, "$loc used outside :core:sdk: bridge the SDK object through SdkUseCaseModule.") }
            }.orEmpty()
            dataTypes + locator
        }
    }

    val all: Map<String, Rule> = linkedMapOf(
        "S1" to S1, "V5" to V5, "V1" to V1, "D4" to D4, "U3" to U3, "S4" to S4, "U1" to U1,
        "S2" to S2, "V8" to V8, "TEXT" to textRules, "Q1" to Q1, "Q11" to Q11, "S3" to S3,
    )
}
