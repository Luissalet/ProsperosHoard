/** How an engine is, in the words of the page; what is not listed is shown as it comes. */
export const engineState = (state: string, lang: string) => lang !== "es" ? state : ({ resolved: "listo", running: "en marcha", busy: "ocupado", starting: "arrancando", stopped: "parado",
  unavailable: "no disponible", missing: "falta", failed: "ha fallado", error: "ha fallado", disabled: "apagado", unknown: "sin comprobar" } as Record<string, string>)[state] || state;
