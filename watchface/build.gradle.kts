plugins {
    alias(libs.plugins.android.application)
}

// Watch Face Format: 코드 없는 리소스 전용 APK
android {
    namespace = "com.astartes.voxterminal.watchface"
    compileSdk {
        version = release(37) { minorApiLevel = 2 }
    }

    defaultConfig {
        applicationId = "com.astartes.voxterminal.watchface"
        minSdk = 33 // WFF는 Wear OS 4+
        targetSdk = 36
        versionCode = 1
        versionName = "0.1.0"
    }
    buildTypes {
        release {
            isMinifyEnabled = false
            signingConfig = signingConfigs.getByName("debug")
        }
    }
}
