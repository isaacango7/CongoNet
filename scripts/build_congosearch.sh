#!/bin/sh
# Construit le navigateur Android CongoSearch sans Gradle :
#   aapt2 (ressources) → javac → D8 (classes.dex) → zipalign → apksigner
# et dépose dans dist/ : CongoSearch.apk, CongoSearch.apk.sha256, CongoSearch.version.
#
#   sh scripts/build_congosearch.sh
#
# Le code commun aux applications CongoNet (mobile/common/src) est compilé avec celui du navigateur,
# et les bibliothèques de mobile/libs/*.jar sont embarquées.
#
# Chemins et réglages surchargeables par variables d'environnement :
#   ANDROID_BUILD_TOOLS   dossier contenant aapt2, zipalign, core-lambda-stubs.jar, lib/d8.jar et lib/apksigner.jar
#   ANDROID_JAR           android.jar de la plateforme de compilation
#   JAVA_HOME             JDK (javac, java, jar)
#   CONGO_PKI             dossier de l'autorité CongoNet (congonet-ca.crt)
#   CONGOSEARCH_KEYSTORE, CONGOSEARCH_KEY_ALIAS, CONGOSEARCH_KS_PASS, CONGOSEARCH_KEY_PASS   signature
#   CONGOSEARCH_VERSION_NAME, CONGOSEARCH_VERSION_CODE                                       version publiée
#   CONGOSEARCH_BUILD_DIR dossier de travail (par défaut : dist/.congosearch-build, vidé à chaque construction)
#   CONGOSEARCH_DEBUG=1   APK débogable (inspection des pages par chrome://inspect, run-as) — jamais pour diffuser
set -eu

ROOT=$(CDPATH= cd -- "$(dirname -- "$0")/.." && pwd)
APP="$ROOT/mobile/congosearch/app/src/main"
COMMON="$ROOT/mobile/common/src"
LIBS_DIR="$ROOT/mobile/libs"
DIST="$ROOT/dist"

VERSION_NAME="${CONGOSEARCH_VERSION_NAME:-1.0.0}"
VERSION_CODE="${CONGOSEARCH_VERSION_CODE:-1}"
MIN_SDK=28
TARGET_SDK=35

fail() {
    printf 'Erreur : %s\n' "$1" >&2
    exit 1
}

step() {
    printf '→ %s\n' "$1"
}

# ---------------------------------------------------------------- outils

# Outils du projet voisin par défaut, sinon ceux du SDK Android installé.
BUILD_TOOLS="${ANDROID_BUILD_TOOLS:-}"
if [ -z "$BUILD_TOOLS" ]; then
    for candidate in "$HOME/chatgln-saas/wanet-ai/tools/android/build-tools/android-16" "$HOME/Library/Android/sdk/build-tools/36.0.0"; do
        if [ -x "$candidate/aapt2" ]; then
            BUILD_TOOLS="$candidate"
            break
        fi
    done
fi
[ -n "$BUILD_TOOLS" ] || fail "outils de compilation Android introuvables. Indiquez ANDROID_BUILD_TOOLS=<dossier contenant aapt2, zipalign, core-lambda-stubs.jar, lib/d8.jar, lib/apksigner.jar>."

PLATFORM_JAR="${ANDROID_JAR:-}"
if [ -z "$PLATFORM_JAR" ]; then
    for candidate in "$HOME/chatgln-saas/wanet-ai/tools/android/platform/android-36/android.jar" "$HOME/Library/Android/sdk/platforms/android-36/android.jar"; do
        if [ -f "$candidate" ]; then
            PLATFORM_JAR="$candidate"
            break
        fi
    done
fi
[ -n "$PLATFORM_JAR" ] || fail "android.jar introuvable. Indiquez ANDROID_JAR=<sdk>/platforms/android-36/android.jar."

JDK="${JAVA_HOME:-}"
if [ -z "$JDK" ] && [ -x /Library/Java/JavaVirtualMachines/jdk-24.jdk/Contents/Home/bin/javac ]; then
    JDK=/Library/Java/JavaVirtualMachines/jdk-24.jdk/Contents/Home
fi
if [ -n "$JDK" ]; then
    JAVAC="$JDK/bin/javac"
    JAVA="$JDK/bin/java"
    JAR="$JDK/bin/jar"
else
    JAVAC=$(command -v javac || true)
    JAVA=$(command -v java || true)
    JAR=$(command -v jar || true)
fi

AAPT2="$BUILD_TOOLS/aapt2"
ZIPALIGN="$BUILD_TOOLS/zipalign"
D8_JAR="$BUILD_TOOLS/lib/d8.jar"
APKSIGNER_JAR="$BUILD_TOOLS/lib/apksigner.jar"
# javac a besoin de ces déclarations pour compiler les lambdas contre android.jar.
LAMBDA_STUBS="$BUILD_TOOLS/core-lambda-stubs.jar"

PKI_DIR="${CONGO_PKI:-$HOME/CongoNetPKI}"
CA="$PKI_DIR/congonet-ca.crt"
KEYSTORE="${CONGOSEARCH_KEYSTORE:-$HOME/.android/debug.keystore}"
KEY_ALIAS="${CONGOSEARCH_KEY_ALIAS:-androiddebugkey}"
# Les mots de passe passent par l'environnement (apksigner « env: »), pas par la ligne de commande.
CONGOSEARCH_KS_PASS="${CONGOSEARCH_KS_PASS:-android}"
CONGOSEARCH_KEY_PASS="${CONGOSEARCH_KEY_PASS:-$CONGOSEARCH_KS_PASS}"
export CONGOSEARCH_KS_PASS CONGOSEARCH_KEY_PASS

[ -x "$AAPT2" ] || fail "aapt2 introuvable ou non exécutable : $AAPT2 (ANDROID_BUILD_TOOLS)."
[ -x "$ZIPALIGN" ] || fail "zipalign introuvable ou non exécutable : $ZIPALIGN (ANDROID_BUILD_TOOLS)."
[ -f "$D8_JAR" ] || fail "d8.jar introuvable : $D8_JAR (ANDROID_BUILD_TOOLS)."
[ -f "$APKSIGNER_JAR" ] || fail "apksigner.jar introuvable : $APKSIGNER_JAR (ANDROID_BUILD_TOOLS)."
[ -f "$LAMBDA_STUBS" ] || fail "core-lambda-stubs.jar introuvable : $LAMBDA_STUBS (ANDROID_BUILD_TOOLS)."
[ -f "$PLATFORM_JAR" ] || fail "android.jar introuvable : $PLATFORM_JAR (ANDROID_JAR)."
[ -n "$JAVAC" ] && [ -x "$JAVAC" ] || fail "javac introuvable : installez un JDK ou indiquez JAVA_HOME."
[ -n "$JAVA" ] && [ -x "$JAVA" ] || fail "java introuvable : installez un JDK ou indiquez JAVA_HOME."
[ -n "$JAR" ] && [ -x "$JAR" ] || fail "jar introuvable : il faut un JDK complet (JAVA_HOME)."
command -v zip >/dev/null 2>&1 || fail "la commande zip est introuvable."
[ -f "$CA" ] || fail "certificat de l'autorité CongoNet introuvable : $CA. Lancez scripts/setup_pki.py ou indiquez CONGO_PKI."
[ -f "$KEYSTORE" ] || fail "magasin de clés de signature introuvable : $KEYSTORE (CONGOSEARCH_KEYSTORE)."
[ -f "$APP/AndroidManifest.xml" ] || fail "sources de l'application introuvables : $APP."
[ -f "$COMMON/cd/congo/net/CongoNet.java" ] || fail "code commun CongoNet introuvable : $COMMON."

# apksigner charge une bibliothèque native : les JDK récents demandent qu'on l'autorise, sous peine d'avertissements.
NATIVE_ACCESS=""
if "$JAVA" --enable-native-access=ALL-UNNAMED -version >/dev/null 2>&1; then
    NATIVE_ACCESS="--enable-native-access=ALL-UNNAMED"
fi

# ---------------------------------------------------------------- dossier de travail

WORK="${CONGOSEARCH_BUILD_DIR:-$DIST/.congosearch-build}"
rm -rf "$WORK"
mkdir -p "$WORK/gen" "$WORK/classes" "$WORK/dex"
trap 'exit 1' INT TERM

# ---------------------------------------------------------------- construction

step "Autorité CongoNet → res/raw/congonet_ca.crt"
mkdir -p "$APP/res/raw"
cp "$CA" "$APP/res/raw/congonet_ca.crt"

step "Ressources (aapt2)"
"$AAPT2" compile --dir "$APP/res" -o "$WORK/res.zip"
DEBUG_FLAG=""
if [ "${CONGOSEARCH_DEBUG:-0}" = 1 ]; then
    DEBUG_FLAG="--debug-mode"
fi
# -0 .arsc : Android 11+ refuse d'installer une application dont resources.arsc est compressé.
# shellcheck disable=SC2086
"$AAPT2" link -o "$WORK/base.apk" -I "$PLATFORM_JAR" \
    --manifest "$APP/AndroidManifest.xml" \
    --java "$WORK/gen" \
    --min-sdk-version "$MIN_SDK" --target-sdk-version "$TARGET_SDK" \
    --version-code "$VERSION_CODE" --version-name "$VERSION_NAME" \
    -0 .arsc $DEBUG_FLAG \
    "$WORK/res.zip"

step "Code Java (javac)"
# Bibliothèques fournies (AndroidX WebKit pour le relais CongoNet) : sur le chemin de classes, puis dans le dex.
: > "$WORK/libs.txt"
if [ -d "$LIBS_DIR" ]; then
    find "$LIBS_DIR" -name '*.jar' | sort > "$WORK/libs.txt"
fi
CLASSPATH_LIBS=$(tr '\n' ':' < "$WORK/libs.txt")
find "$APP/java" "$COMMON" "$WORK/gen" -name '*.java' > "$WORK/sources.txt"
"$JAVAC" -source 8 -target 8 -Xlint:-options -encoding UTF-8 -proc:none \
    -bootclasspath "$PLATFORM_JAR:$LAMBDA_STUBS" -classpath "$CLASSPATH_LIBS" \
    -d "$WORK/classes" "@$WORK/sources.txt"

step "classes.dex (D8)"
"$JAR" cf "$WORK/classes.jar" -C "$WORK/classes" .
# shellcheck disable=SC2046
"$JAVA" -cp "$D8_JAR" com.android.tools.r8.D8 --release --min-api "$MIN_SDK" \
    --lib "$PLATFORM_JAR" --output "$WORK/dex" "$WORK/classes.jar" $(cat "$WORK/libs.txt")
(cd "$WORK/dex" && zip -q -X "$WORK/base.apk" classes*.dex)

step "Alignement et signature"
"$ZIPALIGN" -f -p 4 "$WORK/base.apk" "$WORK/aligned.apk"
# shellcheck disable=SC2086
"$JAVA" $NATIVE_ACCESS -jar "$APKSIGNER_JAR" sign \
    --ks "$KEYSTORE" --ks-key-alias "$KEY_ALIAS" \
    --ks-pass env:CONGOSEARCH_KS_PASS --key-pass env:CONGOSEARCH_KEY_PASS \
    --min-sdk-version "$MIN_SDK" --v4-signing-enabled false \
    --out "$WORK/CongoSearch.apk" "$WORK/aligned.apk"

step "Vérification"
"$ZIPALIGN" -c 4 "$WORK/CongoSearch.apk" || fail "l'APK n'est pas aligné."
# shellcheck disable=SC2086
"$JAVA" $NATIVE_ACCESS -jar "$APKSIGNER_JAR" verify --min-sdk-version "$MIN_SDK" "$WORK/CongoSearch.apk" \
    || fail "apksigner refuse la signature de l'APK."
BADGING=$("$AAPT2" dump badging "$WORK/CongoSearch.apk")
printf '%s\n' "$BADGING" | grep -q "^package: name='cd.congo.search' versionCode='$VERSION_CODE' versionName='$VERSION_NAME'" \
    || fail "l'APK ne porte pas l'identité attendue (cd.congo.search $VERSION_NAME / $VERSION_CODE)."

# ---------------------------------------------------------------- livraison

mkdir -p "$DIST"
cp "$WORK/CongoSearch.apk" "$DIST/CongoSearch.apk"
if command -v shasum >/dev/null 2>&1; then
    (cd "$DIST" && shasum -a 256 CongoSearch.apk > CongoSearch.apk.sha256)
elif command -v sha256sum >/dev/null 2>&1; then
    (cd "$DIST" && sha256sum CongoSearch.apk > CongoSearch.apk.sha256)
else
    fail "ni shasum ni sha256sum : empreinte de l'APK impossible à calculer."
fi
printf '%s\n' "$VERSION_NAME" > "$DIST/CongoSearch.version"

printf '%s\n' "$BADGING" | grep -E "^(package:|minSdkVersion:|sdkVersion:|targetSdkVersion:|application-label:)" || true
printf 'APK        : %s\n' "$DIST/CongoSearch.apk"
printf 'Empreinte  : %s\n' "$(cat "$DIST/CongoSearch.apk.sha256")"
printf 'Version    : %s (code %s)\n' "$VERSION_NAME" "$VERSION_CODE"
