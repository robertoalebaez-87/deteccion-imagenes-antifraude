import { api } from "../api.js";
import {
  emptyState,
  esc,
  fmtDateTime,
  fmtNumber,
  pageHeader,
  skeletonTable,
  toast,
} from "../components.js";

const filters = {
  q: "",
  action: "",
  actor: "",
  date_from: "",
  date_to: "",
  page: 1,
  page_size: 50,
};

let actionsCache = null;

export async function renderAudit(host, ctx) {
  host.innerHTML = pageHeader({
    eyebrow: "Auditoría",
    title: "Historial inmutable",
    subtitle:
      "Cada análisis, transición, comentario y envío de evidencia queda registrado con actor, fecha y contexto. El historial no se puede editar.",
  });

  const card = document.createElement("section");
  card.className = "card";
  card.innerHTML = `
    <div class="toolbar">
      <input class="input" type="search" placeholder="Buscar caso, actor o descripción…" data-filter="q"
        value="${esc(filters.q)}" aria-label="Buscar en auditoría" />
      <select class="select" data-filter="action" aria-label="Acción">
        <option value="">Todas las acciones</option>
      </select>
      <input class="input" type="date" data-filter="date_from" value="${esc(
        filters.date_from,
      )}" aria-label="Desde" />
      <input class="input" type="date" data-filter="date_to" value="${esc(
        filters.date_to,
      )}" aria-label="Hasta" />
      <span class="toolbar__spacer"></span>
      <button class="btn btn--ghost btn--sm" type="button" data-action="clear">Limpiar</button>
    </div>
    <div data-table>${skeletonTable(9)}</div>
    <div class="pagination" data-pagination hidden></div>
  `;
  host.append(card);

  const tableHost = card.querySelector("[data-table]");
  const pagination = card.querySelector("[data-pagination]");
  const actionSelect = card.querySelector("[data-filter='action']");

  try {
    if (!actionsCache) actionsCache = await api.audit.actions();
    actionSelect.insertAdjacentHTML(
      "beforeend",
      actionsCache
        .map(
          (item) =>
            `<option value="${esc(item.action)}" ${
              filters.action === item.action ? "selected" : ""
            }>${esc(item.label)}</option>`,
        )
        .join(""),
    );
  } catch (error) {
    toast(error.message, "error");
  }

  const load = async () => {
    tableHost.innerHTML = skeletonTable(9);
    pagination.hidden = true;
    try {
      const data = await api.audit.list(filters);
      if (!data.items.length) {
        tableHost.innerHTML = emptyState({
          title: "Sin eventos",
          message: "No hay registros para los filtros seleccionados.",
        });
        return;
      }
      tableHost.innerHTML = `
        <div class="table-wrap">
          <table class="table">
            <thead>
              <tr>
                <th>Fecha</th><th>Acción</th><th>Caso</th><th>Actor</th>
                <th>Descripción</th><th>Origen</th>
              </tr>
            </thead>
            <tbody>
              ${data.items.map(auditRow).join("")}
            </tbody>
          </table>
        </div>
      `;
      tableHost.querySelectorAll("[data-case-link]").forEach((link) => {
        link.addEventListener("click", () => ctx.openCase(link.dataset.caseLink));
      });
      renderPagination(pagination, data, load);
    } catch (error) {
      tableHost.innerHTML = `<div class="card__body"><p class="form-error">${esc(
        error.message,
      )}</p></div>`;
      toast(error.message, "error");
    }
  };

  let timer = 0;
  card.querySelectorAll("[data-filter]").forEach((input) => {
    const apply = () => {
      filters[input.dataset.filter] = input.value;
      filters.page = 1;
      load();
    };
    if (input.tagName === "SELECT" || input.type === "date") {
      input.addEventListener("change", apply);
    } else {
      input.addEventListener("input", () => {
        clearTimeout(timer);
        timer = setTimeout(apply, 320);
      });
    }
  });

  card.querySelector("[data-action='clear']").addEventListener("click", () => {
    Object.assign(filters, {
      q: "",
      action: "",
      actor: "",
      date_from: "",
      date_to: "",
      page: 1,
    });
    card.querySelectorAll("[data-filter]").forEach((input) => {
      input.value = "";
    });
    load();
  });

  await load();
}

function auditRow(event) {
  const detail = event.detail || {};
  const origin = [detail.ip_address || event.ip_address, event.user_agent]
    .filter(Boolean)
    .join(" · ");
  return `
    <tr>
      <td style="white-space:nowrap" title="${esc(event.created_at)}">${esc(
        fmtDateTime(event.created_at),
      )}</td>
      <td><strong style="font-size:12.5px">${esc(event.action_label)}</strong></td>
      <td>${
        event.case_id
          ? `<button class="btn btn--ghost btn--sm" type="button" data-case-link="${esc(
              event.case_id,
            )}" style="font-family:var(--mono);font-size:11px;padding:2px 4px">${esc(
              event.case_id,
            )}</button>`
          : '<span class="muted">—</span>'
      }</td>
      <td>
        <div style="display:grid;line-height:1.25">
          <span style="font-size:12.5px">${esc(event.actor_name)}</span>
          <small class="muted" style="font-size:11px">${esc(event.actor)}</small>
        </div>
      </td>
      <td style="max-width:420px">${esc(event.description)}</td>
      <td class="muted" style="font-size:11px">${esc(origin || "—")}</td>
    </tr>
  `;
}

function renderPagination(host, data, reload) {
  const start = (data.page - 1) * data.page_size + 1;
  const end = Math.min(data.page * data.page_size, data.total);
  host.hidden = false;
  host.innerHTML = `
    <span>Mostrando <b>${fmtNumber(start)}–${fmtNumber(end)}</b> de <b>${fmtNumber(
      data.total,
    )}</b> eventos</span>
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
