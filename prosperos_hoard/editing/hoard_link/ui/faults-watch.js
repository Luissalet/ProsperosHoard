// faults-watch.js — what an engineer would ask for when something goes wrong, remembered in this page while it is open
// (docs/commons/faults.md). A classic script at the start of <head>: it has to be there before the app's own code fails.
// hoard_link/ui/faults-watch.js is canonical; js/hoard-commons/faults-watch.js is its copy (scripts/sync_vendored.py).
//
//   F8        «this is wrong»: loads faults.js and points at what is wrong
//   by itself the last steps, console errors and failed requests stay in memory. An error of the page or of the server is
//             told to the app, which joins it with the others of the same cause in the Hub. Nothing leaves this computer.
(() => {
  if (window.__hoardWatch) return;
  const here = document.currentScript && document.currentScript.src ? new URL('.', document.currentScript.src).pathname : '/api/family/';
  const ROUTE = here + 'faults/';
  const OURS = 'hoard-gestures,hoard-faults,.hoard-copilot-layer';
  const TYPING = 'input:not([type=checkbox]):not([type=radio]):not([type=button]):not([type=submit]):not([type=range]),textarea,[contenteditable=""],[contenteditable=true],[role=textbox]';
  const cut = (value, n) => { const s = String(value ?? ''); return s.length > n ? s.slice(0, n) + '…' : s; };
  const squash = (value, n = 80) => cut(String(value || '').replace(/\s+/g, ' ').trim(), n);
  const now = () => Math.round(performance.now());
  const keep = (list, row, max) => { list.push(row); if (list.length > max) list.splice(0, list.length - max); return row; };
  const realFetch = window.fetch;
  const W = window.__hoardWatch = { version: '1', route: ROUTE, began: Date.now(), start: location.href, steps: [], console: [], requests: [], errors: [], asked: new Map(), replies: new Map(), sent: 0, watching: [], stored: null, fetch: realFetch };
  // While faults.js points, it answers before the page does; the rest of the time this is one empty call.
  for (const type of ['keydown', 'keyup', 'keypress', 'pointerdown', 'pointerup', 'pointermove', 'mousedown', 'mouseup', 'mousemove', 'click', 'dblclick', 'auxclick', 'contextmenu']) window.addEventListener(type, (e) => { if (W.gate) W.gate(e); }, true);
  try { const all = JSON.stringify({ local: { ...localStorage }, session: { ...sessionStorage } }); if (all.length < 300000) W.stored = all; } catch { /* storage is off */ }

  // ---------------------------------------------------------------------------------------------- which element is it
  const steady = (id) => id && !/\d{3,}|[:«»]|^radix|_r_|react-aria/.test(id);
  const selector = (el) => {
    const base = el.getRootNode(); const parts = [];
    for (let n = el; n && n.nodeType === 1; n = n.parentElement) {
      const mark = steady(n.id) ? '#' + CSS.escape(n.id) : n.getAttribute('data-testid') ? `[data-testid="${CSS.escape(n.getAttribute('data-testid'))}"]` : n.getAttribute('data-hoard-thing') ? `[data-hoard-thing="${CSS.escape(n.getAttribute('data-hoard-thing'))}"]` : '';
      if (mark && base.querySelectorAll(mark).length === 1) { parts.unshift(mark); break; }
      const same = n.parentElement ? [...n.parentElement.children].filter((c) => c.localName === n.localName) : [];
      parts.unshift(CSS.escape(n.localName) + (same.length > 1 ? `:nth-of-type(${same.indexOf(n) + 1})` : ''));
      if (n === document.body) break;
    }
    return (base instanceof ShadowRoot ? selector(base.host) + ' >>> ' : '') + parts.join('>');
  };
  const nameOf = (el) => squash(el.getAttribute('aria-label') || (el.labels && el.labels[0] && el.labels[0].textContent) || (el.matches('input,textarea,select') ? el.getAttribute('placeholder') || el.name : el.textContent) || el.title || el.getAttribute('alt') || '', 60);
  const roleOf = (el) => el.getAttribute('role') || ({ a: 'link', button: 'button', summary: 'button', select: 'list', textarea: 'field', input: /checkbox|radio/.test(el.type) ? el.type : 'field', img: 'image' })[el.localName] || el.localName;
  const ref = (el) => ({ sel: selector(el), name: nameOf(el), role: roleOf(el) });
  Object.assign(W, { selector, nameOf, roleOf });

  // ---------------------------------------------------------------------------------------------- the steps
  const real = (e) => { const el = e.composedPath()[0]; return e.isTrusted && el instanceof Element && !el.closest(OURS) && !(el.getRootNode() instanceof ShadowRoot && el.getRootNode().host.closest(OURS)) ? el : null; };
  const step = (what, el, more) => keep(W.steps, { t: now(), do: what, ...(el ? { on: ref(el) } : {}), ...more }, 60);
  const listen = (type, fn) => window.addEventListener(type, (e) => { try { const el = real(e); if (el && !W.paused) fn(e, el); } catch { /* remembering never breaks a page */ } }, { capture: true, passive: true });
  const PRESS = 'button,a,summary,label,select,input,textarea,[role],[tabindex],[onclick],[data-hoard-thing],tr,li';
  listen('click', (e, el) => {
    if (e.detail === 0 && el.matches('input[type=submit],button')) return;           // Enter in a field: the key is already a step
    const on = el.closest(PRESS) || el; const box = on.getBoundingClientRect();
    const row = step(e.detail === 2 ? 'double' : 'click', on, { at: [(e.clientX - box.left) / (box.width || 1), (e.clientY - box.top) / (box.height || 1)].map((v) => Math.round(v * 100) / 100) });
    if (W.effects) W.effects.disconnect();
    let changes = 0; const asked = W.sent; const url = location.href; const field = on.matches('input,select,textarea,label');
    const eye = W.effects = new MutationObserver((rows) => { for (const r of rows) { const n = r.target.nodeType === 1 ? r.target : r.target.parentElement; if (n && !n.closest(OURS)) changes += 1; } });
    eye.observe(document, { subtree: true, childList: true, attributes: true, characterData: true });
    setTimeout(() => { eye.disconnect(); row.effect = { changes, requests: W.sent - asked, moved: location.href !== url, ...(field ? { field } : {}) }; if (!W.paused) fine(row); }, 1200);
  });
  listen('contextmenu', (e, el) => step('menu', el.closest(PRESS) || el));
  listen('input', (e, el) => {
    if (el.matches('select,input[type=checkbox],input[type=radio]')) return;
    const value = el.type === 'password' ? '' : cut(el.isContentEditable ? el.textContent : el.value, 400); const last = W.steps[W.steps.length - 1];
    if (last && last.do === 'type' && last.on.sel === selector(el)) { last.value = value; last.t = now(); } else step('type', el, { value });
  });
  listen('change', (e, el) => { if (el.matches('select,input[type=checkbox],input[type=radio]')) step('choose', el, { value: el.localName === 'select' ? el.value : el.checked }); else if (el.type === 'file') step('file', el, { value: [...el.files].map((f) => f.name).join(', ') }); });
  listen('keydown', (e, el) => {
    if (e.key === 'F8' || e.repeat || /^(Control|Shift|Alt|Meta|AltGraph|Dead)$/.test(e.key)) return;
    if (el.closest(TYPING) && !e.ctrlKey && !e.metaKey && !/^(Enter|Escape|F\d+)$/.test(e.key)) return;
    step('key', el === document.body ? null : el, { key: [e.ctrlKey && 'Control', e.metaKey && 'Meta', e.altKey && 'Alt', e.shiftKey && e.key.length > 1 && 'Shift', e.key === ' ' ? 'Space' : e.key].filter(Boolean).join('+') });
  });
  listen('dragstart', (e, el) => { W.dragged = ref(el); });
  listen('drop', (e, el) => { if (W.dragged) { step('drop', el, { from: W.dragged }); W.dragged = null; } });
  let at = location.href;
  const went = () => { if (location.href !== at) { at = location.href; keep(W.steps, { t: now(), do: 'go', url: at }, 60); } };
  for (const name of ['pushState', 'replaceState']) { const old = history[name]; history[name] = function (...args) { const out = old.apply(this, args); went(); return out; }; }
  addEventListener('popstate', went); addEventListener('hashchange', went);

  // ---------------------------------------------------------------------------------------------- the console
  const words = (v) => { if (v instanceof Error) return v.stack || `${v.name}: ${v.message}`; if (typeof v !== 'object' || v === null) return String(v); try { return JSON.stringify(v); } catch { return Object.prototype.toString.call(v); } };
  for (const level of ['error', 'warn']) {
    const old = console[level];
    console[level] = function (...args) {
      old.apply(this, args);
      try {
        if (W.paused) return;
        const first = typeof args[0] === 'string' && /%[sdo]/.test(args[0]) ? [args[0].replace(/%[sdo]/g, () => words(args.splice(1, 1)[0])), ...args.slice(1)] : args;
        keep(W.console, { t: now(), level, text: cut(first.map(words).join(' '), 1500) }, 30);
        const error = args.find((a) => a instanceof Error);
        if (level === 'error' && error) told('page', error.name, error.message, error.stack);
      } catch { /* the page's own console goes first */ }
    };
  }

  // ---------------------------------------------------------------------------------------------- requests
  const local = (url) => { try { const u = new URL(url, location.href); return u.origin === location.origin ? u.pathname + u.search : u.href.split('?')[0]; } catch { return String(url); } };
  const AWAY = /unavailable|not_running|not_built|app_away|offline|no_model|not_configured|hub_|faustus_/i;
  // An app has routes of its own beside those of the common code.
  const COMMON = /^(faults|gestures|related|known|uri-links|offline|proposals|open|things|embeds?|agenda|theme|player|place|motion|fast|world|modelq?|milestones|material|hub|fonts|voice|caller|undo|spans|comeback)\b|\.(js|css|woff2?)$/;
  const mine = (path) => !path.startsWith('/api/copilot/') && !(path.startsWith(here) && COMMON.test(path.slice(here.length)));
  function answered(row, status, header, read) {
    row.status = status; row.ms = now() - row.t; row.type = (header('content-type') || '').split(';')[0];
    if (status < 400) { if (row.method === 'GET' && /json/.test(row.type) && row.path.startsWith('/')) { W.asked.delete(row.path); W.asked.set(row.path, now()); if (W.asked.size > 120) W.asked.delete(W.asked.keys().next().value); } else if (row.method === 'POST' && /json/.test(row.type) && row.path.startsWith('/') && mine(row.path)) Promise.resolve(read()).then((text) => { if (text && text.length < 200000) replied(`POST ${row.path} ${row.sent || ''}`, text); }, () => {}); passed(row); return; }
    if (!mine(row.path)) return;
    keep(W.requests, row, 20);
    Promise.resolve(/json|text/.test(row.type) ? read() : '').catch(() => '').then((text) => {
      row.answer = cut(text, 1500);
      if (status >= 500 && !(status !== 500 && AWAY.test(row.answer))) told('request', `HTTP ${status}`, saying(row.answer), '', { method: row.method, path: row.path, status });
    });
  }
  // Many screens read with a POST, which cannot be asked again to see: what it answered stays, the last forty.
  function replied(key, text) { W.replies.delete(key); W.replies.set(key, text); let size = 0; for (const v of W.replies.values()) size += v.length; while (W.replies.size > 40 || size > 3000000) { const first = W.replies.keys().next().value; size -= W.replies.get(first).length; W.replies.delete(first); } }
  const saying = (text) => { try { const d = JSON.parse(text); return cut(d.error?.message || d.error || d.detail || d.message || text, 300); } catch { return cut(text, 300); } };
  const lost = (row, message) => { row.ms = now() - row.t; row.status = 0; row.error = cut(message, 200); if (mine(row.path)) keep(W.requests, row, 20); };
  const body = (value) => (typeof value === 'string' ? cut(value, 4000) : value instanceof FormData ? cut(JSON.stringify([...value].map(([k, v]) => [k, typeof v === 'string' ? v : `(${v.name || 'file'}, ${v.size})`])), 2000) : undefined);
  if (realFetch) window.fetch = function (input, init) {
    let row = null;
    try { const asked = typeof input === 'object' && input !== null && 'url' in input; row = { t: now(), method: String(init?.method || (asked && input.method) || 'GET').toUpperCase(), path: local(asked ? input.url : input), sent: body(init?.body) }; if (mine(row.path)) W.sent += 1; } catch { row = null; }
    const answer = realFetch.apply(this, arguments);
    if (row) answer.then((r) => answered(row, r.status, (h) => r.headers.get(h), () => r.clone().text()), (e) => { if (e?.name !== 'AbortError') lost(row, e?.message || e); }).catch(() => {});
    return answer;
  };
  const X = window.XMLHttpRequest && XMLHttpRequest.prototype;
  if (X) {
    const { open, send } = X;
    X.open = function (method, url, ...rest) { this.__hoard = { method: String(method).toUpperCase(), path: local(url) }; return open.call(this, method, url, ...rest); };
    X.send = function (data) {
      const row = this.__hoard && { t: now(), ...this.__hoard, sent: body(data) };
      if (row) { if (mine(row.path)) W.sent += 1; this.addEventListener('loadend', () => { try { if (this.status) answered(row, this.status, (h) => this.getResponseHeader(h), () => (this.responseType === '' || this.responseType === 'text' ? this.responseText : '')); else if (!this.__stopped) lost(row, 'network'); } catch { /* never the app's problem */ } }); this.addEventListener('abort', () => { this.__stopped = true; }); }
      return send.call(this, data);
    };
  }

  // ---------------------------------------------------------------------------------------------- what goes wrong by itself
  const NOISE = /ResizeObserver loop|^Script error\.?$|AbortError|The play\(\) request|NotAllowedError|user aborted|Load failed$|Failed to fetch$|NetworkError when|dynamically imported module/i;
  const queue = new Map(); let timer = 0;
  const screen = () => location.pathname + (/^#[\w/!-]+/.exec(location.hash)?.[0] || '');
  const recent = (ms) => { const last = [...W.steps].reverse().find((s) => s.do !== 'go'); return last && now() - last.t < ms ? { do: last.do, name: last.on?.name || last.key || '', role: last.on?.role || '' } : null; };
  function told(kind, name, message, stack, request) {
    const line = `${name}: ${message}`;
    if (W.paused || NOISE.test(line) || /(chrome|moz|safari-web)-extension:/.test(stack || '')) return;
    const row = { t: now(), kind, name: cut(name, 80), message: cut(message, 500), stack: cut(stack, 3500), screen: screen(), step: recent(6000), ...(request ? { request } : {}) };
    // An error the page throws because the server failed a moment ago is the same cause, seen from the other side.
    const cause = kind === 'page' && [...W.requests].reverse().find((r) => r.status >= 500 && now() - (r.t + r.ms) < 2500 && (line.includes(String(r.status)) || (r.answer && line.includes(saying(r.answer).slice(0, 60)))));
    if (cause) row.after = { method: cause.method, path: cause.path, status: cause.status };
    keep(W.errors, row, 20);
    const key = kind + line + (request ? request.path : ''); const same = queue.get(key);
    if (same) same.times += 1; else if (queue.size < 25) queue.set(key, { ...row, at: Date.now() / 1000, times: 1 });
    clearTimeout(timer); timer = setTimeout(flush, 1500);
  }
  const passes = new Set();
  function flush(last) {
    clearTimeout(timer); if (!queue.size && !passes.size) return;
    const text = JSON.stringify({ events: [...queue.values()], passed: [...passes] }); queue.clear(); passes.clear();
    if (last === true && navigator.sendBeacon) { navigator.sendBeacon(ROUTE + 'seen', new Blob([text], { type: 'application/json' })); return; }
    realFetch?.call(window, ROUTE + 'seen', { method: 'POST', body: text, headers: { 'Content-Type': 'application/json', 'X-Hoard-Request': '1' }, credentials: 'same-origin', keepalive: text.length < 60000 }).catch(() => {});
  }
  addEventListener('error', (e) => {
    try {
      const el = e.target;
      if (el instanceof Element) { const url = el.currentSrc || el.src || el.href; if (url && !el.closest(OURS) && /^(img|script|link|audio|video|source)$/.test(el.localName) && !/^(data|blob):/.test(url)) { const path = local(url); keep(W.requests, { t: now(), ms: 0, method: 'GET', path, status: 0, error: el.localName }, 20); if (path.startsWith('/') && el.localName !== 'source') told('asset', el.localName, path, '', { method: 'GET', path, status: 0 }); } return; }
      told('page', e.error?.name || 'Error', e.error?.message || e.message, e.error?.stack || `${e.filename}:${e.lineno}:${e.colno}`);
    } catch { /* no error about errors */ }
  }, true);
  addEventListener('unhandledrejection', (e) => { try { const r = e.reason; told('page', r?.name || 'Error', r?.message || words(r), r?.stack || ''); } catch { /* same */ } });
  addEventListener('pagehide', () => flush(true));

  // ---------------------------------------------------------------------------------------------- what stopped going wrong
  // The Hub says which causes of this app are open; doing the same without the error, a few times, closes them.
  const plainRoute = (path) => path.split('?')[0].replace(/\/(?!v\d\/)(?=[^/]*\d)[^/]+|\/[^/]{24,}/g, '/…');
  W.plainRoute = plainRoute;
  const did = (key) => { if (passes.size < 40) passes.add(key); clearTimeout(timer); timer = setTimeout(flush, 4000); };
  function passed(row) { for (const c of W.watching) if (c.route && c.route === `${row.method} ${plainRoute(row.path)}`) did(c.key); }
  function fine(row) { for (const c of W.watching) if (!c.route && c.step && c.step === row.on.name && plainRoute(c.screen || '') === plainRoute(screen()) && !W.errors.some((e) => e.t >= row.t)) did(c.key); }
  const calm = () => { for (const c of W.watching) if (!c.route && !c.step && plainRoute(c.screen || '') === plainRoute(screen()) && !W.errors.length) did(c.key); };

  // ---------------------------------------------------------------------------------------------- F8, and the way back
  const point = (options) => import(here + 'faults.js').then((m) => m.start(options)).catch((e) => console.warn(e));
  W.point = point;
  window.addEventListener('keydown', (e) => {
    if (e.key !== 'F8' || e.ctrlKey || e.metaKey || e.altKey || e.shiftKey || window.hoardGestures?.off === true || (Array.isArray(window.hoardGestures?.off) && window.hoardGestures.off.includes('faults'))) return;
    e.preventDefault(); e.stopImmediatePropagation(); if (!e.repeat) point();
  }, true);
  // Two fingers held on a phone, anywhere: the same gesture.
  let hold = 0;
  window.addEventListener('touchstart', (e) => { clearTimeout(hold); if (e.touches.length !== 2) return; const [a, b] = e.touches; const spot = [(a.clientX + b.clientX) / 2, (a.clientY + b.clientY) / 2]; hold = setTimeout(() => { navigator.vibrate?.(8); point({ at: spot }); }, 650); }, { capture: true, passive: true });
  for (const type of ['touchmove', 'touchend', 'touchcancel']) window.addEventListener(type, (e) => { if (type !== 'touchmove' || e.touches.length !== 2) clearTimeout(hold); }, { capture: true, passive: true });

  const ask = () => realFetch?.call(window, ROUTE + 'here?screen=' + encodeURIComponent(screen()), { credentials: 'same-origin', headers: { 'X-Hoard-Request': '1' } }).then((r) => (r.ok ? r.json() : null)).then((d) => {
    if (!d) return; W.watching = d.watching || [];
    if ((d.fixed || []).length) import(here + 'faults.js').then((m) => m.fixed(d.fixed)).catch(() => {});
    if (W.watching.length) setTimeout(calm, 12000);
  }).catch(() => {});
  addEventListener('load', () => setTimeout(ask, 1200), { once: true });
})();
