// Tezca quality tools: a small JVM-only Gradle build that runs next to the app build.
// It needs no Android SDK, so `./quality quick` and `./quality architecture` stay fast and run
// anywhere (hooks, CI). Versions come from the app's own catalog: one place to update (Dependabot).
pluginManagement {
    repositories {
        gradlePluginPortal()
        mavenCentral()
    }
}

dependencyResolutionManagement {
    repositoriesMode.set(RepositoriesMode.FAIL_ON_PROJECT_REPOS)
    repositories {
        mavenCentral()
    }
    versionCatalogs {
        create("libs") {
            from(files("../gradle/libs.versions.toml"))
        }
    }
}

rootProject.name = "quality-tools"
include(":detekt-rules")
include(":architecture")
