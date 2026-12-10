import "/api/family/related.js";
import { enhance, parts } from "/api/family/uri-links.js";

const words = {
  es: {
    arrived: title => `Abierto desde la familia: ${title}`,
    related: count => count ? `Relacionado (${count})` : "Relacionado",
    private: "Elemento privado: no se consulta la memoria.",
    waiting: "Sigue buscando…",
    stopped: "La memoria central no está en marcha.",
    failed: "La memoria central no ha podido contestar.",
  },
  en: {
    arrived: title => `Opened from the family: ${title}`,
    related: count => count ? `Related (${count})` : "Related",
    private: "Private item: the memory is not asked.",
    waiting: "Still looking…",
    stopped: "The central memory is not running.",
    failed: "The central memory could not answer.",
  },
};
const locale = () => document.documentElement.lang === "en" ? "en" : "es";
const motion = () => matchMedia("(prefers-reduced-motion: reduce)").matches ? "instant" : "smooth";
const arrival = new URL(location.href).searchParams.get("from") === "hoard";
let arrived = false;

function markArrival() {
  if (!arrival || arrived) return;
  const target = document.querySelector("[data-family-title]");
  if (!target) return;
  arrived = true;
  target.setAttribute("data-hoard-arrived", "");
  target.tabIndex = -1;
  target.focus({ preventScroll: true });
  target.scrollIntoView({ block: "center", behavior: motion() });
  const status = document.createElement("p");
  status.className = "family-sr";
  status.setAttribute("role", "status");
  document.body.append(status);
  requestAnimationFrame(() => { status.textContent = words[locale()].arrived(target.dataset.familyTitle); });
  setTimeout(() => { target.removeAttribute("data-hoard-arrived"); status.remove(); }, 4000);
}
if (arrival) {
  const observer = new MutationObserver(() => {
    markArrival();
    if (arrived) observer.disconnect();
  });
  observer.observe(document.body, { childList: true, subtree: true });
  markArrival();
  if (arrived) observer.disconnect();
  // A later click within the SPA is a new navigation, even if the original item never loaded.
  window.addEventListener("hashchange", () => observer.disconnect(), { once: true });
}

class ProsperoRelated extends HTMLElement {
  static get observedAttributes() { return ["uri", "lang", "data-private"]; }

  connectedCallback() {
    this.panel = document.createElement("hoard-related");
    this.panel.setAttribute("limit", "6");
    this.panel.addEventListener("hoard-related-state", event => this.sync(event.detail.state));
    this.append(this.panel);
    this.linkController = enhance(this.panel.shadowRoot, { describe: false, observe: false, lang: locale() });
    // The vendored related panel has its own legacy opener. Hand its links to the same
    // resolver and window-opening flow that handles inline family addresses.
    this.open = event => {
      const anchor = event.composedPath().find(node => node.matches?.("a[data-hoard-uri]"));
      if (!anchor || !(event.button === 0 || (event.type === "auxclick" && event.button === 1))) return;
      event.preventDefault();
      event.stopImmediatePropagation();
      void this.linkController.open(anchor, { tab: event.ctrlKey || event.metaKey || event.button === 1 });
    };
    this.panel.shadowRoot.addEventListener("click", this.open, true);
    this.panel.shadowRoot.addEventListener("auxclick", this.open, true);
    this.jump = this.closest("[data-family-detail]")?.querySelector("[data-family-related-jump]");
    if (this.jump) {
      this.jump.addEventListener("click", this.show);
      this.jump.hidden = false;
    }
    this.attributeChangedCallback();
    this.sync(this.panel.state);
  }

  show = () => {
    this.scrollIntoView({ block: "center", behavior: motion() });
    const button = this.panel.shadowRoot.querySelector(".head");
    if (button?.getAttribute("aria-expanded") === "false") button.click();
    button?.focus({ preventScroll: true });
  };

  disconnectedCallback() {
    clearTimeout(this.waiting);
    if (this.jump) {
      this.jump.hidden = true;
      this.jump.removeEventListener("click", this.show);
    }
    this.linkController.disconnect();
    this.panel.remove();
    this.panel = null;
  }

  attributeChangedCallback() {
    if (!this.panel) return;
    this.panel.setAttribute("uri", this.getAttribute("uri") || "");
    this.panel.setAttribute("lang", this.getAttribute("lang") || locale());
    this.panel.setAttribute("private-label", words[locale()].private);
    this.linkController?.configure({ lang: this.getAttribute("lang") || locale() });
    this.sync(this.panel.state);
  }

  sync(state) {
    clearTimeout(this.waiting);
    const root = this.panel.shadowRoot;
    const t = words[this.getAttribute("lang") || locale()];
    const data = this.panel.data;
    const items = data?.items || [];
    if (this.jump) this.jump.textContent = t.related(items.length);
    if (state === "loading") {
      this.waiting = setTimeout(() => {
        const status = root.querySelector(".live");
        if (status) status.textContent = t.waiting;
      }, 1200);
    }
    if (state === "unavailable") {
      const note = root.querySelector(".note");
      if (note) note.textContent = data?.reason === "memory_unavailable" ? t.stopped : t.failed;
    }
    root.querySelectorAll("a[data-uri]").forEach(anchor => {
      const uri = anchor.dataset.uri;
      const item = items.find(row => row.uri === uri);
      if (!item || !parts(uri)?.id) {
        anchor.removeAttribute("href");
        return;
      }
      const full = item.locator ? uri + "#" + item.locator : uri;
      anchor.href = full;
      anchor.classList.add("hoard-uri");
      anchor.dataset.hoardUri = uri;
      if (item.locator) anchor.dataset.hoardLocator = item.locator;
      anchor.dataset.state = "known";
    });
  }
}
customElements.define("prospero-related", ProsperoRelated);
