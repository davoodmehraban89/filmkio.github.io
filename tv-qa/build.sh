#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")"
SDK="${ANDROID_SDK_ROOT:-${ANDROID_HOME:?Set ANDROID_HOME}}"
BT="$SDK/build-tools/35.0.0"
JAR="$SDK/platforms/android-35/android.jar"
mkdir -p out/classes out/dex
rm -f out/resources.zip out/unsigned.apk out/aligned.apk out/FilmKio-TV-QA.apk
"$BT/aapt2" compile --dir res -o out/resources.zip
"$BT/aapt2" link -I "$JAR" --manifest AndroidManifest.xml -o out/unsigned.apk out/resources.zip
javac --release 8 -cp "$JAR" -d out/classes $(find src -name '*.java')
jar cf out/classes.jar -C out/classes .
"$BT/d8" --min-api 23 --lib "$JAR" --output out/dex out/classes.jar
zip -j out/unsigned.apk out/dex/classes.dex
"$BT/zipalign" -f -p 4 out/unsigned.apk out/aligned.apk
if [[ ! -f out/debug.keystore ]]; then
  keytool -genkeypair -keystore out/debug.keystore -storepass android -keypass android -alias androiddebugkey -keyalg RSA -keysize 2048 -validity 10000 -dname "CN=FilmKio TV QA,O=QA,C=US"
fi
"$BT/apksigner" sign --ks out/debug.keystore --ks-pass pass:android --key-pass pass:android --out out/FilmKio-TV-QA.apk out/aligned.apk
"$BT/apksigner" verify --verbose out/FilmKio-TV-QA.apk
"$BT/aapt2" dump badging out/FilmKio-TV-QA.apk
sha256sum out/FilmKio-TV-QA.apk > out/FilmKio-TV-QA.apk.sha256
