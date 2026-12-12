import kotlinx.kover.gradle.plugin.dsl.KoverProjectExtension
import org.gradle.api.Plugin
import org.gradle.api.Project
import org.gradle.kotlin.dsl.configure
import org.sonarqube.gradle.SonarExtension

/**
 * `tezca.android.quality.root`: applied once, in the root build.gradle.kts. Applies
 * `tezca.android.quality` to every Android module, merges their coverage into
 * quality-reports/coverage/coverage.xml (`qualityCoverage`) and configures the SonarQube scanner.
 * Sonar never runs on its own: `./quality sonar` calls it with the token from the environment.
 */
class AndroidQualityRootConventionPlugin : Plugin<Project> {
    override fun apply(target: Project) {
        with(target) { configureQuality() }
    }

    private fun Project.configureQuality() {
        check(this == rootProject) { "tezca.android.quality.root belongs in the root build.gradle.kts" }
        val variant = AndroidQualityConventionPlugin.COVERAGE_VARIANT
        val appVariant = providers.gradleProperty("tezca.quality.appVariant").getOrElse("devDebug")
        val coverageXml = layout.projectDirectory.file("quality-reports/coverage/coverage.xml")

        pluginManager.apply("org.jetbrains.kotlinx.kover")
        extensions.configure<KoverProjectExtension> {
            if (providers.gradleProperty("tezca.quality.coverageEngine").orNull == "jacoco") useJacoco()
            currentProject { createVariant(variant) {} }
            reports {
                variant(variant) {
                    xml {
                        onCheck.set(false)
                        xmlFile.set(coverageXml)
                    }
                }
            }
        }

        subprojects {
            val module = this
            listOf("com.android.application", "com.android.library").forEach { id ->
                module.pluginManager.withPlugin(id) {
                    module.pluginManager.apply(AndroidQualityConventionPlugin::class.java)
                    rootProject.dependencies.add("kover", module)
                }
            }
        }

        tasks.register("qualityCoverage") {
            group = "verification"
            description = "Merged Kover XML of every module's $variant variant -> quality-reports/coverage/coverage.xml"
            dependsOn("koverXmlReport${variant.replaceFirstChar { it.uppercase() }}")
        }

        pluginManager.apply("org.sonarqube")
        val sonar = qualityThresholds()["sonar"] as? Map<*, *> ?: emptyMap<String, Any>()
        extensions.configure<SonarExtension> {
            properties {
                // Key and URL are stable per repository; the token comes only from SONAR_TOKEN.
                val key = providers.gradleProperty("tezca.sonar.projectKey").getOrElse(rootProject.name)
                property("sonar.projectKey", key)
                property("sonar.projectName", rootProject.name)
                providers.environmentVariable("SONAR_HOST_URL").orNull?.let { property("sonar.host.url", it) }
                property("sonar.androidVariant", appVariant)
                property("sonar.qualitygate.wait", "true")
                property("sonar.qualitygate.timeout", (sonar["waitTimeoutSeconds"] as? Number)?.toString() ?: "300")
                property("sonar.coverage.jacoco.xmlReportPaths", coverageXml.asFile.absolutePath)
                property("sonar.kotlin.detekt.reportPaths", file("quality-reports/quick/detekt.xml").absolutePath)
                property("sonar.exclusions", "**/build/**,**/generated/**,quality-tools/**,**/*Preview*.kt")
                property("sonar.coverage.exclusions", "**/di/**,**/*Module.kt,**/navigation/**,**/theme/**,**/test/**")
            }
        }
    }
}
