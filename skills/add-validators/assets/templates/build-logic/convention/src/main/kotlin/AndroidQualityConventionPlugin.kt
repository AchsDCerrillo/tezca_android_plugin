import com.android.build.api.dsl.CommonExtension
import com.github.rodrigotimoteo.mutkt.gradle.MutKtExtension
import com.github.rodrigotimoteo.mutkt.gradle.MutKtTask
import groovy.json.JsonSlurper
import io.github.takahirom.roborazzi.RoborazziExtension
import kotlinx.kover.gradle.plugin.dsl.KoverProjectExtension
import org.gradle.api.Plugin
import org.gradle.api.Project
import org.gradle.api.tasks.testing.Test
import org.gradle.kotlin.dsl.configure
import org.gradle.kotlin.dsl.dependencies
import org.gradle.kotlin.dsl.withType
import java.time.Duration

/**
 * `tezca.android.quality`: applied to every Android module by `tezca.android.quality.root`.
 * Wires Android Lint, Kover (coverage), MutKt (mutation testing) and Roborazzi (Compose snapshots)
 * on the module's real variant, and exposes stable lifecycle tasks the `./quality` wrapper calls:
 * qualityTest, qualityLint, qualityMutation, qualitySnapshots, qualityRecordSnapshots.
 *
 * Thresholds and limits come from config/quality/thresholds.json (protected file).
 */
class AndroidQualityConventionPlugin : Plugin<Project> {
    override fun apply(target: Project) {
        with(target) {
            val isApp = pluginManager.hasPlugin("com.android.application")
            // Libraries have only build types; the app adds the environment flavor (dev/prod).
            val variant = when {
                isApp -> providers.gradleProperty("tezca.quality.appVariant").getOrElse("devDebug")
                else -> "debug"
            }
            configureLint()
            configureCoverage(variant)
            configureMutation(variant)
            pluginManager.withPlugin("org.jetbrains.kotlin.plugin.compose") { configureSnapshots() }
            registerLifecycleTasks(variant)
        }
    }

    /** Android Lint: errors fail, warnings are reported; existing projects may keep a reviewed baseline. */
    private fun Project.configureLint() {
        extensions.configure<CommonExtension> {
            lint.abortOnError = true
            lint.warningsAsErrors = false
            lint.checkReleaseBuilds = false
            lint.xmlReport = true
            lint.sarifReport = true
            lint.htmlReport = true
            val baseline = file("lint-baseline.xml")
            if (baseline.exists()) lint.baseline = baseline
        }
    }

    /** Coverage: one custom Kover variant (`tezca`) per module, merged in the root. */
    private fun Project.configureCoverage(variant: String) {
        pluginManager.apply("org.jetbrains.kotlinx.kover")
        extensions.configure<KoverProjectExtension> {
            if (providers.gradleProperty("tezca.quality.coverageEngine").orNull == "jacoco") useJacoco()
            currentProject {
                createVariant(COVERAGE_VARIANT) { add(variant, optional = true) }
            }
            reports {
                filters {
                    excludes {
                        classes(GENERATED_CLASSES)
                        annotatedBy("*Generated*", "androidx.compose.ui.tooling.preview.Preview", "*Preview")
                    }
                }
            }
        }
    }

    /** Mutation testing (MutKt, Apache 2.0). The gate (score formula, threshold) lives in qt.py. */
    private fun Project.configureMutation(variant: String) {
        val mutation = qualityThresholds()["mutation"] as? Map<*, *> ?: emptyMap<String, Any>()
        pluginManager.apply("io.github.rodrigotimoteo.mutkt")
        extensions.configure<MutKtExtension> {
            this.variant.set(variant)
            // JUnit 4 tests (Robolectric included) run through the JUnit Platform vintage engine.
            engines.set(setOf("junit-vintage"))
            threads.set((mutation["threads"] as? Number)?.toInt() ?: 2)
            timeoutMs.set((mutation["timeoutMs"] as? Number)?.toLong() ?: 30_000L)
            (mutation["maxMutantsPerClass"] as? Number)?.toInt()?.takeIf { it > 0 }?.let { maxMutantsPerClass.set(it) }
            excludedClasses.addAll(GENERATED_CLASSES)
            reports { console.set(true) }
        }
        val minutes = (mutation["taskTimeoutMinutes"] as? Number)?.toLong() ?: 40L
        tasks.withType<MutKtTask>().configureEach {
            timeout.set(Duration.ofMinutes(minutes))
            // Same JVM flags as the unit tests (Robolectric on SDK 36 needs them).
            testJvmArgs.addAll(ROBOLECTRIC_JVM_ARGS)
        }
    }

    /** Compose snapshots (Roborazzi on Robolectric) with goldens committed next to the tests. */
    private fun Project.configureSnapshots() {
        pluginManager.apply("io.github.takahirom.roborazzi")
        extensions.configure<RoborazziExtension> {
            // Reviewed like code: src/test/snapshots is a protected path.
            outputDir.set(layout.projectDirectory.dir("src/test/snapshots"))
        }
        dependencies {
            add("testImplementation", libs.lib("roborazzi"))
            add("testImplementation", libs.lib("roborazzi-compose"))
            add("testImplementation", libs.lib("roborazzi-junit-rule"))
        }
        tasks.withType<Test>().configureEach {
            // Fixed renderer: native graphics + hardware pixel copy, same output on every Linux runner.
            systemProperty("robolectric.graphicsMode", "NATIVE")
            systemProperty("robolectric.pixelCopyRenderMode", "hardware")
        }
    }

    /** Stable entry points for ./quality (the real task names depend on the variant and the plugins). */
    private fun Project.registerLifecycleTasks(variant: String) {
        val cap = variant.replaceFirstChar { it.uppercase() }
        val lifecycle = mapOf(
            "qualityTest" to ("JVM unit tests of the $variant variant" to "test${cap}UnitTest"),
            "qualityLint" to ("Android Lint on the $variant variant" to "lint$cap"),
            "qualityMutation" to ("MutKt mutation testing on the $variant variant" to "mutkt"),
            "qualitySnapshots" to ("Roborazzi verify against the committed goldens" to "verifyRoborazzi$cap"),
            "qualityRecordSnapshots" to ("Roborazzi record (explicit, never in CI); goldens need review" to "recordRoborazzi$cap"),
        )
        lifecycle.forEach { (name, spec) ->
            val (text, delegate) = spec
            tasks.register(name) {
                group = "verification"
                description = text
                // matching(): a missing delegate leaves no report, which ./quality reports as UNAVAILABLE.
                dependsOn(tasks.matching { it.name == delegate })
            }
        }
    }

    companion object {
        const val COVERAGE_VARIANT = "tezca"

        val ROBOLECTRIC_JVM_ARGS = listOf(
            "--add-exports=java.base/jdk.internal.access=ALL-UNNAMED",
            "--add-opens=java.base/java.io=ALL-UNNAMED",
        )

        /** Code we don't write by hand: Hilt/Dagger, Room, Compose singletons, BuildConfig, R. */
        val GENERATED_CLASSES = listOf(
            "*Hilt_*", "*_HiltModules*", "*_Factory", "*_Factory\$*", "*_MembersInjector", "*_Impl", "*_Impl\$*",
            "dagger.hilt.internal.*", "hilt_aggregated_deps.*", "*ComposableSingletons*", "*BuildConfig", "*.R", "*.R\$*",
            "*_AssistedFactory*", "*Module_Provide*",
        )
    }
}

/** config/quality/thresholds.json as a map (empty when the file is missing). */
internal fun Project.qualityThresholds(): Map<*, *> {
    val file = rootProject.file("config/quality/thresholds.json")
    return if (file.exists()) JsonSlurper().parse(file) as Map<*, *> else emptyMap<String, Any>()
}
