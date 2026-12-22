// The frame of the studio: one bar, one list of places and one status line around Generación, Montaje and the modules page.
// Each page keeps its own client; this only knows where things are. Loaded before the client, it draws at once.
const words = {
  es: {
    videos: "Vídeos", projects: "Proyectos", overview: "Resumen", spaces: "Lienzo", generate: "Clips", library: "Biblioteca", cast: "Reparto",
    audio: "Audio", designer: "Diseño", boards: "Tableros", timeline: "Corte al ritmo", video: "Producciones", continuity: "Continuidad", delivery: "Entrega",
    make: "Hacer desde", promo: "Una web", manim: "Fórmulas", qr: "Un código QR", motion: "Animación HTML", studio: "Estudio", media: "Medios",
    templates: "Plantillas", voice: "Voces", cinema: "Guía de cine", team: "Equipo", jobs: "Trabajos", backends: "Motores", activity: "Actividad",
    settings: "Ajustes", modules: "Módulos", noProject: "Elegir proyecto", search: "Buscar o hacer", places: "Sitios del estudio", hide: "Plegar la lista",
    show: "Abrir la lista", light: "Tema claro", dark: "Tema oscuro", idle: "Nada en marcha", running: n => `${n} en marcha`, cancel: "Cancelar",
    waiting: "en espera", all: "Ver todos los trabajos", close: "Cerrar", asleep: "duerme", pending: n => `${n} por decidir`, language: "English",
    off: name => `${name} está apagado.`, wake: "Encender", generation: "Generación", editing: "Montaje", project: "Proyecto",
  },
  en: {
    videos: "Videos", projects: "Projects", overview: "Overview", spaces: "Canvas", generate: "Clips", library: "Library", cast: "Cast",
    audio: "Audio", designer: "Design", boards: "Boards", timeline: "Beat cut", video: "Productions", continuity: "Continuity", delivery: "Delivery",
    make: "Make from", promo: "A web page", manim: "Formulas", qr: "A QR code", motion: "HTML animation", studio: "Studio", media: "Media",
    templates: "Templates", voice: "Voices", cinema: "Film guide", team: "Workshop", jobs: "Jobs", backends: "Engines", activity: "Activity",
    settings: "Settings", modules: "Modules", noProject: "Choose a project", search: "Find or do", places: "Places of the studio", hide: "Fold the list",
    show: "Open the list", light: "Light theme", dark: "Dark theme", idle: "Nothing running", running: n => `${n} running`, cancel: "Cancel",
    waiting: "waiting", all: "See every job", close: "Close", asleep: "asleep", pending: n => `${n} to decide`, language: "Español",
    off: name => `${name} is off.`, wake: "Start", generation: "Generation", editing: "Editing", project: "Project",
  },
};
const store = {
  get(key) { try { return localStorage.getItem(key); } catch { return null; } },
  set(key, value) { try { localStorage.setItem(key, value); } catch { /* private window */ } },
};
const G = "/generation/#/", E = "/editing/#/";
const inProject = ["overview", "spaces", "generate", "library", "cast", "audio", "designer", "boards", "timeline", "video", "continuity", "delivery"];
const fromProject = ["promo", "manim", "qr"];
const groups = [
  { items: [["videos", G + "videos"], ["projects", G + "projects"]] },
  { project: true, items: inProject.map(id => [id]) },
  { title: "make", items: [...fromProject.map(id => [id]), ["motion", E + "motion"]] },
  { title: "studio", items: [["media", E + "media"], ["templates", E + "templates"], ["voice", G + "voice"], ["cinema", G + "cinema"]] },
  { title: "team", items: [["jobs", G + "jobs"], ["backends", G + "backends"], ["activity", G + "activity"], ["settings", G + "settings"]] },
];
const state = {
  lang: store.get("prospero.lang") || store.get("lumiere-lang") || (navigator.language || "es").slice(0, 2),
  theme: store.get("prospero.theme") || "dark",
  project: store.get("prospero.project"), projects: [], now: { modules: [], jobs: [], counts: {}, proposals: 0 }, crumb: "",
};
if (!words[state.lang]) state.lang = "en";
const t = (key, ...rest) => { const found = words[state.lang][key]; return typeof found === "function" ? found(...rest) : found ?? key; };

function el(tag, props = {}, ...children) {
  const node = document.createElement(tag);
  for (const [key, value] of Object.entries(props)) {
    if (value == null || value === false) continue;
    if (key.startsWith("on")) node.addEventListener(key.slice(2), value);
    else if (key === "class") node.className = value;
    else node.setAttribute(key, value === true ? "" : value);
  }
  node.append(...children.filter(child => child != null && child !== false));
  return node;
}
const icon = path => {
  const svg = document.createElementNS("http://www.w3.org/2000/svg", "svg");
  svg.setAttribute("viewBox", "0 0 16 16");
  svg.setAttribute("aria-hidden", "true");
  svg.innerHTML = `<path d="${path}" fill="none" stroke="currentColor" stroke-width="1.3" stroke-linecap="round" stroke-linejoin="round"/>`;
  return svg;
};
const icons = {
  list: "M2.5 4h11M2.5 8h11M2.5 12h11", find: "M7 11.5a4.5 4.5 0 1 0 0-9 4.5 4.5 0 0 0 0 9ZM10.4 10.4 13.5 13.5",
  sun: "M8 10.6a2.6 2.6 0 1 0 0-5.2 2.6 2.6 0 0 0 0 5.2ZM8 1.6v1.3M8 13.1v1.3M1.6 8h1.3M13.1 8h1.3M3.5 3.5l.9.9M11.6 11.6l.9.9M12.5 3.5l-.9.9M4.4 11.6l-.9.9",
  moon: "M13 9.6A5.6 5.6 0 0 1 6.4 3a5.4 5.4 0 1 0 6.6 6.6Z", x: "M4 4l8 8M12 4l-8 8",
};

// ------------------------------------------------------------------ where we are
function place() {
  const parts = location.hash.replace(/^#\/?/, "").split(/[/?]/).filter(Boolean);
  if (location.pathname.startsWith("/editing")) {
    if (parts[0] === "p" || parts[0] === "render") return { id: "videos", focus: parts[0] === "p" };
    return { id: { media: "media", motion: "motion", templates: "templates", settings: "settings" }[parts[0]] || "videos", part: "editing" };
  }
  if (location.pathname.startsWith("/generation")) {
    if (parts[0] === "p") {
      const id = { create: "spaces" }[parts[2]] || parts[2] || "overview";
      return { id, project: parts[1], focus: id === "spaces" && !!parts[3] };
    }
    return { id: { create: "spaces", productions: "videos", asset: "library", "": "videos" }[parts[0] || ""] || parts[0], focus: parts[0] === "create", part: "generation" };
  }
  return { id: "settings", part: "modules" };
}

/** One way to the assistant on every page; the panel is the page's own. */
function faustus() {
  const toggle = document.querySelector(".hoard-copilot-toggle");
  if (toggle) toggle.click(); else dispatchEvent(new Event("prospero:copilot-open"));
}

const address = (id, url) => url || (state.project ? `${G}p/${encodeURIComponent(state.project)}/${id}` : `${G}projects`);

// ------------------------------------------------------------------ the frame
const bar = el("header", { class: "h-barra h-arriba pr-bar" });
const side = el("nav", { class: "h-lateral h-panel pr-side" });
const foot = el("footer", { class: "h-estado h-barra h-abajo pr-foot" });
const slots = { jobs: el("div", { class: "pr-slot" }), end: el("div", { class: "pr-slot pr-end", id: "pr-status-end" }), bar: el("div", { class: "pr-slot", id: "pr-bar-end" }) };

function open(value, keep = true) {
  document.body.dataset.side = value ? "open" : "closed";
  if (keep && innerWidth > 760) store.set("prospero.side", value ? "open" : "closed");
  drawBar();
}
const isOpen = () => document.body.dataset.side !== "closed";

function drawBar() {
  const here = place();
  const current = state.projects.find(p => p.id === state.project);
  bar.replaceChildren(
    el("button", { class: "h-btn h-btn-0 h-btn-i", "aria-label": t(isOpen() ? "hide" : "show"), title: t(isOpen() ? "hide" : "show"), "aria-expanded": String(isOpen()), onclick: () => open(!isOpen()) }, icon(icons.list)),
    el("a", { class: "pr-name", href: G + "videos" }, el("i", { class: "h-canal" }), "Prospero"),
    el("div", { class: "pr-crumb" },
      inProject.includes(here.id) || fromProject.includes(here.id) ? el("a", { href: address("overview") }, current?.title || t("project")) : null,
      el("span", {}, state.crumb || t(here.id))),
    el("button", { class: "h-campo pr-find", "aria-label": t("search"), onclick: () => window.hoardGestures?.palette?.({}) }, icon(icons.find), el("span", {}, t("search")), el("kbd", { class: "h-tecl" }, "Ctrl K")),
    slots.bar,
    el("button", { class: "h-btn h-btn-0", "data-hoard-hold": "", onclick: faustus }, "Faustus"),
    el("button", { class: "h-btn h-btn-0", lang: state.lang === "es" ? "en" : "es", onclick: () => prefer({ lang: state.lang === "es" ? "en" : "es" }) }, state.lang === "es" ? "EN" : "ES"),
    el("button", { class: "h-btn h-btn-0 h-btn-i", "aria-label": t(state.theme === "dark" ? "light" : "dark"), title: t(state.theme === "dark" ? "light" : "dark"), onclick: () => prefer({ theme: state.theme === "dark" ? "light" : "dark" }) }, icon(state.theme === "dark" ? icons.sun : icons.moon)),
  );
}

function drawSide() {
  const here = place(), counts = state.now.counts || {};
  const scroll = side.scrollTop;
  side.setAttribute("aria-label", t("places"));
  side.replaceChildren(...groups.flatMap(group => {
    const rows = group.items.map(([id, url]) => el("a", {
      class: "h-fila", href: address(id, url), "aria-current": here.id === id ? "true" : null,
      onclick: () => { if (innerWidth <= 760) open(false, false); },
    }, el("span", { class: "h-crece" }, t(id)),
      id === "videos" && state.now.proposals ? el("span", { class: "h-ins h-ins-on" }, t("pending", state.now.proposals)) : null,
      counts[id] ? el("small", {}, String(counts[id])) : null));
    if (group.project) {
      const pick = el("select", { class: "h-sel pr-pick", "aria-label": t("project"), onchange: event => choose(event.target.value) },
        el("option", { value: "" }, t("noProject")), ...state.projects.map(p => el("option", { value: p.id }, p.title)));
      pick.value = state.projects.some(p => p.id === state.project) ? state.project : "";
      return [pick, ...(state.project ? rows : [])];
    }
    if (group.title === "team" && here.id === "settings") rows.push(...[["generation", G + "settings"], ["editing", E + "settings"], ["modules", "/?manage=1"]].map(([id, href]) => el("a", {
      class: "h-fila pr-sub", href, "aria-current": here.part === id ? "true" : null, onclick: () => { if (innerWidth <= 760) open(false, false); } }, el("span", { class: "h-crece" }, t(id)))));
    return [group.title ? el("div", { class: "pr-group" }, t(group.title)) : null, ...rows].filter(Boolean);
  }));
  side.scrollTop = scroll;
  if (drawSide.at !== location.href) { drawSide.at = location.href; [...side.querySelectorAll("[aria-current]")].at(-1)?.scrollIntoView({ block: "nearest" }); }
}

let jobsOpen = false;
function drawJobs() {
  const jobs = state.now.jobs || [];
  const list = el("div", { class: "h-suelto pr-jobs", hidden: !jobsOpen },
    ...jobs.map(job => el("div", { class: "pr-job" },
      el("a", { href: job.url, class: "h-crece" }, job.label || t(job.module)),
      el("small", {}, job.state === "running" ? `${Math.round((job.progress || 0) * 100)} %` : t("waiting")),
      el("button", { class: "h-btn h-btn-0 h-btn-i h-btn-s", title: t("cancel"), "aria-label": `${t("cancel")}: ${job.label}`, onclick: () => cancel(job) }, icon(icons.x)),
      el("div", { class: "h-prog", style: `--v:${job.progress || 0}` }))),
    el("a", { class: "h-fila", href: G + "jobs" }, t("all")));
  const first = jobs.find(job => job.state === "running") || jobs[0];
  slots.jobs.replaceChildren(
    jobs.length
      ? el("button", { class: "pr-status", "aria-expanded": String(jobsOpen), onclick: () => { jobsOpen = !jobsOpen; drawJobs(); } }, t("running", jobs.length), el("div", { class: "h-prog", style: `--v:${first.progress || 0}` }), el("span", {}, first.label || ""))
      : el("span", {}, t("idle")),
    jobs.length ? list : "");
  if (!jobs.length) jobsOpen = false;
}
document.addEventListener("pointerdown", event => { if (jobsOpen && !slots.jobs.contains(event.target)) { jobsOpen = false; drawJobs(); } });

async function cancel(job) {
  await raw(`/${job.module}/api/jobs/${job.id}/cancel`, { method: "POST" });
  look();
}

function draw() { drawBar(); drawSide(); drawJobs(); }

// ------------------------------------------------------------------ choices that every page follows
function prefer(change) {
  Object.assign(state, change);
  store.set("prospero.theme", state.theme);
  store.set("prospero.lang", state.lang);
  store.set("lumiere-lang", state.lang);
  document.documentElement.dataset.theme = state.theme;
  document.documentElement.lang = state.lang;
  draw();
  document.dispatchEvent(new CustomEvent("prospero-prefer", { detail: { lang: state.lang, theme: state.theme } }));
}
function choose(id) {
  state.project = id || null;
  if (id) store.set("prospero.project", id);
  const here = place();
  if (!id) location.href = G + "projects";
  else location.href = address(inProject.includes(here.id) || fromProject.includes(here.id) ? here.id : "overview");
  draw();
  look();
}

// ------------------------------------------------------------------ what is going on
const raw = window.fetch.bind(window);
let timer = 0;
async function look() {
  clearTimeout(timer);
  let next = 6000;
  if (!document.hidden) {
    try {
      const answer = await raw(`/api/studio/now${state.project ? `?project=${encodeURIComponent(state.project)}` : ""}`);
      if (answer.ok) {
        const now = await answer.json();
        const changed = JSON.stringify(now) !== JSON.stringify(state.now);
        state.now = now;
        if (changed) { drawSide(); drawJobs(); asleep(); }
        if (now.jobs.length) next = 1500;
      }
    } catch { /* the app is restarting */ }
  }
  timer = setTimeout(look, next);
}
document.addEventListener("visibilitychange", () => { if (!document.hidden) look(); });

/** The module of this page was stopped from another one: say it here, with the way back. */
function asleep() {
  const name = location.pathname.startsWith("/editing") ? "editing" : location.pathname.startsWith("/generation") ? "generation" : "";
  const module = state.now.modules.find(m => m.id === name);
  document.getElementById("pr-asleep")?.remove();
  if (!module || module.phase !== "off") return;
  document.body.append(el("div", { id: "pr-asleep", class: "h-toast h-suelto", role: "status" }, t("off", t(name)),
    el("button", { class: "h-btn h-btn-1 h-btn-s", onclick: () => location.reload() }, t("wake"))));
}

async function projects() {
  try {
    const answer = await raw("/api/family/things?kind=project&limit=300");
    const rows = (await answer.json()).things || [];
    state.projects = rows.map(row => ({ id: decodeURIComponent(row.uri.split("/").pop()), title: row.title })).sort((a, b) => a.title.localeCompare(b.title));
    if (state.project && !state.projects.some(p => p.id === state.project)) state.project = null;
    if (!state.project && rows.length) state.project = decodeURIComponent(rows[0].uri.split("/").pop());      // the last one that changed
    drawBar(); drawSide();
  } catch { /* drawn without names */ }
}

function moved() {
  const here = place();
  state.crumb = "";
  if (here.project && here.project !== state.project) { state.project = here.project; store.set("prospero.project", here.project); look(); }
  const kept = store.get("prospero.side");
  open(innerWidth > 760 && (here.focus ? false : kept !== "closed"), false);
  draw();
}

// ------------------------------------------------------------------ Ctrl K: every place, besides what each page adds
const own = [];
function actions(things) {
  const goes = things.length ? [] : window.prosperoShell.places().map(({ id, label, href }) => ({
    id: "go-" + id, title: { es: words.es[id] || label, en: words.en[id] || label }, group: { es: "Ir a", en: "Go to" }, icon: "app", run: () => { location.href = href; } }));
  return [...own.flatMap(give => give(things) || []), ...goes];
}
window.hoardGestures = Object.assign(window.hoardGestures || {}, { ctrlK: true, actions });

document.documentElement.dataset.theme = state.theme;
document.documentElement.lang = state.lang;
function start() {
  document.body.classList.add("h", "pr");
  foot.replaceChildren(slots.jobs, slots.end);
  const root = document.getElementById("root") || document.querySelector("main");
  root.classList.add("pr-root");
  document.body.insertBefore(bar, document.body.firstChild);
  bar.after(side);
  root.after(foot);
  moved();
  projects();
  look();
  addEventListener("hashchange", moved);
  document.addEventListener("pointermove", event => {
    const button = event.target.closest?.(".h-btn, .btn");
    if (button) button.style.setProperty("--x", `${event.clientX - button.getBoundingClientRect().x}px`);
  }, { passive: true });
}
window.prosperoShell = {
  prefer, look, projects,
  get lang() { return state.lang; }, get theme() { return state.theme; },
  crumb(text) { state.crumb = text || ""; drawBar(); },
  /** A page's own commands in the common palette; returns the way to take them out. */
  commands(give) { own.push(give); return () => { own.splice(own.indexOf(give), 1); }; },
  places: () => groups.flatMap(group => (group.project || group.title === "make") && !state.project ? [] : group.items.map(([id, url]) => ({ id, label: t(id), href: address(id, url) }))),
};
if (document.body) start(); else addEventListener("DOMContentLoaded", start);
