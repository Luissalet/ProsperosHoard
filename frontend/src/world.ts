/** Somebody of a world of the family, in the cast without describing them again, and which moment of the story they are of. */
import { api, type CastElement } from "./api";

interface Found { uri: string; name: string; at: { id: string } | null; card: Record<string, unknown> }
interface World {
  pick(options: { type: string; reads: string[]; title?: string }): Promise<Found | null>;
  made(result: { uri: string; type: string; title: string }, from: string, more?: { reads: string[] }): Promise<unknown>;
}
const world = () => (window as unknown as { hoardWorld?: World }).hoardWorld;
const READS = ["look", "clothes", "age"];
const PLACE = ["look", "mood", "layout"];
const KIND: Record<CastElement, string> = { character: "character", location: "place", prop: "item" };

/** The picture they have in their own app; null when there is none or the Hub is not open. */
async function portrait(uri: string): Promise<File | null> {
  const answer = await fetch(`/api/family/hub/api/things/preview?uri=${encodeURIComponent(uri)}`).then((r) => r.json()).catch(() => null);
  const pictures = (answer?.blocks ?? []).flatMap((block: { as: string; src?: string; url?: string; items?: unknown[] }) => (block.as === "gallery" ? block.items ?? [] : [block]))
    .filter((block: { as: string }) => block.as === "image") as Array<{ src?: string; url?: string }>;
  const src = pictures[0]?.src ?? pictures[0]?.url;
  if (!src) return null;
  const blob = await fetch(src.startsWith("/api/") && !src.startsWith("/api/family/") ? `/api/family/hub${src}` : src).then((r) => (r.ok ? r.blob() : null)).catch(() => null);
  return blob && blob.type.startsWith("image/") ? new File([blob], `retrato.${blob.type.split("/")[1]}`, { type: blob.type }) : null;
}

/** Returns the name of the member, or null when nobody was chosen. */
export async function pickFromWorld(project: string, element: CastElement): Promise<string | null> {
  const found = await world()?.pick({ type: KIND[element], reads: element === "location" ? PLACE : READS });
  if (!found) return null;
  const made = await api.castImport({ card: found.card, source_ref: found.uri, project, element });
  if (!made.existing && !made.canonical_asset_id && element === "character") {
    const file = await portrait(found.uri);
    if (file) {
      const asset = await api.upload(project, file);
      await api.updateCharacter(made.character_id, { canonical_asset_id: asset.id });
    }
  }
  if (!made.existing) await world()!.made({ uri: `hoard://prospero/character/${made.character_id}`, type: "character", title: made.name }, found.uri, { reads: element === "location" ? PLACE : READS }).catch(() => undefined);
  return made.name;
}
