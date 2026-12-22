"""The Faustus copilot launcher every Hoard page can load: ``/api/copilot/launcher.js`` (see ``copilot.install_copilot``).

Plain browser JavaScript, no framework and no build: a floating «Faustus» button and a side panel with the shared
``<faustus-chat>`` element that Faustus serves (``/api/copilot/panel.js``). Every request of the panel goes through the
app's own relay (``/api/copilot/proxy``), so tokens never reach the page.

What the panel learns about the page (``contextProvider``): the app (``origin``), the view (path, title, first heading,
language), the text selected, and the objects open in the view, guessed from the route: pairs ``/<kind>/<id>`` where the
id looks like an id (digits, a ULID, a UUID); ``new`` is never an object. An app adds or overrides any of it by defining
``window.hoardCopilot = { context: async () => ({ project, active_objects, ... }), onTurnEnd() {...} }``; returning
``active_objects: []`` drops the guesses from the URL. Two more optional hooks: ``onTurn(fields)`` sees the message and
context of each turn right before it is sent (JSON or multipart; a failing hook never stops the turn) and
``onDestination(value)`` hears which Faustus answers (``pc``, ``spark:3``...) whenever the relay reports a change through
``X-Hoard-Copilot-Destination``; the same value travels in the ``hoard:copilot-destination`` window event.

Where the button sits: bottom right by default; an app whose own controls live there moves it with the CSS variables
``--hoard-copilot-bottom`` / ``--hoard-copilot-right`` (or ``--hoard-copilot-left`` with
``<html data-hoard-copilot-position="left">``). The panel opens under the app's own top bar (a fixed or sticky bar, or a
``header``/``nav``/``role=banner`` starting in the first 64 px); ``--hoard-copilot-top`` on ``:root`` overrides it.
Escape closes the panel, except inside an app dialog.

Apps with strict defences work without exceptions of their own: the styles are a constructed stylesheet (allowed by
``style-src 'self'``), the requests to ``/api/copilot/info`` and ``/proxy`` carry ``X-Hoard-Request: 1`` and the page
cookies, and the launcher script itself needs no session (``COPILOT_PUBLIC_PATHS`` in ``copilot.py`` lists what a
session guard should let through).

Keys typed in the panel stay in the panel (the app's shortcuts never see them). The conversation is kept per data space
(localStorage, best effort; the route of each turn travels in the context) and, when the app's context names a project
(``project.external_project_id`` / ``id``), per project: switching project in the app shows that project's conversation
(or a fresh one) instead of mixing two projects in one thread. The launcher checks on every navigation, when the panel
opens, when the page dispatches ``hoard:copilot-context-changed`` and, last, right before each turn. When a turn ends
the page gets ``hoard:copilot-turn-end`` and ``onTurnEnd``.

Opt-in extension points for pages that need more (a page that defines none of them gets exactly the panel above):
``mount: {container, placement}`` puts the panel inside an element of the page (with the ``hoard:copilot-open`` /
``hoard:copilot-release`` / ``hoard:copilot-visibility`` events), ``slots`` adds empty areas inside the panel for the
page to fill, ``onState(state, api)`` follows the panel's life (searching, mounting, ready, unavailable, destination,
session, panel, visibility, busy; the destination /info names is always announced), ``renderUnavailable(box, state,
api)`` fills the «not available» notice its own way, ``onTurnStart`` / ``onEvent`` / ``onError`` hear every event of
the chat, and ``fetch(request, next, api)`` wraps each request of the panel. ``api`` hands the page the panel element,
the session, the run in flight and ``stop`` / ``rename`` / ``endStream`` / ``errorStream`` / ``recheck`` (read /info
again) / ``retry``. A panel mounted inline carries ``tabindex="-1"``. Every hook is isolated: what it throws
stays with the page, and the launcher never waits on one for more than ``HOOK_MS`` (docs/FAMILY.md, "Page extension
points").

``hoard:copilot-ask`` ``{text, things}`` (what «Ask Faustus» of the shared gestures sends, ``docs/commons/gestures.md``) opens
the panel with those things first among the active objects; the text, when there is one, is sent.
"""

import json

FAUSTUS_BRAND = "#e06c75"
FAUSTUS_MARK_SVG = ('<svg viewBox="0 0 32 32" width="20" height="20" aria-hidden="true">'
    '<path fill="currentColor" d="M16 0.738L4.674 25.559L13.004 28.992L13.004 24.798L9.229 24.798L9.229 19.644L16 12.094L22.772 19.644L22.772 24.798L17.678 24.798L13.4 31.264L27.326 25.559Z"/>'
    '<g fill="currentColor" opacity="0.62">'
    '<path d="M5.993 5.022L0.839 13.292L6.233 18.985L9.049 13.172L4.555 11.434Z"/>'
    '<path d="M26.008 5.022L31.161 13.292L25.768 18.985L22.952 13.172L27.446 11.434Z"/>'
    '</g></svg>')

LAUNCHER_JS = r"""
(() => {
  if (window.__hoardCopilotLauncher) return;
  window.__hoardCopilotLauncher = true;
  const ID_RE = /^(?:\d+|[0-9A-HJKMNP-TV-Z]{26}|[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}|[A-Za-z]+_[0-9A-Za-z]{8,}|[0-9a-f]{12,})$/;
  const SKIP = new Set(['new', 'edit', 'create', 'add', 'api', 'static', 'assets']);
  const store = {
    get(key) { try { return localStorage.getItem(key); } catch { return null; } },
    set(key, value) { try { value ? localStorage.setItem(key, value) : localStorage.removeItem(key); } catch { /* private mode */ } },
  };
  const lang = () => (document.documentElement.lang || navigator.language || 'en').slice(0, 2).toLowerCase();
  const routeOf = () => (location.hash && location.hash.length > 1 ? location.hash.slice(1) : location.pathname) || '/';

  function guessObjects(route) {
    const parts = route.split('?')[0].split('/').filter(Boolean).map(decodeURIComponent);
    const found = [];
    for (let i = 0; i < parts.length; i += 1) {
      const id = parts[i + 1];
      if (!id || SKIP.has(id.toLowerCase()) || !ID_RE.test(id)) continue;
      const kind = parts[i].replace(/s$/, '');
      if (!/^[A-Za-z][\w-]*$/.test(kind) || SKIP.has(kind)) continue;
      found.push({ kind, object_id: id });
      i += 1;
    }
    return found;
  }

  const TURN_WAIT_S = 600;
  // Apps that refuse state-changing requests without their anti-CSRF header (``X-Hoard-Request: 1``) accept the
  // relay like any other call of their own page; apps that do not check it ignore the header.
  const APP_HEADERS = { 'X-Hoard-Request': '1' };

  // Opt-in page extension points (``mount``, ``slots``, ``onState``, ``onTurnStart``, ``onEvent``, ``onError``,
  // ``fetch`` on ``window.hoardCopilot``): a page that defines none of them gets the panel exactly as before.
  const HOOK_MS = 2000;
  const OPT_IN = ['mount', 'slots', 'onState', 'onTurnStart', 'onEvent', 'onError', 'fetch'];
  const hostOf = () => window.hoardCopilot || null;
  const optedIn = () => { const host = hostOf(); return Boolean(host && OPT_IN.some((name) => host[name] != null)); };
  // Notification hooks are never awaited: what they throw or reject stays with the page, and one that hangs holds nothing.
  function callHook(name, ...args) {
    const host = hostOf();
    const hook = host && host[name];
    if (typeof hook !== 'function') return;
    try { Promise.resolve(hook.apply(host, args)).catch(() => { /* the page's own business */ }); }
    catch { /* the page's own business */ }
  }

  // What ``onState(state, api)`` sees: a snapshot plus ``change`` (``status``, ``destination``, ``mounting``, ``session``,
  // ``panel``, ``visibility`` or ``busy``). ``status`` is ``idle``, ``searching`` (until the panel is ready), ``ready`` or
  // ``unavailable``. ``stage`` is finer: ``idle``, ``searching`` (reading /info), ``mounting`` (/info read, the title
  // written and the first destination announced; the panel is loading), ``ready`` or ``unavailable``; its ``mounting``
  // step arrives as its own change (``status`` stays ``searching`` there, as before the stage existed).
  const state = { status: 'idle', stage: 'idle', destination: null, error: null, session: null, busy: false, visible: false,
    inline: false };
  function setState(change, patch) {
    Object.assign(state, patch);
    callHook('onState', { ...state, change }, api);
  }
  function noteDestination(value) {
    if (value && value !== state.destination) setState('destination', { destination: value });
  }

  // The turn in flight (from the send or a resume to the end of the turn): its run id comes from ``X-Odysseus-Run-Id``.
  let run = null;
  const STOP_RE = /^\/api\/chat\/stop\/[^/]+$/;
  const RESUME_RE = /^\/api\/chat\/resume\/[^/]+$/;
  const errorFrame = (message) => '\n\ndata: ' + JSON.stringify({ type: 'error', error: String(message || '') }) + '\n\ndata: [DONE]\n\n';
  const errorStream = (message) => new Response(errorFrame(message), { headers: { 'Content-Type': 'text/event-stream' } });

  // With the opt-in hooks the answer of a turn is read through a pass-through stream, so ``api.endStream`` can end the
  // turn on screen (an error frame, then the end) without waiting for Faustus.
  function observeRun(response, current) {
    const transport = new TransformStream({
      start(controller) {
        current.end = (message) => {
          try { controller.enqueue(new TextEncoder().encode(errorFrame(message))); controller.terminate(); }
          catch { /* the stream already ended */ }
        };
      },
    });
    const observed = new Response(response.body.pipeThrough(transport), response);
    if (current.ended != null) current.end(current.ended);
    return observed;
  }

  // The text and context of a turn about to be sent, from a JSON body or the fields of a multipart one (attachments).
  async function turnFields(envelope, bytes) {
    if (envelope.body && typeof envelope.body === 'object') return envelope.body;
    if (!String(envelope.content_type || '').startsWith('multipart/form-data')) return null;
    const data = await new Response(bytes, { headers: { 'Content-Type': envelope.content_type } }).formData();
    const fields = {};
    for (const name of ['message', 'user_message', 'user_input', 'prompt', 'text', 'input', 'session']) {
      if (typeof data.get(name) === 'string') fields[name] = data.get(name);
    }
    for (const name of ['context', 'hoard_context']) {
      if (typeof data.get(name) !== 'string') continue;
      try { fields[name] = JSON.parse(data.get(name)); } catch { /* the chat still sends its own payload */ }
    }
    return fields;
  }

  // ``window.hoardCopilot.onTurn(fields)`` sees each turn right before it is sent; a failing hook never stops it, and
  // the turn waits for it at most TURN_HOOK_MS (a hook that hangs must not keep the message from being sent).
  const TURN_HOOK_MS = 2000;
  async function announceTurn(envelope, bytes) {
    const host = window.hoardCopilot;
    if (!host || typeof host.onTurn !== 'function') return;
    let timer = null;
    try {
      const fields = await turnFields(envelope, bytes);
      if (!fields) return;
      const hook = Promise.resolve().then(() => host.onTurn(fields));
      hook.catch(() => { /* reported nowhere: the hook is the app's own business */ });
      const deadline = new Promise((resolve) => { timer = setTimeout(resolve, TURN_HOOK_MS); });
      await Promise.race([hook, deadline]);
    } catch { /* the app's hook must never prevent the native chat from sending */ }
    finally { if (timer !== null) clearTimeout(timer); }
  }

  // Which Faustus answered (``X-Hoard-Copilot-Destination`` from relays that report it): ``hoard:copilot-destination``
  // and ``window.hoardCopilot.onDestination(value)``, once per change.
  function showDestination(value) {
    if (!value || !info || info.destination === value) return;
    info.destination = value;
    window.dispatchEvent(new CustomEvent('hoard:copilot-destination', { detail: { destination: value } }));
    try { window.hoardCopilot && typeof window.hoardCopilot.onDestination === 'function' && window.hoardCopilot.onDestination(value); }
    catch { /* display only */ }
  }

  function relayFetch(input, init = {}) {
    const request = new Request(input, init);
    return (async () => {
      const url = new URL(request.url);
      const envelope = { path: url.pathname + url.search, method: request.method, headers: {} };
      let bytes = null;
      for (const name of ['X-Faustus-Client-Version', 'X-Odysseus-Run-Id']) {
        const value = request.headers.get(name);
        if (value) envelope.headers[name] = value;
      }
      if (request.method !== 'GET' && request.method !== 'HEAD') {
        bytes = new Uint8Array(await request.arrayBuffer());
        const type = request.headers.get('Content-Type') || '';
        if (type.startsWith('application/json')) {
          envelope.body = JSON.parse(new TextDecoder().decode(bytes) || 'null');
          // Someone typing in an app waits for the answer: a turn queued behind another agent on the shared model
          // lane keeps its place (the panel shows the queue) instead of failing at the endpoint's short default.
          if (url.pathname === '/api/chat_stream' && envelope.body && typeof envelope.body === 'object'
              && envelope.body.initial_response_timeout_s == null) envelope.body.initial_response_timeout_s = TURN_WAIT_S;
        }
        else {
          let binary = '';
          for (let i = 0; i < bytes.length; i += 0x8000) binary += String.fromCharCode.apply(null, bytes.subarray(i, i + 0x8000));
          envelope.content_type = type;
          envelope.raw_body = btoa(binary);
        }
      }
      if (request.method === 'POST' && url.pathname === '/api/chat_stream') await announceTurn(envelope, bytes);
      const response = await fetch('/api/copilot/proxy', { method: 'POST', headers: { 'Content-Type': 'application/json', ...APP_HEADERS },
        body: JSON.stringify(envelope), signal: request.signal, credentials: 'same-origin' });
      showDestination(response.headers.get('X-Hoard-Copilot-Destination'));
      noteDestination(response.headers.get('X-Hoard-Copilot-Destination'));
      return response;
    })();
  }

  const css = `
    .hoard-copilot-layer{position:fixed;inset:0;margin:0;padding:0;border:0;width:100vw;height:100dvh;
      max-width:none;max-height:none;background:transparent;overflow:visible;pointer-events:none}
    .hoard-copilot-layer::backdrop{background:transparent;pointer-events:none}
    .hoard-copilot-layer>.hoard-copilot-toggle,.hoard-copilot-layer>.hoard-copilot{pointer-events:auto}
    .hoard-copilot-toggle{position:fixed;right:var(--hoard-copilot-right,14px);bottom:var(--hoard-copilot-bottom,14px);z-index:2147483000;font:500 13px/1 var(--hoard-sans,system-ui),sans-serif;
      display:grid;place-items:center;width:36px;height:36px;padding:0;border-radius:7px;border:0;color:var(--hoard-tinta,#ecebe8);
      background:linear-gradient(var(--hoard-tecla-alta,#454543),var(--hoard-tecla,#3a3a39));
      box-shadow:inset 0 1px 0 var(--hoard-filo,rgba(255,255,255,.13)),0 0 0 1px var(--hoard-borde,rgba(0,0,0,.55)),0 2px 6px rgba(0,0,0,.38);cursor:pointer}
    .hoard-copilot-toggle:hover{box-shadow:inset 0 0 0 1px var(--hoard-filo,rgba(255,255,255,.13)),inset 0 1px 0 var(--hoard-filo-vivo,rgba(255,255,255,.34)),0 0 0 1px var(--hoard-borde,rgba(0,0,0,.55)),0 2px 6px rgba(0,0,0,.38)}
    .hoard-copilot-toggle[aria-expanded=true]{background:var(--hoard-tecla-baja,#2a2a29);color:var(--hoard-acento-tinta,#f0c672)}
    .hoard-copilot-toggle svg{pointer-events:none;width:20px;height:20px}
    .hoard-copilot-toggle:focus-visible{outline:2px solid var(--hoard-acento,#ecb84f);outline-offset:2px}
    html[data-hoard-copilot-position=left] .hoard-copilot-toggle{right:auto;left:var(--hoard-copilot-left,14px)}
    @media (pointer:coarse){.hoard-copilot-toggle{width:44px;height:44px}}
    .hoard-copilot-toggle[data-joined]{border-top-left-radius:0;border-bottom-left-radius:0}
    .hoard-copilot-toggle[data-pulsada]{color:var(--hoard-acento-tinta,#f0c672)}
    [data-hoard-rest]::after{content:"";display:block;flex:none;grid-column:1/-1;width:1px;height:var(--hoard-rest,0px);pointer-events:none}
    .hoard-copilot{position:fixed;top:var(--hoard-copilot-top,14px);right:14px;bottom:calc(var(--hoard-copilot-bottom,14px) + 46px);width:min(430px,calc(100vw - 28px));z-index:2147483001;
      display:flex;flex-direction:column;background:var(--hoard-base,#212120);color:var(--hoard-tinta,#ecebe8);border:0;overflow:hidden;
      border-radius:11px;box-shadow:inset 0 1px 0 var(--hoard-filo,rgba(255,255,255,.13)),var(--hoard-s3,0 10px 28px rgba(0,0,0,.46),0 0 0 1px rgba(0,0,0,.6));font:400 13px/20px var(--hoard-sans,system-ui),sans-serif}
    .hoard-copilot[hidden]{display:none}
    .hoard-copilot header{display:flex;justify-content:space-between;align-items:center;gap:10px;height:40px;padding:0 6px 0 14px;flex:none;
      border-bottom:1px solid var(--hoard-linea,rgba(0,0,0,.46))}
    .hoard-copilot header strong{font-weight:600;overflow:hidden;text-overflow:ellipsis;white-space:nowrap}
    .hoard-copilot header button{background:transparent;border:0;border-radius:5px;width:28px;height:28px;color:var(--hoard-tinta-2,#b9b8b4);font-size:18px;line-height:1;cursor:pointer;padding:0}
    .hoard-copilot header button:hover{background:var(--hoard-pasar,rgba(255,255,255,.055));color:inherit}
    .hoard-copilot .hoard-copilot-asked{display:flex;align-items:center;gap:8px;min-height:32px;padding:0 6px 0 14px;flex:none;color:var(--hoard-tinta-2,#b9b8b4);
      background:var(--hoard-alza,#2a2a29);border-bottom:1px solid var(--hoard-linea-suave,rgba(255,255,255,.075))}
    .hoard-copilot .hoard-copilot-asked[hidden]{display:none}
    .hoard-copilot .hoard-copilot-asked span{flex:1;min-width:0;overflow:hidden;text-overflow:ellipsis;white-space:nowrap}
    .hoard-copilot .hoard-copilot-asked button{background:transparent;border:0;border-radius:4px;width:24px;height:24px;color:inherit;font-size:16px;line-height:1;cursor:pointer;padding:0}
    .hoard-copilot .hoard-copilot-body{flex:1;min-height:0;display:flex}
    .hoard-copilot faustus-chat{flex:1;min-height:0;border:0;border-radius:0}
    .hoard-copilot [role=alert]{margin:10px 14px;color:var(--hoard-peligro-tinta,#f09a8c)}
    .hoard-copilot .hoard-copilot-unavailable{display:flex;flex-direction:column;align-items:flex-start;gap:8px;color:inherit;line-height:1.45}
    .hoard-copilot .hoard-copilot-unavailable p{margin:0}
    .hoard-copilot .hoard-copilot-unavailable button{font:inherit;padding:4px 11px;border-radius:5px;border:0;background:var(--hoard-tecla,#3a3a39);box-shadow:inset 0 1px 0 var(--hoard-filo,rgba(255,255,255,.13)),0 0 0 1px var(--hoard-borde,rgba(0,0,0,.55));color:inherit;cursor:pointer}
    .hoard-copilot .hoard-copilot-unavailable small{color:var(--hoard-tinta-3,#a5a4a0);overflow-wrap:anywhere}
    .hoard-copilot[data-inline]{position:static;width:100%;height:var(--hoard-copilot-inline-height,clamp(250px,46dvh,435px));
      min-width:0;z-index:auto;box-shadow:none;border-radius:0}
    .hoard-copilot[data-inline]:not(:has(faustus-chat)){height:auto}
    .hoard-copilot .hoard-copilot-slot{padding:6px 12px;border-bottom:1px solid var(--hoard-linea-suave,rgba(127,127,127,.25))}
    .hoard-copilot .hoard-copilot-slot[data-slot=bottom]{border-bottom:0;border-top:1px solid rgba(127,127,127,.25)}
    .hoard-copilot .hoard-copilot-slot:not(:has(> :not([hidden]))){display:none}
    @media (max-width:600px){.hoard-copilot{top:var(--hoard-copilot-top,6px);right:6px;bottom:60px;width:calc(100vw - 12px)}}`;

  let info = null;
  let aside = null;
  let panel = null;
  let currentKey = null;          // localStorage key of the conversation on screen: data space (+ the app's project)
  let busy = false;               // a turn is running: a project switch waits for its end
  let lastAsk = 0;                // when the panel last asked for the context (a send is starting)
  let refreshAfterTurn = false;   // the conversation changed under a send: show its history when the turn ends
  let navigation = 0;             // bumped on every navigation: a conversation switch read before it is stale
  let preparingContext = 0;       // sends reading their context right now: no conversation switch meanwhile
  let layer = null;
  const modalOrder = [];

  function isModal(node) {
    if (!node || !node.isConnected || node.tagName !== 'DIALOG' || !node.open) return false;
    try { return node.matches(':modal'); } catch { return true; }
  }

  // A popover escapes clipping, but it must still be a DOM descendant of the
  // active modal to remain interactive. Move the host, never recreate its chat.
  function placeLayer(records = []) {
    if (!layer) return;
    for (const record of records) {
      if (record.type === 'attributes' && isModal(record.target)) {
        const index = modalOrder.indexOf(record.target);
        if (index >= 0) modalOrder.splice(index, 1);
        modalOrder.push(record.target);
      }
    }
    for (const node of document.querySelectorAll('dialog[open]')) {
      if (isModal(node) && !modalOrder.includes(node)) modalOrder.push(node);
    }
    for (let index = modalOrder.length - 1; index >= 0; index--) {
      if (!isModal(modalOrder[index])) modalOrder.splice(index, 1);
    }
    const parent = modalOrder[modalOrder.length - 1] || document.body;
    let focus = layer.contains(document.activeElement) ? document.activeElement : null;
    while (focus && focus.shadowRoot && focus.shadowRoot.activeElement) focus = focus.shadowRoot.activeElement;
    if (layer.parentNode !== parent) {
      if (typeof layer.hidePopover === 'function' && layer.matches(':popover-open')) layer.hidePopover();
      // Only a connected node can be moved: a page that redrew the dialog it was in leaves it out of the document.
      if (layer.isConnected && typeof parent.moveBefore === 'function') parent.moveBefore(layer, null);
      else parent.appendChild(layer);
    }
    if (typeof layer.showPopover === 'function' && !layer.matches(':popover-open')) layer.showPopover();
    if (focus && focus.isConnected && document.activeElement !== focus) focus.focus({ preventScroll: true });
  }

  function stopKeys(node) {
    for (const type of ['keydown', 'keyup', 'keypress']) node.addEventListener(type, (event) => {
      event.stopPropagation();
      if (type === 'keydown' && event.key === 'Escape' && modalOrder.length) event.preventDefault();
    });
  }

  // «Ask Faustus» with something in front (``hoard:copilot-ask`` {text, things: [{uri, kind, object_id, title, type}]}, sent
  // by the gestures): those things go first among the active objects of every turn until the person takes them away or
  // leaves the page they were asked from; ``text`` is sent at once.
  let asked = [];
  let askedAt = '';
  function showAsked() {
    if (!aside) return;
    let row = aside.querySelector('.hoard-copilot-asked');
    if (!asked.length) { if (row) row.hidden = true; return; }
    if (!row) {
      row = document.createElement('div');
      row.className = 'hoard-copilot-asked';
      const drop = document.createElement('button');
      drop.type = 'button'; drop.textContent = '\u00d7';
      drop.addEventListener('click', () => { asked = []; showAsked(); });
      row.append(document.createElement('span'), drop);
      aside.querySelector('header').after(row);
    }
    row.lastChild.setAttribute('aria-label', lang() === 'es' ? 'Quitar' : 'Remove');
    row.firstChild.textContent = asked.map((x) => x.title || x.kind).join(', ');
    row.hidden = false;
  }
  function askWith(toggle, detail) {
    asked = (Array.isArray(detail.things) ? detail.things : []).slice(0, 20).map((x) => Object.fromEntries(Object.entries(x).filter(([, v]) => v != null && v !== '')))
      .map((x) => ({ kind: x.kind || 'text', object_id: x.object_id || x.url || x.title || 'tray', ...x }));
    askedAt = routeOf();
    open(toggle, mountContainer());
    showAsked();
    const text = String(detail.text || '').trim();
    Promise.resolve(mounting).then(async () => {
      if (!panel) return;
      if (text && !panel.busy && typeof panel.send === 'function') { await panel.send(text); return; }
      if (text) panel.draft = [panel.draft, text].filter(Boolean).join('\n');
      const box = panel.shadowRoot && panel.shadowRoot.querySelector('textarea');
      if (box) box.focus();
    }).catch(() => {});
  }

  async function appContext() {
    const route = routeOf();
    const selected = String(window.getSelection?.() || '').trim();
    const base = {
      origin: { app_id: info.app_id, app_name: info.app_name, data_space_id: info.data_space_id,
                surface: 'page', tool_server_id: info.tool_server_id },
      view: { route, title: document.title, heading: (document.querySelector('h1')?.textContent || '').trim().slice(0, 200),
              locale: lang() },
      active_objects: guessObjects(route),
      selection: selected ? { kind: 'text', text: selected.slice(0, 4000) } : null,
    };
    if (asked.length) base.active_objects = [...asked, ...base.active_objects.filter((x) => !asked.some((y) => y.kind === x.kind && String(y.object_id) === String(x.object_id)))];
    const hook = window.hoardCopilot && window.hoardCopilot.context;
    if (typeof hook !== 'function') return base;
    try {
      const extra = (await hook(base)) || {};
      const merged = { ...base, ...extra, origin: base.origin, view: { ...base.view, ...(extra.view || {}) } };
      if (merged.project == null) delete merged.project;   // a view without a project omits it
      if (asked.length && Array.isArray(extra.active_objects)) merged.active_objects = [...asked, ...extra.active_objects.filter((x) => !asked.some((y) => y.uri && y.uri === x.uri || y.kind === x.kind && String(y.object_id) === String(x.object_id)))];
      return merged;
    } catch (error) {
      return { ...base, context_error: String(error && error.message || error) };
    }
  }

  function projectKey(ctx) {
    const project = ctx && ctx.project;
    if (!project || typeof project !== 'object') return '';
    const id = project.external_project_id ?? project.id ?? project.project_link_id ?? project.project_id ?? project.title;
    return id == null || id === '' ? '' : String(id).slice(0, 200);
  }

  function keyFor(ctx) {
    const project = projectKey(ctx);
    return 'hoard-copilot:' + info.data_space_id + (project ? ':project:' + project : '');
  }

  // A conversation saved against another Faustus (or deleted there) would leave the panel stuck on a 404: check it and
  // start fresh when it is gone. Network failures keep the saved id so a restart does not lose the thread.
  async function savedSession(key) {
    const saved = store.get(key);
    if (!saved) return null;
    let gone = false;
    try { gone = (await relayFetch(window.location.origin + '/api/hoard-copilot/conversations/' + encodeURIComponent(saved))).status === 404; }
    catch { gone = false; }
    // The panel may have saved another conversation for this key while the check ran: only the checked id is dropped.
    if (gone && store.get(key) === saved) store.set(key, null);
    return store.get(key);
  }

  // What the panel sends with each turn. It asks right before picking the conversation, so a project change nothing
  // announced still sends this turn to that project's conversation (its history is shown when the turn ends).
  async function context(element) {
    lastAsk = Date.now();
    preparingContext += 1;
    try {
      const ctx = await appContext();
      const key = keyFor(ctx);
      const changed = key !== currentKey;
      const session = changed ? await savedSession(key) : null;
      // The panel asking was replaced while its context was read: its send must not land in another conversation.
      if (element && panel !== element) throw new DOMException('Conversation changed', 'AbortError');
      if (changed && panel) {
        currentKey = key;
        panel.session = session;
        refreshAfterTurn = true;
        setState('session', { session: session || null });
      }
      return ctx;
    } finally {
      preparingContext -= 1;
    }
  }

  // ``window.hoardCopilot.fetch(request, next, api)`` sees every request of the panel and returns its answer; ``next()``
  // relays it (``next(request, init)`` relays another request or the same one with other options, e.g. a signal). A
  // wrapper that throws (an AbortError refuses the request on purpose and reaches the panel), answers anything but a
  // Response, or neither calls ``next`` nor answers within HOOK_MS is skipped: the request is relayed as is. While a
  // ``next`` runs there is no limit; once it has answered, the wrapper has HOOK_MS more before that answer is used.
  function hostFetch(request) {
    const host = hostOf();
    if (!host || typeof host.fetch !== 'function') return relayFetch(request);
    const spare = request.clone();
    return new Promise((resolve, reject) => {
      let settled = false;
      let relayed = null;
      let timer = 0;
      const finish = (ok, value) => { if (settled) return; settled = true; clearTimeout(timer); (ok ? resolve : reject)(value); };
      const fallback = () => finish(true, relayed || relayFetch(spare));
      const arm = () => { clearTimeout(timer); timer = setTimeout(fallback, HOOK_MS); };
      const next = (input, init) => {
        clearTimeout(timer);
        const started = relayFetch(input === undefined ? request : input, init);
        relayed = started;
        started.then(arm, arm);
        return started;
      };
      arm();
      let answer;
      try { answer = Promise.resolve(host.fetch.call(host, request, next, api)); }
      catch (error) { answer = Promise.reject(error); }
      answer.then((response) => (response instanceof Response ? finish(true, response) : fallback()),
        (error) => (error && error.name === 'AbortError' ? finish(false, error) : fallback()));
    });
  }

  async function panelFetch(element, input, init) {
    const request = new Request(input, init);
    const path = new URL(request.url).pathname;
    const send = request.method === 'POST' && path === '/api/chat_stream';
    const resume = request.method === 'GET' && RESUME_RE.test(path);
    // A conversation replaced on screen while its send was starting must not post into the new one.
    if (send && panel !== element) throw new DOMException('Conversation changed', 'AbortError');
    if (send || (resume && !run)) run = { runId: null, stopRequested: false, ended: null, end: null };
    // A turn the page already ended on screen (``api.endStream``) does not reconnect: its resume gets the same end.
    if (resume && run.ended != null) return errorStream(run.ended);
    if (run && request.method === 'POST' && STOP_RE.test(path)) run.stopRequested = true;
    const current = send || resume ? run : null;
    const response = await hostFetch(request);
    const runId = response.headers.get('X-Odysseus-Run-Id');
    if (current && runId) current.runId = runId;
    if (current && current === run && optedIn() && response.ok && response.body
        && (response.headers.get('Content-Type') || '').startsWith('text/event-stream')) return observeRun(response, current);
    return response;
  }

  // ``api.stop()``: asks Faustus to stop the run in flight through the panel's own transport (the page's ``fetch``
  // wrapper sees it like the panel's Stop button). Resolves ``{ stopped, status, reason? }`` and never rejects.
  async function stop() {
    const element = panel;
    const session = element && element.session;
    if (!run || !run.runId || !session) return { stopped: false, status: 0, reason: 'no_run' };
    try {
      const response = await element.fetch(window.location.origin + '/api/chat/stop/' + encodeURIComponent(session),
        { method: 'POST', headers: { 'X-Odysseus-Run-Id': run.runId } });
      let stopped = false;
      try { stopped = response.ok && (await response.clone().json()).stopped === true; } catch { stopped = false; }
      return { stopped, status: response.status };
    } catch (error) {
      return { stopped: false, status: 0, reason: String((error && error.name) || 'error') };
    }
  }

  // ``api.rename(name)``: renames the conversation on screen. Resolves ``{ ok: true, name }`` or ``{ ok: false, reason }``
  // (``empty``, ``no_session``, ``stale`` when another conversation came on screen meanwhile, ``unsupported`` when this
  // Faustus cannot rename, ``failed``); never rejects.
  async function rename(name) {
    const element = panel;
    const session = element && element.session;
    const key = currentKey;
    const value = String(name == null ? '' : name).trim();
    if (!value) return { ok: false, reason: 'empty' };
    if (!session) return { ok: false, reason: 'no_session' };
    const stillCurrent = () => panel === element && currentKey === key && element.session === session;
    try {
      if (keyFor(await appContext()) !== key || !stillCurrent()) { schedule(); return { ok: false, reason: 'stale' }; }
      const encoded = encodeURIComponent(session);
      const response = await relayFetch(window.location.origin + '/api/session/' + encoded,
        { method: 'PATCH', body: new URLSearchParams({ name: value }) });
      if (!stillCurrent()) return { ok: false, reason: 'stale' };
      let unsupported = [405, 501].includes(response.status);
      if (response.status === 404) unsupported = (await relayFetch(window.location.origin + '/api/hoard-copilot/conversations/' + encoded)).ok;
      if (!stillCurrent()) return { ok: false, reason: 'stale' };
      if (unsupported) return { ok: false, reason: 'unsupported' };
      if (!response.ok) return { ok: false, reason: 'failed' };
      const result = await response.json();
      if (!stillCurrent()) return { ok: false, reason: 'stale' };
      if (!result || result.id !== session || result.name !== value) return { ok: false, reason: 'failed' };
      try { if (typeof element.refreshConversations === 'function') await element.refreshConversations(); }
      catch { /* the name is already saved */ }
      return { ok: true, name: value };
    } catch {
      return { ok: false, reason: stillCurrent() ? 'failed' : 'stale' };
    }
  }

  // ``api.endStream(message)``: ends the turn on screen now (an error frame with ``message``, then the end of the stream)
  // without claiming Faustus stopped it; a later resume of that run gets the same end. False when no turn is running.
  function endStream(message) {
    if (!run) return false;
    run.ended = String(message == null ? '' : message);
    if (run.end) run.end(run.ended);
    return true;
  }

  // What the page's hooks get as their last argument: one object for the life of the page.
  const api = {
    get panel() { return panel; },
    get root() { return aside; },
    slots: {},
    state: () => ({ ...state }),
    session: () => (panel && panel.session) || null,
    run: () => (run ? { runId: run.runId, stopRequested: run.stopRequested, ended: run.ended, session: api.session() } : null),
    stop,
    rename,
    endStream,
    errorStream,
    recheck,
    retry: () => (mountTarget && !panel ? attach(mountTarget.body, mountTarget.title) : Promise.resolve()),
  };

  // ``api.recheck()``: reads ``/info?recheck=1`` again and takes its destination and settings URL. A new destination is
  // announced (``change: 'destination'``, the ``hoard:copilot-destination`` event and ``onDestination``). Resolves
  // ``{ ok: true, destination, settings_url }`` or ``{ ok: false, status, reason }``; it never rejects.
  async function recheck() {
    try {
      const response = await fetch('/api/copilot/info?recheck=1', { headers: APP_HEADERS, credentials: 'same-origin', cache: 'no-store' });
      if (!response.ok) return { ok: false, status: response.status, reason: 'unavailable' };
      const fresh = await response.json();
      const destination = (fresh && fresh.destination) || response.headers.get('X-Hoard-Copilot-Destination') || null;
      if (info && fresh && fresh.settings_url) info.settings_url = fresh.settings_url;
      showDestination(destination);
      noteDestination(destination);
      return { ok: true, destination: destination || state.destination, settings_url: (fresh && fresh.settings_url) || null };
    } catch (error) {
      return { ok: false, status: 0, reason: String((error && error.name) || 'error') };
    }
  }

  // «Family links»: the hoard://<app>/<type>/<id> addresses the assistant writes become links that open the item at
  // its exact place. The script is the one the app serves beside its family routes (fam_open: /api/family/uri-links.js),
  // and it is asked for only when the app says it serves it (`family_links` of /api/copilot/info): an app without those
  // routes is never asked, so nothing fails, nothing is logged and nothing is retried. One import per page; a failed
  // one is remembered as "no links" and never asked again.
  let familyLinks = null;
  function enhanceFamilyLinks(element) {
    try {
      const script = info && typeof info.family_links === 'string' ? info.family_links : '';
      if (!script || script[0] !== '/' || script[1] === '/') return;
      if (familyLinks === null) familyLinks = import(script).catch(() => null);
      familyLinks.then((links) => {
        try {
          if (links && typeof links.enhance === 'function' && element.shadowRoot) links.enhance(element.shadowRoot, { lang: lang() });
        } catch { /* the links are a nicety: the panel works without them */ }
      });
    } catch { /* never in the way of the panel */ }
  }

  function buildPanel(sessionId) {
    const element = document.createElement('faustus-chat');
    element.server = window.location.origin;
    element.locale = lang();
    element.theme = (document.documentElement.dataset.theme || document.documentElement.dataset.hubTheme) === 'light' ? 'light' : 'dark';
    element.fetch = (input, init) => panelFetch(element, input, init);
    element.onOpenSettings = () => window.open(info.settings_url, '_blank', 'noopener');
    element.contextProvider = () => context(element);
    if (sessionId) element.session = sessionId;
    enhanceFamilyLinks(element);
    element.addEventListener('faustus:session-change', (event) => {
      // A conversation already replaced on screen must not write its id over the one that replaced it.
      if (panel !== element) return;
      const session = (event.detail && event.detail.sessionId) || null;
      if (currentKey) store.set(currentKey, session);
      setState('session', { session });
    });
    element.addEventListener('faustus:turn-start', (event) => {
      if (panel !== element) return;
      busy = true;
      setState('busy', { busy: true });
      callHook('onTurnStart', event.detail || {}, api);
    });
    // A completed tool can already have saved changes while the model is still answering.
    // Keep the panel and turn mounted; hosts only reload their own saved views.
    element.addEventListener('faustus:event', (event) => {
      const detail = event.detail || {};
      callHook('onEvent', detail, api);
      if (detail.type !== 'tool_output') return;
      window.dispatchEvent(new CustomEvent('hoard:copilot-change', { detail }));
      try {
        const host = window.hoardCopilot;
        const refresh = host && (host.onChange || host.onTurnEnd);
        if (typeof refresh === 'function') Promise.resolve(refresh.call(host, detail)).catch(() => {});
      } catch { /* a host refresh must never interrupt the turn */ }
    });
    element.addEventListener('faustus:error', (event) => { callHook('onError', event.detail || {}, api); });
    element.addEventListener('faustus:turn-end', (event) => {
      const current = panel === element;
      if (current) busy = false;
      window.dispatchEvent(new CustomEvent('hoard:copilot-turn-end', { detail: event.detail || {} }));
      try { window.hoardCopilot && typeof window.hoardCopilot.onTurnEnd === 'function' && window.hoardCopilot.onTurnEnd(event.detail || {}); }
      catch { /* the app's refresh must never break the panel */ }
      if (current) {
        run = null;
        setState('busy', { busy: false });
        if (refreshAfterTurn) {
          refreshAfterTurn = false;
          if (typeof element.loadHistory === 'function') element.loadHistory().catch(() => {});
        }
      }
      schedule();   // a navigation during the turn waited for its end
    });
    return element;
  }

  let panelImportRetries = 0;

  async function mount(body, title) {
    setState('status', { status: 'searching', stage: 'searching', error: null });
    const response = await fetch('/api/copilot/info?recheck=1', { headers: APP_HEADERS, credentials: 'same-origin', cache: 'no-store' });
    if (!response.ok) {
      const error = new Error((await response.text()) || ('HTTP ' + response.status));
      error.destination = response.headers.get('X-Hoard-Copilot-Destination') || '';
      throw error;
    }
    info = await response.json();
    title.textContent = 'Faustus · ' + (info.app_name || info.app_id);
    // The destination /info names is announced on its own (``change: 'destination'``) before the panel loads, then the
    // ``mounting`` stage: the page can rely on the title being written from there on.
    noteDestination(info.destination || response.headers.get('X-Hoard-Copilot-Destination') || null);
    setState('mounting', { stage: 'mounting' });
    const panelUrl = new URL(info.panel_url, window.location.href);
    // A browser remembers a failed module import for the life of the page: a retry asks for a fresh URL.
    if (panelImportRetries) panelUrl.searchParams.set('retry', String(panelImportRetries));
    try { await import(panelUrl.href); }
    catch (error) { panelImportRetries += 1; throw error; }
    // The panel relay may have reached a different Faustus since the first metadata read.
    const current = await fetch('/api/copilot/info', { headers: APP_HEADERS, credentials: 'same-origin', cache: 'no-store' })
      .then((reply) => (reply.ok ? reply.json() : null)).catch(() => null);
    if (current && current.settings_url) info.settings_url = current.settings_url;
    // One conversation per app data space (and per project when the app names one): the route of every turn travels
    // in the context, so moving around the app keeps the thread instead of scattering it over one chat per page.
    // A navigation while the context and the saved conversation are read makes them stale: read them again.
    let key = null;
    let session = null;
    for (let attempt = 0; attempt < 10; attempt += 1) {
      const revision = navigation;
      const route = routeOf();
      key = keyFor(await appContext());
      session = await savedSession(key);
      if (revision === navigation && route === routeOf()) break;
    }
    currentKey = key;
    panel = buildPanel(session);
    body.replaceChildren(panel);
    if (typeof panel.loadHistory === 'function') await panel.loadHistory();
    setState('status', { status: 'ready', stage: 'ready', error: null, destination: info.destination || state.destination,
      session: panel.session || null });
  }

  // A different project in the app is a different conversation: put that one (or a fresh one) on screen. Never in the
  // middle of a turn or of a send that is asking for its context.
  async function checkProject() {
    const previous = panel;
    const displayedKey = currentKey;
    const revision = navigation;
    const route = routeOf();
    // Never in the middle of a turn, of a send reading its context, or once another navigation came in meanwhile.
    const canSwitch = () => Boolean(previous && panel === previous && info && aside && !aside.hidden
      && revision === navigation && route === routeOf() && currentKey === displayedKey
      && !busy && !preparingContext && Date.now() - lastAsk >= 3000);
    if (!canSwitch()) return;
    const key = keyFor(await appContext());
    if (!canSwitch() || key === currentKey) return;
    const session = await savedSession(key);
    if (!canSwitch()) return;
    const next = buildPanel(session);
    currentKey = key;
    panel = next;
    previous.replaceWith(next);
    setState('panel', { session: next.session || null });
    if (typeof next.loadHistory === 'function') await next.loadHistory();
  }

  let checkTimer = 0;
  function schedule() {
    navigation += 1;
    if (asked.length && routeOf() !== askedAt && !busy) { asked = []; showAsked(); }
    clearTimeout(checkTimer);
    checkTimer = setTimeout(() => { checkProject().catch(() => {}); }, 250);
  }

  // A strict content security policy (``style-src 'self'``) blocks a <style> element but not a constructed sheet, so
  // the launcher adopts one when the browser can and falls back to <style> otherwise.
  function addStyles() {
    try {
      const sheet = new CSSStyleSheet();
      sheet.replaceSync(css);
      document.adoptedStyleSheets = [...document.adoptedStyleSheets, sheet];
      return;
    } catch { /* older browser: a <style> element */ }
    const style = document.createElement('style');
    style.textContent = css;
    document.head.appendChild(style);
  }

  // The panel opens under the app's own top bar instead of covering its buttons: the lowest bar across the panel's
  // width (fixed or sticky at the top edge, or a header/nav/banner starting in the first 64 px) sets
  // ``--hoard-copilot-top``.
  // An app that sets ``--hoard-copilot-top`` itself keeps its value.
  function fitBelowHeader() {
    if (!aside || aside.hasAttribute('data-inline')) return;
    aside.style.removeProperty('--hoard-copilot-top');
    if (getComputedStyle(document.documentElement).getPropertyValue('--hoard-copilot-top').trim()) return;
    const width = window.innerWidth;
    const height = window.innerHeight;
    const panelLeft = Math.max(0, width - Math.min(430, width - 28) - 14);
    let bottom = 0;
    for (const x of [width - 24, width - 120, (width + panelLeft) / 2, panelLeft + 24]) {
      for (const y of [4, 24, 48, 72]) {
        for (const node of document.elementsFromPoint(Math.max(0, x), y)) {
          if (layer && layer.contains(node)) continue;
          if (node === document.documentElement || node === document.body) break;
          const bar = barOf(node, height);
          if (bar) bottom = Math.max(bottom, bar.getBoundingClientRect().bottom);
          break;
        }
      }
    }
    if (bottom > 0 && bottom < height * 0.4) aside.style.setProperty('--hoard-copilot-top', Math.ceil(bottom + 8) + 'px');
  }

  function barOf(node, height) {
    for (let el = node; el && el !== document.body && el !== document.documentElement; el = el.parentElement) {
      const rect = el.getBoundingClientRect();
      if (rect.height > height * 0.4 || rect.bottom <= 0) continue;
      const position = getComputedStyle(el).position;
      if (rect.top <= 2 && (position === 'fixed' || position === 'sticky')) return el;
      // A page header a little below the top edge (padding, a margin) still holds the app's main buttons.
      if (rect.top <= 64 && (/^(HEADER|NAV)$/.test(el.tagName) || el.getAttribute('role') === 'banner')) return el;
    }
    return null;
  }

  // Faustus down or unreachable: the app keeps working; the panel says so in plain words and offers to try again
  // (the draft lives in Faustus and comes back with the conversation).
  function unavailable(body, title, error) {
    const es = lang() === 'es';
    const box = document.createElement('div');
    box.setAttribute('role', 'alert');
    box.className = 'hoard-copilot-unavailable';
    const text = document.createElement('p');
    text.textContent = es
      ? 'Faustus no está disponible ahora mismo. La aplicación sigue funcionando y tu borrador se conserva; vuelve a intentarlo cuando Faustus esté en marcha.'
      : 'Faustus is not available right now. The app keeps working and your draft is kept; try again once Faustus is running.';
    const retry = document.createElement('button');
    retry.type = 'button';
    retry.textContent = es ? 'Reintentar' : 'Try again';
    retry.addEventListener('click', () => { attach(body, title); });
    const detail = document.createElement('small');
    detail.textContent = String(error && error.message || error || '');
    box.append(text, retry, detail);
    body.replaceChildren(box);
    // ``renderUnavailable(box, state, api)``: the page fills the notice its own way (append, replace or clear the
    // children of ``box``, which keeps its class and ``role="alert"``; ``api.retry()`` mounts again). Called once per
    // notice and never awaited; when it throws, the launcher's own content comes back.
    const host = hostOf();
    const render = host && host.renderUnavailable;
    if (typeof render !== 'function') return;
    const defaults = [...box.childNodes];
    const snapshot = { ...state, status: 'unavailable', stage: 'unavailable', error: String((error && error.message) || error || ''),
      destination: (error && error.destination) || 'unavailable', session: null };
    try {
      const result = render.call(host, box, snapshot, api);
      if (result && typeof result.then === 'function') result.then(null, () => { /* the page's own business */ });
    } catch {
      box.replaceChildren(...defaults);
    }
  }

  function attach(body, title) {
    if (mounting) return mounting;   // a second click while the panel loads waits for the same mount
    mounting = mount(body, title).catch((error) => {
      panel = null;
      unavailable(body, title, error);
      setState('status', { status: 'unavailable', stage: 'unavailable', error: String((error && error.message) || error || ''),
        destination: (error && error.destination) || 'unavailable', session: null });
    }).finally(() => { mounting = null; });
    return mounting;
  }

  let mounting = null;
  let mountTarget = null;
  let returnFocus = null;   // what the close button gives the focus back to: the page's trigger, else the button

  // ``mount.container`` and ``hoard:copilot-open``'s ``detail.container``: an element, a selector or a function returning
  // one. Only a connected element counts; anything else (or a function that throws) leaves the panel floating.
  function resolveContainer(value) {
    if (value == null) return null;
    try {
      const node = typeof value === 'function' ? value() : typeof value === 'string' ? document.querySelector(value) : value;
      return node instanceof Element && node.isConnected ? node : null;
    } catch { return null; }
  }

  // The button opens the panel in ``mount.container`` while the page shows it; a hidden container leaves it floating.
  function mountContainer() {
    const host = hostOf();
    const node = resolveContainer(host && host.mount && host.mount.container);
    return node && node.getClientRects().length ? node : null;
  }

  function slotNames() {
    const host = hostOf();
    const value = host && host.slots;
    if (value === true) return ['top', 'bottom'];
    return Array.isArray(value) ? value.filter((name) => name === 'top' || name === 'bottom') : [];
  }

  function announceVisibility(container, visible) {
    window.dispatchEvent(new CustomEvent('hoard:copilot-visibility', { detail: { container, visible } }));
  }

  // Inline (inside a container of the page) or floating (in the launcher's layer): the chat moves, it is never rebuilt.
  function placeAside(container, placement) {
    const destination = container || layer;
    const previous = aside.hasAttribute('data-inline') ? aside.parentElement : null;
    aside.toggleAttribute('data-inline', Boolean(container));
    if (aside.parentElement !== destination) {
      if (previous && !aside.hidden) announceVisibility(previous, false);
      const host = hostOf();
      const where = placement || (host && host.mount && host.mount.placement);
      const before = container && where === 'start' ? container.firstChild : null;
      let moved = false;
      if (aside.isConnected && typeof destination.moveBefore === 'function') {
        try { destination.moveBefore(aside, before); moved = true; } catch { /* not movable here: insert it */ }
      }
      if (!moved) destination.insertBefore(aside, before);
    }
    // Inline, the panel can take the focus from a script (``api.root.focus()``) without entering the tab order; a
    // ``tabindex`` the page set itself is left alone.
    if (container && !aside.hasAttribute('tabindex')) { aside.tabIndex = -1; ownTabindex = true; }
    else if (!container && ownTabindex) { aside.removeAttribute('tabindex'); ownTabindex = false; }
    state.inline = Boolean(container);
  }
  let ownTabindex = false;   // the tabindex -1 the launcher put on the inline panel (and takes away when it floats)

  function setVisible(toggle, visible) {
    aside.hidden = !visible;
    toggle.setAttribute('aria-expanded', String(visible));
    if (aside.hasAttribute('data-inline')) announceVisibility(aside.parentElement, visible);
    setState('visibility', { visible, inline: aside.hasAttribute('data-inline') });
  }

  function open(toggle, container = null, trigger = null, placement = null) {
    returnFocus = trigger instanceof HTMLElement && trigger !== toggle ? trigger : null;
    if (aside) {
      placeAside(container, placement); setVisible(toggle, true); fitBelowHeader();
      if (!panel && !mounting && mountTarget) attach(mountTarget.body, mountTarget.title); else schedule();
      return;
    }
    aside = document.createElement('aside');
    aside.className = 'hoard-copilot';
    aside.setAttribute('aria-label', 'Faustus');
    const header = document.createElement('header');
    const title = document.createElement('strong');
    title.textContent = 'Faustus';
    const close = document.createElement('button');
    close.type = 'button';
    close.textContent = '×';
    close.setAttribute('aria-label', lang() === 'es' ? 'Cerrar Faustus' : 'Close Faustus');
    close.addEventListener('click', () => {
      setVisible(toggle, false);
      (returnFocus && returnFocus.isConnected && returnFocus.getClientRects().length ? returnFocus : toggle).focus();
    });
    header.append(title, close);
    const body = document.createElement('div');
    body.className = 'hoard-copilot-body';
    // ``slots``: empty areas above (``top``) and below (``bottom``) the chat that only the page fills (``api.slots``).
    const names = slotNames();
    const slot = (name) => {
      const node = document.createElement('div');
      node.className = 'hoard-copilot-slot';
      node.dataset.slot = name;
      api.slots[name] = node;
      return node;
    };
    aside.append(...[header, names.includes('top') && slot('top'), body, names.includes('bottom') && slot('bottom')].filter(Boolean));
    stopKeys(aside);
    // Escape closes the panel (inside an app dialog it stays for the dialog; the chat may claim it first).
    aside.addEventListener('keydown', (event) => {
      if (event.key === 'Escape' && !modalOrder.length && !event.defaultPrevented) close.click();
    });
    placeAside(container, placement);
    fitBelowHeader();
    window.addEventListener('resize', () => { if (aside && !aside.hidden) fitBelowHeader(); });
    setVisible(toggle, true);
    mountTarget = { body, title };
    attach(body, title);
  }

  // On a phone what floats keeps its room: the end of the list scrolls out from under the toggle.
  const phone = window.matchMedia('(max-width:760px),(pointer:coarse)');
  let resting = null;
  function reserve(box) {
    let target = null;
    if (box && phone.matches) {
      target = document.elementsFromPoint(box.left + box.width / 2, box.top + box.height / 2).find((node) => !layer.contains(node) && node.localName !== 'hoard-gestures');
      while (target && target !== document.body && target !== document.documentElement && !/auto|scroll/.test(getComputedStyle(target).overflowY)) target = target.parentElement;
      if (target === document.documentElement) target = document.body;
      if (target && target.localName === 'textarea') target = null;          // it has no room of its own to give
      if (target && !target.hasAttribute('data-hoard-rest') && !/^(none|normal)$/.test(getComputedStyle(target, '::after').content)) target = null;
    }
    if (resting && resting !== target) { resting.removeAttribute('data-hoard-rest'); resting.style.removeProperty('--hoard-rest'); }
    resting = target;
    if (!target) return;
    const floor = target === document.body ? window.innerHeight : Math.min(window.innerHeight, target.getBoundingClientRect().bottom);
    const room = Math.max(0, Math.round(floor - box.top + 10)) + 'px';
    if (target.style.getPropertyValue('--hoard-rest') !== room) target.style.setProperty('--hoard-rest', room);
    if (!target.hasAttribute('data-hoard-rest')) target.setAttribute('data-hoard-rest', '');
  }

  // The bar of the page at that point whose lower edge is at ``floor``: it does not scroll and goes from side to side.
  function barAt(x, y, floor, most) {
    const root = document.documentElement;
    const under = document.elementsFromPoint(x, y).find((node) => !layer.contains(node) && node.localName !== 'hoard-gestures');
    let bar = null; let stuck = false; let scrolls = document.scrollingElement.scrollHeight > window.innerHeight + 1;
    for (let node = under; node && node !== document.body && node !== root; node = node.parentElement) {
      if (node.matches('.h-app>.h-estado')) return;      // the shared theme gives it a place of its own there
      const rect = node.getBoundingClientRect(); const style = getComputedStyle(node);
      if (/fixed|sticky/.test(style.position)) stuck = true;
      if (!stuck && /auto|scroll/.test(style.overflowY) && node.scrollHeight > node.clientHeight + 1) scrolls = true;
      if (Math.abs(rect.bottom - floor) <= 10 && rect.height < most && rect.width > window.innerWidth * .6) bar = rect;
    }
    return !bar || (scrolls && !stuck) ? null : bar;
  }

  // A bar stuck to the bottom of the page (a phone's tabs, and the actions over them) keeps its buttons: the toggle rests on top.
  // The page can still place it with ``--hoard-copilot-bottom`` on its root element.
  function restAboveBar(toggle) {
    const root = document.documentElement;
    if (root.style.getPropertyValue('--hoard-copilot-bottom') && !root.hasAttribute('data-hoard-copilot-lifted')) {
      const own = toggle.getBoundingClientRect();
      reserve(own.width ? own : null);
      window.dispatchEvent(new CustomEvent('hoard:copilot-rest'));
      return;
    }
    root.style.removeProperty('--hoard-copilot-bottom');
    root.removeAttribute('data-hoard-copilot-lifted');
    const box = toggle.getBoundingClientRect();
    if (!box.width) { reserve(null); return; }
    const x = box.left + box.width / 2; let floor = window.innerHeight;
    if (phone.matches) {
      for (let n = 0; n < 4; n += 1) {
        const most = Math.min(240, window.innerHeight * .38);
        const bar = barAt(x, floor - 4, floor, most) || barAt(x, floor - 12 - box.height / 2, floor, most);
        if (!bar || bar.top >= floor) break;
        floor = bar.top;
      }
    } else {
      const bar = barAt(x, box.top + box.height / 2, floor, 120);
      if (bar) floor = bar.top;
    }
    const wanted = Math.round(window.innerHeight - floor + 10);
    if (floor < window.innerHeight && wanted > window.innerHeight - box.bottom) {
      root.style.setProperty('--hoard-copilot-bottom', wanted + 'px');
      root.setAttribute('data-hoard-copilot-lifted', '');
    }
    reserve(toggle.getBoundingClientRect());
    window.dispatchEvent(new CustomEvent('hoard:copilot-rest'));
  }

  function start() {
    if (document.querySelector('.hoard-copilot-toggle, faustus-chat')) return;
    addStyles();
    layer = document.createElement('div');
    layer.className = 'hoard-copilot-layer';
    if (typeof layer.showPopover === 'function') layer.setAttribute('popover', 'manual');
    document.body.appendChild(layer);
    const toggle = document.createElement('button');
    toggle.type = 'button';
    toggle.className = 'hoard-copilot-toggle';
    toggle.innerHTML = __FAUSTUS_MARK_SVG__;
    toggle.setAttribute('aria-label', 'Faustus');
    toggle.title = 'Faustus';
    toggle.setAttribute('aria-expanded', 'false');
    toggle.addEventListener('click', () => {
      if (aside && !aside.hidden && aside.getClientRects().length) setVisible(toggle, false);
      else open(toggle, mountContainer());
    });
    layer.appendChild(toggle);
    let later = 0;
    const rest = () => { if (!later) later = setTimeout(() => { later = 0; restAboveBar(toggle); }, 200); };
    for (const name of ['resize', 'popstate', 'hashchange', 'load']) window.addEventListener(name, rest);
    new ResizeObserver(rest).observe(document.body);
    if (phone.matches) new MutationObserver(rest).observe(document.body, { childList: true, subtree: true, attributes: true, attributeFilter: ['hidden', 'open'] });   // a bar that comes or goes
    rest(); setTimeout(rest, 1500);                          // the page draws its bar after its data arrives
    const modalObserver = new MutationObserver(placeLayer);
    modalObserver.observe(document.body, { childList: true, subtree: true, attributes: true, attributeFilter: ['open'] });
    placeLayer();
    // ``detail.container`` (element, selector or function) opens the panel inside it, ``detail.trigger`` gets the focus
    // back on close and ``detail.placement`` ('start' or 'end') overrides ``mount.placement``; no detail: floating.
    window.addEventListener('hoard:copilot-open', (event) => {
      const detail = (event && event.detail) || {};
      open(toggle, resolveContainer(detail.container), detail.trigger || null, detail.placement || null);
    });
    window.addEventListener('hoard:copilot-ask', (event) => { event.preventDefault(); askWith(toggle, (event && event.detail) || {}); });
    // The page takes its container back: the panel hides and returns to the launcher's layer.
    window.addEventListener('hoard:copilot-release', (event) => {
      const container = event && event.detail && event.detail.container;
      if (!aside || !container || aside.parentElement !== container) return;
      setVisible(toggle, false);
      placeAside(null);
    });
    for (const name of ['pushState', 'replaceState']) {
      const original = history[name];
      if (typeof original !== 'function') continue;
      history[name] = function (...args) { const out = original.apply(this, args); schedule(); return out; };
    }
    window.addEventListener('popstate', schedule);
    window.addEventListener('hashchange', schedule);
    window.addEventListener('hoard:copilot-context-changed', schedule);
  }

  window.hoardCopilotGuessObjects = guessObjects;
  if (document.readyState === 'loading') document.addEventListener('DOMContentLoaded', start, { once: true });
  else start();
})();
""".replace('__FAUSTUS_MARK_SVG__', json.dumps(FAUSTUS_MARK_SVG)).replace('__FAUSTUS_BRAND__', FAUSTUS_BRAND)
