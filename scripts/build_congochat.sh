#!/bin/sh
set -eu
ROOT=$(CDPATH= cd -- "$(dirname -- "$0")/.." && pwd)
cd "$ROOT"
PKI_DIR="${WANET_PKI:-$HOME/CongoNetPKI}"
cp "$PKI_DIR/congonet-ca.crt" mobile/congochat/app/src/main/res/raw/wanet_ca.crt
cd mobile/congochat
./gradlew :app:assembleDebug :app:lintDebug --offline --console=plain
cd "$ROOT"
mkdir -p dist
cp mobile/congochat/app/build/outputs/apk/debug/app-debug.apk dist/CongoChat.apk
shasum -a 256 dist/CongoChat.apk > dist/CongoChat.apk.sha256
printf 'APK : %s/dist/CongoChat.apk\n' "$ROOT"
