import { useEffect, useState } from "react";
import { Clapperboard, Copy, Download, FolderPlus, Share2 } from "lucide-react";
import type { Project } from "../api";
import { useT } from "../i18n";
import { FamilyText } from "./family";
import { Modal, useApp } from "./ui";

type Brief = {
  brief: string | null;
  markdown: string;
  cast: { id: string; name: string; bio: string | null }[];
  boards: { id: string; name: string; items: number }[];
  cuts: { id: string; name: string; aspect: string; fps: number }[];
};

export function ProjectBrief({ project, onClose, onReuse }: {
  project: Project;
  onClose: () => void;
  onReuse: (brief: string) => void;
}) {
  const { t, lang } = useT();
  const app = useApp();
  const [publishing, setPublishing] = useState(false);
  const [sendingCut, setSendingCut] = useState<string | null>(null);
  const [cutError, setCutError] = useState(false);
  const [publishState, setPublishState] = useState<"done" | "queued" | "error" | null>(null);
  const [brief, setBrief] = useState<Brief | null>(null);
  const [error, setError] = useState(false);
  const [attempt, setAttempt] = useState(0);

  useEffect(() => {
    const controller = new AbortController();
    const params = new URLSearchParams({ project: project.id, lang });
    fetch("/generation/api/agent/studio_project_brief?" + params, { signal: controller.signal })
      .then(async (response) => {
        if (!response.ok) throw new Error();
        return await response.json() as Brief;
      })
      .then(setBrief)
      .catch(() => { if (!controller.signal.aborted) setError(true); });
    return () => controller.abort();
  }, [project.id, lang, attempt]);

  async function publish() {
    setPublishing(true);
    setPublishState(null);
    try {
      const response = await fetch("/generation/api/agent/studio_project_publish", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ project: project.id }),
      });
      if (!response.ok) throw new Error();
      const result = await response.json();
      setPublishState(result.ok ? "done" : result.queued ? "queued" : "error");
    } catch { setPublishState("error"); }
    finally { setPublishing(false); }
  }

  async function openCut(cut: Brief["cuts"][number]) {
    setSendingCut(cut.id);
    setCutError(false);
    try {
      const current = await fetch("/api/studio/modules");
      if (!current.ok) throw new Error();
      const { modules } = await current.json() as { modules: { id: string; enabled: boolean }[] };
      if (!modules.find((module) => module.id === "editing")?.enabled) {
        const started = await fetch("/api/studio/modules/editing", {
          method: "PUT",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({ enabled: true, automatic: false }),
        });
        if (!started.ok) throw new Error();
      }
      const response = await fetch("/generation/api/agent/production_export_lumiere", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ production: "", timeline_id: cut.id, reuse: true }),
      });
      if (!response.ok) throw new Error();
      const result = await response.json();
      if (!result.ok || !result.project_id) throw new Error();
      window.location.assign(result.url || "/editing/#/p/" + encodeURIComponent(result.project_id));
    } catch { setCutError(true); }
    finally { setSendingCut(null); }
  }

  async function copyAddress() {
    try {
      await navigator.clipboard.writeText("hoard://prospero/project/" + encodeURIComponent(project.id));
      app.toast(t("projectAddressCopied"), "ok");
    } catch { app.toast(t("projectAddressCopyError"), "bad"); }
  }

  function download() {
    if (!brief) return;
    const url = URL.createObjectURL(new Blob([brief.markdown], { type: "text/markdown;charset=utf-8" }));
    const anchor = document.createElement("a");
    anchor.href = url;
    anchor.download = project.name.replace(/[<>:"/\\|?*]/g, "-") + ".md";
    anchor.click();
    setTimeout(() => URL.revokeObjectURL(url), 1000);
  }

  return (
    <Modal title={t("projectBriefTitle")} onClose={onClose} footer={
      <div className="row wrap">
        <button className="btn primary" type="button" onClick={download} disabled={!brief}>
          <Download size={15} /> {t("projectBriefDownload")}
        </button>
        <button className="btn" type="button" onClick={publish} disabled={!brief || publishing}>
          <Share2 size={15} /> {publishing ? t("loading") : t("projectPublish")}
        </button>
        <button className="btn ghost" type="button" onClick={copyAddress}>
          <Copy size={15} /> {t("projectCopyAddress")}
        </button>
      </div>
    }>
      {publishState && <p role={publishState === "error" ? "alert" : "status"}>
        {t(publishState === "done" ? "projectPublished" : publishState === "queued" ? "projectPublishQueued" : "projectPublishError")}
      </p>}
      {error ? (
        <div className="stack">
          <p role="alert">{t("projectBriefError")}</p>
          <button type="button" className="btn" onClick={() => { setError(false); setAttempt(attempt + 1); }}>
            {t("retry")}
          </button>
        </div>
      ) : brief ? (
        <div className="stack">
          <h3>{project.name}</h3>
          {brief.brief && <div className="project-brief-text"><FamilyText text={brief.brief} /></div>}
          {brief.cast.length > 0 && (
            <section>
              <h3>{t("castTitle")}</h3>
              <ul className="project-reference-results">
                {brief.cast.map(member => <li key={member.id}>
                  <strong>{member.name}</strong>{member.bio && <div className="muted">{member.bio}</div>}
                </li>)}
              </ul>
            </section>
          )}
          {brief.boards.length > 0 && (
            <section>
              <h3>{t("boardsTitle")}</h3>
              <ul className="project-reference-results">
                {brief.boards.map(board => <li key={board.id}>
                  {board.name} <span className="muted">{t("projectBriefBoardItems", { n: board.items })}</span>
                </li>)}
              </ul>
            </section>
          )}
          {brief.brief && <div>
            <button type="button" className="btn" onClick={() => onReuse(brief.brief || "")}>
              <FolderPlus size={15} /> {t("projectReuseBrief")}
            </button>
          </div>}
          {brief.cuts.length > 0 && (
            <section aria-label={t("projectBriefCuts")}>
              <h3>{t("projectBriefCuts")}</h3>
              <ul className="stack project-reference-results">
                {brief.cuts.map((cut) => (
                  <li className="row wrap" key={cut.id}>
                    <span className="grow">{cut.name} <span className="muted">{cut.aspect} · {cut.fps} fps</span></span>
                    <button className="btn sm" type="button" onClick={() => openCut(cut)} disabled={sendingCut !== null}>
                      <Clapperboard size={15} /> {sendingCut === cut.id ? t("projectCutSending") : t("projectCutOpen")}
                    </button>
                  </li>
                ))}
              </ul>
              {cutError && <p role="alert">{t("projectCutError")}</p>}
            </section>
          )}
        </div>
      ) : <p role="status">{t("loading")}</p>}
    </Modal>
  );
}
