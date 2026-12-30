Master Control  -  the Android app for your daily phone
=======================================================
It opens the same Master Control your PC already serves. Nothing on the PC changes, and the web app keeps working next to it.

You don't need to build it: MasterControl-….apk is at github.com/PAAOPAO17/MCASD, and the app updates itself from there.

To build your own with Android Studio instead:
 1. Unzip this folder somewhere, for example Documents.
 2. File > Open > choose THIS folder (MasterControl-Phone). Click "Trust Project".
 3. Wait for "Gradle sync" to finish. If it asks to install "Android SDK Platform 34" or accept licenses, click Install / Accept.
 4. Menu: Build > Build Bundle(s) / APK(s) > Build APK(s).
 5. The APK is app/build/outputs/apk/debug/app-debug.apk. Or plug the phone in with USB debugging on and press Run.

First start on the phone:
 1. Turn Tailscale on.
 2. Enter the same https:// link you use in Chrome. Or in Chrome: Share > Master Control, and it is filled in.
 3. Tap "Register this phone" and enter your setup PIN, like a second phone. After that it opens with your fingerprint.

Good to know:
 - The PC's notifications come from this app: allow them when it asks. The browser's notifications then stop by themselves.
 - The address is kept only on the phone. It is not in this project, and neither is your PIN.
 - An app built on another computer has another signature: uninstall the old one before you install the new one.
