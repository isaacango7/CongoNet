#!/usr/bin/env python3
"""Installe le moteur et le modèle de Congo GPT sur ce serveur.

  ia_setup.py installer   télécharge (ou compile) le moteur llama.cpp, puis le modèle
  ia_setup.py etat        dit ce qui est installé
  ia_setup.py supprimer   retire le moteur et le modèle (dossier ia/)

Tout va dans le dossier ia/ du projet, hors du dépôt git :
  ia/moteur/   llama-server et ses bibliothèques
  ia/modele/   le modèle au format GGUF (environ 400 Mo)

Le moteur est le programme llama-server de llama.cpp (licence MIT), à une version fixée :
- Linux (x86-64, arm64) et Mac Apple Silicon : programme prêt à l'emploi, empreinte vérifiée ;
- Mac Intel et autres : compilé sur place (compilateur C++ requis ; 15 à 30 minutes).
Le modèle est Qwen3 0.6B (Alibaba, licence Apache 2.0), quantifié en 4 bits.
Chaque fichier téléchargé est contrôlé par son empreinte SHA-256 avant d'être utilisé.
"""
import hashlib
import json
import os
from pathlib import Path
import platform
import shutil
import ssl
import subprocess
import sys
import tarfile
import time
import urllib.error
import urllib.request

ROOT = Path(__file__).resolve().parents[1]
IA = Path(os.environ.get('CONGO_IA_DIR') or ROOT / 'ia')
ENGINE, MODELS, RECORD = IA / 'moteur', IA / 'modele', IA / 'installation.json'

# llama.cpp v1.2.0 (16 décembre 2026) : construction b13368.
TAG = 'b13368'
COMMIT = '7b923e60af99239b876f33c192b736623ab573cf'
RELEASES = f'https://github.com/ggml-org/llama.cpp/releases/download/{TAG}/'
PREBUILT = {
    ('Darwin', 'arm64'): ('llama-b13368-bin-macos-arm64.tar.gz', '615d610946ca893197d29d6fe4fced29db4a65aafc06c6883617902cdf8b066c'),
    ('Linux', 'x86_64'): ('llama-b13368-bin-ubuntu-x64.tar.gz', '20bc773e5520fd593df1cd7f51d9845f4b7e565296fbda940db739727358ba83'),
    ('Linux', 'aarch64'): ('llama-b13368-bin-ubuntu-arm64.tar.gz', 'd8d87879ea308f4f3e6bfcd2ed2b913e39da20d1da890958607be6aa51494580'),
}
SOURCE = 'https://github.com/ggml-org/llama.cpp.git'

MODEL = {
    'name': 'Qwen3-0.6B-Q4_K_M.gguf',
    'url': 'https://huggingface.co/unsloth/Qwen3-0.6B-GGUF/resolve/50968a4468ef4233ed78cd7c3de230dd1d61a56b/Qwen3-0.6B-Q4_K_M.gguf',
    'size': 396705472,
    'sha256': 'ac2d97712095a558e31573f62f466a3f9d93990898b0ec79d7c974c1780d524a',
}


class Stop(Exception):
    """Installation impossible ; le message dit pourquoi et quoi faire."""


def say(text):
    print(text, flush=True)


def digest(path):
    total = hashlib.sha256()
    with open(path, 'rb') as stream:
        for block in iter(lambda: stream.read(1 << 20), b''):
            total.update(block)
    return total.hexdigest()


def tls_context():
    """Autorités de confiance pour urllib : celles du système, plus celles de certifi s'il est installé
    (le Python de python.org pour macOS n'en a aucune tant qu'on ne les lui a pas installées)."""
    context = ssl.create_default_context()
    try:
        import certifi
        context.load_verify_locations(certifi.where())
    except Exception:
        pass
    return context


def fetch(url, part, done, expected):
    """Ajoute la suite du fichier à `part`. Vrai si le transfert s'est terminé sans erreur."""
    curl = shutil.which('curl')
    if curl:
        # curl s'appuie sur les autorités du système et sait reprendre un transfert (-C -).
        process = subprocess.Popen([curl, '-fsSL', '--connect-timeout', '30', '--retry', '2', '-C', '-', '-o', str(part), url])
        shown = time.time()
        while process.poll() is None:
            time.sleep(0.5)
            if time.time() - shown > 10 and part.exists():
                shown = time.time()
                say(f'    {part.stat().st_size / 1e6:.0f} Mo' + (f' sur {expected / 1e6:.0f}' if expected else ''))
        return process.returncode == 0
    request = urllib.request.Request(url, headers={'User-Agent': 'CongoNet-installation', **({'Range': f'bytes={done}-'} if done else {})})
    try:
        with urllib.request.urlopen(request, timeout=60, context=tls_context()) as answer:
            if done and answer.status != 206:
                done = 0  # le serveur renvoie tout : on repart de zéro
            shown = time.time()
            with open(part, 'ab' if done else 'wb') as stream:
                while True:
                    block = answer.read(1 << 18)
                    if not block:
                        return True
                    stream.write(block)
                    done += len(block)
                    if time.time() - shown > 10:
                        shown = time.time()
                        say(f'    {done / 1e6:.0f} Mo' + (f' sur {expected / 1e6:.0f}' if expected else ''))
    except (urllib.error.URLError, OSError, TimeoutError) as error:
        say(f'    connexion interrompue ({error})')
        return False


def download(url, target, sha256, size=0):
    """Télécharge avec reprise : un transfert coupé repart d'où il s'est arrêté."""
    target.parent.mkdir(parents=True, exist_ok=True)
    if target.is_file() and digest(target) == sha256:
        return
    part = target.with_name(target.name + '.partiel')
    for attempt in range(1, 7):
        done = part.stat().st_size if part.exists() else 0
        if size and done > size:
            part.unlink()  # plus gros que prévu : fichier d'une autre version
            done = 0
        if (size and done == size) or (done and digest(part) == sha256):
            break  # déjà complet : rien à redemander
        if fetch(url, part, done, size) and (not size or (part.exists() and part.stat().st_size >= size)):
            break
        say(f'    nouvelle tentative {attempt}/6')
        time.sleep(min(30, 3 * attempt))
    if not part.exists() or digest(part) != sha256:
        if part.exists():
            part.unlink()
        raise Stop(f'{target.name} : téléchargement incomplet ou empreinte incorrecte. Relancer la commande ; '
                   'si cela se répète, vérifier la connexion à Internet.')
    os.replace(part, target)


def find_server(folder):
    for path in sorted(folder.rglob('llama-server')):
        if path.is_file() and os.access(path, os.X_OK):
            return path
    return None


def works(server):
    """Le moteur démarre-t-il sur cette machine ?"""
    try:
        result = subprocess.run([str(server), '--version'], capture_output=True, text=True, timeout=60)
    except (OSError, subprocess.TimeoutExpired):
        return False
    return result.returncode == 0


def install_prebuilt(name, sha256):
    say(f'  Moteur prêt à l’emploi : {name}')
    archive = IA / name
    download(RELEASES + name, archive, sha256)
    fresh = IA / 'moteur.nouveau'
    shutil.rmtree(fresh, ignore_errors=True)
    fresh.mkdir(parents=True)
    with tarfile.open(archive) as bundle:
        try:
            bundle.extractall(fresh, filter='data')  # refuse les chemins qui sortiraient du dossier
        except TypeError:  # Python antérieur à 3.11.4
            if any(member.name.startswith(('/', '..')) or '/../' in member.name for member in bundle.getmembers()):
                raise Stop('archive du moteur inattendue : rien n’est installé.')
            bundle.extractall(fresh)
    archive.unlink()
    server = find_server(fresh)
    if not server or not works(server):
        shutil.rmtree(fresh, ignore_errors=True)
        return False
    shutil.rmtree(ENGINE, ignore_errors=True)
    os.replace(fresh, ENGINE)
    return True


def run(command, **options):
    result = subprocess.run(command, **options)
    if result.returncode != 0:
        raise Stop('commande échouée : ' + ' '.join(str(part) for part in command[:4]) + ' …')


def cmake_command(tools):
    if shutil.which('cmake'):
        return ['cmake'], dict(os.environ)
    say('  Outil de compilation cmake : installation locale, retirée ensuite')
    run([sys.executable, '-m', 'pip', 'install', '--quiet', '--disable-pip-version-check', '--target', str(tools), 'cmake'])
    environment = dict(os.environ, PYTHONPATH=str(tools))
    return [sys.executable, '-m', 'cmake'], environment


def install_compiled():
    if not (shutil.which('c++') or shutil.which('clang++') or shutil.which('g++')):
        raise Stop('aucun compilateur C++ sur cette machine. macOS : taper « xcode-select --install ». '
                   'Linux : installer build-essential (ou gcc-c++), puis relancer.')
    if not shutil.which('git'):
        raise Stop('git est nécessaire pour récupérer le code du moteur : l’installer, puis relancer.')
    source, tools = IA / 'source', IA / 'outils'
    shutil.rmtree(source, ignore_errors=True)
    say(f'  Code du moteur llama.cpp {TAG}')
    run(['git', 'clone', '--quiet', '--depth', '1', '--branch', TAG, SOURCE, str(source)])
    head = subprocess.run(['git', '-C', str(source), 'rev-parse', 'HEAD'], capture_output=True, text=True).stdout.strip()
    if head != COMMIT:
        shutil.rmtree(source, ignore_errors=True)
        raise Stop(f'le code reçu ({head[:12]}) n’est pas celui attendu ({COMMIT[:12]}) : rien n’est compilé.')
    cmake, environment = cmake_command(tools)
    jobs = str(max(1, (os.cpu_count() or 2) // 2 if platform.machine() in ('x86_64', 'AMD64') else os.cpu_count() or 2))
    say(f'  Compilation ({jobs} tâches) : 15 à 30 minutes sur une petite machine')
    build = source / 'build'
    run(cmake + ['-S', str(source), '-B', str(build), '-DCMAKE_BUILD_TYPE=Release', '-DBUILD_SHARED_LIBS=OFF',
                 '-DGGML_METAL=OFF', '-DGGML_OPENMP=OFF', '-DLLAMA_OPENSSL=OFF',
                 '-DLLAMA_BUILD_TESTS=OFF', '-DLLAMA_BUILD_EXAMPLES=OFF', '-DLLAMA_BUILD_APP=OFF',
                 '-DLLAMA_BUILD_UI=OFF', '-DLLAMA_USE_PREBUILT_UI=OFF', '-DLLAMA_BUILD_TOOLS=ON', '-DLLAMA_BUILD_SERVER=ON'],
        env=environment, stdout=subprocess.DEVNULL)
    run(cmake + ['--build', str(build), '--config', 'Release', '--target', 'llama-server', '-j', jobs], env=environment)
    server = find_server(build)
    if not server or not works(server):
        raise Stop('le moteur compilé ne démarre pas sur cette machine.')
    fresh = IA / 'moteur.nouveau'
    shutil.rmtree(fresh, ignore_errors=True)
    fresh.mkdir(parents=True)
    shutil.copy2(server, fresh / 'llama-server')
    for licence in ('LICENSE',):
        if (source / licence).is_file():
            shutil.copy2(source / licence, fresh / 'LICENCE-llama.cpp.txt')
    shutil.rmtree(ENGINE, ignore_errors=True)
    os.replace(fresh, ENGINE)
    shutil.rmtree(source, ignore_errors=True)
    shutil.rmtree(tools, ignore_errors=True)


def install_engine():
    server = find_server(ENGINE) if ENGINE.is_dir() else None
    record = read_record()
    if server and record.get('tag') == TAG and works(server):
        say(f'  Moteur déjà installé ({TAG})')
        return record.get('engine', 'installé')
    key = (platform.system(), platform.machine())
    if key in PREBUILT and install_prebuilt(*PREBUILT[key]):
        return 'prêt à l’emploi'
    if key in PREBUILT:
        say('  Le moteur prêt à l’emploi ne démarre pas sur ce système : compilation sur place')
    install_compiled()
    return 'compilé sur place'


def install_model():
    target = MODELS / MODEL['name']
    if target.is_file() and target.stat().st_size == MODEL['size'] and read_record().get('model_sha256') == MODEL['sha256']:
        say(f'  Modèle déjà installé ({MODEL["name"]})')
        return
    say(f'  Modèle {MODEL["name"]} ({MODEL["size"] / 1e6:.0f} Mo)')
    download(MODEL['url'], target, MODEL['sha256'], MODEL['size'])


def read_record():
    try:
        return json.loads(RECORD.read_text())
    except (OSError, ValueError):
        return {}


def installed():
    """(programme llama-server, fichier du modèle) si Congo GPT peut démarrer, sinon None."""
    record = read_record()
    server = find_server(ENGINE) if ENGINE.is_dir() else None
    model = MODELS / record.get('model', '')
    if server and record.get('model') and model.is_file():
        return server, model
    return None


def install():
    IA.mkdir(parents=True, exist_ok=True)
    say('Congo GPT : installation du moteur et du modèle dans ' + str(IA))
    engine = install_engine()
    record = dict(read_record(), tag=TAG, engine=engine)
    RECORD.write_text(json.dumps(record, indent=1))
    install_model()
    record.update(model=MODEL['name'], model_sha256=MODEL['sha256'])
    RECORD.write_text(json.dumps(record, indent=1))
    say('Congo GPT est installé. Démarrer ou redémarrer les services : ./congo restart')


def status():
    ready = installed()
    record = read_record()
    if not ready:
        say('Congo GPT n’est pas installé sur ce serveur. Pour l’installer : ./congo ia installer')
        return 1
    server, model = ready
    say(f'Moteur : llama.cpp {record.get("tag", "?")} ({record.get("engine", "?")}) — {server}')
    say(f'Modèle : {model.name} ({model.stat().st_size / 1e6:.0f} Mo)')
    return 0


def main(arguments):
    try:
        if arguments == ['installer']:
            install()
        elif arguments == ['etat']:
            return status()
        elif arguments == ['supprimer']:
            shutil.rmtree(IA, ignore_errors=True)
            say('Moteur et modèle de Congo GPT retirés.')
        else:
            say(__doc__.strip())
            return 2
    except Stop as stop:
        print('Congo GPT non installé : ' + str(stop), file=sys.stderr)
        return 1
    return 0


if __name__ == '__main__':
    sys.exit(main(sys.argv[1:]))
