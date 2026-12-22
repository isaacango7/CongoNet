#!/bin/sh
set -eu
ROOT=$(CDPATH= cd -- "$(dirname -- "$0")/../.." && pwd)
OUT="$ROOT/dist/CongoChat.app"
TMP="$ROOT/dist/.congochat-mac-build"
mkdir -p "$TMP" "$OUT/Contents/MacOS" "$OUT/Contents/Resources" "$TMP/ModuleCache"
SDK=$(xcrun --sdk macosx --show-sdk-path)
for ARCH in x86_64 arm64; do
  swiftc -parse-as-library -module-cache-path "$TMP/ModuleCache" -sdk "$SDK" -target "$ARCH-apple-macos10.15" -framework SwiftUI -framework AppKit -framework WebKit \
    "$ROOT/desktop/congochat-mac/CongoChat.swift" -o "$TMP/CongoChat-$ARCH"
done
lipo -create "$TMP/CongoChat-x86_64" "$TMP/CongoChat-arm64" -output "$OUT/Contents/MacOS/CongoChat"
cp "$ROOT/desktop/congochat-mac/Info.plist" "$OUT/Contents/Info.plist"
codesign --force --deep --sign - "$OUT"
ditto -c -k --sequesterRsrc --keepParent "$OUT" "$ROOT/dist/CongoChat-mac.zip"
shasum -a 256 "$ROOT/dist/CongoChat-mac.zip" > "$ROOT/dist/CongoChat-mac.zip.sha256"
printf 'Créé : %s\n' "$ROOT/dist/CongoChat-mac.zip"
