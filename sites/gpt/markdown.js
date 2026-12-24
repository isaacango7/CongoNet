/* Congo GPT — affichage Markdown.
   Écrit pour un texte qui arrive mot à mot : seuls les blocs modifiés sont redessinés, et un bloc de
   code ou un tableau encore incomplet s'affiche déjà proprement. Aucun HTML venu du modèle n'est
   interprété : tout est construit nœud par nœud. */
(() => {
  'use strict';

  const el = (tag, attrs, ...children) => {
    const node = document.createElement(tag);
    for (const key in attrs || {}) {
      const value = attrs[key];
      if (value === false || value == null) continue;
      if (key === 'class') node.className = value;
      else if (key === 'text') node.textContent = value;
      else if (key.startsWith('on')) node.addEventListener(key.slice(2), value);
      else node.setAttribute(key, value === true ? '' : value);
    }
    for (const child of children.flat()) if (child != null && child !== false) node.append(child);
    return node;
  };

  // ------------------------------------------------------------------ mathématiques (LaTeX simple -> texte lisible)
  const SYMBOLS = { times: '×', cdot: '·', div: '÷', pm: '±', mp: '∓', leq: '≤', le: '≤', geq: '≥', ge: '≥', neq: '≠', ne: '≠', approx: '≈', equiv: '≡',
    infty: '∞', rightarrow: '→', to: '→', leftarrow: '←', Rightarrow: '⇒', Leftarrow: '⇐', leftrightarrow: '↔', sum: '∑', prod: '∏', int: '∫', partial: '∂',
    nabla: '∇', in: '∈', notin: '∉', subset: '⊂', cup: '∪', cap: '∩', forall: '∀', exists: '∃', degree: '°', circ: '°', angle: '∠', perp: '⊥', parallel: '∥',
    alpha: 'α', beta: 'β', gamma: 'γ', delta: 'δ', epsilon: 'ε', theta: 'θ', lambda: 'λ', mu: 'μ', pi: 'π', rho: 'ρ', sigma: 'σ', tau: 'τ', phi: 'φ', omega: 'ω',
    Delta: 'Δ', Sigma: 'Σ', Omega: 'Ω', Pi: 'Π', Phi: 'Φ', ldots: '…', dots: '…', cdots: '⋯', quad: '  ', qquad: '    ', sin: 'sin', cos: 'cos', tan: 'tan',
    log: 'log', ln: 'ln', lim: 'lim', max: 'max', min: 'min' };
  const SUPER = { 0: '⁰', 1: '¹', 2: '²', 3: '³', 4: '⁴', 5: '⁵', 6: '⁶', 7: '⁷', 8: '⁸', 9: '⁹', '+': '⁺', '-': '⁻', n: 'ⁿ', '(': '⁽', ')': '⁾' };
  const SUB = { 0: '₀', 1: '₁', 2: '₂', 3: '₃', 4: '₄', 5: '₅', 6: '₆', 7: '₇', 8: '₈', 9: '₉', '+': '₊', '-': '₋', '(': '₍', ')': '₎' };
  const mapAll = (text, table) => [...text].every(c => table[c]) ? [...text].map(c => table[c]).join('') : null;
  function tex(source) {
    let text = source.trim();
    const group = '\\{((?:[^{}]|\\{[^{}]*\\})*)\\}';
    const wrap = part => /^\\?[\p{L}\p{N}.,]+$/u.test(part) ? part : '(' + part + ')';
    for (let pass = 0; pass < 4; pass++) {
      text = text
        .replace(new RegExp('\\\\(?:text|mathrm|mathbf|mathit|operatorname|textbf|boxed)\\s*' + group, 'g'), '$1')
        .replace(new RegExp('\\\\d?frac\\s*' + group + '\\s*' + group, 'g'), (_, a, b) => wrap(a.trim()) + '/' + wrap(b.trim()))
        .replace(new RegExp('\\\\sqrt\\s*\\[([^\\]]+)\\]\\s*' + group, 'g'), (_, n, a) => (mapAll(n, SUPER) || n + '') + '√' + wrap(a.trim()))
        .replace(new RegExp('\\\\sqrt\\s*' + group, 'g'), (_, a) => '√' + wrap(a.trim()));
    }
    text = text
      .replace(/\\left|\\right|\\displaystyle|\\,|\\;|\\!|\\:/g, '')
      .replace(/\\\\/g, '\n').replace(/\\([%$#&_{}])/g, '$1').replace(/\\ /g, ' ')
      .replace(/\^\{([^{}]+)\}|\^(\S)/g, (all, a, b) => mapAll(a || b, SUPER) || '^' + (a ? '(' + a + ')' : b))
      .replace(/_\{([^{}]+)\}|_(\w)/g, (all, a, b) => mapAll(a || b, SUB) || '_' + (a ? '(' + a + ')' : b))
      .replace(/\\([A-Za-z]+)/g, (all, name) => name in SYMBOLS ? SYMBOLS[name] : name)
      .replace(/[{}]/g, '').replace(/[ \t]+/g, ' ');
    return text;
  }

  // ------------------------------------------------------------------ texte en ligne
  const safeUrl = url => /^(https?:\/\/|mailto:|tel:)/i.test(url) ? url : null;
  function inline(text, parent) {
    let plain = '';
    const flush = () => { if (plain) { parent.append(plain); plain = ''; } };
    const push = node => { flush(); parent.append(node); };
    let i = 0;
    const n = text.length;
    const emphasis = (mark, tag) => {
      const end = text.indexOf(mark, i + mark.length);
      if (end < 0 || end === i + mark.length || /\s/.test(text[i + mark.length]) || /\s/.test(text[end - 1])) return false;
      const node = el(tag);
      inline(text.slice(i + mark.length, end), node);
      push(node);
      i = end + mark.length;
      return true;
    };
    while (i < n) {
      const c = text[i];
      if (c === '\\' && i + 1 < n) {
        if (text[i + 1] === '(') {  // \( … \) : formule en ligne
          const end = text.indexOf('\\)', i + 2);
          if (end > 0) { push(el('span', { class: 'math', text: tex(text.slice(i + 2, end)) })); i = end + 2; continue; }
        }
        if (text[i + 1] === '\n') { push(el('br')); i += 2; continue; }
        if (/[\\`*_{}\[\]()#+\-.!~|>$]/.test(text[i + 1])) { plain += text[i + 1]; i += 2; continue; }
      }
      if (c === '`') {
        const ticks = /^`+/.exec(text.slice(i))[0];
        const end = text.indexOf(ticks, i + ticks.length);
        if (end > 0) { push(el('code', { text: text.slice(i + ticks.length, end).replace(/^ (.*) $/, '$1') })); i = end + ticks.length; continue; }
      }
      if (c === '$' && text[i + 1] && !/[\s$\d]/.test(text[i + 1])) {  // $x^2$ ; « 5 $ » ou « $20 » restent du texte
        const end = text.indexOf('$', i + 1);
        if (end > 0 && end - i < 120 && !/\s/.test(text[end - 1]) && !/\d/.test(text[end + 1] || '') && !text.slice(i + 1, end).includes('\n')) {
          push(el('span', { class: 'math', text: tex(text.slice(i + 1, end)) })); i = end + 1; continue;
        }
      }
      if (c === '*' || c === '_') {
        const word = c === '_' && /\w/.test(text[i - 1] || '');  // nom_de_variable : pas d'italique
        if (!word) {
          if (text.startsWith(c + c + c, i) && emphasis(c + c + c, 'strong')) continue;
          if (text.startsWith(c + c, i) && emphasis(c + c, 'strong')) continue;
          if (text[i + 1] !== c && emphasis(c, 'em')) continue;
        }
      }
      if (c === '~' && text[i + 1] === '~' && emphasis('~~', 'del')) continue;
      if (c === '[') {
        const match = /^\[((?:[^\[\]]|\[[^\[\]]*\])*)\]\(\s*<?([^\s)>]+)>?(?:\s+"[^"]*")?\s*\)/.exec(text.slice(i));
        if (match) {
          const url = safeUrl(match[2]);
          const node = url ? el('a', { href: url, target: '_blank', rel: 'noopener noreferrer' }) : el('span');
          inline(match[1], node);
          push(node);
          i += match[0].length;
          continue;
        }
      }
      if (c === 'h' && /^https?:\/\//.test(text.slice(i, i + 8)) && !/\w/.test(text[i - 1] || '')) {
        const url = /^https?:\/\/[^\s<>"'`]+/.exec(text.slice(i))[0].replace(/[.,;:!?)\]]+$/, '');
        push(el('a', { href: url, target: '_blank', rel: 'noopener noreferrer', text: url }));
        i += url.length;
        continue;
      }
      if (c === '<') {
        const br = /^<br\s*\/?>/i.exec(text.slice(i));
        if (br) { push(el('br')); i += br[0].length; continue; }
      }
      if (c === '\n') {
        plain = plain.replace(/ +$/, '');
        push(el('br'));
        i++;
        continue;
      }
      plain += c;
      i++;
    }
    flush();
    return parent;
  }

  // ------------------------------------------------------------------ coloration du code
  const KEYWORDS = {
    js: 'async await break case catch class const continue default delete do else export extends finally for from function if import in instanceof let new of return static super switch this throw try typeof var void while yield true false null undefined interface type enum implements public private protected readonly',
    py: 'and as assert async await break class continue def del elif else except finally for from global if import in is lambda nonlocal not or pass raise return try while with yield True False None self print',
    c: 'auto bool break case catch char class const continue default delete do double else enum extern false final float for fun func fn go goto if impl import int interface let long match mut namespace new null nil package private protected public return short signed sizeof static string struct switch template this throw true try typedef union unsigned use using val var virtual void volatile while override defer chan map range select type boolean String System',
    sh: 'if then else elif fi for while do done case esac function in return exit echo cd export local read sudo',
    sql: 'select from where and or not insert into values update set delete create table drop alter add primary key foreign references join left right inner outer on group by order having limit offset as distinct null is in like between union index view begin commit rollback count sum avg min max',
  };
  const LANGUAGES = {
    javascript: ['js', 'JavaScript', 'js'], js: ['js', 'JavaScript', 'js'], jsx: ['js', 'JSX', 'jsx'], typescript: ['js', 'TypeScript', 'ts'], ts: ['js', 'TypeScript', 'ts'], tsx: ['js', 'TSX', 'tsx'],
    python: ['py', 'Python', 'py'], py: ['py', 'Python', 'py'], bash: ['sh', 'Bash', 'sh'], sh: ['sh', 'Shell', 'sh'], shell: ['sh', 'Shell', 'sh'], zsh: ['sh', 'Shell', 'sh'], console: ['sh', 'Terminal', 'txt'],
    sql: ['sql', 'SQL', 'sql'], html: ['html', 'HTML', 'html'], xml: ['html', 'XML', 'xml'], svg: ['html', 'SVG', 'svg'], css: ['css', 'CSS', 'css'], scss: ['css', 'SCSS', 'scss'],
    json: ['json', 'JSON', 'json'], yaml: ['yaml', 'YAML', 'yml'], yml: ['yaml', 'YAML', 'yml'], markdown: ['', 'Markdown', 'md'], md: ['', 'Markdown', 'md'], text: ['', 'Texte', 'txt'], txt: ['', 'Texte', 'txt'], plaintext: ['', 'Texte', 'txt'],
    c: ['c', 'C', 'c'], cpp: ['c', 'C++', 'cpp'], 'c++': ['c', 'C++', 'cpp'], csharp: ['c', 'C#', 'cs'], cs: ['c', 'C#', 'cs'], java: ['c', 'Java', 'java'], kotlin: ['c', 'Kotlin', 'kt'], swift: ['c', 'Swift', 'swift'],
    go: ['c', 'Go', 'go'], rust: ['c', 'Rust', 'rs'], php: ['c', 'PHP', 'php'], dart: ['c', 'Dart', 'dart'], ruby: ['py', 'Ruby', 'rb'], rb: ['py', 'Ruby', 'rb'],
  };
  const words = {};
  for (const key in KEYWORDS) words[key] = new Set(KEYWORDS[key].split(' '));
  function highlight(code, family, parent) {
    const token = (kind, text) => parent.append(kind ? el('span', { class: 'tk-' + kind, text }) : text);
    if (!family || code.length > 40000) { parent.append(code); return; }
    if (family === 'html') {
      const pattern = /(<!--[\s\S]*?(?:-->|$))|(<\/?)([A-Za-z][\w:-]*)|("[^"]*"?|'[^']*'?)|(\/?>)|([\w:-]+)(?==)/g;
      let last = 0, match;
      while ((match = pattern.exec(code))) {
        if (match.index > last) token('', code.slice(last, match.index));
        if (match[1]) token('comment', match[1]);
        else if (match[3]) { token('punct', match[2]); token('keyword', match[3]); }
        else if (match[4]) token('string', match[4]);
        else if (match[5]) token('punct', match[5]);
        else token('attr', match[6]);
        last = pattern.lastIndex;
      }
      token('', code.slice(last));
      return;
    }
    const hash = family === 'py' || family === 'sh' || family === 'yaml';
    const comment = family === 'sql' ? '--[^\\n]*|/\\*[\\s\\S]*?(?:\\*/|$)' : hash ? '#[^\\n]*' : family === 'json' ? '(?!)' : '//[^\\n]*|/\\*[\\s\\S]*?(?:\\*/|$)';
    const triple = family === 'py' ? '"""[\\s\\S]*?(?:"""|$)|\'\'\'[\\s\\S]*?(?:\'\'\'|$)|' : '';
    const pattern = new RegExp('(' + comment + ')|(' + triple + '"(?:\\\\.|[^"\\\\\\n])*"?|\'(?:\\\\.|[^\'\\\\\\n])*\'?' + (family === 'js' ? '|`(?:\\\\.|[^`\\\\])*`?' : '') +
      ')|(\\b\\d[\\d_]*(?:\\.\\d+)?(?:[eE][+-]?\\d+)?\\b|#[0-9a-fA-F]{3,8}\\b)|([A-Za-z_$@][\\w$-]*)', 'g');
    const set = words[family === 'css' || family === 'json' || family === 'yaml' ? '' : family];
    let last = 0, match;
    while ((match = pattern.exec(code))) {
      if (match.index > last) token('', code.slice(last, match.index));
      if (match[1]) token('comment', match[1]);
      else if (match[2]) token(family === 'json' && /^\s*:/.test(code.slice(pattern.lastIndex)) ? 'attr' : 'string', match[2]);
      else if (match[3]) token('number', match[3]);
      else {
        const word = match[4], next = code.slice(pattern.lastIndex);
        if (set && set.has(family === 'sql' ? word.toLowerCase() : word)) token('keyword', word);
        else if (family === 'json' && /^(true|false|null)$/.test(word)) token('keyword', word);
        else if ((family === 'css' || family === 'yaml') && /^\s*:/.test(next)) token('attr', word);
        else if (next[0] === '(' && family !== 'css') token('function', word);
        else token('', word);
      }
      last = pattern.lastIndex;
    }
    token('', code.slice(last));
  }

  // ------------------------------------------------------------------ outils des boutons
  const tools = {
    copy: text => navigator.clipboard && navigator.clipboard.writeText ? navigator.clipboard.writeText(text) : Promise.reject(new Error('presse-papiers indisponible')),
    save: (name, mime, text) => {
      const link = el('a', { href: URL.createObjectURL(new Blob([text], { type: mime })), download: name });
      document.body.append(link);
      link.click();
      setTimeout(() => { URL.revokeObjectURL(link.href); link.remove(); }, 2000);
    },
  };
  function action(label, done, work, icon) {
    const text = el('span', { text: label });
    const button = el('button', { type: 'button', class: 'md-button', onclick: async () => {
      try { await work(); text.textContent = done; button.classList.add('ok'); }
      catch (error) { text.textContent = 'Impossible'; }
      clearTimeout(button.timer);
      button.timer = setTimeout(() => { text.textContent = label; button.classList.remove('ok'); }, 1800);
    } }, icon ? CongoMarkdown.icon(icon) : null, text);
    return button;
  }

  // ------------------------------------------------------------------ blocs
  const RE = {
    fence: /^ {0,3}(`{3,}|~{3,})\s*([^\s`]*)[^\n]*$/,
    heading: /^ {0,3}(#{1,6})\s+(.*?)\s*#*\s*$/,
    rule: /^ {0,3}([-*_])(?:\s*\1){2,}\s*$/,
    quote: /^ {0,3}>\s?(.*)$/,
    item: /^(\s*)([-*+•]|\d{1,9}[.)])\s+(.*)$/,
    tableRow: /^\s*\|?.*\|.*$/,
    tableRule: /^\s*\|?\s*:?-{1,}:?\s*(\|\s*:?-{1,}:?\s*)*\|?\s*$/,
  };
  const cells = line => {
    const parts = line.trim().replace(/^\|/, '').replace(/\|$/, '').split(/(?<!\\)\|/);
    return parts.map(cell => cell.trim().replace(/\\\|/g, '|'));
  };
  const startsBlock = (lines, i) => RE.fence.test(lines[i]) || RE.heading.test(lines[i]) || RE.rule.test(lines[i]) || RE.quote.test(lines[i]) ||
    RE.item.test(lines[i]) || /^\s*(\$\$|\\\[)/.test(lines[i]) || (RE.tableRow.test(lines[i]) && i + 1 < lines.length && RE.tableRule.test(lines[i + 1]) && lines[i].includes('|'));

  /** Découpe le texte en blocs de premier niveau : [{ type, src, … }]. */
  function parse(text) {
    const lines = text.replace(/\r\n?/g, '\n').split('\n');
    const blocks = [];
    let i = 0;
    while (i < lines.length) {
      const line = lines[i];
      if (!line.trim()) { i++; continue; }
      const start = i;
      let match;
      if ((match = RE.fence.exec(line))) {
        const mark = match[1][0], size = match[1].length, body = [];
        let closed = false;
        i++;
        while (i < lines.length) {
          const end = /^ {0,3}(`{3,}|~{3,})\s*$/.exec(lines[i]);
          if (end && end[1][0] === mark && end[1].length >= size) { closed = true; i++; break; }
          body.push(lines[i]);
          i++;
        }
        blocks.push({ type: 'code', lang: match[2].toLowerCase(), code: body.join('\n'), closed });
      } else if (/^\s*(\$\$|\\\[)/.test(line)) {
        const open = line.trim().startsWith('$$') ? '$$' : '\\[', close = open === '$$' ? '$$' : '\\]';
        let body = line.trim().slice(2);
        if (body.includes(close)) { body = body.slice(0, body.indexOf(close)); i++; }
        else {
          i++;
          while (i < lines.length && !lines[i].includes(close)) { body += '\n' + lines[i]; i++; }
          if (i < lines.length) { body += '\n' + lines[i].slice(0, lines[i].indexOf(close)); i++; }
        }
        blocks.push({ type: 'math', code: body });
      } else if ((match = RE.heading.exec(line))) {
        blocks.push({ type: 'heading', level: match[1].length, text: match[2] });
        i++;
      } else if (RE.rule.test(line)) {
        blocks.push({ type: 'rule' });
        i++;
      } else if (RE.quote.test(line)) {
        const body = [];
        while (i < lines.length && (RE.quote.test(lines[i]) || (lines[i].trim() && body.length && !startsBlock(lines, i)))) {
          const quoted = RE.quote.exec(lines[i]);
          body.push(quoted ? quoted[1] : lines[i]);
          i++;
        }
        blocks.push({ type: 'quote', text: body.join('\n') });
      } else if (line.includes('|') && i + 1 < lines.length && RE.tableRule.test(lines[i + 1]) && lines[i + 1].includes('-')) {
        const head = cells(line);
        const align = cells(lines[i + 1]).map(cell => cell.startsWith(':') && cell.endsWith(':') ? 'center' : cell.endsWith(':') ? 'right' : '');
        const rows = [];
        i += 2;
        while (i < lines.length && lines[i].trim() && lines[i].includes('|')) { rows.push(cells(lines[i])); i++; }
        blocks.push({ type: 'table', head, align, rows });
      } else if ((match = RE.item.exec(line))) {
        // Une liste à puces suivie d'une liste numérotée (ou l'inverse) : deux listes distinctes.
        const ordered = /\d/.test(match[2]), base = match[1].length;
        const sameList = other => { const item = RE.item.exec(other); return !item || item[1].length > base + 1 || /\d/.test(item[2]) === ordered; };
        while (i < lines.length) {
          if (!lines[i].trim()) {  // une ligne vide ne ferme la liste que si la suite n'en fait plus partie
            let next = i + 1;
            while (next < lines.length && !lines[next].trim()) next++;
            if (next < lines.length && ((RE.item.test(lines[next]) && sameList(lines[next])) || /^\s{2,}\S/.test(lines[next]))) { i = next; continue; }
            break;
          }
          if (i > start && !sameList(lines[i])) break;
          if (i > start && !RE.item.test(lines[i]) && !/^\s+\S/.test(lines[i]) && startsBlock(lines, i)) break;
          i++;
        }
        blocks.push({ type: 'list', lines: lines.slice(start, i) });
      } else {
        i++;
        while (i < lines.length && lines[i].trim() && !startsBlock(lines, i)) i++;
        blocks.push({ type: 'paragraph', text: lines.slice(start, i).join('\n') });
      }
      blocks[blocks.length - 1].src = lines.slice(start, i).join('\n');
    }
    return blocks;
  }

  function buildList(lines) {
    // Regroupe les lignes par élément, selon le retrait du premier marqueur.
    const base = RE.item.exec(lines.find(line => RE.item.test(line)))[1].length;
    const items = [];
    for (const line of lines) {
      const match = RE.item.exec(line);
      if (match && match[1].length <= base + 1) items.push({ marker: match[2], first: match[3], rest: [] });
      else if (items.length) items[items.length - 1].rest.push(line);
    }
    const ordered = /\d/.test(items[0].marker);
    const list = el(ordered ? 'ol' : 'ul');
    if (ordered && parseInt(items[0].marker, 10) !== 1) list.setAttribute('start', String(parseInt(items[0].marker, 10)));
    for (const item of items) {
      const node = el('li');
      const task = /^\[([ xX])\]\s+(.*)$/.exec(item.first);
      if (task) {
        list.classList.add('tasks');
        node.className = 'task';
        node.append(el('input', { type: 'checkbox', disabled: true, checked: task[1] !== ' ' }));
        item.first = task[2];
      }
      const rest = item.rest.filter((line, index, all) => line.trim() || index < all.length - 1);
      const indent = Math.min(...rest.filter(line => line.trim()).map(line => /^\s*/.exec(line)[0].length), 99);
      const inner = rest.map(line => line.slice(Math.min(indent, /^\s*/.exec(line)[0].length))).join('\n');
      const body = parse(item.first + (inner.trim() ? '\n' + inner : ''));
      if (body.length === 1 && body[0].type === 'paragraph') inline(body[0].text, node);
      else for (const block of body) {
        if (block.type === 'paragraph' && block === body[0]) { const span = el('span', { class: 'li-lead' }); inline(block.text, span); node.append(span); }
        else node.append(build(block));
      }
      list.append(node);
    }
    return list;
  }

  function buildCode(block) {
    const info = LANGUAGES[block.lang] || ['', block.lang ? block.lang : 'Code', 'txt'];
    const code = el('code');
    highlight(block.code, info[0], code);
    const pre = el('pre', { tabindex: '0' }, code);
    const wrap = el('button', { type: 'button', class: 'md-button', 'aria-pressed': 'false', onclick: () => {
      const on = pre.classList.toggle('wrap');
      wrap.setAttribute('aria-pressed', String(on));
    } }, CongoMarkdown.icon('wrap'), el('span', { text: 'Retour à la ligne' }));
    return el('figure', { class: 'md-code' },
      el('figcaption', {}, el('span', { class: 'md-lang', text: info[1] }),
        el('span', { class: 'md-tools' }, wrap,
          action('Télécharger', 'Enregistré', () => tools.save('congo-gpt.' + info[2], 'text/plain;charset=utf-8', block.code + '\n'), 'download'),
          action('Copier', 'Copié', () => tools.copy(block.code), 'copy'))),
      pre);
  }

  function buildTable(block) {
    const cell = (tag, text, index) => { const node = el(tag, block.align[index] ? { class: 'al-' + block.align[index] } : {}); inline(text || '', node); return node; };
    const width = block.head.length;
    const table = el('table', {},
      el('thead', {}, el('tr', {}, block.head.map((text, index) => cell('th', text, index)))),
      el('tbody', {}, block.rows.map(row => el('tr', {}, Array.from({ length: width }, (_, index) => cell('td', row[index], index))))));
    const plain = text => text.replace(/\*\*|__|`|~~/g, '').replace(/<br\s*\/?>/gi, ' ');
    const grid = [block.head, ...block.rows].map(row => Array.from({ length: width }, (_, index) => plain(row[index] || '')));
    const csv = grid.map(row => row.map(value => /[",;\n]/.test(value) ? '"' + value.replace(/"/g, '""') + '"' : value).join(';')).join('\r\n');
    return el('figure', { class: 'md-table' },
      el('div', { class: 'md-scroll', tabindex: '0' }, table),
      el('figcaption', {}, el('span', { class: 'md-lang', text: block.rows.length + (block.rows.length > 1 ? ' lignes' : ' ligne') }),
        el('span', { class: 'md-tools' },
          action('Fichier CSV', 'Enregistré', () => tools.save('congo-gpt-tableau.csv', 'text/csv;charset=utf-8', '\ufeff' + csv), 'download'),
          action('Copier le tableau', 'Copié', () => tools.copy(grid.map(row => row.join('\t')).join('\n')), 'copy'))));
  }

  function build(block) {
    switch (block.type) {
      case 'code': return buildCode(block);
      case 'math': return el('div', { class: 'math block', text: tex(block.code) });
      case 'heading': return inline(block.text, el('h' + Math.min(6, block.level + 1)));
      case 'rule': return el('hr');
      case 'quote': { const node = el('blockquote'); for (const inner of parse(block.text)) node.append(build(inner)); return node; }
      case 'table': return buildTable(block);
      case 'list': return buildList(block.lines);
      default: return inline(block.text, el('p'));
    }
  }

  /** Affiche `text` dans `container` en ne redessinant que les blocs qui ont changé. */
  function render(container, text) {
    const blocks = parse(text);
    const previous = container._blocks || [];
    const next = [];
    blocks.forEach((block, index) => {
      const key = block.type + '\u0000' + block.src;
      const old = previous[index];
      if (old && old.key === key) { next.push(old); return; }
      const node = build(block);
      if (old) {
        // Un bloc de code qui grandit garde l'état de son bouton « Retour à la ligne » et sa position.
        const before = old.node.querySelector && old.node.querySelector('pre');
        const after = node.querySelector && node.querySelector('pre');
        if (before && after) {
          if (before.classList.contains('wrap')) { after.classList.add('wrap'); const toggle = node.querySelector('[aria-pressed]'); if (toggle) toggle.setAttribute('aria-pressed', 'true'); }
          const left = before.scrollLeft;
          old.node.replaceWith(node);
          after.scrollLeft = left;
        } else old.node.replaceWith(node);
      } else container.append(node);
      next.push({ key, node });
    });
    for (let index = blocks.length; index < previous.length; index++) previous[index].node.remove();
    container._blocks = next;
  }

  // ------------------------------------------------------------------ icônes (tracés simples, 20 px)
  const ICONS = {
    copy: 'M7 7V4.5A1.5 1.5 0 0 1 8.5 3h7A1.5 1.5 0 0 1 17 4.5v7a1.5 1.5 0 0 1-1.5 1.5H13M4.5 7h7A1.5 1.5 0 0 1 13 8.5v7a1.5 1.5 0 0 1-1.5 1.5h-7A1.5 1.5 0 0 1 3 15.5v-7A1.5 1.5 0 0 1 4.5 7Z',
    download: 'M10 3v9m0 0 3.5-3.5M10 12 6.5 8.5M4 15.5h12',
    wrap: 'M3 5h14M3 10h11a2.5 2.5 0 0 1 0 5h-3m0 0 1.8-1.8M11 15l1.8 1.8M3 15h4',
    check: 'm4.5 10.5 3.5 3.5 7.5-8',
    send: 'M10 16V4m0 0L5 9m5-5 5 5',
    stop: 'M6 6h8v8H6z',
    plus: 'M10 4v12M4 10h12',
    menu: 'M3 6h14M3 10h14M3 14h14',
    search: 'M9 15A6 6 0 1 0 9 3a6 6 0 0 0 0 12Zm4.5-1.5L17 17',
    more: 'M5 10h.01M10 10h.01M15 10h.01',
    edit: 'M4 16h3l8.5-8.5a2.1 2.1 0 0 0-3-3L4 13v3Zm7.5-10.5 3 3',
    trash: 'M4 6h12M8 6V4h4v2m-6 0 .7 10h6.6L14 6',
    retry: 'M4 10a6 6 0 0 1 10.2-4.3L16 7.5M16 4v3.5h-3.5M16 10a6 6 0 0 1-10.2 4.3L4 12.5M4 16v-3.5h3.5',
    more_text: 'M4 5h12M4 10h12M4 15h7m3-2v4m-2-2h4',
    share: 'M10 13V3m0 0L6.5 6.5M10 3l3.5 3.5M4 11v4.5A1.5 1.5 0 0 0 5.5 17h9a1.5 1.5 0 0 0 1.5-1.5V11',
    spark: 'M10 2.5l1.7 4.6 4.8.4-3.7 3 1.2 4.7L10 12.6l-4 2.6 1.2-4.7-3.7-3 4.8-.4Z',
    think: 'M10 3a5 5 0 0 0-3 9v2h6v-2a5 5 0 0 0-3-9Zm-2 14h4',
    sun: 'M10 13.5a3.5 3.5 0 1 0 0-7 3.5 3.5 0 0 0 0 7ZM10 2v2m0 12v2M2 10h2m12 0h2M4.3 4.3l1.4 1.4m8.6 8.6 1.4 1.4m0-11.4-1.4 1.4M5.7 14.3l-1.4 1.4',
    moon: 'M16 11.5A6.5 6.5 0 0 1 8.5 4a6.5 6.5 0 1 0 7.5 7.5Z',
    close: 'M5 5l10 10M15 5 5 15',
    down: 'M10 4v12m0 0-5-5m5 5 5-5',
    chevron: 'm7 5 5 5-5 5',
    side: 'M3.5 5A1.5 1.5 0 0 1 5 3.5h10A1.5 1.5 0 0 1 16.5 5v10a1.5 1.5 0 0 1-1.5 1.5H5A1.5 1.5 0 0 1 3.5 15V5Zm4 -1.5v13',
    info: 'M10 17a7 7 0 1 0 0-14 7 7 0 0 0 0 14Zm0-8v4.5M10 6.5h.01',
    code: 'm7 6-4 4 4 4m6-8 4 4-4 4',
    phone: 'M7 3h6a1 1 0 0 1 1 1v12a1 1 0 0 1-1 1H7a1 1 0 0 1-1-1V4a1 1 0 0 1 1-1Zm2 11.5h2',
  };
  function icon(name) {
    const svg = document.createElementNS('http://www.w3.org/2000/svg', 'svg');
    svg.setAttribute('viewBox', '0 0 20 20');
    svg.setAttribute('class', 'icon' + (name === 'spark' || name === 'stop' ? ' fill' : ''));
    svg.setAttribute('aria-hidden', 'true');
    const path = document.createElementNS('http://www.w3.org/2000/svg', 'path');
    path.setAttribute('d', ICONS[name] || '');
    svg.append(path);
    return svg;
  }

  window.CongoMarkdown = { render, parse, inline, tex, el, icon, tools, action };
})();
