import { api, downloadBlob } from "../api.js";
import { dictate } from "../dictation.js";
import {
  PERMISSIONS,
  badgeDetection,
  badgeResult,
  badgeRisk,
  badgeStatus,
  badgeValidation,
  emptyState,
  esc,
  fmtBytes,
  fmtDate,
  fmtDateTime,
  fmtDuration,
  fmtMs,
  fmtNumber,
  fmtPct,
  hasPermission,
  heatmapComparison,
  heatmapViewer,
  openModal,
  pageHeader,
  promptDialog,
  setBusy,
  skeletonTable,
  statusLabel,
  toast,
  wireHeatmapViewer,
} from "../components.js";

const TRANSITIONS = {
  pending: [],
  in_review: ["escalated", "closed"],
  escalated: ["closed"],
  returned: ["escalated", "closed"],
  closed: [],
  definitive: ["in_review"],
};

const ACTION_LABELS = {
  in_review: "Reabrir caso",
  escalated: "Escalar a supervisor",
  closed: "Clasificar y cerrar",
};

const filters = {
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

function hasActiveFilters() {
  return Boolean(
    filters.q ||
      filters.status ||
      filters.risk ||
      filters.result ||
      filters.assigned_to ||
      filters.hash ||
      filters.date_from ||
      filters.date_to,
  );
}

async function loadResponsibles() {
  try {
    return await api.cases.responsibles();
  } catch {
    // El filtro es una ayuda: si falla, la bandeja sigue operando.
    return [];
  }
}

function responsibleFilter(users) {
  if (!users.length) return "";
  const options = users
    .map(
      (user) =>
        `<option value="${esc(user.email)}" ${
          filters.assigned_to === user.email ? "selected" : ""
        }>${esc(user.full_name)} · ${esc(user.role_label)}</option>`,
    )
    .join("");
  return `
    ${
      users.length > 8
        ? '<input class="input" type="search" data-responsible-search placeholder="Buscar responsable…" aria-label="Buscar responsable" style="max-width:190px" />'
        : ""
    }
    <select class="select" data-filter="assigned_to" aria-label="Responsable">
      <option value="">Todos los responsables</option>
      ${options}
    </select>
  `;
}

function wireResponsibleSearch(wrapper, users) {
  const search = wrapper.querySelector("[data-responsible-search]");
  const select = wrapper.querySelector("[data-filter='assigned_to']");
  if (!search || !select || !users.length) return;
  const option = (user) =>
    `<option value="${esc(user.email)}">${esc(user.full_name)} · ${esc(
      user.role_label,
    )}</option>`;
  search.addEventListener("input", () => {
    const needle = search.value.trim().toLowerCase();
    const matches = users.filter(
      (user) =>
        !needle ||
        user.full_name.toLowerCase().includes(needle) ||
        user.email.toLowerCase().includes(needle),
    );
    const current = filters.assigned_to;
    const selected = users.find((user) => user.email === current);
    // La selección aplicada nunca se pierde al escribir en el buscador.
    if (selected && !matches.some((user) => user.email === current)) {
      matches.unshift(selected);
    }
    select.innerHTML = `<option value="">Todos los responsables</option>${matches
      .map(option)
      .join("")}`;
    select.value = current;
  });
}

let lastTotal = 0;

function consumeSearch() {
  const saved = sessionStorage.getItem("antifraude:search");
  if (saved !== null) {
    sessionStorage.removeItem("antifraude:search");
    filters.q = saved;
    filters.page = 1;
  }
}

export async function renderCases(host, ctx) {
  consumeSearch();
  const responsibles = await loadResponsibles();
  const selected = new Set();
  host.innerHTML = pageHeader({
    eyebrow: "Gestión de casos",
    title: "Bandeja de revisión",
    subtitle:
      "Cada caso conserva su evidencia, explicación y trazabilidad. La prioridad orienta el trabajo; no dicta el veredicto.",
    actions: `
      ${
        hasPermission(ctx.state.user, PERMISSIONS.exportRun)
          ? '<button class="btn btn--ghost" data-action="export">Exportar CSV</button>'
          : ""
      }
      ${
        hasPermission(ctx.state.user, PERMISSIONS.analysisRun)
          ? '<button class="btn btn--primary" data-action="new">Nuevo análisis</button>'
          : ""
      }
    `,
  });

  const wrapper = document.createElement("section");
  wrapper.className = "card";
  wrapper.innerHTML = `
    <div class="toolbar">
      <input class="input" type="search" placeholder="Buscar caso, archivo o responsable…" data-filter="q" value="${esc(
        filters.q,
      )}" aria-label="Buscar" />
      <input class="input" type="search" placeholder="Hash SHA-256…" data-filter="hash"
        value="${esc(filters.hash)}" aria-label="Buscar por hash"
        title="Búsqueda exacta con el hash completo o parcial con un fragmento"
        style="max-width:190px;font-family:var(--mono);font-size:12px" />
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
      ${responsibleFilter(responsibles)}
      <input class="input" type="date" data-filter="date_from" value="${esc(
        filters.date_from,
      )}" aria-label="Desde" />
      <input class="input" type="date" data-filter="date_to" value="${esc(
        filters.date_to,
      )}" aria-label="Hasta" />
      <span class="toolbar__spacer"></span>
      <select class="select" data-filter="sort" aria-label="Orden">
        <option value="queue" ${filters.sort === "queue" ? "selected" : ""}>Cola inteligente</option>
        <option value="newest" ${filters.sort === "newest" ? "selected" : ""}>Más recientes</option>
        <option value="oldest" ${filters.sort === "oldest" ? "selected" : ""}>Más antiguos</option>
        <option value="score_desc" ${
          filters.sort === "score_desc" ? "selected" : ""
        }>Score mayor</option>
        <option value="score_asc" ${
          filters.sort === "score_asc" ? "selected" : ""
        }>Score menor</option>
        <option value="risk" ${filters.sort === "risk" ? "selected" : ""}>Riesgo</option>
        <option value="updated" ${filters.sort === "updated" ? "selected" : ""}>Actualizados</option>
      </select>
    </div>
    <div class="toolbar" data-bulk hidden>
      <span class="muted"><b data-bulk-count>0</b> seleccionados</span>
      <button class="btn btn--sm" type="button" data-bulk-action="assign">Asignar responsable</button>
      <button class="btn btn--sm" type="button" data-bulk-action="risk">Cambiar prioridad</button>
      <button class="btn btn--ghost btn--sm" type="button" data-bulk-clear>Limpiar</button>
    </div>
    <div data-table>${skeletonTable(7)}</div>
    <div class="pagination" data-pagination hidden></div>
  `;
  host.append(wrapper);

  host.querySelector("[data-action='new']")?.addEventListener("click", () => {
    ctx.navigate("#/analyze");
  });
  host.querySelector("[data-action='export']")?.addEventListener("click", async (event) => {
    const button = event.currentTarget;
    setBusy(button, true);
    try {
      const params = {
        status: filters.status,
        risk: filters.risk,
        result: filters.result,
        assigned_to: filters.assigned_to,
        hash: filters.hash,
        date_from: filters.date_from,
        date_to: filters.date_to,
        q: filters.q,
        sort: filters.sort,
      };
      const blob = await api.cases.exportCsv(params);
      downloadBlob(blob, `casos-${new Date().toISOString().slice(0, 10)}.csv`);
      toast("Exportación generada.", "ok");
    } catch (error) {
      toast(error.message, "error");
    } finally {
      setBusy(button, false);
    }
  });

  let debounceTimer = 0;
  wrapper.querySelectorAll("[data-filter]").forEach((input) => {
    const apply = () => {
      const key = input.dataset.filter;
      filters[key] = input.value;
      filters.page = 1;
      load();
    };
    if (input.tagName === "SELECT" || input.type === "date") {
      input.addEventListener("change", apply);
    } else {
      input.addEventListener("input", () => {
        clearTimeout(debounceTimer);
        debounceTimer = setTimeout(apply, 320);
      });
    }
  });
  wireResponsibleSearch(wrapper, responsibles);

  const tableHost = wrapper.querySelector("[data-table]");
  const pagination = wrapper.querySelector("[data-pagination]");
  const bulkBar = wrapper.querySelector("[data-bulk]");
  const bulkCount = wrapper.querySelector("[data-bulk-count]");

  const updateBulk = () => {
    bulkBar.hidden = selected.size === 0;
    bulkCount.textContent = String(selected.size);
    const boxes = [...tableHost.querySelectorAll("[data-select]")];
    const all = tableHost.querySelector("[data-select-all]");
    if (all) all.checked = boxes.length > 0 && boxes.every((box) => box.checked);
  };

  const load = async () => {
    selected.clear();
    updateBulk();
    tableHost.innerHTML = skeletonTable(7);
    pagination.hidden = true;
    try {
      const data = await api.cases.list(filters);
      lastTotal = data.total;
      if (!data.items.length) {
        const canAnalyze =
          hasPermission(ctx.state.user, PERMISSIONS.analysisRun) && !hasActiveFilters();
        tableHost.innerHTML = emptyState({
          title: "No hay casos con estos filtros",
          message: filters.hash
            ? "No hay casos con ese hash (exacto o parcial) y los filtros actuales."
            : filters.assigned_to
              ? "No hay casos asignados al responsable seleccionado con los filtros actuales."
              : lastTotal === 0 && !filters.q
                ? "Analiza una imagen para crear el primer caso auditable."
                : "Ajusta los filtros o limpia la búsqueda para ver más resultados.",
          action: canAnalyze
            ? '<button class="btn btn--primary" data-empty-action>Analizar imagen</button>'
            : '<button class="btn" data-empty-clear>Limpiar filtros</button>',
        });
        tableHost.querySelector("[data-empty-action]")?.addEventListener("click", () => {
          ctx.navigate("#/analyze");
        });
        tableHost.querySelector("[data-empty-clear]")?.addEventListener("click", () => {
          Object.assign(filters, {
            q: "",
            status: "",
            risk: "",
            result: "",
            assigned_to: "",
            hash: "",
            date_from: "",
            date_to: "",
            page: 1,
          });
          renderCases(host, ctx);
        });
        return;
      }
      tableHost.innerHTML = renderTable(data.items);
      const boxes = [...tableHost.querySelectorAll("[data-select]")];
      boxes.forEach((box) => {
        box.addEventListener("click", (event) => event.stopPropagation());
        box.addEventListener("change", () => {
          if (box.checked) selected.add(box.dataset.select);
          else selected.delete(box.dataset.select);
          updateBulk();
        });
      });
      tableHost.querySelector("[data-select-all]")?.addEventListener("change", (event) => {
        boxes.forEach((box) => {
          box.checked = event.currentTarget.checked;
          if (box.checked) selected.add(box.dataset.select);
          else selected.delete(box.dataset.select);
        });
        updateBulk();
      });
      tableHost.querySelectorAll("[data-case]").forEach((row) => {
        const open = () => openCaseDetail(row.dataset.case, ctx, load);
        row.addEventListener("click", open);
        row.addEventListener("keydown", (event) => {
          if (event.key === "Enter") open();
        });
      });
      renderPagination(pagination, data, load);
    } catch (error) {
      tableHost.innerHTML = `<div class="card__body"><p class="form-error">${esc(
        error.message,
      )}</p></div>`;
      toast(error.message, "error");
    }
  };

  wrapper.querySelector("[data-bulk-clear]").addEventListener("click", () => {
    selected.clear();
    tableHost.querySelectorAll("[data-select]").forEach((box) => {
      box.checked = false;
    });
    updateBulk();
  });

  wrapper.querySelector("[data-bulk-action='assign']").addEventListener("click", () => {
    if (!selected.size) return;
    const form = document.createElement("form");
    form.innerHTML = `
      <label class="field">
        <span class="field__label">Responsable</span>
        <select class="select" name="email">
          ${responsibles
            .map(
              (item) =>
                `<option value="${esc(item.email)}">${esc(item.full_name)} · ${esc(item.email)}</option>`,
            )
            .join("")}
        </select>
      </label>
      <p class="muted" style="font-size:12px;margin-top:8px">
        Se aplicará a ${selected.size} caso(s). Los que no permitan asignación se informarán aparte.
      </p>
    `;
    const dialog = openModal({
      title: "Asignar casos",
      subtitle: `${selected.size} caso(s) seleccionados`,
      body: form,
      footer:
        '<button class="btn" data-cancel type="button">Cancelar</button>' +
        '<button class="btn btn--primary" data-save type="button">Asignar</button>',
    });
    dialog.element.querySelector("[data-cancel]").addEventListener("click", dialog.close);
    dialog.element.querySelector("[data-save]").addEventListener("click", async (event) => {
      const button = event.currentTarget;
      setBusy(button, true);
      try {
        const result = await api.cases.bulkAssign([...selected], form.email.value);
        toast(
          `Asignados ${result.succeeded} de ${result.total}.`,
          result.failed ? "warn" : "ok",
        );
        dialog.close();
        selected.clear();
        await load();
      } catch (error) {
        toast(error.message, "error");
        setBusy(button, false);
      }
    });
  });

  wrapper.querySelector("[data-bulk-action='risk']").addEventListener("click", () => {
    if (!selected.size) return;
    const form = document.createElement("form");
    form.innerHTML = `
      <label class="field">
        <span class="field__label">Nueva prioridad</span>
        <select class="select" name="risk_level">
          <option value="low">Bajo</option>
          <option value="medium">Medio</option>
          <option value="high">Alto</option>
          <option value="critical">Crítico</option>
        </select>
      </label>
      <label class="field">
        <span class="field__label">Motivo</span>
        <textarea class="textarea" name="reason" maxlength="2000"
          placeholder="Contexto del ajuste de prioridad…"></textarea>
      </label>
    `;
    const dialog = openModal({
      title: "Cambiar prioridad",
      subtitle: `${selected.size} caso(s) seleccionados`,
      body: form,
      footer:
        '<button class="btn" data-cancel type="button">Cancelar</button>' +
        '<button class="btn btn--primary" data-save type="button">Aplicar</button>',
    });
    dialog.element.querySelector("[data-cancel]").addEventListener("click", dialog.close);
    dialog.element.querySelector("[data-save]").addEventListener("click", async (event) => {
      const button = event.currentTarget;
      setBusy(button, true);
      try {
        const result = await api.cases.bulkRisk(
          [...selected],
          form.risk_level.value,
          form.reason.value.trim(),
        );
        toast(
          `Actualizados ${result.succeeded} de ${result.total}.`,
          result.failed ? "warn" : "ok",
        );
        dialog.close();
        selected.clear();
        await load();
      } catch (error) {
        toast(error.message, "error");
        setBusy(button, false);
      }
    });
  });

  await load();
}

function renderTable(items) {
  return `
    <div class="table-wrap">
      <table class="table">
        <thead>
          <tr>
            <th style="width:28px">
              <input type="checkbox" data-select-all aria-label="Seleccionar todos los casos de la página" />
            </th>
            <th>Caso</th><th>Resultado</th><th>Score</th><th>Riesgo</th>
            <th>Estado</th><th>Creado</th><th>Responsable</th><th></th>
          </tr>
        </thead>
        <tbody>
          ${items
            .map(
              (item) => `
            <tr data-case="${esc(item.id)}" tabindex="0">
              <td>
                <input type="checkbox" data-select="${esc(item.id)}" aria-label="Seleccionar caso ${esc(item.id)}" />
              </td>
              <td>
                <div class="table__case">
                  <strong>${esc(item.id)}</strong>
                  <small>${esc(item.image_filename)} · ${item.image_width}×${
                    item.image_height
                  }</small>
                </div>
              </td>
              <td>${badgeResult(item.result)}</td>
              <td>
                <div class="score-cell">
                  <div class="score-bar"><i style="width:${Math.min(
                    100,
                    item.score * 100,
                  )}%"></i></div>
                  <b>${Number(item.score).toFixed(2)}</b>
                </div>
              </td>
              <td>${badgeRisk(item.risk_level)}</td>
              <td>${badgeStatus(item.status)}</td>
              <td title="${esc(item.created_at)}">${esc(fmtDate(item.created_at))}</td>
              <td>${esc(item.assigned_to_name || "Sin asignar")}</td>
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

function renderPagination(host, data, reload) {
  const start = (data.page - 1) * data.page_size + 1;
  const end = Math.min(data.page * data.page_size, data.total);
  host.hidden = false;
  host.innerHTML = `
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
  host.querySelectorAll("[data-page]").forEach((button) => {
    button.addEventListener("click", () => {
      filters.page = Number(button.dataset.page);
      reload();
    });
  });
}

/* --------------------------------------------------------- detalle de caso */
export async function openCaseDetail(caseId, ctx, onChanged) {
  let data;
  try {
    data = await api.cases.get(caseId);
  } catch (error) {
    toast(error.message, "error");
    return;
  }

  const can = (permission) => hasPermission(ctx.state.user, permission);
  const body = document.createElement("div");

  body.innerHTML = `
    <div class="case-hero">
      <div>
        <p class="eyebrow">Caso</p>
        <p class="case-hero__id">${esc(data.id)}</p>
        <p class="muted" style="font-size:12px;margin-top:2px">${esc(
          data.status_detail_label,
        )}</p>
        <div class="case-hero__meta">
          <span>${badgeResult(data.result)}</span>
          <span>${badgeRisk(data.risk_level)}</span>
          <span>${badgeStatus(data.status)}</span>
          ${
            data.decision
              ? `<span><b>Clasificación</b> ${badgeResult(data.decision)}</span>`
              : ""
          }
          ${data.audit_validation ? `<span>${badgeValidation(data.audit_validation)}</span>` : ""}
          ${
            data.sla
              ? `<span class="badge badge--${esc(data.sla.state)}">${data.sla.emoji} ${esc(
                  data.sla.label,
                )}</span>`
              : ""
          }
          <span><b>Score</b> ${Number(data.score).toFixed(4)}</span>
          <span><b>Umbral</b> ${Number(data.threshold).toFixed(2)}</span>
        </div>
      </div>
      <div class="card" style="padding:14px">
        <p class="kpi__label">Archivo</p>
        <p style="font-size:13px;font-weight:600;overflow-wrap:anywhere">${esc(
          data.image_filename,
        )}</p>
        <p class="muted" style="font-size:11.5px;margin-top:4px">${esc(
          data.image_format.toUpperCase(),
        )} · ${data.image_width}×${data.image_height} · ${fmtBytes(data.image_size_bytes)}</p>
        <p class="muted" style="font-size:11px;margin-top:8px;font-family:var(--mono);overflow-wrap:anywhere">${esc(
          data.image_hash,
        )}</p>
      </div>
    </div>

    <div class="actions-grid" data-actions style="margin-bottom:14px"></div>

    <div class="card">
      <div class="tabs" role="tablist">
        ${[
          "Resumen",
          "Explicación",
          "Detectores",
          "Metadatos",
          "Evidencia digital",
          "Observaciones",
          "Historial",
          "Retroalimentación",
          "Vinculados",
        ]
          .map(
            (label, index) =>
              `<button class="tab ${index === 0 ? "is-active" : ""}" role="tab"
                 id="case-tab-${index + 1}" aria-selected="${index === 0}"
                 aria-controls="case-panel-${index + 1}" tabindex="${index === 0 ? 0 : -1}"
                 data-tab="${index + 1}">${label}</button>`,
          )
          .join("")}
      </div>
      <div data-panels>
        ${renderSummary(data)}
        ${renderExplanation(data)}
        ${renderDetections(data.detections)}
        ${renderMetadata(data.metadata)}
        ${renderEvidence(data)}
        ${renderNotes(data, ctx)}
        ${renderHistory(data.history)}
        ${renderFeedback(data, ctx)}
        ${renderLinks(data, ctx)}
      </div>
    </div>
  `;

  wireHeatmapViewer(body);

  const modal = openModal({
    title: "Detalle del caso",
    subtitle: "Evidencia, explicabilidad y trazabilidad en una sola vista.",
    body,
    size: "xl",
  });

  // El asistente global sigue el caso abierto, se cierre por donde se cierre.
  const closeModal = modal.close;
  modal.close = () => {
    closeModal();
    window.dispatchEvent(new CustomEvent("case:context", { detail: { caseId: null } }));
  };
  window.dispatchEvent(new CustomEvent("case:context", { detail: { caseId } }));

  const tabs = [...body.querySelectorAll("[role='tab']")];
  const panels = [...body.querySelectorAll("[data-panel]")];
  panels.forEach((panel) => {
    panel.setAttribute("role", "tabpanel");
    panel.id = `case-panel-${panel.dataset.panel}`;
    panel.setAttribute("aria-labelledby", `case-tab-${panel.dataset.panel}`);
  });

  const activateTab = (tab) => {
    tabs.forEach((item) => {
      const active = item === tab;
      item.classList.toggle("is-active", active);
      item.setAttribute("aria-selected", String(active));
      item.tabIndex = active ? 0 : -1;
    });
    panels.forEach((panel) => {
      panel.hidden = panel.dataset.panel !== tab.dataset.tab;
    });
  };

  tabs.forEach((tab) => {
    tab.addEventListener("click", () => activateTab(tab));
    tab.addEventListener("keydown", (event) => {
      const index = tabs.indexOf(tab);
      let target = null;
      if (event.key === "ArrowRight") target = tabs[(index + 1) % tabs.length];
      if (event.key === "ArrowLeft") target = tabs[(index - 1 + tabs.length) % tabs.length];
      if (event.key === "Home") target = tabs[0];
      if (event.key === "End") target = tabs[tabs.length - 1];
      if (!target) return;
      event.preventDefault();
      activateTab(target);
      target.focus();
    });
  });

  body.querySelectorAll("[data-similar-case]").forEach((button) => {
    button.addEventListener("click", () => {
      modal.close();
      ctx.openCase(button.dataset.similarCase);
    });
  });
  wireActions(body, data, ctx, modal, onChanged);
  wireNotes(body, data, ctx, modal, onChanged);
  wireFeedback(body, data, ctx, onChanged);
  wireLinks(body, data, ctx, modal, onChanged);
}

function renderSummary(data) {
  return `
    <section data-panel="1" class="tab-panel">
      <div class="grid grid--two">
        <div class="evidence">
          ${
            data.heatmap_url
              ? heatmapViewer({
                  original: data.image_url || "",
                  heatmap: data.heatmap_url,
                })
              : data.image_url
                ? `<div class="evidence__frame">
                     <img src="${esc(data.image_url)}" alt="Imagen original del caso" loading="lazy" />
                   </div>`
                : '<div class="chart-empty">Imagen original no disponible</div>'
          }
        </div>
        <div>
          <dl class="kv">
            <div><dt>Resultado (tau)</dt><dd><b>${esc(data.result_label)}</b></dd></div>
            <div><dt>Prioridad</dt><dd>${badgeRisk(data.risk_level)}</dd></div>
            <div><dt>Estado</dt><dd>${badgeStatus(data.status)}</dd></div>
            <div><dt>Detalle del estado</dt><dd>${esc(data.status_detail_label)}</dd></div>
            <div><dt>Nivel de revisión</dt><dd>${esc(
              data.review_level_label || "Nivel 1 · Analista",
            )}</dd></div>
            ${
              data.sla
                ? `<div><dt>SLA</dt><dd>${data.sla.emoji} ${esc(data.sla.label)}</dd></div>
                   <div><dt>Tiempo de asignación</dt><dd>${fmtDuration(
                     data.sla.assignment_seconds,
                   )}</dd></div>
                   <div><dt>Tiempo de revisión</dt><dd>${fmtDuration(
                     data.sla.review_seconds,
                   )}</dd></div>
                   <div><dt>Tiempo de cierre</dt><dd>${fmtDuration(
                     data.sla.close_seconds,
                   )}</dd></div>`
                : ""
            }
            <div><dt>Clasificación humana</dt><dd>${
              data.decision ? badgeResult(data.decision) : "Pendiente"
            }</dd></div>
            <div><dt>Decidido por</dt><dd>${esc(data.decision_by_name || "—")}</dd></div>
            <div><dt>Fecha de decisión</dt><dd>${esc(
              fmtDateTime(data.decision_at),
            )}</dd></div>
            <div><dt>Validación del auditor</dt><dd>${
              data.audit_validation ? badgeValidation(data.audit_validation) : "No aplica"
            }</dd></div>
            <div><dt>Validado por</dt><dd>${esc(data.audit_validated_by_name || "—")}</dd></div>
            ${
              data.audit_validation_note
                ? `<div><dt>Nota de validación</dt><dd>${esc(
                    data.audit_validation_note,
                  )}</dd></div>`
                : ""
            }
            <div><dt>Baja confianza</dt><dd>${data.low_confidence ? "Sí" : "No"}</dd></div>
            <div><dt>Modelo</dt><dd>${esc(data.model_version)}</dd></div>
            <div><dt>Fuente</dt><dd>${esc(data.source)}</dd></div>
            <div><dt>Latencia</dt><dd>${fmtMs(data.latency_ms)}</dd></div>
            <div><dt>Línea auditable</dt><dd>#${esc(data.audit_line)}</dd></div>
            <div><dt>Retención</dt><dd>${esc(data.retention_days)} días</dd></div>
            <div><dt>Creado por</dt><dd>${esc(data.created_by_name)}</dd></div>
            <div><dt>Responsable</dt><dd>${esc(data.assigned_to_name || "Sin asignar")}</dd></div>
            <div><dt>Creado</dt><dd>${esc(fmtDateTime(data.created_at))}</dd></div>
            ${
              data.closed_at
                ? `<div><dt>Cerrado</dt><dd>${esc(fmtDateTime(data.closed_at))}${
                    data.closed_by ? ` · ${esc(data.closed_by)}` : ""
                  }</dd></div>`
                : ""
            }
            ${
              data.resolution
                ? `<div><dt>Resolución</dt><dd>${esc(data.resolution)}</dd></div>`
                : ""
            }
          </dl>
          <div style="margin-top:18px">
            <p class="kpi__label">Recomendación</p>
            <p style="margin-top:4px;font-size:13.5px">${esc(
              data.recommendation === "review_priority"
                ? "Revisión prioritaria sugerida por el score."
                : "Flujo estándar de revisión.",
            )}</p>
          </div>
        </div>
      </div>
    </section>
  `;
}

function renderExplanation(data) {
  const explanation = data.explanation || {};
  const factors = explanation.factors || [];
  const signals = explanation.signals || [];
  const limitations = explanation.limitations || [];
  return `
    <section data-panel="2" class="tab-panel" hidden>
      ${
        explanation.human_summary
          ? `<p style="font-size:14px;line-height:1.65">${esc(explanation.human_summary)}</p>`
          : '<p class="muted">Sin explicación registrada para este caso.</p>'
      }
      ${
        signals.length
          ? `<h3 style="font-size:16px;margin:22px 0 8px">Señales observadas</h3>
             <ul style="margin:0;padding-left:18px;display:grid;gap:6px;font-size:13px">
               ${signals.map((item) => `<li>${esc(item)}</li>`).join("")}
             </ul>`
          : ""
      }
      ${
        factors.length
          ? `<h3 style="font-size:16px;margin:22px 0 4px">Factores considerados</h3>
             ${factors
               .map(
                 (factor) => `
                 <div class="factor">
                   <span class="factor__label">${esc(factor.label)}</span>
                   <span class="factor__value">${esc(factor.value)}</span>
                   <span class="factor__bar"><i class="is-${
                     factor.direction === "neutral" ? "neutral" : factor.direction
                   }" style="width:${Math.min(100, (Number(factor.weight) || 0) * 100)}%"></i></span>
                   <span class="factor__detail">${esc(factor.detail || "")}</span>
                 </div>
               `,
               )
               .join("")}`
          : ""
      }
      ${
        limitations.length
          ? `<div class="flag flag--warning" style="margin-top:18px">
               <strong>Límites del análisis</strong>
               <span>${limitations.map((item) => esc(item)).join(" ")}</span>
             </div>`
          : ""
      }
      ${
        data.heatmap_url
          ? `<h3 style="font-size:16px;margin:24px 0 10px">Visualización comparativa</h3>
             ${heatmapComparison({
               original: data.image_url || "",
               heatmap: data.heatmap_url,
             })}`
          : ""
      }
      ${renderPrioritization(data)}
    </section>
  `;
}

function renderPrioritization(data) {
  const explanation = data.explanation || {};
  const priority = explanation.priority || {};
  const activation = data.activation || {};
  const confidence =
    explanation.confidence != null ? Number(explanation.confidence) : null;
  const margin = explanation.margin != null ? Number(explanation.margin) : null;
  const regions = activation.available ? activation.regions || [] : [];
  const top = regions[0];
  const priorityFlag =
    priority.level === "critical" || priority.level === "high"
      ? "flag--high"
      : priority.level === "medium"
        ? "flag--warning"
        : "";
  return `
    <h3 style="font-size:16px;margin:24px 0 8px">Fundamentos de priorización</h3>
    ${
      priority.level
        ? `<div class="flag ${priorityFlag}" style="margin-bottom:14px">
             <strong>Prioridad ${esc(priority.label || priority.level)}</strong>
             <span>Regla aplicada: ${esc(priority.rule || "")}</span>
             ${(priority.reasons || []).map((reason) => `<span>${esc(reason)}</span>`).join("")}
             <span><b>Siguiente paso:</b> ${esc(priority.next_step || "")}</span>
             <span>Es una prioridad de revisión, no un veredicto de fraude.</span>
           </div>`
        : ""
    }
    <dl class="kv">
      <div><dt>Score del modelo</dt><dd>${Number(data.score).toFixed(4)}</dd></div>
      <div><dt>Umbral tau</dt><dd>${Number(data.threshold).toFixed(2)}</dd></div>
      <div><dt>Margen frente al umbral</dt><dd>${
        margin == null ? "—" : `${(margin * 100).toFixed(1)} pts`
      }</dd></div>
      <div><dt>Nivel de confianza</dt><dd>${
        confidence == null ? "—" : fmtPct(confidence)
      }${data.low_confidence ? " · baja" : ""}</dd></div>
      ${
        top
          ? `<div><dt>Región con mayor activación</dt><dd>${esc(top.position)} (${fmtPct(
              top.share,
            )})</dd></div>`
          : ""
      }
      ${
        activation.available
          ? `<div><dt>Concentración de atención</dt><dd>${fmtPct(
              activation.concentration,
            )} en el 10 % de píxeles más activos</dd></div>
             <div><dt>Área activa del mapa</dt><dd>${fmtPct(activation.active_area)}</dd></div>`
          : '<div><dt>Mapa de activación</dt><dd>No disponible</dd></div>'
      }
    </dl>
    ${
      regions.length > 1
        ? `<p class="muted" style="font-size:12px;margin-top:8px">Regiones: ${regions
            .map((region) => `${esc(region.position)} ${fmtPct(region.share)}`)
            .join(" · ")}</p>`
        : ""
    }
    <div class="flag flag--warning" style="margin-top:14px">
      <strong>Indicadores de priorización</strong>
      <span>El score, la confianza y el mapa de activación orientan la revisión humana. No son conclusiones forenses ni un veredicto de fraude.</span>
    </div>
  `;
}

function renderDetections(detections) {
  const items = Object.values(detections || {});
  return `
    <section data-panel="3" class="tab-panel" hidden>
      ${
        items.length
          ? items
              .map(
                (signal) => `
                <div class="detection">
                  <div class="detection__head">
                    <strong>${esc(signal.label)}</strong>
                    ${badgeDetection(signal.status)}
                    ${
                      signal.score != null
                        ? `<span class="chip">score ${Number(signal.score).toFixed(2)}</span>`
                        : ""
                    }
                    <small>${esc(signal.source || "")}</small>
                  </div>
                  <p>${esc(signal.detail || "")}</p>
                  ${
                    signal.evidence?.length
                      ? `<div class="detection__evidence">${signal.evidence
                          .map((item) => `<span class="chip">${esc(item)}</span>`)
                          .join("")}</div>`
                      : ""
                  }
                </div>
              `,
              )
              .join("")
          : '<p class="muted">No hay detectores registrados para este caso.</p>'
      }
    </section>
  `;
}

function renderMetadata(metadata) {
  const flags = metadata?.flags || [];
  const pngText = metadata?.png_text || {};
  return `
    <section data-panel="4" class="tab-panel" hidden>
      ${
        metadata && Object.keys(metadata).length
          ? `
          <dl class="kv">
            <div><dt>Resolución</dt><dd>${metadata.width}×${metadata.height} px</dd></div>
            <div><dt>Megapíxeles</dt><dd>${esc(metadata.megapixels)}</dd></div>
            <div><dt>Tamaño</dt><dd>${fmtBytes(metadata.size_bytes)}</dd></div>
            <div><dt>Formato</dt><dd>${esc(String(metadata.format || "").toUpperCase())}</dd></div>
            <div><dt>Modo de color</dt><dd>${esc(metadata.mode || "—")}</dd></div>
            <div><dt>Cámara</dt><dd>${esc(metadata.camera_label || "No declarada")}</dd></div>
            <div><dt>Dispositivo / modelo</dt><dd>${esc(metadata.camera_model || "No declarado")}</dd></div>
            <div><dt>Lente</dt><dd>${esc(metadata.camera_lens || "No declarada")}</dd></div>
            <div><dt>Fecha EXIF</dt><dd>${esc(metadata.created_at || "No declarada")}</dd></div>
            <div><dt>EXIF</dt><dd>${metadata.exif_present ? "Presente" : "Ausente"}</dd></div>
            <div><dt>Procedencia C2PA</dt><dd>${metadata.c2pa_present ? "Declarada" : "No declarada"}</dd></div>
            <div><dt>GPS</dt><dd>${metadata.gps_present ? "Presente" : "Ausente"}</dd></div>
            <div><dt>Perfil ICC</dt><dd>${metadata.icc_profile ? "Sí" : "No"}</dd></div>
            <div><dt>Software</dt><dd>${esc((metadata.software || []).join(", ") || "No declarado")}</dd></div>
          </dl>
          ${
            flags.length
              ? `<h3 style="font-size:16px;margin:22px 0 8px">Posibles evidencias</h3>
                 <div class="flag-list">
                   ${flags
                     .map(
                       (flag) => `
                       <div class="flag flag--${esc(flag.severity)}">
                         <strong>${esc(flag.label)}</strong>
                         <span>${esc(flag.detail)}</span>
                       </div>
                     `,
                     )
                     .join("")}
                 </div>`
              : '<p class="muted" style="margin-top:16px">Sin hallazgos relevantes en metadatos.</p>'
          }
          ${
            Object.keys(pngText).length
              ? `<h3 style="font-size:16px;margin:22px 0 8px">Texto embebido (PNG)</h3>
                 <pre style="white-space:pre-wrap;font-family:var(--mono);font-size:11px;background:var(--paper);padding:12px;border-radius:8px">${esc(
                   JSON.stringify(pngText, null, 2),
                 )}</pre>`
              : ""
          }
        `
          : '<p class="muted">Metadatos no disponibles para este caso.</p>'
      }
    </section>
  `;
}

function renderEvidence(data) {
  const sourceUrl = String(data.source_url || "");
  const safeUrl = /^https?:\/\//i.test(sourceUrl);
  return `
    <section data-panel="5" class="tab-panel" hidden>
      <h3 style="font-size:16px;margin:0 0 10px">Evidencia digital</h3>
      <dl class="kv">
        <div><dt>Tipo de fuente</dt><dd>${esc(
          data.evidence_source_label || "Archivo local",
        )}</dd></div>
        <div><dt>Hash SHA-256</dt><dd><span style="font-family:var(--mono);font-size:11.5px;overflow-wrap:anywhere">${esc(
          data.image_hash,
        )}</span></dd></div>
        <div><dt>pHash (similitud visual)</dt><dd><span style="font-family:var(--mono);font-size:11.5px">${esc(
          data.perceptual_hash || "No calculado",
        )}</span></dd></div>
        <div><dt>URL original</dt><dd>${
          sourceUrl
            ? safeUrl
              ? `<a href="${esc(sourceUrl)}" target="_blank" rel="noopener noreferrer">${esc(
                  sourceUrl,
                )}</a>`
              : esc(sourceUrl)
            : "No aplica (archivo local)"
        }</dd></div>
        <div><dt>Fecha de descarga</dt><dd>${esc(
          data.downloaded_at ? fmtDateTime(data.downloaded_at) : "No aplica",
        )}</dd></div>
        <div><dt>Nombre del archivo</dt><dd>${esc(data.image_filename)}</dd></div>
        <div><dt>Tamaño</dt><dd>${fmtBytes(data.image_size_bytes)}</dd></div>
        <div><dt>Formato</dt><dd>${esc(String(data.image_format || "").toUpperCase())}</dd></div>
        <div><dt>Dimensiones</dt><dd>${data.image_width}×${data.image_height} px</dd></div>
      </dl>
      <p class="muted" style="font-size:11.5px;margin-top:14px">
        El SHA-256 identifica el contenido exacto de la evidencia y permite detectar duplicados
        entre distintas fuentes de carga. El pHash resiste recortes, reescalados y
        recompresión, y solo orienta la revisión de similitud visual.
      </p>
      ${renderForensicAlerts(data)}
      <h3 style="font-size:16px;margin:22px 0 8px">Casos similares</h3>
      ${renderSimilarCases(data.similar_cases)}
    </section>
  `;
}

function renderSimilarCases(similar) {
  if (!similar?.length) {
    return '<p class="muted" style="font-size:12.5px">Sin coincidencias visuales por encima del 90 % de similitud.</p>';
  }
  return `
    <div style="display:grid;gap:8px">
      ${similar
        .map(
          (item) => `
          <div style="display:flex;align-items:center;gap:10px;flex-wrap:wrap;padding:8px 10px;border:1px solid var(--line);border-radius:10px">
            <button class="btn btn--ghost btn--sm" type="button" data-similar-case="${esc(
              item.case_id,
            )}" style="font-family:var(--mono);font-size:11px">${esc(item.case_id)}</button>
            ${badgeStatus(item.status)}
            ${item.decision ? badgeResult(item.decision) : ""}
            <span class="muted" style="font-size:11.5px">${esc(
              item.assigned_to_name || "Sin asignar",
            )} · ${esc(fmtDateTime(item.created_at))}</span>
            <span style="margin-left:auto;min-width:150px">
              <span class="score-cell">
                <span class="score-bar"><i style="width:${Math.min(
                  100,
                  Number(item.similarity) || 0,
                )}%"></i></span>
                <b>${Number(item.similarity).toFixed(1)}%</b>
              </span>
              <small class="muted" style="display:block;text-align:right">Coincidencia visual</small>
            </span>
          </div>`,
        )
        .join("")}
    </div>
  `;
}

function renderForensicAlerts(data) {
  const metadata = data.metadata || {};
  const alerts = [];
  const seen = new Set();
  const push = (alert) => {
    if (seen.has(alert.label)) return;
    seen.add(alert.label);
    alerts.push(alert);
  };
  (metadata.flags || []).forEach((flag) => {
    if (["high", "warning"].includes(flag.severity) || flag.code === "missing_exif") {
      push({ severity: flag.severity, label: flag.label, detail: flag.detail });
    }
  });
  if (!metadata.exif_present && !seen.has("Sin metadatos EXIF")) {
    push({
      severity: "info",
      label: "Metadatos EXIF ausentes",
      detail:
        "La imagen no declara EXIF. Es común tras mensajería o redes sociales; por sí solo no implica manipulación.",
    });
  }
  const top = (data.similar_cases || [])[0];
  if (top && Number(top.similarity) >= 90) {
    push({
      severity: "warning",
      label: `Similitud elevada con ${top.case_id}`,
      detail: `Coincidencia visual del ${Number(top.similarity).toFixed(
        1,
      )} %; revisa si reutiliza la misma evidencia.`,
    });
  }
  return `
    <h3 style="font-size:16px;margin:22px 0 8px">Alertas forenses</h3>
    ${
      alerts.length
        ? `<div class="flag-list">
             ${alerts
               .map(
                 (alert) => `
                 <div class="flag flag--${esc(alert.severity)}">
                   <strong>${esc(alert.label)}</strong>
                   <span>${esc(alert.detail)}</span>
                 </div>`,
               )
               .join("")}
           </div>`
        : '<p class="muted" style="font-size:12.5px">Sin alertas forenses en los indicios disponibles.</p>'
    }
  `;
}

function renderNotes(data, ctx) {
  const canEdit = (note) =>
    note.author === ctx.state.user?.email || ctx.state.user?.role === "admin";
  return `
    <section data-panel="6" class="tab-panel" hidden>
      <div data-notes>
        ${
          data.notes?.length
            ? data.notes
                .map(
                  (note) => `
                  <article class="note">
                    <div class="note__head">
                      <span>${esc(note.author_name)} · ${esc(note.author)}</span>
                      <time>${esc(fmtDateTime(note.created_at))}</time>
                    </div>
                    <p>${esc(note.note)}</p>
                    ${
                      note.is_edited || canEdit(note)
                        ? `<div style="display:flex;justify-content:space-between;align-items:center;gap:8px;margin-top:6px">
                             <small class="muted">${
                               note.is_edited
                                 ? `Editada ${esc(fmtDateTime(note.edited_at))} por ${esc(
                                     note.edited_by,
                                   )}`
                                 : ""
                             }</small>
                             ${
                               canEdit(note)
                                 ? `<button class="btn btn--ghost btn--sm" type="button" data-edit-note="${note.id}">Editar</button>`
                                 : ""
                             }
                           </div>`
                        : ""
                    }
                  </article>
                `,
                )
                .join("")
            : '<p class="muted">Sin observaciones registradas.</p>'
        }
      </div>
      ${
        hasPermission(ctx.state.user, PERMISSIONS.casesComment)
          ? `<form data-note-form style="margin-top:16px;display:grid;gap:8px">
               <label class="field">
                 <span class="field__label">Nueva observación</span>
                 <textarea class="textarea" name="note" maxlength="2000" placeholder="Describe el hallazgo, el contexto o la decisión tomada…" required></textarea>
               </label>
               <div style="display:flex;justify-content:flex-end;gap:8px">
                 <button class="btn btn--ghost" type="button" data-note-mic aria-label="Dictar observación" aria-pressed="false">🎤 Dictar</button>
                 <button class="btn btn--dark" type="submit">Agregar observación</button>
               </div>
             </form>`
          : ""
      }
    </section>
  `;
}

function renderFeedback(data, ctx) {
  const can = hasPermission(ctx.state.user, PERMISSIONS.casesComment);
  return `
    <section data-panel="8" class="tab-panel" hidden>
      <p class="muted" style="margin-bottom:12px">
        Registra si coinciden el analista y el modelo. No cambia el score del caso:
        alimenta la evaluación del modelo y la mejora continua.
      </p>
      <form data-feedback-form style="display:grid;gap:12px;max-width:680px">
        <label class="field">
          <span class="field__label">Acuerdo con el modelo</span>
          <select class="select" name="agreement" ${can ? "" : "disabled"}>
            <option value="">Selecciona…</option>
            <option value="agree">De acuerdo</option>
            <option value="disagree">En desacuerdo</option>
            <option value="unsure">No concluyente</option>
          </select>
        </label>
        <label class="field">
          <span class="field__label">Clasificación final del analista</span>
          <select class="select" name="final_label" ${can ? "" : "disabled"}>
            <option value="">Sin clasificación</option>
            <option value="real">Real</option>
            <option value="fake">Fake</option>
            <option value="inconclusive">No concluyente</option>
          </select>
        </label>
        <label class="field">
          <span class="field__label">Motivo</span>
          <textarea
            class="textarea"
            name="reason"
            maxlength="1000"
            placeholder="Explica por qué coincides o no con la sugerencia del modelo…"
            ${can ? "" : "disabled"}
          ></textarea>
        </label>
        <div style="display:flex;justify-content:space-between;align-items:center;gap:12px">
          <small class="muted" data-feedback-status></small>
          ${
            can
              ? '<button class="btn btn--dark" type="submit">Guardar retroalimentación</button>'
              : ""
          }
        </div>
      </form>
    </section>
  `;
}

function wireFeedback(body, data, ctx, onChanged) {
  const form = body.querySelector("[data-feedback-form]");
  if (!form) return;
  const status = form.querySelector("[data-feedback-status]");
  const fill = (current) => {
    if (!current?.available) {
      status.textContent = "Aún no hay retroalimentación registrada.";
      return;
    }
    form.agreement.value = current.agreement || "";
    form.final_label.value = current.final_label || "";
    form.reason.value = current.reason || "";
    status.textContent = `Última: ${current.created_by_name} · ${fmtDateTime(
      current.updated_at || current.created_at,
    )}`;
  };

  api.cases
    .feedback(data.id)
    .then(fill)
    .catch(() => {
      status.textContent = "No se pudo cargar la retroalimentación.";
    });

  form.addEventListener("submit", async (event) => {
    event.preventDefault();
    if (!form.agreement.value) {
      toast("Selecciona tu acuerdo con el modelo.", "warn");
      return;
    }
    const button = form.querySelector("button[type='submit']");
    setBusy(button, true);
    try {
      const saved = await api.cases.recordFeedback(data.id, {
        agreement: form.agreement.value,
        final_label: form.final_label.value || null,
        reason: form.reason.value.trim(),
      });
      fill(saved);
      toast("Retroalimentación guardada.", "ok");
      onChanged?.();
    } catch (error) {
      toast(error.message, "error");
    } finally {
      setBusy(button, false);
    }
  });
}

function renderLinks(data, ctx) {
  const can = hasPermission(ctx.state.user, PERMISSIONS.casesComment);
  return `
    <section data-panel="9" class="tab-panel" hidden>
      <p class="muted" style="margin-bottom:12px">
        Vínculos explícitos decididos por el analista, además de la similitud visual automática.
      </p>
      <div data-links><p class="muted">Cargando vínculos…</p></div>
      ${
        can
          ? `<form data-link-form style="margin-top:16px;display:grid;gap:8px;max-width:560px">
               <label class="field">
                 <span class="field__label">ID del caso a vincular</span>
                 <input class="input" name="linked_case_id" placeholder="C-20261213-XXXXXX-0001" required />
               </label>
               <label class="field">
                 <span class="field__label">Motivo</span>
                 <input class="input" name="reason" maxlength="500" placeholder="Misma campaña, mismo documento, reingreso…" />
               </label>
               <div style="display:flex;justify-content:flex-end">
                 <button class="btn btn--dark" type="submit">Vincular caso</button>
               </div>
             </form>`
          : ""
      }
    </section>
  `;
}

async function wireLinks(body, data, ctx, modal, onChanged) {
  const host = body.querySelector("[data-links]");
  const load = async () => {
    try {
      const items = await api.cases.links(data.id);
      host.innerHTML = items.length
        ? `<div class="grid grid--two">${items
            .map(
              (item) => `
                <article class="card" style="padding:12px">
                  <div style="display:flex;justify-content:space-between;gap:8px;align-items:center">
                    <span style="font-family:var(--mono);font-size:12px">${esc(item.case_id)}</span>
                    <span class="badge badge--${esc(item.status)}">${esc(item.status_label)}</span>
                  </div>
                  <p class="muted" style="font-size:11.5px;margin-top:4px">${esc(item.reason || "Sin motivo")}</p>
                  <p class="muted" style="font-size:11px">${esc(item.created_by_name)} · ${esc(
                    fmtDateTime(item.created_at),
                  )}</p>
                  <div style="display:flex;gap:6px;justify-content:flex-end;margin-top:6px">
                    <button class="btn btn--ghost btn--sm" data-open-link="${esc(item.case_id)}">Abrir</button>
                    ${
                      hasPermission(ctx.state.user, PERMISSIONS.casesComment)
                        ? `<button class="btn btn--ghost btn--sm" data-unlink="${esc(item.case_id)}">Desvincular</button>`
                        : ""
                    }
                  </div>
                </article>`,
            )
            .join("")}</div>`
        : '<p class="muted">Este caso no tiene vínculos explícitos.</p>';
      host.querySelectorAll("[data-open-link]").forEach((button) => {
        button.addEventListener("click", () => {
          modal.close();
          ctx.openCase(button.dataset.openLink);
        });
      });
      host.querySelectorAll("[data-unlink]").forEach((button) => {
        button.addEventListener("click", async () => {
          try {
            await api.cases.unlinkCase(data.id, button.dataset.unlink);
            toast("Vínculo eliminado.", "ok");
            await load();
            onChanged?.();
          } catch (error) {
            toast(error.message, "error");
          }
        });
      });
    } catch (error) {
      host.innerHTML = `<p class="form-error">${esc(error.message)}</p>`;
    }
  };

  const form = body.querySelector("[data-link-form]");
  form?.addEventListener("submit", async (event) => {
    event.preventDefault();
    const button = form.querySelector("button[type='submit']");
    setBusy(button, true);
    try {
      await api.cases.linkCase(
        data.id,
        form.linked_case_id.value.trim(),
        form.reason.value.trim(),
      );
      toast("Caso vinculado.", "ok");
      form.reset();
      await load();
      onChanged?.();
    } catch (error) {
      toast(error.message, "error");
    } finally {
      setBusy(button, false);
    }
  });

  await load();
}

function renderHistory(history) {
  return `
    <section data-panel="7" class="tab-panel" hidden>
      ${
        history?.length
          ? `<div class="timeline">${history
              .map(
                (event) => `
                <div class="timeline__item">
                  <div class="timeline__head">
                    <strong>${esc(event.action_label)}</strong>
                    <time>${esc(fmtDateTime(event.created_at))}</time>
                  </div>
                  <p>${esc(event.description)}</p>
                  <small>${esc(event.actor_name)} · ${esc(event.actor)}${
                    event.ip_address ? ` · ${esc(event.ip_address)}` : ""
                  }</small>
                </div>
              `,
              )
              .join("")}</div>`
          : '<p class="muted">Sin eventos registrados.</p>'
      }
    </section>
  `;
}

function wireActions(body, data, ctx, modal, onChanged) {
  const host = body.querySelector("[data-actions]");
  const can = (permission) => hasPermission(ctx.state.user, permission);
  const role = ctx.state.user?.role;
  const isAdmin = role === "admin";
  const transitions = TRANSITIONS[data.status] || [];
  const isDefinitive = data.status === "definitive";
  const isClosed = ["closed", "definitive"].includes(data.status);
  const isAssignee = data.assigned_to === ctx.state.user?.email;

  // Cada nivel solo ejecuta lo que le corresponde; administración puede todo.
  const canTransitionTo = (status) => {
    if (role === "analyst" && !isAssignee) return false;
    if (status === "escalated") return isAdmin || role === "analyst";
    if (status === "closed") {
      if (isAdmin) return true;
      if (role === "analyst") return ["in_review", "returned"].includes(data.status);
      if (role === "supervisor") return data.status === "escalated";
      return false;
    }
    if (status === "in_review") return can(PERMISSIONS.casesReopen);
    return false;
  };

  const buttons = [];

  if (isClosed) {
    if (data.status === "closed" && can(PERMISSIONS.casesAudit)) {
      buttons.push(
        '<button class="btn btn--primary" data-validate="confirm">Confirmar decisión</button>',
      );
      buttons.push(
        '<button class="btn btn--warn" data-validate="reject">No confirmar · devolver</button>',
      );
    }
    if (isDefinitive && can(PERMISSIONS.casesReopen)) {
      buttons.push(
        '<button class="btn btn--ghost" data-status="in_review">Reabrir caso</button>',
      );
    }
  } else if (can(PERMISSIONS.casesTransition)) {
    transitions.forEach((status) => {
      if (!canTransitionTo(status)) return;
      const label = ACTION_LABELS[status] || statusLabel(status);
      const tone =
        status === "closed" ? "primary" : status === "escalated" ? "warn" : "ghost";
      buttons.push(
        `<button class="btn btn--${tone}" data-status="${status}">${label}</button>`,
      );
    });
  }

  if (can(PERMISSIONS.reportsGenerate)) {
    buttons.push('<button class="btn" data-report>Descargar reporte PDF</button>');
    buttons.push('<button class="btn" data-package>Paquete de evidencia</button>');
  }
  if (can(PERMISSIONS.reportsSend)) {
    buttons.push('<button class="btn" data-email>Enviar por correo</button>');
  }
  if (can(PERMISSIONS.casesChangeRisk) && !isClosed) {
    buttons.push('<button class="btn btn--ghost" data-risk>Cambiar prioridad</button>');
  }
  const canAssign =
    !isClosed && (isAdmin || role === "supervisor" || role === "support");
  if (can(PERMISSIONS.casesAssign) && canAssign) {
    buttons.push('<button class="btn btn--ghost" data-assign>Asignar responsable</button>');
  }

  host.innerHTML = buttons.join("") || '<p class="muted" style="font-size:12px">Sin acciones disponibles para tu rol.</p>';

  host.querySelectorAll("[data-status]").forEach((button) => {
    button.addEventListener("click", () => changeStatus(button, data, ctx, modal, onChanged));
  });
  host.querySelectorAll("[data-validate]").forEach((button) => {
    button.addEventListener("click", () =>
      validateCase(button.dataset.validate, button, data, ctx, modal, onChanged),
    );
  });
  host.querySelector("[data-report]")?.addEventListener("click", async (event) => {
    const button = event.currentTarget;
    setBusy(button, true);
    try {
      const blob = await api.cases.report(data.id);
      downloadBlob(blob, `${data.id}.pdf`);
      toast("Reporte PDF generado.", "ok");
    } catch (error) {
      toast(error.message, "error");
    } finally {
      setBusy(button, false);
    }
  });
  host.querySelector("[data-package]")?.addEventListener("click", async (event) => {
    const button = event.currentTarget;
    setBusy(button, true);
    try {
      const blob = await api.cases.package(data.id);
      downloadBlob(blob, `${data.id}-paquete.zip`);
      toast("Paquete de evidencia generado.", "ok");
    } catch (error) {
      toast(error.message, "error");
    } finally {
      setBusy(button, false);
    }
  });
  host.querySelector("[data-email]")?.addEventListener("click", () => sendEmail(data, ctx));
  host.querySelector("[data-risk]")?.addEventListener("click", () => changeRisk(data, ctx, modal, onChanged));
  host.querySelector("[data-assign]")?.addEventListener("click", () => assignCase(data, ctx, modal, onChanged));
}

async function changeStatus(button, data, ctx, modal, onChanged) {
  const status = button.dataset.status;
  if (status === "in_review") {
    const reason = await promptDialog({
      title: "Reabrir caso",
      description: "El caso vuelve a revisión humana. Registra el motivo de la reapertura.",
      label: "Motivo de la reapertura",
      placeholder: "Ej.: nueva evidencia aportada por el cliente…",
      confirmLabel: "Reabrir caso",
      tone: "warn",
      minLength: 8,
    });
    if (reason === null) return;
    await executeStatus(button, data, status, reason, ctx, modal, onChanged);
    return;
  }

  const closing = status === "closed";
  const body = document.createElement("form");
  body.innerHTML = `
    <p class="muted" style="font-size:12.5px;margin-bottom:14px">
      ${
        closing
          ? "Registra la clasificación final (Real o Fake) y las observaciones que sustentan el cierre. El caso quedará pendiente de validación del auditor."
          : "Explica el motivo del escalamiento, las dudas encontradas y por qué solicitas revisión del supervisor."
      }
    </p>
    <label class="field">
      <span class="field__label">Clasificación de la imagen${
        closing ? " (obligatoria)" : " (opcional)"
      }</span>
      <select class="select" name="decision" ${closing ? "required" : ""}>
        ${
          closing
            ? '<option value="">Selecciona Real o Fake…</option>'
            : '<option value="">Sin clasificación preliminar</option>'
        }
        <option value="real">Real</option>
        <option value="fake">Fake</option>
      </select>
    </label>
    <label class="field" style="margin-top:12px">
      <span class="field__label">${
        closing ? "Observaciones (obligatorias)" : "Nota de escalamiento (obligatoria)"
      }</span>
      <textarea class="textarea" name="reason" maxlength="2000" required
        placeholder="${
          closing
            ? "Ej.: el borde del documento y la textura de la piel no son consistentes…"
            : "Ej.: la textura no es consistente; dudo entre Real y Fake porque…"
        }"></textarea>
    </label>
    <p class="form-error" data-error hidden></p>
  `;
  const dialog = openModal({
    title: closing ? "Clasificar y cerrar" : "Escalar a supervisor",
    subtitle: `Caso ${data.id}`,
    body,
    footer: `
      <button class="btn" data-cancel type="button">Cancelar</button>
      <button class="btn btn--${closing ? "primary" : "warn"}" data-save type="button">${
        closing ? "Cerrar caso" : "Escalar caso"
      }</button>
    `,
  });
  const errorBox = body.querySelector("[data-error]");
  dialog.element.querySelector("[data-cancel]").addEventListener("click", dialog.close);
  dialog.element.querySelector("[data-save]").addEventListener("click", async () => {
    const decision = body.querySelector("[name='decision']").value;
    const reason = body.querySelector("[name='reason']").value.trim();
    if (closing && !decision) {
      errorBox.textContent = "Selecciona la clasificación: Real o Fake.";
      errorBox.hidden = false;
      return;
    }
    if (reason.length < 8) {
      errorBox.textContent = "Escribe al menos 8 caracteres justificando la acción.";
      errorBox.hidden = false;
      return;
    }
    const saveButton = dialog.element.querySelector("[data-save]");
    setBusy(saveButton, true);
    try {
      await api.cases.status(data.id, status, reason, decision || undefined);
      toast(
        closing ? "Caso clasificado y cerrado." : "Caso escalado a supervisor.",
        "ok",
      );
      dialog.close();
      modal.close();
      onChanged?.();
    } catch (error) {
      errorBox.textContent = error.message;
      errorBox.hidden = false;
      setBusy(saveButton, false);
    }
  });
}

async function executeStatus(button, data, status, reason, ctx, modal, onChanged) {
  setBusy(button, true);
  try {
    await api.cases.status(data.id, status, reason);
    toast("Caso reabierto y en revisión.", "ok");
    modal.close();
    await ctx.refreshUser?.();
    onChanged?.();
  } catch (error) {
    toast(error.message, "error");
  } finally {
    setBusy(button, false);
  }
}

async function validateCase(mode, button, data, ctx, modal, onChanged) {
  const confirmed = mode === "confirm";
  const reason = await promptDialog({
    title: confirmed ? "Confirmar decisión" : "No confirmar · devolver",
    description: confirmed
      ? "El caso queda con cierre definitivo. La nota es opcional."
      : "El caso vuelve a revisión. Registra el motivo del rechazo (obligatorio).",
    label: confirmed ? "Nota de validación (opcional)" : "Motivo del rechazo",
    placeholder: confirmed
      ? "Ej.: la decisión coincide con la evidencia revisada…"
      : "Ej.: la clasificación no coincide con el metadato ni con la imagen…",
    required: !confirmed,
    minLength: confirmed ? 0 : 8,
    confirmLabel: confirmed ? "Confirmar cierre" : "Devolver a revisión",
    tone: confirmed ? "primary" : "warn",
  });
  if (reason === null) return;
  setBusy(button, true);
  try {
    await api.cases.validate(data.id, confirmed, reason);
    toast(
      confirmed ? "Cierre definitivo confirmado." : "Caso devuelto para revisión.",
      "ok",
    );
    modal.close();
    onChanged?.();
  } catch (error) {
    toast(error.message, "error");
    setBusy(button, false);
  }
}

function changeRisk(data, ctx, modal, onChanged) {
  const body = document.createElement("form");
  body.innerHTML = `
    <label class="field">
      <span class="field__label">Nueva prioridad</span>
      <select class="select" name="risk">
        ${["low", "medium", "high", "critical"]
          .map(
            (level) =>
              `<option value="${level}" ${data.risk_level === level ? "selected" : ""}>${
                { low: "Bajo", medium: "Medio", high: "Alto", critical: "Crítico" }[level]
              }</option>`,
          )
          .join("")}
      </select>
    </label>
    <label class="field" style="margin-top:12px">
      <span class="field__label">Motivo (recomendado)</span>
      <textarea class="textarea" name="reason" placeholder="Contexto del ajuste de prioridad…"></textarea>
    </label>
    <p class="form-error" data-error hidden></p>
  `;
  const dialog = openModal({
    title: "Ajustar prioridad",
    subtitle: "El cambio queda registrado en el historial auditable.",
    body,
    footer: `
      <button class="btn" data-cancel>Cancelar</button>
      <button class="btn btn--primary" data-save>Guardar prioridad</button>
    `,
  });
  dialog.element.querySelector("[data-cancel]").addEventListener("click", dialog.close);
  dialog.element.querySelector("[data-save]").addEventListener("click", async () => {
    const button = dialog.element.querySelector("[data-save]");
    setBusy(button, true);
    try {
      await api.cases.risk(data.id, body.querySelector("[name='risk']").value, body.querySelector("[name='reason']").value);
      toast("Prioridad actualizada.", "ok");
      dialog.close();
      modal.close();
      onChanged?.();
    } catch (error) {
      const errorBox = body.querySelector("[data-error]");
      errorBox.textContent = error.message;
      errorBox.hidden = false;
      setBusy(button, false);
    }
  });
}

async function assignCase(data, ctx, modal, onChanged) {
  let users = [];
  try {
    users = await api.users.assignable();
  } catch (error) {
    toast(error.message, "error");
    return;
  }
  const body = document.createElement("form");
  body.innerHTML = `
    <label class="field">
      <span class="field__label">Responsable obligatorio</span>
      <select class="select" name="email" required>
        <option value="">Selecciona un responsable…</option>
        ${users
          .map(
            (user) =>
              `<option value="${esc(user.email)}" ${
                data.assigned_to === user.email ? "selected" : ""
              }>${esc(user.full_name)} — ${esc(user.role_label)}</option>`,
          )
          .join("")}
      </select>
      <small class="muted">El auditor no puede ser responsable. Un caso sin responsable no puede operarse.</small>
    </label>
    <p class="form-error" data-error hidden></p>
  `;
  const dialog = openModal({
    title: "Asignar responsable",
    subtitle: `Caso ${data.id}`,
    body,
    footer: `
      <button class="btn" data-cancel>Cancelar</button>
      <button class="btn btn--primary" data-save>Guardar asignación</button>
    `,
  });
  dialog.element.querySelector("[data-cancel]").addEventListener("click", dialog.close);
  dialog.element.querySelector("[data-save]").addEventListener("click", async () => {
    const button = dialog.element.querySelector("[data-save]");
    const email = body.querySelector("[name='email']").value;
    const errorBox = body.querySelector("[data-error]");
    if (!email) {
      errorBox.textContent = "Selecciona un responsable para el caso.";
      errorBox.hidden = false;
      return;
    }
    setBusy(button, true);
    try {
      await api.cases.assign(data.id, email);
      toast("Asignación actualizada.", "ok");
      dialog.close();
      modal.close();
      onChanged?.();
    } catch (error) {
      errorBox.textContent = error.message;
      errorBox.hidden = false;
      setBusy(button, false);
    }
  });
}

function sendEmail(data, ctx) {
  const configured = ctx.state.capabilities?.email_configured;
  const body = document.createElement("form");
  body.innerHTML = `
    ${
      configured
        ? ""
        : '<p class="flag flag--warning" style="margin-bottom:12px"><strong>SMTP no configurado</strong><span>Configura DETECCION_SMTP_HOST y DETECCION_SMTP_FROM para habilitar el envío.</span></p>'
    }
    <label class="field">
      <span class="field__label">Destinatarios</span>
      <input class="input" name="recipients" placeholder="analista@empresa.com, supervisor@empresa.com" />
      <small class="muted">Separa varios correos con coma. Máximo 10.</small>
    </label>
    <label class="field" style="margin-top:12px">
      <span class="field__label">Mensaje (opcional)</span>
      <textarea class="textarea" name="message" placeholder="Contexto para el destinatario…"></textarea>
    </label>
    <p class="form-error" data-error hidden></p>
  `;
  const dialog = openModal({
    title: "Enviar reporte",
    subtitle: "Se adjuntan PDF, imagen original y mapa de calor.",
    body,
    footer: `
      <button class="btn" data-cancel>Cancelar</button>
      <button class="btn btn--primary" data-send ${configured ? "" : "disabled"}>Enviar reporte</button>
    `,
  });
  dialog.element.querySelector("[data-cancel]").addEventListener("click", dialog.close);
  dialog.element.querySelector("[data-send]").addEventListener("click", async () => {
    const button = dialog.element.querySelector("[data-send]");
    const recipients = body
      .querySelector("[name='recipients']")
      .value.split(",")
      .map((item) => item.trim())
      .filter(Boolean);
    const errorBox = body.querySelector("[data-error]");
    if (!recipients.length) {
      errorBox.textContent = "Indica al menos un destinatario.";
      errorBox.hidden = false;
      return;
    }
    setBusy(button, true);
    try {
      const result = await api.sendReport(
        data.id,
        recipients,
        body.querySelector("[name='message']").value,
      );
      toast(`Reporte enviado a ${result.recipients.join(", ")}.`, "ok");
      dialog.close();
    } catch (error) {
      errorBox.textContent = error.message;
      errorBox.hidden = false;
      setBusy(button, false);
    }
  });
}

function wireNotes(body, data, ctx, modal, onChanged) {
  body.querySelectorAll("[data-edit-note]").forEach((button) => {
    button.addEventListener("click", () =>
      editNote(button.dataset.editNote, data, ctx, modal, onChanged),
    );
  });
  const form = body.querySelector("[data-note-form]");
  if (!form) return;
  const mic = form.querySelector("[data-note-mic]");
  mic?.addEventListener("click", () =>
    dictate({
      onText: (text) => {
        const field = form.querySelector("textarea[name='note']");
        if (!field) return;
        field.value = field.value.trim() ? `${field.value.trim()} ${text}` : text;
        field.focus();
      },
      onState: (active) => {
        mic.classList.toggle("is-active", active);
        mic.setAttribute("aria-pressed", String(active));
      },
    }),
  );
  form.addEventListener("submit", async (event) => {
    event.preventDefault();
    const button = form.querySelector("button[type='submit']");
    const note = new FormData(form).get("note").toString().trim();
    if (note.length < 3) {
      toast("La observación es demasiado corta.", "warn");
      return;
    }
    setBusy(button, true);
    try {
      await api.cases.addNote(data.id, note);
      toast("Observación agregada.", "ok");
      modal.close();
      openCaseDetail(data.id, ctx, onChanged);
      onChanged?.();
    } catch (error) {
      toast(error.message, "error");
      setBusy(button, false);
    }
  });
}

function editNote(noteId, data, ctx, modal, onChanged) {
  const note = (data.notes || []).find((item) => String(item.id) === String(noteId));
  if (!note) return;
  const form = document.createElement("form");
  form.innerHTML = `
    <label class="field">
      <span class="field__label">Observación</span>
      <textarea class="textarea" name="note" maxlength="2000" required>${esc(note.note)}</textarea>
      <small class="muted">La edición queda en el historial auditable con el texto anterior y el nuevo.</small>
    </label>
    <p class="form-error" data-error hidden></p>
  `;
  const dialog = openModal({
    title: "Editar observación",
    subtitle: `Caso ${data.id}`,
    body: form,
    footer: `
      <button class="btn" data-cancel type="button">Cancelar</button>
      <button class="btn btn--primary" data-save type="button">Guardar cambios</button>
    `,
  });
  const errorBox = form.querySelector("[data-error]");
  dialog.element.querySelector("[data-cancel]").addEventListener("click", dialog.close);
  dialog.element.querySelector("[data-save]").addEventListener("click", async (event) => {
    const button = event.currentTarget;
    const value = form.querySelector("[name='note']").value.trim();
    if (value.length < 3) {
      errorBox.textContent = "La observación es demasiado corta.";
      errorBox.hidden = false;
      return;
    }
    setBusy(button, true);
    try {
      await api.cases.editNote(data.id, noteId, value);
      toast("Observación actualizada.", "ok");
      dialog.close();
      modal.close();
      openCaseDetail(data.id, ctx, onChanged);
      onChanged?.();
    } catch (error) {
      errorBox.textContent = error.message;
      errorBox.hidden = false;
      setBusy(button, false);
    }
  });
}
