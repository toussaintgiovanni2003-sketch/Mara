#!/usr/bin/env bash
set -euo pipefail

project=$(cd "$(dirname "$0")/.." && pwd)
: "${ANDROID_JAR:?Set ANDROID_JAR to the Android API 35 android.jar}"
: "${ANDROID_BUILD_TOOLS:?Set ANDROID_BUILD_TOOLS to Android Build Tools 35.0.0}"
: "${MARA_ANDROID_KEYSTORE:?Set MARA_ANDROID_KEYSTORE to a local debug signing keystore}"
: "${MARA_ANDROID_KEY_PASSWORD:?Set MARA_ANDROID_KEY_PASSWORD in the environment}"
output=$(realpath -m "${1:-$project/android/build/MaRa-Practice.apk}")
python=${MARA_PYTHON:-python3.11}
work=$(mktemp -d)
trap 'rm -rf "$work"' EXIT
mkdir -p "$work/classes" "$work/dex" "$work/assets" "$(dirname "$output")"

cd "$project"
"$python" -m android.export_model > "$work/assets/advisory-model.json"
mapfile -t sources < <(find android/src -name '*.java' -type f | sort)
javac --release 8 -classpath "$ANDROID_JAR" -d "$work/classes" "${sources[@]}"
jar --create --file "$work/classes.jar" -C "$work/classes" .
"$ANDROID_BUILD_TOOLS/d8" --min-api 26 --lib "$ANDROID_JAR" --output "$work/dex" "$work/classes.jar"
"$ANDROID_BUILD_TOOLS/aapt2" link -I "$ANDROID_JAR" --manifest android/AndroidManifest.xml \
    -A "$work/assets" -o "$work/unsigned.apk"
jar --update --file "$work/unsigned.apk" -C "$work/dex" classes.dex
"$ANDROID_BUILD_TOOLS/zipalign" -f -p 4 "$work/unsigned.apk" "$work/aligned.apk"
"$ANDROID_BUILD_TOOLS/apksigner" sign --ks "$MARA_ANDROID_KEYSTORE" \
    --ks-pass env:MARA_ANDROID_KEY_PASSWORD --out "$output" "$work/aligned.apk"
"$ANDROID_BUILD_TOOLS/apksigner" verify "$output"
"$ANDROID_BUILD_TOOLS/zipalign" -c -p 4 "$output"
printf '%s\n' "$output"
