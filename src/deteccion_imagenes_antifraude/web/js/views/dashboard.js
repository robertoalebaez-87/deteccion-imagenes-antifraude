import { api } from "../api.js";
import { barChart, donutChart, legend, lineChart } from "../charts.js";
import {
  badgeResult,
  badgeRisk,
  badgeStatus,
  esc,
  fmtDuration,
  fmtMs,
  fmtNumber,
  fmtPct,
  fmtRelative,
  pageHeader,
  skeletonTable,
  toast,
} from "../components.js";

const RANGES = [
  { days: 30, label: "30 días" },
  { days: 90, label: "90 días" },
  { days: 365, label: "12 meses" },
];

let activeDays = 30;

export async function renderDashboard(host, ctx) {
  host.innerHTML = pageHeader({
    eyebrow: "Tablero ejecutivo",
    title: "Pulso de la operación",
    subtitle:
      "Volumen, riesgo y tiempos de revisión. Los indicadores se calculan sobre los casos registrados en la plataforma.",
    actions: `
      <button class="btn btn--ghost" data-action="refresh">Actualizar</button>
      <button class="btn btn--primary" data-action="new-analysis">Nuevo análisis</button>
    `,
  });

  const body = document.createElement("div");
  body.innerHTML = skeletonTable(8);
  host.append(body);

  const load = async () => {
    body.innerHTML = skeletonTable(8);
    try {
      const data = await api.dashboard({ days: activeDays });
      body.innerHTML = renderSnapshot(data);
      wire(data);
    } catch (error) {
      body.innerHTML = `<div class="card"><div class="card__body"><p class="form-error">${esc(
        error.message,
      )}</p></div></div>`;
      toast(error.message, "error");
    }
  };

  const wire = (data) => {
    const lineHost = body.querySelector("[data-chart='daily']");
    const donutHost = body.querySelector("[data-chart='risk']");
    const barsHost = body.querySelector("[data-chart='bins']");
    const legendHost = body.querySelector("[data-legend='risk']");

    const labels = data.daily.map((item) => shortDay(item.date));
    lineChart(lineHost, {
      labels,
      series: [
        { name: "Casos", values: data.daily.map((item) => item.total), color: "#8b1a28" },
        { name: "Fake", values: data.daily.map((item) => item.fake), color: "#a97c25", fill: false },
      ],
    });

    const segments = [
      { label: "Crítico", value: data.risk_distribution.critical, color: "#7c1018" },
      { label: "Alto", value: data.risk_distribution.high, color: "#b05a12" },
      { label: "Medio", value: data.risk_distribution.medium, color: "#d9b13b" },
      { label: "Bajo", value: data.risk_distribution.low, color: "#2f6b4f" },
    ];
    donutChart(donutHost, {
      segments,
      centerLabel: "casos",
      centerValue: fmtNumber(data.kpis.total),
    });
    legend(legendHost, segments);

    barChart(barsHost, {
      labels: data.score_bin_labels,
      values: data.score_bins,
      color: "#8b1a28",
    });

    body.querySelectorAll("[data-range]").forEach((button) => {
      button.addEventListener("click", () => {
        activeDays = Number(button.dataset.range);
        body.querySelectorAll("[data-range]").forEach((item) => {
          item.classList.toggle("is-active", item.dataset.range === button.dataset.range);
        });
        load();
      });
    });

    const allCases = body.querySelector("[data-action='all-cases']");
    if (allCases) allCases.addEventListener("click", () => ctx.navigate("#/cases"));

    body.querySelectorAll("[data-goto-case]").forEach((row) => {
      const open = () => ctx.openCase(row.dataset.gotoCase);
      row.addEventListener("click", open);
      row.addEventListener("keydown", (event) => {
        if (event.key === "Enter") open();
      });
    });
  };

  host.querySelector("[data-action='refresh']").addEventListener("click", load);
  host.querySelector("[data-action='new-analysis']").addEventListener("click", () => {
    ctx.navigate("#/analyze");
  });

  await load();
}

function renderSnapshot(data) {
  const k = data.kpis;
  const range = RANGES.map(
    (item) =>
      `<button type="button" data-range="${item.days}" class="${
        item.days === activeDays ? "is-active" : ""
      }">${item.label}</button>`,
  ).join("");

  return `
    <section class="grid grid--kpis" aria-label="Indicadores principales">
      ${kpi(
        "Casos analizados",
        fmtNumber(k.total),
        `${fmtNumber(k.open_cases)} abiertos · ${fmtNumber(k.resolved)} definitivos`,
        "accent",
      )}
      ${kpi("Casos asignados", fmtNumber(k.assigned), "abiertos con responsable", "info")}
      ${kpi("Casos pendientes", fmtNumber(k.pending), "en revisión o devueltos", "warn")}
      ${kpi(
        "Casos cerrados",
        fmtNumber(k.closed_cases),
        `${fmtNumber(k.pending_validation)} pendientes de auditoría`,
        "ok",
      )}
      ${kpi(
        "Casos críticos",
        fmtNumber(k.critical),
        `${fmtNumber(k.high)} de riesgo alto`,
        "critical",
      )}
      ${kpi("Casos Fake", fmtNumber(k.fake), `${fmtPct(k.fake_rate)} del total`, "critical")}
      ${kpi(
        "Casos Real",
        fmtNumber(k.real),
        `${fmtNumber(k.real)} de ${fmtNumber(k.total)} casos`,
        "ok",
      )}
      ${kpi(
        "Score promedio",
        k.avg_score == null ? "—" : Number(k.avg_score).toFixed(2),
        `Latencia media ${fmtMs(k.avg_latency_ms)}`,
        "info",
      )}
    </section>

    ${comparisonCard(data.comparison)}

    <section class="grid grid--main" style="margin-top:16px">
      <article class="card">
        <div class="card__head">
          <div>
            <h2>Actividad del periodo</h2>
            <p class="muted">Casos totales y casos clasificados como fake.</p>
          </div>
          <div class="seg" role="group" aria-label="Periodo">${range}</div>
        </div>
        <div class="card__body">
          <div class="chart" data-chart="daily"></div>
          <div class="chart__legend">
            <span><i style="background:#8b1a28"></i>Casos</span>
            <span><i style="background:#a97c25"></i>Fake</span>
          </div>
        </div>
      </article>

      <article class="card">
        <div class="card__head">
          <div>
            <h2>Semáforo de riesgo</h2>
            <p class="muted">Prioridad de revisión, no nivel de fraude.</p>
          </div>
        </div>
        <div class="card__body" style="display:grid;justify-items:center;gap:8px">
          <div class="chart" data-chart="risk" style="max-width:240px"></div>
          <div class="chart__legend" data-legend="risk" style="justify-content:center"></div>
        </div>
      </article>
    </section>

    <section class="grid grid--main" style="margin-top:16px">
      <article class="card">
        <div class="card__head">
          <div>
            <h2>Distribución del score</h2>
            <p class="muted">Casos por decil de probabilidad de síntesis.</p>
          </div>
        </div>
        <div class="card__body">
          <div class="chart" data-chart="bins"></div>
        </div>
      </article>

      <article class="card">
        <div class="card__head">
          <div>
            <h2>Resolución</h2>
            <p class="muted">Cierre y tiempos de revisión.</p>
          </div>
        </div>
        <div class="card__body">
          <dl class="kv">
            <div><dt>Tasa de cierre definitivo</dt><dd>${fmtPct(k.resolution_rate)}</dd></div>
            <div><dt>Cierre definitivo</dt><dd>${fmtNumber(k.definitive)}</dd></div>
            <div><dt>Pendientes de auditoría</dt><dd>${fmtNumber(k.pending_validation)}</dd></div>
            <div><dt>Devueltos a revisión</dt><dd>${fmtNumber(k.returned)}</dd></div>
            <div><dt>Baja confianza</dt><dd>${fmtNumber(k.low_confidence)}</dd></div>
            <div><dt>Fuente externa</dt><dd>${fmtNumber(k.external)}</dd></div>
            <div><dt>Cierre promedio</dt><dd>${
              k.avg_close_seconds ? `${Math.round(k.avg_close_seconds / 3600)} h` : "—"
            }</dd></div>
          </dl>
          <div class="semaphore" style="margin-top:16px">
            <span class="badge badge--critical">Crítico</span>
            <span class="badge badge--high">Alto</span>
            <span class="badge badge--medium">Medio</span>
            <span class="badge badge--low">Bajo</span>
          </div>
        </div>
      </article>
    </section>

    <section class="card" style="margin-top:16px">
      <div class="card__head">
        <div>
          <h2>Acuerdo de nivel de servicio (SLA)</h2>
          <p class="muted">Objetivos: asignación ${
            data.sla.targets.assignment_minutes
          } min · revisión ${data.sla.targets.review_hours} h · cierre ${
            data.sla.targets.close_hours
          } h</p>
        </div>
      </div>
      <div class="card__body">
        <div class="sla-grid">
          <div class="sla-tile sla-tile--ok">
            <span aria-hidden="true">🟢</span>
            <b>${fmtNumber(data.sla.open.ok)}</b>
            <span>Dentro del SLA</span>
          </div>
          <div class="sla-tile sla-tile--warning">
            <span aria-hidden="true">🟡</span>
            <b>${fmtNumber(data.sla.open.warning)}</b>
            <span>Próximo a vencer</span>
          </div>
          <div class="sla-tile sla-tile--overdue">
            <span aria-hidden="true">🔴</span>
            <b>${fmtNumber(data.sla.open.overdue)}</b>
            <span>Vencido</span>
          </div>
        </div>
        <dl class="kv" style="margin-top:16px">
          <div><dt>Tiempo de asignación</dt><dd>${fmtDuration(
            data.sla.averages.assignment_seconds,
          )}</dd></div>
          <div><dt>Tiempo de revisión</dt><dd>${fmtDuration(
            data.sla.averages.review_seconds,
          )}</dd></div>
          <div><dt>Tiempo de cierre</dt><dd>${fmtDuration(
            data.sla.averages.close_seconds,
          )}</dd></div>
          <div><dt>Cumplimiento en cerrados</dt><dd>${fmtPct(
            data.sla.compliance_rate,
          )}</dd></div>
        </dl>
      </div>
    </section>

    <section class="card" style="margin-top:16px">
      <div class="card__head">
        <div>
          <h2>Por responsable</h2>
          <p class="muted">Carga activa, cierres y rendimiento de cada revisor.</p>
        </div>
      </div>
      ${
        data.by_responsible.length
          ? `<div class="table-wrap">
               <table class="table">
                 <thead>
                   <tr><th>Responsable</th><th>Activos</th><th>Resueltos</th><th>Críticos</th><th>Rendimiento</th></tr>
                 </thead>
                 <tbody>${data.by_responsible.map(responsibleRow).join("")}</tbody>
               </table>
             </div>`
          : '<div class="card__body"><p class="muted">Todavía no hay casos asignados.</p></div>'
      }
    </section>

    <section class="card" style="margin-top:16px">
      <div class="card__head">
        <div>
          <h2>Casos recientes</h2>
          <p class="muted">Últimos ingresos con su prioridad vigente.</p>
        </div>
        <button class="btn btn--ghost btn--sm" data-action="all-cases">Ver todos</button>
      </div>
      ${
        data.recent_cases.length
          ? `<div class="table-wrap">
              <table class="table">
                <thead>
                  <tr>
                    <th>Caso</th><th>Resultado</th><th>Score</th><th>Riesgo</th>
                    <th>Estado</th><th>Creado</th><th>Responsable</th>
                  </tr>
                </thead>
                <tbody>
                  ${data.recent_cases.map(recentRow).join("")}
                </tbody>
              </table>
            </div>`
          : `<div class="empty"><div class="empty__icon">◇</div><h3>Aún no hay casos</h3><p>Analiza una imagen para crear el primer caso auditable.</p></div>`
      }
    </section>
  `;
}

const COMPARISON_LABELS = [
  ["total", "Casos analizados", (value) => fmtNumber(value)],
  ["fake", "Casos Fake", (value) => fmtNumber(value)],
  ["critical", "Prioridad crítica", (value) => fmtNumber(value)],
  ["open_cases", "Abiertos", (value) => fmtNumber(value)],
  ["pending_validation", "Pendientes de auditoría", (value) => fmtNumber(value)],
  ["definitive", "Cierres definitivos", (value) => fmtNumber(value)],
  ["avg_score", "Score promedio", (value) => (value == null ? "—" : Number(value).toFixed(2))],
];

function deltaCell(item) {
  if (!item || item.delta == null) {
    return '<span class="delta delta--flat">sin base</span>';
  }
  const value = Number(item.delta);
  if (value === 0) return '<span class="delta delta--flat">= sin cambio</span>';
  const arrow = value > 0 ? "↑" : "↓";
  const absolute = Math.abs(value);
  const formatted = Number.isInteger(absolute) ? fmtNumber(absolute) : absolute.toFixed(2);
  const rate = item.rate == null ? "" : ` (${(Math.abs(item.rate) * 100).toFixed(1)} %)`;
  return `<span class="delta delta--${value > 0 ? "up" : "down"}">${arrow} ${formatted}${rate}</span>`;
}

function comparisonCard(comparison) {
  if (!comparison?.available) return "";
  return `
    <article class="card" style="margin-top:16px" data-comparison>
      <div class="card__head">
        <div>
          <h2>Comparación con el periodo anterior</h2>
          <p class="muted">${esc(comparison.previous_period.date_from)} → ${esc(
            comparison.previous_period.date_to,
          )} frente a ${esc(comparison.period.date_from)} → ${esc(comparison.period.date_to)}</p>
        </div>
      </div>
      <div class="card__body">
        <table class="table">
          <thead><tr><th>Indicador</th><th>Actual</th><th>Anterior</th><th>Variación</th></tr></thead>
          <tbody>
            ${COMPARISON_LABELS.map(([key, label, format]) => {
              const item = comparison.deltas[key] || {};
              return `<tr>
                <td>${esc(label)}</td>
                <td><b>${format(item.current)}</b></td>
                <td class="muted">${format(item.previous)}</td>
                <td>${deltaCell(item)}</td>
              </tr>`;
            }).join("")}
          </tbody>
        </table>
      </div>
    </article>`;
}

function kpi(label, value, hint, tone) {
  return `
    <article class="kpi kpi--${tone}">
      <p class="kpi__label">${esc(label)}</p>
      <p class="kpi__value">${value}</p>
      <p class="kpi__hint">${hint}</p>
    </article>
  `;
}

function responsibleRow(row) {
  return `
    <tr>
      <td>
        <div class="table__case">
          <strong>${esc(row.full_name)}</strong>
          <small>${esc(row.email)}</small>
        </div>
      </td>
      <td>${fmtNumber(row.active)}</td>
      <td>${fmtNumber(row.resolved)}</td>
      <td>${fmtNumber(row.critical)}</td>
      <td>
        <div class="score-cell">
          <div class="score-bar"><i style="width:${Math.min(
            100,
            (row.resolution_rate || 0) * 100,
          )}%"></i></div>
          <b>${fmtPct(row.resolution_rate)}</b>
        </div>
        <small class="muted">cierre medio ${fmtDuration(row.avg_close_seconds)}</small>
      </td>
    </tr>
  `;
}

function recentRow(item) {
  return `
    <tr data-goto-case="${esc(item.id)}" tabindex="0">
      <td>
        <div class="table__case">
          <strong>${esc(item.id)}</strong>
          <small>${esc(item.image_filename)}</small>
        </div>
      </td>
      <td>${badgeResult(item.result)}</td>
      <td>
        <div class="score-cell"><div class="score-bar"><i style="width:${Math.min(
          100,
          item.score * 100,
        )}%"></i></div><b>${Number(item.score).toFixed(2)}</b></div>
      </td>
      <td>${badgeRisk(item.risk_level)}</td>
      <td>${badgeStatus(item.status)}</td>
      <td title="${esc(item.created_at)}">${esc(fmtRelative(item.created_at))}</td>
      <td>${esc(item.assigned_to_name || "Sin asignar")}</td>
    </tr>
  `;
}

function shortDay(value) {
  const parsed = new Date(`${value}T00:00:00`);
  if (Number.isNaN(parsed.getTime())) return value;
  return `${parsed.getDate()}/${parsed.getMonth() + 1}`;
}
