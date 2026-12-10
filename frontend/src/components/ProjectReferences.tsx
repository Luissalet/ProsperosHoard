import { useState } from "react";
import type { Project } from "../api";
import { useT } from "../i18n";
import { FamilyText } from "./family";

export type FamilyReference = { uri: string; title: string; app: string };

export async function createReferenceProject(name: string, brief: string, uri: string): Promise<Project> {
  const response = await fetch("/generation/api/agent/studio_project_from_reference", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ name, brief, source_uri: uri }),
  });
  if (!response.ok) throw new Error();
  return await response.json() as Project;
}

export function ProjectReferences({ selected, onSelect }: {
  selected: FamilyReference | null;
  onSelect: (item: FamilyReference | null) => void;
}) {
  const { t } = useT();
  const [query, setQuery] = useState("");
  const [items, setItems] = useState<FamilyReference[] | null>(null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<"unavailable" | "error" | null>(null);

  async function search() {
    if (!query.trim() || busy) return;
    setBusy(true);
    setItems(null);
    setError(null);
    try {
      const path = "/generation/api/agent/studio_family_references?" + new URLSearchParams({ query });
      const response = await fetch(path);
      if (!response.ok) throw new Error();
      const answer = await response.json();
      if (answer.ok) setItems(answer.items);
      else setError(["unreachable", "hub_unreachable", "app_down", "unavailable"].includes(answer.reason)
        ? "unavailable" : "error");
    } catch { setError("error"); }
    finally { setBusy(false); }
  }

  return (
    <details className="project-reference-search" open={selected ? true : undefined}>
      <summary>{t("projectFamilySearch")}</summary>
      {selected ? (
        <div className="row wrap">
          <strong>{selected.title}</strong>
          <FamilyText text={selected.uri} />
          <button type="button" className="btn sm" onClick={() => onSelect(null)}>{t("projectFamilyRemove")}</button>
        </div>
      ) : (
        <>
          <form className="row wrap" onSubmit={(event) => { event.preventDefault(); void search(); }}>
            <input aria-label={t("projectFamilyQuery")} placeholder={t("projectFamilyQuery")} value={query}
              onChange={(event) => setQuery(event.target.value)} />
            <button type="submit" className="btn" disabled={!query.trim() || busy}>{t("projectSearchAction")}</button>
          </form>
          {busy && <p role="status">{t("projectFamilyLoading")}</p>}
          {error && <p role="alert">{t(error === "unavailable" ? "projectFamilyStopped" : "projectFamilyError")}</p>}
          {items?.length === 0 && <p role="status">{t("projectFamilyEmpty")}</p>}
          {items && items.length > 0 && (
            <ul className="stack project-reference-results">
              {items.map(item => (
                <li className="row wrap" key={item.uri}>
                  <span className="grow"><strong>{item.title}</strong> <span className="muted">{item.app}</span></span>
                  <FamilyText text={item.uri} />
                  <button type="button" className="btn sm" onClick={() => onSelect(item)}>{t("projectFamilyUse")}</button>
                </li>
              ))}
            </ul>
          )}
        </>
      )}
    </details>
  );
}
