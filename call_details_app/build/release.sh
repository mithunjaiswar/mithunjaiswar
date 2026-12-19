#!/usr/bin/env bash
# Builds a signed APK and publishes it to the backend's public folder together
# with app/version.json, which is what the in-app updater reads. Deploying the
# backend afterwards (npx vercel --prod from backend/) makes it live.
#
#   ANDROID_HOME=... KEYSTORE=... KEY_ALIAS=... KS_PASS=... build/release.sh "What changed, one line"
#
# Bump versionCode and versionName in app/AndroidManifest.xml first.
set -euo pipefail
ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
NOTES="${1:-}"
CODE=$(grep -o 'android:versionCode="[0-9]*"' "$ROOT/app/AndroidManifest.xml" | grep -o '[0-9]*')
NAME=$(grep -o 'android:versionName="[^"]*"' "$ROOT/app/AndroidManifest.xml" | sed 's/.*="\(.*\)"/\1/')
PUB="$ROOT/backend/public"
PREV=$(sed -n 's/.*"version_code": *\([0-9]*\).*/\1/p' "$PUB/app/version.json" 2>/dev/null || echo 0)
if [ "${PREV:-0}" -ge "$CODE" ]; then
  echo "versionCode $CODE is not above the published $PREV: bump it in AndroidManifest.xml"; exit 1
fi
bash "$ROOT/build/build.sh"
APK="call-details-logs-v$NAME.apk"
cp "$ROOT/out/call-details-logs.apk" "$PUB/$APK"
SHA=$(sha256sum "$PUB/$APK" | cut -d' ' -f1)
SIZE=$(stat -c %s "$PUB/$APK")
mkdir -p "$PUB/app"
node -e 'const [c,n,u,s,z,t]=process.argv.slice(1);process.stdout.write(JSON.stringify({version_code:+c,version_name:n,apk_url:u,sha256:s,size:+z,notes:t,published_at:new Date().toISOString()},null,2)+"\n")' \
  "$CODE" "$NAME" "/$APK" "$SHA" "$SIZE" "$NOTES" > "$PUB/app/version.json"
cat "$PUB/app/version.json"
