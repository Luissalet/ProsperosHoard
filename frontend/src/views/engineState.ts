/** How an engine is, in the words of the page; what is not listed is shown as it comes. */
export const engineState = (state: string, lang: string) => lang !== "es" ? state : ({ resolved: "listo", running: "en marcha", busy: "ocupado", starting: "arrancando", stopped: "parado",
  unavailable: "no disponible", missing: "falta", failed: "ha fallado", error: "ha fallado", disabled: "apagado", unknown: "sin comprobar" } as Record<string, string>)[state] || state;

/** Why an engine is as it is. The server says it in English; what is not listed is shown as it comes. */
const REASONS: [RegExp, string][] = [
  [/Faustus not reachable on configured\/default ports/g, "Faustus no contesta en sus puertos"],
  [/Ollama not reachable on (\d+)/g, "Ollama no contesta en el $1"],
  [/no loopback provider implemented for '(\w+)' outside explicit configuration\/Faustus/g, "no hay otro motor local para «$1»"],
  [/\w+ -> ComfyUI at ([\w.:]+), shared loopback server/g, "ComfyUI en $1, compartido con la familia"],
  [/(\w+) is not installed \(or set ([\w.]+) in ([\w.]+)\)/g, "$1 no está instalado, o falta decir dónde está $2 en $3"],
];
export const engineReason = (reason: string | null | undefined, lang: string) =>
  lang !== "es" || !reason ? reason || "" : REASONS.reduce((text, [found, said]) => text.replace(found, said), reason);
