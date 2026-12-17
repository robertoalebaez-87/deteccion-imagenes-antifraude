/**
 * Tableros de resumen, operación y riesgo.
 *
 * Cada vista comparte filtros globales, exportación ejecutiva y navegación
 * entre las páginas de inteligencia. Las tablas permiten abrir el caso sin
 * perder el contexto analítico (drill-through).
 */

import { api } from "../api.js";
import {
  baseChartOption,
  biHeader,
  biTabs,
  bookmarkBar,
  chartCard,
  chartHost,
  emptyChart,
  exportMenu,
  filterBar,
  filtersToQuery,
  heatLabelColor,
  kpiCard,
  loadFilters,
  loadResponsibles,
  mountApex,
  mountEChart,
  mountPlotly,
  palette,
  percent,
  saveFilters,
  shortDate,
  wireBookmarks,
  wireCaseRows,
  wireChartCards,
  wireExports,
  wireFilterBar,
} from "../bi.js";
import {
  PERMISSIONS,
  esc,
  fmtDuration,
  fmtNumber,
  fmtPct,
  fmtRelative,
  hasPermission,
  skeletonTable,
  toast,
} from "../components.js";

/* ------------------------------------------------------------- estructura */
export async function mountBi(host, ctx, config) {
  let filters = loadFilters();
  const responsibles = await loadResponsibles(api);
  const canExport = hasPermission(ctx.state.user, PERMISSIONS.exportRun);
  host.innerHTML = `
    ${biTabs(config.active)}
    ${biHeader({
      eyebrow: config.eyebrow || "Inteligencia operativa",
      title: config.title,
      subtitle: config.subtitle,
      actions: config.actions || "",
    })}
    <div data-bi-filter-host>${filterBar({ filters, responsibles })}</div>
    ${bookmarkBar()}
    ${canExport ? `<div class="bi-toolbar">${exportMenu()}</div>` : ""}
    <div data-bi-body>${skeletonTable(10)}</div>
  `;
  const body = host.querySelector("[data-bi-body]");
  const refresh = async () => {
    window.dispatchEvent(new CustomEvent("bi:teardown"));
    body.innerHTML = skeletonTable(10);
    try {
      await config.load(body, filters);
      wireChartCards(body);
      wireCaseRows(body, ctx);
      config.wire?.(body, ctx, filters);
    } catch (error) {
      body.innerHTML = `<div class="card"><div class="card__body"><p class="form-error">${esc(
        error.message,
      )}</p></div></div>`;
      toast(error.message, "error");
    }
  };
  wireFilterBar(host, filters, (next) => {
    filters = next;
    refresh();
  });
  wireBookmarks(host, {
    route: `#/${config.active}`,
    getFilters: () => filters,
    onApply: (next) => {
      filters = next;
      refresh();
    },
  });
  wireExports(host, { api, filters, canExport });
  const onTheme = () => {
    if (!host.isConnected) {
      window.removeEventListener("theme:change", onTheme);
      return;
    }
    refresh();
  };
  window.addEventListener("theme:change", onTheme);
  await refresh();
}

/* ----------------------------------------------------------------- resumen */
export async function renderBiOverview(host, ctx) {
  await mountBi(host, ctx, {
    active: "bi",
    title: "Inteligencia de la operación",
    subtitle:
      "Una lectura ejecutiva del volumen, el riesgo y la calidad del proceso. El score prioriza la revisión; la decisión siempre es humana.",
    actions: `
      <button class="btn btn--ghost" data-action="refresh">Actualizar</button>
      <button class="btn btn--primary" data-action="new-analysis">Nuevo análisis</button>
    `,
    async load(body, filters) {
      const data = await api.analytics.overview(filtersToQuery(filters));
      body.innerHTML = overviewHtml(data);
      await paintOverviewCharts(body, data);
    },
  });
  host.querySelector("[data-action='refresh']")?.addEventListener("click", () => {
    host.querySelector("[data-bi-filters]")?.requestSubmit();
  });
  host.querySelector("[data-action='new-analysis']")?.addEventListener("click", () => {
    ctx.navigate("#/analyze");
  });
}

function overviewHtml(data) {
  const k = data.kpis;
  const today = k.today ?? 0;
  const summary = data.executive_summary || {};
  return `
    ${
      summary.headline
        ? `<section class="card" style="margin-bottom:16px" data-executive-summary>
             <div class="card__head">
               <div>
                 <h2>Resumen ejecutivo</h2>
                 <p class="muted">Lectura automática de las cifras del periodo con reglas fijas, sin IA generativa.</p>
               </div>
             </div>
             <div class="card__body">
               <p style="font-size:14px;line-height:1.6">${esc(summary.headline)}</p>
               ${
                 (summary.bullets || []).length
                   ? `<ul style="margin:10px 0 0;padding-left:18px;display:grid;gap:6px;font-size:13px">
                        ${summary.bullets.map((item) => `<li>${esc(item)}</li>`).join("")}
                      </ul>`
                   : ""
               }
             </div>
           </section>`
        : ""
    }
    <section class="grid grid--kpis" aria-label="Indicadores de inteligencia">
      ${kpiCard({
        label: "Casos analizados",
        value: fmtNumber(k.total),
        hint: `${fmtNumber(today)} hoy · ${fmtNumber(k.month)} este mes`,
        tone: "accent",
        href: "#/explorer",
      })}
      ${kpiCard({
        label: "Prioridad crítica",
        value: fmtNumber(k.critical),
        hint: `${fmtPct(k.critical_rate)} del total`,
        tone: "critical",
        href: "#/explorer?risk=critical",
      })}
      ${kpiCard({
        label: "Casos Fake",
        value: fmtNumber(k.fake),
        hint: `${fmtPct(k.fake_rate)} del total`,
        tone: "warn",
        href: "#/explorer?result=fake",
      })}
      ${kpiCard({
        label: "Baja confianza",
        value: fmtNumber(k.low_confidence),
        hint: `${fmtPct(k.uncertainty_rate)} requiere lectura cuidadosa`,
        tone: "warn",
        href: "#/risk",
      })}
      ${kpiCard({
        label: "Abiertos",
        value: fmtNumber(k.open),
        hint: `${fmtNumber(k.assigned)} con responsable`,
        tone: "info",
        href: "#/explorer?status=in_review",
      })}
      ${kpiCard({
        label: "Pendientes de auditoría",
        value: fmtNumber(k.pending_validation),
        hint: "cierres esperando validación final",
        tone: "info",
      })}
      ${kpiCard({
        label: "Etiquetado humano",
        value: fmtPct(k.label_coverage),
        hint: `${fmtNumber(k.labeled)} casos con decisión`,
        tone: "ok",
      })}
      ${kpiCard({
        label: "Score promedio",
        value: k.avg_score == null ? "—" : Number(k.avg_score).toFixed(2),
        hint: `Latencia media ${k.avg_latency_ms ?? "—"} ms`,
        tone: "accent",
      })}
    </section>

    <section class="bi-grid" style="margin-top:16px">
      ${chartCard({
        title: "Actividad del periodo",
        subtitle: "Volumen diario y casos clasificados como Fake.",
        className: "bi-span-8",
      })}
      ${chartCard({
        title: "Semáforo de riesgo",
        subtitle: "Prioridad de revisión, no nivel de fraude.",
        className: "bi-span-4",
      })}
      ${chartCard({
        title: "Distribución del score",
        subtitle: "Histograma fino con el umbral medio de decisión.",
        className: "bi-span-6",
      })}
      ${chartCard({
        title: "Estado del flujo",
        subtitle: "Dónde se concentra el trabajo pendiente.",
        className: "bi-span-6",
      })}
    </section>

    <section class="card" style="margin-top:16px">
      <div class="card__head">
        <div>
          <h2>Colas de atención</h2>
          <p class="muted">Casos que conviene revisar primero para sostener el SLA.</p>
        </div>
        <a class="btn btn--ghost btn--sm" href="#/explorer">Abrir explorador</a>
      </div>
      <div class="card__body bi-split">
        <div>
          <h3 style="font-size:14px;margin-bottom:8px">Críticos abiertos</h3>
          ${attentionTable(data.attention.critical)}
        </div>
        <div>
          <h3 style="font-size:14px;margin-bottom:8px">Baja confianza</h3>
          ${attentionTable(data.attention.low_confidence)}
        </div>
      </div>
    </section>

    <section class="card" style="margin-top:16px">
      <div class="card__head">
        <div>
          <h2>Lectura ejecutiva</h2>
          <p class="muted">Señales que explican el periodo sin reemplazar el criterio del analista.</p>
        </div>
      </div>
      <div class="card__body">
        ${insight(
          "El score ordena la cola, no sentencia el caso",
          `Hay ${fmtNumber(k.low_confidence)} casos de baja confianza y ${fmtNumber(
            k.pending_validation,
          )} cierres pendientes de auditoría.`,
        )}
        ${insight(
          "Capacidad de revisión",
          `${fmtNumber(k.assigned)} casos tienen responsable; ${fmtNumber(
            k.open,
          )} siguen abiertos y ${fmtNumber(k.definitive)} ya son definitivos.`,
        )}
        ${insight(
          "Evidencia y trazabilidad",
          `${fmtPct(data.coverage.heatmap_rate)} de los casos conserva mapa de calor y ${fmtPct(
            data.coverage.image_rate,
          )} conserva la imagen original.`,
        )}
      </div>
    </section>
  `;
}

async function paintOverviewCharts(body, data) {
  const theme = palette();
  const daily = data.daily || [];
  const dailyHost = body.querySelector(".bi-span-8 [data-chart]");
  const dailyTotal = daily.reduce((sum, row) => sum + Number(row.total || 0), 0);
  if (!dailyTotal) emptyChart(dailyHost, "No hay actividad registrada en el periodo.");
  else await paintDailyActivity(dailyHost, daily, theme);

  const riskItems = Object.values(data.risk_distribution || {});
  const riskHost = body.querySelector(".bi-span-4 [data-chart]");
  const riskTotal = riskItems.reduce((sum, item) => sum + Number(item.total || 0), 0);
  if (!riskTotal) emptyChart(riskHost, "Sin casos clasificados por riesgo.");
  else await paintRiskDonut(riskHost, riskItems, data.kpis.total, theme);

  const histogram = data.score.histogram;
  const histogramHost = body.querySelectorAll(".bi-span-6 [data-chart]")[0];
  const hasHistogram = (histogram.counts || []).some((value) => Number(value) > 0);
  if (!hasHistogram) {
    emptyChart(histogramHost);
  } else {
    await mountPlotly(
      histogramHost,
      [
        {
          x: histogram.labels,
          y: histogram.real,
          type: "bar",
          name: "Real",
          marker: { color: theme.result.real },
        },
        {
          x: histogram.labels,
          y: histogram.fake,
          type: "bar",
          name: "Fake",
          marker: { color: theme.result.fake },
        },
      ],
      {
        barmode: "stack",
        margin: { l: 8, r: 12, t: 26, b: 8 },
        paper_bgcolor: "rgba(0,0,0,0)",
        plot_bgcolor: "rgba(0,0,0,0)",
        font: { color: theme.inkSoft, size: 10 },
        hoverlabel: {
          bgcolor: theme.surface,
          bordercolor: theme.line,
          font: { color: theme.ink, size: 11 },
        },
        xaxis: {
          title: "Score",
          color: theme.muted,
          gridcolor: theme.line,
          tickangle: -45,
          nticks: 10,
          automargin: true,
        },
        yaxis: {
          title: "Casos",
          color: theme.muted,
          gridcolor: theme.line,
          automargin: true,
        },
        legend: { orientation: "h", y: 1.16, font: { color: theme.inkSoft } },
        shapes: [
          {
            type: "line",
            x0: histogram.threshold,
            x1: histogram.threshold,
            y0: 0,
            y1: 1,
            yref: "paper",
            line: { color: theme.accent, width: 1.4, dash: "dot" },
          },
        ],
      },
      { displayModeBar: false },
    );
  }

  const statusItems = Object.values(data.status_distribution || {}).filter(
    (item) => item.total > 0,
  );
  const statusHost = body.querySelectorAll(".bi-span-6 [data-chart]")[1];
  if (!statusItems.length) emptyChart(statusHost, "Sin casos abiertos en el flujo.");
  else await paintStatusFlow(statusHost, statusItems, theme);
}

async function paintDailyActivity(host, daily, theme) {
  await mountEChart(host, {
    ...baseChartOption(),
    tooltip: { ...baseChartOption().tooltip, trigger: "axis" },
    xAxis: {
      type: "category",
      data: daily.map((row) => shortDate(row.bucket || row.day)),
      axisLine: { lineStyle: { color: theme.line } },
      axisTick: { show: false },
      axisLabel: { color: theme.muted, fontSize: 10, hideOverlap: true },
    },
    yAxis: {
      type: "value",
      splitLine: { lineStyle: { color: theme.line, type: "dashed" } },
      axisLabel: { color: theme.muted, fontSize: 10 },
    },
    series: [
      {
        name: "Casos",
        type: "line",
        smooth: true,
        symbol: "circle",
        symbolSize: 5,
        data: daily.map((row) => row.total),
        lineStyle: { width: 2.4, color: theme.accent },
        itemStyle: { color: theme.accent },
        areaStyle: {
          color: {
            type: "linear",
            x: 0,
            y: 0,
            x2: 0,
            y2: 1,
            colorStops: [
              { offset: 0, color: `${theme.accent}55` },
              { offset: 1, color: `${theme.accent}05` },
            ],
          },
        },
      },
      {
        name: "Fake",
        type: "line",
        smooth: true,
        symbol: "none",
        data: daily.map((row) => row.fake),
        lineStyle: { width: 1.8, color: theme.gold, type: "dashed" },
        itemStyle: { color: theme.gold },
      },
    ],
  });
}

async function paintRiskDonut(host, riskItems, total, theme) {
  await mountApex(host, {
    chart: {
      type: "donut",
      height: 290,
      foreColor: theme.muted,
      background: "transparent",
      fontFamily: "inherit",
    },
    labels: riskItems.map((item) => item.label),
    series: riskItems.map((item) => item.total),
    colors: riskItems.map((item) => theme.risk[item.key] || theme.accent),
    stroke: { colors: [theme.surface], width: 2 },
    legend: { position: "bottom", fontSize: "11px", labels: { colors: theme.inkSoft } },
    dataLabels: { enabled: false },
    plotOptions: {
      pie: {
        donut: {
          size: "68%",
          labels: {
            show: true,
            name: { fontSize: "11px", color: theme.muted },
            value: { fontSize: "23px", fontFamily: "Georgia, serif", color: theme.ink },
            total: {
              show: true,
              label: "CASOS",
              color: theme.muted,
              formatter: () => fmtNumber(total),
            },
          },
        },
      },
    },
    tooltip: { theme: theme.dark ? "dark" : "light" },
  });
}

async function paintStatusFlow(host, statusItems, theme) {
  await mountEChart(host, {
    ...baseChartOption(),
    tooltip: { ...baseChartOption().tooltip, trigger: "item" },
    xAxis: {
      type: "value",
      splitLine: { lineStyle: { color: theme.line, type: "dashed" } },
      axisLabel: { color: theme.muted, fontSize: 10 },
    },
    yAxis: {
      type: "category",
      data: statusItems.map((item) => item.label),
      axisLine: { lineStyle: { color: theme.line } },
      axisLabel: { color: theme.inkSoft, fontSize: 11, width: 110, overflow: "truncate" },
    },
    series: [
      {
        type: "bar",
        data: statusItems.map((item) => ({
          value: item.total,
          itemStyle: { color: statusColor(item.key, theme) },
        })),
        barWidth: 16,
        itemStyle: { borderRadius: [0, 6, 6, 0] },
        label: { show: true, position: "right", color: theme.muted, fontSize: 10 },
      },
    ],
  });
}

function attentionTable(items) {
  if (!items?.length) {
    return `<p class="muted" style="font-size:12px">Sin casos en esta cola.</p>`;
  }
  return `
    <div class="table-wrap">
      <table class="table">
        <thead><tr><th>Caso</th><th>Riesgo</th><th>Score</th><th>Creado</th></tr></thead>
        <tbody>
          ${items
            .map(
              (item) => `
                <tr data-goto-case="${esc(item.id)}" tabindex="0">
                  <td><div class="table__case"><strong>${esc(item.id)}</strong>
                    <small>${esc(item.image_filename || "")}</small></div></td>
                  <td>${esc(item.risk_label || item.risk_level_label || item.risk_level)}</td>
                  <td>${Number(item.score || 0).toFixed(2)}</td>
                  <td title="${esc(item.created_at)}">${esc(fmtRelative(item.created_at))}</td>
                </tr>
              `,
            )
            .join("")}
        </tbody>
      </table>
    </div>
  `;
}

function insight(title, text) {
  return `
    <div class="bi-insight">
      <span class="bi-insight__glyph" aria-hidden="true">→</span>
      <div><strong>${esc(title)}.</strong> ${esc(text)}</div>
    </div>
  `;
}

function statusColor(key, theme) {
  return (
    {
      pending: theme.warn,
      in_review: theme.info,
      escalated: theme.critical,
      closed: theme.gold,
      definitive: theme.ok,
      returned: theme.warn,
    }[key] || theme.muted
  );
}

/* --------------------------------------------------------------- operación */
export async function renderOperations(host, ctx) {
  await mountBi(host, ctx, {
    active: "operations",
    title: "Operación en tiempo real",
    subtitle:
      "Carga del equipo, ritmo de ingreso y cumplimiento del acuerdo de nivel de servicio. La prioridad sale del riesgo; la capacidad se decide aquí.",
    async load(body, filters) {
      const [overview, trends, dashboard] = await Promise.all([
        api.analytics.overview(filtersToQuery(filters)),
        api.analytics.trends({ ...filtersToQuery(filters), period: "day" }),
        api.dashboard({ days: filters.days || 30 }),
      ]);
      body.innerHTML = operationsHtml(overview, trends, dashboard);
      await paintOperations(body, overview, trends);
    },
  });
}

function operationsHtml(overview, trends, dashboard) {
  const k = overview.kpis;
  const sla = dashboard.sla || { open: {}, averages: {} };
  return `
    <section class="grid grid--kpis" aria-label="Indicadores de operación">
      ${kpiCard({
        label: "Hoy",
        value: fmtNumber(k.today),
        hint: `${fmtNumber(k.today_fake)} Fake · ${fmtNumber(k.today_critical)} críticos`,
        tone: "accent",
      })}
      ${kpiCard({
        label: "Mes en curso",
        value: fmtNumber(k.month),
        hint: `${fmtNumber(k.month_fake)} Fake · ${fmtNumber(k.month_critical)} críticos`,
        tone: "info",
      })}
      ${kpiCard({
        label: "Asignados abiertos",
        value: fmtNumber(k.assigned),
        hint: "responsables con carga activa",
        tone: "warn",
      })}
      ${kpiCard({
        label: "Cumplimiento SLA",
        value: fmtPct(sla.compliance_rate ?? 0),
        hint: `${fmtNumber(sla.open?.overdue ?? 0)} vencidos`,
        tone: "ok",
      })}
      ${kpiCard({
        label: "Cierre promedio",
        value: fmtDuration(k.avg_close_seconds),
        hint: "desde la ingesta hasta el cierre",
        tone: "info",
      })}
      ${kpiCard({
        label: "Asignación promedio",
        value: fmtDuration(k.avg_assignment_seconds),
        hint: "tiempo hasta tener responsable",
        tone: "accent",
      })}
      ${kpiCard({
        label: "Latencia del modelo",
        value: k.avg_latency_ms == null ? "—" : `${Math.round(k.avg_latency_ms)} ms`,
        hint: "promedio por análisis",
        tone: "ok",
      })}
      ${kpiCard({
        label: "Cola vencida",
        value: fmtNumber(sla.open?.overdue ?? 0),
        hint: `${fmtNumber(sla.open?.warning ?? 0)} próximos a vencer`,
        tone: "critical",
        href: "#/explorer?status=in_review",
      })}
    </section>

    <section class="bi-grid" style="margin-top:16px">
      ${chartCard({
        title: "Ritmo de ingesta",
        subtitle: "Casos por día y proporción Fake.",
        className: "bi-span-8",
      })}
      ${chartCard({
        title: "Carga por responsable",
        subtitle: "Casos activos y resueltos por revisor.",
        className: "bi-span-4",
      })}
      ${chartCard({
        title: "Embudo del flujo",
        subtitle: "Del ingreso a la validación final del auditor.",
        className: "bi-span-5",
      })}
      ${chartCard({
        title: "Semáforo SLA",
        subtitle: "Estado de los casos abiertos.",
        className: "bi-span-7",
        body: `<div class="card__body">${slaTiles(sla)}${slaAverages(sla)}</div>`,
      })}
    </section>

    <section class="card" style="margin-top:16px">
      <div class="card__head">
        <div>
          <h2>Variación frente al periodo anterior</h2>
          <p class="muted">Comparación equivalente de la ventana seleccionada.</p>
        </div>
      </div>
      <div class="card__body">
        ${comparisonStrip(trends.comparison)}
      </div>
    </section>
  `;
}

async function paintOperations(body, overview, trends) {
  const theme = palette();
  const daily = trends.daily || [];
  await mountEChart(body.querySelector(".bi-span-8 [data-chart]"), {
    ...baseChartOption(),
    xAxis: {
      type: "category",
      data: daily.map((row) => shortDate(row.bucket || row.day)),
      axisLine: { lineStyle: { color: theme.line } },
      axisTick: { show: false },
      axisLabel: { color: theme.muted, fontSize: 10, hideOverlap: true },
    },
    yAxis: {
      type: "value",
      splitLine: { lineStyle: { color: theme.line, type: "dashed" } },
      axisLabel: { color: theme.muted, fontSize: 10 },
    },
    series: [
      {
        name: "Casos",
        type: "bar",
        data: daily.map((row) => row.total),
        itemStyle: { color: theme.accent, borderRadius: [4, 4, 0, 0] },
        barMaxWidth: 22,
      },
      {
        name: "Fake",
        type: "line",
        smooth: true,
        data: daily.map((row) => row.fake),
        lineStyle: { color: theme.gold, width: 2 },
        itemStyle: { color: theme.gold },
      },
    ],
  });

  const responsible = overview.responsible_distribution || [];
  await mountApex(body.querySelector(".bi-span-4 [data-chart]"), {
    chart: {
      type: "bar",
      height: 290,
      foreColor: theme.muted,
      background: "transparent",
      toolbar: { show: false },
    },
    series: [
      { name: "Casos", data: responsible.map((row) => row.total) },
      { name: "Fake", data: responsible.map((row) => row.fake) },
    ],
    colors: [theme.accent, theme.gold],
    plotOptions: { bar: { horizontal: true, borderRadius: 4, barHeight: "55%" } },
    xaxis: {
      categories: responsible.map((row) => row.label || "Sin asignar"),
      labels: {
        style: { fontSize: "10px", colors: [theme.inkSoft] },
        hideOverlap: true,
        trim: true,
      },
    },
    yaxis: { labels: { style: { colors: [theme.muted] } } },
    grid: { borderColor: theme.line, strokeDashArray: 3 },
    legend: { position: "top", fontSize: "11px", labels: { colors: theme.inkSoft } },
    tooltip: { theme: theme.dark ? "dark" : "light" },
  });

  const status = Object.values(overview.status_distribution || {});
  await mountEChart(body.querySelector(".bi-span-5 [data-chart]"), {
    ...baseChartOption(),
    tooltip: { ...baseChartOption().tooltip, trigger: "item", formatter: "{b}: {c}" },
    series: [
      {
        type: "funnel",
        left: "8%",
        right: "8%",
        top: 16,
        bottom: 12,
        minSize: "34%",
        gap: 2,
        sort: "none",
        label: {
          position: "inside",
          // Sobre fondos claros (oro, rojo claro) el texto oscuro se lee mejor.
          color: theme.dark ? "#16181c" : "#fff",
          fontSize: 11,
          formatter: "{b}\n{c}",
        },
        itemStyle: { borderColor: theme.surface, borderWidth: 2 },
        data: status
          .filter((item) => item.total > 0)
          .map((item) => ({
            name: item.label,
            value: item.total,
            itemStyle: { color: statusColor(item.key, theme) },
          })),
      },
    ],
  });
}

function slaTiles(sla) {
  return `
    <div class="sla-grid">
      <div class="sla-tile sla-tile--ok"><span aria-hidden="true">🟢</span>
        <b>${fmtNumber(sla.open?.ok ?? 0)}</b><span>Dentro del SLA</span></div>
      <div class="sla-tile sla-tile--warning"><span aria-hidden="true">🟡</span>
        <b>${fmtNumber(sla.open?.warning ?? 0)}</b><span>Próximo a vencer</span></div>
      <div class="sla-tile sla-tile--overdue"><span aria-hidden="true">🔴</span>
        <b>${fmtNumber(sla.open?.overdue ?? 0)}</b><span>Vencido</span></div>
    </div>
  `;
}

function slaAverages(sla) {
  return `
    <div class="bi-metric-list" style="margin-top:14px">
      <div class="bi-metric"><p class="bi-metric__label">Asignación</p>
        <p class="bi-metric__value">${fmtDuration(sla.averages?.assignment_seconds)}</p></div>
      <div class="bi-metric"><p class="bi-metric__label">Revisión</p>
        <p class="bi-metric__value">${fmtDuration(sla.averages?.review_seconds)}</p></div>
      <div class="bi-metric"><p class="bi-metric__label">Cierre</p>
        <p class="bi-metric__value">${fmtDuration(sla.averages?.close_seconds)}</p></div>
      <div class="bi-metric"><p class="bi-metric__label">Cumplimiento</p>
        <p class="bi-metric__value">${fmtPct(sla.compliance_rate ?? 0)}</p></div>
    </div>
  `;
}

function comparisonStrip(comparison) {
  if (!comparison?.available) {
    return `<p class="muted">La comparación estará disponible cuando se seleccione una ventana temporal.</p>`;
  }
  const labels = {
    total: "Casos",
    fake: "Fake",
    critical: "Críticos",
    low_confidence: "Baja confianza",
    open_cases: "Abiertos",
    definitive: "Definitivos",
  };
  return `
    <div class="bi-metric-list">
      ${Object.entries(comparison.deltas)
        .map(([key, item]) => {
          const change = Number(item.change_rate || 0) * 100;
          const direction = change > 0 ? "▲" : change < 0 ? "▼" : "●";
          const color = change > 0 ? "var(--warn)" : change < 0 ? "var(--ok)" : "var(--muted)";
          return `
            <div class="bi-metric">
              <p class="bi-metric__label">${esc(labels[key] || key)}</p>
              <p class="bi-metric__value">${fmtNumber(item.current)}</p>
              <p class="bi-metric__hint" style="color:${color}">
                ${direction} ${Math.abs(change).toFixed(1)}% · antes ${fmtNumber(item.previous)}
              </p>
            </div>
          `;
        })
        .join("")}
    </div>
    <p class="muted" style="margin-top:10px;font-size:11.5px">
      Periodo actual ${esc(comparison.current_range.date_from)} a ${esc(
        comparison.current_range.date_to,
      )} · comparado con ${esc(comparison.previous_range.date_from)} a ${esc(
        comparison.previous_range.date_to,
      )}.
    </p>
  `;
}

/* ------------------------------------------------------------------ riesgo */
export async function renderRisk(host, ctx) {
  await mountBi(host, ctx, {
    active: "risk",
    title: "Mapa de riesgo y priorización",
    subtitle:
      "El riesgo ordena la cola de revisión. Ningún nivel equivale a una declaración automática de fraude: el analista decide con evidencia.",
    async load(body, filters) {
      const data = await api.analytics.risk(filtersToQuery(filters));
      body.innerHTML = riskHtml(data);
      await paintRisk(body, data);
    },
  });
}

function riskHtml(data) {
  const t = data.totals;
  return `
    <section class="grid grid--kpis" aria-label="Indicadores de riesgo">
      ${kpiCard({ label: "Casos", value: fmtNumber(t.total), hint: "en la ventana filtrada", tone: "accent" })}
      ${kpiCard({ label: "Críticos", value: fmtNumber(t.critical), hint: fmtPct(t.critical_rate), tone: "critical" })}
      ${kpiCard({ label: "Alto riesgo", value: fmtNumber(t.high), hint: "segunda prioridad", tone: "warn" })}
      ${kpiCard({ label: "Baja confianza", value: fmtNumber(t.low_confidence), hint: fmtPct(t.uncertainty_rate), tone: "warn" })}
      ${kpiCard({ label: "Cerca del umbral", value: fmtNumber(t.uncertain), hint: "score a ±0.10 del umbral", tone: "info" })}
      ${kpiCard({ label: "Pendientes de auditoría", value: fmtNumber(t.pending_validation), hint: "cierres sin validar", tone: "info" })}
      ${kpiCard({ label: "Sin responsable", value: fmtNumber(t.unassigned), hint: "cola sin asignar", tone: "warn" })}
      ${kpiCard({ label: "Reasignaciones", value: fmtNumber(data.reassignments.length), hint: "cambios de responsable recientes", tone: "accent" })}
    </section>

    <section class="bi-grid" style="margin-top:16px">
      ${chartCard({
        title: "Matriz de riesgo",
        subtitle: "Nivel de prioridad por estado del flujo.",
        className: "bi-span-8",
      })}
      ${chartCard({
        title: "Composición del riesgo",
        subtitle: "Participación de cada nivel.",
        className: "bi-span-4",
      })}
    </section>

    <section class="bi-grid" style="margin-top:16px">
      ${queueCard("Críticos abiertos", "risk", data.queues.critical)}
      ${queueCard("Baja confianza", "uncertainty", data.queues.low_confidence)}
      ${queueCard("Cerca del umbral", "threshold", data.queues.uncertain)}
      ${queueCard("Pendientes de validación", "audit", data.queues.pending_validation)}
      ${queueCard("Sin responsable", "assignment", data.queues.unassigned)}
      <article class="card bi-span-4">
        <div class="card__head"><div><h2>Reasignaciones</h2>
          <p class="muted">Casos con más cambios de responsable.</p></div></div>
        <div class="card__body">
          ${
            data.reassignments.length
              ? `<div class="bi-stack">${data.reassignments
                  .map(
                    (item) => `
                      <div class="bi-timeline__item" style="margin-left:0">
                        <div class="bi-timeline__head">
                          <strong>${esc(item.case_id)}</strong>
                          <time>${esc(fmtRelative(item.last_at))}</time>
                        </div>
                        <p>${fmtNumber(item.changes)} cambio(s) · último por ${esc(
                          item.actor_name,
                        )}</p>
                      </div>
                    `,
                  )
                  .join("")}</div>`
              : '<p class="muted" style="font-size:12px">Sin reasignaciones registradas.</p>'
          }
        </div>
      </article>
    </section>
  `;
}

function queueCard(title, tone, items) {
  return `
    <article class="card bi-span-4">
      <div class="card__head">
        <div><h2>${esc(title)}</h2><p class="muted">${fmtNumber(items?.length || 0)} casos visibles</p></div>
        <span class="badge badge--${tone}">${fmtNumber(items?.length || 0)}</span>
      </div>
      <div class="card__body bi-scroll">
        ${
          items?.length
            ? `<table class="table"><tbody>${items
                .map(
                  (item) => `
                    <tr data-goto-case="${esc(item.id)}" tabindex="0">
                      <td><div class="table__case"><strong>${esc(item.id)}</strong>
                        <small>${esc(item.risk_label || item.risk_level_label || item.risk_level)} ·
                        ${Number(item.score || 0).toFixed(2)}</small></div></td>
                      <td style="text-align:right">${esc(fmtRelative(item.created_at))}</td>
                    </tr>
                  `,
                )
                .join("")}</tbody></table>`
            : '<p class="muted" style="font-size:12px">Cola vacía para este filtro.</p>'
        }
      </div>
    </article>
  `;
}

async function paintRisk(body, data) {
  const theme = palette();
  const matrix = data.matrix;
  const statusLabels = Object.fromEntries(
    Object.values(data.status_distribution || {}).map((item) => [item.key, item.label]),
  );
  const riskLabels = Object.fromEntries(
    Object.values(data.risk_distribution || {}).map((item) => [item.key, item.label]),
  );
  const matrixMax = Math.max(1, matrix.max);
  const values = matrix.cells.map((cell) => ({
    value: [
      matrix.statuses.indexOf(cell.status),
      matrix.risk_levels.indexOf(cell.risk_level),
      cell.total,
    ],
    label: { color: heatLabelColor(cell.total, matrixMax, theme) },
  }));
  await mountEChart(body.querySelector(".bi-span-8 [data-chart]"), {
    ...baseChartOption(),
    tooltip: {
      ...baseChartOption().tooltip,
      trigger: "item",
      formatter: (params) =>
        `${riskLabels[matrix.risk_levels[params.value[1]]] || ""} · ${
          statusLabels[matrix.statuses[params.value[0]]] || ""
        }<br/>${params.value[2]} casos`,
    },
    grid: { left: 8, right: 16, top: 16, bottom: 70, containLabel: true },
    xAxis: {
      type: "category",
      data: matrix.statuses.map((key) => statusLabels[key] || key),
      axisLabel: {
        color: theme.inkSoft,
        fontSize: 9,
        interval: 0,
        rotate: 35,
        overflow: "truncate",
        width: 80,
      },
      axisTick: { show: false },
      axisLine: { lineStyle: { color: theme.line } },
    },
    yAxis: {
      type: "category",
      data: matrix.risk_levels.map((key) => riskLabels[key] || key),
      axisLabel: { color: theme.inkSoft, fontSize: 10, width: 90, overflow: "truncate" },
      axisTick: { show: false },
      axisLine: { lineStyle: { color: theme.line } },
    },
    visualMap: {
      min: 0,
      max: Math.max(1, matrix.max),
      calculable: true,
      orient: "horizontal",
      left: "center",
      bottom: 0,
      textStyle: { color: theme.muted, fontSize: 9 },
      inRange: { color: theme.dark ? ["#222833", "#7c3040", "#ff6b7a"] : ["#f3eee2", "#d9a29f", "#7c1018"] },
    },
    series: [
      {
        type: "heatmap",
        data: values,
        label: {
          show: true,
          color: theme.ink,
          fontSize: 10,
          formatter: (params) => (params.value[2] ? params.value[2] : ""),
        },
        itemStyle: { borderColor: theme.surface, borderWidth: 2 },
        emphasis: { itemStyle: { shadowBlur: 8, shadowColor: "rgba(0,0,0,.25)" } },
      },
    ],
  });

  const distribution = Object.values(data.risk_distribution || {});
  await mountApex(body.querySelector(".bi-span-4 [data-chart]"), {
    chart: {
      type: "bar",
      height: 300,
      foreColor: theme.muted,
      background: "transparent",
      toolbar: { show: false },
    },
    series: [{ name: "Casos", data: distribution.map((item) => item.total) }],
    colors: distribution.map((item) => theme.risk[item.key] || theme.accent),
    plotOptions: {
      bar: { horizontal: true, distributed: true, borderRadius: 4, barHeight: "58%" },
    },
    xaxis: {
      categories: distribution.map((item) => item.label),
      labels: {
        style: { fontSize: "10px", colors: [theme.inkSoft] },
        hideOverlap: true,
        trim: true,
      },
    },
    yaxis: { labels: { style: { fontSize: "11px", colors: [theme.muted] } } },
    grid: { borderColor: theme.line, strokeDashArray: 3 },
    dataLabels: {
      enabled: true,
      formatter: (value) =>
        data.totals.total
          ? `${value} · ${Math.round((value / data.totals.total) * 100)}%`
          : value,
      style: { fontSize: "10px", colors: [theme.inkSoft] },
      offsetX: 6,
    },
    legend: { show: false },
    tooltip: { theme: theme.dark ? "dark" : "light" },
  });
}

/* --------------------------------------------------------------- utilidades */
export { chartHost, emptyChart, saveFilters, wireExports };
