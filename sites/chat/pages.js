/* CongoChat — pages : nouvelle discussion, groupes, infos, galerie, favoris, réglages. */
'use strict';
(function () {
  const { h, icon, iconButton, api, state } = CC;

  // ------------------------------------------------------------------ téléchargements et blocage
  CC.download = m => {
    const path = '/api/media/' + m.id + '?download=1';
    if (CC.native) { CC.native.download(path, m.filename || 'fichier', m.mime || ''); CC.toast('Téléchargement lancé'); return; }
    const a = h('a', { href: path, download: m.filename || 'fichier' });
    document.body.append(a); a.click(); a.remove();
  };
  CC.toggleBlock = async person => {
    const blocked = CC.isBlocked(person.id);
    if (!blocked && !await CC.confirm('Bloquer ' + CC.nameOf(person) + ' ?', 'Cette personne ne pourra plus vous écrire ni vous appeler. Elle n’en est pas informée.', 'Bloquer', true)) return;
    await CC.run(api('/api/block', { user_id: person.id, blocked: !blocked }), blocked ? 'Contact débloqué' : 'Contact bloqué');
  };

  // ------------------------------------------------------------------ choisir des personnes
  function peoplePicker(options) {
    const selected = new Map();
    const input = h('input', { class: 'search-input', type: 'search', placeholder: 'Nom ou numéro de téléphone', 'aria-label': 'Rechercher un contact ou un numéro', autocomplete: 'off' });
    const chips = h('div', { class: 'picked', hidden: true }), list = h('div', { class: 'rows' });
    const confirm = options.multiple ? h('button', { class: 'btn', type: 'button', text: options.action || 'Continuer', disabled: true, onclick: () => options.onDone([...selected.values()]) }) : null;
    let timer = 0, token = 0;
    function paintChips() {
      chips.hidden = !selected.size;
      chips.replaceChildren(...[...selected.values()].map(u => h('button', { class: 'pick-chip', type: 'button', title: 'Retirer', onclick: () => { selected.delete(u.id); paintChips(); load(); } }, CC.avatar(u, 24), CC.firstName(u), icon('close'))));
      if (confirm) { confirm.disabled = !selected.size; confirm.textContent = (options.action || 'Continuer') + (selected.size ? ' (' + selected.size + ')' : ''); }
    }
    async function load() {
      const mine = ++token, q = input.value.trim();
      try {
        const result = await api('/api/users' + (q.length >= 2 ? '?q=' + encodeURIComponent(q) : ''));
        if (mine !== token) return;
        const users = result.users.filter(u => !(options.exclude || []).includes(u.id));
        const nodes = [];
        if (options.extra && !q) nodes.push(...options.extra);
        // Accès aux contacts refusé : une ligne pour le redemander, sans bloquer la saisie d'un numéro.
        if (!q && CC.native && CC.native.contactsSync && CC.contactsGranted === false) nodes.push(CC.row({ icon: 'users', title: 'Afficher mes contacts', text: 'Autorisez l’accès aux contacts pour retrouver ceux qui ont CongoChat', onclick: () => CC.syncContacts(true, true) }));
        if (users.length) nodes.push(h('h4', { class: 'section', text: q.length >= 2 ? 'Résultats' : 'Contacts sur CongoChat' }));
        nodes.push(...users.map(u => CC.row({
          lead: CC.avatar(u, 44), title: CC.nameOf(u), text: (u.about && u.contact ? u.about : CC.handleOf(u)),
          trail: options.multiple ? h('i', { class: 'tick-box' + (selected.has(u.id) ? ' on' : '') }, icon('check')) : null,
          onclick: () => { if (!options.multiple) { options.onDone([u]); return; } if (selected.has(u.id)) selected.delete(u.id); else selected.set(u.id, u); paintChips(); load(); },
        })));
        if (!users.length) nodes.push(q.length >= 2 ? CC.empty('search', 'Aucun contact trouvé', 'Pour écrire à quelqu’un qui n’est pas dans vos contacts, saisissez son numéro complet, par exemple 0812 345 678.')
          : CC.empty('users', 'Aucun contact sur CongoChat pour l’instant', CC.native ? 'Les contacts de votre téléphone qui installent CongoChat apparaissent ici. Vous pouvez aussi saisir un numéro complet.'
            : 'Vos contacts apparaissent ici une fois votre répertoire lu par l’application Android. Vous pouvez aussi saisir un numéro complet.'));
        list.replaceChildren(...nodes);
      } catch (error) { if (mine === token) list.replaceChildren(CC.empty('retry', 'Annuaire indisponible', error.message)); }
    }
    input.addEventListener('input', () => { clearTimeout(timer); timer = setTimeout(load, 250); });
    list.append(CC.spinner());
    load();
    // Le répertoire du téléphone est relu à l'ouverture ; la permission n'est demandée d'office qu'une fois.
    pickerReload = load;
    const first = CC.prefs.get('contacts-asked', '') !== '1';
    if (CC.syncContacts(first, true) && first) CC.prefs.set('contacts-asked', '1');
    return { nodes: [h('label', { class: 'search' }, icon('search'), input), chips, list], confirm };
  }
  let pickerReload = null;
  CC.on('native:contacts', () => { if (pickerReload) pickerReload(); });
  CC.openNewChat = () => {
    let page;
    const picker = peoplePicker({
      extra: [CC.row({ icon: 'users', title: 'Nouveau groupe', text: 'Réunir plusieurs personnes', onclick: () => { page.close(); setTimeout(CC.openNewGroup, 220); } })],
      onDone: ([user]) => { page.close(); setTimeout(() => CC.startChat(user.id), 200); },
    });
    page = CC.page('Nouvelle discussion', picker.nodes, { focus: true });
  };
  CC.openNewGroup = () => {
    let page;
    const picker = peoplePicker({
      multiple: true, action: 'Continuer',
      onDone: async users => {
        const title = await CC.prompt('Nom du groupe', '', { placeholder: 'Famille, Équipe, Quartier…', max: 80, ok: 'Créer le groupe' });
        if (!title) return;
        try {
          const { id } = await api('/api/threads', { user_ids: users.map(u => u.id), group: true, title });
          page.close();
          if (await CC.waitThread(id)) setTimeout(() => CC.openThread(id), 220);
        } catch (error) { CC.fail(error); }
      },
    });
    page = CC.page('Nouveau groupe', picker.nodes, { focus: true, actions: picker.confirm });
  };

  // ------------------------------------------------------------------ choisir des discussions (transfert, partage)
  function threadPicker(title, action, multiple, onDone) {
    const selected = new Set();
    let page;
    const send = h('button', { class: 'btn', type: 'button', text: action, disabled: true, onclick: () => { page.close(); onDone([...selected]); } });
    const list = h('div', { class: 'rows' });
    const paint = () => {
      const threads = state.threads.filter(t => !(t.announce && t.me.role !== 'admin') && !(t.kind === 'direct' && CC.isBlocked(CC.peerOf(t).id)));
      list.replaceChildren(...(threads.length ? threads.map(t => CC.row({
        lead: CC.avatar(t, 44), title: CC.titleOf(t), text: t.kind === 'group' ? t.members.length + ' membres' : CC.handleOf(CC.peerOf(t)),
        trail: multiple ? h('i', { class: 'tick-box' + (selected.has(t.id) ? ' on' : '') }, icon('check')) : null,
        onclick: () => {
          if (!multiple) { page.close(); onDone([t.id]); return; }
          if (selected.has(t.id)) selected.delete(t.id); else if (selected.size < 10) selected.add(t.id); else CC.toast('Dix discussions au maximum.');
          send.disabled = !selected.size; paint();
        },
      })) : [CC.empty('chat', 'Aucune discussion', 'Démarrez d’abord une discussion.')]));
    };
    paint();
    page = CC.page(title, list, { actions: multiple ? send : null });
  }
  CC.forward = messages => threadPicker('Transférer à…', 'Transférer', true, async targets => {
    try {
      await api('/api/forward', { message_ids: messages.map(m => m.id), thread_ids: targets });
      CC.toast(targets.length > 1 ? 'Message transféré à ' + targets.length + ' discussions' : 'Message transféré');
      if (targets.length === 1) setTimeout(() => CC.openThread(targets[0]), 220);
    } catch (error) { CC.fail(error); }
  });
  CC.takeNativeShare = () => {
    let share;
    try { share = JSON.parse(CC.native.takeShare() || 'null'); } catch (_) { share = null; }
    if (!share) return;
    threadPicker('Partager dans…', 'Partager', false, async ([tid]) => {
      setTimeout(async () => {
        CC.openThread(tid);
        const convo = CC.activeConversation();
        if (!convo) return;
        if (share.text) convo.setText(share.text);
        try {
          const files = await Promise.all((share.files || []).map(async f => new File([await (await fetch(f.url)).blob()], f.name || 'fichier', { type: f.mime || 'application/octet-stream' })));
          if (files.length) convo.attach(files);
        } catch (_) { CC.toast('Le fichier partagé n’a pas pu être lu.', { error: true }); }
      }, 240);
    });
  };

  // ------------------------------------------------------------------ visionneuse
  CC.openViewer = (items, startId, options = {}) => {
    let index = Math.max(0, items.findIndex(m => m.id === startId));
    const stage = h('div', { class: 'viewer-stage' }), who = h('div', { class: 'viewer-who' }), count = h('span', { class: 'viewer-count' });
    const caption = h('p', { class: 'viewer-caption' });
    const url = m => options.url ? options.url(m) : '/api/media/' + m.id;
    function paint() {
      const m = items[index];
      stage.querySelectorAll('video').forEach(v => v.pause());
      stage.replaceChildren(m.kind === 'video' ? h('video', { src: url(m), controls: true, autoplay: true, playsinline: true }) : h('img', { src: url(m), alt: m.body || 'Photo' }));
      who.replaceChildren(h('b', { text: options.title || (CC.isMe(m.sender_id) ? 'Vous' : CC.nameOf(m.sender)) }), m.created_at ? h('small', { text: CC.dayLabel(m.created_at) + ' à ' + CC.clock(m.created_at) }) : null);
      caption.textContent = m.body || ''; caption.hidden = !m.body;
      count.textContent = items.length > 1 ? (index + 1) + ' / ' + items.length : '';
      prev.hidden = index === 0; next.hidden = index === items.length - 1;
    }
    const move = step => { const n = index + step; if (n >= 0 && n < items.length) { index = n; paint(); } };
    const prev = iconButton('back', 'Précédent', () => move(-1), 'viewer-nav prev'), next = iconButton('right', 'Suivant', () => move(1), 'viewer-nav next');
    const onKey = e => { if (e.key === 'ArrowLeft') move(-1); if (e.key === 'ArrowRight') move(1); };
    document.addEventListener('keydown', onKey);
    let startX = null;
    stage.addEventListener('touchstart', e => { startX = e.touches[0].clientX; }, { passive: true });
    stage.addEventListener('touchend', e => { if (startX === null) return; const dx = e.changedTouches[0].clientX - startX; startX = null; if (Math.abs(dx) > 60) move(dx < 0 ? 1 : -1); });
    const m = CC.modal([
      h('header', { class: 'viewer-bar' }, iconButton('close', 'Fermer', () => CC.goBack()), who, count,
        options.noDownload ? null : iconButton('download', 'Télécharger', () => CC.download(items[index])),
        options.noDownload ? null : iconButton('forward', 'Transférer', () => { const item = items[index]; CC.goBack(); setTimeout(() => CC.forward([item]), 220); })),
      stage, prev, next, caption,
    ], { kind: 'viewer', label: 'Visionneuse', noFocus: true, onClose: () => { document.removeEventListener('keydown', onKey); stage.querySelectorAll('video').forEach(v => v.pause()); } });
    paint();
    return m;
  };

  // ------------------------------------------------------------------ médias d'une discussion et favoris
  CC.openGallery = t => {
    const grid = h('div', { class: 'gallery' });
    const tabs = [['image,video', 'Médias'], ['file', 'Documents'], ['audio', 'Audio']];
    const bar = h('div', { class: 'chips' });
    async function show(kinds) {
      [...bar.children].forEach(b => b.classList.toggle('on', b.dataset.kinds === kinds));
      grid.replaceChildren(CC.spinner());
      try {
        const items = (await api(`/api/thread/${t.id}/messages?limit=200&kinds=${kinds}`)).messages.reverse();
        if (!items.length) { grid.replaceChildren(CC.empty(kinds === 'file' ? 'file' : kinds === 'audio' ? 'mic' : 'image', 'Rien pour l’instant', 'Les fichiers échangés dans cette discussion apparaîtront ici.')); return; }
        grid.className = kinds === 'image,video' ? 'gallery' : 'rows';
        grid.replaceChildren(...items.map(m => kinds === 'image,video'
          ? h('button', { class: 'gallery-item', type: 'button', 'aria-label': m.kind === 'video' ? 'Vidéo' : 'Photo', onclick: () => CC.openViewer(items.slice().reverse(), m.id) },
            m.kind === 'image' ? h('img', { src: '/api/media/' + m.id, alt: '', loading: 'lazy' }) : h('video', { src: '/api/media/' + m.id + '#t=0.1', preload: 'metadata', muted: true }), m.kind === 'video' ? h('span', { class: 'media-play' }, icon('play', 'solid')) : null)
          : kinds === 'audio' ? h('div', { class: 'gallery-audio' }, h('small', { text: (CC.isMe(m.sender_id) ? 'Vous' : CC.nameOf(m.sender)) + ' · ' + CC.listTime(m.created_at) }), CC.audioPlayer('/api/media/' + m.id, m.meta))
            : CC.row({ icon: 'file', title: m.filename || 'Document', text: CC.size(m.media_size) + ' · ' + CC.listTime(m.created_at), trail: icon('download'), onclick: () => CC.download(m) })));
      } catch (error) { grid.replaceChildren(CC.empty('retry', 'Chargement impossible', error.message)); }
    }
    tabs.forEach(([kinds, label]) => bar.append(h('button', { class: 'chip', type: 'button', data: { kinds }, text: label, onclick: () => show(kinds) })));
    CC.page('Médias et documents', [bar, grid]);
    show('image,video');
  };
  CC.openStarred = () => {
    const list = h('div', { class: 'rows' }, CC.spinner());
    const page = CC.page('Messages favoris', list);
    api('/api/starred').then(({ messages }) => {
      list.replaceChildren(...(messages.length ? messages.map(m => {
        const t = state.byId.get(m.thread_id);
        return t ? h('button', { class: 'starred', type: 'button', onclick: () => { page.close(); setTimeout(() => CC.openThread(t.id, { focus: m }), 220); } },
          h('span', { class: 'starred-top' }, CC.avatar(m.sender, 24), h('b', { text: (CC.isMe(m.sender_id) ? 'Vous' : CC.nameOf(m.sender)) + (t.kind === 'group' ? ' › ' + t.title : '') }), h('time', { text: CC.listTime(m.created_at) })),
          h('span', { class: 'starred-body', text: CC.preview(m, t) })) : null;
      }) : [CC.empty('star', 'Aucun favori', 'Maintenez un message puis choisissez « Ajouter aux favoris » pour le retrouver ici.')]));
    }).catch(error => list.replaceChildren(CC.empty('retry', 'Favoris indisponibles', error.message)));
  };

  // ------------------------------------------------------------------ photo carrée (profil, groupe)
  async function squarePhoto(file) {
    const bitmap = await createImageBitmap(file);
    const side = Math.min(bitmap.width, bitmap.height), size = Math.min(640, side);
    const canvas = h('canvas', { width: size, height: size });
    canvas.getContext('2d').drawImage(bitmap, (bitmap.width - side) / 2, (bitmap.height - side) / 2, side, side, 0, 0, size, size);
    for (const quality of [0.86, 0.75, 0.62, 0.5, 0.38]) {
      const blob = await new Promise(r => canvas.toBlob(r, 'image/jpeg', quality));
      if (blob && blob.size <= 250 * 1024) return blob;
    }
    throw new Error('Photo trop lourde. Choisissez-en une autre.');
  }
  function choosePhoto(onBlob) {
    const input = h('input', { type: 'file', accept: 'image/*', hidden: true });
    input.addEventListener('change', async () => {
      const file = input.files[0]; input.remove();
      if (!file) return;
      try { await onBlob(await squarePhoto(file)); } catch (error) { CC.fail(error.message ? error : new Error('Cette image ne peut pas être lue.')); }
    });
    document.body.append(input); input.click();
  }
  const send = (path, blob) => CC.upload(path, blob, 'image/jpeg').promise;

  // ------------------------------------------------------------------ infos d'un contact ou d'un groupe
  CC.openInfo = thread => {
    const body = h('div', { class: 'info' });
    let closed = false;
    const page = CC.page(thread.kind === 'group' ? 'Infos du groupe' : 'Infos du contact', body, { onClose: () => { closed = true; } });
    const groupAction = (payload, done) => CC.run(api('/api/group', Object.assign({ thread_id: thread.id }, payload)), done);
    function memberMenu(t, member, anchor) {
      const admin = t.me.role === 'admin', owner = member.id === t.created_by;
      CC.menu(anchor, [
        { icon: 'chat', label: 'Écrire à ' + CC.firstName(member), run: () => { page.close(); setTimeout(() => CC.startChat(member.id), 220); } },
        admin && !owner ? { icon: 'shield', label: member.role === 'admin' ? 'Retirer le rôle d’administrateur' : 'Nommer administrateur', run: () => groupAction({ action: member.role === 'admin' ? 'demote' : 'promote', user_id: member.id }) } : null,
        admin && !owner ? { icon: 'trash', label: 'Retirer du groupe', danger: true, run: async () => { if (await CC.confirm('Retirer ' + CC.nameOf(member) + ' du groupe ?', '', 'Retirer', true)) groupAction({ action: 'remove', user_id: member.id }); } } : null,
      ], { header: h('div', { class: 'menu-head' }, CC.avatar(member, 40), h('b', { text: CC.nameOf(member) })) });
    }
    function paint() {
      const t = state.byId.get(thread.id);
      if (!t) { if (!closed) page.close(); return; }
      const group = t.kind === 'group', peer = CC.peerOf(t), admin = group && t.me.role === 'admin';
      const big = CC.avatar(t, 120);
      const hasPhoto = group ? t.avatar_version : peer.avatar_version;
      const photo = h('button', { class: 'info-photo', type: 'button', 'aria-label': admin ? 'Changer la photo du groupe' : 'Voir la photo', onclick: () => {
        if (admin) choosePhoto(blob => send('/api/thread-avatar?thread=' + t.id, blob).then(() => CC.toast('Photo du groupe mise à jour')));
        else if (hasPhoto) CC.openViewer([{ id: 'p', kind: 'image', body: '' }], 'p', { url: () => (group ? '/api/thread-avatar/' + t.id : '/api/avatar/' + peer.id) + '?v=' + hasPhoto, title: CC.titleOf(t), noDownload: true });
      } }, big, admin ? h('span', { class: 'info-photo-edit' }, icon('camera')) : null);
      const nodes = [h('div', { class: 'info-head' }, photo,
        h('h3', {}, CC.titleOf(t), admin ? iconButton('edit', 'Renommer le groupe', async () => { const v = await CC.prompt('Nom du groupe', t.title, { max: 80 }); if (v && v !== t.title) groupAction({ action: 'rename', title: v }); }, 'small') : null),
        h('p', { class: 'muted', text: group ? 'Groupe · ' + t.members.length + ' membres' : [CC.handleOf(peer), CC.lastSeen(peer)].filter(Boolean).join(' · ') + ('') }),
        h('div', { class: 'info-actions' },
          h('button', { class: 'pill', type: 'button', onclick: () => { page.close(); setTimeout(() => CC.openThread(t.id), 200); } }, icon('chat'), 'Message'),
          group ? null : h('button', { class: 'pill', type: 'button', onclick: () => { page.close(); setTimeout(() => CC.startCall(t, 'audio'), 220); } }, icon('phone'), 'Audio'),
          group ? null : h('button', { class: 'pill', type: 'button', onclick: () => { page.close(); setTimeout(() => CC.startCall(t, 'video'), 220); } }, icon('video'), 'Vidéo')))];
      if (group) nodes.push(h('section', { class: 'card' }, CC.row({ icon: 'text', title: t.description || 'Ajouter une description', text: t.description ? 'Description du groupe' : admin ? 'Dites à quoi sert ce groupe' : 'Aucune description',
        onclick: admin ? async () => { const v = await CC.prompt('Description du groupe', t.description, { multiline: true, max: 500, allowEmpty: true }); if (v !== null && v !== t.description) groupAction({ action: 'describe', description: v }); } : null })));
      else if (peer.about) nodes.push(h('section', { class: 'card' }, CC.row({ icon: 'info', title: peer.about, text: 'Actu' })));
      nodes.push(h('section', { class: 'card' },
        CC.row({ icon: 'image', title: 'Médias et documents', trail: icon('right'), onclick: () => CC.openGallery(t) }),
        CC.row({ icon: t.me.muted ? 'mute' : 'bell', title: 'Notifications en sourdine', trail: CC.switch(t.me.muted, on => CC.run(api('/api/thread-settings', { thread_id: t.id, muted: on })), 'Sourdine') }),
        group && admin ? CC.row({ icon: 'lock', title: 'Messages réservés aux administrateurs', text: 'Les autres membres peuvent seulement lire', trail: CC.switch(t.announce, on => groupAction({ action: 'announce', on }), 'Réserver aux administrateurs') }) : null));
      if (group) {
        const members = t.members.slice().sort((a, b) => (CC.isMe(b.id) - CC.isMe(a.id)) || ((b.role === 'admin') - (a.role === 'admin')) || CC.nameOf(a).localeCompare(CC.nameOf(b)));
        nodes.push(h('section', { class: 'card' }, h('h4', { class: 'section', text: t.members.length + ' membres' }),
          admin ? CC.row({ icon: 'plus', title: 'Ajouter des membres', onclick: () => {
            let sub;
            const picker = peoplePicker({ multiple: true, action: 'Ajouter', exclude: t.members.map(m => m.id), onDone: users => { sub.close(); groupAction({ action: 'add', user_ids: users.map(u => u.id) }, 'Membres ajoutés'); } });
            sub = CC.page('Ajouter des membres', picker.nodes, { focus: true, actions: picker.confirm });
          } }) : null,
          members.map(m => {
            const row = CC.row({ lead: CC.avatar(m, 44, { presence: true }), title: CC.isMe(m.id) ? 'Vous' : CC.nameOf(m), text: m.about || CC.handleOf(m), trail: m.role === 'admin' ? h('span', { class: 'badge', text: 'Admin' }) : null,
              onclick: CC.isMe(m.id) ? null : e => memberMenu(t, m, e.currentTarget) });
            return row;
          })));
      } else {
        const shared = state.threads.filter(g => g.kind === 'group' && g.members.some(m => m.id === peer.id));
        if (shared.length) nodes.push(h('section', { class: 'card' }, h('h4', { class: 'section', text: shared.length + (shared.length > 1 ? ' groupes en commun' : ' groupe en commun') }),
          shared.map(g => CC.row({ lead: CC.avatar(g, 44), title: g.title, text: g.members.map(m => CC.isMe(m.id) ? 'Vous' : CC.firstName(m)).join(', '), onclick: () => { page.close(); setTimeout(() => CC.openThread(g.id), 220); } }))));
      }
      nodes.push(h('section', { class: 'card' },
        CC.row({ icon: 'trash', title: 'Effacer les messages', danger: true, onclick: () => CC.clearThread(t) }),
        group ? CC.row({ icon: 'logout', title: 'Quitter le groupe', danger: true, onclick: async () => { await CC.leaveGroup(t); } })
          : CC.row({ icon: 'block', title: CC.isBlocked(peer.id) ? 'Débloquer ' + CC.firstName(peer) : 'Bloquer ' + CC.firstName(peer), danger: true, onclick: () => CC.toggleBlock(peer) }),
        group ? null : CC.row({ icon: 'trash', title: 'Supprimer la discussion', danger: true, onclick: async () => { await CC.deleteThread(t); if (!state.byId.has(t.id) || state.active !== t.id) page.close(); } })));
      const top = body.scrollTop;
      body.replaceChildren(...nodes);
      body.scrollTop = top;
    }
    paint();
    CC.on('sync', () => { if (!closed) paint(); });
  };

  // ------------------------------------------------------------------ réglages
  function profilePage() {
    const body = h('div', { class: 'info' });
    let closed = false;
    CC.page('Profil', body, { onClose: () => { closed = true; } });
    const save = async values => { const me = CC.me(); const r = await CC.run(api('/api/profile', Object.assign({ display_name: CC.nameOf(me), about: me.about || '' }, values)), 'Profil mis à jour'); if (r) { state.user = r.user; paint(); CC.refreshTab(); CC.resync(); } };
    function paint() {
      const me = CC.me();
      body.replaceChildren(
        h('div', { class: 'info-head' },
          h('button', { class: 'info-photo', type: 'button', 'aria-label': 'Changer la photo de profil', onclick: e => CC.menu(e.currentTarget, [
            { icon: 'image', label: 'Choisir une photo', run: () => choosePhoto(async blob => { const r = await send('/api/avatar', blob); state.user = r.user; paint(); CC.refreshTab(); CC.toast('Photo de profil mise à jour'); }) },
            me.avatar_version ? { icon: 'trash', label: 'Supprimer la photo', danger: true, run: async () => { const r = await CC.run(api('/api/avatar-remove', {}), 'Photo supprimée'); if (r) { state.user = r.user; paint(); CC.refreshTab(); } } } : null,
          ]) }, CC.avatar(me, 120), h('span', { class: 'info-photo-edit' }, icon('camera')))),
        h('section', { class: 'card' },
          CC.row({ icon: 'user', title: CC.nameOf(me), text: 'Nom affiché à vos contacts', trail: icon('edit'), onclick: async () => { const v = await CC.prompt('Votre nom', CC.nameOf(me), { max: 80 }); if (v) save({ display_name: v }); } }),
          CC.row({ icon: 'info', title: me.about || 'Disponible sur CongoChat', text: 'Actu', trail: icon('edit'), onclick: async () => { const v = await CC.prompt('Votre actu', me.about || '', { max: 180, allowEmpty: true, placeholder: 'Disponible, au travail, en voyage…' }); if (v !== null) save({ about: v }); } }),
          CC.row({ icon: 'phone', title: me.phone_text || 'Numéro non relié', text: 'Votre numéro CongoChat : vos contacts vous trouvent avec lui' })));
    }
    paint();
    CC.on('sync', () => { if (!closed && !document.querySelector('.scrim.dialog')) paint(); });
  }
  // Code secret : demandé pour ouvrir le compte sur un autre appareil.
  function pinPage() {
    const make = (label, hint) => { const input = h('input', { class: 'field', type: 'password', inputmode: 'numeric', pattern: '[0-9]*', maxlength: 6, autocomplete: 'off', placeholder: hint }); return { input, node: h('label', { class: 'login-field' }, h('span', { text: label }), input) }; };
    const current = make('Code actuel', '6 chiffres'), next = make('Nouveau code', '6 chiffres'), again = make('Répétez le nouveau code', '6 chiffres');
    const error = h('p', { class: 'login-error', role: 'alert', hidden: true });
    const save = h('button', { class: 'btn big', type: 'button', text: 'Changer le code', onclick: async () => {
      error.hidden = true;
      try {
        if (!/^\d{6}$/.test(next.input.value)) throw new Error('Le nouveau code doit contenir 6 chiffres.');
        if (next.input.value !== again.input.value) throw new Error('Les deux nouveaux codes ne sont pas identiques.');
        save.disabled = true;
        const r = await api('/api/pin', { current: current.input.value, pin: next.input.value });
        page.close();
        CC.toast(r.signed_out ? 'Code changé. Vos autres appareils ont été déconnectés.' : 'Code secret changé');
      } catch (e) { error.textContent = e.message; error.hidden = false; } finally { save.disabled = false; }
    } });
    const page = CC.page('Code secret', h('div', { class: 'info form' },
      h('p', { class: 'muted', text: 'Ce code ouvre votre compte sur un autre téléphone ou un ordinateur. Après un changement, vos autres appareils sont déconnectés.' }),
      current.node, next.node, again.node, error, save,
      h('p', { class: 'muted small', text: 'Code oublié ? L’administrateur de votre réseau CongoNet peut vous en donner un nouveau.' })), { focus: true });
  }
  // Appareils où le compte est ouvert.
  function devicesPage() {
    const body = h('div', { class: 'info' }, CC.spinner());
    CC.page('Appareils connectés', body);
    async function load() {
      try {
        const { devices } = await api('/api/devices');
        body.replaceChildren(
          h('section', { class: 'card' }, ...devices.map(d => CC.row({
            icon: d.kind === 'android' ? 'mobile' : 'desktop', title: d.name,
            text: d.current ? 'Cet appareil' : 'Dernière activité : ' + CC.dayLabel(d.last_seen).toLowerCase() + ' à ' + CC.clock(d.last_seen),
            trail: d.current ? null : h('button', { class: 'btn ghost danger', type: 'button', text: 'Déconnecter', onclick: async () => {
              if (!await CC.confirm('Déconnecter « ' + d.name + ' » ?', 'Il faudra de nouveau le numéro et le code secret pour l’utiliser.', 'Déconnecter', true)) return;
              if (await CC.run(api('/api/device-remove', { id: d.id }), 'Appareil déconnecté')) load();
            } }),
          }))),
          h('p', { class: 'muted pad', text: 'Pour ajouter un ordinateur, ouvrez congochat.congo.cd dans son navigateur, puis entrez votre numéro et votre code secret.' }));
      } catch (error) { body.replaceChildren(CC.empty('retry', 'Liste indisponible', error.message)); }
    }
    load();
  }
  function privacyPage() {
    const body = h('div', { class: 'info' });
    CC.page('Confidentialité', body);
    const set = values => CC.run(api('/api/privacy', values)).then(r => { if (r) state.user = r.user; });
    const p = (CC.me().privacy) || {};
    const toggle = (key, title, text) => CC.row({ title, text, trail: CC.switch(p[key] === 'contacts', on => set({ [key]: on ? 'contacts' : 'nobody' }), title) });
    const blocked = h('section', { class: 'card' });
    const paintBlocked = () => blocked.replaceChildren(h('h4', { class: 'section', text: 'Contacts bloqués' }), ...(state.blocks.length ? state.blocks.map(u => CC.row({ lead: CC.avatar(u, 40), title: CC.nameOf(u), text: CC.handleOf(u),
      trail: h('button', { class: 'btn ghost', type: 'button', text: 'Débloquer', onclick: async () => { await CC.toggleBlock(u); setTimeout(paintBlocked, 600); } }) })) : [h('p', { class: 'muted pad', text: 'Vous n’avez bloqué personne.' })]));
    paintBlocked();
    body.append(h('section', { class: 'card' },
      toggle('presence_visibility', 'Afficher ma présence', 'En ligne et dernière connexion. Désactivé, vous ne voyez plus celles des autres.'),
      toggle('avatar_visibility', 'Photo et actu visibles par mes contacts', 'Désactivé, seule votre initiale s’affiche.'),
      toggle('status_visibility', 'Statuts et publications visibles par mes contacts'),
      CC.row({ title: 'Confirmations de lecture', text: 'Désactivé, vous n’envoyez ni ne recevez les coches « lu ».', trail: CC.switch(p.read_receipts !== false, on => set({ read_receipts: on }), 'Confirmations de lecture') })), blocked);
  }
  CC.tabs.settings = root => {
    const list = h('div', { class: 'scroll' });
    function update() {
      const me = CC.me();
      const theme = CC.prefs.get('theme', 'auto'), wall = CC.prefs.get('wall', 'kuba');
      const choice = (value, options, onchange) => { const s = h('select', { class: 'select', 'aria-label': 'Choix' }, options.map(([v, label]) => h('option', { value: v, text: label }))); s.value = value; s.addEventListener('change', () => onchange(s.value)); return s; };
      const canNotify = !CC.native && 'Notification' in window;
      list.replaceChildren(
        h('button', { class: 'me-card', type: 'button', onclick: profilePage }, CC.avatar(me, 64), h('span', {}, h('b', { text: CC.nameOf(me) }), h('small', { text: me.phone_text || me.about || 'Disponible sur CongoChat' })), icon('right')),
        h('section', { class: 'card' },
          CC.row({ icon: 'shield', title: 'Confidentialité', text: 'Présence, photo, confirmations de lecture, contacts bloqués', trail: icon('right'), onclick: privacyPage }),
          CC.row({ icon: 'lock', title: 'Code secret', text: 'Demandé pour ouvrir votre compte sur un autre appareil', trail: icon('right'), onclick: pinPage }),
          CC.row({ icon: 'desktop', title: 'Appareils connectés', text: 'Téléphones et ordinateurs où votre compte est ouvert', trail: icon('right'), onclick: devicesPage }),
          CC.row({ icon: 'star', title: 'Messages favoris', trail: icon('right'), onclick: CC.openStarred })),
        h('section', { class: 'card' }, h('h4', { class: 'section', text: 'Apparence' }),
          CC.row({ icon: 'moon', title: 'Thème', trail: choice(theme, [['auto', 'Comme l’appareil'], ['light', 'Clair'], ['dark', 'Sombre']], v => { CC.prefs.set('theme', v); CC.applyTheme(); }) }),
          CC.row({ icon: 'image', title: 'Fond des discussions', trail: choice(wall, [['kuba', 'Motif kuba'], ['plain', 'Uni']], v => { CC.prefs.set('wall', v); CC.applyTheme(); }) })),
        h('section', { class: 'card' }, h('h4', { class: 'section', text: 'Notifications' }),
          CC.native ? null : CC.row({ icon: 'bell', title: 'Son à la réception', trail: CC.switch(CC.prefs.get('sound', '1') === '1', on => CC.prefs.set('sound', on ? '1' : '0'), 'Son') }),
          canNotify ? CC.row({ icon: 'chat', title: 'Notifications sur cet appareil', text: Notification.permission === 'denied' ? 'Bloquées dans les réglages du navigateur' : 'Quand CongoChat est en arrière-plan',
            trail: CC.switch(Notification.permission === 'granted', async (on, input) => { if (on) { const r = await Notification.requestPermission(); input.checked = r === 'granted'; if (r !== 'granted') CC.toast('Autorisez les notifications dans votre navigateur.'); } else { input.checked = Notification.permission === 'granted'; CC.toast('Pour les couper, utilisez les réglages du navigateur.'); } }, 'Notifications') }) : null,
          CC.native ? CC.row({ icon: 'bell', title: 'Notifications', text: 'Gérées dans les réglages Android de CongoChat' }) : null),
        h('section', { class: 'card' },
          CC.native ? null : h('a', { class: 'row', href: '/download' }, h('span', { class: 'row-ic' }, icon('download')), h('span', { class: 'row-text' }, h('b', { text: 'CongoChat pour Android et Mac' }), h('small', { text: 'Installer l’application sur vos appareils' })), icon('right')),
          CC.row({ icon: 'info', title: 'À propos', text: 'CongoChat ' + (CC.native ? JSON.parse(CC.native.appInfo() || '{}').version || '' : 'Web') + ' · réseau CongoNet' }),
          CC.row({ icon: 'logout', title: 'Se déconnecter', danger: true, onclick: async () => { if (await CC.confirm('Se déconnecter de CongoChat ?', 'Vos discussions restent disponibles à la prochaine connexion.', 'Se déconnecter', true)) CC.logout(); } })));
    }
    root.append(h('header', { class: 'bar' }, h('h1', { text: 'Réglages' })), list);
    update();
    return { update };
  };
})();
