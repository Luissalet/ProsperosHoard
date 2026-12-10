import { useEffect, useState } from "react";
import { Copy, Download, Share2 } from "lucide-react";
import type { Project } from "../api";
import { useT } from "../i18n";
import { FamilyText } from "./family";
import { Modal, useApp } from "./ui";

type Brief = {
  markdown: string;
  cuts: { id: string; name: string; aspect: string; fps: number }[];
};

export function ProjectBrief({ project, onClose }: { project: Project; onClose: () => void }) {
  const { t, lang } = useT();
  const app = useApp();
  const [publishing, setPublishing] = useState(false);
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
    <Modal title={t("projectBriefTitle")} onClose={onClose} wide footer={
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
      ) : brief ? <div className="project-brief-text"><FamilyText text={brief.markdown} /></div> : <p role="status">{t("loading")}</p>}
    </Modal>
  );
}
