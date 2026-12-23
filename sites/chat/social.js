/* CongoChat — statuts (24 h) et fil de publications. */
'use strict';
(function () {
  const { h, icon, iconButton, api, state } = CC;
  const COLORS = ['#0A66D8', '#0E8F6E', '#C2410C', '#A9328F', '#B7791F', '#1D7A9C', '#6D49C9', '#B4274B', '#1F2937'];
  const ago = ts => {
    const s = Math.max(0, CC.now() - ts);
    return s < 60 ? 'à l’instant' : s < 3600 ? 'il y a ' + Math.floor(s / 60) + ' min' : s < 86400 ? 'il y a ' + Math.floor(s / 3600) + ' h' : CC.listTime(ts);
  };
  const STATUS_TYPES = ['image/jpeg', 'image/png', 'image/webp', 'video/mp4', 'video/webm', 'video/quicktime', 'video/3gpp'];

  // ------------------------------------------------------------------ statuts
  function groups() {
    const map = new Map();
    for (const s of state.statuses) {
      if (!map.has(s.user_id)) map.set(s.user_id, { user: s.user, items: [] });
      map.get(s.user_id).items.push(s);
    }
    const all = [...map.values()].map(g => Object.assign(g, { unseen: g.items.filter(s => !s.seen).length, latest: Math.max(...g.items.map(s => s.created_at)), mine: CC.isMe(g.user.id) }));
    return { mine: all.find(g => g.mine), recent: all.filter(g => !g.mine && g.unseen).sort((a, b) => b.latest - a.latest), seen: all.filter(g => !g.mine && !g.unseen).sort((a, b) => b.latest - a.latest) };
  }
  function ring(group, size) {
    const count = Math.min(group.items.length, 12), el = h('span', { class: 'ring' + (group.unseen || group.mine ? '' : ' seen'), style: { '--s': size + 'px' } });
    // Un segment par statut, comme autant de perles autour de la photo.
    const gap = count > 1 ? 14 : 0, arc = 360 / count;
    const stops = [];
    for (let i = 0; i < count; i++) { const from = i * arc + gap / 2, to = (i + 1) * arc - gap / 2; stops.push(`var(--ring) ${from}deg ${to}deg`, `transparent ${to}deg ${(i + 1) * arc + gap / 2}deg`); }
    el.style.setProperty('--arc', `conic-gradient(from ${-gap / 2}deg, ${stops.join(', ')})`);
    el.append(CC.avatar(group.user, size - 8));
    return el;
  }
  CC.tabs.status = root => {
    const list = h('div', { class: 'scroll' });
    function update() {
      const g = groups(), me = CC.me();
      const nodes = [h('div', { class: 'status-me' },
        h('button', { class: 'row grow', type: 'button', onclick: () => g.mine ? openStory([g.mine], 0) : composeText() },
          g.mine ? ring(g.mine, 56) : h('span', { class: 'ring empty', style: { '--s': '56px' } }, CC.avatar(me, 48), h('i', { class: 'ring-plus' }, icon('plus'))),
          h('span', { class: 'row-text' }, h('b', { text: 'Mon statut' }), h('small', { text: g.mine ? g.mine.items.length + (g.mine.items.length > 1 ? ' statuts, ' : ' statut, ') + ago(g.mine.latest) : 'Partagez un moment, visible 24 heures' }))),)];
      const section = (title, items) => { if (items.length) nodes.push(h('h4', { class: 'section', text: title }), ...items.map((gr, i) => h('button', { class: 'row', type: 'button', onclick: () => openStory(items, i) }, ring(gr, 56), h('span', { class: 'row-text' }, h('b', { text: CC.nameOf(gr.user) }), h('small', { text: ago(gr.latest) }))))); };
      section('Récents', g.recent);
      section('Déjà vus', g.seen);
      if (!g.recent.length && !g.seen.length) nodes.push(CC.empty('status', 'Aucun statut pour l’instant', 'Les statuts de vos contacts apparaissent ici pendant 24 heures.'));
      const top = list.scrollTop;
      list.replaceChildren(...nodes);
      list.scrollTop = top;
    }
    root.append(h('header', { class: 'bar' }, h('h1', { text: 'Statuts' }), iconButton('camera', 'Photo ou vidéo en statut', pickMedia), iconButton('text', 'Écrire un statut', composeText)), list,
      h('button', { class: 'fab', type: 'button', title: 'Écrire un statut', 'aria-label': 'Écrire un statut', onclick: composeText }, icon('text')));
    update();
    return { update };
  };
  function composeText() {
    let color = COLORS[Math.floor(Math.random() * 6)], m;
    const area = h('textarea', { class: 'story-input', maxlength: 700, placeholder: 'Écrivez votre statut', 'aria-label': 'Texte du statut' });
    const stage = h('div', { class: 'story-compose' }, area);
    const paint = () => { stage.style.setProperty('--bg', color); area.dataset.len = area.value.length > 220 ? 'l' : area.value.length > 90 ? 'm' : 's'; };
    area.addEventListener('input', paint);
    const publish = async () => {
      const text = area.value.trim();
      if (!text) { area.focus(); return; }
      if (await CC.run(api('/api/status', { body: text, color }), 'Statut publié')) m.close();
    };
    m = CC.modal([h('header', { class: 'viewer-bar' }, iconButton('close', 'Fermer', () => CC.goBack()), h('div', { class: 'viewer-who' }, h('b', { text: 'Nouveau statut' }), h('small', { text: 'Visible 24 heures par vos contacts' }))), stage,
      h('div', { class: 'story-tools' }, h('div', { class: 'swatches' }, COLORS.map(c => h('button', { type: 'button', style: { background: c }, 'aria-label': 'Couleur ' + c, onclick: () => { color = c; paint(); } }))), h('button', { class: 'btn', type: 'button', onclick: publish }, 'Publier'))], { kind: 'viewer', label: 'Nouveau statut' });
    paint();
    setTimeout(() => area.focus(), 100);
  }
  async function normalizeImage(file) {
    const bitmap = await createImageBitmap(file), scale = Math.min(1, 1920 / Math.max(bitmap.width, bitmap.height));
    const canvas = h('canvas', { width: Math.round(bitmap.width * scale), height: Math.round(bitmap.height * scale) });
    canvas.getContext('2d').drawImage(bitmap, 0, 0, canvas.width, canvas.height);
    return new Promise(r => canvas.toBlob(r, 'image/jpeg', 0.86));
  }
  CC.normalizeImage = normalizeImage;
  // Choix d'une photo ou vidéo, aperçu, légende, puis envoi vers `path`.
  function mediaComposer(title, action, path, doneText, onDone) {
    const input = h('input', { type: 'file', accept: 'image/*,video/*', hidden: true });
    input.addEventListener('change', async () => {
      const file = input.files[0]; input.remove();
      if (!file) return;
      let blob = file, type = file.type;
      try {
        if (type.startsWith('image/')) { blob = await normalizeImage(file); type = 'image/jpeg'; }
        else if (!STATUS_TYPES.includes(type)) throw new Error('Format non pris en charge. Choisissez une photo ou une vidéo MP4.');
        if (blob.size > 32 * 1024 * 1024) throw new Error('Fichier limité à 32 Mo.');
      } catch (error) { CC.fail(error.message ? error : new Error('Cette image ne peut pas être lue.')); return; }
      const url = URL.createObjectURL(blob), caption = h('input', { class: 'field', type: 'text', maxlength: 700, placeholder: 'Ajouter une légende', autocomplete: 'off' });
      const button = h('button', { class: 'btn', type: 'button', text: action });
      const progress = h('span', { class: 'media-progress inline', hidden: true }, h('i'));
      let m;
      button.onclick = async () => {
        button.disabled = true; progress.hidden = false;
        try {
          const result = await CC.upload(path + '?' + CC.query({ client: CC.uid(), body: caption.value.trim() }), blob, type, p => { progress.firstChild.style.width = Math.round(p * 100) + '%'; }).promise;
          m.close(); CC.toast(doneText); if (onDone) onDone(result);
        } catch (error) { button.disabled = false; progress.hidden = true; CC.fail(error); }
      };
      m = CC.modal([h('h3', { text: title }), h('div', { class: 'pv' }, type.startsWith('image/') ? h('img', { src: url, alt: '' }) : h('video', { src: url, controls: true, playsinline: true, muted: true })), progress,
        h('div', { class: 'pv-send' }, caption, button), type.startsWith('video/') ? h('p', { class: 'muted small', text: 'La vidéo est compressée sur le serveur : l’envoi peut prendre un moment.' }) : null], { kind: 'dialog', label: title, onClose: () => URL.revokeObjectURL(url) });
    });
    document.body.append(input); input.click();
  }
  const pickMedia = () => mediaComposer('Nouveau statut', 'Publier', '/api/status-upload', 'Statut publié');

  function openStory(list, start) {
    let gi = start, si = 0, timer = 0, startedAt = 0, elapsed = 0, length = 6000, paused = false, closed = false;
    const bars = h('div', { class: 'story-bars' }), who = h('div', { class: 'viewer-who' }), stage = h('div', { class: 'story-stage' }), foot = h('div', { class: 'story-foot' });
    const actions = h('span', { class: 'story-actions' });
    const current = () => list[gi].items[si];
    const tick = () => {
      if (closed || paused) return;
      const done = elapsed + (performance.now() - startedAt);
      const fill = bars.children[si] && bars.children[si].firstChild;
      if (fill) fill.style.width = Math.min(100, done / length * 100) + '%';
      if (done >= length) { step(1); return; }
      timer = requestAnimationFrame(tick);
    };
    const pause = () => { if (paused) return; paused = true; elapsed += performance.now() - startedAt; cancelAnimationFrame(timer); const v = stage.querySelector('video'); if (v) v.pause(); };
    const resume = () => { if (!paused || closed) return; paused = false; startedAt = performance.now(); const v = stage.querySelector('video'); if (v) v.play().catch(() => {}); tick(); };
    function step(d) {
      cancelAnimationFrame(timer);
      si += d;
      if (si < 0) { if (gi > 0) { gi--; si = list[gi].items.length - 1; } else si = 0; }
      else if (si >= list[gi].items.length) { if (gi < list.length - 1) { gi++; si = 0; } else { m.close(); return; } }
      show();
    }
    function show() {
      const group = list[gi], s = current(), mine = group.mine;
      bars.replaceChildren(...group.items.map((_, i) => h('i', {}, h('b', { style: { width: i < si ? '100%' : '0%' } }))));
      who.replaceChildren(CC.avatar(group.user, 36), h('span', {}, h('b', { text: mine ? 'Mon statut' : CC.nameOf(group.user) }), h('small', { text: ago(s.created_at) })));
      actions.replaceChildren(...(mine ? [iconButton('trash', 'Supprimer ce statut', async () => {
        pause();
        if (await CC.confirm('Supprimer ce statut ?', '', 'Supprimer', true)) { await CC.run(api('/api/status-delete', { status_id: s.id }), 'Statut supprimé'); group.items.splice(si, 1); if (!group.items.length) { m.close(); return; } si = Math.min(si, group.items.length - 1); show(); } else resume();
      })] : []));
      elapsed = 0; length = 6000; paused = false;
      stage.style.setProperty('--bg', s.kind === 'text' ? s.color : '#05080D');
      const caption = s.kind !== 'text' && s.body ? h('p', { class: 'story-caption', text: s.body }) : null;
      if (s.kind === 'text') stage.replaceChildren(h('p', { class: 'story-text', data: { len: s.body.length > 220 ? 'l' : s.body.length > 90 ? 'm' : 's' }, text: s.body }));
      else if (s.kind === 'image') stage.replaceChildren(h('img', { src: '/api/status-media/' + s.id, alt: s.body || 'Statut' }), caption);
      else {
        const video = h('video', { src: '/api/status-media/' + s.id, autoplay: true, playsinline: true });
        length = 30000;
        video.addEventListener('loadedmetadata', () => { if (isFinite(video.duration)) length = Math.min(60000, video.duration * 1000); });
        video.addEventListener('ended', () => step(1));
        stage.replaceChildren(video, caption);
      }
      if (mine) foot.replaceChildren(h('button', { class: 'story-views', type: 'button', onclick: () => views(s) }, icon('eye'), (s.views || 0) + (s.views > 1 ? ' vues' : ' vue')));
      else {
        const input = h('input', { class: 'field', type: 'text', maxlength: 2000, placeholder: 'Répondre à ' + CC.firstName(group.user), autocomplete: 'off' });
        const reply = async () => {
          const text = input.value.trim();
          if (!text) return;
          input.value = '';
          try {
            const { id } = await api('/api/threads', { user_ids: [group.user.id] });
            await api('/api/messages', { thread_id: id, body: text, client_id: CC.uid(), meta: { status: { id: s.id, kind: s.kind, body: s.body.slice(0, 160) } } });
            CC.toast('Réponse envoyée');
          } catch (error) { CC.fail(error); }
          input.blur(); resume();
        };
        input.addEventListener('focus', pause);
        input.addEventListener('keydown', e => { if (e.key === 'Enter') reply(); e.stopPropagation(); });
        foot.replaceChildren(input, iconButton('send', 'Envoyer la réponse', reply, 'send'));
        if (!s.seen) { s.seen = true; api('/api/status-view', { status_id: s.id }).catch(() => {}); }
      }
      startedAt = performance.now();
      tick();
    }
    async function views(s) {
      pause();
      const box = h('div', { class: 'rows' }, CC.spinner());
      CC.modal([h('h3', { text: 'Vu par' }), box], { kind: 'sheet', label: 'Vues du statut', onClose: resume, noFocus: true });
      try {
        const result = await api('/api/status-views', { status_id: s.id });
        box.replaceChildren(...(result.views.length ? result.views.map(v => CC.row({ lead: CC.avatar(v.user, 40), title: CC.nameOf(v.user), text: ago(v.seen_at) })) : [h('p', { class: 'muted pad', text: 'Personne n’a encore vu ce statut.' })]));
      } catch (error) { box.replaceChildren(h('p', { class: 'muted pad', text: error.message })); }
    }
    let downAt = 0;
    stage.addEventListener('pointerdown', () => { downAt = performance.now(); pause(); });
    stage.addEventListener('pointerup', e => {
      const held = performance.now() - downAt > 350;
      resume();
      if (held) return;
      const r = stage.getBoundingClientRect();
      step(e.clientX - r.left < r.width * 0.3 ? -1 : 1);
    });
    const onKey = e => { if (e.key === 'ArrowRight') step(1); if (e.key === 'ArrowLeft') step(-1); };
    document.addEventListener('keydown', onKey);
    const m = CC.modal([bars, h('header', { class: 'viewer-bar' }, iconButton('back', 'Fermer', () => CC.goBack()), who, actions), stage, foot],
      { kind: 'viewer story', label: 'Statut', noFocus: true, onClose: () => { closed = true; cancelAnimationFrame(timer); document.removeEventListener('keydown', onKey); stage.replaceChildren(); CC.resync(); } });
    show();
  }

  // ------------------------------------------------------------------ fil de publications
  CC.tabs.feed = root => {
    const list = h('div', { class: 'scroll feed' });
    let next = '', loading = false, ended = false, alive = true;
    const posts = [];
    function card(p) {
      const mine = CC.isMe(p.user_id);
      const like = h('button', { class: 'post-act' + (p.liked ? ' on' : ''), type: 'button', 'aria-pressed': String(!!p.liked) });
      const paintLike = () => { like.replaceChildren(icon('heart', p.liked ? 'solid' : ''), p.likes ? String(p.likes) : 'J’aime'); like.classList.toggle('on', !!p.liked); like.setAttribute('aria-pressed', String(!!p.liked)); };
      like.onclick = () => { p.liked = !p.liked; p.likes += p.liked ? 1 : -1; paintLike(); api('/api/post-like', { post_id: p.id, liked: p.liked }).catch(error => { p.liked = !p.liked; p.likes += p.liked ? 1 : -1; paintLike(); CC.fail(error); }); };
      paintLike();
      const comments = h('button', { class: 'post-act', type: 'button', onclick: () => openComments(p, () => { comments.replaceChildren(icon('comment'), String(p.comments)); }) }, icon('comment'), p.comments ? String(p.comments) : 'Commenter');
      const el = h('article', { class: 'post' },
        h('header', {}, CC.avatar(p.user, 40), h('span', { class: 'row-text' }, h('b', { text: mine ? 'Vous' : CC.nameOf(p.user) }), h('small', { text: ago(p.created_at) })),
          mine ? iconButton('more', 'Options', e => CC.menu(e.currentTarget, [{ icon: 'trash', label: 'Supprimer la publication', danger: true, run: async () => { if (await CC.confirm('Supprimer cette publication ?', '', 'Supprimer', true) && await CC.run(api('/api/post-delete', { post_id: p.id }), 'Publication supprimée')) { posts.splice(posts.indexOf(p), 1); el.remove(); } } }], { alignRight: true })) : null),
        p.body ? h('p', { class: 'post-body', text: p.body }) : null,
        p.kind === 'image' ? h('button', { class: 'post-media', type: 'button', 'aria-label': 'Agrandir la photo', onclick: () => CC.openViewer([{ id: p.id, kind: 'image', body: p.body, sender_id: p.user_id, sender: p.user, created_at: p.created_at }], p.id, { url: () => '/api/post-media/' + p.id, noDownload: true }) }, h('img', { src: '/api/post-media/' + p.id, alt: '', loading: 'lazy' })) : null,
        p.kind === 'video' ? h('div', { class: 'post-media' }, h('video', { src: '/api/post-media/' + p.id, poster: '/api/post-media/' + p.id + '?thumb=1', controls: true, preload: 'none', playsinline: true })) : null,
        h('footer', {}, like, comments));
      return el;
    }
    async function load(reset) {
      if (loading || (ended && !reset)) return;
      loading = true;
      if (reset) { next = ''; ended = false; posts.length = 0; }
      try {
        const result = await api('/api/feed' + (next ? '?before=' + next : ''));
        if (!alive) return;
        if (reset) list.replaceChildren(composer());
        posts.push(...result.posts);
        list.append(...result.posts.map(card));
        next = result.next; ended = !result.next;
        if (!posts.length) list.append(CC.empty('feed', 'Le fil est calme', 'Les publications de vos contacts apparaissent ici. Lancez la conversation.'));
      } catch (error) { if (alive && reset) list.replaceChildren(composer(), CC.empty('retry', 'Fil indisponible', error.message, h('button', { class: 'btn', type: 'button', text: 'Réessayer', onclick: () => load(true) }))); }
      loading = false;
    }
    const composer = () => h('div', { class: 'post-new' }, CC.avatar(CC.me(), 40),
      h('button', { class: 'post-new-text', type: 'button', text: 'Quoi de neuf, ' + CC.firstName(CC.me()) + ' ?', onclick: writePost }),
      iconButton('image', 'Publier une photo ou une vidéo', () => mediaComposer('Nouvelle publication', 'Publier', '/api/post-upload', 'Publication envoyée', () => load(true))));
    async function writePost() {
      const text = await CC.prompt('Nouvelle publication', '', { multiline: true, max: 4000, placeholder: 'Partagez une nouvelle avec vos contacts', ok: 'Publier' });
      if (text && await CC.run(api('/api/post-create', { body: text, client_id: CC.uid() }), 'Publication envoyée')) load(true);
    }
    list.addEventListener('scroll', () => { if (list.scrollHeight - list.scrollTop - list.clientHeight < 600) load(); }, { passive: true });
    root.append(h('header', { class: 'bar' }, h('h1', { text: 'Fil' }), iconButton('retry', 'Actualiser', () => load(true)), iconButton('edit', 'Nouvelle publication', writePost)), list);
    list.append(CC.spinner());
    load(true);
    const observer = new MutationObserver(() => { if (!list.isConnected) { alive = false; observer.disconnect(); } });
    observer.observe(root, { childList: true });
    return {};
  };
  function openComments(post, changed) {
    const list = h('div', { class: 'rows comments' }, CC.spinner());
    const input = h('input', { class: 'field', type: 'text', maxlength: 1000, placeholder: 'Écrire un commentaire', autocomplete: 'off' });
    const load = async () => {
      try {
        const { comments } = await api('/api/post-comments', { post_id: post.id });
        post.comments = comments.length; changed();
        list.replaceChildren(...(comments.length ? comments.map(c => h('div', { class: 'comment' }, CC.avatar(c.user, 32), h('div', {}, h('b', { text: CC.isMe(c.user_id) ? 'Vous' : CC.nameOf(c.user) }), h('small', { text: ago(c.created_at) }), h('p', { text: c.body })))) : [h('p', { class: 'muted pad', text: 'Aucun commentaire. Écrivez le premier.' })]));
        list.scrollTop = list.scrollHeight;
      } catch (error) { list.replaceChildren(h('p', { class: 'muted pad', text: error.message })); }
    };
    const send = async () => { const text = input.value.trim(); if (!text) return; input.value = ''; if (await CC.run(api('/api/post-comment', { post_id: post.id, client_id: CC.uid(), body: text }))) load(); };
    input.addEventListener('keydown', e => { if (e.key === 'Enter') send(); });
    CC.modal([h('h3', { text: 'Commentaires' }), list, h('div', { class: 'pv-send' }, input, iconButton('send', 'Envoyer le commentaire', send, 'send'))], { kind: 'sheet', label: 'Commentaires', noFocus: true });
    load();
  }
})();
