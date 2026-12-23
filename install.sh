#!/usr/bin/env bash
# Installation complète de CongoNet en une commande :
#   curl -fsSL https://raw.githubusercontent.com/isaacango7/CongoNet/main/install.sh | bash
#
# Réglages facultatifs (variables d'environnement) :
#   WANET_DIR   dossier d'installation (défaut : ~/CongoNet)
#   WANET_PKI   dossier des certificats (défaut : ~/CongoNetPKI)
#   WANET_PKI_FROM, WANET_PKI_CODE   adresse et code du serveur d'origine, pour
#               reprendre ses certificats : les applications déjà installées
#               fonctionnent alors sans autre réglage. Sur le serveur d'origine,
#               « ./wanet code » affiche la commande complète. Sans eux : de
#               nouveaux certificats sont créés.
set -euo pipefail

REPO="isaacango7/CongoNet"
BRANCH="main"
TARGET="${WANET_DIR:-$HOME/CongoNet}"
PYTHON_PKG="https://www.python.org/ftp/python/3.12.10/python-3.12.10-macos11.pkg"

step() { printf '\n==> %s\n' "$1"; }
fail() { printf '\nErreur : %s\n' "$1" >&2; exit 1; }

# Python 3.11 ou plus récent, où qu'il soit installé.
find_python() {
  local candidate
  for candidate in python3.13 python3.12 python3.11 python3 \
      /Library/Frameworks/Python.framework/Versions/3.12/bin/python3 \
      /opt/homebrew/bin/python3 /usr/local/bin/python3; do
    if command -v "$candidate" >/dev/null 2>&1 \
        && "$candidate" -c 'import sys, venv, ensurepip; sys.exit(0 if sys.version_info >= (3, 11) else 1)' 2>/dev/null; then
      command -v "$candidate"
      return 0
    fi
  done
  return 1
}

install_python() {
  case "$(uname -s)" in
    Darwin)
      if command -v brew >/dev/null 2>&1; then
        brew install python@3.12
      else
        local pkg; pkg="$(mktemp -d)/python.pkg"
        echo "Téléchargement de Python 3.12 depuis python.org…"
        curl -fL --progress-bar -o "$pkg" "$PYTHON_PKG"
        echo "Installation de Python (mot de passe de session demandé)…"
        sudo installer -pkg "$pkg" -target / </dev/tty
        rm -f "$pkg"
      fi
      ;;
    Linux)
      if command -v apt-get >/dev/null 2>&1; then
        sudo apt-get update -qq </dev/tty
        sudo apt-get install -y python3 python3-venv python3-pip git curl </dev/tty
      elif command -v dnf >/dev/null 2>&1; then
        sudo dnf install -y python3 python3-pip git curl </dev/tty
      else
        fail "installer Python 3.11 ou plus récent, puis relancer cette commande."
      fi
      ;;
    *) fail "système non pris en charge : $(uname -s). Utiliser macOS ou Linux." ;;
  esac
}

# Reprend les certificats du serveur d'origine quand c'est demandé (adresse,
# code ou fichier CongoNet-PKI.enc copié) et que cette machine n'en a pas
# encore. Un échec arrête l'installation : créer d'autres certificats à la
# place rendrait muettes les applications déjà installées.
import_pki() {
  .venv/bin/python scripts/pki_bundle.py import --check || return 0
  local code="${WANET_PKI_CODE:-}" tries=0 status
  while :; do
    if [ -z "$code" ]; then
      { : </dev/tty; } 2>/dev/null || fail "code des certificats absent. Sur le serveur d'origine, « ./wanet code » affiche la commande complète."
      printf 'Code des certificats du serveur d’origine (Entrée pour créer de nouveaux certificats) : ' >/dev/tty
      IFS= read -r code </dev/tty || code=""
      [ -n "$code" ] || return 0
    fi
    status=0
    WANET_PKI_CODE="$code" .venv/bin/python scripts/pki_bundle.py import || status=$?
    [ "$status" = 0 ] && return 0
    [ "$status" = 2 ] || fail "les certificats du serveur d'origine n'ont pas été repris. Corriger puis relancer la même commande."
    tries=$((tries + 1))
    if [ "$tries" -ge 3 ] || ! { : </dev/tty; } 2>/dev/null; then
      fail "code des certificats refusé. Sur le serveur d'origine, « ./wanet code » affiche la bonne commande ; la relancer ici."
    fi
    code=""
  done
}

step "CongoNet → $TARGET"

# 1. Code source : git si disponible, sinon archive.
if [ -f "$TARGET/wanet_web.py" ] && [ ! -d "$TARGET/.git" ]; then
  echo "Dossier déjà présent sans dépôt git : le code existant est conservé tel quel."
elif [ -d "$TARGET/.git" ]; then
  step "Mise à jour du code"
  git -C "$TARGET" pull --ff-only
elif command -v git >/dev/null 2>&1 && git --version >/dev/null 2>&1; then
  step "Téléchargement du code"
  [ -z "$(ls -A "$TARGET" 2>/dev/null)" ] || fail "$TARGET existe déjà et n'est pas vide. Choisir un autre dossier avec WANET_DIR=…"
  git clone --depth 1 --branch "$BRANCH" "https://github.com/$REPO.git" "$TARGET"
else
  step "Téléchargement du code (archive)"
  [ -z "$(ls -A "$TARGET" 2>/dev/null)" ] || fail "$TARGET existe déjà et n'est pas vide. Choisir un autre dossier avec WANET_DIR=…"
  mkdir -p "$TARGET"
  curl -fsSL "https://github.com/$REPO/archive/refs/heads/$BRANCH.tar.gz" | tar -xz --strip-components=1 -C "$TARGET"
fi
cd "$TARGET"

# 2. Python.
step "Python"
if ! PYTHON="$(find_python)"; then
  install_python
  hash -r
  PYTHON="$(find_python)" || fail "Python 3.11+ introuvable après installation."
fi
echo "$PYTHON ($("$PYTHON" --version))"

# 3. Dépendances, isolées dans .venv.
step "Dépendances"
[ -x .venv/bin/python ] || "$PYTHON" -m venv .venv
.venv/bin/python -m pip install --quiet --disable-pip-version-check --upgrade pip
.venv/bin/python -m pip install --quiet --disable-pip-version-check -r requirements.txt
echo "Installées dans $TARGET/.venv"

# 4. Certificats et clé de connexion (jamais écrasés s'ils existent).
step "Certificats"
import_pki
.venv/bin/python scripts/setup_pki.py

chmod +x wanet scripts/*.sh 2>/dev/null || true

cat <<TEXT

==> Installation terminée

Démarrer :      cd "$TARGET" && ./wanet start
Arrêter :       ./wanet stop
État :          ./wanet status
Réglages :      ./wanet info

TEXT
