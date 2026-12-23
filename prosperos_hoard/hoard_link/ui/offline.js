// Working without a connection: the last good answer, what is sent when it comes back and the files kept to use meanwhile
// (docs/commons/offline.md). One file for the page and for its service worker: a page does `import '/api/family/offline.js'`,
// the worker importScripts it, and both leave `hoardOffline` in their global scope and share one queue.
(function (self) {
  "use strict";
  if (self.hoardOffline) return;
  const NAME = "hoard-offline", MB = 1024 * 1024, PIECE = 2 * MB, PATIENCE_MS = 3500;
  const NEW_BUILD_MS = 20000;        // how long the files of a page newer than the kept ones are waited for
  const worker = typeof self.skipWaiting === "function";
  const AWAY = new Set([0, 408, 425, 429, 502, 503, 504]);        // nobody there, or not now: it waits
  const pause = (ms) => new Promise((resolve) => setTimeout(resolve, ms));
  const newId = () => crypto.randomUUID ? crypto.randomUUID() : [...crypto.getRandomValues(new Uint8Array(16))].map((b) => b.toString(16).padStart(2, "0")).join("");

  // ---- telling the pages and the worker of this app
  const channel = "BroadcastChannel" in self ? new BroadcastChannel(NAME) : null;
  const here = (what) => { if (!worker) self.dispatchEvent(new CustomEvent("hoard-offline", { detail: what })); };
  function tell(what) { try { channel?.postMessage(what); } catch { /* something that cannot be copied stays here */ } here(what); }
  let online = self.navigator?.onLine !== false, addresses = null;
  function reached(yes) { if (yes !== online) { online = yes; tell({ what: yes ? "online" : "offline" }); } }
  channel?.addEventListener("message", ({ data }) => {
    if (data?.what === "how") { if (worker) tell({ what: online ? "online" : "offline" }); return; }
    if (data?.what === "kept" || data?.what === "released") addresses = null;
    if (data?.what === "online" || data?.what === "offline") online = data.what === "online";
    if (data?.what === "queued") later();
    here(data);
  });

  // ---- the browser's own storage
  let opened = null;
  function open() {
    opened ||= new Promise((resolve, reject) => {
      const ask = indexedDB.open(NAME, 1);
      ask.onupgradeneeded = () => {
        const db = ask.result, sends = db.createObjectStore("sends", { keyPath: "n", autoIncrement: true });
        sends.createIndex("id", "id");
        sends.createIndex("key", "key");
        db.createObjectStore("answers", { keyPath: "key" });
        db.createObjectStore("files", { keyPath: "key" });
        db.createObjectStore("pieces", { keyPath: ["key", "n"] });
      };
      ask.onsuccess = () => {
        const db = ask.result;
        db.onversionchange = () => { db.close(); opened = null; };
        db.onclose = () => { opened = null; };
        resolve(db);
      };
      ask.onerror = () => { opened = null; reject(ask.error); };
    });
    return opened;
  }
  const done = (request) => new Promise((resolve, reject) => { request.onsuccess = () => resolve(request.result); request.onerror = () => reject(request.error); });
  // Resolves when the change is on the disk, not when it was asked for.
  async function tx(stores, mode, run) {
    const db = await open();
    return new Promise((resolve, reject) => {
      let t, out;
      try { t = db.transaction(stores, mode, { durability: "strict" }); } catch (error) { opened = null; reject(error); return; }
      t.oncomplete = () => resolve(out);
      t.onabort = () => reject(t.error || new Error("aborted"));
      Promise.resolve(run(...stores.map((s) => t.objectStore(s)))).then((value) => { out = value; }, (error) => { try { t.abort(); } catch { /* already over */ } reject(error); });
    });
  }
  const get = (store, key) => tx([store], "readonly", (s) => done(s.get(key)));
  const put = (store, row) => tx([store], "readwrite", (s) => done(s.put(row)));
  const last = (key) => get("answers", key);                      // what `read` kept, without asking anybody: {data, at} or nothing

  // ---- reading: the network first, and what was kept when it does not answer or takes too long
  async function read(key, ask, { patience = PATIENCE_MS } = {}) {
    const kept = await get("answers", key).catch(() => null);
    const asked = Promise.resolve().then(ask).then((data) => {
      reached(true);
      if (data !== undefined) put("answers", { key, data, at: Date.now() }).catch(() => {});
      return { data, at: Date.now(), kept: false };
    });
    if (!kept) return asked;
    const old = { data: kept.data, at: kept.at, kept: true };
    try {
      const first = await Promise.race([asked, pause(patience).then(() => null)]);
      if (first) return first;
      asked.then((now) => tell({ what: "refreshed", key, at: now.at }), () => {});
      return old;
    } catch (error) {
      if (error?.status >= 400 && !AWAY.has(error.status)) throw error;          // it answered: the thing is gone or is not yours
      reached(false);
      return old;
    }
  }

  // ---- sending: now, or in order when the connection is back
  const copy = async (blob) => new Blob([await blob.arrayBuffer()], { type: blob.type });               // the original may vanish from the phone
  async function pack(body) {
    if (body === undefined || body === null) return {};
    if (typeof body === "string") return { text: body, type: "text/plain;charset=utf-8" };
    if (body instanceof URLSearchParams) return { text: String(body), type: "application/x-www-form-urlencoded" };
    if (body instanceof FormData) {
      const form = [];
      for (const [name, value] of body) form.push(typeof value === "string" ? [name, value] : [name, { blob: await copy(value), file: value.name || "" }]);
      return { form };
    }
    if (body instanceof Blob) return { blob: await copy(body), type: body.type || "application/octet-stream" };
    if (body instanceof ArrayBuffer || ArrayBuffer.isView(body)) return { blob: new Blob([body]), type: "application/octet-stream" };
    return { text: JSON.stringify(body), type: "application/json" };
  }
  function unpack(row) {
    if (row.form) {
      const form = new FormData();
      for (const [name, value] of row.form) if (typeof value === "string") form.append(name, value); else form.append(name, value.blob, value.file || "file");
      return form;
    }
    return row.text ?? row.blob;
  }
  const weight = (row) => row.blob?.size || row.text?.length || (row.form || []).reduce((n, [, v]) => n + (v.blob?.size || v.length || 0), 0);
  const shown = ({ id, key, url, method, title, at, tries, error, status }) => ({ id, key, url, method, title, at, tries, error: error || "", status: status || 0 });

  async function deliver(row, ms = 60000) {
    const stop = new AbortController(), clock = setTimeout(() => stop.abort(), ms + weight(row) / 20);              // 20 KB a second at worst
    try {
      const response = await fetch(row.url, {
        method: row.method, body: unpack(row), signal: stop.signal, cache: "no-store", credentials: "same-origin",
        headers: { ...row.headers, ...(row.type ? { "Content-Type": row.type } : {}), "X-Hoard-Once": row.id, "X-Hoard-Did-At": new Date(row.at).toISOString() },
      });
      const text = await response.text();
      let data = text;
      try { data = JSON.parse(text); } catch { /* not every answer is JSON */ }
      const away = AWAY.has(response.status);
      reached(!away);
      return { ok: response.ok, away, status: response.status, data };
    } catch {
      reached(false);
      return { ok: false, away: true, status: 0, data: null };
    } finally { clearTimeout(clock); }
  }
  function said({ data, status }) {
    const own = data?.error ?? data?.detail ?? data?.message, es = /^es/.test(self.document?.documentElement.lang || self.navigator?.language || "");
    const text = typeof own === "string" ? own : own?.message || (es ? own?.es : own?.en);
    return text || "HTTP " + status;
  }
  const rows = () => tx(["sends"], "readonly", (s) => done(s.getAll()));
  async function enqueue(row) {
    try {
      await tx(["sends"], "readwrite", async (s) => {
        if (row.key) for (const n of await done(s.index("key").getAllKeys(row.key))) s.delete(n);
        return done(s.add(row));
      });
    } catch (error) {
      return { ok: false, status: 0, data: null, error: error?.name === "QuotaExceededError" ? "space" : "storage" };
    }
    tell({ what: "queued", ...shown(row) });
    void wake();
    return { ok: true, queued: true, id: row.id };
  }
  const answer = (out) => ({ ok: out.ok, status: out.status, data: out.data, ...(out.ok ? {} : { error: said(out) }) });
  // Who asks waits some seconds, not until the line gives up. `first`: a photo or a recording is kept before it leaves, so closing the page half way loses nothing.
  async function post(row, first = false) {
    if (!first && !(await rows().catch(() => [])).some((r) => !r.error)) {
      const out = await deliver(row, 8000);
      return out.away ? enqueue(row) : answer(out);
    }
    const kept = await enqueue(row);                              // the earlier ones go first
    if (!kept.queued) return first ? answer(await deliver(row)) : kept;
    const mine = (await Promise.race([flush(), pause(8000)]))?.answers.get(row.id);
    return mine ? answer(mine) : kept;
  }
  async function send(url, { method = "POST", body, key = "", title = "", headers = {}, first = false } = {}) {
    const target = new URL(url, self.location.href), own = target.origin === self.location.origin;
    return post({ id: newId(), key, title, url: own ? target.pathname + target.search : target.href, method,
      at: Date.now(), tries: 0, error: "", headers: { "X-Hoard-Request": "1", ...headers }, ...await pack(body) }, first);
  }

  let clock = 0, wait = 0;
  function later() {                                              // `online` is not to be trusted: ask now and then while somebody looks
    if (worker || clock) return;
    wait = Math.min(300000, wait ? wait * 2 : 10000);
    clock = setTimeout(() => { clock = 0; if (document.visibilityState !== "hidden") void flush(); }, wait);
  }
  const amend = (n, edit) => tx(["sends"], "readwrite", async (s) => { const row = await done(s.get(n)); if (row) { edit(row); s.put(row); } });
  async function round(answers) {
    for (const { n } of (await rows()).filter((r) => !r.error)) {
      const row = await get("sends", n);                          // it may have been replaced or dropped meanwhile
      if (!row || row.error) continue;
      const out = await deliver(row);
      if (out.away) { await amend(n, (r) => { r.tries += 1; }); return false; }
      answers.set(row.id, out);
      if (out.ok) {
        await tx(["sends"], "readwrite", (s) => done(s.delete(n)));
        tell({ what: "sent", ...shown(row), status: out.status, data: out.data });
      } else {                                                    // refused: it stays aside with the reason and does not hold the rest
        await amend(n, (r) => Object.assign(r, { tries: r.tries + 1, error: said(out), status: out.status }));
        tell({ what: "failed", ...shown(row), error: said(out), status: out.status });
      }
    }
    return true;
  }
  // One at a time between the page, other tabs and the worker: the rest wait for their turn, and find what is left.
  let turn = null;
  function flush() {
    const run = async () => {
      const answers = new Map();
      let through = true;
      try {
        while (through && (await rows()).some((r) => !r.error)) through = await round(answers);
        if (through) wait = 0; else later();
        return { ok: through, sent: [...answers.values()].filter((a) => a.ok).length, answers };
      } finally { turn = null; }                                  // a send that is kept from here on asks for another turn
    };
    return turn ||= self.navigator?.locks ? self.navigator.locks.request(NAME + "-send", run) : run();
  }
  const one = (id, edit) => tx(["sends"], "readwrite", async (s) => { const row = await done(s.index("id").get(id)); if (row) await edit(s, row); return !!row; });
  const drop = (id) => one(id, (s, row) => done(s.delete(row.n))).then((was) => { if (was) tell({ what: "dropped", id }); return was; });
  const retry = (id) => one(id, (s, row) => { row.error = ""; row.status = 0; return done(s.put(row)); }).then((was) => was ? flush().then((out) => !!out.answers?.get(id)?.ok) : false);
  const waiting = () => rows().then((all) => all.map(shown));
  async function wake() {                                         // the system wakes the worker when there is a network, also with the page closed
    later();
    try { await (worker ? self.registration : await self.navigator.serviceWorker?.getRegistration())?.sync?.register(NAME); } catch { /* not in this browser */ }
  }

  // ---- files kept to be used without a connection
  async function space() {
    const { quota = 0, usage = 0 } = await self.navigator?.storage?.estimate?.().catch(() => null) || {};
    return { free: quota ? Math.max(0, quota - usage) : null, used: usage, persisted: await self.navigator?.storage?.persisted?.().catch(() => false) || false };
  }
  const span = (key) => IDBKeyRange.bound([key, 0], [key, Infinity]);
  const pieces = (key) => tx(["pieces"], "readonly", (s) => done(s.getAll(span(key))));
  const forget = (key) => tx(["files", "pieces"], "readwrite", (files, parts) => { parts.delete(span(key)); return done(files.delete(key)); });
  const busy = new Map();
  function keep(key, url, options = {}) {                         // two calls for the same file share one download
    if (!busy.has(key)) {
      const run = () => bring(key, url, options);
      busy.set(key, (self.navigator?.locks ? self.navigator.locks.request(`${NAME}-file-${key}`, run) : run()).finally(() => busy.delete(key)));
    }
    return busy.get(key);
  }
  async function bring(key, url, { revision = "", bytes = 0, meta = null, progress = null, signal = null } = {}) {
    let file = await get("files", key);
    if (file && file.revision !== revision) { await forget(key); file = null; }
    if (file?.whole) { if (meta) await put("files", { ...file, meta }); return { ok: true, bytes: file.bytes }; }
    file ||= { key, url, revision, type: "", bytes: 0, have: 0, n: 0, etag: "", whole: false, meta, at: Date.now() };
    const { free } = await space(), missing = () => Math.max(0, (file.bytes || bytes) - file.have);
    const full = async () => ({ ok: false, reason: "space", need: missing(), free: (await space()).free, have: file.have });
    if (bytes && free !== null && free < (bytes - file.have) * 1.03) return full();
    if (!worker) await self.navigator?.storage?.persist?.().catch(() => false);
    let reader = null, bag = [], held = 0;
    const store = async () => {
      if (!held) return;
      const next = { ...file, have: file.have + held, n: file.n + 1 }, blob = new Blob(bag);
      await tx(["files", "pieces"], "readwrite", (files, parts) => { parts.put({ key, n: file.n, blob }); return done(files.put(next)); });
      file = next; bag = []; held = 0;
      progress?.(file.have, file.bytes);
      tell({ what: "progress", key, have: file.have, of: file.bytes });
    };
    try {
      const response = await fetch(url, { cache: "no-store", credentials: "same-origin", signal,
        headers: file.have ? { Range: `bytes=${file.have}-`, ...(file.etag ? { "If-Range": file.etag } : {}) } : {} });
      if (!(response.status === 416 && file.have && file.have === file.bytes)) {                  // 416: the cut came right after the last byte
        if (!response.ok) return { ok: false, reason: AWAY.has(response.status) ? "network" : "refused", status: response.status, have: file.have };
        if (file.have && response.status !== 206) { await forget(key); file = { ...file, have: 0, n: 0 }; }              // it changed, or this server starts over
        const total = Number((response.headers.get("content-range") || "").split("/")[1]) || (response.status === 206 ? 0 : Number(response.headers.get("content-length"))) || bytes;
        file = { ...file, url, meta, type: response.headers.get("content-type") || file.type, bytes: total, etag: response.headers.get("etag") || "" };
        reader = response.body.getReader();
        for (;;) {
          const { done: end, value } = await reader.read();
          if (end) break;
          bag.push(value); held += value.byteLength;
          if (held >= PIECE) await store();
        }
        await store();
        if (response.status === 206 && file.bytes && file.have < file.bytes) return { ok: false, reason: "network", have: file.have };
      }
      file = { ...file, bytes: file.have, whole: true, at: Date.now() };
      await put("files", file);
      reached(true);
    } catch (error) {
      reader?.cancel().catch(() => {});
      if (error?.name === "QuotaExceededError") return full();
      try { await store(); } catch { return full(); }             // what had arrived is not asked for again
      return { ok: false, reason: error?.name === "AbortError" ? "stopped" : "network", have: file.have };
    }
    addresses = null;
    tell({ what: "kept", key, url, bytes: file.bytes });
    return { ok: true, bytes: file.bytes };
  }
  async function file(key) {
    const row = await get("files", key);
    return row?.whole ? new Blob((await pieces(key)).map((p) => p.blob), { type: row.type }) : null;
  }
  const urls = new Map();
  async function url(key) {
    const row = await get("files", key);
    if (!row?.whole) return null;
    const mark = row.revision + "|" + row.at;
    if (urls.get(key)?.mark !== mark) {
      if (urls.has(key)) URL.revokeObjectURL(urls.get(key).url);
      urls.set(key, { mark, url: URL.createObjectURL(await file(key)) });
    }
    return urls.get(key).url;
  }
  async function release(key) {
    await forget(key);
    if (urls.has(key)) { URL.revokeObjectURL(urls.get(key).url); urls.delete(key); }
    addresses = null;
    tell({ what: "released", key });
  }
  const kept = () => tx(["files"], "readonly", (s) => done(s.getAll())).then((all) => all.map(({ n, etag, ...row }) => row));

  // ---- the service worker: the page asks as always and this answers when the network does not
  const json = (body, status, headers = {}) => new Response([204, 205, 304].includes(status) ? null : JSON.stringify(body), { status, headers: { "Content-Type": "application/json", "Cache-Control": "no-store", ...headers } });
  function serve({ mark = "0", prefix = "hoard", shell = ["/"], reads = [], sends = [], share = null, patience = PATIENCE_MS, most = 600 } = {}) {
    const PAGES = `${prefix}-${mark}`, DATA = `${prefix}-data-1`, any = (list) => list.map((p) => new RegExp(`^(?:${p})$`));
    const asks = any(reads), gives = any(sends), matches = (list, path) => list.some((p) => p.test(path));
    async function remember(name, key, response) {
      const headers = new Headers(response.headers), body = await response.blob(), cache = await caches.open(name);
      for (const h of ["content-encoding", "content-length", "transfer-encoding", "set-cookie"]) headers.delete(h);     // the body kept is already open
      headers.set("X-Hoard-Kept", String(Date.now()));
      await cache.put(key, new Response(body, { status: response.status, headers }));
      if (name === DATA && Math.random() < .03) { const keys = await cache.keys(); for (const k of keys.slice(0, Math.max(0, keys.length - most))) await cache.delete(k); }
    }
    // One answer that does not come is enough: the rest of the page does not wait for the same silence again, layer after layer.
    let silent = 0;
    // A page that says it is the build this worker keeps does not ask again for each of its files.
    const built = mark.split("-")[0]; let same = false;
    // A page of another build wants its own files: the kept ones are only for a network that is gone, and what comes is for the next worker to keep.
    let other = false;
    async function fresh(event, name, key, otherwise) {
      const old = await caches.open(name).then((c) => c.match(key)), page = event.request.mode === "navigate";
      let late = false;
      const asked = fetch(event.request).then((response) => {
        silent = 0;
        const says = page && response.headers.get("X-Hoard-Build"), newer = page ? !!says && says !== built : other;
        if (page && !late) { same = says === built; other = newer; }
        reached(!AWAY.has(response.status));
        if (response.status === 200 && !response.redirected && !(newer && name === PAGES)) {     // the page has its answer while the copy is kept
          const kept = remember(name, key, response.clone()).catch(() => {});
          try { event.waitUntil(kept); } catch { /* too late to ask for more time */ }
        }
        return response;
      });
      if (!old) return asked.catch(() => { reached(false); return otherwise(); });
      try {
        const first = await Promise.race([asked, pause(other && !page && name === PAGES ? NEW_BUILD_MS : Date.now() < silent ? 0 : patience).then(() => null)]);
        if (first && !AWAY.has(first.status)) return first;
        if (!first) silent = Date.now() + 8000;
        asked.catch(() => {});
      } catch { reached(false); }
      if (page) { late = true; same = true; other = false; }       // the page that was kept, with the files that were kept
      return old;
    }
    async function piece(request) {                               // a file kept on purpose, with jumps inside it
      addresses ||= new Map((await kept()).filter((f) => f.whole).map((f) => [new URL(f.url, self.location.href).href, f.key]));
      const key = addresses.get(request.url), whole = key && await file(key);
      if (!whole) return null;
      const m = /^bytes=(\d*)-(\d*)$/.exec(request.headers.get("range") || ""), size = whole.size, base = { "Content-Type": whole.type, "Accept-Ranges": "bytes" };
      if (!m || !m[1] && !m[2]) return new Response(whole, { headers: { ...base, "Content-Length": String(size) } });
      const from = m[1] ? Number(m[1]) : Math.max(0, size - Number(m[2])), to = m[1] && m[2] ? Math.min(size - 1, Number(m[2])) : size - 1;
      if (from >= size) return new Response(null, { status: 416, headers: { "Content-Range": `bytes */${size}` } });
      return new Response(whole.slice(from, to + 1, whole.type), { status: 206, headers: { ...base, "Content-Length": String(to - from + 1), "Content-Range": `bytes ${from}-${to}/${size}` } });
    }
    // A page with everything it loads, also what its modules import: half a page is of no use without a network.
    async function gather(pages) {
      const cache = await caches.open(PAGES), seen = new Set(pages), queue = [...pages];
      const bring = async (part) => {
        const stop = new AbortController(), clock = setTimeout(() => stop.abort(), 30000);          // one file that does not come does not hold the rest
        const response = await fetch(part, { cache: "no-cache", signal: stop.signal }), kind = response.headers.get("content-type") || "";
        if (!response.ok || response.redirected || /event-stream/.test(kind)) { stop.abort(); return; }
        const body = await response.blob();
        clearTimeout(clock);
        await cache.put(part, new Response(body, { headers: { "Content-Type": kind } }));
        if (!/html|javascript|css/.test(kind)) return;
        const text = await body.text(), script = /javascript/.test(kind);
        const found = [...script ? [] : text.matchAll(/url\(["']?([^"')]+?\.(?:css|png|svg|webp|woff2)(?:\?[^"')]*)?)["']?\)/g),
          ...!/html/.test(kind) ? [] : text.matchAll(/(?:src|href)="([^"#]+?\.(?:js|mjs|css|png|svg|ico|webp|woff2|webmanifest)(?:\?[^"]*)?)"/g),
          ...!script && !/html/.test(kind) ? [] : text.matchAll(/(?:\bfrom|\bimport)\s*\(?\s*["']((?:\/|\.\.?\/)[^"']+?\.m?js(?:\?[^"']*)?)["']/g)];
        for (const [, name] of found) {
          const next = new URL(name.replace(/&amp;/g, "&"), new URL(part, self.location.href));
          if (next.origin !== self.location.origin || seen.has(next.pathname + next.search) || seen.size > 400) continue;
          seen.add(next.pathname + next.search);
          queue.push(next.pathname + next.search);
        }
      };
      while (queue.length) await Promise.allSettled(queue.splice(0, 12).map(bring));
    }
    self.addEventListener("install", (event) => event.waitUntil(gather([...shell, "/api/family/theme.css"]).then(() => self.skipWaiting())));
    self.addEventListener("activate", (event) => event.waitUntil((async () => {
      for (const name of await caches.keys()) if (name.startsWith(prefix + "-") && name !== PAGES && name !== DATA) await caches.delete(name);
      await self.clients.claim();
    })()));
    self.addEventListener("fetch", (event) => {
      const { request } = event, target = new URL(request.url), path = target.pathname, whole = path + target.search;
      if (target.origin !== self.location.origin || request.headers.has("X-Hoard-Once")) return;       // the last ones are already on their way
      if (request.method !== "GET") {
        if (share && request.method === "POST" && path === share.at) event.respondWith(shared(request, event));
        else if (matches(gives, path)) event.respondWith(outgoing(request, whole));
        return;
      }
      if (/event-stream/.test(request.headers.get("accept") || "")) return;
      const nothing = () => Response.error();
      if (request.mode === "navigate") {
        if (!path.startsWith("/api/")) event.respondWith(fresh(event, PAGES, path, async () => await caches.match(shell[0]) || nothing()));
      } else if (request.headers.has("range") || ["audio", "video"].includes(request.destination)) {
        event.respondWith(piece(request).catch(() => null).then((own) => own || fetch(request)));
      } else if (matches(asks, path)) {
        event.respondWith(fresh(event, DATA, whole, () => json({ ok: false, error: "offline", code: "offline" }, 503)));
      } else if (!path.startsWith("/api/") || /^\/api\/family\/([\w-]+\.js|theme\.css|fonts\/.+)$/.test(path)) {
        const steady = /^\/assets\/|^\/api\/family\/fonts\//.test(path) || target.searchParams.has("v");       // its name changes with it
        event.respondWith(steady || same ? caches.open(PAGES).then((c) => c.match(whole)).then((own) => own || fresh(event, PAGES, whole, nothing)) : fresh(event, PAGES, whole, nothing));
      }
    });
    async function outgoing(request, whole) {
      const headers = Object.fromEntries([...request.headers].filter(([h]) => !["content-type", "content-length"].includes(h)));
      const out = await post({ id: newId(), key: "", title: "", url: whole, method: request.method, at: Date.now(), tries: 0, error: "", headers,
        type: request.headers.get("content-type") || "", blob: await request.blob() });
      if (out.queued) return json(out, 202);
      if (!out.status) return json({ ok: false, error: out.error, code: out.error }, 507);
      return typeof out.data === "string" ? new Response(out.data || null, { status: out.status }) : json(out.data, out.status);
    }
    async function shared(request, event) {                       // what the phone shares: to the app if it takes it now, and if not it is kept
      const copy = request.clone();
      try {
        const response = await fetch(request);
        if (response.ok || response.type === "opaqueredirect" || response.redirected) return response;
      } catch { reached(false); }
      const form = await copy.formData();
      await enqueue({ id: newId(), key: "", title: String(form.get("title") || ""), url: share.to, method: "POST", at: Date.now(), tries: 0, error: "", headers: { "X-Hoard-Request": "1" }, ...await pack(form) });
      event.waitUntil(flush());
      return Response.redirect(share.then || "/", 303);
    }
    self.addEventListener("sync", (event) => { if (event.tag === NAME) event.waitUntil(flush().then((out) => { if (!out.ok) throw new Error("still away"); })); });
    self.addEventListener("message", (event) => { if (event.data === "flush") event.waitUntil(flush()); });
  }

  async function register({ url: script = "/sw.js", scope = "/" } = {}) {
    if (!self.navigator?.serviceWorker) return null;
    try { return await self.navigator.serviceWorker.register(script, { scope }); } catch { return null; }
  }
  if (!worker) {
    const start = () => rows().then((all) => { if (all.some((r) => !r.error)) void flush(); }, () => {});
    self.addEventListener("online", () => { wait = 0; reached(true); void start(); });
    self.addEventListener("offline", () => reached(false));
    document.addEventListener("visibilitychange", () => { if (document.visibilityState === "visible") void start(); });
    void start();
    channel?.postMessage({ what: "how" });                        // the worker that has just served this page knows
  }
  self.hoardOffline = { read, last, send, waiting, flush, drop, retry, keep, url, file, kept, release, space, register, serve, get online() { return online; } };
})(self);
