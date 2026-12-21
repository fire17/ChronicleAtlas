plugins {
    id("com.android.application")
    id("org.jetbrains.kotlin.android")
}

android {
    namespace = "org.chronicleatlas.app"
    compileSdk = 35
    defaultConfig {
        applicationId = "org.chronicleatlas.app"
        minSdk = 26
        targetSdk = 35
        testInstrumentationRunner = "androidx.test.runner.AndroidJUnitRunner"
        versionCode = providers.environmentVariable("GITHUB_RUN_NUMBER").orNull?.toIntOrNull() ?: 1
        versionName = "0.1.$versionCode"
    }
    sourceSets["main"].assets.srcDir(rootProject.file("../web"))
    sourceSets["main"].java.srcDir(rootProject.file("../speech/android-native/src"))
    sourceSets["main"].java.srcDir(rootProject.file("../speech/signal-guard/src"))
    sourceSets["main"].assets.srcDir(rootProject.file("../speech/licenses"))
    packaging { jniLibs.useLegacyPackaging = true }
    compileOptions {
        sourceCompatibility = JavaVersion.VERSION_17
        targetCompatibility = JavaVersion.VERSION_17
    }
}
kotlin { jvmToolchain(17) }
dependencies {
    implementation(files("libs/sherpa.aar"))
    implementation("androidx.work:work-runtime:2.10.1")
    testImplementation("junit:junit:4.13.2")
    androidTestImplementation("androidx.test:runner:1.6.2")
    androidTestImplementation("androidx.test:rules:1.6.1")
    androidTestImplementation("androidx.test.ext:junit:1.2.1")
}
