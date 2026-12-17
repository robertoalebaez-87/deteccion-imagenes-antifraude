/**
 * Componentes y utilidades de interfaz.
 * Todo el contenido dinámico se escapa antes de insertarse en el DOM.
 */

export function esc(value) {
  return String(value ?? "")
    .replaceAll("&", "&amp;")
    .replaceAll("<", "&lt;")
    .replaceAll(">", "&gt;")
    .replaceAll('"', "&quot;")
    .replaceAll("'", "&#39;");
}

const dateFmt = new Intl.DateTimeFormat("es", {
  day: "2-digit",
  month: "short",
  year: "numeric",
});
const dateTimeFmt = new Intl.DateTimeFormat("es", {
  day: "2-digit",
  month: "short",
  year: "numeric",
  hour: "2-digit",
  minute: "2-digit",
});
const numberFmt = new Intl.NumberFormat("es");

export function fmtDate(value) {
  if (!value) return "—";
  const parsed = new Date(value);
  return Number.isNaN(parsed.getTime()) ? "—" : dateFmt.format(parsed);
}

export function fmtDateTime(value) {
  if (!value) return "—";
  const parsed = new Date(value);
  return Number.isNaN(parsed.getTime()) ? "—" : dateTimeFmt.format(parsed);
}

export function fmtRelative(value) {
  if (!value) return "—";
  const parsed = new Date(value);
  if (Number.isNaN(parsed.getTime())) return "—";
  const seconds = Math.round((Date.now() - parsed.getTime()) / 1000);
  if (Math.abs(seconds) < 60) return "hace instantes";
  const minutes = Math.round(seconds / 60);
  if (Math.abs(minutes) < 60) return `hace ${minutes} min`;
  const hours = Math.round(minutes / 60);
  if (Math.abs(hours) < 24) return `hace ${hours} h`;
  const days = Math.round(hours / 24);
  if (Math.abs(days) < 30) return `hace ${days} d`;
  return fmtDate(value);
}

export function fmtNumber(value) {
  return numberFmt.format(Number(value || 0));
}

export function fmtPct(value, digits = 1) {
  return `${(Number(value || 0) * 100).toFixed(digits)}%`;
}

export function fmtBytes(value) {
  const size = Number(value || 0);
  if (size < 1024) return `${size} B`;
  if (size < 1024 * 1024) return `${(size / 1024).toFixed(1)} KB`;
  return `${(size / (1024 * 1024)).toFixed(1)} MB`;
}

export function fmtMs(value) {
  const ms = Number(value);
  if (!Number.isFinite(ms) || ms <= 0) return "—";
  if (ms >= 1000) return `${(ms / 1000).toFixed(2)} s`;
  return `${Math.round(ms)} ms`;
}

export function fmtDuration(seconds) {
  const value = Number(seconds);
  if (!Number.isFinite(value) || value <= 0) return "—";
  if (value < 60) return `${Math.round(value)} s`;
  if (value < 3600) return `${Math.round(value / 60)} min`;
  if (value < 86400) return `${(value / 3600).toFixed(1)} h`;
  return `${(value / 86400).toFixed(1)} d`;
}

/* --------------------------------------------------------------- badges */
const STATUS_LABELS = {
  pending: "Pendiente de asignación",
  in_review: "En análisis · analista",
  escalated: "Escalado a supervisor",
  closed: "Cerrado · pendiente de auditoría",
  definitive: "Cierre definitivo",
  returned: "Devuelto para revisión",
};

const VALIDATION_LABELS = {
  pending: "Pendiente de validación",
  confirmed: "Confirmada por auditoría",
  rejected: "Rechazada por auditoría",
};

const RISK_LABELS = {
  low: "Bajo",
  medium: "Medio",
  high: "Alto",
  critical: "Crítico",
};

const RESULT_LABELS = { real: "Real", fake: "Fake" };

export function badgeStatus(status) {
  return `<span class="badge badge--${esc(status)}"><span class="dot"></span>${
    STATUS_LABELS[status] || esc(status)
  }</span>`;
}

export function badgeRisk(risk) {
  return `<span class="badge badge--${esc(risk)}"><span class="dot"></span>${
    RISK_LABELS[risk] || esc(risk)
  }</span>`;
}

export function badgeResult(result) {
  return `<span class="badge badge--${esc(result)}">${RESULT_LABELS[result] || esc(result)}</span>`;
}

export function badgeDetection(status) {
  const labels = {
    detected: "Detectado",
    suspicious: "Sospechoso",
    inconclusive: "Inconcluso",
    not_detected: "No detectado",
    not_available: "No disponible",
    not_applicable: "No aplica",
  };
  return `<span class="badge badge--${esc(status)}">${labels[status] || esc(status)}</span>`;
}

export function statusLabel(status) {
  return STATUS_LABELS[status] || status;
}

export function badgeValidation(validation) {
  if (!validation) return "";
  return `<span class="badge badge--validation-${esc(validation)}">${
    VALIDATION_LABELS[validation] || esc(validation)
  }</span>`;
}

export function riskLabel(risk) {
  return RISK_LABELS[risk] || risk;
}

export function semaphore(risk) {
  const order = ["critical", "high", "medium", "low"];
  return `<span class="semaphore" title="Riesgo ${riskLabel(risk)}">${order
    .map((level) => `<i class="${level === risk ? `on--${level}` : ""}"></i>`)
    .join("")}</span>`;
}

/* ---------------------------------------------------------------- iconos */
const ICONS = {
  dashboard:
    '<rect x="3" y="3" width="7" height="9" rx="1.5"/><rect x="14" y="3" width="7" height="5" rx="1.5"/><rect x="14" y="12" width="7" height="9" rx="1.5"/><rect x="3" y="16" width="7" height="5" rx="1.5"/>',
  cases:
    '<path d="M4 7a2 2 0 0 1 2-2h4l2 2h6a2 2 0 0 1 2 2v8a2 2 0 0 1-2 2H6a2 2 0 0 1-2-2z"/><path d="M8 13h8"/>',
  analyze:
    '<path d="M12 3v12"/><path d="M7 8l5-5 5 5"/><path d="M4 17v2a2 2 0 0 0 2 2h12a2 2 0 0 0 2-2v-2"/>',
  audit:
    '<path d="M6 3h9l4 4v14H6z"/><path d="M14 3v5h5"/><path d="M9 12h7M9 16h7"/>',
  users:
    '<circle cx="9" cy="8" r="3.2"/><path d="M3 20c0-3 2.7-5 6-5s6 2 6 5"/><circle cx="17.5" cy="9" r="2.4"/><path d="M16 14.6c2.6.3 4.5 2.1 4.5 4.4"/>',
  settings:
    '<circle cx="12" cy="12" r="3"/><path d="M12 3v2.2M12 18.8V21M3 12h2.2M18.8 12H21M5.6 5.6l1.6 1.6M16.8 16.8l1.6 1.6M18.4 5.6l-1.6 1.6M7.2 16.8l-1.6 1.6"/>',
  chart:
    '<path d="M4 20V10"/><path d="M10 20V4"/><path d="M16 20v-7"/><path d="M22 20H2"/>',
  risk:
    '<path d="M12 3l9 16H3z"/><path d="M12 9v5"/><circle cx="12" cy="17" r=".6" fill="currentColor"/>',
  spark:
    '<path d="M4 18l4-7 3 3 4-8 5 12"/><path d="M4 21h16"/>',
  timeline:
    '<circle cx="6" cy="6" r="2.2"/><circle cx="6" cy="18" r="2.2"/><path d="M6 8.2v7.6"/><path d="M10 6h10M10 18h7"/>',
};

export function icon(name) {
  return `<svg class="nav__icon" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.6" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true">${
    ICONS[name] || ICONS.cases
  }</svg>`;
}

/* --------------------------------------------------------------- toasts */
export function toast(message, type = "info", timeout = 4200) {
  const host = document.getElementById("toasts");
  if (!host) return;
  const item = document.createElement("div");
  item.className = `toast toast--${type}`;
  item.setAttribute("role", type === "error" ? "alert" : "status");
  item.textContent = message;
  host.append(item);
  setTimeout(() => {
    item.style.opacity = "0";
    item.style.transform = "translateY(6px)";
    item.style.transition = "opacity .2s ease, transform .2s ease";
    setTimeout(() => item.remove(), 220);
  }, timeout);
}

/* ---------------------------------------------------------------- modal */
export function openModal({
  title,
  subtitle = "",
  body = "",
  footer = "",
  size = "",
  dismissible = true,
} = {}) {
  const root = document.getElementById("modal-root");
  const backdrop = document.createElement("div");
  backdrop.className = "modal-backdrop";
  backdrop.setAttribute("role", "presentation");

  const sizeClass = size ? ` modal--${size}` : "";
  backdrop.innerHTML = `
    <div class="modal${sizeClass}" role="dialog" aria-modal="true" aria-label="${esc(title)}">
      <div class="modal__head">
        <div>
          <h2>${esc(title)}</h2>
          ${subtitle ? `<p>${esc(subtitle)}</p>` : ""}
        </div>
        ${
          dismissible
            ? '<button class="modal__close" type="button" aria-label="Cerrar">×</button>'
            : ""
        }
      </div>
      <div class="modal__body"></div>
      ${footer ? '<div class="modal__foot"></div>' : ""}
    </div>
  `;

  const bodyHost = backdrop.querySelector(".modal__body");
  if (body instanceof Node) bodyHost.append(body);
  else bodyHost.innerHTML = body;

  const footerHost = backdrop.querySelector(".modal__foot");
  if (footerHost) {
    if (footer instanceof Node) footerHost.append(footer);
    else footerHost.innerHTML = footer;
  }

  const previousFocus = document.activeElement;
  const close = () => {
    backdrop.remove();
    document.removeEventListener("keydown", onKey);
    if (previousFocus instanceof HTMLElement) previousFocus.focus();
  };
  const focusables = () =>
    Array.from(
      backdrop.querySelectorAll(
        'a[href], button:not([disabled]), input:not([disabled]), select:not([disabled]), ' +
          'textarea:not([disabled]), [tabindex]:not([tabindex="-1"])',
      ),
    ).filter((node) => node.tabIndex >= 0 && node.getClientRects().length > 0);
  const onKey = (event) => {
    if (event.key === "Escape" && dismissible) {
      close();
      return;
    }
    if (event.key !== "Tab") return;
    // Solo el dialogo superior atrapa el foco; los anteriores quedan inertes.
    if (root.lastElementChild !== backdrop) return;
    const items = focusables();
    if (!items.length) return;
    const first = items[0];
    const last = items[items.length - 1];
    if (!backdrop.contains(document.activeElement)) {
      event.preventDefault();
      first.focus();
      return;
    }
    if (event.shiftKey && document.activeElement === first) {
      event.preventDefault();
      last.focus();
    } else if (!event.shiftKey && document.activeElement === last) {
      event.preventDefault();
      first.focus();
    }
  };

  backdrop.querySelector(".modal__close")?.addEventListener("click", close);
  if (dismissible) {
    backdrop.addEventListener("mousedown", (event) => {
      if (event.target === backdrop) close();
    });
  }
  document.addEventListener("keydown", onKey);
  root.append(backdrop);

  const focusable = backdrop.querySelector(
    "input, select, textarea, button:not(.modal__close), [href]",
  );
  if (focusable) setTimeout(() => focusable.focus(), 40);

  return { close, element: backdrop };
}

export function confirmDialog({
  title = "Confirmar acción",
  message = "",
  confirmLabel = "Confirmar",
  tone = "primary",
} = {}) {
  return new Promise((resolve) => {
    const modal = openModal({
      title,
      body: `<p class="muted" style="font-size:13.5px">${esc(message)}</p>`,
      footer: `
        <button class="btn" data-cancel>Cancelar</button>
        <button class="btn btn--${esc(tone)}" data-confirm>${esc(confirmLabel)}</button>
      `,
    });
    modal.element.querySelector("[data-cancel]").addEventListener("click", () => {
      modal.close();
      resolve(false);
    });
    modal.element.querySelector("[data-confirm]").addEventListener("click", () => {
      modal.close();
      resolve(true);
    });
  });
}

export function promptDialog({
  title,
  description = "",
  label = "Motivo",
  placeholder = "",
  required = true,
  confirmLabel = "Guardar",
  tone = "primary",
  minLength = 0,
} = {}) {
  return new Promise((resolve) => {
    const modal = openModal({
      title,
      subtitle: description,
      body: `
        <label class="field">
          <span class="field__label">${esc(label)}</span>
          <textarea class="textarea" data-input placeholder="${esc(placeholder)}"></textarea>
        </label>
        <p class="form-error" data-error hidden></p>
      `,
      footer: `
        <button class="btn" data-cancel>Cancelar</button>
        <button class="btn btn--${esc(tone)}" data-confirm>${esc(confirmLabel)}</button>
      `,
    });
    const input = modal.element.querySelector("[data-input]");
    const error = modal.element.querySelector("[data-error]");
    input.focus();

    const submit = () => {
      const value = input.value.trim();
      if (required && !value) {
        error.textContent = "Este campo es obligatorio.";
        error.hidden = false;
        return;
      }
      if (minLength && value.length < minLength) {
        error.textContent = `Escribe al menos ${minLength} caracteres.`;
        error.hidden = false;
        return;
      }
      modal.close();
      resolve(value);
    };

    modal.element.querySelector("[data-confirm]").addEventListener("click", submit);
    modal.element.querySelector("[data-cancel]").addEventListener("click", () => {
      modal.close();
      resolve(null);
    });
    input.addEventListener("keydown", (event) => {
      if (event.key === "Enter" && (event.metaKey || event.ctrlKey)) submit();
    });
  });
}

/* ------------------------------------------------------------- utilidades */
export function pageHeader({ eyebrow = "", title, subtitle = "", actions = "" }) {
  return `
    <header class="page-head">
      <div>
        ${eyebrow ? `<p class="eyebrow">${esc(eyebrow)}</p>` : ""}
        <h1>${esc(title)}</h1>
        ${subtitle ? `<p class="page-head__sub">${esc(subtitle)}</p>` : ""}
      </div>
      ${actions ? `<div class="page-head__actions">${actions}</div>` : ""}
    </header>
  `;
}

export function emptyState({ title = "Sin resultados", message = "", action = "", icon: glyph = "◇" }) {
  return `
    <div class="empty">
      <div class="empty__icon" aria-hidden="true">${esc(glyph)}</div>
      <h3>${esc(title)}</h3>
      ${message ? `<p>${esc(message)}</p>` : ""}
      ${action}
    </div>
  `;
}

export function skeletonTable(rows = 6) {
  return `<div style="padding:14px">${Array.from({ length: rows })
    .map(() => '<div class="skeleton skeleton--row"></div>')
    .join("")}</div>`;
}

export function setBusy(button, busy) {
  if (!button) return;
  button.classList.toggle("is-loading", busy);
  button.disabled = busy;
}

export function debounce(fn, delay = 320) {
  let timer = 0;
  return (...args) => {
    clearTimeout(timer);
    timer = setTimeout(() => fn(...args), delay);
  };
}

export function hasPermission(user, permission) {
  return Boolean(user?.permissions?.includes(permission));
}

export const PERMISSIONS = {
  analysisRun: "analysis:run",
  casesRead: "cases:read",
  casesComment: "cases:comment",
  casesTransition: "cases:transition",
  casesEscalate: "cases:escalate",
  casesDecide: "cases:decide",
  casesAudit: "cases:audit",
  casesReopen: "cases:reopen",
  casesAssign: "cases:assign",
  casesChangeRisk: "cases:change_risk",
  reportsGenerate: "reports:generate",
  reportsSend: "reports:send",
  auditRead: "audit:read",
  dashboardRead: "dashboard:read",
  exportRun: "export:run",
  usersManage: "users:manage",
  watchlistManage: "watchlist:manage",
};

/* ---------------------------------------------------------- mapa de calor */
/**
 * Visor de evidencia: la imagen original se muestra limpia por defecto y el
 * mapa de calor se apila encima con opacidad ajustable. Asi la foto no queda
 * tapada por el coloreado y el analista revela las zonas calidas a demanda.
 */
export function heatmapViewer({
  original = "",
  heatmap,
  alt = "Mapa de calor del análisis",
  compact = false,
}) {
  const base = original || heatmap;
  return `
    <figure class="heatmap${compact ? " heatmap--compact" : ""}" data-heatmap>
      <div class="heatmap__stage">
        <img class="heatmap__base" src="${esc(base)}" alt="Imagen original del caso" loading="lazy" />
        <img class="heatmap__overlay" src="${esc(heatmap)}" alt="${esc(alt)}" loading="lazy" />
      </div>
      <div class="heatmap__legend" aria-hidden="true">
        <span>Menor peso</span>
        <i></i>
        <span>Mayor peso</span>
      </div>
      <figcaption class="heatmap__controls">
        <label class="heatmap__slider">
          <span>Intensidad del mapa</span>
          <input type="range" min="0" max="100" step="5" value="0"
                 data-heat-opacity aria-label="Intensidad del mapa de calor" />
          <output data-heat-value>0%</output>
        </label>
        <a class="heatmap__link" href="${esc(heatmap)}" target="_blank" rel="noopener">
          Ver mapa
        </a>
      </figcaption>
    </figure>
  `;
}

export function wireHeatmapViewer(scope) {
  scope.querySelectorAll("[data-heatmap]").forEach((figure) => {
    const input = figure.querySelector("[data-heat-opacity]");
    const overlay = figure.querySelector(".heatmap__overlay");
    const output = figure.querySelector("[data-heat-value]");
    if (!input || !overlay) return;
    const apply = () => {
      const value = Number(input.value);
      overlay.style.opacity = String(value / 100);
      if (output) output.textContent = `${value}%`;
    };
    input.addEventListener("input", apply);
    apply();
  });
}

/**
 * Vista comparativa lado a lado: original, procesada (mapa al 100 %) y el mapa
 * de calor puro. El mapa solo indica zonas de mayor activacion del modelo; no
 * es una prueba forense ni un veredicto.
 */
export function heatmapComparison({
  original = "",
  heatmap,
  alt = "Mapa de activación del modelo",
}) {
  if (!heatmap) return "";
  return `
    <figure class="heatmap-compare" data-heatmap-compare>
      <div class="heatmap-compare__grid">
        <div class="heatmap-compare__panel">
          <div class="heatmap-compare__stage">
            <img src="${esc(original)}" alt="Imagen original del caso" loading="lazy" />
          </div>
          <figcaption>Imagen original</figcaption>
        </div>
        <div class="heatmap-compare__panel">
          <div class="heatmap-compare__stage">
            <img src="${esc(original)}" alt="" loading="lazy" />
            <img src="${esc(heatmap)}" alt="${esc(alt)}" loading="lazy" />
          </div>
          <figcaption>Imagen procesada · mapa al 100 %</figcaption>
        </div>
        <div class="heatmap-compare__panel">
          <div class="heatmap-compare__stage heatmap-compare__stage--dark">
            <img src="${esc(heatmap)}" alt="${esc(alt)}" loading="lazy" />
          </div>
          <figcaption>Mapa de calor</figcaption>
        </div>
      </div>
      <p class="muted" style="font-size:11.5px;margin-top:8px">
        El mapa resalta las zonas con mayor activación del modelo. No es una prueba
        forense ni un veredicto de fraude: la decisión final es del analista.
      </p>
    </figure>
  `;
}
