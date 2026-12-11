PhoneDeck-Phone  -  the Android app (launcher + deck viewer)
============================================================
Build the APK with Android Studio:
 1. Install Android Studio: https://developer.android.com/studio
 2. File > Open > choose THIS folder (PhoneDeck-Phone). Click "Trust Project".
 3. Wait for "Gradle sync" to finish (the first time it downloads parts of the Android SDK).
    If it asks to install "Android SDK Platform 34" or accept licenses, click Install / Accept.
 4. Menu: Build > Build Bundle(s) / APK(s) > Build APK(s).
 5. Done. The file PhoneDeck-Phone.apk appears in THIS folder (also under app/build/outputs/apk/debug/).

Put the APK on the phone:
 - Easiest: copy PhoneDeck-Phone.apk next to PhoneDeck.exe on the PC. It is installed automatically when the phone is plugged in.
 - Or:  adb install -r PhoneDeck-Phone.apk
Then press Home on the phone and choose PhoneDeck > Always, to use it as your launcher.
