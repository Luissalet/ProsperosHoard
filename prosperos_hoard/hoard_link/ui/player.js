// player.js: long listening, the same in every app. `import '/api/family/player.js'` (docs/commons/player.md).
//
//   <hoard-player id="player"></hoard-player>             the controls: a bar, tall on a phone
//   <hoard-player-text for="player"></hoard-player-text>  the words, with the sentence that sounds lit, and a tap to go there
//
//   player.load({ id, title, by, src, seconds, chapters: [{at, title}], lines: [{at, to, text, who, paragraph, kind, refs}],
//                 skipped: [{before, label, text}], marks: [{line}], key }, { at, until, play })
//   player.queue = [{ id, title }]; player.resolve = async (item) => track      what comes next, and how to get it
//   play() pause() toggle() seek(s) jump(line) paragraph(±1) chapter(±1) skip(s) next() previous() mark() sleep(minutes | 'chapter' | 'end' | 0)
//   time, playing, track, line, rate
//
// Events on the player: hoard-player-time {id, at, playing} every few seconds, when it stops and when the page goes away;
// hoard-player-line {id, line}; hoard-player-mark {id, at, line, text}; hoard-player-end {id, whole}; hoard-player-change {id}.
// A track without `src` is played sentence by sentence while it is being prepared: `clip: async (line) => ({url, pause}) | null`.
// With /api/family/offline.js in the page, what is kept under `key` plays without a network. The phone's lock screen and the
// buttons of the headphones work through Media Session. No dependencies: it takes the
// colours and the letter of the page (from the gestures when they are there, from hoard-theme.css, or from the text around it).

const doc = document;
const SAVE_MS = 5000;
export const RATES = [0.8, 0.9, 1, 1.1, 1.2, 1.3, 1.5, 1.75, 2, 2.5];
const SLEEPS = [10, 20, 30, 45, 60];
const TEXT = {
  es: { play: 'Escuchar', pause: 'Pausa', back: 'Atrás 15 segundos', forth: 'Adelante 30 segundos', before: 'Párrafo anterior', after: 'Párrafo siguiente', speed: 'Velocidad', sleep: 'Apagar sola',
    chapters: 'Capítulos', mark: 'Marcar', markTitle: 'Guardar la frase que suena', position: 'Posición', minutes: (n) => `En ${n} minutos`, sleepChapter: 'Al acabar el capítulo', sleepEnd: 'Al acabar esta',
    sleepOff: 'No apagar', sleepLeft: (t) => `Se apaga en ${t}`, slept: (t) => `Se apagó sola. Volver a ${t}`, follow: 'Ir a donde suena', waiting: 'Preparando', offline: 'Guardado en este dispositivo', cannot: 'No se puede reproducir',
    left: (t) => `Quedan ${t}`, inText: 'En el texto', notRead: 'No se lee', earbuds: 'Botón «anterior» de los auriculares', earMark: 'Marca la frase', earBack: 'Vuelve atrás' },
  en: { play: 'Play', pause: 'Pause', back: 'Back 15 seconds', forth: 'Forward 30 seconds', before: 'Previous paragraph', after: 'Next paragraph', speed: 'Speed', sleep: 'Turn off by itself',
    chapters: 'Chapters', mark: 'Mark', markTitle: 'Keep the sentence that sounds', position: 'Position', minutes: (n) => `In ${n} minutes`, sleepChapter: 'At the end of the chapter', sleepEnd: 'At the end of this one',
    sleepOff: 'Keep playing', sleepLeft: (t) => `Turns off in ${t}`, slept: (t) => `It turned off by itself. Go back to ${t}`, follow: 'Go to what sounds', waiting: 'Preparing', offline: 'Kept on this device', cannot: 'It cannot be played',
    left: (t) => `${t} left`, inText: 'In the text', notRead: 'Not read', earbuds: '“Previous” button of the headphones', earMark: 'Marks the sentence', earBack: 'Goes back' },
};
const lang = () => ((doc.documentElement.lang || navigator.language || 'es').toLowerCase().startsWith('es') ? 'es' : 'en');
const t = (key, ...args) => { const v = TEXT[lang()][key]; return typeof v === 'function' ? v(...args) : v; };
export const clock = (s) => { const n = Math.max(0, Math.round(Number(s) || 0)); const h = Math.floor(n / 3600); const m = Math.floor(n / 60) % 60; const x = String(n % 60).padStart(2, '0'); return h ? `${h}:${String(m).padStart(2, '0')}:${x}` : `${m}:${x}`; };
const store = { get: (k, d) => { try { return localStorage.getItem('hoard.player.' + k) ?? d; } catch { return d; } }, set: (k, v) => { try { localStorage.setItem('hoard.player.' + k, v); } catch { /* private window */ } } };
const calm = () => matchMedia('(prefers-reduced-motion: reduce)').matches;

function el(spec, props, ...children) {
  const [tag, ...classes] = spec.split('.'); const node = doc.createElement(tag || 'div'); if (classes.length) node.className = classes.join(' ');
  for (const [k, v] of Object.entries(props || {})) { if (v === null || v === undefined || v === false) continue; if (k.startsWith('on')) node.addEventListener(k.slice(2), v); else if (k in node && typeof v !== 'string') node[k] = v; else node.setAttribute(k, v === true ? '' : v); }
  node.append(...children.flat().filter((c) => c !== null && c !== undefined && c !== false)); return node;
}
const PATHS = {
  play: 'M5 3.2v9.6l7.6-4.8z', pause: 'M5 3.5v9M11 3.5v9', before: 'M3.5 3.5v9M12.5 3.8 6.5 8l6 4.2z', after: 'M12.5 3.5v9M3.5 3.8 9.5 8l-6 4.2z',
  back: 'M8 3.2a5 5 0 1 1-4.7 3.3M3 2.8v3.8h3.8', forth: 'M8 3.2a5 5 0 1 0 4.7 3.3M13 2.8v3.8H9.2', mark: 'M4.5 2.8h7v10.4L8 10.4l-3.5 2.8z', sleep: 'M12.6 9.7A5.2 5.2 0 0 1 6.3 3.4a5.2 5.2 0 1 0 6.3 6.3z', list: 'M3 4.5h10M3 8h10M3 11.5h6',
};
function icon(name) {
  const svg = doc.createElementNS('http://www.w3.org/2000/svg', 'svg'); svg.setAttribute('viewBox', '0 0 16 16'); svg.setAttribute('class', 'h-ic'); svg.setAttribute('aria-hidden', 'true');
  const p = doc.createElementNS('http://www.w3.org/2000/svg', 'path'); p.setAttribute('d', PATHS[name]); svg.append(p); if (name === 'play') svg.style.fill = 'currentColor'; return svg;
}
const HOLDS = ':is(.hp,.hp-menu,.hpt-go)';     // our pieces live among the page's own: nothing here may reach the rest of it
const CSS = `
:where(:root){--hoard-tinta:var(--hoard-text,currentColor);--hoard-tinta-2:var(--hoard-text-muted,color-mix(in srgb,currentColor 80%,transparent));--hoard-tinta-3:var(--hoard-text-dim,color-mix(in srgb,currentColor 66%,transparent));--hoard-tinta-off:color-mix(in srgb,currentColor 42%,transparent);
  --hoard-pozo:var(--hoard-sunken,color-mix(in srgb,currentColor 16%,transparent));--hoard-campo:var(--hoard-sunken,transparent);--hoard-tecla:var(--hoard-elevated,color-mix(in srgb,currentColor 7%,transparent));--hoard-tecla-alta:var(--hoard-hover,color-mix(in srgb,currentColor 13%,transparent));--hoard-panel:var(--hoard-surface,Canvas);
  --hoard-borde:var(--hoard-border,color-mix(in srgb,currentColor 26%,transparent));--hoard-linea-suave:var(--hoard-border,color-mix(in srgb,currentColor 18%,transparent));--hoard-pasar:color-mix(in srgb,currentColor 8%,transparent);--hoard-elegido:color-mix(in srgb,currentColor 13%,transparent);
  --hoard-acento:var(--hoard-accent,Highlight);--hoard-sobre-acento:var(--hoard-accent-ink,HighlightText);--hoard-acento-velo:var(--hoard-accent-soft,color-mix(in srgb,Highlight 22%,transparent));--hoard-r2:var(--hoard-radius-sm,6px);--hoard-r4:var(--hoard-radius,8px);
  --hoard-sans:var(--hoard-font-sans,inherit);--hoard-serif:Charter,Georgia,"Noto Serif",serif;--hoard-f0:12px;--hoard-f1:13px;--hoard-f2:14px;--hoard-alto:30px;--hoard-s3:0 0 0 1px var(--hoard-borde),0 10px 30px rgba(0,0,0,.3)}
@media (pointer:coarse),(max-width:760px){:where(:root){--hoard-alto:40px}}
${HOLDS},${HOLDS} :is(button,select){box-sizing:border-box;font-family:var(--hoard-sans);font-size:var(--hoard-f2)}
${HOLDS} .h-btn{display:inline-flex;align-items:center;justify-content:center;gap:6px;height:var(--hoard-alto);min-height:0;margin:0;padding:0 11px;border:1px solid var(--hoard-borde);border-radius:var(--hoard-r2);background:var(--hoard-tecla);color:var(--hoard-tinta);font-weight:500;line-height:1;white-space:nowrap;cursor:pointer;box-shadow:none}
${HOLDS} .h-btn:hover{background:var(--hoard-tecla-alta)}${HOLDS} .h-btn-i{width:var(--hoard-alto);padding:0}${HOLDS} .h-btn-0{border-color:transparent;background:none;color:var(--hoard-tinta-2)}${HOLDS} .h-btn-0:hover{background:var(--hoard-pasar);color:var(--hoard-tinta)}
${HOLDS} .h-btn-0[aria-pressed=true]{background:var(--hoard-elegido);color:var(--hoard-tinta)}${HOLDS} .h-btn-1,${HOLDS} .h-btn-1:hover{background:var(--hoard-acento);border-color:transparent;color:var(--hoard-sobre-acento)}${HOLDS} .h-btn[disabled],${HOLDS} .h-btn[disabled]:hover{color:var(--hoard-tinta-off);background:none;border-color:transparent;cursor:default}
${HOLDS} [hidden]{display:none!important}${HOLDS} :is(button,select,input):focus-visible{outline:2px solid var(--hoard-acento);outline-offset:1px}${HOLDS} .h-ic{width:16px;height:16px;flex:none;fill:none;stroke:currentColor;stroke-width:1.35;stroke-linecap:round;stroke-linejoin:round}
.hp .h-sel{height:var(--hoard-alto);width:auto;min-height:0;margin:0;padding:0 6px;border:1px solid var(--hoard-borde);border-radius:var(--hoard-r2);background:var(--hoard-campo);color:var(--hoard-tinta)}.hp .h-sel option{background:var(--hoard-panel);color:var(--hoard-tinta)}
.hp .h-des{appearance:none;height:16px;margin:0;padding:0;border:0;background:none;cursor:pointer}.hp .h-des::-webkit-slider-runnable-track{height:3px;border-radius:2px}.hp .h-des::-moz-range-track{height:3px;border-radius:2px;background:var(--hoard-pozo)}
.hp .h-des::-webkit-slider-thumb{appearance:none;width:12px;height:12px;margin-top:-4.5px;border:0;border-radius:50%;background:var(--hoard-acento)}.hp .h-des::-moz-range-thumb{width:12px;height:12px;border:0;border-radius:50%;background:var(--hoard-acento)}.hp .h-des[disabled]{cursor:default;opacity:.5}
.hp-menu,.hpt-go .h-suelto{border-radius:var(--hoard-r4);background:var(--hoard-panel);color:var(--hoard-tinta);box-shadow:var(--hoard-s3)}.hpt-go .h-suelto{border-color:transparent}.hp-menu{padding:4px}
.hp-menu .h-fila{display:flex;align-items:center;gap:8px;height:var(--hoard-alto);margin:0;padding:0 8px;border:0;border-radius:var(--hoard-r2);background:none;color:var(--hoard-tinta);text-align:left;cursor:pointer}.hp-menu .h-fila:hover{background:var(--hoard-pasar)}.hp-menu .h-fila[aria-checked=true]{background:var(--hoard-elegido)}
.hp-menu .h-crece{flex:1;min-width:0;overflow:hidden;text-overflow:ellipsis;white-space:nowrap}.hp-menu small{color:var(--hoard-tinta-3);font-size:var(--hoard-f0)}
hoard-player{display:block}hoard-player[hidden]{display:none}
.hp{display:grid;grid-template-columns:auto minmax(120px,1fr) auto;align-items:center;gap:2px 12px;padding:6px 12px;min-height:44px}
.hp-main,.hp-more{display:flex;align-items:center;gap:4px}
.hp-seek{display:flex;align-items:center;gap:10px;min-width:0;color:var(--hoard-tinta-2);font-size:var(--hoard-f1)}
.hp-track{position:relative;flex:1;min-width:60px;display:flex;align-items:center}
.hp-track input{width:100%;position:relative;z-index:1}.hp-track input::-webkit-slider-runnable-track{background:linear-gradient(90deg,var(--hoard-acento) calc(var(--v,0)*100%),transparent 0),var(--hoard-pozo)}
.hp-track input::-moz-range-progress{background:var(--hoard-acento);height:3px}
.hp-track i{position:absolute;top:50%;width:1px;height:9px;margin-top:-4.5px;background:var(--hoard-tinta-3);pointer-events:none}
.hp-now{grid-column:1/-1;display:flex;gap:12px;align-items:baseline;min-width:0;font-size:var(--hoard-f1);color:var(--hoard-tinta-2)}.hp-now:empty{display:none}
.hp-now b{font-weight:600;color:var(--hoard-tinta);white-space:nowrap;overflow:hidden;text-overflow:ellipsis;min-width:0}.hp-now span{white-space:nowrap;overflow:hidden;text-overflow:ellipsis}
.hp-note{grid-column:1/-1;display:flex;align-items:center;gap:8px;font-size:var(--hoard-f1)}.hp-note:empty{display:none}
.hp .hp-num{font-size:10px;font-weight:600;position:absolute;inset:0;display:grid;place-items:center;pointer-events:none}.hp .hp-skip{position:relative}.hp .hp-skip .h-ic{width:22px;height:22px;stroke-width:1.1}
.hp-play[data-wait] .h-ic{opacity:.45}
.hp-menu{position:absolute;z-index:80;min-width:220px;max-width:min(420px,calc(100vw - 16px));max-height:min(60vh,460px);overflow:auto}
.hp-menu .h-fila{width:100%}.hp-menu h4{margin:8px 8px 4px;font-size:var(--hoard-f0);font-weight:500;color:var(--hoard-tinta-3)}
@media (max-width:760px){
  .hp{grid-template-columns:1fr;gap:4px;padding:10px 14px calc(10px + env(safe-area-inset-bottom))}
  .hp-seek{order:1}.hp-main{order:2;justify-content:space-between;padding:0 4px}.hp-more{order:3;justify-content:space-between}.hp-now{order:0}.hp-note{order:4}
  .hp-main .h-btn{height:48px;min-width:48px}.hp-main .hp-play{height:56px;min-width:72px}.hp-main .h-ic{width:22px;height:22px}.hp-main .hp-skip .h-ic{width:28px;height:28px}
  .hp-track input{height:40px}.hp-more .h-btn,.hp-more select{height:40px;flex:1;justify-content:center}
}
hoard-player-text{display:block;position:relative;min-height:0}
.hpt{max-width:68ch;margin:0 auto;padding:20px 24px 40vh;font:400 16px/27px var(--hoard-serif);color:var(--hoard-tinta)}
.hpt>*{content-visibility:auto;contain-intrinsic-size:auto 90px}
.hpt p,.hpt blockquote{margin:0 0 14px}.hpt h3{font:600 19px/26px var(--hoard-serif);margin:26px 0 10px}.hpt>h3:first-child{margin-top:0}
.hpt blockquote{padding-left:14px;border-left:2px solid var(--hoard-linea-suave)}.hpt .item{padding-left:16px;margin-bottom:6px}.hpt .aside,.hpt .table{color:var(--hoard-tinta-2)}
.hpt span[data-i]{cursor:pointer;border-radius:2px;padding:1px 0;transition:background var(--hoard-t2,150ms)}
@media (hover:hover){.hpt span[data-i]:hover{background:var(--hoard-pasar)}}
.hpt span[data-i].on{background:var(--hoard-acento-velo);box-shadow:0 0 0 2px var(--hoard-acento-velo)}
.hpt span[data-i].marked{text-decoration:underline;text-decoration-color:var(--hoard-acento);text-decoration-thickness:2px;text-underline-offset:4px}
.hpt .who{display:block;font:500 var(--hoard-f1)/18px var(--hoard-sans);color:var(--hoard-tinta-3)}
.hpt .out{font:400 var(--hoard-f1)/18px var(--hoard-sans);color:var(--hoard-tinta-3);margin:0 0 10px;padding-left:10px;border-left:1px dashed var(--hoard-tinta-off);white-space:pre-line;max-height:9em;overflow:auto}
.hpt .out b{font-weight:500;color:var(--hoard-tinta-2);margin-right:8px}
.hpt .ref{display:block;margin:4px 0 6px;padding-left:10px;border-left:2px solid var(--hoard-linea-suave);font-size:14px;line-height:21px;color:var(--hoard-tinta-2)}
.hpt-go{position:sticky;bottom:12px;display:flex;justify-content:center;height:0;overflow:visible;z-index:2}.hpt-go .h-btn{transform:translateY(-100%)}
@media (max-width:760px){.hpt{padding:16px 18px 45vh;font-size:18px;line-height:30px}}
`;
function dress(root) {
  const home = root.head || root; if (home.querySelector?.('style[data-hoard-player]')) return;
  const style = el('style', { 'data-hoard-player': '' }); style.textContent = CSS; home.prepend(style);
}

class HoardPlayer extends HTMLElement {
  #audio = new Audio(); #track = null; #line = -1; #until = null; #saved = 0; #turn = 0; #waiting = false; #wanted = false; #gap = 0; #sleep = null; #slept = null; #ui = null; #menu = null; #kept = false; #over = false;
  queue = []; resolve = null;

  constructor() {
    super();
    const a = this.#audio; a.preload = 'auto'; a.preservesPitch = true; a.playbackRate = this.rate;
    a.addEventListener('timeupdate', () => this.#tick());
    a.addEventListener('play', () => this.#paint()); a.addEventListener('playing', () => this.#paint());
    a.addEventListener('pause', () => { if (!this.#clips && this.#wanted && !a.ended && !a.seeking && a.readyState > 2) { this.#wanted = false; this.#tell(true); } this.#paint(); });
    a.addEventListener('ended', () => this.#ended());
    a.addEventListener('error', () => { if (a.getAttribute('src') && this.#track) { this.#wanted = false; this.#note(t('cannot')); this.#paint(); } });
    a.addEventListener('loadedmetadata', () => { a.playbackRate = this.rate; this.#paint(); });
  }
  connectedCallback() { dress(this.getRootNode()); if (!this.#ui) this.#build(); this.#session(); addEventListener('pagehide', this.#away); doc.addEventListener('visibilitychange', this.#away); addEventListener('hoard-offline', this.#net); this.#paint(); }
  disconnectedCallback() { this.pause(); removeEventListener('pagehide', this.#away); doc.removeEventListener('visibilitychange', this.#away); removeEventListener('hoard-offline', this.#net); }
  #away = () => { if (doc.hidden || !doc.hasFocus()) this.#tell(true); };
  #net = () => this.#paint();

  // ---- what is playing
  get audio() { return this.#audio; }
  get track() { return this.#track; }
  get line() { return this.#line; }
  get playing() { return this.#wanted; }
  get #clips() { return Boolean(this.#track && !this.#track.src && this.#track.clip); }
  get time() { return this.#clips ? this.#track.lines[this.#line]?.at ?? 0 : this.#audio.currentTime || 0; }
  get seconds() { return this.#track?.seconds || (Number.isFinite(this.#audio.duration) ? this.#audio.duration : 0) || 0; }
  get rate() { return Math.min(4, Math.max(0.5, Number(store.get('rate', 1)) || 1)); }
  set rate(v) { store.set('rate', v); this.#audio.playbackRate = this.rate; this.#place(); this.#paint(); }

  async load(track, { at = track?.at || 0, until = null, play = false } = {}) {
    const turn = ++this.#turn; const same = this.#track && track && this.#track.id === track.id;
    if (this.#track && !same) this.#tell(true);
    this.#over = false; clearTimeout(this.#gap); this.#waiting = false; this.#until = until; this.#note('');
    if (!same) { this.#slept = null; }
    if (!track) { this.#wanted = false; this.#audio.pause(); this.#audio.removeAttribute('src'); this.#track = null; this.#line = -1; this.#draw(); return; }
    this.#track = { chapters: [], lines: [], ...track }; this.#wanted = play; this.#kept = false;
    if (track.src) {
      let src = null;
      if (track.key && window.hoardOffline) { try { src = await window.hoardOffline.url(track.key); } catch { src = null; } if (turn !== this.#turn) return; this.#kept = Boolean(src); }
      src = new URL(src || track.src, location.href).href;
      if (this.#audio.src !== src) this.#audio.src = src;
      this.#audio.currentTime = Math.max(0, Math.min(at, this.seconds ? this.seconds - 0.3 : at)); this.#audio.playbackRate = this.rate; this.#line = this.#lineAt(at);
      if (play) this.#start();
    } else { this.#audio.pause(); this.#audio.removeAttribute('src'); this.#line = Math.max(0, track.line || 0); if (play) this.#speak(this.#line); }
    this.#draw(); this.#session(); this.#fire('change', { id: this.#track.id });
  }
  /** New facts about the same track (its marks, its lines while it is being prepared) without stopping it. */
  update(facts) {
    if (!this.#track) return; const had = this.#track.src; const at = this.time; const line = this.#line; Object.assign(this.#track, facts);
    if (!had && facts.src) this.load({ ...this.#track }, { at: this.#track.lines[line]?.at ?? at, until: this.#until, play: this.#wanted });
    else { this.#draw(); if (this.#waiting) this.#speak(this.#line); }
  }
  play() {
    if (!this.#track) { const first = this.queue[0]; if (first) this.#open(first); return; }
    this.#wanted = true; this.#over = false;
    if (this.#clips) this.#speak(Math.max(0, this.#line));
    else { const end = this.#until ?? this.seconds; if (end && this.#audio.currentTime >= end - 0.4) this.#audio.currentTime = 0; this.#start(); }
    this.#paint();
  }
  #start() { this.#audio.play().catch((error) => { if (error.name !== 'AbortError') { this.#wanted = false; if (error.name !== 'NotAllowedError') this.#note(t('cannot')); this.#paint(); } }); }
  pause() { const was = this.#wanted; this.#wanted = this.#waiting = false; clearTimeout(this.#gap); this.#audio.pause(); if (was) this.#tell(true); this.#paint(); }
  toggle() { if (this.#wanted) this.pause(); else this.play(); }
  seek(seconds) {
    if (!this.#track) return;
    if (this.#clips) return this.jump(this.#lineAt(seconds)); this.#over = false;
    this.#audio.currentTime = Math.max(0, Math.min(seconds, this.seconds ? this.seconds - 0.2 : seconds)); this.#tick(true); this.#tell(true);
  }
  skip(seconds) { if (this.#clips) this.jump(this.#line + Math.sign(seconds)); else this.seek(this.time + seconds); }
  jump(index, play = this.#wanted) {
    const line = this.#track?.lines[index]; if (!line) return;
    if (this.#clips) { this.#wanted = play; if (play) this.#speak(index); else { this.#line = index; this.#paint(); this.#fire('line', { id: this.#track.id, line: index }); } return; }
    if (typeof line.at === 'number') { this.seek(line.at + 0.01); if (play && !this.#wanted) this.play(); }
  }
  paragraph(step) {
    const lines = this.#track?.lines || []; if (!lines.length) return this.skip(step * 30);
    const now = lines[Math.max(0, this.#line)]; const starts = lines.reduce((out, x, i) => { if (!i || x.paragraph !== lines[i - 1].paragraph) out.push(i); return out; }, []);
    const here = starts.findLastIndex((i) => i <= this.#line); const into = this.time - (lines[starts[here]]?.at ?? 0);
    const wanted = step < 0 && (into > 3 || this.#line > starts[here]) && now ? here : here + step; if (starts[wanted] !== undefined) this.jump(starts[wanted]); else if (step < 0) this.seek(0);
  }
  chapter(step) {
    const chapters = this.#track?.chapters || []; const now = chapters.findLastIndex((c) => c.at <= this.time + 0.05);
    if (step > 0) { if (chapters[now + 1]) this.seek(chapters[now + 1].at); else this.next(); return; }
    if (this.time - (chapters[now]?.at ?? 0) > 4 || now <= 0) this.seek(chapters[now]?.at ?? 0); else this.seek(chapters[now - 1].at);
  }
  mark() {
    if (!this.#track) return; const at = this.time; this.#fire('mark', { id: this.#track.id, at, line: this.#line, text: this.#track.lines[this.#line]?.text || '' });
  }
  async next() { const i = this.queue.findIndex((x) => x.id === this.#track?.id); const item = this.queue[i + 1]; if (item) await this.#open(item); return Boolean(item); }
  async previous() { const i = this.queue.findIndex((x) => x.id === this.#track?.id); if (this.time > 4 || i <= 0) { this.seek(0); return; } await this.#open(this.queue[i - 1]); }
  async #open(item) {
    this.#waiting = true; this.#wanted = true; this.#paint();
    try { const track = this.resolve ? await this.resolve(item) : item; if (track) await this.load(track, { at: item.at ?? track.at ?? 0, until: item.until ?? null, play: true }); else { this.#wanted = this.#waiting = false; this.#paint(); } }
    catch (error) { this.#wanted = this.#waiting = false; this.#note(error.message || t('cannot')); this.#paint(); }
  }
  /** Turn off after some minutes, at the end of the chapter or of this one. 0 forgets it. */
  sleep(when) {
    if (!when) this.#sleep = null;
    else if (when === 'chapter') { const c = (this.#track?.chapters || []).find((x) => x.at > this.time + 1); this.#sleep = { at: c ? c.at : 'end', from: this.time, id: this.#track?.id }; }
    else if (when === 'end') this.#sleep = { at: 'end', from: this.time, id: this.#track?.id };
    else this.#sleep = { ends: Date.now() + when * 60000, from: this.time, id: this.#track?.id };
    this.#paint();
  }
  #doze() {
    const from = this.#sleep.id === this.#track?.id ? this.#sleep.from : null; this.#sleep = null; this.pause(); this.#audio.volume = 1;
    if (from !== null) { this.#slept = from; this.#draw(); }
  }

  // ---- while it plays
  #lineAt(at) { const lines = this.#track?.lines || []; let a = 0, b = lines.length - 1, found = 0; while (a <= b) { const m = (a + b) >> 1; if ((lines[m].at ?? Infinity) <= at + 0.02) { found = m; a = m + 1; } else b = m - 1; } return lines.length ? found : -1; }
  #tick(forced = false) {
    if (!this.#track || this.#clips) return; const at = this.#audio.currentTime; const line = this.#lineAt(at);
    if (line !== this.#line || forced) { this.#line = line; this.#fire('line', { id: this.#track.id, line }); }
    if (this.#wanted) {
      if (this.#sleep) {
        const left = this.#sleep.ends ? (this.#sleep.ends - Date.now()) / 1000 : typeof this.#sleep.at === 'number' ? (this.#sleep.at - at) / this.rate : Infinity;
        if (left <= 0) { this.#doze(); return; } this.#audio.volume = this.#sleep.ends && left < 12 ? Math.max(0.05, left / 12) : 1;
      }
      if (this.#until !== null && at >= this.#until) { this.#audio.pause(); this.#ended(); return; }
      if (performance.now() - this.#saved > SAVE_MS) this.#tell();
    }
    this.#paint();
  }
  async #ended() {
    if (!this.#track) return;
    if (this.#clips) {
      const pause = this.#track.pause ?? 0; const line = this.#line; clearTimeout(this.#gap);
      this.#gap = setTimeout(() => { if (this.#wanted) this.#speak(line + 1); }, (this.#pauses ?? pause) / this.rate); return;
    }
    const whole = this.#until === null || this.#until >= this.seconds - 1; const id = this.#track.id; const stops = this.#sleep?.at === 'end' || (typeof this.#sleep?.at === 'number' && !whole);
    this.#fire('end', { id, at: whole ? 0 : this.#until, whole }); this.#saved = performance.now(); this.#over = whole;       // its last second is not where somebody is
    if (stops) { this.#sleep = null; this.#wanted = false; this.#paint(); return; }
    if (!await this.next()) { this.#wanted = false; this.#paint(); }
  }
  #pauses = null;
  async #speak(index) {
    const track = this.#track; if (!track.lines[index]) { this.#wanted = false; this.#fire('end', { id: track.id, at: 0, whole: true }); this.#paint(); return; }
    const turn = ++this.#turn; clearTimeout(this.#gap); if (index !== this.#line || !this.#waiting) { this.#line = index; this.#fire('line', { id: track.id, line: index }); } this.#paint();
    const got = await track.clip(index).catch(() => null); if (turn !== this.#turn || !this.#wanted) return;
    if (!got) { this.#waiting = true; this.#paint(); this.#gap = setTimeout(() => { if (this.#wanted && this.#clips) this.#speak(index); }, 700); return; }
    this.#waiting = false; this.#pauses = got.pause ?? null; this.#audio.src = got.url; this.#audio.playbackRate = this.rate; this.#start(); this.#paint();
  }
  #tell(always = false) {
    if (!this.#track || this.#clips || this.#over || (!always && performance.now() - this.#saved < SAVE_MS)) return; this.#saved = performance.now();
    if (this.#audio.getAttribute('src')) this.#fire('time', { id: this.#track.id, at: Math.round(this.#audio.currentTime * 10) / 10, playing: this.#wanted });
  }
  #fire(name, detail) { this.dispatchEvent(new CustomEvent('hoard-player-' + name, { detail, bubbles: true })); }

  // ---- the lock screen and the headphones
  #session() {
    if (!('mediaSession' in navigator)) return; const s = navigator.mediaSession; const track = this.#track;
    s.metadata = track ? new MediaMetadata({ title: track.title || '', artist: track.by || '', album: this.#chapterNow()?.title || track.album || '', artwork: [{ src: track.art || '/icon-512.png', sizes: '512x512', type: 'image/png' }] }) : null;
    const set = (name, run) => { try { s.setActionHandler(name, run); } catch { /* not known here */ } };
    set('play', () => this.play()); set('pause', () => this.pause()); set('stop', () => this.pause());
    set('seekbackward', (d) => this.skip(-(d.seekOffset || 15))); set('seekforward', (d) => this.skip(d.seekOffset || 30)); set('seekto', (d) => this.seek(d.seekTo));
    set('previoustrack', () => (store.get('ear', 'back') === 'mark' ? this.mark() : (track?.chapters?.length || 0) > 1 ? this.chapter(-1) : this.paragraph(-1))); set('nexttrack', () => ((track?.chapters?.length || 0) > 1 ? this.chapter(1) : this.paragraph(1)));
  }
  #place() {
    if (!('mediaSession' in navigator)) return; const s = navigator.mediaSession; s.playbackState = this.#wanted ? 'playing' : this.#track ? 'paused' : 'none';
    if (this.seconds && !this.#clips) { try { s.setPositionState({ duration: this.seconds, playbackRate: this.rate, position: Math.min(this.time, this.seconds) }); } catch { /* while it changes */ } }
  }
  #chapterNow() { return (this.#track?.chapters || []).findLast((c) => c.at <= this.time + 0.05) || null; }

  // ---- the controls
  #build() {
    const button = (name, label, run, cls = '.h-btn-0') => el('button.h-btn.h-btn-i' + cls, { type: 'button', 'aria-label': label, title: label, onclick: run }, icon(name));
    const u = {}; this.#ui = u;
    u.before = button('before', t('before'), () => this.paragraph(-1)); u.after = button('after', t('after'), () => this.paragraph(1));
    u.back = button('back', t('back'), () => this.skip(-15), '.h-btn-0.hp-skip'); u.back.append(el('span.hp-num', null, '15')); u.forth = button('forth', t('forth'), () => this.skip(30), '.h-btn-0.hp-skip'); u.forth.append(el('span.hp-num', null, '30'));
    u.play = el('button.h-btn.h-btn-1.h-btn-i.hp-play', { type: 'button', onclick: () => this.toggle() }, icon('play'));
    u.seek = el('input.h-des', { type: 'range', min: '0', max: '1', step: '1', value: '0', 'aria-label': t('position'), oninput: () => this.seek(Number(u.seek.value)) }); u.ticks = el('span'); u.at = el('output', null, '0:00'); u.left = el('output', null, '');
    u.rate = el('select.h-sel', { 'aria-label': t('speed'), title: t('speed'), onchange: () => { this.rate = Number(u.rate.value); } });
    u.sleep = button('sleep', t('sleep'), () => this.#open_menu('sleep', u.sleep)); u.chapters = button('list', t('chapters'), () => this.#open_menu('chapters', u.chapters)); u.mark = el('button.h-btn', { type: 'button', title: `${t('markTitle')} (M)`, onclick: () => this.mark() }, icon('mark'), el('span', null, t('mark')));
    u.now = el('div.hp-now'); u.note = el('div.hp-note', { role: 'status' });
    this.replaceChildren(el('div.hp', { role: 'group', 'aria-label': 'Audio' }, u.now, el('div.hp-main', null, u.before, u.back, u.play, u.forth, u.after), el('div.hp-seek', null, u.at, el('div.hp-track', null, u.seek, u.ticks), u.left), el('div.hp-more', null, u.rate, u.chapters, u.sleep, u.mark), u.note));
  }
  /** Draw what only changes with the track. */
  #draw() {
    const u = this.#ui; if (!u) return; const track = this.#track; const total = this.seconds;
    u.rate.replaceChildren(...[...new Set([...RATES, this.rate])].sort((a, b) => a - b).map((r) => el('option', { value: String(r) }, `${r.toLocaleString(lang())}×`))); u.rate.value = String(this.rate);
    const chapters = track?.chapters || []; u.chapters.hidden = chapters.length < 2; u.mark.hidden = !track || track.marks === null;
    u.ticks.replaceChildren(...(total ? chapters.slice(1).map((c) => { const i = el('i'); i.style.left = `${(c.at / total) * 100}%`; return i; }) : []));
    if (this.#slept !== null) { const from = this.#slept; u.note.replaceChildren(el('button.h-btn', { type: 'button', onclick: () => { this.#slept = null; this.#note(''); this.seek(from); this.play(); } }, t('slept', clock(from)))); }
    this.#fire('draw', { id: track?.id }); this.#paint();
  }
  #note(text) { if (this.#ui && this.#slept === null) this.#ui.note.replaceChildren(...(text ? [el('span', null, text)] : [])); if (this.#ui && !text) this.#ui.note.replaceChildren(); }
  #paint() {
    const u = this.#ui; if (!u) return; const track = this.#track; const total = this.seconds; const at = this.time; const on = this.#wanted;
    u.play.replaceChildren(icon(on ? 'pause' : 'play')); u.play.setAttribute('aria-label', t(on ? 'pause' : 'play')); u.play.title = `${t(on ? 'pause' : 'play')} (R)`; u.play.toggleAttribute('data-wait', this.#waiting); u.play.disabled = !track && !this.queue.length;
    for (const b of [u.before, u.back, u.forth, u.after, u.mark, u.sleep]) b.disabled = !track;
    u.seek.disabled = !total || this.#clips; u.seek.max = String(Math.max(1, Math.round(total))); if (doc.activeElement !== u.seek || !u.seek.matches(':active')) u.seek.value = String(Math.round(at)); u.seek.style.setProperty('--v', total ? Math.min(1, at / total) : 0); u.seek.setAttribute('aria-valuetext', total ? `${clock(at)} / ${clock(total)}` : '');
    u.at.textContent = this.#clips ? '' : clock(at); u.left.textContent = this.#waiting ? t('waiting') : total && !this.#clips ? `−${clock((total - at) / this.rate)}` : ''; u.left.title = total ? t('left', clock((total - at) / this.rate)) : '';
    const chapter = this.#chapterNow(); const parts = this.hasAttribute('titled') && track ? [el('b', null, track.title || '')] : []; if (chapter && chapter.title !== track?.title && (track.chapters || []).length > 1) parts.push(el('span', null, chapter.title));
    if (this.#sleep) parts.push(el('span', null, this.#sleep.ends ? t('sleepLeft', clock((this.#sleep.ends - Date.now()) / 1000)) : this.#sleep.at === 'end' ? t('sleepEnd') : t('sleepChapter'))); if (this.#kept && this.hasAttribute('titled')) parts.push(el('span', null, t('offline')));
    const said = parts.map((p) => p.textContent).join('|'); if (u.now.dataset.said !== said) { u.now.dataset.said = said; u.now.replaceChildren(...parts); }
    u.sleep.setAttribute('aria-pressed', String(Boolean(this.#sleep))); this.#place();
    if (chapter && chapter !== this.#chapterShown) { this.#chapterShown = chapter; this.#session(); }
  }
  #chapterShown = null;
  #open_menu(kind, from) {
    if (this.#menu) { const same = this.#menu.kind === kind; this.#menu.close(); if (same) return; }
    const row = (label, small, run, on) => el('button.h-fila', { type: 'button', role: 'menuitemradio', 'aria-checked': String(Boolean(on)), 'aria-pressed': on ? 'true' : null, onclick: () => { this.#menu?.close(); run(); } }, el('span.h-crece', null, label), small ? el('small', null, small) : null);
    const rows = kind === 'chapters' ? this.#track.chapters.map((c) => row(c.title, clock(c.at), () => { this.seek(c.at); if (!this.#wanted) this.play(); }, c === this.#chapterNow()))
      : [...SLEEPS.map((n) => row(t('minutes', n), '', () => this.sleep(n))), ...((this.#track?.chapters || []).length > 1 ? [row(t('sleepChapter'), '', () => this.sleep('chapter'))] : []), row(t('sleepEnd'), '', () => this.sleep('end')), row(t('sleepOff'), '', () => this.sleep(0), !this.#sleep),
        el('h4', null, t('earbuds')), row(t('earBack'), '', () => { store.set('ear', 'back'); this.#session(); }, store.get('ear', 'back') === 'back'), row(t('earMark'), '', () => { store.set('ear', 'mark'); this.#session(); }, store.get('ear', 'back') === 'mark')];
    const box = el('div.h-menu.h-suelto.hp-menu', { role: 'menu' }, rows); doc.body.append(box); box.style.position = 'fixed';
    const r = from.getBoundingClientRect(); const w = box.offsetWidth, h = box.offsetHeight; box.style.left = `${Math.max(8, Math.min(innerWidth - w - 8, r.right - w))}px`; box.style.top = `${r.top - h - 8 > 8 ? r.top - h - 8 : Math.min(innerHeight - h - 8, r.bottom + 8)}px`;
    const close = () => { box.remove(); doc.removeEventListener('pointerdown', out, true); doc.removeEventListener('keydown', key, true); this.#menu = null; from.focus({ preventScroll: true }); };
    const out = (e) => { if (!box.contains(e.target) && !from.contains(e.target)) close(); };
    const key = (e) => { const all = [...box.querySelectorAll('button')]; const i = all.indexOf(doc.activeElement); if (e.key === 'Escape') { e.preventDefault(); e.stopPropagation(); close(); } else if (e.key === 'ArrowDown' || e.key === 'ArrowUp') { e.preventDefault(); all[(i + (e.key === 'ArrowDown' ? 1 : -1) + all.length) % all.length].focus(); } };
    doc.addEventListener('pointerdown', out, true); doc.addEventListener('keydown', key, true); this.#menu = { kind, close }; (box.querySelector('[aria-pressed=true]') || box.querySelector('button')).focus({ preventScroll: false });
  }
}

/** The words of what plays. `skipped` (attribute) also shows what is not read, in its place. */
class HoardPlayerText extends HTMLElement {
  static observedAttributes = ['skipped']; #player = null; #body = null; #go = null; #on = null; #follow = true; #drawn = ''; #auto = 0;
  connectedCallback() {
    dress(this.getRootNode()); this.#body ??= el('article.hpt', { 'data-look': 'content' }); this.#go ??= el('div.hpt-go', { hidden: true }, el('button.h-btn.h-suelto', { type: 'button', onclick: () => { this.#follow = true; this.#show(true); } }, t('follow')));
    if (!this.#body.isConnected) this.replaceChildren(this.#body, this.#go);
    customElements.whenDefined('hoard-player').then(() => { const p = this.getRootNode().getElementById?.(this.getAttribute('for')) || doc.querySelector('hoard-player'); if (!p || p === this.#player) return; this.#player = p; p.addEventListener('hoard-player-draw', () => this.#draw()); p.addEventListener('hoard-player-line', () => this.#light()); this.#draw(); });
    const loose = () => { if (this.#player?.playing && performance.now() > this.#auto) { this.#follow = false; this.#go.hidden = false; } };
    for (const type of ['wheel', 'touchmove']) this.addEventListener(type, loose, { passive: true });
    this.#body.addEventListener('click', (e) => { const s = e.target.closest?.('span[data-i]'); if (!s || !getSelection().isCollapsed) return; const line = Number(s.dataset.i);
      if (this.track !== this.#player?.track) { this.dispatchEvent(new CustomEvent('hoard-player-pick', { detail: { id: this.track.id, line }, bubbles: true })); return; } this.#follow = true; this.#player?.jump(line, true); });
  }
  attributeChangedCallback() { this.#drawn = ''; this.#draw(); }
  #own = null;
  /** Show the words of another track than the one that sounds; `null` goes back to the player's. A tap on a sentence then only tells: hoard-player-pick {id, line}. */
  set track(track) { this.#own = track; this.#draw(); }
  get track() { const sounds = this.#player?.track; return this.#own && this.#own.id !== sounds?.id ? this.#own : sounds; }
  #draw() {
    const track = this.track; if (!this.#body) return; const lines = track?.lines || []; const skipped = this.hasAttribute('skipped') ? track?.skipped || [] : [];
    const key = track ? `${track.id}|${track.revision ?? ''}|${lines.length}|${skipped.length}|${lines[0]?.text}` : '';
    if (key !== this.#drawn) {
      if (!this.#drawn.startsWith(`${track?.id}|`)) { this.#follow = true; this.#go.hidden = true; }
      this.#drawn = key; this.#on = null; const out = []; let box = null, paragraph = null, who = null; const gone = (i) => { for (const s of skipped) if (s.before === i) { out.push(el('div.out', null, el('b', null, typeof s.label === 'object' ? s.label[lang()] : s.label || t('notRead')), s.text)); box = null; paragraph = null; } };
      lines.forEach((line, i) => {
        gone(i);
        if (!box || line.paragraph !== paragraph || (line.who || '') !== (who || '')) { const tag = line.kind === 'heading' ? 'h3' : line.kind === 'quote' ? 'blockquote' : `p.${line.kind || 'text'}`; box = el(tag); if (line.who && line.who !== who) box.append(el('span.who', null, line.who)); out.push(box); paragraph = line.paragraph; who = line.who || ''; }
        box.append(el('span', { 'data-i': String(i) }, line.kind === 'heading' ? line.text.replace(/\.$/, '') : line.text), ' ');
      });
      gone(lines.length); if (track?.lang) this.#body.lang = track.lang; this.#body.replaceChildren(...out);
    }
    const marked = new Set((track?.marks || []).map((m) => m.line)); for (const s of this.#body.querySelectorAll('span[data-i]')) s.classList.toggle('marked', marked.has(Number(s.dataset.i))); this.#light();
  }
  #light() {
    const p = this.#player; if (!p) return; const now = this.track === p.track ? this.#body.querySelector(`span[data-i="${p.line}"]`) : null; if (this.#on === now) return;
    this.#on?.classList.remove('on'); this.#body.querySelector('.ref')?.remove(); this.#on = now; if (!now) { this.#go.hidden = true; return; } now.classList.add('on');
    const refs = p.track?.lines[p.line]?.refs || []; if (refs.length) now.after(el('span.ref', null, `${t('inText')}: «${refs[0].quote}»`)); this.#show();
  }
  #show(always = false) {
    if (!this.#on || (!this.#follow && !always) || (!this.#player.playing && !always)) return; this.#go.hidden = true;
    let area = this; while (area && area !== doc.body && !/(auto|scroll)/.test(getComputedStyle(area).overflowY)) area = area.parentElement; const view = area && area !== doc.body ? area.getBoundingClientRect() : { top: 0, bottom: innerHeight }; const r = this.#on.getBoundingClientRect(); const h = view.bottom - view.top;
    if (always || r.top < view.top + h * 0.12 || r.bottom > view.top + h * 0.62) { this.#auto = performance.now() + 900; this.#on.scrollIntoView({ block: 'center', behavior: calm() ? 'auto' : 'smooth' }); }
  }
}
if (!customElements.get('hoard-player')) { customElements.define('hoard-player', HoardPlayer); customElements.define('hoard-player-text', HoardPlayerText); }
