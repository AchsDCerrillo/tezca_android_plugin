plugins {
    id("com.android.application")
    id("org.jetbrains.kotlin.android")
    id("kotlin-kapt")
}
android { namespace = "com.legacy.app"; compileSdk = 35; defaultConfig { minSdk = 24 }; buildFeatures { viewBinding = true } }
dependencies { implementation("androidx.appcompat:appcompat:1.7.0") }
