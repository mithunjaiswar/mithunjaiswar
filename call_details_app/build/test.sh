#!/usr/bin/env bash
# Desktop tests for the Android-free classes. Needs only a JDK.
set -euo pipefail
ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
OUT="$(mktemp -d)"
SRC="$ROOT/app/src/com/calldetails/app"
javac -nowarn -d "$OUT" "$SRC/CallRecord.java" "$SRC/CsvCore.java" "$SRC/Profile.java" "$SRC/SimInfo.java" "$SRC/Days.java" \
  "$SRC/WeekStats.java" "$SRC/UpdateInfo.java" "$ROOT"/tests/*.java 2>&1 | grep -v "^Picked up" || true
for t in "$ROOT"/tests/*.java; do java -cp "$OUT" "$(basename "$t" .java)" 2>&1 | grep -v "^Picked up"; done
rm -rf "$OUT"
