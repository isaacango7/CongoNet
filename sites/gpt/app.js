/* Congo GPT — discussions gardées sur l'appareil, réponse affichée mot à mot. */
(() => {
  'use strict';
  const { el, icon, render, tools } = CongoMarkdown;
  const STORE = 'congogpt.conversations.v1', PREFS = 'congogpt.prefs.v1';
  const KEEP = 200;                       // discussions gardées sur l'appareil
  const SENT = 60;                        // messages envoyés au plus à chaque demande
  const native = window.CongoGPTApp || null;  // présent dans l'application Android
  const root = document.getElementById('app');

  // ------------------------------------------------------------------ mémoire locale
  const read = (key, fallback) => { try { return JSON.parse(localStorage.getItem(key)) || fallback; } catch (error) { return fallback; } };
  const prefs = Object.assign({ theme: 'auto', think: false, side: true }, read(PREFS, {}));
  const savePrefs = () => { try { localStorage.setItem(PREFS, JSON.stringify(prefs)); } catch (error) { /* stockage plein ou coupé */ } };
  let list = read(STORE, []).filter(item => item && item.id && Array.isArray(item.messages));
  // La discussion ouverte est retenue le temps de la fenêtre : recharger la page y revient, un nouveau lancement ouvre une page blanche.
  const remember = item => { try { sessionStorage.setItem('congogpt.ouverte', item ? item.id : ''); } catch (error) { /* stockage coupé */ } };
  const remembered = () => { try { return sessionStorage.getItem('congogpt.ouverte') || ''; } catch (error) { return ''; } };
  function saveList() {
    list.sort((a, b) => b.updated - a.updated);
    if (list.length > KEEP) list.length = KEEP;
    for (;;) {
      try { localStorage.setItem(STORE, JSON.stringify(list)); return; }
      catch (error) { if (list.length <= 1) return; list.pop(); }  // stockage plein : la plus ancienne discussion part
    }
  }

  const state = { current: null, busy: false, controller: null, ready: null, max: 6000, android: '', filter: '', last: null };
  const uid = () => Date.now().toString(36) + Math.random().toString(36).slice(2, 8);

  // ------------------------------------------------------------------ petits outils d'interface
  const button = (className, label, name, onclick, text) => el('button', { type: 'button', class: className, 'aria-label': text ? null : label, title: text ? null : label, onclick },
    name ? icon(name) : null, text ? el('span', { text: label }) : null);
  let toastTimer;
  function toast(message) {
    document.querySelectorAll('.toast').forEach(node => node.remove());
    const node = el('div', { class: 'toast', role: 'status', text: message });
    document.body.append(node);
    clearTimeout(toastTimer);
    toastTimer = setTimeout(() => node.remove(), 2600);
  }
  function closeMenus() { document.querySelectorAll('.menu').forEach(node => node.remove()); }
  function menu(anchor, entries) {
    closeMenus();
    const node = el('div', { class: 'menu', role: 'menu' }, entries.map(entry => el('button', { type: 'button', role: 'menuitem', class: entry.danger ? 'danger' : '', onclick: () => { closeMenus(); entry.run(); } }, icon(entry.icon), el('span', { text: entry.label }))));
    document.body.append(node);
    const box = anchor.getBoundingClientRect(), size = node.getBoundingClientRect();
    node.style.left = Math.max(8, Math.min(box.left, innerWidth - size.width - 8)) + 'px';
    node.style.top = (box.bottom + size.height + 8 > innerHeight ? Math.max(8, box.top - size.height - 4) : box.bottom + 4) + 'px';
    node.querySelector('button').focus();
    setTimeout(() => document.addEventListener('pointerdown', function away(event) {
      if (!node.contains(event.target)) { closeMenus(); document.removeEventListener('pointerdown', away); }
    }), 0);
  }
  let closeSheet = null;
  function sheet(title, body, actions) {
    const close = () => { veil.remove(); document.removeEventListener('keydown', onKey); closeSheet = null; };
    const onKey = event => { if (event.key === 'Escape') close(); };
    const veil = el('div', { class: 'veil', onpointerdown: event => { if (event.target === veil) close(); } },
      el('div', { class: 'sheet', role: 'dialog', 'aria-modal': 'true', 'aria-label': title }, el('h2', { text: title }), body,
        el('div', { class: 'sheet-actions' }, actions.map(item => el('button', { type: 'button', class: 'button ' + (item.kind || ''), text: item.label, onclick: () => { close(); if (item.run) item.run(); } })))));
    document.body.append(veil);
    closeSheet = close;
    document.addEventListener('keydown', onKey);
    veil.querySelector('.sheet-actions button:last-child').focus();
  }

  // Copie et enregistrement : passent par l'application Android quand elle est là.
  const webCopy = tools.copy;
  tools.copy = async text => {
    if (native && native.copy) { native.copy(text); return; }
    try { await webCopy(text); }
    catch (error) {
      const area = el('textarea', { readonly: true });
      area.value = text;
      document.body.append(area);
      area.select();
      const done = document.execCommand('copy');
      area.remove();
      if (!done) throw error;
    }
  };
  const webSave = tools.save;
  tools.save = (name, mime, text) => { if (native && native.save) native.save(name, mime, text); else webSave(name, mime, text); };

  // ------------------------------------------------------------------ structure de la page
  const historyBox = el('nav', { class: 'history', 'aria-label': 'Discussions' });
  const search = el('input', { type: 'search', placeholder: 'Rechercher', 'aria-label': 'Rechercher dans les discussions', oninput: () => { state.filter = search.value.trim().toLowerCase(); drawHistory(); } });
  const themeLabel = el('span');
  const themeButton = el('button', { type: 'button', class: 'side-link', onclick: () => { prefs.theme = { auto: 'light', light: 'dark', dark: 'auto' }[prefs.theme]; savePrefs(); applyTheme(); } });
  const apkLink = el('a', { class: 'side-link', href: '/CongoGPT.apk', hidden: true }, icon('phone'), el('span', { text: 'Application Android' }));
  // L'API se lit et s'essaie sur un ordinateur : le lien n'encombre pas l'application du téléphone.
  const devLink = el('a', { class: 'side-link', href: '/developpeurs', hidden: Boolean(native) }, icon('code'), el('span', { text: 'API pour développeurs' }));
  const side = el('aside', { class: 'side' },
    el('div', { class: 'side-head' },
      el('div', { class: 'brand' }, el('img', { src: '/favicon.svg', alt: '' }), el('span', { text: 'Congo GPT' })),
      button('tool', 'Fermer le panneau', 'side', () => toggleSide(false))),
    el('button', { type: 'button', class: 'side-new', onclick: () => { open(null); toggleSide(false, true); } }, icon('edit'), el('span', { text: 'Nouvelle discussion' })),
    el('label', { class: 'side-search' }, icon('search'), search),
    historyBox,
    el('div', { class: 'side-foot' }, apkLink, devLink, themeButton,
      el('button', { type: 'button', class: 'side-link', onclick: about }, icon('info'), el('span', { text: 'À propos de Congo GPT' }))));
  const topNote = el('span');
  const openSide = button('tool', 'Ouvrir le panneau des discussions', 'side', () => toggleSide(true));
  const top = el('header', { class: 'top' }, openSide,
    el('div', { class: 'top-title' }, el('strong', { text: 'Congo GPT' }), topNote),
    button('tool', 'Nouvelle discussion', 'edit', () => open(null)));
  const banner = el('div', { class: 'banner', hidden: true, role: 'status' });
  const scroller = el('div', { class: 'scroll' });
  const jump = button('jump', 'Aller à la fin', 'down', () => toBottom(true));
  jump.hidden = true;
  const input = el('textarea', { rows: '1', placeholder: 'Posez votre question', 'aria-label': 'Votre message', autocomplete: 'off' });
  const count = el('span', { class: 'count', hidden: true });
  const thinkButton = el('button', { type: 'button', class: 'pill', 'aria-pressed': String(prefs.think), title: 'Congo GPT réfléchit avant de répondre : plus lent, souvent plus juste.',
    onclick: () => { prefs.think = !prefs.think; savePrefs(); thinkButton.setAttribute('aria-pressed', String(prefs.think)); } }, icon('think'), el('span', { text: 'Réflexion' }));
  const send = el('button', { type: 'submit', class: 'send', 'aria-label': 'Envoyer' }, icon('send'));
  const form = el('form', { class: 'composer', onsubmit: event => { event.preventDefault(); state.busy ? stop() : submit(); } },
    input, el('div', { class: 'composer-row' }, thinkButton, count, send));
  const main = el('main', { class: 'main' }, top, banner, scroller, jump,
    el('div', { class: 'composer-wrap' }, form, el('p', { class: 'fine', text: 'Congo GPT peut se tromper. Vérifiez les informations importantes.' })));
  root.replaceChildren(side, el('div', { class: 'scrim', onclick: () => toggleSide(false) }), main);

  const phone = () => matchMedia('(max-width: 820px)').matches;
  function layout() {
    if (!phone()) root.classList.remove('drawer');
    root.classList.toggle('collapsed', !prefs.side && !phone());
    openSide.hidden = !phone() && prefs.side;
  }
  function toggleSide(show, phoneOnly) {
    if (phone()) root.classList.toggle('drawer', show);
    else if (!phoneOnly) { prefs.side = show; savePrefs(); }
    layout();
  }
  function applyTheme() {
    const dark = prefs.theme === 'dark' || (prefs.theme === 'auto' && matchMedia('(prefers-color-scheme: dark)').matches);
    document.documentElement.dataset.theme = dark ? 'dark' : 'light';
    document.querySelector('meta[name="theme-color"]').content = dark ? '#0E141C' : '#FFFFFF';
    themeButton.replaceChildren(icon(dark ? 'moon' : 'sun'), themeLabel);
    themeLabel.textContent = { auto: 'Thème : automatique', light: 'Thème : clair', dark: 'Thème : sombre' }[prefs.theme];
    if (native && native.theme) native.theme(dark);
  }
  matchMedia('(prefers-color-scheme: dark)').addEventListener('change', applyTheme);

  // ------------------------------------------------------------------ liste des discussions
  function groupOf(time) {
    const day = 86400000, today = new Date().setHours(0, 0, 0, 0);
    if (time >= today) return 'Aujourd’hui';
    if (time >= today - day) return 'Hier';
    if (time >= today - 7 * day) return '7 derniers jours';
    if (time >= today - 30 * day) return '30 derniers jours';
    return 'Plus ancien';
  }
  function drawHistory() {
    const shown = list.filter(item => !state.filter || item.title.toLowerCase().includes(state.filter) || item.messages.some(message => message.content.toLowerCase().includes(state.filter)));
    historyBox.replaceChildren();
    if (!shown.length) {
      historyBox.append(el('p', { class: 'none', text: state.filter ? 'Aucune discussion ne contient ces mots.' : 'Vos discussions apparaîtront ici. Elles restent sur cet appareil.' }));
      return;
    }
    let group = '';
    for (const item of shown) {
      const name = groupOf(item.updated);
      if (name !== group) { group = name; historyBox.append(el('h2', { text: name })); }
      const row = el('div', { class: 'conv' + (state.current === item ? ' on' : '') },
        el('button', { type: 'button', class: 'conv-open', text: item.title, title: item.title, onclick: () => { open(item); toggleSide(false, true); } }));
      row.append(el('button', { type: 'button', class: 'conv-more', 'aria-label': 'Options de « ' + item.title + ' »', onclick: event => menu(event.currentTarget, [
        { icon: 'edit', label: 'Renommer', run: () => rename(item, row) },
        { icon: 'download', label: 'Exporter en Markdown', run: () => exportMarkdown(item) },
        { icon: 'trash', label: 'Supprimer', danger: true, run: () => remove(item) },
      ]) }, icon('more')));
      historyBox.append(row);
    }
  }
  function rename(item, row) {
    const field = el('input', { type: 'text', maxlength: '80', 'aria-label': 'Nom de la discussion' });
    field.value = item.title;
    const done = keep => { if (keep && field.value.trim()) { item.title = field.value.trim(); saveList(); } drawHistory(); };
    field.addEventListener('keydown', event => { if (event.key === 'Enter') done(true); if (event.key === 'Escape') done(false); });
    field.addEventListener('blur', () => done(true));
    row.replaceChildren(field);
    field.focus();
    field.select();
  }
  function remove(item) {
    sheet('Supprimer cette discussion ?', el('p', { text: '« ' + item.title + ' » sera effacée de cet appareil. Cette action est définitive.' }), [
      { label: 'Annuler' },
      { label: 'Supprimer', kind: 'danger', run: () => {
        if (state.current === item && state.busy) stop();
        list = list.filter(other => other !== item);
        saveList();
        if (state.current === item) open(null); else drawHistory();
      } }]);
  }
  function exportMarkdown(item) {
    const text = '# ' + item.title + '\n\n' + item.messages.filter(message => message.content).map(message => '**' + (message.role === 'user' ? 'Vous' : 'Congo GPT') + '**\n\n' + message.content).join('\n\n---\n\n') + '\n';
    tools.save((item.title.replace(/[^\p{L}\p{N} _-]+/gu, '').trim().slice(0, 50) || 'discussion') + '.md', 'text/markdown;charset=utf-8', text);
    toast('Discussion exportée');
  }

  // ------------------------------------------------------------------ fil de la discussion
  const IDEAS = [
    ['Expliquer simplement', 'Comment fonctionne un panneau solaire ?', 'Explique-moi simplement comment fonctionne un panneau solaire, avec les étapes principales.'],
    ['Écrire un message', 'Une demande de stage, polie et courte', 'Écris une lettre courte et polie pour demander un stage de deux mois dans une entreprise de télécommunications à Kinshasa.'],
    ['Réviser un cours', 'Un plan de révision sur 7 jours', 'Propose un plan de révision sur 7 jours pour préparer un examen de mathématiques, sous forme de tableau.'],
    ['Programmer', 'Une fonction Python, expliquée ligne par ligne', 'Écris une fonction Python qui calcule la moyenne d’une liste de notes, puis explique-la ligne par ligne.'],
  ];
  let thread = null;
  const nearBottom = () => scroller.scrollHeight - scroller.scrollTop - scroller.clientHeight < 90;
  function toBottom(force) { if (force || state.stick) scroller.scrollTop = scroller.scrollHeight; }
  scroller.addEventListener('scroll', () => { state.stick = nearBottom(); jump.hidden = state.stick || !thread; }, { passive: true });

  function open(item) {
    if (state.busy) stop();
    closeMenus();
    state.current = item;
    remember(item);
    document.title = item ? item.title + ' — Congo GPT' : 'Congo GPT';
    topNote.textContent = item ? item.title : '';
    scroller.replaceChildren();
    thread = null;
    if (!item) {
      scroller.append(el('div', { class: 'welcome' },
        el('div', { class: 'hello' }, el('img', { src: '/favicon.svg', alt: '' }), el('h1', { text: 'Mbote\u00a0! Que puis-je faire pour vous\u00a0?' }),
          el('p', { text: 'Je suis Congo GPT, l’assistant du réseau CongoNet. Posez une question, demandez un texte, un tableau ou du code : la réponse s’écrit tout de suite.' })),
        el('div', { class: 'ideas' }, IDEAS.map(idea => el('button', { type: 'button', class: 'idea', onclick: () => { input.value = idea[2]; grow(); submit(); } }, el('strong', { text: idea[0] }), el('span', { text: idea[1] }))))));
    } else {
      thread = el('div', { class: 'thread' });
      scroller.append(thread);
      item.messages.forEach(message => thread.append(view(message)));
      state.stick = true;
      toBottom(true);
    }
    jump.hidden = true;
    drawHistory();
    if (!phone()) input.focus();
  }

  const fill = (node, ...children) => node.replaceChildren(...children.filter(Boolean));
  const act = (label, name, onclick, text) => el('button', { type: 'button', class: 'act', 'aria-label': label, title: label, onclick }, icon(name), text ? el('span', { text }) : null);
  function copyAct(getText) {
    const node = act('Copier', 'copy', async () => {
      try { await tools.copy(getText()); node.classList.add('ok'); node.replaceChildren(icon('check')); setTimeout(() => { node.classList.remove('ok'); node.replaceChildren(icon('copy')); }, 1600); }
      catch (error) { toast('Copie impossible sur cet appareil'); }
    });
    return node;
  }

  /** Construit l'affichage d'un message ; garde dans message.dom les parties à mettre à jour pendant l'écriture. */
  function view(message) {
    if (message.role === 'user') {
      const node = el('article', { class: 'msg user' });
      const show = () => node.replaceChildren(el('div', { class: 'bubble', text: message.content }),
        el('div', { class: 'acts' }, copyAct(() => message.content), act('Modifier et renvoyer', 'edit', edit)));
      const edit = () => {
        if (state.busy) return;
        const area = el('textarea', { 'aria-label': 'Modifier le message' });
        area.value = message.content;
        node.replaceChildren(el('div', { class: 'editor' }, area, el('div', {},
          el('button', { type: 'button', class: 'button', text: 'Annuler', onclick: show }),
          el('button', { type: 'button', class: 'button main-action', text: 'Envoyer', onclick: () => {
            const text = area.value.trim();
            if (!text || state.busy) return;
            const conversation = state.current, index = conversation.messages.indexOf(message);
            conversation.messages.length = index;  // la suite de la discussion repart de ce message
            while (thread.lastChild && thread.lastChild !== node) thread.lastChild.remove();
            node.remove();
            ask(text);
          } }))));
        area.style.height = Math.min(area.scrollHeight, innerHeight * 0.4) + 'px';
        area.focus();
      };
      show();
      return node;
    }
    const node = el('article', { class: 'msg bot' });
    const thinkText = el('div');
    const think = el('details', { class: 'think', hidden: !message.reasoning }, el('summary', {}, icon('think'), el('span', { text: 'Réflexion' }), (() => { const chevron = icon('chevron'); chevron.classList.add('chev'); return chevron; })()), thinkText);
    thinkText.textContent = message.reasoning || '';
    const body = el('div', { class: 'md' });
    const note = el('div', { class: 'note', hidden: true });
    const acts = el('div', { class: 'acts', hidden: true });
    node.append(think, body, note, acts);
    message.dom = { node, think, thinkText, body, note, acts };
    Object.defineProperty(message, 'dom', { enumerable: false });  // jamais enregistré avec la discussion
    if (message.content) render(body, message.content);
    finish(message);
    return node;
  }

  /** Met à jour le bas d'une réponse : note d'arrêt ou d'erreur, boutons. */
  function finish(message) {
    const { note, acts, body } = message.dom;
    const conversation = state.current;
    const last = conversation && conversation.messages[conversation.messages.length - 1] === message;
    note.hidden = true;
    note.className = 'note';
    if (message.error) {
      note.hidden = false;
      note.classList.add('error');
      fill(note, el('span', { text: message.error }), last && el('button', { type: 'button', text: 'Réessayer', onclick: regenerate }));
    } else if (message.stopped) {
      note.hidden = false;
      note.replaceChildren(el('span', { text: 'Réponse arrêtée.' }));
    } else if (message.reason === 'length') {
      note.hidden = false;
      fill(note, el('span', { text: 'La réponse est longue : elle s’est arrêtée ici.' }), last && el('button', { type: 'button', text: 'Continuer', onclick: () => ask('Continue exactement là où tu t’es arrêté.') }));
    }
    body.hidden = !message.content;
    acts.hidden = !message.content && !message.error;
    fill(acts,
      message.content && copyAct(() => message.content),
      last && act('Refaire la réponse', 'retry', regenerate),
      message.content && (navigator.share || (native && native.share)) && act('Partager', 'share', () => { if (native && native.share) native.share(message.content); else navigator.share({ text: message.content }).catch(() => {}); }));
  }

  function regenerate() {
    const conversation = state.current;
    if (state.busy || !conversation) return;
    const last = conversation.messages[conversation.messages.length - 1];
    if (last && last.role === 'assistant') { conversation.messages.pop(); last.dom.node.remove(); }
    generate(conversation);
  }

  // ------------------------------------------------------------------ envoi et réception
  function grow() {
    input.style.height = 'auto';
    input.style.height = Math.min(input.scrollHeight, innerHeight * 0.38) + 'px';
    const length = input.value.length;
    count.hidden = length < state.max * 0.8;
    count.textContent = length + ' / ' + state.max;
    count.classList.toggle('over', length > state.max);
    refreshSend();
  }
  function refreshSend() {
    send.classList.toggle('stop', state.busy);
    send.replaceChildren(icon(state.busy ? 'stop' : 'send'));
    send.setAttribute('aria-label', state.busy ? 'Arrêter la réponse' : 'Envoyer');
    send.disabled = !state.busy && (!input.value.trim() || input.value.length > state.max);
  }
  input.addEventListener('input', grow);
  input.addEventListener('keydown', event => {
    if (event.key === 'Enter' && !event.shiftKey && !event.isComposing && !phone()) { event.preventDefault(); if (!state.busy) submit(); }
  });

  function submit() {
    const text = input.value.trim();
    if (!text || state.busy || text.length > state.max) return;
    input.value = '';
    grow();
    ask(text);
  }

  function ask(text) {
    let conversation = state.current;
    if (!conversation) {
      conversation = { id: uid(), title: text.split('\n')[0].replace(/\s+/g, ' ').slice(0, 56) || 'Nouvelle discussion', created: Date.now(), updated: Date.now(), messages: [] };
      list.unshift(conversation);
      state.current = conversation;
      remember(conversation);
      document.title = conversation.title + ' — Congo GPT';
      topNote.textContent = conversation.title;
      scroller.replaceChildren(thread = el('div', { class: 'thread' }));
    }
    const message = { role: 'user', content: text };
    // Les boutons « Réessayer » et « Continuer » de la réponse précédente n'ont plus lieu d'être.
    const previous = conversation.messages[conversation.messages.length - 1];
    conversation.messages.push(message);
    if (previous && previous.dom) finish(previous);
    thread.append(view(message));
    generate(conversation);
  }

  function stop() {
    if (state.controller) state.controller.abort();
  }

  async function generate(conversation) {
    const payload = conversation.messages.filter(message => message.content).slice(-SENT).map(message => ({ role: message.role, content: message.content }));
    const message = { role: 'assistant', content: '', reasoning: '' };
    conversation.messages.push(message);
    conversation.updated = Date.now();
    conversation.messages.forEach(other => { if (other !== message && other.dom) finish(other); });
    thread.append(view(message));
    const { think, thinkText, body, note } = message.dom;
    const star = document.createElementNS('http://www.w3.org/2000/svg', 'svg');
    star.setAttribute('viewBox', '0 0 20 20');
    star.append(icon('spark').firstChild);
    const pendingText = el('span', { text: prefs.think ? 'Congo GPT réfléchit' : '' });
    const pending = el('div', { class: 'pending', role: 'status' }, star, pendingText);
    body.before(pending);
    state.busy = true;
    state.stick = true;
    refreshSend();
    saveList();
    drawHistory();
    toBottom(true);

    const controller = state.controller = new AbortController();
    let dirty = false, frame = 0, lastSave = Date.now();
    const paint = () => {
      frame = 0;
      if (!dirty) return;
      dirty = false;
      if (message.reasoning) { think.hidden = false; thinkText.textContent = message.reasoning; }
      if (message.content) { pending.remove(); body.hidden = false; render(body, message.content); }
      toBottom();
      if (Date.now() - lastSave > 3000) { lastSave = Date.now(); saveList(); }
    };
    const touch = () => { dirty = true; if (!frame) frame = requestAnimationFrame(paint); };

    try {
      const response = await fetch('/api/chat', { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ messages: payload, think: prefs.think }), signal: controller.signal });
      if (!response.ok) {
        const problem = await response.json().catch(() => ({}));
        throw new Error(problem.error || 'Congo GPT ne répond pas (erreur ' + response.status + ').');
      }
      const reader = response.body.getReader(), decoder = new TextDecoder();
      let buffer = '';
      for (;;) {
        const { value, done } = await reader.read();
        if (done) break;
        buffer += decoder.decode(value, { stream: true });
        let cut;
        while ((cut = buffer.indexOf('\n\n')) >= 0) {
          const line = buffer.slice(0, cut);
          buffer = buffer.slice(cut + 2);
          if (!line.startsWith('data:')) continue;
          let event;
          try { event = JSON.parse(line.slice(5)); } catch (error) { continue; }
          if (event.t) { message.content += event.t; touch(); }
          else if (event.r) { message.reasoning += event.r; think.open = true; pendingText.textContent = 'Congo GPT réfléchit'; touch(); }
          else if (event.wait) pendingText.textContent = 'D’autres personnes utilisent Congo GPT : votre tour arrive';
          else if (event.error) message.error = event.error;
          else if (event.done) { message.reason = event.reason; state.last = { speed: event.speed, first: event.first_ms, tokens: event.tokens }; }
        }
      }
      if (!message.content && !message.error && !message.reason) message.error = 'La réponse a été interrompue. Vérifiez la connexion au réseau CongoNet.';
    } catch (problem) {
      if (problem.name === 'AbortError') message.stopped = true;
      else message.error = /fetch|network|load/i.test(problem.message) ? 'Connexion au serveur impossible. Vérifiez que vous êtes relié au réseau CongoNet.' : problem.message;
    }
    cancelAnimationFrame(frame);
    dirty = true;
    paint();
    pending.remove();
    think.open = false;
    message.content = message.content.trim();
    if (!message.reasoning) delete message.reasoning;
    if (message.stopped && !message.content) { message.stopped = false; message.error = 'Réponse arrêtée avant le premier mot.'; }
    state.busy = false;
    state.controller = null;
    conversation.updated = Date.now();
    saveList();
    if (state.current === conversation) { finish(message); toBottom(); }
    refreshSend();
    drawHistory();
    note.scrollIntoView({ block: 'nearest' });
    if (message.error && state.ready !== false) health();
  }

  // ------------------------------------------------------------------ état du serveur
  let healthTimer;
  async function health() {
    clearTimeout(healthTimer);
    let data = null;
    try { const response = await fetch('/api/health', { cache: 'no-store' }); if (response.ok) data = await response.json(); } catch (error) { /* serveur injoignable */ }
    state.ready = Boolean(data && data.ready);
    if (data) {
      state.max = data.max_message || state.max;
      state.android = data.android || '';
      apkLink.hidden = !state.android || Boolean(native);
    }
    banner.hidden = state.ready;
    if (!state.ready) {
      banner.replaceChildren(icon('info'), el('span', { text: data
        ? 'Congo GPT démarre sur le serveur, ou n’y est pas installé. Cette page se met à jour toute seule dès qu’il est prêt.'
        : 'Serveur injoignable. Vérifiez que vous êtes relié au réseau CongoNet.' }));
      healthTimer = setTimeout(health, 4000);
    }
  }

  function about() {
    const speed = state.last && state.last.speed ? [el('dt', { text: 'Dernière réponse' }), el('dd', { text: 'premier mot après ' + (state.last.first / 1000).toFixed(1).replace('.', ',') + ' s, puis ' + Math.round(state.last.speed) + ' fragments de mot par seconde' })] : [];
    sheet('À propos de Congo GPT', el('div', {},
      el('p', { text: 'Congo GPT est un assistant qui fonctionne entièrement sur le serveur de votre réseau CongoNet, sans Internet.' }),
      el('ul', {},
        el('li', { text: 'Vos discussions sont gardées sur cet appareil seulement. Le serveur ne les conserve pas.' }),
        el('li', { text: 'C’est un petit modèle, choisi pour répondre vite sur une machine modeste : il peut se tromper, surtout sur les dates, les chiffres et l’actualité.' }),
        el('li', { text: 'Le bouton « Réflexion » le fait raisonner avant de répondre : plus lent, souvent plus juste.' })),
      el('dl', {}, el('dt', { text: 'Modèle' }), el('dd', { text: 'Qwen3 0.6B (licence Apache 2.0)' }), el('dt', { text: 'Moteur' }), el('dd', { text: 'llama.cpp (licence MIT)' }),
        state.android ? [el('dt', { text: 'Application Android' }), el('dd', { text: 'version ' + state.android })] : null, speed)),
      [{ label: 'Tout effacer', run: () => sheet('Effacer toutes les discussions ?', el('p', { text: 'Les ' + list.length + ' discussions gardées sur cet appareil seront effacées. Cette action est définitive.' }), [{ label: 'Annuler' }, { label: 'Tout effacer', kind: 'danger', run: () => { if (state.busy) stop(); list = []; saveList(); open(null); } }]) },
        { label: 'Fermer', kind: 'main-action' }]);
  }

  // Bouton Retour d'Android : ferme d'abord ce qui est ouvert. Répond false s'il n'y avait rien à fermer.
  window.CongoGPTBack = () => {
    if (closeSheet) { closeSheet(); return true; }
    if (document.querySelector('.menu')) { closeMenus(); return true; }
    if (root.classList.contains('drawer')) { toggleSide(false); return true; }
    return false;
  };

  // ------------------------------------------------------------------ démarrage
  document.addEventListener('keydown', event => {
    if (event.key === 'Escape') { closeMenus(); if (phone()) toggleSide(false); }
    if ((event.ctrlKey || event.metaKey) && event.shiftKey && event.key.toLowerCase() === 'o') { event.preventDefault(); open(null); }
  });
  addEventListener('resize', layout);
  // Une autre fenêtre a modifié les discussions : on reprend sa version, sauf pendant une réponse.
  addEventListener('storage', event => { if (event.key === STORE && !state.busy) { const id = state.current && state.current.id; list = read(STORE, []); open(list.find(item => item.id === id) || null); } });
  layout();
  applyTheme();
  const before = remembered();
  open(list.find(item => item.id === before) || null);
  grow();
  health();
})();
