// world.js — a character, a place or an object that is the same in every app (docs/commons/world.md). Loaded by the app
// that wants it, beside gestures.js, which gives it the look, the windows and the way to the Hub:
//
//   <script type="module" src="/api/family/world.js"></script>
//   <hoard-made-from uri="hoard://silver/trainer/12"></hoard-made-from>    who it is, of which moment, and what has been left behind;
//                                                                           for any other thing, what it was made from
//   <hoard-made uri="hoard://ledger/report/3"></hoard-made>                what came out of a thing
//   <hoard-world uri="hoard://writer/character/7"></hoard-world>           everything the apps have made of a character
//   const who = await hoardWorld.pick({ type: 'character', reads: ['look', 'clothes', 'age'] });       type: 'character,place,item' lets the person say which
//
// Nothing is drawn when there is nothing to say, or the Hub does not answer. <hoard-related> puts the first two in the margin
// of a thing by itself, only when there is something: an app writes them only to have them somewhere else.
import { kit, ready, styled, toast } from './gestures.js';

const { el, icon, ask, lang, both, shade, windowed, appName, loadNames, mark } = kit;
const WORDS = {
  latest: ['Lo último que se sabe', 'The latest there is'], moment: ['Momento', 'Moment'], redo: ['Rehacer', 'Make again'], fine: ['Vale así', 'It is fine'], more: ['y {n} más', 'and {n} more'],
  until: ['Vale hasta el {x}', 'Right until {x}'], offerHere: ['Hay una versión nueva', 'There is a new version'], keepNew: ['Conservar la nueva', 'Keep the new one'], keepOld: ['Quedarse la de antes', 'Keep the old one'],
  isOffer: ['Versión nueva, por decidir', 'New version, to decide'], redoing: ['Rehaciendo', 'Making it again'], redone: ['Hay una versión nueva al lado de la anterior', 'There is a new version beside the old one'],
  choose: ['Elegir', 'Choose'], search: ['Buscar personaje, lugar u objeto', 'Find a character, a place or an object'], empty: ['Nada con ese nombre', 'Nothing with that name'],
  none: ['Aún no hay {x}. Se crean en Writer', 'There are no {x} yet. Writer has them'], character: ['Personajes', 'Characters'], place: ['Lugares', 'Places'], item: ['Objetos', 'Objects'], kind: ['Clase', 'Kind'], openWriter: ['Abrir Writer', 'Open Writer'], pick: ['Elegir del mundo', 'Choose from the world'], undo: ['Deshacer', 'Undo'],
  replaced: ['Se conservó otra más nueva', 'A newer one was kept'], make: ['Hacer', 'Make'], upToDate: ['Al día', 'Up to date'], redoAll: ['Rehacer lo que se ha quedado atrás', 'Make again what was left behind'],
  nothing: ['Ninguna app ha hecho nada con esto todavía', 'No app has made anything of it yet'], start: ['Al principio', 'At the start'], accepted: ['Se da por bueno', 'Taken as right'], madeFrom: ['Viene de', 'Comes from'], cameOut: ['De aquí salió', 'Made from this'], behind: ['Se ha quedado atrás', 'Left behind'], less: ['Menos', 'Less'], keptNew: ['Te quedas con la nueva', 'The new one stays'], keptOld: ['Te quedas con la de antes', 'The old one stays'], open: ['Abrir', 'Open'], gone: ['Ya no está en su app', 'No longer in its app'],
  others: ['En otras apps', 'In other apps'],
};
const t = (key, more = {}) => Object.entries(more).reduce((text, [k, v]) => text.replace(`{${k}}`, v), WORDS[key][lang() === 'es' ? 0 : 1]);
const q = encodeURIComponent;
const lower = (text) => text.charAt(0).toLowerCase() + text.slice(1);
const post = (path, body) => ask('/api/world/' + path, { method: 'POST', body });
const said = (error) => toast(error.message || String(error), { bad: true });
const PARTS = { look: ['Aspecto', 'Look'], clothes: ['Ropa', 'Clothes'], age: ['Edad', 'Age'], voice: ['Voz', 'Voice'], temper: ['Carácter', 'Temper'], role: ['Papel', 'Role'], mood: ['Ambiente', 'Mood'], layout: ['Distribución', 'Layout'], other: ['Otros', 'Other'] };
const partName = (part) => (PARTS[part] || [part, part])[lang() === 'es' ? 0 : 1];

const look = new CSSStyleSheet();
look.replaceSync(`
.w{display:grid;gap:8px;font:400 13px/20px var(--hoard-sans)}.w .fila{display:flex;align-items:center;gap:8px;min-width:0;flex-wrap:wrap}.w .crece{flex:1 1 104px;min-width:0}
.w .t2{color:var(--hoard-tinta-2)}.w .t3{color:var(--hoard-tinta-3)}.w ul{margin:0;padding:0;list-style:none;display:grid;gap:2px}.w b{font-weight:600}
.w .aviso{border-left:2px solid var(--hoard-acento);padding:2px 0 2px 10px}
.w hoard-compare{display:block;max-width:560px}
.w select{max-width:240px}.w h3{margin:0;font-size:var(--hoard-f1,12.5px);font-weight:500;color:var(--hoard-tinta-3)}
.w a.va{color:inherit;text-decoration:none;cursor:pointer;min-width:0;overflow-wrap:anywhere;border-radius:3px}.w a.va:hover{text-decoration:underline;text-underline-offset:3px}.w a.va:focus-visible{outline:2px solid var(--hoard-acento);outline-offset:1px}
.lista{display:grid;grid-template-columns:260px minmax(0,1fr);min-height:0;flex:1}
.lista .gente{overflow:auto;border-right:1px solid var(--hoard-linea);padding:4px}.lista .gente .h-fila{width:100%;height:44px}.lista .gente hoard-preview{width:34px;height:34px;flex:none;border-radius:2px;overflow:hidden}
.lista .perfil{overflow:auto;padding:14px 16px;display:grid;gap:12px;align-content:start}.lista dl{margin:0;display:grid;grid-template-columns:110px minmax(0,1fr);gap:4px 12px}.lista dt{color:var(--hoard-tinta-3)}.lista dd{margin:0}
.lista dd.otro{color:var(--hoard-acento-tinta)}
.elegir{position:fixed;left:50%;top:50%;transform:translate(-50%,-50%);width:min(760px,calc(100vw - 24px));height:min(560px,calc(100vh - 48px));display:flex;flex-direction:column;overflow:hidden;background:var(--hoard-grano),var(--hoard-canto)}
.elegir .arriba{display:flex;flex-wrap:wrap;gap:8px;padding:10px;border-bottom:1px solid var(--hoard-linea)}.elegir .arriba input{flex:1 1 180px;min-width:0}.elegir .abajo{display:flex;justify-content:flex-end;gap:8px;padding:10px;border-top:1px solid var(--hoard-linea)}
.obra{display:grid;grid-template-columns:72px minmax(0,1fr) auto;gap:12px;align-items:start;padding:10px 0;border-top:1px solid var(--hoard-linea-suave)}.obra:first-child{border-top:0}
.obra hoard-preview{width:72px;border-radius:2px;overflow:hidden}.obra .actos{display:flex;gap:4px;flex-wrap:wrap;justify-content:flex-end}
.obras{container-type:inline-size;min-width:0}
@container (max-width:440px){.obra{grid-template-columns:56px minmax(0,1fr)}.obra hoard-preview{width:56px}.obra .actos{grid-column:2;justify-content:flex-start}}
@media(max-width:640px){.lista{grid-template-columns:1fr;grid-template-rows:45% 1fr}.lista .gente{border-right:0;border-bottom:1px solid var(--hoard-linea)}.obra{grid-template-columns:56px minmax(0,1fr)}.obra hoard-preview{width:56px}.obra .actos{grid-column:2;justify-content:flex-start}.w .h-btn{min-height:40px}}
`);
const dressed = (host) => { const box = shade(host); host.shadowRoot.adoptedStyleSheets = [...host.shadowRoot.adoptedStyleSheets, look]; return box; };
const button = (title, run, { first = false, quiet = false, ic = null } = {}) => el('button.h-btn.h-btn-s' + (first ? '.h-btn-1' : quiet ? '.h-btn-0' : ''), { type: 'button', onclick: run }, ic ? icon(ic) : null, title);
const at = (moment) => (moment ? both(moment.label) : t('latest'));
const reasons = (row, max = 3) => el('ul', null, row.why.slice(0, max).map((w) => el('li', w.part ? { title: `${partName(w.part)}. ${w.trait}: ${w.now ?? '—'}` } : null, both(w.text))), row.why.length > max ? el('li.t3', null, t('more', { n: row.why.length - max })) : null);

/** Follow an errand until it ends; resolves with it. */
async function follow(id) {
  for (let i = 0; i < 1200; i += 1) {
    const job = await ask('/api/materials/convert?id=' + q(id));
    if (!['running', 'waiting'].includes(job.state)) return job;
    await new Promise((next) => { setTimeout(next, i < 10 ? 700 : 2500); });
  }
  return { state: 'running' };
}
async function again(row, moment, done) {
  try {
    const begun = await post('redo', { id: row.id, ...(moment ? { at: moment } : {}) });
    if (begun.state === 'needs_input') { toast((begun.asks || []).map((a) => both(a.label)).join(', '), { bad: true }); return; }
    if (typeof begun.id === 'string') {
      toast(t('redoing') + ': ' + (row.result?.title || ''), { iconName: 'go' });
      const job = await follow(begun.id);
      if (job.state !== 'done') throw new Error(job.error || job.state);
    }
    toast(t('redone'), { iconName: 'ok' });
  } catch (error) { said(error); } finally { done(); }
}
async function decide(offer, keep, done) {
  try {
    await post('decide', { id: offer.id, keep });
    toast(keep ? t('keptNew') : t('keptOld'), { iconName: 'ok', actions: [{ title: { es: t('undo'), en: t('undo') }, run: () => post('undo', { id: offer.id }).then(done, said) }] });
  } catch (error) { said(error); } finally { done(); }
}
const accept = (row, done) => post('accept', { id: row.id }).then(() => { toast(t('accepted'), { iconName: 'ok' }); done(); }, said);
const small = (uri) => (uri ? el('hoard-preview', { uri, small: true, 'data-hoard-thing': uri }) : null);
const pair = (old, fresh, done) => el('div.w', null, el('b', null, t('offerHere')), el('hoard-compare', { before: old.uri, after: fresh.result.uri, bare: '' }),
  el('div.fila', null, button(t('keepNew'), () => decide(fresh, true, done), { first: true }), button(t('keepOld'), () => decide(fresh, false, done))));

class Element extends HTMLElement {
  connectedCallback() { if (!this.box) this.box = dressed(this); this.load(); this.back = () => { if (!document.hidden && Date.now() - (this.asked || 0) > 4000) this.load(); }; this.heard = (e) => { if (e.target !== this) this.load(); }; addEventListener('focus', this.back); document.addEventListener('hoard-world-changed', this.heard); }
  disconnectedCallback() { removeEventListener('focus', this.back); document.removeEventListener('hoard-world-changed', this.heard); }
  /** Something was decided here: this one, and the others on the page. */
  changed() { this.load(); this.dispatchEvent(new CustomEvent('hoard-world-changed', { bubbles: true, composed: true })); }
  attributeChangedCallback() { if (this.box) this.load(); }
  static get observedAttributes() { return ['uri', 'heading', 'only-made']; }
  get uri() { return this.getAttribute('uri') || ''; }
  set uri(value) { this.setAttribute('uri', value || ''); }
  async load() {
    const uri = this.uri; this.asked = Date.now();
    if (!uri) { this.box.replaceChildren(); return; }
    await Promise.all([ready, styled, loadNames()]);
    let data = null;
    try { data = await ask(this.where(uri)); } catch { data = null; }
    if (uri === this.uri) this.box.replaceChildren(...(data ? this.draw(data) : []));
  }
}

/** The name of a thing, that opens it; only its name for a file, which is on the disk. */
const named = (thing) => (thing.uri && !thing.gone ? el('a.va', { href: thing.uri, 'data-hoard-thing': thing.uri, onclick: (e) => { if (e.metaKey || e.ctrlKey || e.shiftKey) return; e.preventDefault(); kit.openThing({ uri: thing.uri, app: thing.app, title: thing.title }); } }, thing.title)
  : el('span', { title: thing.path || (thing.gone ? t('gone') : '') }, thing.title));

/** Who a result is, of which moment, and what to do when it has been left behind. For a thing outside the world, what it was made from. */
class MadeFrom extends Element {
  where(uri) { return '/api/world?made=' + q(uri); }
  draw(data) {
    const { from } = data; const done = () => this.changed();
    this.toggleAttribute('data-empty', !from); this.dataset.state = from ? data.state : '';
    if (!from) return [];
    const row = { id: data.id, why: data.why, result: { title: from.title } };
    const moments = el('select.h-sel', { 'aria-label': t('moment'), onchange: (e) => post('moment', { id: data.id, at: e.target.value }).then(done, said) },
      el('option', { value: '' }, t('latest')), data.stages.map((s) => el('option', { value: s.at, selected: data.at?.id === s.at || data.from.at?.id === s.at }, both(s.label))),
      data.from.at && !data.stages.some((s) => s.at === data.from.at.id) ? el('option', { value: data.from.at.id, selected: true }, both(data.from.at.label)) : null);
    const out = [data.plain ? el('div.fila', null, el('span.t3', null, t('madeFrom')), mark(from.app), named(from), from.app ? el('span.t3', null, appName(from.app)) : null) : el('div.fila', null, mark(from.app), el('b', null, from.title), from.project ? el('span.t2', null, from.project) : null, data.via ? el('span.t2', null, at(from.at)) : moments,
      from.gone ? null : button(t('open'), () => kit.openThing({ uri: from.uri, app: from.app, title: from.title }), { quiet: true }))];
    if (data.is_offer) out.push(el('div.aviso.fila', null, el('span.crece', null, t('isOffer')), button(t('keepNew'), () => decide({ id: data.id }, true, done), { first: true }), button(t('keepOld'), () => decide({ id: data.id }, false, done))));
    else if (data.offer) out.push(pair({ uri: this.uri }, data.offer, done));
    else if (data.state === 'replaced') out.push(el('div.fila', null, el('span.t2', null, t('replaced')), data.next?.uri ? button(t('open'), () => kit.openThing(data.next), { quiet: true }) : null));
    else if (data.state !== 'ok') {
      const target = data.state === 'until' ? data.until.at : '';
      out.push(el('div.aviso.fila', null, el('div.crece', null, data.state === 'until' ? el('b', null, t('until', { x: lower(both(data.until.label)) })) : null, reasons(data)),
        data.can_redo ? button(t('redo'), () => again(row, target, done)) : null, data.via ? null : button(t('fine'), () => accept(row, done))));
    }
    return [el('div.w', null, ...out)];
  }
}

/** What came out of a thing, one step down. */
class Made extends Element {
  where(uri) { return '/api/world?of=' + q(uri.split('#')[0]); }
  draw(data) {
    const done = () => this.changed(); this.toggleAttribute('data-empty', !data.made.length); if (!data.made.length) return [];
    const some = this.whole ? data.made : data.made.slice(0, 5); const rest = data.made.length - some.length;
    const keep = (id, yes, first) => button(yes ? t('keepNew') : t('keepOld'), () => decide({ id }, yes, done), { first });
    const one = (row) => el('div', null, el('div.fila', null, mark(row.result.app), named(row.result), row.result.app ? el('span.t3', null, appName(row.result.app)) : null), row.offer || row.is_offer
      ? el('div.aviso.fila', null, el('span.crece', null, t('offerHere')), keep((row.offer || row).id, true, true), keep((row.offer || row).id, false))
      : row.state === 'ok' ? null : el('div.aviso.fila', null, el('div.crece', null, row.state === 'until' ? t('until', { x: lower(both(row.until.label)) }) : row.why.some((w) => w.part) ? reasons(row, 2) : t('behind')),
        row.can_redo ? button(t('redo'), () => again(row, row.state === 'until' ? row.until.at : '', done), { first: true }) : null, row.via ? null : button(t('fine'), () => accept(row, done))));
    return [el('div.w', null, el('h3', null, t('cameOut')), some.map(one), rest > 0 || this.whole ? el('div', null, button(rest > 0 ? t('more', { n: rest }) : t('less'), () => { this.whole = !this.whole; this.load(); }, { quiet: true })) : null)];
  }
}

/** Everything the apps have made of a character, and what could still be made. */
class World extends Element {
  where(uri) { return '/api/world?uri=' + q(uri.split('#')[0]); }
  draw(data) {
    const done = () => this.changed(); const parts = [];
    for (const row of data.made) {
      const acts = row.state === 'ok' ? [] : [row.can_redo ? button(t('redo'), () => again(row, row.state === 'until' ? row.until.at : '', done), { first: false }) : null, row.via ? null : button(t('fine'), () => accept(row, done), { quiet: true })];
      parts.push(el('div.obra', null, small(row.result.uri) || icon(row.type), el('div', null, el('div.fila', null, mark(row.result.app), el('b', null, appName(row.result.app)), el('span.t2', null, row.result.title)), el('div.t3', null, at(row.at)),
        row.offer ? pair(row.result, row.offer, done) : row.state === 'ok' ? null : el('div', null, row.state === 'until' ? t('until', { x: lower(both(row.until.label)) }) : null, reasons(row))), el('div.actos', null, row.offer ? [] : acts)));
    }
    const missing = data.can_make.filter((c) => !c.have);
    if (this.hasAttribute('only-made') && !parts.length) return [];
    return [el('div.w', null, this.hasAttribute('heading') ? el('b', null, t('others')) : null, parts.length ? el('div.obras', null, parts) : el('div.t2', null, t('nothing')),
      data.behind > 1 ? el('div', null, button(t('redoAll'), () => post('redo', { source: data.thing.uri }).then((r) => { toast(`${t('redoing')}: ${r.started.length}`, { iconName: 'go' }); setTimeout(done, 3000); }, said))) : null,
      missing.length ? el('div.fila', null, missing.slice(0, 6).map((c) => button(`${appName(c.app)}: ${lower(both(c.label))}`, () => kit.convert([{ uri: data.thing.uri, title: data.thing.title }], { route: c.route }).then(done, () => {}), { ic: c.type }))) : null)];
  }
}
if (!customElements.get('hoard-made-from')) customElements.define('hoard-made-from', MadeFrom);
if (!customElements.get('hoard-made')) customElements.define('hoard-made', Made);
if (!customElements.get('hoard-world')) customElements.define('hoard-world', World);

const valuesAt = (values, reads) => (reads || Object.keys(PARTS)).flatMap((p) => Object.entries(values[p]?.values || values[p] || {}).map(([k, v]) => [p, k, v]));
/** One line of text of the parts asked for, for a tool that takes a description. */
export const promptOf = (traits, reads) => valuesAt(traits || {}, reads).map(([, k, v]) => `${k}: ${String(v).replace(/\.$/, '')}`).join('. ');

/** Let the person choose somebody of the world and the moment of the story; null when the window is closed. */
export async function pick({ type = 'character', reads = null, title = null, project = '' } = {}) {
  const kinds = [].concat(type).flatMap((one) => one.split(',')).filter(Boolean); let kind = kinds[0];
  const wanted = () => (!reads || Array.isArray(reads) ? reads : reads[kind] || null);
  await Promise.all([ready, styled]); loadNames();
  return new Promise((resolve) => {
    let chosen = null; let result = null; let timer = 0;
    const box = windowed('h-dialogo-ancho', title || t('pick'), { onclose: () => resolve(result) });
    const { panel } = box; const rootNode = panel.getRootNode();
    if (rootNode.adoptedStyleSheets && !rootNode.adoptedStyleSheets.includes(look)) rootNode.adoptedStyleSheets = [...rootNode.adoptedStyleSheets, look];
    const people = el('div.gente', { role: 'listbox', 'aria-label': title || t('pick') }); const card = el('div.perfil.w');
    const go = el('button.h-btn.h-btn-1', { type: 'button', disabled: true, onclick: () => take() }, t('choose'));
    const find = el('input.h-campo', { type: 'search', placeholder: t('search'), 'aria-label': t('search'), oninput: () => { clearTimeout(timer); timer = setTimeout(list, 160); } });
    const which = kinds.length > 1 ? el('div.h-seg', { role: 'group', 'aria-label': t('kind') }, kinds.map((one) => el('button', { type: 'button', 'aria-pressed': String(one === kind), onclick: (e) => {
      kind = one; [...which.children].forEach((n) => n.setAttribute('aria-pressed', String(n === e.currentTarget))); chosen = null; go.disabled = true; card.replaceChildren(); list();
    } }, t(one)))) : null;
    const take = async () => {
      if (!chosen) return; go.disabled = true;
      const moment = card.querySelector('select')?.value || ''; const uri = chosen.uri + (moment ? '#at:' + moment : ''); let data = null;
      const stage = chosen.stages.find((s) => s.at === moment);
      try { data = await ask(`/api/things/material?uri=${q(uri)}&type=${['character', 'place'].includes(chosen.type) ? `${chosen.type}/json,` : ''}data/json`); } catch (error) {
        // their app is closed: what the Hub remembers of them is the same card, without the picture
        const values = moment ? await ask('/api/world?uri=' + q(chosen.uri)).then((got) => got.thing.stages.find((s) => s.at === moment)?.values, () => null) : chosen.values;
        if (!values) { said(error); go.disabled = false; return; }
        data = { json: { name: chosen.title, uri: chosen.uri, project: chosen.project?.title, at: stage ? { id: stage.at, label: stage.label, order: stage.order } : null, traits: Object.fromEntries(Object.entries(values).map(([part, said_]) => [part, { values: said_ }])) } };
      }
      const json = data.json || {};
      result = { uri, name: chosen.title, at: json.at || (stage && { id: stage.at, label: stage.label, order: stage.order }) || null, kind, card: json, prompt: promptOf(json.traits || chosen.values, wanted()), thing: chosen };
      box.close();
    };
    const show = async (thing) => {
      chosen = thing; go.disabled = false; [...people.children].forEach((n) => n.setAttribute('aria-selected', String(n.dataset.uri === thing.uri)));
      const facts = el('dl'); const paint = (values, first) => facts.replaceChildren(...valuesAt(values, wanted()).flatMap(([p, k, v]) => [el('dt', null, k), el('dd' + (first && first[p]?.values?.[k] !== v && first[p]?.[k] !== v ? '.otro' : ''), null, v)]));
      paint(thing.values);
      const moments = thing.stages.length > 1 ? el('label.fila', null, el('span.t3', null, t('moment')), el('select.h-sel', { onchange: async (e) => {
        const wanted = e.target.value; if (!wanted) { paint(thing.values); return; }
        try { const got = await ask('/api/world?uri=' + q(thing.uri)); const stage = got.thing.stages.find((s) => s.at === wanted); if (stage) paint(stage.values, got.thing.stages[0].values); } catch (error) { said(error); }
      } }, el('option', { value: '' }, t('latest')), thing.stages.map((s) => el('option', { value: s.at }, both(s.label))))) : null;
      card.replaceChildren(el('div', null, el('b', null, thing.title), thing.project ? el('div.t2', null, thing.project.title) : null), thing.summary ? el('div.t2', null, thing.summary) : '', moments || '', facts);
    };
    async function list() {
      let rows = []; const asked = kind;
      try { rows = (await ask(`/api/world/things?type=${q(kind)}&q=${q(find.value.trim())}&project=${q(project)}&limit=200`)).things; } catch (error) { people.replaceChildren(el('div.h-vacio', null, el('b', null, error.message))); return; }
      if (asked !== kind) return;
      people.replaceChildren(...(rows.length ? rows.map((r) => el('button.h-fila', { type: 'button', role: 'option', 'data-uri': r.uri, 'aria-selected': 'false', onclick: () => show(r), ondblclick: take }, small(r.uri), el('span.h-crece', null, r.title), el('small', null, r.project?.title || '')))
        : [el('div.h-vacio', null, el('b', null, find.value.trim() ? t('empty') : t('none', { x: t(kind).toLowerCase() })))]));
      if (rows.length && !rows.some((r) => r.uri === chosen?.uri)) show(rows[0]);
    }
    panel.classList.add('elegir');
    panel.replaceChildren(el('div.arriba', null, which, find, el('button.h-btn.h-btn-0.h-btn-i', { type: 'button', 'aria-label': 'Esc', onclick: () => box.close() }, icon('x'))), el('div.lista', null, people, card), el('div.abajo', null, go));
    panel.addEventListener('keydown', (e) => {
      if (e.key === 'Enter' && !e.target.closest('button')) { e.preventDefault(); take(); }
      if (e.target === find && (e.key === 'ArrowDown' || e.key === 'ArrowUp')) { e.preventDefault(); const rows = [...people.querySelectorAll('.h-fila')]; const next = rows[rows.findIndex((n) => n.getAttribute('aria-selected') === 'true') + (e.key === 'ArrowDown' ? 1 : -1)]; next?.click(); next?.scrollIntoView({ block: 'nearest' }); }
    });
    list(); find.focus();
  });
}
/** Say that this app made `result` from somebody chosen with pick(), when no conversion of the Hub did it. */
export const made = (result, from, more = {}) => post('made', { result: typeof result === 'string' ? { uri: result } : result, from: typeof from === 'string' ? from : from.uri, ...more });

const api = { pick, made, promptOf };
window.hoardWorld = Object.assign(window.hoardWorld || {}, api);
document.dispatchEvent(new CustomEvent('hoard-world', { detail: api }));
export default api;
