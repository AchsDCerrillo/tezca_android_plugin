import groovy.json.JsonSlurper
import org.jetbrains.kotlin.gradle.dsl.JvmTarget

// Architecture rules (Konsist) over the app's sources. Runs on the JVM only: no Android SDK needed.
plugins {
    alias(libs.plugins.kotlin.jvm)
}

// Bytecode for Java 17 on whatever JDK (17+) runs Gradle: no toolchain download needed on the runner.
java {
    sourceCompatibility = JavaVersion.VERSION_17
    targetCompatibility = JavaVersion.VERSION_17
}

kotlin {
    compilerOptions { jvmTarget.set(JvmTarget.JVM_17) }
}

dependencies {
    testImplementation(libs.konsist)
    testImplementation(libs.junit)
}

val appRoot: File = providers.gradleProperty("tezca.projectRoot")
    .map { File(it).absoluteFile }
    .getOrElse(rootProject.layout.projectDirectory.asFile.parentFile)

/** IDs whose violations fail the build (rules.json `enforce: true`); the others are reported only. */
@Suppress("UNCHECKED_CAST")
fun enforcedRuleIds(): String {
    val catalog = File(appRoot, "config/quality/rules.json")
    if (!catalog.exists()) return "*"
    val rules = (JsonSlurper().parse(catalog) as Map<String, Any?>)["rules"] as List<Map<String, Any?>>
    return rules.filter { it["enforce"] == true }.joinToString(",") { it["id"].toString() }
}

tasks.test {
    // Always re-run: the inputs are the app's sources, which Gradle doesn't track from here.
    outputs.upToDateWhen { false }
    systemProperty("tezca.projectRoot", appRoot.absolutePath)
    systemProperty("tezca.fixtures", layout.projectDirectory.dir("../fixtures").asFile.absolutePath)
    systemProperty("tezca.enforced", enforcedRuleIds())
    systemProperty("tezca.report", File(appRoot, "quality-reports/architecture/konsist.json").absolutePath)
    // `-Ptezca.fixturesOnly=true`: run only the self-tests on the fixtures (plugin development).
    providers.gradleProperty("tezca.fixturesOnly").orNull?.let { systemProperty("tezca.fixturesOnly", it) }
    // Konsist locates the project root (gradlew) from the working directory.
    workingDir = appRoot
    maxHeapSize = "768m"
}
