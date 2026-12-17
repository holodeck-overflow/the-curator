// The Curator for Android: the same Python curator and player page as the desktop app, run on the phone.
// The shared code (*.py, curator.html, certs/) stays at the repository root; the build packs it in
// (copySharedCode), so there is only one copy of it.
plugins {
    id("com.android.application")
    id("org.jetbrains.kotlin.android")
    id("com.chaquo.python")
}

val curatorVersion: String = (findProperty("curatorVersion") as String?) ?: "2026.12.17.1"
val versionParts = Regex("\\d+").findAll(curatorVersion).map { it.value.toInt() }.toList()
// 2026.12.17.1 -> 26121701: each release numbers higher than the last, so it installs over it
val curatorCode = versionParts.let { p -> ((p.getOrElse(0) { 0 } % 100) * 1_000_000) + (p.getOrElse(1) { 0 } * 10_000) +
        (p.getOrElse(2) { 0 } * 100) + p.getOrElse(3) { 0 } }

android {
    namespace = "io.github.holodeckoverflow.curator"
    compileSdk = 35

    defaultConfig {
        applicationId = "io.github.holodeckoverflow.curator"
        minSdk = 26
        targetSdk = 35
        versionCode = curatorCode
        versionName = curatorVersion
        ndk { abiFilters += listOf("arm64-v8a", "x86_64") }
    }

    signingConfigs {
        create("release") {
            val ks = System.getenv("CURATOR_KEYSTORE")
            if (ks != null && file(ks).exists()) {
                storeFile = file(ks)
                storePassword = System.getenv("CURATOR_KEYSTORE_PASSWORD")
                keyAlias = System.getenv("CURATOR_KEY_ALIAS") ?: "curator"
                keyPassword = System.getenv("CURATOR_KEY_PASSWORD") ?: System.getenv("CURATOR_KEYSTORE_PASSWORD")
            }
        }
    }
    buildTypes {
        release {
            isMinifyEnabled = false
            val rel = signingConfigs.getByName("release")
            signingConfig = if (rel.storeFile != null) rel else signingConfigs.getByName("debug")
        }
    }
    compileOptions {
        sourceCompatibility = JavaVersion.VERSION_17
        targetCompatibility = JavaVersion.VERSION_17
    }
    kotlinOptions { jvmTarget = "17" }
}

chaquopy {
    defaultConfig {
        version = "3.12"
        pip {
            install("yt-dlp")
        }
    }
}

// Bring the shared code in from the repository root before each build. It ships as app assets; on first run
// (and after each update) the app copies it to its own folder and runs it from there.
val copySharedCode by tasks.registering(Sync::class) {
    from(rootProject.file("..")) {
        include("*.py", "curator.html", "certs/**")
    }
    into(layout.buildDirectory.dir("generated/curator-assets/curator"))
}
android.sourceSets.getByName("main").assets.srcDir(layout.buildDirectory.dir("generated/curator-assets"))
tasks.named("preBuild") { dependsOn(copySharedCode) }

dependencies {
    implementation("androidx.core:core-ktx:1.13.1")
    implementation("androidx.appcompat:appcompat:1.7.0")
    implementation("androidx.webkit:webkit:1.12.1")
}
