#!/usr/bin/env bash
# Builds the WhatsApp call test APK (separate package com.calldetails.watest, so it
# never touches the agents' Call Details app). Same no-Gradle steps as ../build/build.sh.
# Needs ANDROID_HOME. Signs with KEYSTORE/KEY_ALIAS/KS_PASS when given, else a debug key.
set -euo pipefail
ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
SDK="${ANDROID_HOME:?set ANDROID_HOME}"
BT="$SDK/build-tools/35.0.0"
JAR="$SDK/platforms/android-34/android.jar"
WORK="$ROOT/work"; OUT="$ROOT/out"
rm -rf "$WORK"; mkdir -p "$WORK/classes" "$WORK/dex" "$OUT"
"$BT/aapt2" link -o "$WORK/base.apk" -I "$JAR" --manifest "$ROOT/AndroidManifest.xml" \
  --min-sdk-version 26 --target-sdk-version 34
find "$ROOT/src" -name "*.java" > "$WORK/sources.txt"
javac -encoding UTF-8 -nowarn --release 8 -classpath "$JAR" -d "$WORK/classes" "@$WORK/sources.txt"
( cd "$WORK/classes" && jar cf "$WORK/classes.jar" . )
"$BT/d8" --release --min-api 26 --lib "$JAR" --output "$WORK/dex" "$WORK/classes.jar"
cp "$WORK/base.apk" "$WORK/unaligned.apk"
( cd "$WORK/dex" && zip -q "$WORK/unaligned.apk" classes.dex )
"$BT/zipalign" -p -f 4 "$WORK/unaligned.apk" "$WORK/aligned.apk"
if [ -n "${KEYSTORE:-}" ]; then
  export KS_PASS
  "$BT/apksigner" sign --ks "$KEYSTORE" --ks-key-alias "${KEY_ALIAS:?}" --ks-pass env:KS_PASS \
    --key-pass env:KS_PASS --out "$OUT/wa-call-test.apk" "$WORK/aligned.apk"
else
  KS="$WORK/debug.keystore"
  keytool -genkeypair -keystore "$KS" -storepass android -keypass android -alias test \
    -keyalg RSA -keysize 2048 -validity 3650 -dname "CN=WA Call Test" >/dev/null 2>&1
  "$BT/apksigner" sign --ks "$KS" --ks-key-alias test --ks-pass pass:android --key-pass pass:android \
    --out "$OUT/wa-call-test.apk" "$WORK/aligned.apk"
fi
"$BT/apksigner" verify "$OUT/wa-call-test.apk" && ls -la "$OUT/wa-call-test.apk"
