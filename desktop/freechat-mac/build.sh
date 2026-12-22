#!/bin/sh
set -eu
ROOT=$(CDPATH= cd -- "$(dirname -- "$0")/../.." && pwd)
OUT="$ROOT/dist/FreeChat.app"
TMP="$ROOT/dist/.freechat-mac-build"
mkdir -p "$TMP" "$OUT/Contents/MacOS" "$OUT/Contents/Resources" "$TMP/ModuleCache"
SDK=$(xcrun --sdk macosx --show-sdk-path)
for ARCH in x86_64 arm64; do
  swiftc -parse-as-library -module-cache-path "$TMP/ModuleCache" -sdk "$SDK" -target "$ARCH-apple-macos10.15" -framework SwiftUI -framework AppKit -framework WebKit \
    "$ROOT/desktop/freechat-mac/FreeChat.swift" -o "$TMP/FreeChat-$ARCH"
done
lipo -create "$TMP/FreeChat-x86_64" "$TMP/FreeChat-arm64" -output "$OUT/Contents/MacOS/FreeChat"
cp "$ROOT/desktop/freechat-mac/Info.plist" "$OUT/Contents/Info.plist"
codesign --force --deep --sign - "$OUT"
ditto -c -k --sequesterRsrc --keepParent "$OUT" "$ROOT/dist/FreeChat-mac.zip"
shasum -a 256 "$ROOT/dist/FreeChat-mac.zip" > "$ROOT/dist/FreeChat-mac.zip.sha256"
printf 'Créé : %s\n' "$ROOT/dist/FreeChat-mac.zip"
