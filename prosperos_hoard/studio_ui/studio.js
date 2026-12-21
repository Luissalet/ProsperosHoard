const $ = id => document.getElementById(id);
const words = {
  es: { generation: "Generación", editing: "Montaje", modules: "Módulos", on: "Encendido", off: "Duerme", starting: "Arrancando", stopping: "Cierre pendiente",
    stop: "Apagar", retry: "Reintentar", start: "Encender", resume: "Reanudar lo que quedó a medias", open: "Abrir", create: "Crear", name: "Nombre del traspaso",
    cut: "Corte de Generación", transfer: "Llevar a Montaje", choose: "Elegir un corte", none: "Sin cortes ni montajes enlazados", gone: "Este elemento ya no está",
    back: "Volver a la lista", xml: "Descargar XML", missing: "Archivos que faltan", busy: "Hay operaciones en curso. Reintenta el apagado.", sleeping: "Enciende Generación para elegir un corte" },
  en: { generation: "Generation", editing: "Editing", modules: "Modules", on: "Running", off: "Asleep", starting: "Starting", stopping: "Still closing",
    stop: "Stop", retry: "Retry", start: "Start", resume: "Resume unfinished work", open: "Open", create: "Create", name: "Name of the transfer",
    cut: "Cut from Generation", transfer: "Bring to Editing", choose: "Choose a cut", none: "No linked cuts or edits", gone: "This item is no longer available",
    back: "Back to the list", xml: "Download XML", missing: "Missing files", busy: "Work is still finishing. Retry the shutdown.", sleeping: "Start Generation to choose a cut" },
};
const t = key => words[document.documentElement.lang === "en" ? "en" : "es"][key];
let selection = 0, opened = null;

async function api(path, method = "GET", body) {
  const response = await fetch("/api/studio/" + path, { method, headers: { "Content-Type": "application/json" }, body: body === undefined ? undefined : JSON.stringify(body) });
  const result = await response.json();
  if (!response.ok) throw Object.assign(Error(result.code === "module_draining" ? t("busy") : result.error || response.statusText), { status: response.status });
  return result;
}
function node(tag, text, parent, props = {}) {
  const element = document.createElement(tag);
  if (text) element.textContent = text;
  for (const [key, value] of Object.entries(props)) element.setAttribute(key, value);
  if (parent) parent.append(element);
  return element;
}
const fail = error => { $("error").textContent = error.message; };

async function modules() {
  const state = await api("modules");
  const body = document.createElement("tbody");
  for (const module of state.modules) {
    const row = node("tr", null, body);
    node("td", t(module.id), row);
    node("span", t(module.phase), node("td", null, row), { class: "h-ins" + (module.phase === "on" ? " h-ins-ok" : "") });
    const label = node("label", null, node("td", null, row));
    const automatic = node("input", null, label, { type: "checkbox", class: "h-cas" });
    automatic.checked = module.automatic;
    label.append(t("resume"));
    const actions = node("td", null, row);
    if (module.enabled) node("a", t("open"), actions, { class: "h-btn h-btn-0", href: "/" + module.id + "/" });
    const button = node("button", t(module.phase === "stopping" ? "retry" : module.enabled ? "stop" : "start"), actions, { class: "h-btn" });
    button.onclick = async () => {
      button.disabled = true;
      $("error").textContent = "";
      try { await api("modules/" + module.id, "PUT", { enabled: module.phase !== "stopping" && !module.enabled, automatic: automatic.checked }); }
      catch (error) { fail(error); }
      await modules();
    };
  }
  $("modules").replaceChildren(body);
}

async function projects() {
  const rows = await api("projects");
  $("projects").replaceChildren(...rows.map(project => {
    const button = node("button", null, null, { class: "h-fila", "aria-pressed": String(project.id === opened) });
    node("span", project.title, button, { class: "h-crece" });
    button.onclick = () => openProject(project.id).catch(fail);
    return button;
  }));
}

async function openProject(id) {
  const revision = ++selection, area = $("project"), key = encodeURIComponent(id);
  opened = id;
  projects().catch(fail);
  let project;
  try { project = await api("projects/" + key); }
  catch (error) {
    if (revision !== selection) return;
    if (error.status !== 404) throw error;
    area.replaceChildren();
    node("h2", t("gone"), area).dataset.familyTitle = t("gone");
    node("a", t("back"), area, { href: "/?manage=1#projects" });
    return;
  }
  const native = await api("objects");
  if (revision !== selection) return;
  area.replaceChildren();
  area.dataset.familyDetail = "";
  node("h2", project.title, area).dataset.familyTitle = project.title;
  const jump = node("button", null, area, { type: "button", class: "h-btn h-btn-0 h-btn-s", "data-family-related-jump": "", hidden: "" });
  jump.hidden = true;
  const form = node("form", null, area);
  const input = node("select", null, form, { class: "h-sel", name: "timeline_id", required: "", "aria-label": t("cut") });
  const cuts = native.generation.flatMap(source => source.timelines.map(timeline => [timeline.id, `${source.name}: ${timeline.name}`]));
  node("option", t(cuts.length ? "choose" : "sleeping"), input, { value: "" });
  for (const [value, text] of cuts) node("option", text, input, { value });
  const send = node("button", t("transfer"), form, { class: "h-btn h-btn-1" });
  send.disabled = !cuts.length;
  form.onsubmit = async event => {
    event.preventDefault();
    try { await api("projects/" + key + "/transfer", "POST", { timeline_id: input.value }); await openProject(id); } catch (error) { fail(error); }
  };
  const table = node("table", null, area, { class: "h-tabla" }), rows = node("tbody", null, table);
  for (const object of project.objects) {
    const row = node("tr", null, rows), prefix = "/" + object.module + "/#/";
    const safe = Object.hasOwn(words.es, object.module) && typeof object.route === "string" && object.route.startsWith(prefix);
    const title = object.snapshot?.timeline?.name || object.snapshot?.result?.name || object.native_id;
    node(safe ? "a" : "span", title, node("td", null, row), safe ? { href: object.route } : {});
    node("td", t(object.module), row);
    node("td", object.revision.slice(0, 12), row, { class: "h-num" });
  }
  for (const transfer of project.transfers) {
    const row = node("tr", null, rows);
    node("a", t("xml"), node("td", null, row), { href: `/api/studio/artifacts/${id}/${transfer.receipt.sha256}` });
    const skipped = transfer.receipt.result.skipped || [];
    node("td", skipped.length ? `${t("missing")}: ${skipped.map(x => x.name).join(", ")}` : "", row);
    node("td", transfer.receipt.sha256.slice(0, 12), row, { class: "h-num" });
  }
  if (!project.objects.length) { table.remove(); node("p", t("none"), area, { class: "h-sub" }); }
  node("prospero-related", null, area, { uri: "hoard://prospero/studio-project/" + key });
}

function speak() {
  document.querySelectorAll("[data-word]").forEach(element => { element.textContent = t(element.dataset.word); });
  $("new-project").elements.title.placeholder = t("name");
  $("new-project").querySelector("button").textContent = t("create");
}
document.querySelectorAll("[data-go]").forEach(element => { element.onclick = () => { location.href = element.dataset.go; }; });
$("new-project").onsubmit = async event => {
  event.preventDefault();
  try { const project = await api("projects", "POST", { title: new FormData(event.target).get("title") }); event.target.reset(); await openProject(project.id); } catch (error) { fail(error); }
};
const refresh = () => { speak(); return Promise.all([modules(), projects()]).catch(fail); };
document.addEventListener("prospero-prefer", () => { refresh(); if (opened) openProject(opened).catch(fail); });
const asked = new URLSearchParams(location.search);
if (!asked.has("manage")) location.replace("/generation/#/videos");
else setTimeout(() => refresh().then(() => asked.get("project") && openProject(asked.get("project")).catch(fail)));
