import { api } from "../api.js";
import { barChart, donutChart, legend, lineChart } from "../charts.js";
import {
  badgeResult,
  badgeRisk,
  badgeStatus,
  esc,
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
      <article class="kpi kpi--accent">
        <p class="kpi__label">Casos analizados</p>
        <p class="kpi__value">${fmtNumber(k.total)}</p>
        <p class="kpi__hint">${fmtNumber(k.open_cases)} abiertos · ${fmtNumber(
          k.resolved,
        )} resueltos</p>
      </article>
      <article class="kpi kpi--critical">
        <p class="kpi__label">Probables falsos</p>
        <p class="kpi__value">${fmtPct(k.fake_rate)}</p>
        <p class="kpi__hint">${fmtNumber(k.fake)} de ${fmtNumber(k.total)} casos</p>
      </article>
      <article class="kpi kpi--warn">
        <p class="kpi__label">Riesgo crítico</p>
        <p class="kpi__value">${fmtNumber(k.critical)}</p>
        <p class="kpi__hint">${fmtNumber(k.high)} de riesgo alto</p>
      </article>
      <article class="kpi kpi--info">
        <p class="kpi__label">Score promedio</p>
        <p class="kpi__value">${k.avg_score == null ? "—" : Number(k.avg_score).toFixed(2)}</p>
        <p class="kpi__hint">Latencia media ${fmtMs(k.avg_latency_ms)}</p>
      </article>
    </section>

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
