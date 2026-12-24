/* CongoChat — socle : état, réseau, synchronisation, composants d'interface. */
'use strict';
(function () {
  const CC = window.CC = {};
  const NS = 'http://www.w3.org/2000/svg';
  const native = window.CongoChatNative || null;
  CC.native = native;

  // ------------------------------------------------------------------ DOM
  function add(el, kids) {
    for (const kid of kids.flat(Infinity)) {
      if (kid == null || kid === false || kid === '') continue;
      el.append(kid.nodeType ? kid : document.createTextNode(String(kid)));
    }
    return el;
  }
  function h(tag, attrs, ...kids) {
    const el = document.createElement(tag);
    if (attrs) for (const [key, value] of Object.entries(attrs)) {
      if (value == null || value === false) continue;
      if (key === 'class') el.className = value;
      else if (key === 'text') el.textContent = value;
      else if (key === 'style') for (const [p, v] of Object.entries(value)) el.style.setProperty(p, v);
      else if (key === 'data') Object.assign(el.dataset, value);
      else if (key.startsWith('on')) el.addEventListener(key.slice(2), value);
      else if (value === true) el.setAttribute(key, '');
      else el.setAttribute(key, value);
    }
    return add(el, kids);
  }
  const ICONS = {
    back: 'M19 12H5|M12 19l-7-7 7-7', close: 'M18 6L6 18|M6 6l12 12', search: 'M11 19a8 8 0 1 0 0-16 8 8 0 0 0 0 16z|M21 21l-4.35-4.35',
    more: 'M12 6a1 1 0 1 0 0-2 1 1 0 0 0 0 2z|M12 13a1 1 0 1 0 0-2 1 1 0 0 0 0 2z|M12 20a1 1 0 1 0 0-2 1 1 0 0 0 0 2z',
    send: 'M22 2L11 13|M22 2l-7 20-4-9-9-4 20-7z', mic: 'M12 1a3 3 0 0 0-3 3v8a3 3 0 0 0 6 0V4a3 3 0 0 0-3-3z|M19 10v2a7 7 0 0 1-14 0v-2|M12 19v4|M8 23h8',
    attach: 'M21.44 11.05l-9.19 9.19a6 6 0 0 1-8.49-8.49l9.19-9.19a4 4 0 0 1 5.66 5.66l-9.2 9.19a2 2 0 0 1-2.83-2.83l8.49-8.48',
    smile: 'M12 22a10 10 0 1 0 0-20 10 10 0 0 0 0 20z|M8 14s1.5 2 4 2 4-2 4-2|M9 9h.01|M15 9h.01',
    phone: 'M22 16.92v3a2 2 0 0 1-2.18 2 19.79 19.79 0 0 1-8.63-3.07 19.5 19.5 0 0 1-6-6 19.79 19.79 0 0 1-3.07-8.67A2 2 0 0 1 4.11 2h3a2 2 0 0 1 2 1.72 12.84 12.84 0 0 0 .7 2.81 2 2 0 0 1-.45 2.11L8.09 9.91a16 16 0 0 0 6 6l1.27-1.27a2 2 0 0 1 2.11-.45 12.84 12.84 0 0 0 2.81.7A2 2 0 0 1 22 16.92z',
    video: 'M23 7l-7 5 7 5V7z|M3 5h11a2 2 0 0 1 2 2v10a2 2 0 0 1-2 2H3a2 2 0 0 1-2-2V7a2 2 0 0 1 2-2z',
    chat: 'M21 11.5a8.38 8.38 0 0 1-.9 3.8 8.5 8.5 0 0 1-7.6 4.7 8.38 8.38 0 0 1-3.8-.9L3 21l1.9-5.7a8.38 8.38 0 0 1-.9-3.8 8.5 8.5 0 0 1 4.7-7.6 8.38 8.38 0 0 1 3.8-.9h.5a8.48 8.48 0 0 1 8 8v.5z',
    status: 'M12 22a10 10 0 1 0 0-20 10 10 0 0 0 0 20z|M12 16a4 4 0 1 0 0-8 4 4 0 0 0 0 8z',
    feed: 'M3 3h7v7H3z|M14 3h7v7h-7z|M14 14h7v7h-7z|M3 14h7v7H3z',
    settings: 'M4 21v-7|M4 10V3|M12 21v-9|M12 8V3|M20 21v-5|M20 12V3|M1 14h6|M9 8h6|M17 16h6',
    plus: 'M12 5v14|M5 12h14', check: 'M20 6L9 17l-5-5', checks: 'M18 6L7 17l-5-5|M22 10l-7.5 7.5L13 16', clock: 'M12 22a10 10 0 1 0 0-20 10 10 0 0 0 0 20z|M12 6v6l4 2',
    star: 'M12 2l3.09 6.26L22 9.27l-5 4.87 1.18 6.88L12 17.77l-6.18 3.25L7 14.14 2 9.27l6.91-1.01L12 2z',
    reply: 'M9 14L4 9l5-5|M20 20v-7a4 4 0 0 0-4-4H4', forward: 'M15 14l5-5-5-5|M4 20v-7a4 4 0 0 1 4-4h12',
    copy: 'M9 9h13v13H9z|M5 15H4a2 2 0 0 1-2-2V4a2 2 0 0 1 2-2h9a2 2 0 0 1 2 2v1',
    trash: 'M3 6h18|M19 6v14a2 2 0 0 1-2 2H7a2 2 0 0 1-2-2V6|M8 6V4a2 2 0 0 1 2-2h4a2 2 0 0 1 2 2v2',
    edit: 'M12 20h9|M16.5 3.5a2.12 2.12 0 0 1 3 3L7 19l-4 1 1-4L16.5 3.5z', info: 'M12 22a10 10 0 1 0 0-20 10 10 0 0 0 0 20z|M12 16v-4|M12 8h.01',
    download: 'M21 15v4a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2v-4|M7 10l5 5 5-5|M12 15V3',
    image: 'M5 3h14a2 2 0 0 1 2 2v14a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2V5a2 2 0 0 1 2-2z|M8.5 10a1.5 1.5 0 1 0 0-3 1.5 1.5 0 0 0 0 3z|M21 15l-5-5L5 21',
    file: 'M14 2H6a2 2 0 0 0-2 2v16a2 2 0 0 0 2 2h12a2 2 0 0 0 2-2V8z|M14 2v6h6',
    camera: 'M23 19a2 2 0 0 1-2 2H3a2 2 0 0 1-2-2V8a2 2 0 0 1 2-2h4l2-3h6l2 3h4a2 2 0 0 1 2 2z|M12 17a4 4 0 1 0 0-8 4 4 0 0 0 0 8z',
    play: 'M6 3l14 9-14 9V3z', pause: 'M6 4h4v16H6z|M14 4h4v16h-4z', pin: 'M12 17v5|M9 3h6l-1 6 4 4v2H6v-2l4-4-1-6z',
    mute: 'M13.73 21a2 2 0 0 1-3.46 0|M18.63 13A17.89 17.89 0 0 1 18 8|M6.26 6.26A5.86 5.86 0 0 0 6 8c0 7-3 9-3 9h14|M18 8a6 6 0 0 0-9.33-5|M1 1l22 22',
    bell: 'M18 8A6 6 0 0 0 6 8c0 7-3 9-3 9h18s-3-2-3-9|M13.73 21a2 2 0 0 1-3.46 0', archive: 'M21 8v13H3V8|M1 3h22v5H1z|M10 12h4',
    users: 'M17 21v-2a4 4 0 0 0-4-4H5a4 4 0 0 0-4 4v2|M9 11a4 4 0 1 0 0-8 4 4 0 0 0 0 8z|M23 21v-2a4 4 0 0 0-3-3.87|M16 3.13a4 4 0 0 1 0 7.75',
    user: 'M20 21v-2a4 4 0 0 0-4-4H8a4 4 0 0 0-4 4v2|M12 11a4 4 0 1 0 0-8 4 4 0 0 0 0 8z',
    heart: 'M20.84 4.61a5.5 5.5 0 0 0-7.78 0L12 5.67l-1.06-1.06a5.5 5.5 0 0 0-7.78 7.78l1.06 1.06L12 21.23l7.78-7.78 1.06-1.06a5.5 5.5 0 0 0 0-7.78z',
    comment: 'M21 15a2 2 0 0 1-2 2H7l-4 4V5a2 2 0 0 1 2-2h14a2 2 0 0 1 2 2z',
    lock: 'M5 11h14a2 2 0 0 1 2 2v7a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2v-7a2 2 0 0 1 2-2z|M7 11V7a5 5 0 0 1 10 0v4',
    logout: 'M9 21H5a2 2 0 0 1-2-2V5a2 2 0 0 1 2-2h4|M16 17l5-5-5-5|M21 12H9', block: 'M12 22a10 10 0 1 0 0-20 10 10 0 0 0 0 20z|M4.93 4.93l14.14 14.14',
    down: 'M6 9l6 6 6-6', right: 'M9 18l6-6-6-6',
    micoff: 'M1 1l22 22|M9 9v3a3 3 0 0 0 5.12 2.12M15 9.34V4a3 3 0 0 0-5.94-.6|M17 16.95A7 7 0 0 1 5 12v-2m14 0v2a7 7 0 0 1-.11 1.23|M12 19v4|M8 23h8',
    videooff: 'M16 16v1a2 2 0 0 1-2 2H3a2 2 0 0 1-2-2V7a2 2 0 0 1 2-2h2m5.66 0H14a2 2 0 0 1 2 2v3.34l1 1L23 7v10|M1 1l22 22',
    speaker: 'M11 5L6 9H2v6h4l5 4V5z|M19.07 4.93a10 10 0 0 1 0 14.14|M15.54 8.46a5 5 0 0 1 0 7.07',
    flip: 'M23 4v6h-6|M1 20v-6h6|M3.51 9a9 9 0 0 1 14.85-3.36L23 10|M1 14l4.64 4.36A9 9 0 0 0 20.49 15',
    incoming: 'M17 7L7 17|M17 17H7V7', outgoing: 'M7 17L17 7|M7 7h10v10', moon: 'M21 12.79A9 9 0 1 1 11.21 3 7 7 0 0 0 21 12.79z',
    eye: 'M1 12s4-8 11-8 11 8 11 8-4 8-11 8-11-8-11-8z|M12 15a3 3 0 1 0 0-6 3 3 0 0 0 0 6z', text: 'M4 7V4h16v3|M9 20h6|M12 4v16',
    shield: 'M12 22s8-4 8-10V5l-8-3-8 3v7c0 6 8 10 8 10z', desktop: 'M2 4h20v12H2z|M8 20h8|M12 16v4',
    mobile: 'M7 2h10a2 2 0 0 1 2 2v16a2 2 0 0 1-2 2H7a2 2 0 0 1-2-2V4a2 2 0 0 1 2-2z|M12 18h.01', sim: 'M6 2h8l6 6v12a2 2 0 0 1-2 2H6a2 2 0 0 1-2-2V4a2 2 0 0 1 2-2z|M9 12h6v6H9z', retry: 'M23 4v6h-6|M20.49 15a9 9 0 1 1-2.12-9.36L23 10',
  };
  function icon(name, cls) {
    const svg = document.createElementNS(NS, 'svg');
    svg.setAttribute('viewBox', '0 0 24 24');
    svg.setAttribute('class', 'ic' + (cls ? ' ' + cls : ''));
    svg.setAttribute('aria-hidden', 'true');
    for (const d of (ICONS[name] || '').split('|')) {
      const path = document.createElementNS(NS, 'path');
      path.setAttribute('d', d);
      svg.append(path);
    }
    return svg;
  }
  function iconButton(name, label, onclick, cls) {
    return h('button', { class: 'ibtn' + (cls ? ' ' + cls : ''), type: 'button', title: label, 'aria-label': label, onclick }, icon(name));
  }
  Object.assign(CC, { h, add, icon, iconButton });

  // ------------------------------------------------------------------ état et événements
  const state = CC.state = {
    token: localStorage.getItem('cc-token') || '', user: null, threads: [], byId: new Map(), statuses: [], calls: [], blocks: [],
    cursor: -1, active: '', cache: new Map(), online: true, offset: 0, ready: false,
  };
  const listeners = {};
  CC.on = (name, fn) => { (listeners[name] = listeners[name] || []).push(fn); };
  CC.emit = (name, data) => { for (const fn of listeners[name] || []) { try { fn(data); } catch (error) { console.error(error); } } };
  CC.now = () => Math.floor(Date.now() / 1000 + state.offset);
  CC.uid = () => 'c' + Date.now().toString(36) + Math.random().toString(36).slice(2, 12);
  const prefs = CC.prefs = {
    get(key, fallback) { const v = localStorage.getItem('cc-' + key); return v === null ? fallback : v; },
    set(key, value) { localStorage.setItem('cc-' + key, value); },
  };

  // ------------------------------------------------------------------ réseau
  async function api(path, data, options = {}) {
    const init = { method: data === undefined ? 'GET' : 'POST', headers: {}, signal: options.signal };
    if (state.token) init.headers.Authorization = 'Bearer ' + state.token;
    if (data !== undefined) { init.headers['Content-Type'] = 'application/json'; init.body = JSON.stringify(data); }
    let response;
    try { response = await fetch(path, init); } catch (error) {
      if (error.name === 'AbortError') throw error;
      throw Object.assign(new Error('Réseau CongoNet injoignable. Vérifiez votre connexion.'), { network: true });
    }
    const json = (response.headers.get('Content-Type') || '').includes('json');
    const value = json ? await response.json() : await response.blob();
    if (response.status === 401 && state.token && !path.startsWith('/api/auth/')) { CC.signedOut(); throw new Error(value.error || 'Session expirée.'); }
    if (!response.ok) throw Object.assign(new Error((json && value.error) || 'Action impossible pour le moment.'), { status: response.status });
    return value;
  }
  function upload(path, blob, mime, onProgress) {
    const xhr = new XMLHttpRequest();
    const promise = new Promise((resolve, reject) => {
      xhr.open('POST', path);
      xhr.setRequestHeader('Authorization', 'Bearer ' + state.token);
      xhr.setRequestHeader('Content-Type', mime || 'application/octet-stream');
      xhr.upload.onprogress = e => { if (e.lengthComputable && onProgress) onProgress(e.loaded / e.total); };
      xhr.onerror = () => reject(Object.assign(new Error('Envoi interrompu. Vérifiez votre connexion.'), { network: true }));
      xhr.onabort = () => reject(Object.assign(new Error('Envoi annulé.'), { aborted: true }));
      xhr.onload = () => {
        let value = {};
        try { value = JSON.parse(xhr.responseText); } catch (_) { /* réponse non JSON */ }
        if (xhr.status >= 200 && xhr.status < 300) resolve(value);
        else reject(Object.assign(new Error(value.error || 'Envoi refusé.'), { status: xhr.status }));
      };
      xhr.send(blob);
    });
    return { promise, abort: () => xhr.abort() };
  }
  const query = params => Object.entries(params).filter(([, v]) => v !== '' && v != null).map(([k, v]) => k + '=' + encodeURIComponent(v)).join('&');
  Object.assign(CC, { api, upload, query });

  // ------------------------------------------------------------------ connexion par numéro de téléphone
  // L'application Android sait lire les cartes SIM et prouver un numéro ; le web se connecte avec numéro + code secret.
  CC.phone = !!(native && native.phoneAuth);
  const nativeWaits = {};
  CC.askNative = (event, call) => new Promise(resolve => { (nativeWaits[event] = nativeWaits[event] || []).push(resolve); call(); });
  CC.fromNative = (name, data) => {
    data = data || {};
    const waits = nativeWaits[name] || [];
    nativeWaits[name] = [];
    for (const resolve of waits) resolve(data);
    CC.emit('native:' + name, data);
  };
  CC.nativeAuth = async request => {
    const result = await CC.askNative('auth', () => native.phoneAuth(JSON.stringify(request)));
    if (!result.ok) throw Object.assign(new Error(result.error || 'Connexion impossible.'), { unverified: !!result.unverified, status: result.status, network: !!result.network });
    return result;
  };
  CC.signedIn = result => {
    state.token = result.token;
    localStorage.setItem('cc-token', result.token);
    location.replace('/');
  };
  let contactsAt = 0;
  CC.contactsGranted = null;
  CC.syncContacts = (ask, force) => {
    if (!native || !native.contactsSync || (!force && Date.now() - contactsAt < 120000)) return false;
    contactsAt = Date.now();
    native.contactsSync(!!ask);
    return true;
  };
  CC.on('native:contacts', data => { CC.contactsGranted = data.granted !== false; });
  CC.signedOut = () => {
    if (!state.token) return;
    state.token = '';
    localStorage.removeItem('cc-token');
    if (native) native.clearSession();
    if (syncAbort) syncAbort.abort();
    location.replace('/');
  };
  CC.logout = async () => {
    try { await api('/api/logout', {}); } catch (_) { /* la session locale est effacée de toute façon */ }
    CC.signedOut();
  };

  // ------------------------------------------------------------------ synchronisation
  let syncAbort = null, looping = false;
  const sleep = ms => new Promise(resolve => setTimeout(resolve, ms));
  function cacheFor(tid) {
    if (!state.cache.has(tid)) state.cache.set(tid, { list: [], pending: [], loaded: false, hasMore: false, loading: null });
    return state.cache.get(tid);
  }
  CC.cacheFor = cacheFor;
  CC.upsert = message => {
    const cache = cacheFor(message.thread_id);
    cache.pending = cache.pending.filter(p => p.client_id !== message.client_id);
    if (!cache.loaded) return false;
    const index = cache.list.findIndex(m => m.id === message.id);
    if (index >= 0) { cache.list[index] = message; return false; }
    if (cache.list.length && message.seq < cache.list[0].seq) return false;
    cache.list.push(message);
    cache.list.sort((a, b) => a.seq - b.seq);
    return true;
  };
  CC.loadMessages = (tid, older) => {
    const cache = cacheFor(tid);
    if (cache.loading) return cache.loading;
    if (cache.loaded && !older) return Promise.resolve(cache);
    const before = older && cache.list.length ? cache.list[0].seq : 0;
    cache.loading = api(`/api/thread/${tid}/messages?limit=60${before ? '&before=' + before : ''}`).then(result => {
      const known = new Set(cache.list.map(m => m.id));
      cache.list = result.messages.filter(m => !known.has(m.id)).concat(cache.list).sort((a, b) => a.seq - b.seq);
      cache.hasMore = result.has_more;
      cache.loaded = true;
      return cache;
    }).finally(() => { cache.loading = null; });
    return cache.loading;
  };
  function applySync(result) {
    const first = !state.ready;
    state.offset = result.server_time - Date.now() / 1000;
    state.user = result.user;
    state.threads = result.threads;
    state.byId = new Map(result.threads.map(t => [t.id, t]));
    state.statuses = result.statuses;
    state.calls = result.calls;
    state.blocks = result.blocks;
    const fresh = [], undelivered = [];
    for (const event of result.events) {
      if (event.kind === 'hidden') {
        for (const cache of state.cache.values()) cache.list = cache.list.filter(m => m.id !== event.object_id);
      } else if (event.kind === 'cleared') {
        state.cache.delete(event.object_id);
      } else if (event.kind === 'message' && event.message) {
        const message = event.message, isNew = CC.upsert(message);
        const mine = message.sender_id === state.user.id;
        if (!mine && message.receipts.some(r => r.user_id === state.user.id && !r.delivered_at)) { undelivered.push(message.id); fresh.push(message); }
        else if (isNew && !mine) fresh.push(message);
      }
    }
    state.cursor = result.cursor;
    state.ready = true;
    if (undelivered.length) api('/api/delivered', { message_ids: undelivered }).catch(() => {});
    if (first) api('/api/delivered', { all: true }).catch(() => {});
    CC.emit('sync', { first, fresh, events: result.events });
  }
  async function syncLoop() {
    if (looping) return;
    looping = true;
    let delay = 0;
    while (state.token) {
      try {
        syncAbort = new AbortController();
        const hidden = document.hidden && !CC.inCall;
        const result = await api('/api/sync?' + query({ cursor: state.cursor, wait: state.cursor >= 0 ? 25 : '', background: hidden ? 1 : '' }), undefined, { signal: syncAbort.signal });
        applySync(result);
        delay = 0;
        if (!state.online) { state.online = true; CC.emit('online', true); }
      } catch (error) {
        if (!state.token) break;
        if (error.name === 'AbortError') continue;
        if (error.network && state.online) { state.online = false; CC.emit('online', false); }
        delay = Math.min((delay || 800) * 1.8, 12000);
        await sleep(delay);
      }
    }
    looping = false;
  }
  CC.resync = () => { if (syncAbort) syncAbort.abort(); };
  document.addEventListener('visibilitychange', () => CC.resync());
  window.addEventListener('online', () => CC.resync());

  // ------------------------------------------------------------------ personnes, noms, temps
  const TINTS = ['#0A66D8', '#D9480F', '#0E8F6E', '#A9328F', '#C2410C', '#1D7A9C', '#6D49C9', '#B4274B', '#4D7C0F', '#B7791F'];
  CC.tint = id => { let n = 0; for (const ch of String(id)) n = (n * 31 + ch.charCodeAt(0)) >>> 0; return TINTS[n % TINTS.length]; };
  // Le nom du répertoire du téléphone d'abord, comme dans une application d'appels ; sinon le nom choisi par la personne.
  CC.nameOf = p => !p ? 'Compte CongoChat' : p.contact_name || p.display_name || [p.first_name, p.last_name].filter(Boolean).join(' ') || p.phone_text || 'Compte CongoChat';
  CC.handleOf = p => !p ? '' : p.phone_text || (p.contact_name && p.display_name ? '~' + p.display_name : p.username && !/^t\d+$/.test(p.username) ? '@' + p.username : '');
  CC.firstName = p => CC.nameOf(p).split(' ')[0];
  CC.me = () => state.user || {};
  CC.isMe = id => !!state.user && id === state.user.id;
  CC.peerOf = t => t.kind === 'direct' ? (t.members.find(m => m.id !== state.user.id) || t.members[0]) : null;
  CC.titleOf = t => t.kind === 'group' ? (t.title || 'Groupe') : CC.nameOf(CC.peerOf(t));
  CC.member = (t, id) => t && t.members.find(m => m.id === id);
  CC.isBlocked = id => state.blocks.some(b => b.id === id);
  const pad = n => String(n).padStart(2, '0');
  const DAYS = ['dimanche', 'lundi', 'mardi', 'mercredi', 'jeudi', 'vendredi', 'samedi'];
  const MONTHS = ['janvier', 'février', 'mars', 'avril', 'mai', 'juin', 'juillet', 'août', 'septembre', 'octobre', 'novembre', 'décembre'];
  const dayIndex = d => Math.floor((d.getTime() - d.getTimezoneOffset() * 60000) / 86400000);
  CC.clock = ts => { const d = new Date(ts * 1000); return pad(d.getHours()) + ':' + pad(d.getMinutes()); };
  CC.shortDate = ts => { const d = new Date(ts * 1000); return pad(d.getDate()) + '/' + pad(d.getMonth() + 1) + '/' + d.getFullYear(); };
  CC.listTime = ts => {
    const d = new Date(ts * 1000), gap = dayIndex(new Date()) - dayIndex(d);
    return gap <= 0 ? CC.clock(ts) : gap === 1 ? 'Hier' : gap < 7 ? DAYS[d.getDay()] : CC.shortDate(ts);
  };
  CC.dayLabel = ts => {
    const d = new Date(ts * 1000), gap = dayIndex(new Date()) - dayIndex(d);
    if (gap <= 0) return 'Aujourd’hui';
    if (gap === 1) return 'Hier';
    const text = `${DAYS[d.getDay()]} ${d.getDate()} ${MONTHS[d.getMonth()]}`;
    return (gap < 300 ? text : text + ' ' + d.getFullYear()).replace(/^./, c => c.toUpperCase());
  };
  CC.sameDay = (a, b) => dayIndex(new Date(a * 1000)) === dayIndex(new Date(b * 1000));
  CC.isOnline = p => !!p && !!p.seen_at && CC.now() - p.seen_at < 40;
  CC.isTyping = p => !!p && !!p.typing_at && CC.now() - p.typing_at < 7;
  CC.lastSeen = p => {
    if (!p || !p.seen_at) return '';
    if (CC.isOnline(p)) return 'en ligne';
    const d = new Date(p.seen_at * 1000), gap = dayIndex(new Date()) - dayIndex(d);
    return 'vu ' + (gap <= 0 ? 'aujourd’hui' : gap === 1 ? 'hier' : 'le ' + CC.shortDate(p.seen_at)) + ' à ' + CC.clock(p.seen_at);
  };
  CC.duration = seconds => { seconds = Math.max(0, Math.round(seconds)); return Math.floor(seconds / 60) + ':' + pad(seconds % 60); };
  CC.size = bytes => bytes < 1024 ? bytes + ' o' : bytes < 1048576 ? Math.round(bytes / 1024) + ' Ko' : (bytes / 1048576).toFixed(1).replace('.', ',') + ' Mo';

  function avatar(entity, size, options = {}) {
    const el = h('span', { class: 'av', style: { '--s': (size || 48) + 'px' } });
    const group = entity && entity.kind === 'group';
    const person = entity && entity.kind === 'direct' ? CC.peerOf(entity) : entity;
    const fallback = () => {
      el.replaceChildren();
      if (group) { el.classList.add('av-group'); el.append(icon('users')); return; }
      el.style.setProperty('--tint', CC.tint(person ? person.id : 'x'));
      el.append((CC.nameOf(person).match(/\p{L}|\p{N}/u) || ['?'])[0].toUpperCase());
    };
    const version = group ? entity.avatar_version : person && person.avatar_version;
    if (version) {
      const img = h('img', { alt: '', src: (group ? '/api/thread-avatar/' + entity.id : '/api/avatar/' + person.id) + '?v=' + version, loading: 'lazy' });
      img.onerror = fallback;
      el.append(img);
    } else fallback();
    if (options.presence && person && !group && CC.isOnline(person) && !CC.isMe(person.id)) el.append(h('i', { class: 'av-dot' }));
    return el;
  }
  CC.avatar = avatar;

  // Aperçu d'un message (liste des discussions, réponses, notifications).
  CC.systemText = (m, thread) => {
    const meta = m.meta || {}, who = CC.isMe(m.sender_id) ? 'Vous' : CC.nameOf(m.sender);
    const vous = CC.isMe(m.sender_id);
    const names = (meta.users || []).map(u => CC.isMe(u.id) ? 'vous' : u.name).join(', ');
    switch (meta.e) {
      case 'created': return `${who} ${vous ? 'avez' : 'a'} créé le groupe « ${meta.title || (thread && thread.title) || ''} »`;
      case 'renamed': return `${who} ${vous ? 'avez' : 'a'} renommé le groupe en « ${meta.title} »`;
      case 'description': return `${who} ${vous ? 'avez' : 'a'} modifié la description du groupe`;
      case 'avatar': return `${who} ${vous ? 'avez' : 'a'} changé la photo du groupe`;
      case 'announce': return meta.on ? `${who} ${vous ? 'avez' : 'a'} réservé l’envoi de messages aux administrateurs` : `${who} ${vous ? 'avez' : 'a'} autorisé tous les membres à écrire`;
      case 'added': return `${who} ${vous ? 'avez' : 'a'} ajouté ${names}`;
      case 'removed': return `${who} ${vous ? 'avez' : 'a'} retiré ${names}`;
      case 'left': return `${who} ${vous ? 'avez' : 'a'} quitté le groupe`;
      case 'admin': return `${names} ${names === 'vous' ? 'êtes' : 'est'} maintenant administrateur`;
      case 'unadmin': return `${names} ${names === 'vous' ? 'n’êtes' : 'n’est'} plus administrateur`;
      default: return 'Information du groupe';
    }
  };
  CC.preview = (m, thread) => {
    if (!m) return '';
    if (m.deleted_at) return 'Message supprimé';
    if (m.kind === 'system') return CC.systemText(m, thread);
    const voice = m.meta && m.meta.voice;
    const label = { image: '📷 Photo', video: '🎥 Vidéo', audio: voice ? '🎤 Message vocal' : '🎵 Audio', file: '📄 ' + (m.filename || 'Document') }[m.kind];
    if (!label) return m.body;
    if (voice && m.meta.duration) return `🎤 Message vocal (${CC.duration(m.meta.duration)})`;
    return m.body ? label.split(' ')[0] + ' ' + m.body : label;
  };

  // ------------------------------------------------------------------ pile « retour »
  const backStack = [];
  CC.pushBack = close => { backStack.push(close); history.pushState({ cc: backStack.length }, ''); return close; };
  window.addEventListener('popstate', event => {
    if (location.hash.length > 1) return;  // lien « # » venu de l'application native, traité par hashchange
    const depth = (event.state && event.state.cc) || 0;
    while (backStack.length > depth) backStack.pop()();
  });
  CC.goBack = () => {
    if (CC.inCall) { CC.toast('Raccrochez pour quitter l’appel.'); return true; }
    if (!backStack.length) return false;
    history.back();
    return true;
  };
  CC.backDepth = () => backStack.length;
  window.CongoChat = { back: () => CC.goBack(), native: (name, data) => CC.fromNative(name, data) };

  // ------------------------------------------------------------------ composants
  const layer = () => document.getElementById('layer');
  CC.toast = (text, options = {}) => {
    const box = document.getElementById('toasts');
    const el = h('div', { class: 'toast' + (options.error ? ' error' : ''), role: 'status' }, h('span', { text }));
    if (options.action) el.append(h('button', { type: 'button', text: options.action, onclick: () => { el.remove(); options.onAction(); } }));
    box.append(el);
    setTimeout(() => el.classList.add('out'), options.long ? 5600 : 3200);
    setTimeout(() => el.remove(), options.long ? 6000 : 3600);
  };
  CC.fail = error => { if (error && error.name !== 'AbortError' && !error.aborted) CC.toast(error.message || 'Action impossible.', { error: true }); };
  CC.run = async (promise, done) => { try { const value = await promise; if (done) CC.toast(done); return value; } catch (error) { CC.fail(error); return undefined; } };

  // Fenêtre : feuille en bas sur téléphone, boîte centrée sur grand écran.
  function modal(content, options = {}) {
    const scrim = h('div', { class: 'scrim ' + (options.kind || 'sheet') });
    const box = h('div', { class: 'modal', role: 'dialog', 'aria-modal': 'true', 'aria-label': options.label || 'Fenêtre' }, content);
    scrim.append(box);
    let closed = false;
    const close = () => { if (closed) return; closed = true; scrim.classList.remove('in'); setTimeout(() => scrim.remove(), 180); if (options.onClose) options.onClose(); };
    CC.pushBack(close);
    scrim.addEventListener('mousedown', e => { if (e.target === scrim && !options.sticky) CC.goBack(); });
    scrim.addEventListener('keydown', e => { if (e.key === 'Escape' && !options.sticky) { e.stopPropagation(); CC.goBack(); } });
    layer().append(scrim);
    requestAnimationFrame(() => scrim.classList.add('in'));
    const focus = box.querySelector('[autofocus],input,textarea,button');
    if (focus && !options.noFocus) setTimeout(() => focus.focus({ preventScroll: true }), 60);
    return { el: box, close: () => { if (!closed) CC.goBack(); } };
  }
  CC.modal = modal;
  // Page : plein écran sur téléphone, panneau sur grand écran.
  CC.page = (title, body, options = {}) => {
    const head = h('header', { class: 'bar' }, iconButton('back', 'Retour', () => CC.goBack()), h('h2', { text: title }), options.actions || null);
    const content = h('div', { class: 'page-body' }, body);
    const m = modal([head, content], { kind: 'page', label: title, onClose: options.onClose, noFocus: !options.focus });
    return Object.assign(m, { body: content, head, setTitle: t => { head.querySelector('h2').textContent = t; } });
  };
  CC.confirm = (title, text, ok = 'Confirmer', danger = false) => new Promise(resolve => {
    let answer = false;
    const m = modal([
      h('h3', { text: title }), text ? h('p', { class: 'muted', text }) : null,
      h('div', { class: 'row-end' },
        h('button', { class: 'btn ghost', type: 'button', text: 'Annuler', onclick: () => m.close() }),
        h('button', { class: 'btn' + (danger ? ' danger' : ''), type: 'button', text: ok, autofocus: true, onclick: () => { answer = true; m.close(); } })),
    ], { kind: 'dialog', label: title, onClose: () => resolve(answer) });
  });
  CC.prompt = (title, value = '', options = {}) => new Promise(resolve => {
    let answer = null;
    const input = options.multiline
      ? h('textarea', { class: 'field', rows: 4, maxlength: options.max || 500, placeholder: options.placeholder || '' })
      : h('input', { class: 'field', type: 'text', maxlength: options.max || 80, placeholder: options.placeholder || '', autocomplete: 'off' });
    input.value = value;
    const submit = () => { const v = input.value.trim(); if (!v && !options.allowEmpty) { input.focus(); return; } answer = v; m.close(); };
    if (!options.multiline) input.addEventListener('keydown', e => { if (e.key === 'Enter') submit(); });
    const m = modal([
      h('h3', { text: title }), options.help ? h('p', { class: 'muted', text: options.help }) : null, input,
      h('div', { class: 'row-end' },
        h('button', { class: 'btn ghost', type: 'button', text: 'Annuler', onclick: () => m.close() }),
        h('button', { class: 'btn', type: 'button', text: options.ok || 'Enregistrer', onclick: submit })),
    ], { kind: 'dialog', label: title, onClose: () => resolve(answer) });
    setTimeout(() => { input.focus(); input.select && input.select(); }, 80);
  });
  // Menu d'actions : bulle près du bouton sur grand écran, feuille sur téléphone.
  CC.menu = (anchor, items, options = {}) => {
    items = items.filter(Boolean);
    const narrow = window.innerWidth < 720;
    const list = h('div', { class: 'menu-list', role: 'menu' });
    let m;
    for (const item of items) {
      if (item === '-') { list.append(h('hr')); continue; }
      list.append(h('button', {
        class: 'menu-item' + (item.danger ? ' danger' : ''), type: 'button', role: 'menuitem',
        onclick: () => { m.close(); setTimeout(item.run, narrow ? 200 : 0); },
      }, item.icon ? icon(item.icon) : null, h('span', { text: item.label })));
    }
    const content = [options.header || null, list];
    if (narrow || !anchor) { m = modal(content, { kind: 'sheet', label: 'Actions', noFocus: true }); return m; }
    m = modal(content, { kind: 'popover', label: 'Actions', noFocus: true });
    const rect = anchor.getBoundingClientRect(), box = m.el;
    const width = box.offsetWidth, height = box.offsetHeight;
    box.style.left = Math.max(8, Math.min(window.innerWidth - width - 8, options.alignRight ? rect.right - width : rect.left)) + 'px';
    const top = rect.bottom + height + 8 > window.innerHeight ? rect.top - height - 4 : rect.bottom + 4;
    box.style.top = Math.max(8, Math.min(window.innerHeight - height - 8, top)) + 'px';
    return m;
  };
  CC.empty = (iconName, title, text, action) => h('div', { class: 'empty' }, h('span', { class: 'empty-ic' }, icon(iconName)), h('h3', { text: title }), text ? h('p', { text }) : null, action || null);
  CC.spinner = () => h('div', { class: 'spinner', role: 'status', 'aria-label': 'Chargement' });
  CC.switch = (checked, onchange, label) => {
    const input = h('input', { type: 'checkbox', class: 'switch', role: 'switch', 'aria-label': label });
    input.checked = !!checked;
    input.addEventListener('change', () => onchange(input.checked, input));
    return input;
  };
  CC.row = (options) => {
    const el = h(options.onclick ? 'button' : 'div', { class: 'row' + (options.danger ? ' danger' : ''), type: options.onclick ? 'button' : null, onclick: options.onclick },
      options.lead || (options.icon ? h('span', { class: 'row-ic' }, icon(options.icon)) : null),
      h('span', { class: 'row-text' }, h('b', { text: options.title }), options.text ? h('small', { text: options.text }) : null),
      options.trail || null);
    return el;
  };

  // ------------------------------------------------------------------ thème
  CC.applyTheme = () => {
    const choice = prefs.get('theme', 'auto');
    const dark = choice === 'dark' || (choice === 'auto' && matchMedia('(prefers-color-scheme: dark)').matches);
    document.documentElement.dataset.theme = dark ? 'dark' : 'light';
    document.documentElement.dataset.wall = prefs.get('wall', 'kuba');
    const color = dark ? '#121C29' : '#FFFFFF';
    document.querySelector('meta[name=theme-color]').setAttribute('content', color);
    if (native) native.setTheme(dark, color);
  };
  matchMedia('(prefers-color-scheme: dark)').addEventListener('change', () => CC.applyTheme());

  // ------------------------------------------------------------------ sons et notifications
  let audioContext = null;
  CC.audio = () => { audioContext = audioContext || new (window.AudioContext || window.webkitAudioContext)(); if (audioContext.state === 'suspended') audioContext.resume(); return audioContext; };
  CC.beep = (notes, gain = 0.06) => {
    if (prefs.get('sound', '1') !== '1') return;
    try {
      const ctx = CC.audio();
      let t = ctx.currentTime;
      for (const [freq, len] of notes) {
        const osc = ctx.createOscillator(), g = ctx.createGain();
        osc.frequency.value = freq; osc.type = 'sine';
        g.gain.setValueAtTime(0, t); g.gain.linearRampToValueAtTime(gain, t + 0.015); g.gain.exponentialRampToValueAtTime(0.0001, t + len);
        osc.connect(g).connect(ctx.destination); osc.start(t); osc.stop(t + len + 0.02);
        t += len * 0.8;
      }
    } catch (_) { /* son indisponible */ }
  };
  CC.notify = (message, thread) => {
    if (native || !thread || thread.me.muted) return;
    const visible = !document.hidden && document.hasFocus();
    if (visible && state.active === thread.id) return;
    CC.beep([[880, 0.12], [1175, 0.2]]);
    if (!visible && 'Notification' in window && Notification.permission === 'granted') {
      const title = CC.titleOf(thread);
      const body = (thread.kind === 'group' ? CC.firstName(message.sender) + ' : ' : '') + CC.preview(message, thread);
      const n = new Notification(title, { body, tag: thread.id, icon: '/favicon.svg' });
      n.onclick = () => { window.focus(); CC.openThread(thread.id); n.close(); };
    }
  };

  // ------------------------------------------------------------------ démarrage
  CC.boot = async () => {
    CC.applyTheme();
    if (!state.token) { CC.showLogin(); return; }
    if (native) native.setSession(state.token);
    api('/api/media-session', {}).catch(() => {});
    CC.showApp();
    CC.syncContacts(false);  // sans rien demander : seulement si l'accès aux contacts est déjà accordé
    syncLoop();
  };
  window.addEventListener('DOMContentLoaded', () => CC.boot());
})();
