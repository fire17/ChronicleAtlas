pluginManagement {
    repositories { google(); mavenCentral(); gradlePluginPortal() }
}
dependencyResolutionManagement {
    repositoriesMode.set(RepositoriesMode.FAIL_ON_PROJECT_REPOS)
    repositories {
        google()
        // Google's Maven Central mirror, restricted to the versions used by the test harness.
        // POM and JAR SHA-256 values are checked by gradle/verification-metadata.xml.
        maven {
            name = "GoogleCloudCentralTestMirror"
            url = uri("https://maven-central.storage-download.googleapis.com/maven2/")
            content {
                includeVersion("junit","junit","4.13.2")
                includeVersion("org.hamcrest","hamcrest-core","1.3")
                includeVersion("org.hamcrest","hamcrest-parent","1.3")
            }
        }
        mavenCentral()
    }
}
rootProject.name = "ChronicleAtlas"
include(":app")
