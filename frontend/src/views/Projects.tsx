import { useEffect, useState } from "react";
import { FileText, FolderPlus, Loader2, RotateCcw, Sparkles, Trash2 } from "lucide-react";
import { ProjectBrief } from "../components/ProjectBrief";
import { createReferenceProject, ProjectReferences, type FamilyReference } from "../components/ProjectReferences";
import { api, thumbUrl, type Project, type TrashedProject } from "../api";
import { useT } from "../i18n";
import { PRODUCTION_STATUS_KEY } from "../messages";
import { ConfirmButton, Empty, Modal, timeAgo, useApp } from "../components/ui";

export function ProjectsView({ projects, loadState, reload }: {
  projects: Project[];
  loadState: "loading" | "ready" | "error";
  reload: () => void;
}) {
  const { t, lang } = useT();
  const app = useApp();
  const [creating, setCreating] = useState(false);
  const [name, setName] = useState("");
  const [brief, setBrief] = useState("");
  const [creatingProject, setCreatingProject] = useState(false);
  const [reference, setReference] = useState<FamilyReference | null>(null);
  const [deleting, setDeleting] = useState<Project | null>(null);
  const [showingBrief, setShowingBrief] = useState<Project | null>(null);
  const [trash, setTrash] = useState<TrashedProject[]>([]);
  const [query, setQuery] = useState("");
  const [match, setMatch] = useState<{ query: string; items: Project[] } | null>(null);
  const [queryError, setQueryError] = useState<string | null>(null);
  const [attempt, setAttempt] = useState(0);
  const term = query.trim();
  const result = match?.query === term ? match.items : null;
  const shown = term ? result ?? [] : projects;
  const loading = term ? !result && queryError !== term : loadState === "loading" && !projects.length;
  const failed = term ? queryError === term : loadState === "error";

  useEffect(() => {
    if (!term) return;
    const controller = new AbortController();
    const timer = setTimeout(() => {
      api.projects(term, controller.signal).then(result => setMatch({ query: term, items: result.items }))
        .catch(() => { if (!controller.signal.aborted) setQueryError(term); });
    }, 180);
    return () => { clearTimeout(timer); controller.abort(); };
  }, [term, attempt, projects]);
  const loadTrash = () => api.projectTrash().then((r) => setTrash(r.items)).catch(() => undefined);
  useEffect(() => { loadTrash(); }, [projects]);
  const restore = async (p: TrashedProject) => {
    try { await api.restoreProject(p.id); app.toast(t("projRestored", { name: p.name }), "ok"); reload(); loadTrash(); }
    catch (e) { app.toast((e as Error).message, "bad"); }
  };
  const purge = async (p: TrashedProject) => {
    try {
      const out = await api.purgeProject(p.id);
      app.toast(t("projPurged", { name: p.name, n: out.assets }), "ok");
      loadTrash();
    } catch (e) { app.toast((e as Error).message, "bad"); }
  };

  const create = async () => {
    if (!name.trim() || creatingProject) return;
    setCreatingProject(true);
    try {
      const p = reference
        ? await createReferenceProject(name.trim(), brief.trim(), reference.uri)
        : await api.createProject(name.trim(), brief.trim() || undefined);
      setCreating(false);
      setName("");
      setBrief("");
      setReference(null);
      reload();
      window.location.hash = "#/p/" + encodeURIComponent(p.id);
    } catch (e) {
      app.toast((e as Error).message || t("projectFamilyCreateError"), "bad");
    } finally { setCreatingProject(false); }
  };

  return (
    <>
      <div className="page-head">
        <div>
          <h1>{t("projectsTitle")}</h1>
          
        </div>
        <div className="actions">
          <button className="btn primary" onClick={() => setCreating(true)}><FolderPlus size={16} /> {t("newProject")}</button>
        </div>
      </div>
      {creating && (
        <div className="card stack" style={{ marginBottom: 18, maxWidth: 620 }}>
          <label className="field">{t("projectName")}
            <input value={name} onChange={(e) => setName(e.target.value)} autoFocus onKeyDown={(e) => e.key === "Enter" && create()} />
          </label>
          <label className="field">{t("brief")} <span className="hint">{t("optional")}</span>
            <textarea value={brief} onChange={(e) => setBrief(e.target.value)} placeholder={t("briefPlaceholder")} />
          </label>
          <ProjectReferences selected={reference} onSelect={item => {
            setReference(item);
            if (item && !name.trim()) setName(item.title);
          }} />
          <div className="row">
            <button className="btn primary" onClick={create} disabled={!name.trim() || creatingProject}>
              {creatingProject ? t("loading") : t("create")}
            </button>
            <button className="btn ghost" disabled={creatingProject} onClick={() => {
              setCreating(false);
              setName("");
              setBrief("");
              setReference(null);
            }}>{t("cancel")}</button>
          </div>
        </div>
      )}
      {(projects.length > 0 || term) && (
        <form className="row wrap project-search" role="search" onSubmit={(event) => {
          event.preventDefault();
          if (term && result?.length === 1) window.location.hash = "#/p/" + encodeURIComponent(result[0].id);
        }}>
          <input type="search" aria-label={t("projectFilter")} placeholder={t("projectFilter")}
            value={query} onChange={(event) => {
              if (event.target.value.trim() !== term) {
                setQueryError(null);
                setMatch(null);
              }
              setQuery(event.target.value);
            }} />
        </form>
      )}
      {failed && (
        <p role="alert" className="row wrap">{t("projectListError")}
          <button type="button" className="btn sm" onClick={() => {
            if (term) { setQueryError(null); setAttempt(value => value + 1); }
            else reload();
          }}>{t("retry")}</button>
        </p>
      )}
      {loading && <p role="status">{t("loading")}</p>}
      {!loading && !failed && term && shown.length === 0 && <p role="status">{t("projectFilterEmpty")}</p>}
      {!term && !loading && !failed && projects.length === 0 && !creating ? (
        <Empty icon={<Sparkles size={34} />} text={t("noProjects")}>
          <button className="btn primary" onClick={() => setCreating(true)}><FolderPlus size={16} /> {t("newProject")}</button>
        </Empty>
      ) : (
        <div className="table-scroll" tabIndex={0} role="region" aria-label={t("projectsTitle")}><table className="h-tabla projects-table"><thead><tr>
          <th style={{ width: 76 }} /><th>{t("project")}</th><th className="h-num">{lang === "es" ? "Recursos" : "Assets"}</th><th className="h-num">{lang === "es" ? "Personajes" : "Characters"}</th>
          <th className="h-num">{lang === "es" ? "Cortes" : "Cuts"}</th><th className="h-num">{lang === "es" ? "Cambiado" : "Changed"}</th><th style={{ width: 72 }} /></tr></thead><tbody>
          {shown.map((p) => (
            <tr key={p.id} data-hoard-thing={`hoard://prospero/project/${p.id}`} data-hoard-type="data" data-hoard-title={p.name} tabIndex={0}
              onClick={(e) => { if (!(e.target as HTMLElement).closest("button,a")) window.location.hash = "#/p/" + encodeURIComponent(p.id); }}
              onKeyDown={(e) => { if (e.key === "Enter" && e.target === e.currentTarget) window.location.hash = "#/p/" + encodeURIComponent(p.id); }}>
              <td><span className="frame">{(p.cover_asset_id || p.auto_cover_asset_id) && <img src={thumbUrl({ id: (p.cover_asset_id || p.auto_cover_asset_id)!, thumb_path: "x", kind: "image" })} alt="" loading="lazy" decoding="async" />}</span></td>
              <td><a href={"#/p/" + encodeURIComponent(p.id)}>{p.name}</a>{p.brief && <small>{p.brief}</small>}</td>
              <td className="h-num">{p.counts.assets || ""}</td><td className="h-num">{p.counts.characters || ""}</td><td className="h-num">{p.counts.timelines || ""}</td>
              <td className="h-num">{timeAgo(p.updated_at, lang)}</td>
              <td><span className="row-acts"><button type="button" className="btn sm icon ghost" title={t("projectBriefTitle")} aria-label={`${t("projectBriefTitle")}: ${p.name}`} onClick={() => setShowingBrief(p)}><FileText size={15} /></button>
                <button type="button" className="btn sm icon ghost" title={t("projDelete")} aria-label={`${t("projDelete")}: ${p.name}`} onClick={() => setDeleting(p)}><Trash2 size={14} /></button></span></td>
            </tr>
          ))}
        </tbody></table></div>
      )}
      {trash.length > 0 && (
        <div className="card" style={{ marginTop: 22 }}>
          <h2><Trash2 size={16} /> {t("projTrashTitle")} <span className="muted small">· {trash.length}</span></h2>
          <p className="small muted" style={{ marginTop: -6 }}>{t("projTrashLead")}</p>
          <div className="stack" style={{ gap: 6 }}>
            {trash.map((p) => (
              <div key={p.id} className="row" style={{ gap: 10, padding: "6px 8px", borderRadius: 8, background: "var(--surface-2)" }}>
                <strong className="grow">{p.name}
                  <span className="small muted" style={{ fontWeight: 400 }}> · {t("assetsCount", { n: p.counts.assets })}
                    {p.productions.length ? ` · ${t("projProductionsN", { n: p.productions.length })}` : ""} · {timeAgo(p.deleted_at, lang)}</span></strong>
                <button className="btn sm" onClick={() => restore(p)}><RotateCcw size={13} /> {t("projRestore")}</button>
                <ConfirmButton onConfirm={() => purge(p)} armedLabel={t("projPurgeSure")}><Trash2 size={13} /> {t("projPurge")}</ConfirmButton>
              </div>
            ))}
          </div>
        </div>
      )}
      {showingBrief && <ProjectBrief project={showingBrief} onClose={() => setShowingBrief(null)}
        onReuse={(content) => {
          setName(t("projectReuseName", { name: showingBrief.name }));
          setBrief(content);
          setReference(null);
          setShowingBrief(null);
          setCreating(true);
        }} />}
      {deleting && <DeleteProjectModal project={deleting} onClose={() => setDeleting(null)}
        onDeleted={() => { if (app.projectId === deleting.id) app.setProject(null); setDeleting(null); reload(); loadTrash(); }} />}
    </>
  );
}

/** What goes with the project, then to the trash (restorable). */
function DeleteProjectModal({ project, onClose, onDeleted }: { project: Project; onClose: () => void; onDeleted: () => void }) {
  const { t } = useT();
  const app = useApp();
  const [info, setInfo] = useState<Awaited<ReturnType<typeof api.projectDeletePreview>> | null>(null);
  const [busy, setBusy] = useState(false);
  useEffect(() => { api.projectDeletePreview(project.id).then(setInfo).catch((e) => app.toast((e as Error).message, "bad")); }, [project.id]); // eslint-disable-line react-hooks/exhaustive-deps
  const go = async () => {
    setBusy(true);
    try {
      await api.deleteProject(project.id);
      app.toast(t("projDeleted", { name: project.name }), "ok");
      onDeleted();
    } catch (e) { app.toast((e as Error).message, "bad"); }
    finally { setBusy(false); }
  };
  const live = info?.live_jobs.length || 0;
  return (
    <Modal title={t("projDeleteTitle", { name: project.name })} onClose={onClose} footer={(
      <>
        <span className="grow" />
        <button className="btn" onClick={onClose}>{t("cancel")}</button>
        <button className="btn danger" disabled={!info || busy || live > 0} onClick={go}>
          {busy ? <Loader2 size={14} className="spin" /> : <Trash2 size={14} />} {t("projDeleteGo")}</button>
      </>
    )}>
      {!info ? <p className="muted">{t("loading")}</p> : (
        <div className="stack">
          <p>{t("projDeleteLead")}</p>
          <div className="row wrap small" style={{ gap: 6 }}>
            <span className="pill">{t("assetsCount", { n: info.counts.assets })}</span>
            <span className="pill">{t("charactersCount", { n: info.counts.characters })}</span>
            <span className="pill">{t("timelinesCount", { n: info.counts.timelines })}</span>
          </div>
          {info.productions.length > 0 && (
            <div className="small">{t("projDeleteProductions")}
              <ul style={{ margin: "4px 0 0", paddingLeft: 18 }}>
                {info.productions.map((x) => <li key={x.slug}><strong>{x.name || x.slug}</strong> <span className="muted">· {PRODUCTION_STATUS_KEY[x.status] ? t(PRODUCTION_STATUS_KEY[x.status]) : x.status}</span></li>)}
              </ul>
            </div>
          )}
          {live > 0 && <p className="small err-text">{t("projDeleteBusy", { n: live })}</p>}
        </div>
      )}
    </Modal>
  );
}
