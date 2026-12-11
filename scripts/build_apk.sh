#!/usr/bin/env bash
# Build the Android APK from the phone app in docs/ (Capacitor). Run by
# .github/workflows/apk.yml on GitHub's machines; nothing to install on a phone.
#
#   scripts/build_apk.sh <build-number>     -> android-app/porsa.apk (signed)
#
# Signing: Android only installs an UPDATE if it is signed with the same key as
# the installed app. The key is made once and kept on the release `app-latest`
# as signing-key.enc, encrypted with the APK_KEY_PASSWORD secret (or, until that
# secret exists, a weaker built-in password). Adding the secret later keeps the
# SAME key: the file is just re-encrypted.
set -euo pipefail
BUILD="${1:?build number}"
TAG="app-latest"
REPO="${GITHUB_REPOSITORY:-ahcrazy20-tech/Porsa}"
FALLBACK_PASS="porsa-${REPO}-signing"          # public: only used until the secret is added
PASS="${APK_KEY_PASSWORD:-$FALLBACK_PASS}"
export PASS
cd "$(dirname "$0")/../android-app"

# 1. web files -> www (the app's build number goes into js/version.js)
rm -rf www && cp -r ../docs www
rm -f www/data/README.md
echo "export const BUILD = \"${BUILD}\";" > www/js/version.js

# 2. Android project (generated fresh every build, not kept in git)
npm ci --no-audit --no-fund
rm -rf android
npx cap add android
npx cap sync android

# 2b. native code: in-app updater plugin (android-app/native/*.java)
PKG_DIR=android/app/src/main/java/io/github/ahcrazy20tech/porsa
mkdir -p "$PKG_DIR"
find android/app/src/main/java -name MainActivity.java -delete
cp native/*.java "$PKG_DIR/"
MANIFEST=android/app/src/main/AndroidManifest.xml
grep -q REQUEST_INSTALL_PACKAGES "$MANIFEST" || \
  sed -i 's#<uses-permission android:name="android.permission.INTERNET" />#&\n    <uses-permission android:name="android.permission.REQUEST_INSTALL_PACKAGES" />#' "$MANIFEST"
grep -q REQUEST_INSTALL_PACKAGES "$MANIFEST"

# 3. icon: our PNG at every density (drop the default adaptive Capacitor icon)
command -v convert >/dev/null || sudo apt-get install -y -q imagemagick
RES=android/app/src/main/res
rm -rf "$RES/mipmap-anydpi-v26"
for d in mdpi:48 hdpi:72 xhdpi:96 xxhdpi:144 xxxhdpi:192; do
  dir="$RES/mipmap-${d%%:*}"; px="${d##*:}"
  for f in ic_launcher ic_launcher_round ic_launcher_foreground; do
    convert ../docs/icons/icon-512.png -resize "${px}x${px}" "$dir/$f.png"
  done
done

# 4. version shown in Android settings
sed -i -E "s/versionCode [0-9]+/versionCode ${BUILD}/; s/versionName \"[^\"]*\"/versionName \"1.${BUILD}\"/" android/app/build.gradle

# 5. build an unsigned release APK
(cd android && ./gradlew --no-daemon -q assembleRelease)
UNSIGNED=android/app/build/outputs/apk/release/app-release-unsigned.apk

# 6. signing key: download, or create once
KEY=/tmp/porsa-release.jks
rm -f "$KEY" /tmp/signing-key.enc
if gh release download "$TAG" -R "$REPO" -p signing-key.enc -D /tmp --clobber 2>/dev/null; then
  if openssl enc -d -aes-256-cbc -pbkdf2 -iter 200000 -pass env:PASS -in /tmp/signing-key.enc -out "$KEY" 2>/dev/null; then
    echo "Signing key loaded"
  elif [ -n "${APK_KEY_PASSWORD:-}" ] && FALLBACK_PASS="$FALLBACK_PASS" openssl enc -d -aes-256-cbc -pbkdf2 -iter 200000 \
        -pass env:FALLBACK_PASS -in /tmp/signing-key.enc -out "$KEY" 2>/dev/null; then
    echo "Signing key loaded; re-encrypting it with the APK_KEY_PASSWORD secret"
    openssl enc -aes-256-cbc -pbkdf2 -iter 200000 -pass env:PASS -in "$KEY" -out /tmp/signing-key.enc
    gh release upload "$TAG" -R "$REPO" /tmp/signing-key.enc --clobber
  else
    echo "ERROR: signing-key.enc exists but the password does not open it." >&2
    echo "If you changed APK_KEY_PASSWORD, put the old value back." >&2
    exit 1
  fi
else
  echo "No signing key yet: creating one (only happens once)"
  keytool -genkeypair -keystore "$KEY" -storepass "$PASS" -keypass "$PASS" -alias porsa \
    -keyalg RSA -keysize 4096 -validity 20000 -dname "CN=Porsa, O=Personal, C=EG" -noprompt
  openssl enc -aes-256-cbc -pbkdf2 -iter 200000 -pass env:PASS -in "$KEY" -out /tmp/signing-key.enc
  gh release view "$TAG" -R "$REPO" >/dev/null 2>&1 || \
    gh release create "$TAG" -R "$REPO" --target main --title "Porsa app (latest APK)" \
      --notes "Phone app. Download porsa.apk and install it." --latest=false
  gh release upload "$TAG" -R "$REPO" /tmp/signing-key.enc --clobber
fi
export PASS

# 7. align + sign
BT="$(ls -d "$ANDROID_HOME"/build-tools/* | sort -V | tail -1)"
"$BT/zipalign" -f -p 4 "$UNSIGNED" /tmp/aligned.apk
"$BT/apksigner" sign --ks "$KEY" --ks-pass env:PASS --key-pass env:PASS --ks-key-alias porsa --out porsa.apk /tmp/aligned.apk
"$BT/apksigner" verify --print-certs porsa.apk | head -3
rm -f "$KEY"
ls -la porsa.apk
