#!/bin/sh
set -eu
ROOT=$(CDPATH= cd -- "$(dirname -- "$0")/.." && pwd)
cd "$ROOT"
PKI_DIR="${WANET_PKI:-$HOME/WanetLinkPKI}"
cp "$PKI_DIR/wanetlink-ca.crt" mobile/freechat/app/src/main/res/raw/wanet_ca.crt
cd mobile/freechat
./gradlew :app:assembleDebug :app:lintDebug --offline --console=plain
cd "$ROOT"
mkdir -p dist
cp mobile/freechat/app/build/outputs/apk/debug/app-debug.apk dist/FreeChat.apk
shasum -a 256 dist/FreeChat.apk > dist/FreeChat.apk.sha256
printf 'APK : %s/dist/FreeChat.apk\n' "$ROOT"
