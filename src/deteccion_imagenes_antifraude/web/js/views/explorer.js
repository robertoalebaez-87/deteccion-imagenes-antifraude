/**
 * Explorador de casos con filtros avanzados y exportaciones.
 *
 * Es el punto de drill-through de los tableros: llega con filtros en la URL,
 * conserva la paginación del servidor y permite descargar el conjunto filtrado
 * sin alterar la decisión ni la evidencia de ningún caso.
 */

import { api, downloadBlob } from "../api.js";
import {
  badgeResult,
  badgeRisk,
  badgeStatus,
  debounce,
  emptyState,
  esc,
  fmtDate,
  fmtNumber,
  hasPermission,
  PERMISSIONS,
  setBusy,
  skeletonTable,
  toast,
} from "../components.js";
import {
  biHeader,
  biTabs,
  bookmarkBar,
  dateDaysAgo,
  exportMenu,
  filtersToQuery,
  loadFilters,
  wireBookmarks,
} from "../bi.js";

const DEFAULTS = {
  q: "",
  status: "",
  risk: "",
  result: "",
  assigned_to: "",
  hash: "",
  date_from: "",
  date_to: "",
  sort: "queue",
  page: 1,
  page_size: 25,
};

export async function renderExplorer(host, ctx) {
  const filters = { ...DEFAULTS, ...readParams() };
  const responsibles = await loadResponsibles();
  const canExport = hasPermission(ctx.state.user, PERMISSIONS.exportRun);

  host.innerHTML = `
    ${biTabs("explorer")}
    ${biHeader({
      eyebrow: "Exploración de casos",
      title: "Explorador avanzado",
      subtitle:
        "Consulta, cruza filtros y descarga el conjunto que necesites. La evidencia y la decisión humana permanecen intactas: sólo cambia la forma de mirarlas.",
      actions: `
        ${canExport ? exportMenu() : ""}
        ${
          hasPermission(ctx.state.user, PERMISSIONS.analysisRun)
            ? '<button class="btn btn--primary" data-action="new">Nuevo análisis</button>'
            : ""
        }
      `,
    })}
    <section class="card">
      <div class="card__body">
        <div class="toolbar bi-explorer__filters">
          <input class="input" type="search" placeholder="Buscar caso, archivo o responsable…"
            data-filter="q" value="${esc(filters.q)}" aria-label="Buscar" />
          <input class="input" type="search" placeholder="Hash SHA-256…" data-filter="hash"
            value="${esc(filters.hash)}" aria-label="Buscar por hash"
            style="max-width:180px;font-family:var(--mono);font-size:12px" />
          <select class="select" data-filter="status" aria-label="Estado">
            <option value="">Todos los estados</option>
            ${Object.entries({
              pending: "Pendiente de asignación",
              in_review: "En análisis · analista",
              escalated: "Escalado a supervisor",
              closed: "Cerrado · pendiente de auditoría",
              definitive: "Cierre definitivo",
              returned: "Devuelto para revisión",
            })
              .map(
                ([value, label]) =>
                  `<option value="${value}" ${
                    filters.status === value ? "selected" : ""
                  }>${label}</option>`,
              )
              .join("")}
          </select>
          <select class="select" data-filter="risk" aria-label="Riesgo">
            <option value="">Todo riesgo</option>
            ${Object.entries({ critical: "Crítico", high: "Alto", medium: "Medio", low: "Bajo" })
              .map(
                ([value, label]) =>
                  `<option value="${value}" ${
                    filters.risk === value ? "selected" : ""
                  }>${label}</option>`,
              )
              .join("")}
          </select>
          <select class="select" data-filter="result" aria-label="Resultado">
            <option value="">Todo resultado</option>
            <option value="fake" ${filters.result === "fake" ? "selected" : ""}>Fake</option>
            <option value="real" ${filters.result === "real" ? "selected" : ""}>Real</option>
          </select>
          <select class="select" data-filter="assigned_to" aria-label="Responsable">
            <option value="">Todos los responsables</option>
            ${responsibles
              .map(
                (user) =>
                  `<option value="${esc(user.email)}" ${
                    filters.assigned_to === user.email ? "selected" : ""
                  }>${esc(user.full_name)}</option>`,
              )
              .join("")}
          </select>
          <input class="input" type="date" data-filter="date_from"
            value="${esc(filters.date_from)}" aria-label="Desde" />
          <input class="input" type="date" data-filter="date_to"
            value="${esc(filters.date_to)}" aria-label="Hasta" />
          <span class="toolbar__spacer"></span>
          <select class="select" data-filter="sort" aria-label="Orden">
            <option value="queue" ${filters.sort === "queue" ? "selected" : ""}>Cola inteligente</option>
            <option value="newest" ${filters.sort === "newest" ? "selected" : ""}>Más recientes</option>
            <option value="oldest" ${filters.sort === "oldest" ? "selected" : ""}>Más antiguos</option>
            <option value="score_desc" ${filters.sort === "score_desc" ? "selected" : ""}>Score mayor</option>
            <option value="score_asc" ${filters.sort === "score_asc" ? "selected" : ""}>Score menor</option>
            <option value="risk" ${filters.sort === "risk" ? "selected" : ""}>Riesgo</option>
            <option value="updated" ${filters.sort === "updated" ? "selected" : ""}>Actualizados</option>
          </select>
        </div>
        <div class="bi-chip-row" data-active-filters></div>
      </div>
    </section>
    <section class="card" style="margin-top:16px" data-semantic>
      <div class="card__head">
        <div>
          <h2>Búsqueda semántica</h2>
          <p class="muted">
            Encuentra casos por significado, no solo por palabras exactas. Usa embeddings
            locales; si no hay proveedor configurado, lo declara en lugar de simularlo.
          </p>
        </div>
        ${
          hasPermission(ctx.state.user, PERMISSIONS.analysisRun)
            ? '<button class="btn btn--ghost btn--sm" type="button" data-semantic-index>Indexar casos</button>'
            : ""
        }
      </div>
      <div class="card__body">
        <form class="toolbar" data-semantic-form>
          <input
            class="input"
            type="search"
            name="query"
            placeholder="Ej.: documento con totales alterados…"
            aria-label="Búsqueda semántica"
          />
          <button class="btn btn--primary" type="submit">Buscar</button>
        </form>
        <div data-semantic-results style="margin-top:12px"></div>
      </div>
    </section>

    <div style="margin-top:16px">${bookmarkBar()}</div>
    <section class="card" style="margin-top:16px">
      <div data-table>${skeletonTable(8)}</div>
      <div class="pagination" data-pagination hidden></div>
    </section>
  `;

  const tableHost = host.querySelector("[data-table]");
  const pagination = host.querySelector("[data-pagination]");
  const chips = host.querySelector("[data-active-filters]");

  host.querySelector("[data-action='new']")?.addEventListener("click", () => {
    ctx.navigate("#/analyze");
  });
  wireSemantic(host, ctx);

  const exportParams = () => ({
    status: filters.status,
    risk: filters.risk,
    result: filters.result,
    assigned_to: filters.assigned_to,
    hash: filters.hash,
    date_from: filters.date_from,
    date_to: filters.date_to,
    q: filters.q,
    sort: filters.sort,
  });

  host.querySelectorAll("[data-bi-export]").forEach((button) => {
    button.addEventListener("click", async () => {
      const format = button.dataset.biExport;
      const original = button.textContent;
      button.disabled = true;
      button.textContent = "Generando…";
      try {
        if (format === "csv") {
          const blob = await api.cases.exportCsv(exportParams());
          downloadBlob(blob, `casos-${new Date().toISOString().slice(0, 10)}.csv`);
        } else {
          const blob = await api.analytics.exportReport(
            format,
            filtersToQuery(loadFilters()),
          );
          downloadBlob(blob, `reporte-antifraude.${format}`);
        }
        toast(`Exportación ${format.toUpperCase()} generada.`, "ok");
      } catch (error) {
        toast(error.message, "error");
      } finally {
        button.disabled = false;
        button.textContent = original;
      }
    });
  });

  const reload = () => {
    filters.page = 1;
    load();
  };

  host.querySelectorAll("[data-filter]").forEach((input) => {
    const apply = () => {
      filters[input.dataset.filter] = input.value;
      reload();
    };
    if (input.tagName === "SELECT" || input.type === "date") {
      input.addEventListener("change", apply);
    } else {
      input.addEventListener("input", debounce(apply, 320));
    }
  });

  const paintChips = () => {
    const entries = Object.entries(filters).filter(
      ([key, value]) =>
        !["page", "page_size", "sort"].includes(key) && String(value || "").trim() !== "",
    );
    chips.innerHTML = entries.length
      ? entries
          .map(
            ([key, value]) => `
              <span class="bi-chip">${esc(chipLabel(key))}: ${esc(value)}
                <button type="button" data-chip="${esc(key)}" aria-label="Quitar filtro">×</button>
              </span>
            `,
          )
          .join("")
      : "";
    chips.querySelectorAll("[data-chip]").forEach((button) => {
      button.addEventListener("click", () => {
        const key = button.dataset.chip;
        filters[key] = DEFAULTS[key];
        filters.page = 1;
        const field = host.querySelector(`[data-filter="${key}"]`);
        if (field) field.value = DEFAULTS[key];
        load();
      });
    });
  };

  const load = async () => {
    paintChips();
    tableHost.innerHTML = skeletonTable(8);
    pagination.hidden = true;
    try {
      const data = await api.cases.list(filters);
      writeParams(filters);
      if (!data.items.length) {
        tableHost.innerHTML = emptyState({
          title: "No hay casos con estos filtros",
          message: "Ajusta los criterios o limpia los filtros para ampliar la búsqueda.",
          action: '<button class="btn" data-clear>Limpiar filtros</button>',
        });
        tableHost.querySelector("[data-clear]")?.addEventListener("click", () => {
          Object.assign(filters, DEFAULTS);
          renderExplorer(host, ctx);
        });
        return;
      }
      tableHost.innerHTML = casesTable(data.items);
      tableHost.querySelectorAll("[data-case]").forEach((row) => {
        const open = () => ctx.openCase(row.dataset.case);
        row.addEventListener("click", open);
        row.addEventListener("keydown", (event) => {
          if (event.key === "Enter") open();
        });
      });
      renderPagination(data);
    } catch (error) {
      tableHost.innerHTML = `<div class="card__body"><p class="form-error">${esc(
        error.message,
      )}</p></div>`;
      toast(error.message, "error");
    }
  };

  const renderPagination = (data) => {
    const start = (data.page - 1) * data.page_size + 1;
    const end = Math.min(data.page * data.page_size, data.total);
    pagination.hidden = false;
    pagination.innerHTML = `
      <span>Mostrando <b>${start}–${end}</b> de <b>${fmtNumber(data.total)}</b> casos</span>
      <span class="pagination__btns">
        <button class="btn btn--sm" data-page="${data.page - 1}" ${
          data.page <= 1 ? "disabled" : ""
        }>Anterior</button>
        <button class="btn btn--sm" data-page="${data.page + 1}" ${
          data.page >= Math.max(1, data.pages) ? "disabled" : ""
        }>Siguiente</button>
      </span>
    `;
    pagination.querySelectorAll("[data-page]").forEach((button) => {
      button.addEventListener("click", () => {
        filters.page = Number(button.dataset.page);
        load();
      });
    });
  };

  const syncForm = () => {
    Object.keys(DEFAULTS).forEach((key) => {
      if (key === "page" || key === "page_size") return;
      const field = host.querySelector(`[data-filter="${key}"]`);
      if (field) field.value = filters[key] ?? DEFAULTS[key];
    });
  };

  const applySavedView = (next) => {
    const mapped = { ...next };
    if (!mapped.date_from && !mapped.date_to && mapped.days) {
      mapped.date_from = dateDaysAgo(mapped.days);
    }
    Object.assign(filters, DEFAULTS, {
      q: mapped.q || "",
      hash: mapped.hash || "",
      status: mapped.status || "",
      risk: mapped.risk || "",
      result: mapped.result || "",
      assigned_to: mapped.assigned_to || "",
      date_from: mapped.date_from || "",
      date_to: mapped.date_to || "",
      sort: mapped.sort || DEFAULTS.sort,
      page: 1,
      page_size: filters.page_size,
    });
    syncForm();
    load();
  };

  wireBookmarks(host, {
    route: "#/explorer",
    getFilters: () => ({ ...filters }),
    onApply: applySavedView,
  });

  await load();
}

function casesTable(items) {
  return `
    <div class="table-wrap">
      <table class="table">
        <thead>
          <tr>
            <th>Caso</th><th>Resultado</th><th>Score</th><th>Riesgo</th>
            <th>Estado</th><th>Responsable</th><th>Creado</th><th></th>
          </tr>
        </thead>
        <tbody>
          ${items
            .map(
              (item) => `
                <tr data-case="${esc(item.id)}" tabindex="0">
                  <td>
                    <div class="table__case">
                      <strong>${esc(item.id)}</strong>
                      <small>${esc(item.image_filename || "")} · ${item.image_width}×${
                        item.image_height
                      }</small>
                    </div>
                  </td>
                  <td>${badgeResult(item.result)}</td>
                  <td>
                    <div class="score-cell">
                      <div class="score-bar"><i style="width:${Math.min(
                        100,
                        Number(item.score || 0) * 100,
                      )}%"></i></div>
                      <b>${Number(item.score || 0).toFixed(2)}</b>
                    </div>
                  </td>
                  <td>${badgeRisk(item.risk_level)}</td>
                  <td>${badgeStatus(item.status)}</td>
                  <td>${esc(item.assigned_to_name || "Sin asignar")}</td>
                  <td title="${esc(item.created_at)}">${esc(fmtDate(item.created_at))}</td>
                  <td style="text-align:right;color:var(--muted)">›</td>
                </tr>
              `,
            )
            .join("")}
        </tbody>
      </table>
    </div>
  `;
}

function chipLabel(key) {
  return (
    {
      q: "Búsqueda",
      hash: "Hash",
      status: "Estado",
      risk: "Riesgo",
      result: "Resultado",
      assigned_to: "Responsable",
      date_from: "Desde",
      date_to: "Hasta",
    }[key] || key
  );
}

function readParams() {
  const raw = location.hash.split("?")[1] || "";
  const params = new URLSearchParams(raw);
  const parsed = {};
  ["q", "status", "risk", "result", "assigned_to", "hash", "date_from", "date_to", "sort"].forEach(
    (key) => {
      const value = params.get(key);
      if (value) parsed[key] = value;
    },
  );
  return parsed;
}

function writeParams(filters) {
  const params = new URLSearchParams();
  ["q", "status", "risk", "result", "assigned_to", "hash", "date_from", "date_to", "sort"].forEach(
    (key) => {
      if (filters[key] && filters[key] !== DEFAULTS[key]) params.set(key, filters[key]);
    },
  );
  const encoded = params.toString();
  const next = `#/explorer${encoded ? `?${encoded}` : ""}`;
  if (location.hash !== next) {
    history.replaceState(null, "", next);
  }
}

async function loadResponsibles() {
  try {
    return await api.cases.responsibles();
  } catch {
    return [];
  }
}

async function wireSemantic(host, ctx) {
  const form = host.querySelector("[data-semantic-form]");
  const results = host.querySelector("[data-semantic-results]");
  const indexButton = host.querySelector("[data-semantic-index]");
  if (!form || !results) return;

  const render = (data) => {
    if (!data.available) {
      results.innerHTML = `<p class="muted" style="font-size:12.5px">Búsqueda semántica no disponible: ${esc(
        data.hint || "configura un proveedor de embeddings local.",
      )}</p>`;
      return;
    }
    if (!data.results.length) {
      results.innerHTML = `<p class="muted" style="font-size:12.5px">${esc(
        data.hint || "Sin coincidencias. Ajusta la consulta o indexa los casos.",
      )}</p>`;
      return;
    }
    results.innerHTML = `<div style="display:grid;gap:8px">
      ${data.results
        .map(
          (item) => `
        <button class="alert-item" type="button" data-semantic-case="${esc(
          item.case_id,
        )}" style="border:1px solid var(--line)">
          <span class="alert-item__title">
            ${esc(item.case_id)} · ${esc(item.filename)}
            <span class="muted">(${(Number(item.similarity) * 100).toFixed(1)} %)</span>
          </span>
          <span class="alert-item__detail">
            ${esc(item.status_label)} · ${esc(item.result_label)} · riesgo ${esc(
              item.risk_level,
            )} · score ${Number(item.score).toFixed(2)}
          </span>
        </button>`,
        )
        .join("")}
    </div>`;
    results.querySelectorAll("[data-semantic-case]").forEach((button) => {
      button.addEventListener("click", () => ctx.openCase(button.dataset.semanticCase));
    });
  };

  form.addEventListener("submit", async (event) => {
    event.preventDefault();
    const query = new FormData(form).get("query")?.toString().trim();
    if (!query) return;
    const button = form.querySelector("button[type='submit']");
    setBusy(button, true);
    try {
      render(await api.semanticSearch(query));
    } catch (error) {
      toast(error.message, "error");
    } finally {
      setBusy(button, false);
    }
  });

  indexButton?.addEventListener("click", async () => {
    setBusy(indexButton, true);
    try {
      const data = await api.semanticIndex();
      toast(
        data.available
          ? `Indexados ${data.indexed} casos (${data.skipped} sin cambios).`
          : "Configura un proveedor de embeddings local para indexar.",
        data.available ? "ok" : "warn",
      );
    } catch (error) {
      toast(error.message, "error");
    } finally {
      setBusy(indexButton, false);
    }
  });
}
