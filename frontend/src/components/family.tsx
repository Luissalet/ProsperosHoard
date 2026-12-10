import { createElement, type ReactNode } from "react";
import { useT } from "../i18n";

export function Related({ kind, id }: {kind: string; id: string}) {
  const { lang } = useT();
  return createElement("prospero-related", { uri: `hoard://prospero/${kind}/${encodeURIComponent(id)}`, lang });
}

export function RelatedJump() {
  const { lang } = useT();
  return <button type="button" className="btn sm ghost" data-family-related-jump hidden>
    {lang === "es" ? "Relacionado" : "Related"}
  </button>;
}

export function FamilyText({ text }: {text?: string | null}) {
  return text ? createElement("hoard-links", { key: text }, text as ReactNode) : null;
}

export function MissingFamilyItem({ back }: {back: () => void}) {
  const { lang } = useT();
  const title = lang === "es" ? "Este elemento ya no está" : "This item is no longer available";
  return <section className="card" data-family-title={title}>
    <h1>{title}</h1>
    <button className="btn" type="button" onClick={back}>{lang === "es" ? "Volver a la lista" : "Back to the list"}</button>
  </section>;
}
