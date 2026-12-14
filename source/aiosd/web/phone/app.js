/* Svareon phone app: pairing, Home, Needs you, History, Safety, offline, and the passkey page
   that Telegram's Verify button opens. Plain JavaScript, no libraries, nothing from the internet.
   Everything shown is built with textContent, never as HTML, because cards carry text from outside.
   Licensed under the Apache License, Version 2.0. */
'use strict';
var AIOS = (function () {
  var doc = typeof document !== 'undefined' ? document : null;
  var LS = (function () { try { return window.localStorage; } catch (e) { return { getItem: function () { return null; }, setItem: function () {}, removeItem: function () {} }; } })();
  var PHONE_KINDS = ['mail.send', 'calendar.respond', 'system.change'];
  var st = {
    key: '', dev: null, pc: '', theme: 'default', lastSeen: 0, queue: [], tab: 'home', card: '', result: null,
    state: null, offline: false, history: [], hOpen: '', hQuery: '', replyTo: null, timer: null, install: null,
    rec: null, bound: false, busy: false
  };

  function $(id) { return doc.getElementById(id); }
  function loadLocal() {
    st.key = LS.getItem('aios.key') || '';
    try { st.dev = JSON.parse(LS.getItem('aios.dev') || 'null'); } catch (e) { st.dev = null; }
    st.pc = LS.getItem('aios.pc') || '';
    st.theme = LS.getItem('aios.theme') || 'default';
    st.lastSeen = +(LS.getItem('aios.seen') || 0);
    try { st.queue = JSON.parse(LS.getItem('aios.queue') || '[]') || []; } catch (e) { st.queue = []; }
  }
  function saveQueue() { LS.setItem('aios.queue', JSON.stringify(st.queue.slice(-10))); }
  function forget() {
    ['aios.key', 'aios.dev', 'aios.queue', 'aios.seen'].forEach(function (k) { LS.removeItem(k); });
    st.key = ''; st.dev = null; st.queue = []; st.state = null;
    if (st.timer) { clearInterval(st.timer); st.timer = null; }
  }

  // ---------------------------------------------------------------- small helpers
  function el(tag, cls, text) {
    var e = doc.createElement(tag);
    if (cls) e.className = cls;
    if (text !== undefined && text !== null) e.textContent = String(text);
    return e;
  }
  function svg(paths, size, stroke) {
    var ns = 'http://www.w3.org/2000/svg';
    var s = doc.createElementNS(ns, 'svg');
    s.setAttribute('width', size || 20); s.setAttribute('height', size || 20);
    s.setAttribute('viewBox', '0 0 24 24'); s.setAttribute('aria-hidden', 'true');
    s.setAttribute('fill', 'none'); s.setAttribute('stroke', 'currentColor');
    s.setAttribute('stroke-width', stroke || 2); s.setAttribute('stroke-linecap', 'round');
    paths.forEach(function (d) { var p = doc.createElementNS(ns, 'path'); p.setAttribute('d', d); s.appendChild(p); });
    return s;
  }
  function fingerIcon() {
    return svg(['M12 4a7 7 0 0 0-7 7v2M12 4a7 7 0 0 1 7 7v4M9 20c1-2 1.5-4 1.5-7a1.5 1.5 0 0 1 3 0c0 3-.5 5.5-1.5 8M7 18c.7-1.5 1-3.2 1-5a4 4 0 0 1 8 0']);
  }
  function pad(n) { return (n < 10 ? '0' : '') + n; }
  function hhmm(ts) { var d = new Date(ts * 1000); return pad(d.getHours()) + ':' + pad(d.getMinutes()); }
  function fmtCode(c) { c = String(c || ''); return c.length === 6 ? c.slice(0, 3) + ' ' + c.slice(3) : c; }
  function digits(s) { return String(s || '').replace(/\D/g, ''); }
  function setPc(name) {
    if (name) st.pc = String(name);
    var all = doc.querySelectorAll('.pc');
    for (var i = 0; i < all.length; i++) all[i].textContent = st.pc || 'your computer';
  }
  function applyTheme(t) {
    st.theme = t === 'helm' || t === 'aurora' ? t : 'default';
    doc.body.className = 'th-' + st.theme;
    var m = doc.querySelector('meta[name="theme-color"]');
    if (m) m.setAttribute('content', st.theme === 'helm' ? '#000000' : st.theme === 'aurora' ? '#051528' : '#f7f5f1');
  }
  var toastTimer = null;
  function toast(msg) {
    var t = $('toast');
    t.textContent = msg; t.hidden = false;
    if (toastTimer) clearTimeout(toastTimer);
    toastTimer = setTimeout(function () { t.hidden = true; }, 3500);
  }
  function show(screen) {
    ['pair', 'app', 'verify'].forEach(function (s) { $(s).hidden = s !== screen; });
  }

  // ---------------------------------------------------------------- talking to the computer
  function api(method, path, body) {
    var headers = {};
    if (st.key) headers['X-Phone-Key'] = st.key;
    if (body !== undefined) headers['Content-Type'] = 'application/json';
    return fetch('/phone/api/' + path, {
      method: method, headers: headers, body: body !== undefined ? JSON.stringify(body) : undefined,
      cache: 'no-store', credentials: 'omit', redirect: 'error'
    }).then(function (r) {
      return r.json().catch(function () { return {}; }).then(function (d) {
        if (r.status === 401 && d && d.unpaired && st.key) { forget(); pairTypeInit('This phone was disconnected from the computer. To use it again, make a new code in Settings, Phone.'); }
        return { ok: r.ok, status: r.status, d: d || {} };
      });
    });
  }

  // ---------------------------------------------------------------- passkeys
  function fromB64u(s) {
    s = String(s).replace(/-/g, '+').replace(/_/g, '/');
    while (s.length % 4) s += '=';
    var b = atob(s), u = new Uint8Array(b.length);
    for (var i = 0; i < b.length; i++) u[i] = b.charCodeAt(i);
    return u.buffer;
  }
  function toB64u(buf) {
    var u = new Uint8Array(buf), s = '';
    for (var i = 0; i < u.length; i++) s += String.fromCharCode(u[i]);
    return btoa(s).replace(/\+/g, '-').replace(/\//g, '_').replace(/=+$/, '');
  }
  function canPasskey() {
    return typeof window !== 'undefined' && !!window.PublicKeyCredential && !!window.isSecureContext;
  }
  function pkGet(o) {
    var pk = Object.assign({}, o, {
      challenge: fromB64u(o.challenge),
      allowCredentials: (o.allowCredentials || []).map(function (c) { return { type: c.type, id: fromB64u(c.id) }; })
    });
    return navigator.credentials.get({ publicKey: pk }).then(function (c) {
      return { id: toB64u(c.rawId), clientDataJSON: toB64u(c.response.clientDataJSON),
        authenticatorData: toB64u(c.response.authenticatorData), signature: toB64u(c.response.signature) };
    });
  }
  function pkCreate(o) {
    var pk = Object.assign({}, o, {
      challenge: fromB64u(o.challenge),
      user: Object.assign({}, o.user, { id: fromB64u(o.user.id) }),
      excludeCredentials: (o.excludeCredentials || []).map(function (c) { return { type: c.type, id: fromB64u(c.id) }; })
    });
    return navigator.credentials.create({ publicKey: pk }).then(function (c) {
      return { clientDataJSON: toB64u(c.response.clientDataJSON), attestationObject: toB64u(c.response.attestationObject) };
    });
  }
  function setupPasskey(code) {
    return api('POST', 'passkey/begin', code ? { code: code } : {}).then(function (b) {
      if (!b.ok) throw new Error(b.d.error || 'The passkey couldn\'t be set up.');
      return pkCreate(b.d.options);
    }).then(function (cred) { return api('POST', 'passkey/finish', cred); }).then(function (r) {
      if (!r.ok) throw new Error(r.d.error || 'The passkey couldn\'t be set up.');
      return r;
    });
  }
  function pkError(e) {
    if (e && e.name === 'NotAllowedError') return 'The fingerprint or face check was cancelled.';
    return (e && e.message) || 'That didn\'t work. Try again.';
  }

  // A fresh second check for one step: a passkey when this page can use one, else an authenticator code.
  function checkControls(box, o) {
    var s = st.state || {};
    var err = el('div', 'err'); err.hidden = true; err.setAttribute('role', 'alert');
    function showErr(m) { err.textContent = m || ''; err.hidden = !m; }
    var usePk = s.secure && s.device && s.device.passkey && canPasskey();
    if (usePk) {
      var b = el('button', 'btn primary big icon full');
      b.append(fingerIcon(), doc.createTextNode(o.label + ', confirm with fingerprint'));
      b.onclick = function () {
        b.disabled = true; showErr('');
        api('POST', 'challenge', { purpose: o.purpose }).then(function (c) {
          if (!c.ok) throw new Error(c.d.error);
          return pkGet(c.d.options);
        }).then(function (a) { return o.send({ assertion: a }); }).then(function (r) {
          if (r.ok) o.done(r); else showErr(r.d.error || 'That didn\'t work.');
        }).catch(function (e) { showErr(pkError(e)); }).then(function () { b.disabled = false; });
      };
      box.append(b);
    } else if (s.totp) {
      var lab = el('label', 'tiny', '6-digit code from your authenticator app');
      var inp = el('input', 'codefield num');
      inp.setAttribute('inputmode', 'numeric'); inp.setAttribute('autocomplete', 'one-time-code');
      inp.setAttribute('maxlength', '7'); inp.setAttribute('aria-label', '6-digit code from your authenticator app');
      inp.setAttribute('placeholder', '000 000');
      var go = el('button', 'btn primary big full', o.label);
      go.onclick = function () {
        var code = digits(inp.value);
        if (code.length !== 6) { showErr('Type the 6 digits your authenticator app shows now.'); return; }
        go.disabled = true; showErr('');
        o.send({ code: code }).then(function (r) {
          if (r.ok) o.done(r); else { showErr(r.d.error || 'That didn\'t work.'); inp.value = ''; }
        }).catch(function () { showErr('Can\'t reach the computer right now.'); }).then(function () { go.disabled = false; });
      };
      inp.addEventListener('keydown', function (e) { if (e.key === 'Enter') go.onclick(); });
      box.append(lab, inp, go);
    } else {
      box.append(el('div', 'note', 'To approve from the phone, set up an authenticator app in Settings, Phone on the computer.'));
    }
    box.append(err);
  }

  // ---------------------------------------------------------------- pairing
  function pairMsg(text, bad) {
    var m = $('pairMsg');
    m.textContent = text || ''; m.hidden = !text;
    m.className = 'msg' + (bad ? ' bad' : '');
  }
  function showPart(id) {
    ['pairCompare', 'pairType', 'pairInstall'].forEach(function (p) { $(p).hidden = p !== id; });
  }
  function pairTypeInit(msg) {
    show('pair'); showPart('pairType'); pairMsg(msg || '', false);
    $('pairTypeGo').onclick = function () {
      var code = digits($('pairInput').value);
      if (code.length !== 6) { pairMsg('Type the 6 digits your computer shows.', true); return; }
      doPair({ code: code });
    };
    $('pairInput').addEventListener('keydown', function (e) { if (e.key === 'Enter') $('pairTypeGo').onclick(); });
  }
  function pairFail(d) {
    pairMsg((d && d.error) || 'That didn\'t work.', true);
    if (d && (d.expired || d.locked)) showPart(d.locked ? null : 'pairType');
  }
  function pairCompare(token) {
    show('pair'); showPart('pairCompare');
    if (canPasskey()) $('pairNote').textContent = 'Then confirm with your fingerprint or face. This phone gets its own key, kept on the phone. No password is sent.';
    $('pairYes').disabled = true;
    api('POST', 'pair/info', { token: token }).then(function (r) {
      if (!r.ok) { pairFail(r.d); if (r.d.expired) pairTypeInit(r.d.error); return; }
      applyTheme(r.d.theme); setPc(r.d.computer);
      $('pairCode').textContent = fmtCode(r.d.code);
      $('pairYes').disabled = false;
    }).catch(function () { pairMsg('Can\'t reach the computer. Check that this phone is on the same Wi-Fi.', true); });
    $('pairYes').onclick = function () { doPair({ token: token }); };
    $('pairNo').onclick = function () {
      api('POST', 'pair/cancel', { token: token }).catch(function () {});
      showPart(null);
      pairMsg('Pairing cancelled. Nothing was connected. To try again, make a new code in Settings, Phone on the computer.', false);
    };
  }
  function doPair(body) {
    var btns = [$('pairYes'), $('pairTypeGo')];
    btns.forEach(function (b) { b.disabled = true; });
    pairMsg('', false);
    return api('POST', 'pair', body).then(function (r) {
      if (!r.ok) { pairFail(r.d); return; }
      st.key = r.d.key; st.dev = r.d.device;
      LS.setItem('aios.key', st.key); LS.setItem('aios.dev', JSON.stringify(st.dev));
      LS.setItem('aios.pc', r.d.computer || ''); LS.setItem('aios.theme', r.d.theme || 'default');
      setPc(r.d.computer); applyTheme(r.d.theme);
      var next = Promise.resolve();
      if (r.d.secure && canPasskey()) {
        next = setupPasskey(null).catch(function (e) {
          toast('No passkey was set up (' + pkError(e) + '). You can add one later on the Safety tab.');
        });
      }
      return next.then(function () {
        var standalone = typeof window !== 'undefined' && window.matchMedia && window.matchMedia('(display-mode: standalone)').matches;
        if (standalone) { appInit(); return; }
        show('pair'); showPart('pairInstall');
        $('installYes').onclick = function () {
          if (st.install) {
            st.install.prompt();
            st.install.userChoice.then(function () { st.install = null; appInit(); });
          } else {
            pairMsg('Use the steps above in your browser\'s menu. Then open Svareon from your Home Screen.', false);
          }
        };
        $('installNo').onclick = function () { appInit(); };
      });
    }).catch(function () {
      pairMsg('Can\'t reach the computer. Check that this phone is on the same Wi-Fi.', true);
    }).then(function () { btns.forEach(function (b) { b.disabled = false; }); });
  }

  // ---------------------------------------------------------------- card words
  function cardOf(n) { return (n && n.card) || {}; }
  function firstName(addr) { return String(addr || '').split('@')[0]; }
  function headline(n) {
    var c = cardOf(n);
    if (n.kind === 'mail.send') {
      var to = (c.to || [])[0] || 'someone';
      return /^re:/i.test(c.subject || '') ? 'Send the reply to ' + to + '?' : 'Send this mail to ' + to + '?';
    }
    if (n.kind === 'calendar.respond') return 'Answer the invite “' + (c.title || '') + '”?';
    if (n.kind === 'system.change') return 'Change ' + (c.what_words || c.what || 'a setting') + '?';
    return n.title || 'A task needs you';
  }
  function subline(n) {
    var c = cardOf(n);
    if (n.kind === 'mail.send') return (n.title || 'A task') + ' drafted it. ' + (c.subject ? 'Subject: ' + c.subject + '.' : '');
    if (n.kind === 'calendar.respond') return (c.when || '') + (c.organizer ? ' · from ' + c.organizer : '');
    if (n.kind === 'system.change') return c.why || n.reason || '';
    return 'This one needs you at the computer.';
  }
  function labels(kind) {
    if (kind === 'mail.send') return ['Send', 'Don\'t send'];
    if (kind === 'calendar.respond') return ['Send my answer', 'Don\'t answer'];
    return ['Change it', 'Leave it'];
  }
  function resultWords(kind, approved, n) {
    var c = cardOf(n), pc = st.pc || 'The computer';
    if (kind === 'mail.send') {
      return approved ? ['Sending', pc + ' sends it to ' + (c.to || []).join(', ') + ' now. Undo is open for ' + (c.undo_s || 10) + ' seconds.']
        : ['Not sent', 'Nothing was sent. Nothing left ' + pc + '.'];
    }
    if (kind === 'calendar.respond') return approved ? ['Approved', pc + ' sends your answer now.'] : ['Not answered', 'Nothing was sent.'];
    return approved ? ['Approved', pc + ' makes the change now.' + (c.note ? ' ' + c.note : '')] : ['Left as it is', 'Nothing was changed.'];
  }
  function groupHistory(items, now) {
    var t = new Date((now || Date.now() / 1000) * 1000);
    var today = new Date(t.getFullYear(), t.getMonth(), t.getDate()).getTime() / 1000;
    var groups = [], by = {};
    var q = st.hQuery.trim().toLowerCase();
    (items || []).forEach(function (it) {
      if (q && (String(it.title || '') + ' ' + String(it.answer || '')).toLowerCase().indexOf(q) < 0) return;
      var ts = +it.ts || 0, label;
      if (ts >= today) label = 'Today';
      else if (ts >= today - 86400) label = 'Yesterday';
      else label = new Date(ts * 1000).toLocaleDateString([], { weekday: 'short', day: 'numeric', month: 'short' });
      if (!by[label]) { by[label] = { label: label, items: [] }; groups.push(by[label]); }
      by[label].items.push(it);
    });
    return groups;
  }
  function dotClass(result) {
    var r = String(result || '').toLowerCase();
    if (r === 'finished' || r === 'done') return 'd good';
    if (r.indexOf('needs') === 0) return 'd amber';
    if (r === 'failed' || r === 'stopped') return 'd danger';
    return 'd';
  }

  // ---------------------------------------------------------------- the app
  function appInit() {
    show('app'); applyTheme(st.theme); setPc(st.pc);
    if (!st.bound) bindApp();
    go('home');
    refresh();
    if (!st.timer) st.timer = setInterval(function () { if (!doc.hidden) refresh(); }, 4000);
  }
  function bindApp() {
    st.bound = true;
    var tabs = doc.querySelectorAll('.tab');
    for (var i = 0; i < tabs.length; i++) {
      (function (b) { b.onclick = function () { go(b.getAttribute('data-tab')); }; })(tabs[i]);
    }
    $('stopBtn').onclick = pressStop;
    $('resumeBtn').onclick = openResume;
    $('retryBtn').onclick = function () { refresh(); };
    $('backHome').onclick = function () { go('home'); };
    $('sendBtn').onclick = sendAsk;
    $('askInput').addEventListener('keydown', function (e) { if (e.key === 'Enter') sendAsk(); });
    $('replyCancel').onclick = function () { st.replyTo = null; render(); };
    $('hSearch').addEventListener('input', function () { st.hQuery = $('hSearch').value; renderHistory(); });
    $('unpairBtn').onclick = unpairSelf;
    $('passkeyBtn').onclick = addPasskey;
    $('micBtn').onclick = toggleVoice;
    $('shCancel').onclick = closeSheet;
    $('sheetDim').onclick = closeSheet;
    if (doc.addEventListener) doc.addEventListener('visibilitychange', function () { if (!doc.hidden) refresh(); });
  }
  function go(tab) {
    st.tab = tab;
    if (tab !== 'approve') { st.result = null; }
    if (tab === 'history') loadHistory();
    render();
  }
  function refresh() {
    if (!st.key) return Promise.resolve();
    return api('GET', 'state').then(function (r) {
      if (r.status === 401) return;
      if (!r.ok) throw new Error('state');
      st.state = r.d; st.offline = false; st.lastSeen = Math.floor(Date.now() / 1000);
      LS.setItem('aios.seen', String(st.lastSeen)); LS.setItem('aios.pc', r.d.computer || '');
      LS.setItem('aios.theme', r.d.theme || 'default');
      setPc(r.d.computer); applyTheme(r.d.theme);
      flushQueue();
    }).catch(function () { st.offline = true; }).then(render);
  }
  function needsHere() { return ((st.state && st.state.needs) || []); }
  function render() {
    if (!st.key || $('app').hidden) return;
    var s = st.state || {}, off = st.offline || !st.state, frozen = !!s.frozen && !off;
    var titles = { home: 'Svareon', approve: 'Needs you', history: 'History', safety: 'Safety' };
    $('pageTitle').textContent = titles[st.tab] || 'Svareon';
    $('connDot').className = 'dot' + (off ? '' : (frozen ? ' danger' : ' good'));
    $('connLine').textContent = (st.pc || 'Your computer') + (off ? ' · not reachable' : (s.mode === 'tunnel' ? ' · secure tunnel' : ' · same Wi-Fi'));
    var sb = $('stopBtn');
    sb.className = 'stop' + (off ? ' off' : (frozen ? ' on' : ''));
    sb.disabled = off;
    $('stopLabel').textContent = frozen ? 'Stopped' : 'Stop';
    var acting = !frozen && !off && st.tab === 'home' && s.acting;
    $('acting').hidden = !acting;
    if (acting) {
      var at = $('actingText'); at.replaceChildren();
      at.append(el('b', null, 'AI is acting'), doc.createTextNode(' on ' + st.pc + (s.acting.what ? ' · ' + s.acting.what : '')));
    }
    $('stopped').hidden = !frozen;
    if (frozen) $('stoppedText').textContent = (s.frozen_summary || 'Nothing runs until you resume.');
    $('offline').hidden = !off;
    if (off) renderOffline();
    ['home', 'approve', 'history', 'safety'].forEach(function (t) { $(t).hidden = off || st.tab !== t; });
    if (!off) {
      if (st.tab === 'home') renderHome();
      if (st.tab === 'approve') renderApprove();
      if (st.tab === 'history') renderHistory();
      if (st.tab === 'safety') renderSafety();
    }
    var inp = $('askInput');
    inp.placeholder = off ? 'Write a request to send later…' : (frozen ? 'AI is stopped. Resume to send requests.' : 'Ask Svareon on ' + st.pc + '…');
    inp.disabled = frozen;
    $('sendBtn').disabled = frozen;
    $('replying').hidden = !st.replyTo;
    if (st.replyTo) $('replyingText').textContent = 'Continue: ' + st.replyTo.title;
    var canVoice = !off && s.can && s.can.voice && typeof window !== 'undefined' && window.MediaRecorder && navigator.mediaDevices;
    $('micBtn').hidden = !canVoice;
    var cur = st.tab === 'approve' ? 'home' : st.tab;
    var tabs = doc.querySelectorAll('.tab');
    for (var i = 0; i < tabs.length; i++) tabs[i].setAttribute('aria-current', tabs[i].getAttribute('data-tab') === cur ? 'page' : 'false');
    var n = needsHere().length;
    $('homeBadge').hidden = !(n && !off && cur !== 'home');
    $('homeBadge').textContent = String(n);
    if (typeof navigator !== 'undefined' && navigator.setAppBadge) { try { if (n) navigator.setAppBadge(n); else navigator.clearAppBadge(); } catch (e) { /* not supported */ } }
    doc.title = n ? '(' + n + ') Svareon' : 'Svareon';
  }
  function renderOffline() {
    var seen = st.lastSeen ? ' Last seen ' + hhmm(st.lastSeen) + '.' : '';
    $('offlineText').textContent = 'Check that this phone is on the same Wi-Fi as the computer. The computer may also be asleep or off.' + seen + ' Requests you send wait here and go out when it\'s back.';
    $('queuedWrap').hidden = !st.queue.length;
    var q = $('queued'); q.replaceChildren();
    st.queue.forEach(function (it) {
      var d = el('div', 'queued', it.text);
      d.append(el('div', 'tiny', 'Written ' + hhmm(it.t) + ' · sends when ' + (st.pc || 'the computer') + ' is back'));
      q.append(d);
    });
  }
  function renderHome() {
    var s = st.state, box = $('needs');
    box.replaceChildren();
    var needs = needsHere();
    if (!needs.length) box.append(el('div', 'small muted', 'Nothing needs you right now.'));
    needs.forEach(function (n) {
      var d = el('div', n.ok_here ? 'need' : 'need away');
      d.append(el('div', 'h', n.ok_here ? headline(n) : (n.title || 'A task needs you')));
      d.append(el('p', null, n.ok_here ? subline(n) : (n.note || 'This one needs you at the computer.')));
      if (n.ok_here) {
        var b = el('button', 'btn primary full', 'Review');
        b.onclick = function () { st.card = n.task + ':' + n.request; st.result = null; go('approve'); };
        d.append(b);
      } else if (n.request && ['ask', 'input', 'card'].indexOf(n.kind) < 0) {
        // Saying no is safe from anywhere; saying yes to this one waits for the computer.
        var no = el('button', 'btn full', 'Don\'t allow');
        no.onclick = function () {
          no.disabled = true;
          api('POST', 'decide', { task: n.task, request: n.request, decision: 'decline' }).then(function (r) {
            toast(r.ok ? 'Not allowed. Nothing was done.' : (r.d.error || 'That didn\'t work.')); refresh();
          }).catch(function () { toast('Can\'t reach the computer right now.'); }).then(function () { no.disabled = false; });
        };
        d.append(no);
      }
      box.append(d);
    });
    var run = $('running'); run.replaceChildren();
    var acting = s.acting && s.acting.task;
    (s.running || []).forEach(function (r) {
      var w = el('div', 'run'), row = el('div', 'row');
      row.append(el('span', 'ell', r.title));
      var stl = el('span', 'st' + (s.frozen ? ' danger' : (acting && r.id === acting ? ' amber' : '')), s.frozen ? 'Frozen' : (r.state || 'Working'));
      row.append(stl);
      var bar = el('div', 'bar'), fill = el('i', s.frozen ? 'danger' : '');
      fill.style.width = Math.max(4, Math.min(100, +r.pct || 0)) + '%';
      bar.append(fill); w.append(row, bar); run.append(w);
    });
    if (!(s.running || []).length) run.append(el('div', 'small muted', 'Nothing is running.'));
    var pins = s.pinned || [];
    $('pinWrap').hidden = !pins.length;
    var pw = $('pinned'); pw.replaceChildren();
    pins.forEach(function (p) {
      var t = el('div', 'tile');
      t.append(el('div', 'k', p.title), el('div', 'v num', p.value), el('div', 'w', p.when || ''));
      pw.append(t);
    });
  }
  function findCard() {
    var k = st.card;
    return needsHere().filter(function (n) { return n.task + ':' + n.request === k; })[0] || null;
  }
  function rowsBox(rows) {
    var d = el('div', 'rows');
    rows.forEach(function (r) { if (r[1] === undefined || r[1] === null || r[1] === '') return; var x = el('div'); x.append(el('span', null, r[0]), el('b', null, r[1])); d.append(x); });
    return d;
  }
  function renderApprove() {
    var body = $('approveBody'); body.replaceChildren();
    if (st.result) {
      var rb = el('div', 'box');
      rb.append(el('div', 'h', st.result.title), el('p', null, st.result.msg));
      if (st.result.undo && Date.now() < st.result.undoUntil) {
        var ub = el('button', 'btn mid', 'Undo');
        ub.onclick = function () {
          ub.disabled = true;
          api('POST', 'undo', { task: st.result.task, request: st.result.request }).then(function (r) {
            st.result = { title: r.ok && r.d.ok ? 'Undone' : 'Too late to undo', msg: r.ok && r.d.ok ? 'The mail wasn\'t sent. Nothing left the computer.' : 'The 10 seconds have passed, so it was sent.' };
            render();
          });
        };
        rb.append(ub);
        setTimeout(render, Math.max(0, st.result.undoUntil - Date.now()) + 50);
      }
      body.append(rb);
      return;
    }
    var n = findCard();
    if (!n) { body.append(el('div', 'box', 'This card was already answered, or its task stopped.')); return; }
    if (!n.ok_here || PHONE_KINDS.indexOf(n.kind) < 0) {
      var ab = el('div', 'box'); ab.append(el('div', 'h', n.title), el('p', null, 'This one needs you at the computer.'));
      body.append(ab); return;
    }
    var c = cardOf(n), det = el('div', 'detail');
    if (n.kind === 'mail.send') {
      body.append(el('div', 'h22', /^re:/i.test(c.subject || '') ? 'Send this reply?' : 'Send this mail?'));
      var to = el('div'); to.append(el('span', 'k', 'To '), el('b', null, (c.to || []).join(', ')));
      if (c.to_known) to.append(el('span', 'ok', ' · in your contacts'));
      det.append(to);
      if (c.warning) det.append(el('div', 'warn', c.warning));
      else if (!c.to_known) det.append(el('div', 'warn', 'This address isn\'t in your contacts. Check it before you send.'));
      if (c.payee_warning) det.append(el('div', 'warn', c.payee_warning));
      if ((c.cc || []).length) { var cc = el('div'); cc.append(el('span', 'k', 'Cc '), el('b', null, c.cc.join(', '))); det.append(cc); }
      if (c.from) { var fr = el('div'); fr.append(el('span', 'k', 'From '), doc.createTextNode(c.from)); det.append(fr); }
      var sj = el('div'); sj.append(el('span', 'k', 'Subject '), doc.createTextNode(c.subject || '')); det.append(sj);
      det.append(el('div', 'body', c.body || ''));
      (c.attachments || []).forEach(function (a) { det.append(el('div', 'note', 'Attachment: ' + a.name + (a.size ? ' (' + a.size + ')' : ''))); });
      body.append(det);
      body.append(el('div', 'note', 'Drafted by ' + (n.title || 'a task') + ' on ' + st.pc + '. You can undo for ' + (c.undo_s || 10) + ' seconds after it sends.'));
    } else if (n.kind === 'calendar.respond') {
      body.append(el('div', 'h22', 'Answer this invite?'));
      var ans = { accept: 'Accept', decline: 'Decline', tentative: 'Maybe' }[c.answer] || c.answer;
      det.append(rowsBox([['Invite', c.title], ['When', c.when], ['From', c.organizer], ['Calendar', c.calendar], ['Your answer', ans]]));
      if (c.clash) det.append(el('div', 'warn', /^Overlaps/.test(c.clash) ? c.clash : 'Clash: ' + c.clash));
      body.append(det);
      if (c.note) body.append(el('div', 'note', c.note));
    } else {
      body.append(el('div', 'h22', 'Change ' + (c.what_words || c.what || 'this setting') + '?'));
      det.append(rowsBox((c.rows || []).map(function (r) { return [r.label, (r.from ? r.from + ' → ' : '') + r.to]; })));
      if (c.why) det.append(el('div', null, c.why));
      body.append(det);
      if (c.note) body.append(el('div', 'note', c.note));
    }
    var L = labels(n.kind), ctl = el('div', 'col');
    checkControls(ctl, {
      label: L[0], purpose: 'approve',
      send: function (extra) { return api('POST', 'decide', Object.assign({ task: n.task, request: n.request, decision: 'approve' }, extra)); },
      done: function () { finishCard(n, true); }
    });
    var dec = el('button', 'btn full', L[1]);
    dec.onclick = function () {
      dec.disabled = true;
      api('POST', 'decide', { task: n.task, request: n.request, decision: 'decline' }).then(function (r) {
        if (r.ok) finishCard(n, false); else toast(r.d.error || 'That didn\'t work.');
      }).catch(function () { toast('Can\'t reach the computer right now.'); }).then(function () { dec.disabled = false; });
    };
    ctl.append(dec);
    body.append(ctl);
    body.append(el('div', 'tiny', 'Paying, deleting and permission changes can only be approved at the computer.'));
  }
  function finishCard(n, approved) {
    var w = resultWords(n.kind, approved, n);
    var canUndo = approved && n.kind === 'mail.send' && st.state && st.state.can && st.state.can.undo;
    st.result = { title: w[0], msg: w[1], task: n.task, request: n.request, undo: canUndo,
      undoUntil: Date.now() + 1000 * ((cardOf(n).undo_s) || 10) };
    render();
    refresh();
  }
  function loadHistory() {
    if (!st.key) return;
    api('GET', 'history').then(function (r) { if (r.ok) { st.history = r.d.items || []; renderHistory(); } }).catch(function () {});
  }
  function renderHistory() {
    var box = $('hGroups'); box.replaceChildren();
    var groups = groupHistory(st.history);
    if (!groups.length) box.append(el('div', 'small muted', st.hQuery ? 'No past task matches that.' : 'No tasks yet.'));
    var can = (st.state && st.state.can) || {};
    groups.forEach(function (g) {
      var wrap = el('div'); wrap.append(el('div', 'lab mb6', g.label));
      var list = el('div', 'list');
      g.items.forEach(function (it) {
        var item = el('div', 'item'), b = el('button', 'itembtn');
        var open = st.hOpen === it.id;
        b.setAttribute('aria-expanded', open ? 'true' : 'false');
        var m = el('span', 'm'); m.append(el('b', 'ell', it.title), el('span', null, (it.kind || 'One-off') + ' · ' + (it.result || '')));
        b.append(el('span', dotClass(it.result)), m, el('span', 'tm num', it.ts ? hhmm(it.ts) : ''));
        b.onclick = function () { st.hOpen = open ? '' : it.id; renderHistory(); };
        item.append(b);
        if (open) {
          var o = el('div', 'itemopen', it.answer || 'No answer was saved.');
          var acts = el('div', 'acts');
          if (can.reply) {
            var cb = el('button', 'btn primary sm', 'Continue');
            cb.onclick = function () { st.replyTo = { id: it.id, title: it.title }; render(); $('askInput').focus(); };
            acts.append(cb);
          }
          if (can.rerun) {
            var rb = el('button', 'btn sm', 'Run again');
            rb.onclick = function () {
              rb.disabled = true;
              api('POST', 'rerun', { task: it.id }).then(function (r) { toast(r.ok ? 'Started again on ' + st.pc + '.' : (r.d.error || 'That didn\'t work.')); });
            };
            acts.append(rb);
          }
          if (acts.childNodes.length) o.append(acts);
          item.append(o);
        }
        list.append(item);
      });
      wrap.append(list); box.append(wrap);
    });
  }
  function renderSafety() {
    var s = st.state, stats = s.stats || {};
    var sb = $('sStats'); sb.replaceChildren();
    [[stats.actions, 'actions today', ''], [stats.asked, 'asked you', ' amber'], [stats.blocked, 'blocked', ' danger']].forEach(function (x) {
      var t = el('div', 'stat'); t.append(el('div', 'n num' + x[2], x[0] || 0), el('div', 'l', x[1])); sb.append(t);
    });
    var bl = $('sBlocked'); bl.replaceChildren();
    if ((s.blocked || []).length) s.blocked.forEach(function (b) { bl.append(el('div', null, b.text + (b.time ? ' Blocked at ' + hhmm(b.time) + '.' : ''))); });
    else bl.append(el('div', null, 'Nothing was blocked today.'));
    bl.append(el('div', 'tiny', 'Full log and permissions are on the computer\'s Safety page.'));
    var d = s.device || {};
    $('sPhoneName').textContent = (d.name || 'This phone') + ' · ' + (s.mode === 'tunnel' ? 'secure tunnel' : 'same Wi-Fi');
    $('sCheck').textContent = d.passkey ? 'Approvals use your fingerprint or face (passkey).'
      : (s.totp ? 'Approvals use a 6-digit code from your authenticator app.' : 'To approve from the phone, set up an authenticator app in Settings, Phone on the computer.');
    $('passkeyBtn').hidden = !(s.secure && !d.passkey && canPasskey());
  }

  // ---------------------------------------------------------------- actions
  function pressStop() {
    if (st.offline) return;
    $('stopBtn').disabled = true;
    api('POST', 'stop', {}).then(function (r) {
      if (r.ok) { if (st.state) { st.state.frozen = true; st.state.frozen_summary = r.d.summary || st.state.frozen_summary; } if (st.tab === 'approve') st.tab = 'home'; }
      else toast(r.d.error || 'Stop didn\'t reach the computer. Try again.');
    }).catch(function () { toast('Stop didn\'t reach the computer. Try again.'); st.offline = true; })
      .then(function () { $('stopBtn').disabled = false; render(); refresh(); });
  }
  function openSheet(title, line, fill) {
    $('shTitle').textContent = title; $('shLine').textContent = line || '';
    $('shVia').textContent = (st.pc || 'Your computer') + (st.state && st.state.mode === 'tunnel' ? ' · secure tunnel' : ' · same Wi-Fi');
    var box = $('shCheck'); box.replaceChildren(); fill(box);
    $('sheet').hidden = false; $('sheetDim').hidden = false;
  }
  function closeSheet() { $('sheet').hidden = true; $('sheetDim').hidden = true; }
  function openResume() {
    openSheet('Resume all tasks?', 'Paused tasks start again on ' + st.pc + '.', function (box) {
      checkControls(box, {
        label: 'Resume', purpose: 'resume',
        send: function (extra) { return api('POST', 'resume', extra); },
        done: function (r) { closeSheet(); toast(r.d.summary || 'Resumed.'); refresh(); }
      });
    });
  }
  function addPasskey() {
    var d = (st.state && st.state.device) || {};
    if (d.fresh) {
      setupPasskey(null).then(function () { toast('Fingerprint or face is set up for approvals.'); refresh(); }).catch(function (e) { toast(pkError(e)); });
      return;
    }
    openSheet('Use fingerprint or face for approvals?', 'Confirm with your authenticator code once. After that, approvals use your fingerprint or face.', function (box) {
      checkControls(box, {
        label: 'Set it up', purpose: 'passkey',
        send: function (extra) {
          return setupPasskey(extra.code).then(function (r) { return r; }, function (e) { return { ok: false, d: { error: pkError(e) } }; });
        },
        done: function () { closeSheet(); toast('Fingerprint or face is set up for approvals.'); refresh(); }
      });
    });
  }
  function unpairSelf() {
    if (typeof confirm === 'function' && !confirm('Disconnect this phone from ' + st.pc + '? To use it again you pair it again on the computer.')) return;
    api('POST', 'unpair', {}).then(function () {
      forget();
      pairTypeInit('This phone is disconnected. Its key was deleted here and on the computer.');
    }).catch(function () { toast('Can\'t reach the computer right now.'); });
  }
  function sendAsk() {
    var inp = $('askInput'), text = inp.value.trim();
    if (!text) return;
    if (st.offline) {
      st.queue.push({ text: text.slice(0, 4000), t: Math.floor(Date.now() / 1000) }); saveQueue();
      inp.value = ''; toast('Saved. It goes out when ' + (st.pc || 'the computer') + ' is back.'); render(); return;
    }
    if (st.state && st.state.frozen) { toast('AI is stopped. Resume to send requests.'); return; }
    var req = st.replyTo ? api('POST', 'reply', { task: st.replyTo.id, text: text }) : api('POST', 'ask', { text: text });
    $('sendBtn').disabled = true;
    req.then(function (r) {
      if (r.ok) { inp.value = ''; st.replyTo = null; toast('Sent to ' + st.pc + '.'); refresh(); }
      else toast(r.d.error || 'That didn\'t work.');
    }).catch(function () {
      st.offline = true; st.queue.push({ text: text.slice(0, 4000), t: Math.floor(Date.now() / 1000) }); saveQueue();
      inp.value = ''; toast('Saved. It goes out when ' + (st.pc || 'the computer') + ' is back.'); render();
    }).then(function () { $('sendBtn').disabled = false; });
  }
  function flushQueue() {
    if (!st.queue.length || st.busy || !st.state || st.state.frozen) return;
    st.busy = true;
    var item = st.queue[0];
    api('POST', 'ask', { text: item.text }).then(function (r) {
      if (r.ok || r.status === 400) { st.queue.shift(); saveQueue(); if (r.ok) toast('Sent what you wrote while ' + st.pc + ' was away.'); }
    }).catch(function () {}).then(function () { st.busy = false; if (st.queue.length) flushQueue(); });
  }
  function toggleVoice() {
    if (st.rec) { st.rec.stop(); return; }
    navigator.mediaDevices.getUserMedia({ audio: true }).then(function (stream) {
      var chunks = [], rec = new MediaRecorder(stream);
      st.rec = rec;
      $('micBtn').className = 'roundbtn rec';
      rec.ondataavailable = function (e) { if (e.data && e.data.size) chunks.push(e.data); };
      rec.onstop = function () {
        stream.getTracks().forEach(function (t) { t.stop(); });
        st.rec = null; $('micBtn').className = 'roundbtn';
        var blob = new Blob(chunks, { type: rec.mimeType || 'audio/webm' });
        blob.arrayBuffer().then(function (buf) {
          var u = new Uint8Array(buf), s = '';
          for (var i = 0; i < u.length; i++) s += String.fromCharCode(u[i]);
          return api('POST', 'voice', { audio: btoa(s), mime: blob.type || 'audio/webm' });
        }).then(function (r) { toast(r.ok ? 'Heard: “' + r.d.text + '”' : (r.d.error || 'That didn\'t work.')); refresh(); });
      };
      rec.start();
      setTimeout(function () { if (st.rec === rec) rec.stop(); }, 60000);
    }).catch(function () { toast('The microphone isn\'t available. Use your keyboard\'s microphone instead.'); });
  }

  // ---------------------------------------------------------------- the passkey page for Telegram
  function verifyInit(token) {
    show('verify');
    var msg = function (t, bad) { var m = $('vMsg'); m.textContent = t; m.hidden = !t; m.className = 'msg' + (bad ? ' bad' : ''); };
    $('vVia').textContent = 'Secure tunnel · ' + (typeof location !== 'undefined' ? location.host : '');
    if (!token) { $('vTitle').textContent = 'This check has ended'; msg('Ask again in Telegram.'); return; }
    var load = function () {
      return api('POST', 'verify/info', { token: token }).then(function (r) {
        if (!r.ok) { $('vTitle').textContent = 'This check has ended'; msg(r.d.error || 'Ask again in Telegram.', true); $('vGo').hidden = true; return null; }
        applyTheme(r.d.theme); setPc(r.d.computer);
        $('vTitle').textContent = r.d.title; $('vLine').textContent = r.d.line || '';
        var rows = $('vRows'); rows.replaceChildren();
        (r.d.rows || []).forEach(function (x) { var d = el('div'); d.append(el('span', null, x[0]), el('b', 'ell', x[1])); rows.append(d); });
        rows.hidden = !(r.d.rows || []).length;
        var b = $('vGo'); b.replaceChildren(); b.append(fingerIcon(), doc.createTextNode(r.d.button)); b.hidden = false;
        return r.d.options;
      });
    };
    load().then(function (opts) {
      if (!opts) return;
      var current = opts;
      $('vGo').onclick = function () {
        $('vGo').disabled = true; msg('');
        pkGet(current).then(function (a) { return api('POST', 'verify/finish', { token: token, assertion: a }); }).then(function (f) {
          if (f.ok) { msg(f.d.message || 'Done. You can go back to Telegram.'); $('vGo').hidden = true; return; }
          msg(f.d.error || 'That didn\'t work.', true);
          return load().then(function (o) { if (o) current = o; });
        }).catch(function (e) {
          msg(pkError(e), true);
          return load().then(function (o) { if (o) current = o; });
        }).then(function () { $('vGo').disabled = false; });
      };
    }).catch(function () { msg('Can\'t reach the computer. The secure tunnel may be off.', true); });
  }

  // ---------------------------------------------------------------- start
  function init() {
    loadLocal();
    applyTheme(st.theme); setPc(st.pc);
    if (typeof window !== 'undefined') {
      window.addEventListener('beforeinstallprompt', function (e) { e.preventDefault(); st.install = e; });
      if (navigator.serviceWorker && window.isSecureContext) navigator.serviceWorker.register('/sw.js').catch(function () {});
    }
    var path = location.pathname, hash = (location.hash || '').slice(1);
    if (hash && history.replaceState) history.replaceState(null, '', path);   // keep one-time tokens out of history
    if (path === '/verify') return verifyInit(hash);
    if (path === '/p' && hash) return pairCompare(hash);
    if (st.key) return appInit();
    return pairTypeInit();
  }

  var api_ = { st: st, init: init, headline: headline, subline: subline, labels: labels, resultWords: resultWords,
    groupHistory: groupHistory, dotClass: dotClass, fmtCode: fmtCode, digits: digits, toB64u: toB64u, fromB64u: fromB64u,
    hhmm: hhmm, render: render, refresh: refresh, go: go, sendAsk: sendAsk, pressStop: pressStop };
  if (doc && doc.getElementById && doc.getElementById('app') && !(typeof window !== 'undefined' && window.AIOS_NO_INIT)) init();
  return api_;
})();
if (typeof module !== 'undefined' && module.exports) module.exports = AIOS;
