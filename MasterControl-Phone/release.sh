#!/bin/sh
# Build the signed APK and put it in a checkout of the updates repository (PAAOPAO17/MCASD). Raise versionCode in app/build.gradle first.
# MC_KEYS=<folder with key.properties and the key> ANDROID_HOME=<sdk> GRADLE=<gradle 8.7> sh release.sh <MCASD folder>
set -e
cd "$(dirname "$0")"; out=$1
"${GRADLE:-gradle}" --no-daemon -q testDebugUnitTest assembleRelease
code=$(sed -n "s/.*versionCode \([0-9]*\).*/\1/p" app/build.gradle); name=$(sed -n "s/.*versionName '\(.*\)'.*/\1/p" app/build.gradle)
rm -f "$out"/MasterControl-*.apk; f=MasterControl-$name.apk; cp app/build/outputs/apk/release/app-release.apk "$out/$f"
printf '{"code": %s, "name": "%s", "file": "%s", "sha256": "%s"}\n' "$code" "$name" "$f" "$(sha256sum "$out/$f" | cut -d' ' -f1)" > "$out/version.json"
cat "$out/version.json"
