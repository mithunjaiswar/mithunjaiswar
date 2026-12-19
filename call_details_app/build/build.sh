#!/usr/bin/env bash
# Builds the APK without Gradle on Linux: aapt2 -> javac -> d8 -> zipalign -> apksigner.
# Needs ANDROID_HOME (build-tools 35.0.0, platforms/android-34) and KEYSTORE.
# From v5 the release key is KEYSTORE with KEY_ALIAS and KS_PASS (never commit
# either). Every update must be signed with the same key, or Android refuses it.
set -euo pipefail
export KS_PASS
ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
SDK="${ANDROID_HOME:?set ANDROID_HOME}"
BT="$SDK/build-tools/35.0.0"
ANDROID_JAR="$SDK/platforms/android-34/android.jar"
KEYSTORE="${KEYSTORE:-$ROOT/build/debug.keystore}"
KEY_ALIAS="${KEY_ALIAS:-androiddebugkey}"; KS_PASS="${KS_PASS:-android}"
OUT="$ROOT/out"; WORK="$ROOT/build/work"
rm -rf "$WORK"; mkdir -p "$WORK/gen" "$WORK/classes" "$WORK/dex" "$OUT"
"$BT/aapt2" compile --dir "$ROOT/app/res" -o "$WORK/res.zip"
"$BT/aapt2" link -o "$WORK/base.apk" -I "$ANDROID_JAR" --manifest "$ROOT/app/AndroidManifest.xml" \
  --java "$WORK/gen" --min-sdk-version 21 --target-sdk-version 34 --auto-add-overlay "$WORK/res.zip"
find "$ROOT/app/src" "$WORK/gen" -name "*.java" > "$WORK/sources.txt"
javac -encoding UTF-8 -nowarn --release 8 -classpath "$ANDROID_JAR" -d "$WORK/classes" "@$WORK/sources.txt" 2>&1 | grep -v "^Picked up" || true
[ -n "$(find "$WORK/classes" -name '*.class' | head -1)" ] || { echo "javac failed"; exit 1; }
( cd "$WORK/classes" && jar cf "$WORK/classes.jar" . ); "$BT/d8" --release --min-api 21 --lib "$ANDROID_JAR" --output "$WORK/dex" "$WORK/classes.jar" 2>&1 | grep -v "^Picked up" || true
cp "$WORK/base.apk" "$WORK/unaligned.apk"
( cd "$WORK/dex" && zip -q "$WORK/unaligned.apk" classes.dex )
"$BT/zipalign" -p -f 4 "$WORK/unaligned.apk" "$WORK/aligned.apk"
"$BT/apksigner" sign --ks "$KEYSTORE" --ks-key-alias "$KEY_ALIAS" --ks-pass env:KS_PASS --key-pass env:KS_PASS \
  --out "$OUT/call-details-logs.apk" "$WORK/aligned.apk" 2>&1 | grep -v "^Picked up" || true
"$BT/apksigner" verify --print-certs "$OUT/call-details-logs.apk" 2>&1 | grep "SHA-256"
ls -la "$OUT/call-details-logs.apk"
