import org.jetbrains.kotlin.gradle.dsl.JvmTarget
import org.jetbrains.kotlin.gradle.dsl.KotlinVersion

// Tezca's own Detekt rules (rule set id `tezca`). Compiled for the Kotlin API detekt 1.23 runs on
// (2.0), because detekt loads this jar next to its own Kotlin 2.0 standard library.
plugins {
    alias(libs.plugins.kotlin.jvm)
}

// Bytecode for Java 17 on whatever JDK (17+) runs Gradle: no toolchain download needed on the runner.
java {
    sourceCompatibility = JavaVersion.VERSION_17
    targetCompatibility = JavaVersion.VERSION_17
}

kotlin {
    compilerOptions {
        jvmTarget.set(JvmTarget.JVM_17)
        apiVersion.set(KotlinVersion.KOTLIN_2_0)
        languageVersion.set(KotlinVersion.KOTLIN_2_0)
    }
}

dependencies {
    compileOnly(libs.detekt.api)
    testImplementation(libs.detekt.api)
    testImplementation(libs.detekt.test)
    testImplementation(libs.junit)
}

tasks.test {
    // Fixture tests read the positive/negative samples shipped next to this module.
    systemProperty("tezca.fixtures", layout.projectDirectory.dir("../fixtures").asFile.absolutePath)
}
