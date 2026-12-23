#!/bin/sh
set -eu
ROOT=$(CDPATH= cd -- "$(dirname -- "$0")/../.." && pwd)
OUT="$ROOT/dist/CongoChat.app"
TMP="$ROOT/dist/.congochat-mac-build"
rm -rf "$OUT"
mkdir -p "$TMP" "$OUT/Contents/MacOS" "$OUT/Contents/Resources" "$TMP/ModuleCache"
SDK=$(xcrun --sdk macosx --show-sdk-path)
for ARCH in x86_64 arm64; do
  swiftc -parse-as-library -module-cache-path "$TMP/ModuleCache" -sdk "$SDK" -target "$ARCH-apple-macos12.0" -framework SwiftUI -framework AppKit -framework WebKit \
    "$ROOT/desktop/congochat-mac/CongoChat.swift" -o "$TMP/CongoChat-$ARCH"
done
lipo -create "$TMP/CongoChat-x86_64" "$TMP/CongoChat-arm64" -output "$OUT/Contents/MacOS/CongoChat"
cp "$ROOT/desktop/congochat-mac/Info.plist" "$OUT/Contents/Info.plist"
cp "$ROOT/desktop/congochat-mac/CongoChat.icns" "$OUT/Contents/Resources/CongoChat.icns"
codesign --force --deep --sign - "$OUT"
ditto -c -k --sequesterRsrc --keepParent "$OUT" "$ROOT/dist/CongoChat-mac.zip"
(cd "$ROOT/dist" && shasum -a 256 CongoChat-mac.zip > CongoChat-mac.zip.sha256)
printf 'Créé : %s\n' "$ROOT/dist/CongoChat-mac.zip"
