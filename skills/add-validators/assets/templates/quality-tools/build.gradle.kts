import org.gradle.api.attributes.LibraryElements
import org.gradle.api.attributes.Usage

// Detekt runs through its CLI (not the Detekt Gradle plugin) so it never touches the Android
// Gradle plugin: detekt 1.23's Gradle plugin predates AGP 9. Formatting (ktlint rules) comes from
// detekt-formatting, Tezca's own rules from :detekt-rules. Type resolution is off on purpose:
// the rules here work on PSI only, so they don't need the Android classpath.
plugins {
    alias(libs.plugins.kotlin.jvm) apply false
}

val projectRoot: File = providers.gradleProperty("tezca.projectRoot")
    .map { File(it).absoluteFile }
    .getOrElse(layout.projectDirectory.asFile.parentFile)
val reportsDir = File(projectRoot, "quality-reports/quick")

val detektCli: Configuration = configurations.create("detektCli") {
    isCanBeConsumed = false
}
val detektRulePlugins: Configuration = configurations.create("detektRulePlugins") {
    isCanBeConsumed = false
    attributes {
        attribute(Usage.USAGE_ATTRIBUTE, objects.named(Usage.JAVA_RUNTIME))
        attribute(LibraryElements.LIBRARY_ELEMENTS_ATTRIBUTE, objects.named(LibraryElements.JAR))
    }
}

dependencies {
    detektCli(libs.detekt.cli)
    detektRulePlugins(libs.detekt.formatting)
    detektRulePlugins(project(":detekt-rules"))
}

/** Comma separated globs that are never analysed (build outputs, this build, its fixtures). */
val detektExcludes = listOf("build", ".gradle", "quality-tools", "quality-reports", "generated", ".claude", ".agents")
    .flatMap { listOf("$it/**", "**/$it/**") } // detekt matches paths relative to --input
    .joinToString(",")

fun JavaExec.configureDetekt(extraArgs: List<String>) {
    group = "verification"
    classpath = detektCli
    mainClass.set("io.gitlab.arturbosch.detekt.cli.Main")
    inputs.files(detektRulePlugins)
    val config = File(projectRoot, "config/detekt/detekt.yml")
    val baseline = File(projectRoot, "config/detekt/baseline.xml")
    // `-Ptezca.detekt.input=a.kt,b.kt` limits the run to changed files (pre-commit, Stop hook).
    val input = providers.gradleProperty("tezca.detekt.input").orNull?.takeIf { it.isNotBlank() }
        ?: projectRoot.absolutePath
    doFirst { reportsDir.mkdirs() }
    argumentProviders.add(CommandLineArgumentProvider {
        buildList {
            addAll(listOf("--input", input, "--excludes", detektExcludes))
            addAll(listOf("--config", config.absolutePath, "--build-upon-default-config"))
            addAll(listOf("--plugins", detektRulePlugins.files.joinToString(",") { it.absolutePath }))
            if (baseline.exists() && "--create-baseline" !in extraArgs) {
                addAll(listOf("--baseline", baseline.absolutePath))
            }
            addAll(extraArgs)
        }
    })
}

tasks.register<JavaExec>("detektAll") {
    description = "Detekt (Tezca rules + ktlint formatting rules) over the app's Kotlin sources. Never edits files."
    configureDetekt(
        listOf(
            "--report", "xml:${File(reportsDir, "detekt.xml").absolutePath}",
            "--report", "sarif:${File(reportsDir, "detekt.sarif").absolutePath}",
        ),
    )
}

tasks.register<JavaExec>("detektFormat") {
    description = "Explicit fix mode: applies ktlint auto-corrections. Never run in CI."
    configureDetekt(listOf("--auto-correct", "--report", "xml:${File(reportsDir, "detekt-format.xml").absolutePath}"))
    // Findings that can't be auto-corrected are reported by `./quality quick` afterwards.
    isIgnoreExitValue = true
}

tasks.register<JavaExec>("detektBaseline") {
    description = "Writes config/detekt/baseline.xml with today's findings (existing projects; needs human review)."
    configureDetekt(listOf("--create-baseline", "--baseline", File(projectRoot, "config/detekt/baseline.xml").absolutePath))
}
