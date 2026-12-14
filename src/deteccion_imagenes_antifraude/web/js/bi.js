/**
 * Utilidades compartidas por los tableros de inteligencia.
 *
 * El módulo carga ECharts, ApexCharts y Plotly sólo cuando una vista los
 * necesita, aplica el tema claro/oscuro y centraliza filtros, exportaciones,
 * pantalla completa y vistas guardadas. Ninguna visualización decide fraude:
 * todas describen prioridad, volumen y calidad del proceso humano.
 */

import { downloadBlob } from "./api.js";
import { esc, fmtNumber, fmtPct, pageHeader, toast } from "./components.js";

export const BI_TABS = [
  { key: "bi", title: "Resumen", href: "#/bi" },
  { key: "operations", title: "Operación", href: "#/operations" },
  { key: "risk", title: "Riesgo", href: "#/risk" },
  { key: "timeline", title: "Auditoría", href: "#/timeline" },
  { key: "model", title: "Analítica IA", href: "#/model" },
  { key: "explorer", title: "Casos", href: "#/explorer" },
  { key: "trends", title: "Tendencias", href: "#/trends" },
];

const FILTERS_KEY = "antifraude:bi-filters";
const BOOKMARKS_KEY = "antifraude:bi-bookmarks";

/**
 * Vistas predeterminadas: combinaciones curadas para recorrer el proyecto de
 * lo general a lo específico. No se guardan en el navegador ni se editan.
 */
export const PRESET_VIEWS = [
  {
    id: "preset:bi-pulse",
    name: "Resumen · Pulso de 30 días",
    route: "#/bi",
    filters: { days: 30 },
  },
  {
    id: "preset:bi-year",
    name: "Resumen · Histórico de 12 meses",
    route: "#/bi",
    filters: { days: 365 },
  },
  {
    id: "preset:operations-week",
    name: "Operación · Semana en curso",
    route: "#/operations",
    filters: { days: 7 },
  },
  {
    id: "preset:operations-critical",
    name: "Operación · Críticos pendientes",
    route: "#/operations",
    filters: { days: 30, risk: "critical", status: "pending" },
  },
  {
    id: "preset:risk-quarter",
    name: "Riesgo · Crítico del trimestre",
    route: "#/risk",
    filters: { days: 90, risk: "critical" },
  },
  {
    id: "preset:risk-review",
    name: "Riesgo · Alta prioridad en revisión",
    route: "#/risk",
    filters: { days: 30, risk: "high", status: "in_review" },
  },
  {
    id: "preset:explorer-fake",
    name: "Explorador · Clasificados Fake (90 días)",
    route: "#/explorer",
    filters: { days: 90, result: "fake" },
  },
  {
    id: "preset:explorer-year",
    name: "Explorador · Último año",
    route: "#/explorer",
    filters: { days: 365, sort: "newest" },
  },
];
const RANGES = [
  { days: 7, label: "7 días" },
  { days: 30, label: "30 días" },
  { days: 90, label: "90 días" },
  { days: 180, label: "6 meses" },
  { days: 365, label: "12 meses" },
];
const RISK_OPTIONS = [
  { value: "", label: "Todos los niveles" },
  { value: "critical", label: "Crítico" },
  { value: "high", label: "Alto" },
  { value: "medium", label: "Medio" },
  { value: "low", label: "Bajo" },
];
const STATUS_OPTIONS = [
  { value: "", label: "Todos los estados" },
  { value: "pending", label: "Pendiente" },
  { value: "in_review", label: "En revisión" },
  { value: "escalated", label: "Escalado" },
  { value: "closed", label: "Cerrado" },
  { value: "definitive", label: "Definitivo" },
  { value: "returned", label: "Devuelto" },
];
const RESULT_OPTIONS = [
  { value: "", label: "Real y Fake" },
  { value: "fake", label: "Fake" },
  { value: "real", label: "Real" },
];

const VENDOR = {
  echarts: "/static/vendor/echarts.min.js",
  apexcharts: "/static/vendor/apexcharts.min.js",
  plotly: "/static/vendor/plotly-basic.min.js",
};
const VENDOR_LOADING = new Map();
const PLOTLY_HOSTS = new Set();
const APEX_HOSTS = new Set();
const ECHART_HOSTS = new Set();

/**
 * Las bibliotecas conservan listeners globales de resize. Si un contenedor se
 * retira sin liberar su instancia, el resize mide nodos desconectados y produce
 * atributos `NaN`. Liberamos todo al cambiar de vista o de filtros.
 */
export function purgeCharts() {
  ECHART_HOSTS.forEach((host) => {
    try {
      host.__chartObserver?.disconnect();
      host.__echart?.dispose();
    } catch {
      /* la instancia ya no existe */
    }
  });
  ECHART_HOSTS.clear();
  APEX_HOSTS.forEach((host) => {
    try {
      host.__apex?.destroy();
    } catch {
      /* la instancia ya no existe */
    }
  });
  APEX_HOSTS.clear();
  if (window.Plotly) {
    PLOTLY_HOSTS.forEach((host) => {
      try {
        window.Plotly.purge(host);
      } catch {
        /* el nodo ya no existe */
      }
    });
  }
  PLOTLY_HOSTS.clear();
}

window.addEventListener("bi:teardown", purgeCharts);

/* ------------------------------------------------------------------ tema */
export function palette() {
  const dark = document.documentElement.dataset.theme === "dark";
  return {
    dark,
    ink: dark ? "#f0ece3" : "#16181c",
    inkSoft: dark ? "#d7d2c7" : "#33373d",
    muted: dark ? "#b3b1a9" : "#6d7178",
    line: dark ? "#3a404c" : "#e1dbce",
    surface: dark ? "#1b1f27" : "#fffdf9",
    paper: dark ? "#12151b" : "#f5f2ea",
    accent: dark ? "#e06678" : "#8b1a28",
    gold: dark ? "#e3bb6b" : "#a97c25",
    ok: dark ? "#70c79b" : "#2f6b4f",
    warn: dark ? "#e5a45a" : "#b05a12",
    info: dark ? "#74a9d8" : "#2c5f8a",
    critical: dark ? "#ff6b7a" : "#7c1018",
    risk: {
      critical: dark ? "#ff6b7a" : "#7c1018",
      high: dark ? "#eda05d" : "#b05a12",
      medium: dark ? "#e6ca6c" : "#d9b13b",
      low: dark ? "#70c79b" : "#2f6b4f",
    },
    result: {
      fake: dark ? "#e3bb6b" : "#a97c25",
      real: dark ? "#70c79b" : "#2f6b4f",
    },
  };
}

/* --------------------------------------------------------- carga de libs */
function loadScript(source) {
  if (VENDOR_LOADING.has(source)) return VENDOR_LOADING.get(source);
  const promise = new Promise((resolve, reject) => {
    const script = document.createElement("script");
    script.src = source;
    script.async = true;
    script.onload = () => resolve();
    script.onerror = () => reject(new Error(`No se pudo cargar ${source}`));
    document.head.append(script);
  });
  VENDOR_LOADING.set(source, promise);
  return promise;
}

export function ensureCharts(...names) {
  return Promise.all(names.map((name) => loadScript(VENDOR[name])));
}

/* --------------------------------------------------------------- tarjetas */
export function biHeader({ eyebrow = "Inteligencia operativa", title, subtitle = "", actions = "" }) {
  return pageHeader({ eyebrow, title, subtitle, actions });
}

export function biTabs(active) {
  return `
    <nav class="bi-tabs" aria-label="Secciones de inteligencia">
      ${BI_TABS.map(
        (tab) => `
          <a class="bi-tab${tab.key === active ? " is-active" : ""}" href="${tab.href}"
             ${tab.key === active ? 'aria-current="page"' : ""}>${esc(tab.title)}</a>
        `,
      ).join("")}
    </nav>
  `;
}

export function chartCard({
  title,
  subtitle = "",
  body = '<div class="card__body"><div class="bi-chart" data-chart></div></div>',
  footer = "",
  actions = "",
  className = "",
}) {
  const labeledBody = body.includes("aria-label")
    ? body
    : body.replace(
        "data-chart",
        `data-chart role="img" aria-label="${esc(title)}"`,
      );
  return `
    <article class="card bi-card ${className}" data-chart-card>
      <div class="card__head">
        <div>
          <h2>${esc(title)}</h2>
          ${subtitle ? `<p class="muted">${esc(subtitle)}</p>` : ""}
        </div>
        <div class="bi-card__actions">
          ${actions}
          <button class="icon-btn" type="button" data-chart-png title="Descargar visualización PNG"
            aria-label="Descargar visualización PNG">PNG</button>
          <button class="icon-btn" type="button" data-chart-fs title="Pantalla completa"
            aria-label="Pantalla completa">⛶</button>
        </div>
      </div>
      ${labeledBody}
      ${footer ? `<div class="card__body bi-card__foot">${footer}</div>` : ""}
    </article>
  `;
}

export function chartHost(extra = "") {
  return `<div class="card__body"><div class="bi-chart ${extra}" data-chart></div></div>`;
}

export function wireChartCards(scope) {
  scope.querySelectorAll("[data-chart-card]").forEach((card) => {
    const host = card.querySelector("[data-chart]");
    card.querySelector("[data-chart-png]")?.addEventListener("click", async (event) => {
      event.preventDefault();
      await downloadChartImage(host, slug(card.querySelector("h2")?.textContent || "grafico"));
    });
    card.querySelector("[data-chart-fs]")?.addEventListener("click", async (event) => {
      event.preventDefault();
      try {
        if (document.fullscreenElement) await document.exitFullscreen();
        else await card.requestFullscreen();
      } catch {
        toast("El navegador no permite pantalla completa aquí.", "warn");
      }
    });
  });
}

export async function downloadChartImage(host, name) {
  if (!host) return;
  try {
    let url = null;
    if (host.__echart) {
      url = host.__echart.getDataURL({
        type: "png",
        pixelRatio: 2,
        backgroundColor: palette().surface,
      });
    } else if (host.__apex) {
      const result = await host.__apex.dataURI();
      url = typeof result === "string" ? result : result?.imgURI;
    } else if (host.__plotly && window.Plotly) {
      url = await window.Plotly.toImage(host, { format: "png", width: 1280, height: 720 });
    } else if (host.querySelector("svg")) {
      url = await svgToPng(host.querySelector("svg"));
    }
    if (!url) {
      toast("Esta visualización no se puede exportar todavía.", "warn");
      return;
    }
    const link = document.createElement("a");
    link.href = url;
    link.download = `${name}.png`;
    document.body.append(link);
    link.click();
    link.remove();
  } catch {
    toast("No fue posible exportar la visualización.", "error");
  }
}

async function svgToPng(svg) {
  const clone = svg.cloneNode(true);
  if (!clone.getAttribute("xmlns")) clone.setAttribute("xmlns", "http://www.w3.org/2000/svg");
  const bounds = svg.getBoundingClientRect();
  const width = Math.max(600, Math.round(bounds.width || 720));
  const height = Math.max(320, Math.round(bounds.height || 320));
  const payload = new XMLSerializer().serializeToString(clone);
  const image = new Image();
  const source = `data:image/svg+xml;charset=utf-8,${encodeURIComponent(payload)}`;
  await new Promise((resolve, reject) => {
    image.onload = resolve;
    image.onerror = reject;
    image.src = source;
  });
  const canvas = document.createElement("canvas");
  canvas.width = width * 2;
  canvas.height = height * 2;
  const context = canvas.getContext("2d");
  context.fillStyle = palette().surface;
  context.fillRect(0, 0, canvas.width, canvas.height);
  context.drawImage(image, 0, 0, canvas.width, canvas.height);
  return canvas.toDataURL("image/png");
}

/* -------------------------------------------------------------- filtros */
export function defaultFilters() {
  return { days: 30, risk: "", status: "", result: "", assigned_to: "" };
}

export function loadFilters() {
  try {
    const stored = JSON.parse(sessionStorage.getItem(FILTERS_KEY) || "{}");
    return { ...defaultFilters(), ...stored };
  } catch {
    return defaultFilters();
  }
}

export function saveFilters(filters) {
  sessionStorage.setItem(FILTERS_KEY, JSON.stringify(filters));
}

export function filtersToQuery(filters) {
  return {
    days: filters.days || 30,
    risk: filters.risk || undefined,
    status: filters.status || undefined,
    result: filters.result || undefined,
    assigned_to: filters.assigned_to || undefined,
  };
}

export function filtersToCaseQuery(filters, extra = {}) {
  return {
    risk: filters.risk || undefined,
    status: filters.status || undefined,
    result: filters.result || undefined,
    assigned_to: filters.assigned_to || undefined,
    date_from: filters.date_from || undefined,
    date_to: filters.date_to || undefined,
    ...extra,
  };
}

export function filterBar({ filters, responsibles = [], compact = false }) {
  const options = (items, current) =>
    items
      .map(
        (item) =>
          `<option value="${esc(item.value)}" ${
            String(item.value) === String(current) ? "selected" : ""
          }>${esc(item.label)}</option>`,
      )
      .join("");
  const people = [
    { value: "", label: "Todos los responsables" },
    ...responsibles.map((item) => ({ value: item.email, label: item.full_name })),
  ];
  return `
    <form class="bi-filters${compact ? " bi-filters--compact" : ""}" data-bi-filters
      aria-label="Filtros globales">
      <label class="bi-filter">
        <span>Periodo</span>
        <select data-filter="days">
          ${RANGES.map(
            (range) =>
              `<option value="${range.days}" ${
                Number(filters.days) === range.days ? "selected" : ""
              }>${range.label}</option>`,
          ).join("")}
        </select>
      </label>
      <label class="bi-filter">
        <span>Riesgo</span>
        <select data-filter="risk">${options(RISK_OPTIONS, filters.risk)}</select>
      </label>
      <label class="bi-filter">
        <span>Estado</span>
        <select data-filter="status">${options(STATUS_OPTIONS, filters.status)}</select>
      </label>
      <label class="bi-filter">
        <span>Resultado</span>
        <select data-filter="result">${options(RESULT_OPTIONS, filters.result)}</select>
      </label>
      <label class="bi-filter">
        <span>Responsable</span>
        <select data-filter="assigned_to">${options(people, filters.assigned_to)}</select>
      </label>
      <div class="bi-filters__actions">
        <button class="btn btn--primary btn--sm" type="submit">Aplicar</button>
        <button class="btn btn--ghost btn--sm" type="button" data-filter-reset>Limpiar</button>
      </div>
    </form>
  `;
}

export function readFilterForm(scope, fallback = {}) {
  const form = scope.querySelector("[data-bi-filters]");
  const value = (key, def) => form?.querySelector(`[data-filter='${key}']`)?.value ?? def;
  return {
    days: Number(value("days", fallback.days || 30)),
    risk: String(value("risk", fallback.risk || "")),
    status: String(value("status", fallback.status || "")),
    result: String(value("result", fallback.result || "")),
    assigned_to: String(value("assigned_to", fallback.assigned_to || "")),
  };
}

export function applyFiltersToForm(scope, filters) {
  const form = scope.querySelector("[data-bi-filters]");
  if (!form) return;
  form.querySelectorAll("[data-filter]").forEach((field) => {
    field.value = String(filters?.[field.dataset.filter] ?? "");
  });
}

export function wireFilterBar(scope, filters, onChange) {
  const form = scope.querySelector("[data-bi-filters]");
  if (!form) return;
  form.addEventListener("submit", (event) => {
    event.preventDefault();
    const next = readFilterForm(scope, filters);
    saveFilters(next);
    onChange(next);
  });
  form.querySelector("[data-filter-reset]")?.addEventListener("click", () => {
    const next = defaultFilters();
    saveFilters(next);
    applyFiltersToForm(scope, next);
    onChange(next);
  });
}

export async function loadResponsibles(api) {
  try {
    return await api.cases.responsibles();
  } catch {
    return [];
  }
}

/* --------------------------------------------------------- vistas guardadas */
const BOOKMARK_LIMIT = 12;

function readBookmarks() {
  try {
    const parsed = JSON.parse(localStorage.getItem(BOOKMARKS_KEY) || "[]");
    return Array.isArray(parsed)
      ? parsed.filter((item) => item && item.id && item.name && item.route)
      : [];
  } catch {
    return [];
  }
}

function persistBookmarks(bookmarks) {
  try {
    localStorage.setItem(BOOKMARKS_KEY, JSON.stringify(bookmarks.slice(0, BOOKMARK_LIMIT)));
    return { ok: true };
  } catch {
    return {
      ok: false,
      error: "El navegador bloqueó el almacenamiento local: no se pudieron guardar las vistas.",
    };
  }
}

export function listBookmarks() {
  return readBookmarks();
}

export function normalizeBookmarkFilters(filters) {
  const normalized = {
    days: Number(filters?.days) || 30,
    risk: String(filters?.risk || ""),
    status: String(filters?.status || ""),
    result: String(filters?.result || ""),
    assigned_to: String(filters?.assigned_to || ""),
  };
  // El explorador usa además búsqueda, hash, fechas y orden.
  ["q", "hash", "date_from", "date_to", "sort"].forEach((key) => {
    if (filters?.[key]) normalized[key] = String(filters[key]);
  });
  return normalized;
}

export function dateDaysAgo(days) {
  const ms = Math.max(1, Number(days) || 30) * 86400000;
  return new Date(Date.now() - ms).toISOString().slice(0, 10);
}

/** Convierte una vista en los parámetros que entiende el explorador. */
export function explorerQuery(filters) {
  const params = new URLSearchParams();
  ["q", "hash", "status", "risk", "result", "assigned_to", "date_from", "date_to", "sort"].forEach(
    (key) => {
      if (filters?.[key]) params.set(key, String(filters[key]));
    },
  );
  if (!filters?.date_from && !filters?.date_to && filters?.days) {
    params.set("date_from", dateDaysAgo(filters.days));
  }
  return params.toString();
}

function routeWithFilters(route, filters) {
  if (route !== "#/explorer") return route;
  const query = explorerQuery(filters);
  return query ? `${route}?${query}` : route;
}

export function saveBookmark({ id = "", name, route, filters }) {
  const cleanName = String(name || "").trim();
  if (!cleanName) {
    return { ok: false, error: "Escribe un nombre para la vista." };
  }
  const bookmarks = readBookmarks();
  const duplicate = [...PRESET_VIEWS, ...bookmarks].find(
    (item) => item.id !== id && item.name.trim().toLowerCase() === cleanName.toLowerCase(),
  );
  if (duplicate) {
    return { ok: false, error: `Ya existe una vista llamada “${cleanName}”.` };
  }
  const item = {
    id: id || `view-${Date.now()}-${Math.random().toString(36).slice(2, 7)}`,
    name: cleanName.slice(0, 60),
    route,
    filters: normalizeBookmarkFilters(filters),
    updated_at: new Date().toISOString(),
  };
  const next = id
    ? bookmarks.map((entry) => (entry.id === id ? item : entry))
    : [item, ...bookmarks];
  const persisted = persistBookmarks(next);
  if (!persisted.ok) return persisted;
  return { ok: true, item, created: !id };
}

export function removeBookmark(id) {
  const bookmarks = readBookmarks();
  const next = bookmarks.filter((item) => item.id !== id);
  if (next.length === bookmarks.length) {
    return { ok: false, error: "La vista seleccionada ya no existe." };
  }
  const persisted = persistBookmarks(next);
  if (!persisted.ok) return persisted;
  return { ok: true };
}

function bookmarkOption(item) {
  return `<option value="${esc(item.id)}">${esc(item.name)} · ${esc(
    item.route.replace("#/", ""),
  )}</option>`;
}

function bookmarkOptions(selectedId = "") {
  const saved = readBookmarks();
  return `
    <option value="">Selecciona una vista</option>
    <optgroup label="Predeterminadas">
      ${PRESET_VIEWS.map(bookmarkOption).join("")}
    </optgroup>
    ${
      saved.length
        ? `<optgroup label="Mis vistas">${saved.map(bookmarkOption).join("")}</optgroup>`
        : ""
    }
  `;
}

export function bookmarkBar({ showSave = true } = {}) {
  return `
    <div class="bi-views" data-bi-views>
      <div class="bi-views__saved">
        <label class="bi-filter">
          <span>Vistas guardadas</span>
          <select data-bookmark-select aria-label="Vistas guardadas">
            ${bookmarkOptions()}
          </select>
        </label>
        <button class="btn btn--ghost btn--sm" type="button" data-bookmark-open>Abrir</button>
        <button class="btn btn--ghost btn--sm" type="button" data-bookmark-edit>Editar</button>
        <button class="btn btn--ghost btn--sm" type="button" data-bookmark-delete>
          Eliminar
        </button>
      </div>
      ${
        showSave
          ? `<div class="bi-views__save">
              <input class="input input--sm" data-bookmark-name maxlength="60"
                placeholder="Nombre de la vista" aria-label="Nombre de la vista" />
              <button class="btn btn--ghost btn--sm" type="button" data-bookmark-save>
                Guardar vista
              </button>
              <button class="btn btn--ghost btn--sm" type="button" data-bookmark-cancel hidden>
                Cancelar
              </button>
            </div>`
          : ""
      }
    </div>
  `;
}

export function wireBookmarks(scope, { route, getFilters, onApply }) {
  const bar = scope.querySelector("[data-bi-views]");
  if (!bar) return;
  const select = bar.querySelector("[data-bookmark-select]");
  const input = bar.querySelector("[data-bookmark-name]");
  const saveButton = bar.querySelector("[data-bookmark-save]");
  const cancelButton = bar.querySelector("[data-bookmark-cancel]");
  let editingId = "";

  const selected = () =>
    PRESET_VIEWS.find((item) => item.id === select?.value) ||
    readBookmarks().find((item) => item.id === select?.value);

  const resetEditor = () => {
    editingId = "";
    if (input) input.value = "";
    if (saveButton) saveButton.textContent = "Guardar vista";
    if (cancelButton) cancelButton.hidden = true;
  };

  const refresh = (selectedId = "") => {
    if (!select) return;
    select.innerHTML = bookmarkOptions();
    const exists = [...PRESET_VIEWS, ...readBookmarks()].some(
      (item) => item.id === selectedId,
    );
    select.value = exists ? selectedId : "";
  };

  // Delegación de eventos: el manejador sobrevive a cualquier re-render interno.
  bar.addEventListener("click", (event) => {
    const button = event.target.closest("button");
    if (!button) return;

    if (button.matches("[data-bookmark-open]")) {
      const item = selected();
      if (!item) {
        toast("Selecciona una vista guardada.", "warn");
        return;
      }
      saveFilters(item.filters);
      applyFiltersToForm(scope, item.filters);
      if (item.route === route) onApply?.(item.filters);
      else window.location.hash = routeWithFilters(item.route, item.filters);
      toast(`Vista “${item.name}” abierta.`, "ok");
      return;
    }

    if (button.matches("[data-bookmark-edit]")) {
      const item = selected();
      if (!item) {
        toast("Selecciona una vista guardada.", "warn");
        return;
      }
      if (PRESET_VIEWS.some((preset) => preset.id === item.id)) {
        toast("Las vistas predeterminadas no se pueden editar ni eliminar.", "warn");
        return;
      }
      editingId = item.id;
      if (input) {
        input.value = item.name;
        input.focus();
      }
      applyFiltersToForm(scope, item.filters);
      if (saveButton) saveButton.textContent = "Actualizar vista";
      if (cancelButton) cancelButton.hidden = false;
      return;
    }

    if (button.matches("[data-bookmark-delete]")) {
      const item = selected();
      if (!item) {
        toast("Selecciona una vista guardada.", "warn");
        return;
      }
      if (PRESET_VIEWS.some((preset) => preset.id === item.id)) {
        toast("Las vistas predeterminadas no se pueden editar ni eliminar.", "warn");
        return;
      }
      const result = removeBookmark(item.id);
      if (!result.ok) {
        toast(result.error, "error");
        return;
      }
      if (editingId === item.id) resetEditor();
      refresh();
      toast(`Vista “${item.name}” eliminada.`, "ok");
      return;
    }

    if (button.matches("[data-bookmark-save]")) {
      const result = saveBookmark({
        id: editingId,
        name: input?.value,
        route,
        filters: readFilterForm(scope, getFilters()),
      });
      if (!result.ok) {
        toast(result.error, "error");
        return;
      }
      toast(result.created ? "Vista guardada correctamente." : "Vista actualizada.", "ok");
      refresh(result.item.id);
      resetEditor();
      return;
    }

    if (button.matches("[data-bookmark-cancel]")) {
      resetEditor();
    }
  });
}

/* --------------------------------------------------------------- métricas */
export function kpiCard({ label, value, hint = "", tone = "accent", href = "" }) {
  const body = `
    <p class="kpi__label">${esc(label)}</p>
    <p class="kpi__value">${value}</p>
    ${hint ? `<p class="kpi__hint">${hint}</p>` : ""}
  `;
  if (href) {
    return `<a class="kpi kpi--${tone} bi-kpi" href="${esc(href)}">${body}</a>`;
  }
  return `<article class="kpi kpi--${tone} bi-kpi">${body}</article>`;
}

export function metricRow(label, value) {
  return `<div><dt>${esc(label)}</dt><dd>${value}</dd></div>`;
}

export function percent(value, digits = 1) {
  return fmtPct(value, digits);
}

export function number(value) {
  return fmtNumber(value);
}

export function shortDate(value) {
  const text = String(value || "");
  const parsed = new Date(`${text.slice(0, 10)}T00:00:00`);
  if (Number.isNaN(parsed.getTime())) return text;
  return `${parsed.getDate()}/${parsed.getMonth() + 1}`;
}

export function statusBadge(status, label) {
  return `<span class="badge badge--${esc(status)}">${esc(label || status)}</span>`;
}

/* ---------------------------------------------------------------- gráficos */
export async function mountEChart(host, option, { onClick } = {}) {
  if (!host || !host.isConnected) return null;
  if (!option) {
    emptyChart(host);
    return null;
  }
  try {
    await ensureCharts("echarts");
    if (!host.isConnected) return null;
    if (!window.echarts) throw new Error("ECharts no disponible");
    host.__echart?.dispose();
    const instance = window.echarts.init(host, null, { renderer: "canvas" });
    instance.setOption(option, true);
    if (onClick) instance.on("click", (event) => onClick(event));
    host.__echart = instance;
    ECHART_HOSTS.add(host);
    const observer = new ResizeObserver(() => instance.resize());
    observer.observe(host);
    host.__chartObserver?.disconnect();
    host.__chartObserver = observer;
    return instance;
  } catch {
    emptyChart(host, "No se pudo cargar la visualización.");
    return null;
  }
}

export async function mountApex(host, options) {
  if (!host || !host.isConnected) return null;
  try {
    await ensureCharts("apexcharts");
    if (!host.isConnected) return null;
    if (!window.ApexCharts) throw new Error("ApexCharts no disponible");
    host.__apex?.destroy();
    host.replaceChildren();
    const instance = new window.ApexCharts(host, options);
    await instance.render();
    host.__apex = instance;
    APEX_HOSTS.add(host);
    return instance;
  } catch {
    emptyChart(host, "No se pudo cargar la visualización.");
    return null;
  }
}

export async function mountPlotly(host, data, layout = {}, config = {}) {
  if (!host || !host.isConnected) return null;
  try {
    await ensureCharts("plotly");
    if (!host.isConnected) return null;
    if (!window.Plotly) throw new Error("Plotly no disponible");
    host.__plotly = true;
    PLOTLY_HOSTS.add(host);
    await window.Plotly.react(host, data, layout, {
      displaylogo: false,
      responsive: false,
      modeBarButtonsToRemove: ["lasso2d", "select2d"],
      ...config,
    });
    const observer = new ResizeObserver(() => {
      if (!host.isConnected || !host.clientWidth) return;
      try {
        window.Plotly.Plots.resize(host);
      } catch {
        /* el contenedor aún no tiene medidas estables */
      }
    });
    observer.observe(host);
    host.__plotlyObserver?.disconnect();
    host.__plotlyObserver = observer;
    return host;
  } catch {
    emptyChart(host, "No se pudo cargar la visualización.");
    return null;
  }
}

export function emptyChart(host, message = "Sin datos en el periodo seleccionado") {
  if (!host) return;
  host.replaceChildren();
  const box = document.createElement("div");
  box.className = "bi-empty";
  box.innerHTML = `<span aria-hidden="true">◇</span><p>${esc(message)}</p>`;
  host.append(box);
}

/**
 * Color del texto sobre celdas de calor: oscuro sobre tonos claros y claro
 * sobre tonos oscuros, para que el número sea legible en ambos temas.
 */
export function heatLabelColor(value, max, theme) {
  const ratio = Number(max) > 0 ? Number(value) / Number(max) : 0;
  const strong = ratio >= 0.7;
  if (theme.dark) return strong ? "#16181c" : theme.ink;
  return strong ? "#ffffff" : theme.ink;
}

export function baseChartOption() {
  const theme = palette();
  return {
    backgroundColor: "transparent",
    textStyle: { color: theme.inkSoft, fontFamily: "inherit" },
    grid: { left: 42, right: 20, top: 34, bottom: 36, containLabel: true },
    tooltip: {
      trigger: "axis",
      backgroundColor: theme.surface,
      borderColor: theme.line,
      textStyle: { color: theme.ink, fontSize: 12 },
    },
    legend: { textStyle: { color: theme.muted }, top: 0 },
  };
}

export function chartName(value) {
  return String(value || "caso")
    .toLowerCase()
    .normalize("NFD")
    .replace(/[\u0300-\u036f]/g, "")
    .replace(/[^a-z0-9]+/g, "-")
    .replace(/(^-|-$)/g, "");
}

function slug(value) {
  return chartName(value) || "grafico";
}

/* ------------------------------------------------------------ exportación */
export function exportMenu() {
  return `
    <div class="bi-export" role="group" aria-label="Exportar reporte ejecutivo">
      <span class="bi-export__label">Reporte ejecutivo</span>
      <button class="btn btn--ghost btn--sm" type="button" data-bi-export="xlsx">Excel</button>
      <button class="btn btn--ghost btn--sm" type="button" data-bi-export="csv">CSV</button>
      <button class="btn btn--ghost btn--sm" type="button" data-bi-export="pdf">PDF</button>
    </div>
  `;
}

export function wireExports(scope, { api, filters, canExport }) {
  if (!canExport) return;
  scope.querySelectorAll("[data-bi-export]").forEach((button) => {
    button.addEventListener("click", async () => {
      const format = button.dataset.biExport;
      const original = button.textContent;
      button.disabled = true;
      button.textContent = "Generando…";
      try {
        const blob = await api.analytics.exportReport(format, filtersToQuery(filters));
        downloadBlob(blob, `reporte-antifraude.${format}`);
        toast(`Reporte ${format.toUpperCase()} generado.`, "ok");
      } catch (error) {
        toast(error.message, "error");
      } finally {
        button.disabled = false;
        button.textContent = original;
      }
    });
  });
}

/* --------------------------------------------------------------- tablas */
export function caseRows(items, { onOpen = true } = {}) {
  if (!items?.length) {
    return `<tr><td colspan="6" class="bi-table__empty">Sin casos para este filtro.</td></tr>`;
  }
  return items
    .map(
      (item) => `
        <tr ${onOpen ? `data-goto-case="${esc(item.id)}" tabindex="0"` : ""}>
          <td>
            <div class="table__case">
              <strong>${esc(item.id)}</strong>
              <small>${esc(item.image_filename || "")}</small>
            </div>
          </td>
          <td>${esc(item.risk_label || item.risk_level_label || item.risk_level || "")}</td>
          <td>
            <div class="score-cell">
              <div class="score-bar"><i style="width:${Math.min(
                100,
                Number(item.score || 0) * 100,
              )}%"></i></div>
              <b>${Number(item.score || 0).toFixed(2)}</b>
            </div>
          </td>
          <td>${esc(item.status_label || item.status || "")}</td>
          <td>${esc(item.assigned_to_name || "Sin asignar")}</td>
          <td>${esc(item.created_at?.slice(0, 10) || "")}</td>
        </tr>
      `,
    )
    .join("");
}

export function wireCaseRows(scope, ctx) {
  scope.querySelectorAll("[data-goto-case]").forEach((row) => {
    const open = () => ctx.openCase(row.dataset.gotoCase);
    row.addEventListener("click", open);
    row.addEventListener("keydown", (event) => {
      if (event.key === "Enter") open();
    });
  });
}
