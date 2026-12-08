# MaRa Practice for Android

This standalone Android practice build runs on Android 8.0 or later. It records Safe, Need Help and SOS check-ins in on-device SQLite and displays suggestions from MaRa’s synthetic classifier. It requests no Internet, Bluetooth or location permissions. It uses no server and needs no browser login. The phone is the only place its reports are stored.

The Android app is a one-device practice demo. The signed peer simulator is a separate Python component. Household enrollment screens, radio delivery and cross-device history are future work. See the [Android UI prompt](UI_PROMPT.md) and [transport plan](../TRANSPORT_PLAN.md).

## Build a debug APK

Use JDK 17 or later, Android Platform API 35, Android Build Tools 35.0.0 and MaRa’s Python 3.11 environment. Set the paths for the platform and build tools and supply a local debug keystore. Keep the keystore and password outside version control. Preserve the same debug signing key for upgrades of a test install.

```sh
export ANDROID_JAR=/path/to/android-sdk/platforms/android-35/android.jar
export ANDROID_BUILD_TOOLS=/path/to/android-sdk/build-tools/35.0.0
export MARA_PYTHON="$PWD/.venv/bin/python"
export MARA_ANDROID_KEYSTORE=/path/to/local-debug.keystore
# Supply MARA_ANDROID_KEY_PASSWORD from your local environment.
android/build-apk.sh
```

The build exports MaRa's Python model counts into the APK, verifies the APK signature and checks its alignment. The default output is `android/build/MaRa-Practice.apk`.

On a test phone, install the APK and open **MaRa Practice**. Enter a synthetic Need Help check-in with “Need bottled water and food supplies.” Check that **AI suggestion · Supplies** appears. Close and reopen the app to confirm history persists. Run the same check with airplane mode enabled.

Use this APK for synthetic tests only. The package is signed for testing. An app store release needs a separate signing and distribution process.
