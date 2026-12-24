/* CongoChat — écran principal : liste des discussions et conversation. */
'use strict';
(function () {
  const { h, icon, iconButton, api, state } = CC;
  const $ = id => document.getElementById(id);
  const QUICK = ['👍', '❤️', '😂', '😮', '😢', '🙏'];
  const EMOJI = {
    'Visages': '😀 😃 😄 😁 😆 😅 🤣 😂 🙂 😉 😊 😇 🥰 😍 🤩 😘 😋 😛 😜 🤪 🤗 🤭 🤫 🤔 😐 😑 😶 😏 😒 🙄 😬 😌 😔 😪 😴 😷 🤒 🤕 🤢 🥵 🥶 😵 🤯 🤠 🥳 😎 🤓 😕 😟 🙁 😮 😯 😲 😳 🥺 😦 😨 😰 😥 😢 😭 😱 😖 😣 😞 😓 😩 😫 🥱 😤 😡 😠 🤬 😈 💀 💩 🤡 👻',
    'Gestes': '👍 👎 👌 ✌️ 🤞 🤟 🤘 🤙 👈 👉 👆 👇 ☝️ ✋ 🤚 🖐️ 👋 🤝 🙏 👏 🙌 👐 🤲 💪 ✍️ 🤳 💅 👀 👂 👃 🧠 🫶 ❤️ 🧡 💛 💚 💙 💜 🖤 🤍 💔 💕 💞 💓 💗 💖 💘 💝 💯 💢 💥 💫 💦 🔥 ✨ ⭐ 🌟',
    'Vie': '🎉 🎊 🎂 🎁 🎈 🏆 🥇 ⚽ 🏀 🎵 🎶 🎤 🎧 🎬 📷 📱 💻 ⌚ 💡 📚 ✏️ 📌 📎 🔑 🔒 💰 💵 🛒 🏠 🏥 🏫 ⛪ 🚗 🚕 🚌 🏍️ ✈️ 🚀 ⛵ 🌍 🌞 🌙 ☁️ 🌧️ ⚡ 🌈 🌴 🌺 🌹 🌻',
    'Table': '🍏 🍌 🍍 🥭 🍉 🍊 🍋 🥑 🌽 🥕 🍅 🌶️ 🥔 🍠 🍞 🧀 🍗 🍖 🐟 🍤 🍚 🍛 🍲 🥘 🍔 🍟 🍕 🥗 🍿 🍩 🍪 🍫 🍦 ☕ 🍵 🥤 🧃 🍺 🍷 🥂 🐶 🐱 🦁 🐘 🦒 🦜 🐟 🦋 🐝 🐓',
    'Signes': '✅ ❌ ❗ ❓ ⚠️ 🚫 ⛔ ♻️ ➕ ➖ ➡️ ⬅️ ⬆️ ⬇️ 🔄 🔔 🔕 📢 💬 🗓️ ⏰ ⏳ 📍 🆗 🆕 🆘 🇨🇩 🇨🇬 🇫🇷 🇧🇪 🇦🇴 🇷🇼 🇺🇬 🇰🇪 🇹🇿 🇿🇦 🇳🇬 🇨🇲 🇨🇮 🇸🇳',
  };
  let pane, mainPane, tab = 'chats', mounted = null, filter = 'all', search = '', searchHits = null, searchTimer = 0, convo = null;
  const drafts = new Map();

  // ------------------------------------------------------------------ connexion par numéro de téléphone
  CC.showLogin = message => {
    const card = h('section', { class: 'login-card' });
    $('app').replaceChildren(h('main', { class: 'login' },
      h('section', { class: 'login-art' },
        h('img', { class: 'login-mark', src: '/favicon.svg', alt: '' }),
        h('h1', { text: 'Parlez à ceux qui comptent, sur le réseau CongoNet.' }),
        h('p', { text: 'Messages, appels audio et vidéo, groupes et statuts. Vos échanges restent sur l’infrastructure CongoNet.' })),
      card));
    const error = h('p', { class: 'login-error', role: 'alert', hidden: true });
    const fail = text => { error.textContent = text || ''; error.hidden = !text; };
    const step = (...nodes) => {
      fail('');
      card.replaceChildren(h('img', { src: '/favicon.svg', alt: '', class: 'login-logo' }), ...nodes.filter(Boolean), error);
      const first = card.querySelector('input[data-focus]');
      if (first) setTimeout(() => first.focus(), 80);
    };
    const field = (label, attrs) => { const input = h('input', Object.assign({ class: 'field' }, attrs)); if (attrs.focus) input.setAttribute('data-focus', '1'); return { input, node: h('label', { class: 'login-field' }, h('span', { text: label }), input) }; };
    const pinField = (label, focus) => field(label, { type: 'password', inputmode: 'numeric', pattern: '[0-9]*', maxlength: 6, autocomplete: 'off', placeholder: '6 chiffres', focus });
    const busy = async (button, work) => { fail(''); button.disabled = true; try { await work(); } catch (e) { fail(e.message || 'Action impossible.'); } finally { button.disabled = false; } };
    const onEnter = (button, ...fields) => { for (const f of fields) f.input.addEventListener('keydown', e => { if (e.key === 'Enter') button.click(); }); };
    const other = () => h('button', { class: 'btn ghost', type: 'button', text: 'Changer de numéro', onclick: start });
    let proving = null;
    // Code d'invitation : l'administrateur du réseau atteste le numéro, le serveur vérifie le code. Gratuit, sans SMS.
    const inviteField = focus => field('Code d’invitation', { type: 'text', inputmode: 'numeric', autocomplete: 'one-time-code', maxlength: 11, placeholder: '8 chiffres', focus });
    // Deux serveurs CongoNet sur le même réseau : le code ne vaut que sur celui où il a été créé. On dit lequel répond ici.
    const serverNote = account => {
      const server = account.server;
      if (!server || !server.name) return null;
      return h('p', { class: 'login-server', text: 'Cet appareil est relié au serveur « ' + server.name + ' »' + (server.address ? ' (' + server.address + ')' : '') + '. Le code doit avoir été créé sur cette machine-là.' });
    };
    const join = async (request, code) => {
      if (code.replace(/\D/g, '').length !== 8) throw new Error('Le code d’invitation contient 8 chiffres.');
      CC.signedIn(await api('/api/auth/register', { phone: request.phone, pin: request.pin, name: request.name, proof: 'invite', invite: code,
        link_username: request.link_username, link_password: request.link_password }));
    };

    // Ordinateur, Mac : le compte existe déjà, créé sur le téléphone.
    function webLogin() {
      const phone = field('Numéro de téléphone', { type: 'tel', autocomplete: 'tel', placeholder: '+243 812 345 678', maxlength: 24, focus: true });
      const pin = pinField('Code secret');
      const go = h('button', { class: 'btn big', type: 'button', text: 'Se connecter', onclick: () => busy(go, async () => CC.signedIn(await api('/api/auth/login', { phone: phone.input.value, pin: pin.input.value }))) });
      onEnter(go, phone, pin);
      step(h('h2', { text: 'CongoChat' }),
        h('p', { class: 'muted', text: message || 'Connectez-vous avec votre numéro de téléphone et votre code secret.' }),
        phone.node, pin.node, go,
        h('p', { class: 'muted small', text: 'Pas encore de compte ? Créez-le dans l’application CongoChat pour Android, qui vérifie votre numéro sur votre carte SIM, ou ici avec un code d’invitation.' }),
        h('button', { class: 'btn ghost', type: 'button', text: 'Créer un compte avec un code d’invitation', onclick: webJoin }),
        h('a', { class: 'link', href: '/download', text: 'Télécharger CongoChat pour Android et Mac' }));
    }

    // Ordinateur, iPhone : pas de carte SIM à interroger, le compte se crée avec un code d'invitation.
    function webJoin() {
      const phone = field('Votre numéro de téléphone', { type: 'tel', autocomplete: 'tel', placeholder: '+243 812 345 678', maxlength: 24, focus: true });
      const go = h('button', { class: 'btn big', type: 'button', text: 'Continuer', onclick: () => busy(go, async () => {
        if (phone.input.value.replace(/\D/g, '').length < 7) throw new Error('Saisissez votre numéro de téléphone, avec l’indicatif du pays.');
        const info = await api('/api/auth/check', { phone: phone.input.value });
        if (info.registered) { webLogin(); fail(info.phone_text + ' a déjà un compte CongoChat : connectez-vous avec son code secret.'); return; }
        create({ sub: -1, phone: info.phone, text: info.phone_text, server: info.server }, true);
      }) });
      onEnter(go, phone);
      step(h('h2', { text: 'Créer un compte' }),
        h('p', { class: 'muted', text: 'Demandez un code d’invitation à l’administrateur de votre réseau CongoNet pour votre numéro : c’est gratuit.' }),
        phone.node, go,
        h('button', { class: 'btn ghost', type: 'button', text: 'J’ai déjà un compte', onclick: webLogin }));
    }

    // Téléphone : choisir une carte SIM, ou saisir le numéro de l'une d'elles.
    function start() {
      if (!CC.phone) { webLogin(); return; }
      proving = null;
      let typed = { sub: -1, country: '' };
      const sims = h('div', { class: 'login-sims' });
      const manual = field('Numéro de téléphone', { type: 'tel', autocomplete: 'tel', placeholder: '+243 812 345 678', maxlength: 24 });
      const go = h('button', { class: 'btn big', type: 'button', text: 'Continuer', onclick: () => busy(go, () => choose(Object.assign({}, typed, { number: manual.input.value }))) });
      onEnter(go, manual);
      const detect = h('button', { class: 'btn big', type: 'button', text: 'Détecter mes numéros', onclick: async () => paint(await CC.askNative('sims', () => CC.native.phoneSims(true)), true) });
      const typing = h('div', { class: 'login-typing' }, manual.node, go);
      const why = h('p', { class: 'muted small', text: 'Android demandera l’accès au téléphone : il sert uniquement à lire le numéro de vos cartes SIM.' });
      function paint(data, asked) {
        const list = data.sims || [];
        detect.hidden = why.hidden = !!data.granted;
        manual.node.firstChild.textContent = list.length ? 'Autre numéro de ce téléphone' : 'Numéro de téléphone';
        sims.replaceChildren(...list.map(sim => h('button', { class: 'sim', type: 'button', onclick: e => {
          if (sim.number) { busy(e.currentTarget, () => choose(sim)); return; }
          typed = { sub: sim.sub, country: sim.country };
          manual.node.firstChild.textContent = 'Numéro de la SIM ' + sim.slot + (sim.carrier ? ' (' + sim.carrier + ')' : '');
          manual.input.focus();
        } }, icon('sim'), h('span', { class: 'row-text' },
          h('b', { text: sim.number || 'Numéro à saisir' }),
          h('small', { text: 'SIM ' + sim.slot + (sim.carrier ? ' · ' + sim.carrier : '') + (sim.number ? '' : ' · numéro non indiqué par la carte') })))));
        if (data.granted && !list.length) sims.append(h('p', { class: 'muted small', text: 'Aucune carte SIM active dans ce téléphone. Saisissez votre numéro : il sera vérifié par SMS.' }));
        if (asked && !data.granted) fail('Sans cet accès, saisissez votre numéro : il sera vérifié par SMS.');
      }
      step(h('h2', { text: 'Votre numéro' }),
        h('p', { class: 'muted', text: message || 'CongoChat fonctionne avec votre numéro de téléphone. Choisissez la carte SIM à utiliser.' }),
        sims, detect, why, typing);
      CC.askNative('sims', () => CC.native.phoneSims(false)).then(data => paint(data, false));
    }

    async function choose(sim) {
      if ((sim.number || '').replace(/\D/g, '').length < 7) throw new Error('Saisissez votre numéro de téléphone.');
      const info = await api('/api/auth/check', { phone: sim.number, country: sim.country || '' });
      const account = { sub: sim.sub, phone: info.phone, text: info.phone_text, server: info.server };
      if (info.registered) enterCode(account); else create(account);
    }

    function enterCode(account) {
      const pin = pinField('Code secret', true);
      const go = h('button', { class: 'btn big', type: 'button', text: 'Se connecter', onclick: () => busy(go, async () => CC.signedIn(await CC.nativeAuth({ mode: 'login', sub: account.sub, phone: account.phone, pin: pin.input.value }))) });
      onEnter(go, pin);
      step(h('h2', { text: 'Bon retour' }),
        h('p', { class: 'muted', text: account.text + ' a déjà un compte CongoChat. Entrez son code secret.' }),
        pin.node, go,
        h('button', { class: 'btn ghost', type: 'button', text: 'Code oublié ?', onclick: () => fail('Seul l’administrateur de votre réseau CongoNet peut vous donner un nouveau code : il vérifiera que ce numéro est bien le vôtre.') }),
        other());
    }

    function create(account, invited) {
      const name = field('Votre nom', { type: 'text', maxlength: 60, autocomplete: 'name', placeholder: 'Nom affiché à vos contacts', focus: true });
      const pin = pinField('Choisissez un code secret'), again = pinField('Répétez le code');
      const oldUser = field('Ancien identifiant', { type: 'text', maxlength: 42, autocomplete: 'off', autocapitalize: 'none', placeholder: 'nom@congo.cd' });
      const oldPass = field('Ancien mot de passe', { type: 'password', maxlength: 256, autocomplete: 'off' });
      const old = h('div', { class: 'login-old', hidden: true }, oldUser.node, oldPass.node);
      const toggle = h('button', { class: 'btn ghost', type: 'button', text: 'J’avais un compte avec identifiant', onclick: () => { old.hidden = !old.hidden; if (!old.hidden) oldUser.input.focus(); } });
      const invite = invited ? inviteField() : null;
      const go = h('button', { class: 'btn big', type: 'button', text: 'Créer mon compte', onclick: () => busy(go, async () => {
        if (!name.input.value.trim()) throw new Error('Indiquez votre nom.');
        if (!/^\d{6}$/.test(pin.input.value)) throw new Error('Le code secret doit contenir 6 chiffres.');
        if (pin.input.value !== again.input.value) throw new Error('Les deux codes ne sont pas identiques.');
        const request = { mode: 'register', sub: account.sub, phone: account.phone, pin: pin.input.value, name: name.input.value.trim(),
          link_username: old.hidden ? '' : oldUser.input.value.trim(), link_password: old.hidden ? '' : oldPass.input.value };
        if (invite) await join(request, invite.input.value); else await register(account, request);
      }) });
      onEnter(go, invite || again);
      step(h('h2', { text: 'Créer votre compte' }),
        h('p', { class: 'muted', text: account.text + ' n’a pas encore de compte CongoChat.' }),
        name.node, pin.node, again.node,
        h('p', { class: 'muted small', text: 'Ce code secret vous sera demandé pour ouvrir votre compte sur un autre appareil. Ne le donnez à personne.' }),
        invite && invite.node,
        invite && h('p', { class: 'muted small', text: 'Le code à 8 chiffres que l’administrateur de votre réseau vous a remis pour ce numéro.' }),
        invite && serverNote(account),
        old, go, toggle, other());
    }

    // Le compte n'est créé qu'une fois le numéro prouvé sur ce téléphone.
    async function register(account, request) {
      let result = null;
      try { result = await CC.nativeAuth(request); } catch (e) { if (!e.unverified) throw e; }
      if (result) { CC.signedIn(result); return; }
      prove(account, request);
    }

    // Deux preuves possibles : un SMS envoyé à soi-même (payant), ou un code d'invitation de l'administrateur (gratuit).
    function prove(account, request) {
      const waiting = h('p', { class: 'login-wait', hidden: true }, CC.spinner(), h('span', { text: 'En attente du SMS… Envoyez-le, puis revenez ici.' }));
      const open = h('button', { class: 'btn big', type: 'button', text: 'Ouvrir ma messagerie', onclick: () => { fail(''); proving = { account, request, waiting }; CC.native.phoneVerify(account.sub, account.phone); } });
      step(h('h2', { text: 'Ce numéro est-il le vôtre ?' }),
        h('p', { class: 'muted', text: 'Pour le prouver, envoyez-vous un SMS. CongoChat le prépare ; appuyez sur Envoyer dans votre messagerie, puis revenez ici. S’il arrive sur ce téléphone, ' + account.text + ' est bien votre numéro.' }),
        h('p', { class: 'muted small', text: 'Coût : un SMS au tarif de votre opérateur. Avec deux cartes SIM, envoyez-le depuis celle qui porte ce numéro.' }),
        open, waiting,
        h('p', { class: 'muted small', text: 'Pas de crédit ? L’administrateur de votre réseau CongoNet peut vous remettre un code d’invitation : c’est gratuit.' }),
        h('button', { class: 'btn ghost', type: 'button', text: 'J’ai un code d’invitation', onclick: () => invitation(account, request) }),
        other());
    }

    function invitation(account, request) {
      proving = null;
      const code = inviteField(true);
      const go = h('button', { class: 'btn big', type: 'button', text: 'Créer mon compte', onclick: () => busy(go, () => join(request, code.input.value)) });
      onEnter(go, code);
      step(h('h2', { text: 'Code d’invitation' }),
        h('p', { class: 'muted', text: 'Entrez le code à 8 chiffres que l’administrateur de votre réseau CongoNet vous a remis pour ' + account.text + '.' }),
        serverNote(account),
        code.node, go,
        h('button', { class: 'btn ghost', type: 'button', text: 'Vérifier plutôt par SMS', onclick: () => prove(account, request) }),
        other());
    }
    CC.on('native:verify', async data => {
      if (!proving) return;
      if (!data.ok) { proving.waiting.hidden = true; fail(data.error || 'Vérification impossible.'); return; }
      if (data.waiting) { proving.waiting.hidden = false; return; }
      if (data.phone !== proving.account.phone) return;
      const { request, waiting } = proving;
      proving = null;
      waiting.lastChild.textContent = 'Numéro vérifié. Création du compte…';
      try { CC.signedIn(await CC.nativeAuth(request)); } catch (e) { waiting.hidden = true; fail(e.message); }
    });
    start();
  };

  // ------------------------------------------------------------------ structure
  const TABS = [['chats', 'chat', 'Discussions'], ['status', 'status', 'Statuts'], ['calls', 'phone', 'Appels'], ['feed', 'feed', 'Fil'], ['settings', 'settings', 'Réglages']];
  CC.showApp = () => {
    const rail = h('nav', { class: 'rail', 'aria-label': 'Sections' }, h('img', { class: 'rail-logo', src: '/favicon.svg', alt: 'CongoChat' }),
      TABS.map(([id, ic, label]) => h('button', { class: 'tab', type: 'button', id: 'tab-' + id, 'aria-label': label, title: label, onclick: () => CC.switchTab(id) },
        h('span', { class: 'tab-ic' }, icon(ic), h('i', { class: 'tab-badge', hidden: true })), h('span', { class: 'tab-label', text: label }))));
    pane = h('section', { class: 'list-pane', id: 'list-pane' });
    mainPane = h('section', { class: 'main-pane', id: 'main-pane' });
    $('app').replaceChildren(h('div', { class: 'shell', id: 'shell' }, rail, pane, mainPane), h('div', { class: 'offline', id: 'offline', hidden: true, text: 'Connexion au réseau CongoNet…' }));
    showWelcome();
    CC.switchTab('chats');
    handleHash();
  };
  function showWelcome() {
    mainPane.replaceChildren(h('div', { class: 'welcome' }, h('img', { src: '/favicon.svg', alt: '' }), h('h2', { text: 'CongoChat' }),
      h('p', { text: 'Choisissez une discussion à gauche, ou démarrez-en une nouvelle.' }),
      h('button', { class: 'btn', type: 'button', text: 'Nouvelle discussion', onclick: () => CC.openNewChat() }),
      h('p', { class: 'welcome-note' }, icon('lock'), 'Vos messages circulent uniquement sur le réseau CongoNet.')));
  }
  CC.switchTab = id => {
    tab = id;
    for (const [name] of TABS) $('tab-' + name).classList.toggle('on', name === id);
    pane.replaceChildren();
    mounted = (CC.tabs[id] || CC.tabs.chats)(pane) || null;
  };
  CC.currentTab = () => tab;
  CC.refreshTab = () => { if (mounted && mounted.update) mounted.update(); };
  function badges() {
    const unread = state.threads.filter(t => !t.me.archived && (t.unread || t.me.unread_mark)).length;
    setBadge('chats', unread);
    setBadge('status', state.statuses.filter(s => !s.seen && !CC.isMe(s.user_id)).length ? '•' : 0);
    const seen = Number(CC.prefs.get('calls-seen', '0'));
    setBadge('calls', state.calls.filter(c => c.callee_id === state.user.id && !c.accepted_at && c.state !== 'ringing' && c.created_at > seen).length);
    document.title = unread ? `(${unread}) CongoChat` : 'CongoChat';
  }
  function setBadge(name, value) { const b = $('tab-' + name).querySelector('.tab-badge'); b.hidden = !value; b.textContent = value === '•' ? '' : value > 99 ? '99+' : value || ''; b.classList.toggle('dot', value === '•'); }

  CC.on('online', ok => { $('offline').hidden = ok; });
  CC.on('sync', ({ fresh }) => {
    badges();
    for (const message of fresh) if (message.kind !== 'system' && !message.deleted_at && CC.now() - message.created_at < 120) CC.notify(message, state.byId.get(message.thread_id));
    if (mounted && mounted.update && tab !== 'feed' && tab !== 'settings') mounted.update();
    if (convo) convo.onSync();
  });
  setInterval(() => { if (convo) convo.refreshHead(); }, 4000);

  // ------------------------------------------------------------------ liste des discussions
  function ticks(m) {
    if (!CC.isMe(m.sender_id) || m.kind === 'system' || m.deleted_at) return null;
    const st = tickState(m);
    return h('span', { class: 'ticks ' + st, title: { pending: 'Envoi…', failed: 'Non envoyé', sent: 'Envoyé', delivered: 'Distribué', read: 'Lu' }[st] },
      icon(st === 'pending' ? 'clock' : st === 'failed' ? 'info' : st === 'sent' ? 'check' : 'checks'));
  }
  function tickState(m) {
    if (m._pending) return m._failed ? 'failed' : 'pending';
    const r = m.receipts || [];
    if (!r.length) return 'sent';
    return r.every(x => x.read_at) ? 'read' : r.every(x => x.delivered_at) ? 'delivered' : 'sent';
  }
  function typingText(t) {
    const who = t.members.filter(m => !CC.isMe(m.id) && CC.isTyping(m));
    if (!who.length) return '';
    return t.kind === 'direct' ? 'écrit…' : who.length === 1 ? CC.firstName(who[0]) + ' écrit…' : who.length + ' personnes écrivent…';
  }
  function chatItem(t) {
    const last = t.last, typing = typingText(t), draft = drafts.get(t.id);
    const preview = h('span', { class: 'ci-preview' });
    if (typing) preview.append(h('em', { class: 'typing', text: typing }));
    else if (draft && state.active !== t.id) preview.append(h('em', { class: 'draft', text: 'Brouillon : ' }), draft);
    else if (last) {
      const tk = ticks(last);
      if (tk) preview.append(tk);
      if (t.kind === 'group' && last.kind !== 'system' && !CC.isMe(last.sender_id)) preview.append(CC.firstName(last.sender) + ' : ');
      preview.append(CC.preview(last, t));
    } else preview.append(t.kind === 'group' ? 'Groupe créé' : 'Dites bonjour 👋');
    const unread = t.unread || (t.me.unread_mark ? ' ' : 0);
    const el = h('button', { class: 'chat-item' + (state.active === t.id ? ' on' : ''), type: 'button', data: { id: t.id }, onclick: () => CC.openThread(t.id) },
      CC.avatar(t, 52, { presence: true }),
      h('span', { class: 'ci-main' },
        h('span', { class: 'ci-top' }, h('b', { class: 'ci-name', text: CC.titleOf(t) }), t.me.muted ? icon('mute', 'ci-flag') : null,
          h('time', { class: 'ci-time' + (unread ? ' hot' : ''), text: last ? CC.listTime(last.created_at) : '' })),
        h('span', { class: 'ci-bottom' }, preview, t.me.pinned ? icon('pin', 'ci-flag') : null,
          unread ? h('i', { class: 'unread' + (t.me.muted ? ' quiet' : ''), text: t.unread > 99 ? '99+' : t.unread || '' }) : null)));
    el.addEventListener('contextmenu', e => { e.preventDefault(); threadMenu(t, el); });
    longPress(el, () => threadMenu(t, el));
    return el;
  }
  function longPress(el, run) {
    let timer = 0, x = 0, y = 0;
    el.addEventListener('touchstart', e => { x = e.touches[0].clientX; y = e.touches[0].clientY; timer = setTimeout(() => { timer = 0; el.dataset.held = '1'; if (navigator.vibrate) navigator.vibrate(12); run(); }, 480); }, { passive: true });
    el.addEventListener('touchmove', e => { if (timer && Math.hypot(e.touches[0].clientX - x, e.touches[0].clientY - y) > 10) { clearTimeout(timer); timer = 0; } }, { passive: true });
    el.addEventListener('touchend', e => { clearTimeout(timer); timer = 0; if (el.dataset.held) { delete el.dataset.held; e.preventDefault(); } });
    el.addEventListener('touchcancel', () => { clearTimeout(timer); timer = 0; delete el.dataset.held; });
  }
  CC.longPress = longPress;
  const setting = (t, values, done) => CC.run(api('/api/thread-settings', Object.assign({ thread_id: t.id }, values)), done);
  function threadMenu(t, anchor) {
    const header = h('div', { class: 'menu-head' }, CC.avatar(t, 40), h('b', { text: CC.titleOf(t) }));
    CC.menu(anchor, [
      { icon: 'pin', label: t.me.pinned ? 'Désépingler' : 'Épingler', run: () => setting(t, { pinned: !t.me.pinned }) },
      { icon: t.me.muted ? 'bell' : 'mute', label: t.me.muted ? 'Réactiver les notifications' : 'Mettre en sourdine', run: () => setting(t, { muted: !t.me.muted }) },
      { icon: 'archive', label: t.me.archived ? 'Désarchiver' : 'Archiver', run: () => setting(t, { archived: !t.me.archived }, t.me.archived ? 'Discussion désarchivée' : 'Discussion archivée') },
      t.unread || t.me.unread_mark ? { icon: 'checks', label: 'Marquer comme lue', run: () => CC.run(api('/api/read', { thread_id: t.id })) }
        : { icon: 'chat', label: 'Marquer comme non lue', run: () => setting(t, { unread_mark: true }) },
      '-',
      { icon: 'trash', label: 'Effacer les messages', danger: true, run: () => CC.clearThread(t) },
      t.kind === 'group' ? { icon: 'logout', label: 'Quitter le groupe', danger: true, run: () => CC.leaveGroup(t) }
        : { icon: 'trash', label: 'Supprimer la discussion', danger: true, run: () => CC.deleteThread(t) },
    ], { header });
  }
  CC.clearThread = async t => {
    if (!await CC.confirm('Effacer les messages ?', 'Tous les messages de cette discussion seront retirés de vos appareils. Les autres participants les conservent.', 'Effacer', true)) return;
    await CC.run(api('/api/thread-clear', { thread_id: t.id }), 'Messages effacés');
  };
  CC.deleteThread = async t => {
    if (!await CC.confirm('Supprimer la discussion ?', 'La discussion disparaît de votre liste. Elle reviendra si un nouveau message arrive.', 'Supprimer', true)) return;
    if (state.active === t.id) CC.closeThread();
    await CC.run(api('/api/thread-delete', { thread_id: t.id }), 'Discussion supprimée');
  };
  CC.leaveGroup = async t => {
    if (!await CC.confirm('Quitter « ' + CC.titleOf(t) + ' » ?', 'Vous ne recevrez plus les messages de ce groupe.', 'Quitter le groupe', true)) return;
    if (state.active === t.id) CC.closeThread();
    await CC.run(api('/api/group', { thread_id: t.id, action: 'leave' }), 'Vous avez quitté le groupe');
  };

  CC.tabs = {
    chats(root) {
      const input = h('input', { class: 'search-input', type: 'search', placeholder: 'Rechercher une discussion ou un message', 'aria-label': 'Rechercher', autocomplete: 'off' });
      input.value = search;
      const chips = h('div', { class: 'chips' });
      const list = h('div', { class: 'scroll', id: 'chat-list' });
      const setFilter = id => { filter = id; update(); };
      input.addEventListener('input', () => {
        search = input.value.trim();
        clearTimeout(searchTimer);
        searchHits = null;
        if (search.length >= 2) searchTimer = setTimeout(async () => {
          const q = search;
          try {
            const [found, people] = await Promise.all([api('/api/search?q=' + encodeURIComponent(q)), api('/api/users?q=' + encodeURIComponent(q))]);
            if (q === search) { searchHits = { messages: found.messages, users: people.users }; update(); }
          } catch (error) { CC.fail(error); }
        }, 280);
        update();
      });
      function update() {
        chips.replaceChildren(...[['all', 'Toutes'], ['unread', 'Non lues'], ['groups', 'Groupes'], ['archived', 'Archivées']].map(([id, label]) => {
          const count = id === 'unread' ? state.threads.filter(t => !t.me.archived && (t.unread || t.me.unread_mark)).length : id === 'archived' ? state.threads.filter(t => t.me.archived).length : 0;
          if (id === 'archived' && !count && filter !== 'archived') return null;
          return h('button', { class: 'chip' + (filter === id ? ' on' : ''), type: 'button', onclick: () => setFilter(id) }, label, count ? h('i', { text: count }) : null);
        }).filter(Boolean));
        const q = search.toLowerCase();
        let threads = state.threads.filter(t => filter === 'archived' ? t.me.archived : !t.me.archived || q);
        if (filter === 'unread') threads = threads.filter(t => t.unread || t.me.unread_mark || t.id === state.active);
        if (filter === 'groups') threads = threads.filter(t => t.kind === 'group');
        if (q) threads = threads.filter(t => CC.titleOf(t).toLowerCase().includes(q) || (t.kind === 'direct' && (CC.peerOf(t).phone || '').includes(q.replace(/[^0-9]/g, '') || '§')));
        threads.sort((a, b) => (b.me.pinned - a.me.pinned) || (b.updated_at - a.updated_at));
        const nodes = threads.map(chatItem);
        if (q && searchHits) {
          const known = new Set(state.threads.filter(t => t.kind === 'direct').map(t => CC.peerOf(t).id));
          const people = searchHits.users.filter(u => !known.has(u.id));
          if (people.length) nodes.push(h('h4', { class: 'section', text: 'Contacts sur CongoChat' }), ...people.map(u => CC.row({ lead: CC.avatar(u, 44), title: CC.nameOf(u), text: CC.handleOf(u), onclick: () => CC.startChat(u.id) })));
          if (searchHits.messages.length) nodes.push(h('h4', { class: 'section', text: 'Messages' }), ...searchHits.messages.map(m => {
            const t = state.byId.get(m.thread_id);
            return t ? h('button', { class: 'chat-item', type: 'button', onclick: () => CC.openThread(t.id, { focus: m }) }, CC.avatar(t, 44),
              h('span', { class: 'ci-main' }, h('span', { class: 'ci-top' }, h('b', { class: 'ci-name', text: CC.titleOf(t) }), h('time', { class: 'ci-time', text: CC.listTime(m.created_at) })),
                h('span', { class: 'ci-bottom' }, h('span', { class: 'ci-preview', text: (CC.isMe(m.sender_id) ? 'Vous : ' : '') + CC.preview(m, t) })))) : null;
          }).filter(Boolean));
        }
        if (!nodes.length) {
          nodes.push(!state.ready ? CC.spinner() : q ? CC.empty('search', 'Aucun résultat', search.length < 2 ? 'Saisissez au moins deux lettres.' : 'Aucune discussion ni aucun message ne correspond à « ' + search + ' ».')
            : filter === 'unread' ? CC.empty('checks', 'Tout est lu', 'Vous n’avez aucun message en attente.')
              : filter === 'archived' ? CC.empty('archive', 'Aucune discussion archivée')
                : filter === 'groups' ? CC.empty('users', 'Aucun groupe', 'Réunissez famille, amis ou collègues dans une même discussion.', h('button', { class: 'btn', type: 'button', text: 'Créer un groupe', onclick: () => CC.openNewGroup() }))
                  : CC.empty('chat', 'Aucune discussion', 'Écrivez à l’un de vos contacts, ou saisissez le numéro d’une personne qui a CongoChat.', h('button', { class: 'btn', type: 'button', text: 'Nouvelle discussion', onclick: () => CC.openNewChat() })));
        }
        const top = list.scrollTop;
        list.replaceChildren(...nodes);
        list.scrollTop = top;
      }
      root.append(
        h('header', { class: 'bar' }, h('h1', { text: 'CongoChat' }),
          iconButton('edit', 'Nouvelle discussion', () => CC.openNewChat()),
          iconButton('more', 'Menu', e => CC.menu(e.currentTarget, [
            { icon: 'users', label: 'Nouveau groupe', run: () => CC.openNewGroup() },
            { icon: 'star', label: 'Messages favoris', run: () => CC.openStarred() },
            { icon: 'checks', label: 'Tout marquer comme lu', run: () => Promise.all(state.threads.filter(t => t.unread || t.me.unread_mark).map(t => api('/api/read', { thread_id: t.id }))).catch(CC.fail) },
            { icon: 'settings', label: 'Réglages', run: () => CC.switchTab('settings') },
          ], { alignRight: true }))),
        h('label', { class: 'search' }, icon('search'), input), chips, list,
        h('button', { class: 'fab', type: 'button', title: 'Nouvelle discussion', 'aria-label': 'Nouvelle discussion', onclick: () => CC.openNewChat() }, icon('edit')));
      update();
      return { update };
    },
  };

  // ------------------------------------------------------------------ conversation
  CC.waitThread = async id => {
    for (let i = 0; i < 30 && !state.byId.has(id); i++) { CC.resync(); await new Promise(r => setTimeout(r, 200)); }
    return state.byId.get(id);
  };
  CC.startChat = async userId => {
    try {
      const { id } = await api('/api/threads', { user_ids: [userId] });
      if (await CC.waitThread(id)) CC.openThread(id);
    } catch (error) { CC.fail(error); }
  };
  CC.closeThread = () => { if (convo) { if (window.innerWidth <= 820 && convo.backPushed) CC.goBack(); else closeConvo(); } };
  function closeConvo() {
    if (!convo) return;
    convo.destroy();
    convo = null;
    state.active = '';
    if (CC.native) CC.native.setActiveThread('');
    $('shell').classList.remove('chat-open');
    showWelcome();
    CC.refreshTab();
  }
  CC.openThread = (id, options = {}) => {
    const thread = state.byId.get(id);
    if (!thread) return;
    if (convo && convo.id === id) { if (options.focus) convo.focus(options.focus); return; }
    const hadConvo = !!convo;
    if (convo) convo.destroy();
    state.active = id;
    if (CC.native) CC.native.setActiveThread(id);
    convo = conversation(thread, options);
    convo.backPushed = hadConvo ? true : false;
    if (window.innerWidth <= 820 && !hadConvo) { CC.pushBack(closeConvo); convo.backPushed = true; }
    $('shell').classList.add('chat-open');
    CC.refreshTab();
  };

  function linkify(text) {
    const out = [], re = /(https?:\/\/[^\s<]+[^\s<.,;:!?)\]}'"»])/g;
    let last = 0, match;
    while ((match = re.exec(text))) {
      if (match.index > last) out.push(text.slice(last, match.index));
      out.push(h('a', { href: match[0], target: '_blank', rel: 'noopener noreferrer', text: match[0] }));
      last = match.index + match[0].length;
    }
    if (last < text.length) out.push(text.slice(last));
    return out;
  }
  const onlyEmoji = text => text.length <= 12 && /^(\p{Extended_Pictographic}|\p{Emoji_Component}|\s)+$/u.test(text) && /\p{Extended_Pictographic}/u.test(text);

  // Lecteur audio : un seul son à la fois.
  let playing = null;
  function audioPlayer(src, meta, onFirstPlay) {
    const audio = new Audio();
    audio.preload = 'none';
    const wave = (meta && meta.wave && meta.wave.length ? meta.wave : null);
    const button = h('button', { class: 'ap-btn', type: 'button', 'aria-label': 'Lire' }, icon('play', 'solid'));
    const bars = h('div', { class: 'ap-wave' + (wave ? '' : ' flat') }, wave ? wave.map(v => h('i', { style: { height: Math.max(12, Math.round(v / 31 * 100)) + '%' } })) : h('i', { class: 'ap-fill' }));
    const time = h('span', { class: 'ap-time', text: meta && meta.duration ? CC.duration(meta.duration) : '0:00' });
    const speed = h('button', { class: 'ap-speed', type: 'button', text: '1×', 'aria-label': 'Vitesse de lecture', hidden: true });
    const total = () => (isFinite(audio.duration) && audio.duration) || (meta && meta.duration) || 0;
    let started = false;
    const paint = () => {
      const ratio = total() ? Math.min(1, audio.currentTime / total()) : 0;
      if (wave) { const n = Math.round(ratio * bars.children.length); [...bars.children].forEach((b, i) => b.classList.toggle('on', i < n)); }
      else bars.firstChild.style.width = ratio * 100 + '%';
      time.textContent = CC.duration(audio.paused && !audio.currentTime ? total() : audio.currentTime);
    };
    const setIcon = () => { button.replaceChildren(icon(audio.paused ? 'play' : 'pause', 'solid')); button.setAttribute('aria-label', audio.paused ? 'Lire' : 'Pause'); speed.hidden = audio.paused && !audio.currentTime; };
    button.onclick = () => {
      if (!audio.src) audio.src = src;
      if (audio.paused) {
        if (playing && playing !== audio) playing.pause();
        playing = audio;
        audio.play().catch(() => CC.toast('Lecture impossible sur cet appareil.', { error: true }));
        if (!started) { started = true; if (onFirstPlay) onFirstPlay(); }
      } else audio.pause();
    };
    speed.onclick = () => { audio.playbackRate = audio.playbackRate === 1 ? 1.5 : audio.playbackRate === 1.5 ? 2 : 1; speed.textContent = String(audio.playbackRate).replace('.', ',') + '×'; };
    bars.onclick = e => { if (!total()) return; const r = bars.getBoundingClientRect(); if (!audio.src) audio.src = src; audio.currentTime = Math.max(0, Math.min(1, (e.clientX - r.left) / r.width)) * total(); paint(); };
    audio.addEventListener('timeupdate', paint);
    audio.addEventListener('play', setIcon);
    audio.addEventListener('pause', setIcon);
    audio.addEventListener('ended', () => { audio.currentTime = 0; setIcon(); paint(); });
    const el = h('div', { class: 'ap' }, button, h('div', { class: 'ap-mid' }, bars, h('div', { class: 'ap-meta' }, time, speed)));
    el._stop = () => audio.pause();
    return el;
  }
  CC.audioPlayer = audioPlayer;

  function conversation(thread, options) {
    const id = thread.id, cache = CC.cacheFor(id), nodes = new Map();
    let t = thread, reply = null, editing = null, atBottom = true, unseen = 0, unreadFrom = null, firstPaint = true, typingSent = 0, recorder = null, emojiOpen = false, destroyed = false;
    const mediaUrl = m => '/api/media/' + m.id;

    // ----- en-tête
    const title = h('b', { class: 'ch-name' }), sub = h('small', { class: 'ch-sub' });
    const headAvatar = h('span', { class: 'ch-av' });
    const callButtons = h('span', { class: 'ch-actions' });
    const head = h('header', { class: 'bar chat-head' },
      iconButton('back', 'Retour aux discussions', () => CC.closeThread(), 'only-narrow'),
      h('button', { class: 'ch-id', type: 'button', onclick: () => CC.openInfo(t) }, headAvatar, h('span', { class: 'ch-text' }, title, sub)),
      callButtons,
      iconButton('more', 'Options', e => CC.menu(e.currentTarget, [
        { icon: 'info', label: t.kind === 'group' ? 'Infos du groupe' : 'Infos du contact', run: () => CC.openInfo(t) },
        { icon: 'image', label: 'Médias et documents', run: () => CC.openGallery(t) },
        { icon: t.me.muted ? 'bell' : 'mute', label: t.me.muted ? 'Réactiver les notifications' : 'Mettre en sourdine', run: () => setting(t, { muted: !t.me.muted }) },
        '-',
        { icon: 'trash', label: 'Effacer les messages', danger: true, run: () => CC.clearThread(t) },
        t.kind === 'group' ? { icon: 'logout', label: 'Quitter le groupe', danger: true, run: () => CC.leaveGroup(t) }
          : { icon: 'block', label: CC.isBlocked(CC.peerOf(t).id) ? 'Débloquer' : 'Bloquer', danger: true, run: () => CC.toggleBlock(CC.peerOf(t)) },
      ], { alignRight: true })));
    let headKey = '';
    function refreshHead() {
      t = state.byId.get(id) || t;
      const peer = CC.peerOf(t), typing = typingText(t);
      const subtitle = typing || (t.kind === 'group' ? t.members.map(m => CC.isMe(m.id) ? 'Vous' : CC.firstName(m)).join(', ') : CC.lastSeen(peer));
      const key = [CC.titleOf(t), subtitle, t.avatar_version, peer && peer.avatar_version, peer && CC.isOnline(peer)].join('|');
      if (key === headKey) return;
      headKey = key;
      title.textContent = CC.titleOf(t);
      sub.textContent = subtitle;
      sub.classList.toggle('typing', !!typing);
      headAvatar.replaceChildren(CC.avatar(t, 40, { presence: true }));
      callButtons.replaceChildren(...(t.kind === 'direct' ? [iconButton('video', 'Appel vidéo', () => CC.startCall(t, 'video')), iconButton('phone', 'Appel audio', () => CC.startCall(t, 'audio'))] : []));
    }

    // ----- messages
    const box = h('div', { class: 'msgs', role: 'log', 'aria-label': 'Messages' });
    const jump = h('button', { class: 'jump', type: 'button', hidden: true, 'aria-label': 'Aller aux derniers messages', onclick: () => toBottom(true) }, icon('down'), h('i', { hidden: true }));
    const wrap = h('div', { class: 'msgs-wrap' }, box, jump);
    function toBottom(smooth) { box.scrollTo({ top: box.scrollHeight, behavior: smooth ? 'smooth' : 'auto' }); unseen = 0; paintJump(); }
    function paintJump() { jump.hidden = atBottom; const b = jump.querySelector('i'); b.hidden = !unseen; b.textContent = unseen; }
    box.addEventListener('scroll', () => {
      atBottom = box.scrollHeight - box.scrollTop - box.clientHeight < 80;
      if (atBottom) unseen = 0;
      paintJump();
      if (box.scrollTop < 120 && cache.hasMore && !cache.loading) {
        const before = box.scrollHeight;
        CC.loadMessages(id, true).then(() => { if (destroyed) return; render(); box.scrollTop += box.scrollHeight - before; }).catch(CC.fail);
      }
    }, { passive: true });

    function replyBlock(m) {
      const r = m.reply;
      const mine = CC.isMe(r.sender_id);
      return h('button', { class: 'quote', type: 'button', style: { '--tint': mine ? 'var(--azur)' : CC.tint(r.sender_id) }, onclick: () => focus(r) },
        h('b', { text: mine ? 'Vous' : r.sender_name }), h('span', { text: r.deleted ? 'Message supprimé' : CC.preview({ kind: r.kind, body: r.body, filename: r.filename, meta: { voice: r.voice } }) }));
    }
    function body(m) {
      const out = [], pending = !!m._pending;
      const src = pending ? m._url : mediaUrl(m);
      if (m.meta && m.meta.status) out.push(h('div', { class: 'quote status-quote' }, h('b', { text: 'Statut' }), h('span', { text: m.meta.status.kind === 'text' ? m.meta.status.body : (m.meta.status.kind === 'video' ? '🎥 Vidéo' : '📷 Photo') + (m.meta.status.body ? ' ' + m.meta.status.body : '') })));
      if (m.reply) out.push(replyBlock(m));
      if (m.kind === 'image' || m.kind === 'video') {
        const meta = m.meta || {}, ratio = meta.w && meta.h ? Math.max(0.5, Math.min(2, meta.w / meta.h)) : 1;
        const media = m.kind === 'image' ? h('img', { src, alt: m.body || 'Photo', loading: 'lazy' })
          : h('video', { src: src + (pending ? '' : '#t=0.1'), preload: 'metadata', muted: true, playsinline: true });
        const frame = h('button', { class: 'media ' + m.kind, type: 'button', 'aria-label': m.kind === 'image' ? 'Ouvrir la photo' : 'Lire la vidéo', style: { '--ratio': String(ratio) }, onclick: () => { if (!pending) CC.openViewer(cache.list.filter(x => (x.kind === 'image' || x.kind === 'video') && !x.deleted_at), m.id); } }, media,
          m.kind === 'video' ? h('span', { class: 'media-play' }, icon('play', 'solid')) : null,
          m.kind === 'video' && meta.duration ? h('span', { class: 'media-len', text: CC.duration(meta.duration) }) : null,
          pending && !m._failed ? h('span', { class: 'media-progress' }, h('i', { style: { width: Math.round((m._progress || 0) * 100) + '%' } })) : null);
        out.push(frame);
      } else if (m.kind === 'audio') {
        const incoming = !CC.isMe(m.sender_id);
        const player = audioPlayer(src, m.meta, incoming && !pending ? () => api('/api/played', { message_id: m.id }).catch(() => {}) : null);
        if (m.meta && m.meta.voice) player.prepend(h('span', { class: 'ap-who' }, CC.avatar(m.sender || CC.me(), 40), h('i', { class: 'ap-mic' + (m.receipts && m.receipts.length && m.receipts.every(r => r.played_at) ? ' played' : '') }, icon('mic'))));
        else out.push(h('div', { class: 'file-name', text: m.filename }));
        out.push(player);
      } else if (m.kind === 'file') {
        out.push(h('button', { class: 'file', type: 'button', onclick: () => { if (!pending) CC.download(m); } }, h('span', { class: 'file-ic' }, icon('file')),
          h('span', { class: 'file-text' }, h('b', { text: m.filename || 'Document' }), h('small', { text: (m.filename.includes('.') ? m.filename.split('.').pop().toUpperCase() + ' · ' : '') + CC.size(m.media_size || 0) })),
          pending ? null : icon('download')));
        if (pending && !m._failed) out.push(h('span', { class: 'media-progress inline' }, h('i', { style: { width: Math.round((m._progress || 0) * 100) + '%' } })));
      }
      if (m.body) out.push(h('div', { class: 'text' + (m.kind === 'text' && onlyEmoji(m.body) ? ' jumbo' : '') }, linkify(m.body)));
      return out;
    }
    function reactions(m) {
      if (!m.reactions || !m.reactions.length) return null;
      const groups = new Map();
      for (const r of m.reactions) groups.set(r.emoji, (groups.get(r.emoji) || []).concat(r.user_id));
      return h('div', { class: 'reacts' }, [...groups].map(([emoji, users]) => h('button', {
        class: 'react' + (users.includes(state.user.id) ? ' mine' : ''), type: 'button', title: users.map(u => CC.isMe(u) ? 'Vous' : CC.nameOf(CC.member(t, u))).join(', '),
        onclick: () => react(m, users.includes(state.user.id) ? '' : emoji),
      }, emoji, users.length > 1 ? h('i', { text: users.length }) : null)));
    }
    function build(m, first, lastOfRun) {
      if (m.kind === 'system') return h('div', { class: 'sys', data: { id: m.id } }, h('span', { text: CC.systemText(m, t) }));
      const mine = CC.isMe(m.sender_id), deleted = !!m.deleted_at;
      const bubble = h('div', { class: 'bubble' + (deleted ? ' deleted' : '') + (m.kind === 'image' || m.kind === 'video' ? ' has-media' : '') });
      if (!mine && t.kind === 'group' && first) bubble.append(h('b', { class: 'sender', style: { color: CC.tint(m.sender_id) }, text: CC.nameOf(m.sender) }));
      if (m.forwarded && !deleted) bubble.append(h('span', { class: 'fwd' }, icon('forward'), 'Transféré'));
      if (deleted) bubble.append(h('div', { class: 'text' }, icon('block'), mine ? 'Vous avez supprimé ce message' : 'Ce message a été supprimé'));
      else bubble.append(...body(m));
      bubble.append(h('span', { class: 'meta' }, m.starred ? icon('star', 'solid meta-star') : null, m.edited_at && !deleted ? 'modifié ' : '', CC.clock(m.created_at), ticks(m)));
      const row = h('div', { class: 'msg ' + (mine ? 'out' : 'in') + (first ? ' first' : '') + (lastOfRun ? ' last' : ''), data: { id: m.id } });
      if (!mine && t.kind === 'group') row.append(lastOfRun ? CC.avatar(m.sender, 28) : h('span', { class: 'av-gap' }));
      const col = h('div', { class: 'msg-col' }, bubble, deleted ? null : reactions(m));
      row.append(col);
      if (m._failed) row.append(iconButton('retry', 'Réessayer l’envoi', () => m._retry(), 'retry'));
      if (!m._pending && !deleted) {
        const open = anchor => messageMenu(m, anchor);
        bubble.append(iconButton('down', 'Actions du message', e => { e.stopPropagation(); open(e.currentTarget); }, 'bubble-more'));
        bubble.addEventListener('contextmenu', e => { if (e.target.closest('a')) return; e.preventDefault(); open(bubble); });
        longPress(bubble, () => open(null));
        bubble.addEventListener('dblclick', () => setReply(m));
      } else if (deleted && !m._pending) {
        bubble.addEventListener('contextmenu', e => { e.preventDefault(); messageMenu(m, bubble); });
        longPress(bubble, () => messageMenu(m, null));
      }
      return row;
    }
    function render() {
      const list = cache.list.concat(cache.pending.filter(p => p.thread_id === id));
      const wanted = [];
      const keep = (key, sig, make) => {
        let entry = nodes.get(key);
        if (!entry || entry.sig !== sig) { if (entry && entry.el._stopAll) entry.el._stopAll(); entry = { sig, el: make() }; nodes.set(key, entry); }
        entry.used = true;
        wanted.push(entry.el);
      };
      for (const entry of nodes.values()) entry.used = false;
      if (cache.loading && cache.loaded) keep('loading', '1', () => h('div', { class: 'sys' }, CC.spinner()));
      else if (cache.loaded && !cache.hasMore && list.length) keep('start', t.kind, () => h('div', { class: 'sys start' }, h('span', {}, icon('lock'), t.kind === 'group' ? 'Début du groupe. Les messages restent sur le réseau CongoNet.' : 'Début de la discussion. Les messages restent sur le réseau CongoNet.')));
      list.forEach((m, i) => {
        const prev = list[i - 1], next = list[i + 1];
        if (!prev || !CC.sameDay(prev.created_at, m.created_at)) keep('day' + CC.dayLabel(m.created_at) + m.created_at, '1', () => h('div', { class: 'sys day' }, h('span', { text: CC.dayLabel(m.created_at) })));
        if (unreadFrom === m.id) keep('unread', '1', () => h('div', { class: 'sys unread-line' }, h('span', { text: 'Messages non lus' })));
        const first = !prev || prev.sender_id !== m.sender_id || prev.kind === 'system' || !CC.sameDay(prev.created_at, m.created_at) || m.created_at - prev.created_at > 600;
        const lastOfRun = !next || next.sender_id !== m.sender_id || next.kind === 'system' || !CC.sameDay(next.created_at, m.created_at) || next.created_at - m.created_at > 600;
        const sig = [m.revision, m.edited_at, m.deleted_at, m.starred, JSON.stringify(m.reactions || 0), tickState(m), first, lastOfRun, m._failed, m.kind === 'audio' && m.receipts ? m.receipts.every(r => r.played_at) : '', m._pending && (m.kind === 'text' ? '' : Math.round((m._progress || 0) * 20)), m.sender && m.sender.avatar_version].join('|');
        keep(m.id || m.client_id, sig, () => build(m, first, lastOfRun));
      });
      if (cache.loaded && !list.length) keep('empty', '1', () => h('div', { class: 'sys start' }, h('span', { text: t.kind === 'group' ? 'Écrivez le premier message du groupe.' : 'Aucun message pour l’instant. Dites bonjour 👋' })));
      if (!cache.loaded) keep('spin', '1', () => h('div', { class: 'sys' }, CC.spinner()));
      for (const [key, entry] of nodes) if (!entry.used) nodes.delete(key);
      let node = box.firstChild;
      for (const el of wanted) { if (node === el) node = node.nextSibling; else box.insertBefore(el, node); }
      while (node) { const next = node.nextSibling; node.remove(); node = next; }
    }
    function focus(target) {
      const find = () => box.querySelector(`[data-id="${CSS.escape(target.id)}"]`);
      const show = el => { el.scrollIntoView({ block: 'center', behavior: 'smooth' }); el.classList.add('flash'); setTimeout(() => el.classList.remove('flash'), 1600); };
      const el = find();
      if (el) { show(el); return; }
      (async () => {
        for (let i = 0; i < 12 && cache.hasMore && !find(); i++) { await CC.loadMessages(id, true); render(); }
        const found = find();
        if (found) show(found); else CC.toast('Ce message n’est plus disponible.');
      })().catch(CC.fail);
    }

    // ----- actions sur un message
    const react = (m, emoji) => CC.run(api('/api/react', { message_id: m.id, emoji }));
    function messageMenu(m, anchor) {
      if (m.deleted_at) { CC.menu(anchor, [{ icon: 'trash', label: 'Retirer de mes messages', danger: true, run: () => CC.run(api('/api/hide', { message_ids: [m.id] })) }]); return; }
      const mine = CC.isMe(m.sender_id), mineReaction = (m.reactions.find(r => CC.isMe(r.user_id)) || {}).emoji;
      let menu;
      const header = h('div', { class: 'quick-reacts' }, QUICK.map(e => h('button', { class: mineReaction === e ? 'on' : '', type: 'button', text: e, 'aria-label': 'Réagir ' + e, onclick: () => { menu.close(); react(m, mineReaction === e ? '' : e); } })),
        iconButton('plus', 'Autre réaction', () => { menu.close(); setTimeout(() => emojiSheet(e => react(m, e)), 200); }));
      const canWrite = !(t.announce && t.me.role !== 'admin');
      const media = ['image', 'video', 'audio', 'file'].includes(m.kind);
      menu = CC.menu(anchor, [
        canWrite ? { icon: 'reply', label: 'Répondre', run: () => setReply(m) } : null,
        { icon: 'forward', label: 'Transférer', run: () => CC.forward([m]) },
        m.body ? { icon: 'copy', label: 'Copier le texte', run: () => navigator.clipboard.writeText(m.body).then(() => CC.toast('Texte copié'), () => CC.toast('Copie impossible', { error: true })) } : null,
        { icon: 'star', label: m.starred ? 'Retirer des favoris' : 'Ajouter aux favoris', run: () => CC.run(api('/api/star', { message_id: m.id, starred: !m.starred })) },
        media ? { icon: 'download', label: 'Télécharger', run: () => CC.download(m) } : null,
        mine && CC.now() - m.created_at < 900 && (m.kind === 'text' || m.kind === 'image' || m.kind === 'video') ? { icon: 'edit', label: m.kind === 'text' ? 'Modifier' : 'Modifier la légende', run: () => setEdit(m) } : null,
        mine ? { icon: 'info', label: 'Infos du message', run: () => messageInfo(m) } : null,
        '-',
        { icon: 'trash', label: 'Supprimer', danger: true, run: () => deleteMessage(m) },
      ], { header, alignRight: mine });
    }
    function messageInfo(m) {
      const rows = m.receipts.map(r => {
        const person = CC.member(t, r.user_id);
        const text = r.read_at ? 'Lu ' + CC.listTime(r.read_at) + ' à ' + CC.clock(r.read_at) : r.delivered_at ? 'Distribué ' + CC.listTime(r.delivered_at) + ' à ' + CC.clock(r.delivered_at) : 'Envoyé, pas encore distribué';
        return CC.row({ lead: CC.avatar(person, 40), title: CC.nameOf(person), text, trail: h('span', { class: 'ticks ' + (r.read_at ? 'read' : r.delivered_at ? 'delivered' : 'sent') }, icon(r.delivered_at ? 'checks' : 'check')) });
      });
      CC.modal([h('h3', { text: 'Infos du message' }), h('p', { class: 'muted', text: 'Envoyé ' + CC.dayLabel(m.created_at).toLowerCase() + ' à ' + CC.clock(m.created_at) }), h('div', { class: 'rows' }, rows.length ? rows : h('p', { class: 'muted', text: 'Aucun destinataire.' })),
        h('p', { class: 'muted small', text: 'L’heure de lecture n’apparaît que si vous et votre correspondant partagez les confirmations de lecture.' })], { kind: 'dialog', label: 'Infos du message' });
    }
    function deleteMessage(m) {
      const mine = CC.isMe(m.sender_id), admin = t.kind === 'group' && t.me.role === 'admin';
      let m2;
      const act = (path, payload, done) => { m2.close(); CC.run(api(path, payload), done); };
      m2 = CC.modal([h('h3', { text: 'Supprimer ce message ?' }), h('div', { class: 'stack' },
        mine || admin ? h('button', { class: 'btn danger', type: 'button', text: 'Supprimer pour tout le monde', onclick: () => act('/api/delete', { message_id: m.id }, 'Message supprimé pour tout le monde') }) : null,
        h('button', { class: 'btn ghost danger', type: 'button', text: 'Supprimer pour moi', onclick: () => act('/api/hide', { message_ids: [m.id] }, 'Message supprimé pour vous') }),
        h('button', { class: 'btn ghost', type: 'button', text: 'Annuler', onclick: () => m2.close() }))], { kind: 'dialog', label: 'Supprimer' });
    }
    function emojiSheet(pick) {
      let m;
      m = CC.modal([h('h3', { text: 'Choisir une réaction' }), emojiGrid(e => { m.close(); pick(e); })], { kind: 'sheet', label: 'Réactions', noFocus: true });
    }
    function emojiGrid(pick) {
      const names = Object.keys(EMOJI), grid = h('div', { class: 'emoji-grid' });
      const tabs = h('div', { class: 'emoji-tabs' });
      const show = name => {
        [...tabs.children].forEach(b => b.classList.toggle('on', b.dataset.name === name));
        grid.replaceChildren(...EMOJI[name].split(' ').map(e => h('button', { type: 'button', text: e, onclick: () => pick(e) })));
        grid.scrollTop = 0;
      };
      names.forEach(name => tabs.append(h('button', { type: 'button', data: { name }, text: name, onclick: () => show(name) })));
      show(names[0]);
      return h('div', { class: 'emoji' }, tabs, grid);
    }

    // ----- zone de saisie
    const input = h('textarea', { class: 'input', rows: 1, placeholder: 'Message', 'aria-label': 'Écrire un message', maxlength: 8000 });
    input.value = drafts.get(id) || '';
    const sendBtn = iconButton('send', 'Envoyer', () => submit(), 'send');
    const micBtn = iconButton('mic', 'Enregistrer un message vocal', () => record(), 'send');
    const context = h('div', { class: 'compose-context', hidden: true });
    const emojiPanel = h('div', { class: 'emoji-panel', hidden: true });
    const fileInput = (accept, capture) => { const i = h('input', { type: 'file', hidden: true, multiple: !capture, accept }); if (capture) i.setAttribute('capture', capture); i.addEventListener('change', () => { const files = [...i.files]; i.value = ''; if (files.length) previewFiles(files, accept === '*/*'); }); return i; };
    const mediaInput = fileInput('image/*,video/*'), docInput = fileInput('*/*'), cameraInput = fileInput('image/*', 'environment');
    const composeRow = h('div', { class: 'compose-row' },
      iconButton('smile', 'Émojis', () => toggleEmoji()),
      h('div', { class: 'input-wrap' }, input),
      iconButton('attach', 'Joindre un fichier', e => CC.menu(e.currentTarget, [
        { icon: 'image', label: 'Photos et vidéos', run: () => mediaInput.click() },
        'ontouchstart' in window ? { icon: 'camera', label: 'Prendre une photo', run: () => cameraInput.click() } : null,
        { icon: 'file', label: 'Document', run: () => docInput.click() },
      ])),
      sendBtn, micBtn);
    const locked = h('div', { class: 'compose-locked', hidden: true });
    const footer = h('footer', { class: 'compose' }, context, emojiPanel, composeRow, locked, mediaInput, docInput, cameraInput);
    function autosize() { input.style.height = 'auto'; input.style.height = Math.min(input.scrollHeight, 140) + 'px'; }
    function paintSend() { const has = input.value.trim().length > 0 || !!editing; sendBtn.hidden = !has; micBtn.hidden = has; }
    function paintContext() {
      const m = editing || reply;
      context.hidden = !m;
      if (!m) return;
      context.replaceChildren(h('div', { class: 'quote', style: { '--tint': editing || CC.isMe(m.sender_id) ? 'var(--azur)' : CC.tint(m.sender_id) } },
        h('b', { text: editing ? 'Modifier le message' : 'Répondre à ' + (CC.isMe(m.sender_id) ? 'vous-même' : CC.nameOf(m.sender)) }), h('span', { text: CC.preview(m, t) })),
        iconButton('close', 'Annuler', () => { if (editing) input.value = ''; reply = editing = null; paintContext(); paintSend(); autosize(); }));
    }
    function setReply(m) { editing = null; reply = m; paintContext(); input.focus(); }
    function setEdit(m) { reply = null; editing = m; input.value = m.body; paintContext(); paintSend(); autosize(); input.focus(); }
    function toggleEmoji(force) {
      emojiOpen = force === undefined ? !emojiOpen : force;
      emojiPanel.hidden = !emojiOpen;
      if (emojiOpen && !emojiPanel.firstChild) emojiPanel.append(emojiGrid(e => { const s = input.selectionStart, end = input.selectionEnd; input.setRangeText(e, s, end, 'end'); input.dispatchEvent(new Event('input')); if (window.innerWidth > 820) input.focus(); }));
      if (emojiOpen && atBottom) requestAnimationFrame(() => toBottom());
    }
    function paintLock() {
      const peer = CC.peerOf(t);
      const reason = t.announce && t.me.role !== 'admin' ? 'Seuls les administrateurs peuvent écrire dans ce groupe.' : peer && CC.isBlocked(peer.id) ? 'Vous avez bloqué ce contact.' : '';
      locked.hidden = !reason;
      composeRow.hidden = !!reason || !!recorder;
      if (reason) locked.replaceChildren(h('span', { text: reason }), peer && CC.isBlocked(peer.id) ? h('button', { class: 'btn ghost', type: 'button', text: 'Débloquer', onclick: () => CC.toggleBlock(peer) }) : null);
    }
    input.addEventListener('input', () => {
      autosize(); paintSend();
      drafts.set(id, input.value);
      if (!input.value.trim()) drafts.delete(id);
      if (input.value.trim() && Date.now() - typingSent > 2500) { typingSent = Date.now(); api('/api/presence', { thread_id: id, typing: true }).catch(() => {}); }
    });
    input.addEventListener('keydown', e => {
      if (e.key === 'Enter' && !e.shiftKey && !e.isComposing && window.innerWidth > 820) { e.preventDefault(); submit(); }
      if (e.key === 'Escape' && (reply || editing)) { e.stopPropagation(); reply = editing = null; paintContext(); }
    });
    input.addEventListener('paste', e => { const files = [...(e.clipboardData ? e.clipboardData.files : [])]; if (files.length) { e.preventDefault(); previewFiles(files); } });
    input.addEventListener('focus', () => { if (window.innerWidth <= 820) toggleEmoji(false); });

    function pendingEntry(extra) {
      const entry = Object.assign({ client_id: CC.uid(), thread_id: id, sender_id: state.user.id, sender: state.user, created_at: CC.now(), _pending: true, receipts: [], reactions: [], meta: {}, body: '', filename: '', reply: reply ? quoted(reply) : null }, extra);
      cache.pending.push(entry);
      return entry;
    }
    const quoted = m => ({ id: m.id, sender_id: m.sender_id, sender_name: CC.nameOf(m.sender), kind: m.kind, body: m.body, filename: m.filename, voice: !!(m.meta && m.meta.voice) });
    const settle = () => { if (!destroyed) { render(); if (atBottom) toBottom(); } CC.refreshTab(); };
    function submit() {
      const text = input.value.trim();
      if (editing) {
        const target = editing;
        if (!text && target.kind === 'text') return;
        editing = null; input.value = ''; drafts.delete(id); paintContext(); paintSend(); autosize();
        if (text !== target.body) CC.run(api('/api/edit', { message_id: target.id, body: text }));
        return;
      }
      if (!text) return;
      const entry = pendingEntry({ kind: 'text', body: text });
      const replyTo = reply ? reply.id : null;
      input.value = ''; drafts.delete(id); reply = null; typingSent = 0;
      paintContext(); paintSend(); autosize();
      atBottom = true;
      const go = () => {
        entry._failed = false;
        api('/api/messages', { thread_id: id, body: text, client_id: entry.client_id, reply_to: replyTo }).then(r => { CC.upsert(r.message); settle(); })
          .catch(error => { entry._failed = true; settle(); CC.fail(error); });
        settle();
      };
      entry._retry = go;
      go();
      CC.beep([[660, 0.06]], 0.025);
      if (window.innerWidth > 820) input.focus();
    }
    function sendFile(file, extra = {}) {
      const kind = extra.asDocument ? 'file' : file.type.startsWith('image/') ? 'image' : file.type.startsWith('video/') ? 'video' : file.type.startsWith('audio/') ? 'audio' : 'file';
      const entry = pendingEntry({ kind, body: extra.caption || '', filename: file.name || 'fichier', media_size: file.size, meta: extra.meta || {}, _url: URL.createObjectURL(file), _progress: 0 });
      const replyTo = reply ? reply.id : '';
      reply = null; paintContext();
      atBottom = true;
      const go = () => {
        entry._failed = false; entry._progress = 0;
        const mime = extra.asDocument && /^(image|video|audio)\//.test(file.type) ? 'application/octet-stream' : file.type || 'application/octet-stream';
        const path = '/api/upload?' + CC.query({ thread: id, client: entry.client_id, name: entry.filename, caption: entry.body, reply: replyTo, meta: Object.keys(entry.meta).length ? JSON.stringify(entry.meta) : '' });
        let last = 0;
        CC.upload(path, file, mime, p => { entry._progress = p; if (Date.now() - last > 250 && !destroyed) { last = Date.now(); render(); } }).promise
          .then(r => { URL.revokeObjectURL(entry._url); CC.upsert(r.message); settle(); })
          .catch(error => { entry._failed = true; settle(); CC.fail(error); });
        settle();
      };
      entry._retry = go;
      go();
    }
    // Photos : réduites à 2048 px avant l'envoi ; « Document » garde le fichier d'origine.
    async function prepare(file) {
      const meta = {};
      if (file.type.startsWith('image/') && file.type !== 'image/gif' && file.type !== 'image/svg+xml') {
        try {
          const bitmap = await createImageBitmap(file);
          const scale = Math.min(1, 2048 / Math.max(bitmap.width, bitmap.height));
          meta.w = Math.round(bitmap.width * scale); meta.h = Math.round(bitmap.height * scale);
          if (scale < 1 || file.size > 700 * 1024) {
            const canvas = h('canvas', { width: meta.w, height: meta.h });
            canvas.getContext('2d').drawImage(bitmap, 0, 0, meta.w, meta.h);
            const blob = await new Promise(r => canvas.toBlob(r, 'image/jpeg', 0.86));
            if (blob && blob.size < file.size) file = new File([blob], (file.name || 'photo').replace(/\.\w+$/, '') + '.jpg', { type: 'image/jpeg' });
          }
        } catch (_) { /* format non lisible ici : envoi tel quel */ }
      } else if (file.type.startsWith('video/')) {
        await new Promise(resolve => {
          const v = document.createElement('video'), url = URL.createObjectURL(file);
          const done = () => { URL.revokeObjectURL(url); resolve(); };
          v.preload = 'metadata'; v.onloadedmetadata = () => { meta.w = v.videoWidth; meta.h = v.videoHeight; if (isFinite(v.duration)) meta.duration = Math.round(v.duration); done(); };
          v.onerror = done; setTimeout(done, 4000); v.src = url;
        });
      }
      return { file, meta };
    }
    function previewFiles(files, asDocument) {
      const tooBig = files.filter(f => f.size > 64 * 1024 * 1024);
      if (tooBig.length) { CC.toast('Fichier limité à 64 Mo : ' + tooBig[0].name, { error: true }); files = files.filter(f => f.size <= 64 * 1024 * 1024); }
      files = files.slice(0, 20);
      if (!files.length) return;
      const caption = h('input', { class: 'field', type: 'text', placeholder: 'Ajouter une légende', maxlength: 2000, autocomplete: 'off' });
      const urls = [];
      const tiles = files.map(f => {
        const visual = !asDocument && (f.type.startsWith('image/') || f.type.startsWith('video/'));
        if (!visual) return h('div', { class: 'pv-file' }, icon('file'), h('b', { text: f.name }), h('small', { text: CC.size(f.size) }));
        const url = URL.createObjectURL(f); urls.push(url);
        return f.type.startsWith('image/') ? h('img', { src: url, alt: f.name }) : h('video', { src: url, muted: true, playsinline: true, controls: true });
      });
      let m;
      const go = async () => {
        m.close();
        const text = caption.value.trim();
        for (const [i, original] of files.entries()) {
          const { file, meta } = asDocument ? { file: original, meta: {} } : await prepare(original);
          sendFile(file, { caption: i === 0 ? text : '', meta, asDocument });
        }
      };
      caption.addEventListener('keydown', e => { if (e.key === 'Enter') go(); });
      m = CC.modal([h('h3', { text: files.length > 1 ? files.length + ' fichiers à envoyer' : asDocument ? 'Envoyer ce document' : 'Envoyer à ' + CC.titleOf(t) }),
        h('div', { class: 'pv' + (tiles.length > 1 ? ' many' : '') }, tiles),
        h('div', { class: 'pv-send' }, caption, iconButton('send', 'Envoyer', go, 'send'))], { kind: 'dialog', label: 'Aperçu avant envoi', onClose: () => urls.forEach(u => URL.revokeObjectURL(u)) });
    }
    // Message vocal
    async function record() {
      if (recorder) return;
      if (!navigator.mediaDevices || !window.MediaRecorder) { CC.toast('L’enregistrement vocal n’est pas disponible sur cet appareil.', { error: true }); return; }
      let stream;
      try { stream = await navigator.mediaDevices.getUserMedia({ audio: { echoCancellation: true, noiseSuppression: true } }); }
      catch (_) { CC.toast('Autorisez le micro pour enregistrer un message vocal.', { error: true }); return; }
      const mime = ['audio/webm;codecs=opus', 'audio/mp4', 'audio/ogg;codecs=opus'].find(x => MediaRecorder.isTypeSupported(x)) || '';
      const rec = new MediaRecorder(stream, mime ? { mimeType: mime, audioBitsPerSecond: 32000 } : undefined);
      const chunks = [], levels = [], started = Date.now();
      const ctx = CC.audio(), analyser = ctx.createAnalyser(), source = ctx.createMediaStreamSource(stream);
      analyser.fftSize = 256; source.connect(analyser);
      const data = new Uint8Array(analyser.frequencyBinCount);
      const timeEl = h('span', { class: 'rec-time', text: '0:00' }), live = h('div', { class: 'rec-wave' });
      const bar = h('div', { class: 'compose-row rec' }, iconButton('trash', 'Annuler l’enregistrement', () => stop(false)), h('i', { class: 'rec-dot' }), timeEl, live, iconButton('send', 'Envoyer le message vocal', () => stop(true), 'send'));
      const timer = setInterval(() => {
        analyser.getByteTimeDomainData(data);
        let peak = 0; for (const v of data) peak = Math.max(peak, Math.abs(v - 128));
        levels.push(Math.min(31, Math.round(peak / 128 * 31 * 1.8)));
        timeEl.textContent = CC.duration((Date.now() - started) / 1000);
        live.append(h('i', { style: { height: Math.max(10, levels[levels.length - 1] / 31 * 100) + '%' } }));
        while (live.children.length > 60) live.firstChild.remove();
        if (Date.now() - started > 15 * 60000) stop(true);
      }, 100);
      let keep = false;
      const stop = send => { keep = send; if (rec.state !== 'inactive') rec.stop(); };
      rec.ondataavailable = e => { if (e.data.size) chunks.push(e.data); };
      rec.onstop = () => {
        clearInterval(timer); stream.getTracks().forEach(tr => tr.stop()); source.disconnect();
        bar.remove(); recorder = null; paintLock();
        const seconds = (Date.now() - started) / 1000;
        if (!keep) return;
        if (seconds < 0.8 || !chunks.length) { CC.toast('Message vocal trop court.'); return; }
        const type = (rec.mimeType || mime || 'audio/webm').split(';')[0];
        const wave = [], step = levels.length / 40;
        for (let i = 0; i < 40; i++) { const part = levels.slice(Math.floor(i * step), Math.max(Math.floor(i * step) + 1, Math.floor((i + 1) * step))); wave.push(Math.max(0, ...part)); }
        sendFile(new File(chunks, 'vocal.' + (type.includes('mp4') ? 'm4a' : type.includes('ogg') ? 'ogg' : 'webm'), { type }), { meta: { voice: true, duration: Math.round(seconds), wave } });
      };
      recorder = { stop };
      composeRow.hidden = true;
      footer.insertBefore(bar, locked);
      rec.start(250);
    }

    // ----- cycle de vie
    let readTimer = 0;
    function markRead() {
      const cur = state.byId.get(id);
      if (!cur || document.hidden || (!cur.unread && !cur.me.unread_mark)) return;
      clearTimeout(readTimer);
      readTimer = setTimeout(() => api('/api/read', { thread_id: id }).catch(() => {}), 250);
    }
    function onSync() {
      if (!state.byId.has(id)) { CC.toast('Cette discussion n’est plus disponible.'); CC.closeThread(); return; }
      const before = cache.list.length, wasBottom = atBottom;
      refreshHead(); paintLock();
      if (!cache.loaded && !cache.loading) { load(); return; }
      render();
      const added = cache.list.length - before;
      if (wasBottom) toBottom(); else if (added > 0) { unseen += cache.list.slice(-added).filter(m => !CC.isMe(m.sender_id) && m.kind !== 'system').length; paintJump(); }
      if (wasBottom || !added) markRead();
    }
    function load() {
      CC.loadMessages(id).then(() => {
        if (destroyed) return;
        if (firstPaint) {
          const unread = (state.byId.get(id) || t).unread;
          if (unread) { let count = 0; for (let i = cache.list.length - 1; i >= 0; i--) { const m = cache.list[i]; if (!CC.isMe(m.sender_id) && m.kind !== 'system') { count++; if (count === unread) { unreadFrom = m.id; break; } } } }
        }
        render();
        if (firstPaint) {
          firstPaint = false;
          const line = box.querySelector('.unread-line');
          if (options.focus) focus(options.focus); else if (line) { line.scrollIntoView({ block: 'center' }); atBottom = box.scrollHeight - box.scrollTop - box.clientHeight < 80; } else toBottom();
        }
        markRead();
      }).catch(error => { if (!destroyed) { CC.fail(error); box.replaceChildren(CC.empty('retry', 'Messages indisponibles', 'Vérifiez votre connexion au réseau CongoNet.', h('button', { class: 'btn', type: 'button', text: 'Réessayer', onclick: () => { box.replaceChildren(); nodes.clear(); load(); } }))); } });
    }
    const onVisible = () => { if (!document.hidden) markRead(); };
    document.addEventListener('visibilitychange', onVisible);
    window.addEventListener('focus', onVisible);
    const onDrop = e => { e.preventDefault(); wrap.classList.remove('drop'); const files = [...(e.dataTransfer ? e.dataTransfer.files : [])]; if (files.length) previewFiles(files); };
    wrap.addEventListener('dragover', e => { e.preventDefault(); wrap.classList.add('drop'); });
    wrap.addEventListener('dragleave', () => wrap.classList.remove('drop'));
    wrap.addEventListener('drop', onDrop);

    mainPane.replaceChildren(head, wrap, footer);
    refreshHead(); paintSend(); paintLock(); render(); autosize();
    load();
    if (window.innerWidth > 820) setTimeout(() => input.focus(), 50);
    return {
      id, onSync, refreshHead, focus,
      attach: files => previewFiles(files), setText: text => { input.value = text; input.dispatchEvent(new Event('input')); },
      destroy() {
        destroyed = true;
        if (recorder) recorder.stop(false);
        if (playing) playing.pause();
        clearTimeout(readTimer);
        document.removeEventListener('visibilitychange', onVisible);
        window.removeEventListener('focus', onVisible);
        if (typingSent) api('/api/presence', { thread_id: '', typing: false }).catch(() => {});
      },
    };
  }
  CC.activeConversation = () => convo;

  // ------------------------------------------------------------------ liens venant de l'application native
  function handleHash(fromEvent) {
    const params = new URLSearchParams(location.hash.slice(1));
    if (location.hash.length < 2) return;
    // Retire le « # » sans laisser d'entrée inutile dans l'historique (sinon le bouton Retour semblerait inerte).
    if (fromEvent) history.back(); else history.replaceState(history.state, '', location.pathname);
    const open = async () => {
      if (params.get('t')) { if (await CC.waitThread(params.get('t'))) CC.openThread(params.get('t')); }
      else if (params.get('call')) CC.incomingFromNative(params.get('call'), params.get('accept') === '1');
      else if (params.has('share')) CC.takeNativeShare();
    };
    open().catch(CC.fail);
  }
  window.addEventListener('hashchange', () => { if (state.token && state.user && location.hash.length > 1) handleHash(true); });
})();
