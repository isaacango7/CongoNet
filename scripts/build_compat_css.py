#!/usr/bin/env python3
"""Fabrique sites/chat/compat.css à partir de sites/chat/app.css.

Les anciens moteurs web (WebView d'Android non mis à jour, avant Chrome 84) ne connaissent pas
l'espacement « gap » des boîtes flexibles. compat.js charge compat.css seulement sur ces moteurs :
chaque « gap » y est remplacé par une marge entre les éléments voisins.

    python3 scripts/build_compat_css.py          # réécrit compat.css
    python3 scripts/build_compat_css.py --check  # échoue si compat.css n'est plus à jour
"""
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SOURCE = ROOT / 'sites' / 'chat' / 'app.css'
TARGET = ROOT / 'sites' / 'chat' / 'compat.css'


def blocks(css):
    """Découpe en (en-tête, corps) au premier niveau d'accolades."""
    depth = 0
    start = 0
    head = ''
    for index, char in enumerate(css):
        if char == '{':
            if depth == 0:
                head = css[start:index].strip()
                start = index + 1
            depth += 1
        elif char == '}':
            depth -= 1
            if depth == 0:
                yield head, css[start:index]
                start = index + 1


def declarations(body):
    result = {}
    for part in body.split(';'):
        name, colon, value = part.partition(':')
        if colon:
            result[name.strip().lower()] = value.strip()
    return result


def fallback(css, known):
    lines = []
    for head, body in blocks(css):
        if head.startswith('@media') or head.startswith('@supports'):
            inner = fallback(body, known)
            if inner:
                lines.append(head + ' {\n' + '\n'.join('  ' + line for line in inner) + '\n}')
            continue
        if head.startswith('@'):
            continue
        found = declarations(body)
        for selector in (part.strip() for part in head.split(',')):
            if 'display' in found:
                known[selector] = found['display']
            if 'flex-direction' in found:
                known[selector + '|direction'] = found['flex-direction']
            if 'flex-wrap' in found or 'flex-flow' in found:
                known[selector + '|wrap'] = found.get('flex-wrap', found.get('flex-flow', ''))
        gap = found.get('gap')
        if gap is None:
            continue
        for selector in (part.strip() for part in head.split(',')):
            if '::' in selector:
                continue
            if 'flex' not in found.get('display', known.get(selector, '')):
                continue  # grille : « gap » y est compris depuis longtemps
            sizes = gap.split()
            row_gap, column_gap = sizes[0], sizes[-1]
            direction = found.get('flex-direction', known.get(selector + '|direction', 'row'))
            wraps = 'wrap' in found.get('flex-wrap', found.get('flex-flow', known.get(selector + '|wrap', '')))
            if gap.strip() in ('0', '0px'):
                lines.append(f'{selector} > * {{ margin: 0; }}')
            elif wraps:
                lines.append(f'{selector} > * {{ margin: 0 {column_gap} {row_gap} 0; }}')
            elif direction.startswith('column'):
                lines.append(f'{selector} > * + * {{ margin-top: {row_gap}; }}')
            else:
                lines.append(f'{selector} > * + * {{ margin-left: {column_gap}; }}')
    return lines


def build():
    css = re.sub(r'/\*.*?\*/', '', SOURCE.read_text(encoding='utf-8'), flags=re.S)
    lines = fallback(css, {})
    return ('/* Fichier fabriqué par scripts/build_compat_css.py à partir de app.css : ne pas modifier à la main.\n'
            '   Chargé seulement par les moteurs web sans « gap » pour les boîtes flexibles. */\n'
            + '\n'.join(lines) + '\n'
            + '.media { height: calc(min(330px, 64vw) / var(--ratio)); }\n'
            + '.gallery-item { height: 33vw; max-height: 240px; }\n'
            + '.pv.many img, .pv.many video { height: 96px; }\n'
            + '.call-local { height: calc(min(28vw, 150px) * 4 / 3); }\n')


if __name__ == '__main__':
    text = build()
    if '--check' in sys.argv:
        if not TARGET.exists() or TARGET.read_text(encoding='utf-8') != text:
            sys.exit('compat.css n\'est plus à jour : lancez python3 scripts/build_compat_css.py')
    else:
        TARGET.write_text(text, encoding='utf-8')
        print(f'{TARGET.relative_to(ROOT)} : {text.count(chr(10))} lignes')
