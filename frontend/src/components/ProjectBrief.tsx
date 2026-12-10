import { useEffect, useState } from "react";
import { Download } from "lucide-react";
import type { Project } from "../api";
import { useT } from "../i18n";
import { FamilyText } from "./family";
import { Modal } from "./ui";

type Brief = {
  markdown: string;
  cuts: { id: string; name: string; aspect: string; fps: number }[];
};

export function ProjectBrief({ project, onClose }: { project: Project; onClose: () => void }) {
  const { t, lang } = useT();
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
      <button className="btn primary" type="button" onClick={download} disabled={!brief}>
        <Download size={15} /> {t("projectBriefDownload")}
      </button>
    }>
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
