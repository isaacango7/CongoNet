/* CongoChat — appels audio et vidéo (WebRTC, signalisation par /api/rtc). */
'use strict';
(function () {
  const { h, icon, iconButton, api, state } = CC;
  let call = null;            // appel en cours sur cet appareil
  const dismissed = new Set(); // appels entrants déjà traités ici

  // ------------------------------------------------------------------ sonneries
  function tone(pattern) {
    let stopped = false, timer = 0;
    const play = () => {
      if (stopped) return;
      try {
        const ctx = CC.audio();
        let t = ctx.currentTime;
        for (const [freq, len, gap] of pattern.notes) {
          const osc = ctx.createOscillator(), g = ctx.createGain();
          osc.type = 'sine'; osc.frequency.value = freq;
          g.gain.setValueAtTime(0, t); g.gain.linearRampToValueAtTime(pattern.gain, t + 0.03); g.gain.setValueAtTime(pattern.gain, t + len - 0.05); g.gain.linearRampToValueAtTime(0, t + len);
          osc.connect(g).connect(ctx.destination); osc.start(t); osc.stop(t + len + 0.02);
          t += len + gap;
        }
      } catch (_) { /* son indisponible */ }
      timer = setTimeout(play, pattern.every);
    };
    play();
    return () => { stopped = true; clearTimeout(timer); };
  }
  const RINGBACK = { notes: [[440, 1.2, 0]], gain: 0.05, every: 4000 };
  const RINGTONE = { notes: [[784, 0.18, 0.04], [988, 0.18, 0.04], [1175, 0.3, 0.3], [784, 0.18, 0.04], [988, 0.18, 0.04], [1175, 0.3, 0]], gain: 0.09, every: 2600 };

  // ------------------------------------------------------------------ écran d'appel
  function screen(c) {
    const remote = h('video', { class: 'call-remote', autoplay: true, playsinline: true });
    const local = h('video', { class: 'call-local', autoplay: true, playsinline: true, muted: true });
    local.muted = true;
    const status = h('p', { class: 'call-status', text: '' });
    const controls = h('div', { class: 'call-controls' });
    const person = h('div', { class: 'call-person' }, CC.avatar(c.peer, 132), h('h2', { text: CC.nameOf(c.peer) }), status);
    const el = h('div', { class: 'call' + (c.mode === 'video' ? ' video' : ''), role: 'dialog', 'aria-label': 'Appel avec ' + CC.nameOf(c.peer) },
      remote, h('div', { class: 'call-shade' }), h('header', { class: 'call-top' }, icon('lock'), 'Appel sur le réseau CongoNet'), person, local, controls);
    document.getElementById('layer').append(el);
    return { el, remote, local, status, controls };
  }
  const round = (name, label, onclick, cls) => h('button', { class: 'call-btn ' + (cls || ''), type: 'button', 'aria-label': label, title: label, onclick }, icon(name), h('span', { text: label }));
  function paintControls() {
    const c = call, ui = c.ui;
    if (c.phase === 'incoming') {
      ui.controls.replaceChildren(round('phone', 'Refuser', () => finish('declined'), 'red hang'), round(c.mode === 'video' ? 'video' : 'phone', 'Répondre', accept, 'green'));
      return;
    }
    const audioTrack = c.stream && c.stream.getAudioTracks()[0], videoTrack = c.stream && c.stream.getVideoTracks()[0];
    ui.controls.replaceChildren(...[
      round(audioTrack && !audioTrack.enabled ? 'micoff' : 'mic', audioTrack && !audioTrack.enabled ? 'Réactiver le micro' : 'Couper le micro', () => { if (audioTrack) { audioTrack.enabled = !audioTrack.enabled; paintControls(); } }, audioTrack && !audioTrack.enabled ? 'on' : ''),
      c.mode === 'video' ? round(videoTrack && !videoTrack.enabled ? 'videooff' : 'video', videoTrack && !videoTrack.enabled ? 'Réactiver la caméra' : 'Couper la caméra', () => { if (videoTrack) { videoTrack.enabled = !videoTrack.enabled; ui.local.hidden = !videoTrack.enabled; paintControls(); } }, videoTrack && !videoTrack.enabled ? 'on' : '') : null,
      c.mode === 'video' && 'ontouchstart' in window ? round('flip', 'Changer de caméra', flipCamera) : null,
      CC.native ? round('speaker', c.speaker ? 'Haut-parleur activé' : 'Haut-parleur', () => { c.speaker = !c.speaker; CC.native.setSpeaker(c.speaker); paintControls(); }, c.speaker ? 'on' : '') : null,
      round('phone', 'Raccrocher', () => finish('ended'), 'red hang')].filter(Boolean));
  }
  function setStatus(text) { if (call) call.ui.status.textContent = text; }

  // ------------------------------------------------------------------ média et connexion
  async function media(mode, facing) {
    if (!navigator.mediaDevices) throw new Error('Les appels ne sont pas disponibles sur cet appareil.');
    try {
      return await navigator.mediaDevices.getUserMedia({ audio: { echoCancellation: true, noiseSuppression: true, autoGainControl: true }, video: mode === 'video' ? { facingMode: facing || 'user', width: { ideal: 960 }, height: { ideal: 540 } } : false });
    } catch (error) {
      throw new Error(mode === 'video' ? 'Autorisez le micro et la caméra pour passer un appel vidéo.' : 'Autorisez le micro pour passer un appel.');
    }
  }
  async function flipCamera() {
    const c = call;
    if (!c || !c.stream) return;
    c.facing = c.facing === 'environment' ? 'user' : 'environment';
    try {
      const fresh = await navigator.mediaDevices.getUserMedia({ video: { facingMode: { exact: c.facing } } });
      const track = fresh.getVideoTracks()[0], old = c.stream.getVideoTracks()[0];
      const sender = c.pc && c.pc.getSenders().find(s => s.track && s.track.kind === 'video');
      if (sender) await sender.replaceTrack(track);
      if (old) { c.stream.removeTrack(old); old.stop(); }
      c.stream.addTrack(track);
      c.ui.local.srcObject = c.stream;
    } catch (_) { CC.toast('Autre caméra indisponible.'); }
  }
  function connect(iceServers) {
    const c = call;
    if (c.pc) return;
    const pc = c.pc = new RTCPeerConnection({ iceServers: iceServers || [] });
    c.stream.getTracks().forEach(track => pc.addTrack(track, c.stream));
    pc.onicecandidate = e => { if (e.candidate) signal({ type: 'candidate', candidate: e.candidate.toJSON() }); };
    pc.ontrack = e => { if (c.ui.remote.srcObject !== e.streams[0]) { c.ui.remote.srcObject = e.streams[0]; c.ui.remote.play().catch(() => {}); } };
    pc.onconnectionstatechange = () => {
      if (call !== c) return;
      if (pc.connectionState === 'connected' && !c.connectedAt) { c.connectedAt = Date.now(); c.ui.el.classList.add('live'); c.clock = setInterval(() => setStatus(CC.duration((Date.now() - c.connectedAt) / 1000)), 1000); setStatus('0:00'); }
      else if (pc.connectionState === 'disconnected') setStatus('Reconnexion…');
      else if (pc.connectionState === 'failed') { setStatus('Connexion perdue'); finish('ended', 'La connexion avec votre correspondant a été perdue.'); }
    };
  }
  const signal = payload => { if (call) call.outbox.push({ id: CC.uid(), payload }); };
  async function handle(s) {
    const c = call, pc = c.pc, p = s.payload;
    if (p.type === 'ready' && c.caller && !c.offered) {
      c.offered = true;
      const offer = await pc.createOffer();
      await pc.setLocalDescription(offer);
      signal({ type: 'offer', sdp: offer.sdp });
    } else if (p.type === 'offer' && !c.caller) {
      await pc.setRemoteDescription({ type: 'offer', sdp: p.sdp });
      const answer = await pc.createAnswer();
      await pc.setLocalDescription(answer);
      signal({ type: 'answer', sdp: answer.sdp });
      await flush();
    } else if (p.type === 'answer' && c.caller) {
      await pc.setRemoteDescription({ type: 'answer', sdp: p.sdp });
      await flush();
    } else if (p.type === 'candidate') {
      if (pc.remoteDescription) await pc.addIceCandidate(p.candidate).catch(() => {});
      else c.candidates.push(p.candidate);
    }
  }
  async function flush() { const c = call; for (const cand of c.candidates.splice(0)) await c.pc.addIceCandidate(cand).catch(() => {}); }
  // Boucle de signalisation : envoie ce qui attend, lit les signaux du correspondant et sert de battement de cœur.
  async function loop(c) {
    while (call === c && !c.over) {
      try {
        const sending = c.phase === 'active' ? c.outbox.splice(0, 30) : [];
        let r;
        try { r = await api('/api/rtc', { call_id: c.id, cursor: c.cursor, signals: sending }); }
        catch (error) { c.outbox.unshift(...sending); throw error; }
        if (call !== c || c.over) return;
        if (r.state === 'declined') { finish(null, CC.nameOf(c.peer) + ' a refusé l’appel.'); return; }
        if (r.state === 'ended') { finish(null, c.connectedAt ? '' : c.caller ? CC.nameOf(c.peer) + ' ne répond pas.' : 'Appel manqué de ' + CC.nameOf(c.peer) + '.'); return; }
        if (r.state === 'accepted' && c.phase === 'outgoing') { c.phase = 'active'; if (c.stopTone) c.stopTone(); setStatus('Connexion…'); connect(r.iceServers); }
        if (c.phase === 'active' && !c.pc) connect(r.iceServers);
        c.cursor = r.cursor;
        for (const s of r.signals) await handle(s);
        c.errors = 0;
      } catch (error) {
        if (error.status === 404 || error.status === 403) { finish(null, 'Appel terminé.'); return; }
        if (++c.errors > 12) { finish('ended', 'Réseau CongoNet injoignable : appel terminé.'); return; }
      }
      await new Promise(r => setTimeout(r, c.phase === 'active' && !c.connectedAt ? 350 : 900));
    }
  }
  function begin(c) {
    call = c;
    CC.inCall = true;
    Object.assign(c, { outbox: [], candidates: [], cursor: 0, errors: 0 });
    c.ui = screen(c);
    if (c.stream) c.ui.local.srcObject = c.stream;
    c.ui.local.hidden = c.mode !== 'video' || !c.stream;
    paintControls();
  }
  // `state` : état à envoyer au serveur (« ended », « declined ») ou null si l'appel est déjà terminé côté serveur.
  function finish(newState, message) {
    const c = call;
    if (!c || c.over) return;
    c.over = true;
    if (c.stopTone) c.stopTone();
    clearInterval(c.clock);
    dismissed.add(c.id);
    if (newState) api('/api/call-state', { call_id: c.id, state: newState }).catch(() => {});
    if (c.pc) c.pc.close();
    if (c.stream) c.stream.getTracks().forEach(t => t.stop());
    c.ui.el.remove();
    call = null;
    CC.inCall = false;
    if (CC.native) { CC.native.callState(false, false); CC.native.setSpeaker(false); }
    if (message) CC.toast(message, { long: true });
    CC.beep([[520, 0.12], [390, 0.2]]);
    CC.resync();
  }

  CC.startCall = async (thread, mode) => {
    if (call) { CC.toast('Vous êtes déjà en appel.'); return; }
    const peer = CC.peerOf(thread);
    if (!peer) return;
    if (CC.isBlocked(peer.id)) { CC.toast('Débloquez ce contact pour l’appeler.'); return; }
    let stream;
    try { stream = await media(mode); } catch (error) { CC.fail(error); return; }
    let id;
    try { id = (await api('/api/call', { thread_id: thread.id, mode })).id; }
    catch (error) { stream.getTracks().forEach(t => t.stop()); CC.fail(error); return; }
    const c = { id, mode, peer, caller: true, phase: 'outgoing', stream, speaker: mode === 'video' };
    begin(c);
    setStatus('Appel en cours…');
    c.stopTone = tone(RINGBACK);
    if (CC.native) { CC.native.callState(true, mode === 'video'); CC.native.setSpeaker(c.speaker); }
    loop(c);
  };
  function ring(info, autoAccept) {
    if (call || dismissed.has(info.id)) return;
    const c = { id: info.id, mode: info.mode, peer: info.peer, caller: false, phase: 'incoming', stream: null, speaker: info.mode === 'video' };
    begin(c);
    setStatus(info.mode === 'video' ? 'Appel vidéo entrant' : 'Appel audio entrant');
    if (autoAccept) accept(); else c.stopTone = tone(RINGTONE);
  }
  async function accept() {
    const c = call;
    if (!c || c.phase !== 'incoming') return;
    c.phase = 'accepting';
    if (c.stopTone) c.stopTone();
    setStatus('Connexion…');
    try {
      c.stream = await media(c.mode);
      if (call !== c || c.over) { c.stream.getTracks().forEach(t => t.stop()); return; }
      await api('/api/call-state', { call_id: c.id, state: 'accepted' });
    } catch (error) { CC.fail(error); finish(error.status ? null : 'declined'); return; }
    c.phase = 'active';
    c.ui.local.srcObject = c.stream;
    c.ui.local.hidden = c.mode !== 'video';
    paintControls();
    if (CC.native) { CC.native.callState(true, c.mode === 'video'); CC.native.setSpeaker(c.speaker); }
    signal({ type: 'ready' });
    loop(c);
  }
  CC.incomingFromNative = async (id, autoAccept) => {
    for (let i = 0; i < 25 && !state.ready; i++) await new Promise(r => setTimeout(r, 200));
    CC.resync();
    await new Promise(r => setTimeout(r, 400));
    const info = state.calls.find(x => x.id === id);
    if (info && info.state === 'ringing' && info.callee_id === state.user.id) ring(info, autoAccept); else CC.toast('Cet appel est terminé.');
  };
  CC.on('sync', () => {
    const me = state.user.id;
    const incoming = state.calls.find(x => x.state === 'ringing' && x.callee_id === me && CC.now() - x.created_at < 60 && !dismissed.has(x.id));
    if (incoming && !call) ring(incoming, false);
    // L'appelant a raccroché avant la réponse : l'écran d'appel entrant disparaît.
    if (call && call.phase === 'incoming') {
      const now = state.calls.find(x => x.id === call.id);
      if (!now || now.state !== 'ringing') finish(null, 'Appel manqué de ' + CC.nameOf(call.peer) + '.');
    }
  });

  // ------------------------------------------------------------------ journal d'appels
  CC.tabs.calls = root => {
    const list = h('div', { class: 'scroll' });
    function update() {
      const me = state.user ? state.user.id : '';
      if (CC.currentTab() === 'calls' && state.calls.length) CC.prefs.set('calls-seen', String(CC.now()));
      const nodes = state.calls.filter(c => c.state !== 'ringing' || c.caller_id === me).map(c => {
        const out = c.caller_id === me, missed = !c.accepted_at && c.state !== 'ringing';
        const label = c.state === 'ringing' ? 'Appel en cours…' : out ? (missed ? (c.state === 'declined' ? 'Refusé' : 'Sans réponse') : 'Sortant') : missed ? (c.state === 'declined' ? 'Refusé par vous' : 'Manqué') : 'Entrant';
        const length = c.accepted_at && c.state === 'ended' ? ' · ' + CC.duration(c.updated_at - c.accepted_at) : '';
        const thread = state.byId.get(c.thread_id);
        return h('div', { class: 'row call-row' }, CC.avatar(c.peer, 48),
          h('span', { class: 'row-text' }, h('b', { class: missed && !out ? 'missed' : '', text: CC.nameOf(c.peer) }),
            h('small', {}, icon(out ? 'outgoing' : 'incoming', 'dir' + (missed ? ' missed' : '')), label + length + ' · ' + CC.listTime(c.created_at) + (CC.listTime(c.created_at).includes(':') ? '' : ' ' + CC.clock(c.created_at)))),
          thread ? iconButton(c.mode === 'video' ? 'video' : 'phone', 'Rappeler ' + CC.nameOf(c.peer), () => CC.startCall(thread, c.mode)) : null);
      });
      const top = list.scrollTop;
      list.replaceChildren(...(nodes.length ? nodes : [CC.empty('phone', 'Aucun appel', 'Ouvrez une discussion puis touchez le téléphone ou la caméra pour appeler.')]));
      list.scrollTop = top;
    }
    root.append(h('header', { class: 'bar' }, h('h1', { text: 'Appels' })), list);
    update();
    return { update };
  };
})();
