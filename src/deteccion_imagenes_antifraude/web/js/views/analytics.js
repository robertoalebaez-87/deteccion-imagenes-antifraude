/**
 * Analítica del modelo, tendencias y trazabilidad.
 */

import { api } from "../api.js";
import {
  baseChartOption,
  chartCard,
  emptyChart,
  filtersToQuery,
  heatLabelColor,
  kpiCard,
  mountApex,
  mountEChart,
  mountPlotly,
  palette,
  shortDate,
  wireChartCards,
} from "../bi.js";
import { esc, fmtNumber, fmtPct, fmtRelative } from "../components.js";
import { mountBi } from "./intelligence.js";

/* ------------------------------------------------------------------ modelo */
export async function renderModel(host, ctx) {
  await mountBi(host, ctx, {
    active: "model",
    title: "Analítica del modelo",
    subtitle:
      "La matriz de confusión usa la clasificación humana como referencia. Sin decisiones registradas no hay métricas supervisadas: el modelo sólo prioriza.",
    async load(body, filters) {
      const [data, drift] = await Promise.all([
        api.analytics.model(filtersToQuery(filters)),
        api.analytics.drift(filtersToQuery(filters)),
      ]);
      body.innerHTML = modelHtml(data, drift);
      await paintModel(body, data);
    },
  });
}

function modelHtml(data, drift) {
  const metrics = data.confusion.metrics;
  const coverage = data.coverage;
  return `
    <section class="grid grid--kpis" aria-label="Métricas del modelo">
      ${kpiCard({
        label: "Acuerdo humano",
        value: fmtPct(metrics.agreement_rate),
        hint: `${fmtNumber(coverage.labeled)} casos etiquetados`,
        tone: "accent",
      })}
      ${kpiCard({
        label: "Precisión Fake",
        value: fmtPct(metrics.precision),
        hint: "cuando el modelo prioriza Fake",
        tone: "warn",
      })}
      ${kpiCard({
        label: "Exhaustividad Fake",
        value: fmtPct(metrics.recall),
        hint: "Fake detectados por el modelo",
        tone: "warn",
      })}
      ${kpiCard({
        label: "F1 Fake",
        value: fmtPct(metrics.f1),
        hint: "equilibrio precisión/exhaustividad",
        tone: "accent",
      })}
      ${kpiCard({
        label: "Especificidad",
        value: fmtPct(metrics.specificity),
        hint: "Real correctamente priorizados",
        tone: "ok",
      })}
      ${kpiCard({
        label: "Cobertura de etiquetas",
        value: fmtPct(coverage.label_rate),
        hint: `${fmtNumber(coverage.labeled)} de ${fmtNumber(coverage.total)} casos`,
        tone: "info",
      })}
      ${kpiCard({
        label: "Desacuerdos",
        value: fmtNumber(data.disagreements.length),
        hint: "casos donde modelo y humano difieren",
        tone: "critical",
      })}
      ${kpiCard({
        label: "Mapas de calor",
        value: fmtPct(coverage.heatmaps.heatmap_rate),
        hint: "cobertura de explicabilidad visual",
        tone: "ok",
      })}
    </section>

    ${driftCard(drift)}

    <section class="bi-grid" style="margin-top:16px">
      ${chartCard({
        title: "Matriz de confusión",
        subtitle: "Filas: decisión humana. Columnas: resultado del modelo.",
        className: "bi-span-6",
      })}
      ${chartCard({
        title: "Calibración del score",
        subtitle: "Tasa Fake observada frente al score medio de cada tramo.",
        className: "bi-span-6",
      })}
      ${modelSourceTable(data.by_source || [])}
      ${reviewerTable(data.reviewers || [], data.reviewer_summary || {})}
      ${frozenCard(data.frozen || {})}
      <article class="card bi-span-6">
        <div class="card__head"><div><h2>Lectura de calidad</h2>
          <p class="muted">Qué significan estas métricas para la operación.</p></div></div>
        <div class="card__body">
          ${qualityLine(data.calibration_quality || {}, data.uncertainty || {})}
          ${(data.insights || [])
            .map(
              (text) => `
                <div class="bi-insight">
                  <span class="bi-insight__glyph" aria-hidden="true">→</span>
                  <div>${esc(text)}</div>
                </div>
              `,
            )
            .join("")}
        </div>
      </article>
      <article class="card bi-span-6">
        <div class="card__head"><div><h2>Casos con desacuerdo</h2>
          <p class="muted">Modelo y analista no coinciden: requieren lectura prioritaria.</p></div>
          <a class="btn btn--ghost btn--sm" href="#/explorer">Explorar</a></div>
        <div class="card__body bi-scroll">
          ${caseTable(data.disagreements)}
        </div>
      </article>
    </section>
  `;
}

function modelSourceTable(items) {
  if (!items.length) {
    return `
      <article class="card bi-span-6">
        <div class="card__head"><div><h2>Desempeño por fuente</h2>
          <p class="muted">Aún no hay decisiones humanas para separar local y externo.</p></div></div>
      </article>`;
  }
  return `
    <article class="card bi-span-6">
      <div class="card__head"><div><h2>Desempeño por fuente</h2>
        <p class="muted">El modelo local y el respaldo externo pueden tener distribuciones distintas.</p></div></div>
      <div class="card__body table-wrap">
        <table class="table table-sm">
          <thead><tr><th>Fuente</th><th class="text-end">n</th><th class="text-end">Acuerdo</th>
            <th class="text-end">Precisión</th><th class="text-end">Recall</th>
            <th class="text-end">Especificidad</th></tr></thead>
          <tbody>
            ${items
              .map(
                (item) => `
              <tr>
                <td>${esc(item.label || item.source)}</td>
                <td class="text-end">${fmtNumber(item.total)}</td>
                <td class="text-end">${fmtPct(item.metrics.agreement_rate)}</td>
                <td class="text-end">${fmtPct(item.metrics.precision)}</td>
                <td class="text-end">${fmtPct(item.metrics.recall)}</td>
                <td class="text-end">${fmtPct(item.metrics.specificity)}</td>
              </tr>`,
              )
              .join("")}
          </tbody>
        </table>
      </div>
    </article>`;
}

function reviewerTable(items, summary) {
  if (!items.length) {
    return `
      <article class="card bi-span-6">
        <div class="card__head"><div><h2>Calidad de la referencia humana</h2>
          <p class="muted">Aparecerá cuando los analistas cierren casos con decisión Real/Fake.</p></div></div>
      </article>`;
  }
  return `
    <article class="card bi-span-6">
      <div class="card__head">
        <div><h2>Calidad de la referencia humana</h2>
          <p class="muted">El modelo solo prioriza: la decisión del revisor es la referencia.
            Kappa descuenta el acuerdo esperado por azar.</p></div>
        <span class="badge badge--${summary.small_sample ? "warning" : "ok"}">
          ${summary.small_sample ? "Muestra pequeña" : "Muestra suficiente"}
        </span>
      </div>
      <div class="card__body table-wrap">
        <table class="table table-sm">
          <thead><tr><th>Revisor</th><th class="text-end">n</th><th class="text-end">Acuerdo</th>
            <th class="text-end">Kappa</th><th class="text-end">Anula</th>
            <th class="text-end">Fake</th><th class="text-end">Baja conf.</th>
            <th class="text-end">Auditoría</th><th class="text-end">Decisión</th></tr></thead>
          <tbody>
            ${items
              .map(
                (item) => `
              <tr>
                <td title="${esc(item.email)}">${esc(item.name)}</td>
                <td class="text-end">${fmtNumber(item.labeled)}</td>
                <td class="text-end">${fmtPct(item.agreement_rate)}</td>
                <td class="text-end">${item.kappa === null ? "—" : Number(item.kappa).toFixed(2)}</td>
                <td class="text-end">${fmtNumber(item.overrides)}</td>
                <td class="text-end">${fmtPct(item.fake_rate)}</td>
                <td class="text-end">${fmtNumber(item.low_confidence)}</td>
                <td class="text-end">${
                  item.audit_confirmation_rate === null
                    ? "—"
                    : `${fmtNumber(item.confirmed)}/${fmtNumber(item.confirmed + item.rejected)}`
                }</td>
                <td class="text-end">${
                  item.avg_decision_seconds === null
                    ? "—"
                    : `${Math.max(1, Math.round(item.avg_decision_seconds / 60))} min`
                }</td>
              </tr>`,
              )
              .join("")}
          </tbody>
        </table>
      </div>
    </article>`;
}

function qualityLine(quality, uncertainty) {
  const parts = [];
  if (quality.labeled) {
    parts.push(`ECE ${Number(quality.ece || 0).toFixed(3)}`);
    if (quality.brier !== null && quality.brier !== undefined) {
      parts.push(`Brier ${Number(quality.brier).toFixed(3)}`);
    }
  }
  const accuracy = uncertainty.metrics?.accuracy;
  if (accuracy) {
    parts.push(`Exactitud IC 95 % ${fmtPct(accuracy[0])}–${fmtPct(accuracy[1])}`);
  }
  if (!parts.length) {
    return "";
  }
  return `<p class="muted" style="margin:0 0 10px">${esc(parts.join(" · "))}</p>`;
}

function frozenCard(frozen) {
  if (!frozen.available) {
    return `
      <article class="card bi-span-6">
        <div class="card__head"><div><h2>Evaluación congelada (test)</h2>
          <p class="muted">No publicada todavía. El arnés está en scripts/evaluate.py y el umbral en config/threshold.yaml.</p></div></div>
      </article>`;
  }
  const matrix = frozen.confusion_matrix || {};
  const badge =
    frozen.conclusive === false
      ? '<span class="badge badge--warning">Muestra insuficiente</span>'
      : `<span class="badge badge--${frozen.feasible ? "ok" : "warning"}">${
          frozen.feasible ? "Factible" : "No factible"
        }</span>`;
  const caveat =
    frozen.conclusive === false
      ? `<p class="muted" style="margin-top:10px">n = ${fmtNumber(
          frozen.sample_size,
        )} &lt; ${fmtNumber(
          frozen.minimum_sample,
        )}: los porcentajes son anecdóticos. No los uses para afirmar desempeño del modelo.</p>`
      : "";
  return `
    <article class="card bi-span-6">
      <div class="card__head">
        <div><h2>Evaluación congelada (test)</h2>
          <p class="muted">Umbral ${fmtNumber(frozen.threshold)} · calibrado en ${esc(
            frozen.calibrated_on || "-",
          )} · ${fmtNumber(frozen.total)} casos</p></div>
        ${badge}
      </div>
      <div class="card__body grid grid--two">
        <p><span class="muted">Recall Fake</span><br /><b>${fmtPct(frozen.recall_fake)}</b></p>
        <p><span class="muted">FPR Real</span><br /><b>${fmtPct(frozen.fpr_real)}</b></p>
        <p><span class="muted">Exactitud</span><br /><b>${fmtPct(frozen.accuracy)}</b></p>
        <p><span class="muted">Matriz</span><br /><b>TP ${fmtNumber(
          matrix.true_positive,
        )} · FP ${fmtNumber(matrix.false_positive)} · FN ${fmtNumber(
          matrix.false_negative,
        )} · TN ${fmtNumber(matrix.true_negative)}</b></p>
      </div>
      ${caveat}
    </article>`;
}

function driftCard(drift) {
  if (!drift) return "";
  const tone =
    drift.level === "high" ? "critical" : drift.level === "warning" ? "warning" : "ok";
  const label = drift.label || (drift.insufficient ? "Muestra insuficiente" : "Sin datos");
  const mean = (value) => (value == null ? "—" : Number(value).toFixed(2));
  return `
    <article class="card" style="margin-top:16px" data-drift>
      <div class="card__head">
        <div>
          <h2>Deriva del score</h2>
          <p class="muted">Periodo actual frente al anterior de igual duración (PSI y KS).</p>
        </div>
        <span class="badge badge--${tone}">${esc(label)}</span>
      </div>
      <div class="card__body grid grid--two">
        <p><span class="muted">PSI</span><br /><b>${
          drift.psi == null ? "—" : Number(drift.psi).toFixed(3)
        }</b></p>
        <p><span class="muted">KS</span><br /><b>${
          drift.ks == null ? "—" : Number(drift.ks).toFixed(3)
        }</b></p>
        <p><span class="muted">Periodo actual</span><br /><b>${fmtNumber(
          drift.current.total,
        )} casos</b> · media ${mean(drift.current.mean_score)}</p>
        <p><span class="muted">Periodo anterior</span><br /><b>${fmtNumber(
          drift.previous.total,
        )} casos</b> · media ${mean(drift.previous.mean_score)}</p>
      </div>
      <div class="card__body" style="padding-top:0">
        <p class="muted" style="font-size:12.5px">${esc(drift.interpretation || "")}</p>
      </div>
    </article>`;
}

async function paintModel(body, data) {
  const theme = palette();
  const matrix = data.confusion.matrix;
  const matrixMax = Math.max(1, ...matrix.values.flat());
  const dataPoints = [];
  matrix.values.forEach((row, y) => {
    row.forEach((value, x) =>
      dataPoints.push({
        value: [x, y, value],
        label: { color: heatLabelColor(value, matrixMax, theme) },
      }),
    );
  });
  await mountEChart(body.querySelector(".bi-span-6 [data-chart]"), {
    ...baseChartOption(),
    tooltip: {
      ...baseChartOption().tooltip,
      trigger: "item",
      formatter: (params) => {
        const actual = matrix.rows[params.value[1]];
        const predicted = matrix.columns[params.value[0]];
        return `Humano: ${actual === "fake" ? "Fake" : "Real"}<br/>Modelo: ${
          predicted === "fake" ? "Fake" : "Real"
        }<br/><b>${params.value[2]} casos</b>`;
      },
    },
    grid: { left: 90, right: 30, top: 40, bottom: 50 },
    xAxis: {
      type: "category",
      data: ["Prioriza Fake", "Prioriza Real"],
      axisLabel: { color: theme.inkSoft, fontSize: 11 },
      axisLine: { lineStyle: { color: theme.line } },
      splitArea: { show: true, areaStyle: { color: ["transparent"] } },
    },
    yAxis: {
      type: "category",
      data: ["Humano Fake", "Humano Real"],
      axisLabel: { color: theme.inkSoft, fontSize: 11 },
      axisLine: { lineStyle: { color: theme.line } },
    },
    visualMap: {
      min: 0,
      max: matrixMax,
      show: false,
      inRange: {
        color: theme.dark ? ["#232936", "#6d3441", "#e06678"] : ["#f4efe4", "#d9a29f", "#8b1a28"],
      },
    },
    series: [
      {
        type: "heatmap",
        data: dataPoints,
        label: {
          show: true,
          fontSize: 20,
          color: theme.ink,
          formatter: (params) => params.value[2],
        },
        itemStyle: { borderColor: theme.surface, borderWidth: 3, borderRadius: 6 },
      },
    ],
  });

  const calibration = data.calibration || [];
  const calibrationHost = body.querySelectorAll(".bi-span-6 [data-chart]")[1];
  if (calibration.length < 2) {
    emptyChart(calibrationHost, "La calibración aparecerá cuando existan decisiones humanas.");
    return;
  }
  await mountPlotly(
    calibrationHost,
    [
      {
        x: calibration.map((row) => row.mean_score),
        y: calibration.map((row) => row.fake_rate),
        type: "scatter",
        mode: "lines+markers",
        name: "Observado",
        line: { color: theme.accent, width: 2.4 },
        marker: { size: 8, color: theme.accent },
        text: calibration.map((row) => `${row.total} casos`),
      },
      {
        x: [0, 1],
        y: [0, 1],
        type: "scatter",
        mode: "lines",
        name: "Ideal",
        line: { color: theme.muted, dash: "dash", width: 1.3 },
        hoverinfo: "skip",
      },
    ],
    {
      margin: { l: 8, r: 14, t: 26, b: 8 },
      paper_bgcolor: "rgba(0,0,0,0)",
      plot_bgcolor: "rgba(0,0,0,0)",
      font: { color: theme.inkSoft, size: 10 },
      hoverlabel: {
        bgcolor: theme.surface,
        bordercolor: theme.line,
        font: { color: theme.ink, size: 11 },
      },
      xaxis: {
        title: "Score medio",
        range: [0, 1],
        gridcolor: theme.line,
        color: theme.muted,
        automargin: true,
      },
      yaxis: {
        title: "Tasa Fake",
        range: [0, 1],
        gridcolor: theme.line,
        color: theme.muted,
        automargin: true,
      },
      legend: { orientation: "h", y: 1.16, font: { color: theme.inkSoft } },
    },
    { displayModeBar: false },
  );
}

function caseTable(items) {
  if (!items?.length) {
    return `<p class="muted" style="font-size:12px">Sin registros para este filtro.</p>`;
  }
  return `
    <table class="table">
      <thead><tr><th>Caso</th><th>Riesgo</th><th>Score</th><th>Estado</th></tr></thead>
      <tbody>
        ${items
          .map(
            (item) => `
              <tr data-goto-case="${esc(item.id)}" tabindex="0">
                <td><div class="table__case"><strong>${esc(item.id)}</strong>
                  <small>${esc(item.image_filename || "")}</small></div></td>
                <td>${esc(item.risk_label || item.risk_level_label || item.risk_level)}</td>
                <td>${Number(item.score || 0).toFixed(2)}</td>
                <td>${esc(item.status_label || item.status)}</td>
              </tr>
            `,
          )
          .join("")}
      </tbody>
    </table>
  `;
}

/* --------------------------------------------------------------- tendencias */
const PERIODS = [
  { value: "day", label: "Diaria" },
  { value: "week", label: "Semanal" },
  { value: "month", label: "Mensual" },
  { value: "quarter", label: "Trimestral" },
];

export async function renderTrends(host, ctx) {
  let period = sessionStorage.getItem("antifraude:trend-period") || "day";
  await mountBi(host, ctx, {
    active: "trends",
    title: "Tendencias y pronóstico",
    subtitle:
      "Variación del volumen, picos anómalos y una proyección simple. El pronóstico es una referencia de capacidad, no una predicción de fraude.",
    async load(body, filters) {
      const data = await api.analytics.trends({ ...filtersToQuery(filters), period });
      body.innerHTML = trendsHtml(data, period);
      await paintTrends(body, data, period);
      body.querySelector("[data-trend-period]")?.addEventListener("change", async (event) => {
        period = event.target.value;
        sessionStorage.setItem("antifraude:trend-period", period);
        const next = await api.analytics.trends({ ...filtersToQuery(filters), period });
        body.innerHTML = trendsHtml(next, period);
        await paintTrends(body, next, period);
        wireChartCards(body);
      });
    },
  });
}

function trendsHtml(data, period) {
  const comparison = data.comparison;
  return `
    <div class="bi-toolbar">
      <div class="bi-filters__actions">
        <label class="bi-filter" style="min-width:160px">
          <span>Granularidad</span>
          <select data-trend-period>
            ${PERIODS.map(
              (item) =>
                `<option value="${item.value}" ${
                  item.value === period ? "selected" : ""
                }>${item.label}</option>`,
            ).join("")}
          </select>
        </label>
      </div>
      <span class="muted" style="font-size:11.5px">
        ${fmtNumber(data.series?.[period]?.length || 0)} ${periodLabel(period)} en la ventana
      </span>
    </div>

    <section class="grid grid--kpis" aria-label="Indicadores de tendencia">
      ${kpiCard({
        label: "Casos actuales",
        value: fmtNumber(comparison.current?.total ?? 0),
        hint: `antes ${fmtNumber(comparison.previous?.total ?? 0)}`,
        tone: "accent",
      })}
      ${deltaCard("Fake", "fake", comparison, "warn")}
      ${deltaCard("Críticos", "critical", comparison, "critical")}
      ${deltaCard("Baja confianza", "low_confidence", comparison, "warn")}
      ${deltaCard("Abiertos", "open_cases", comparison, "info")}
      ${kpiCard({
        label: "Anomalías",
        value: fmtNumber(data.anomalies?.length || 0),
        hint: "días fuera de dos desviaciones",
        tone: "critical",
      })}
      ${kpiCard({
        label: "Pronóstico 7 días",
        value: fmtNumber(
          Math.round((data.forecast || []).reduce((sum, row) => sum + Number(row.total || 0), 0)),
        ),
        hint: "casos estimados por tendencia lineal",
        tone: "info",
      })}
      ${kpiCard({
        label: "Serie diaria",
        value: fmtNumber(data.series?.day?.length || 0),
        hint: "puntos observados",
        tone: "ok",
      })}
    </section>

    <section class="bi-grid" style="margin-top:16px">
      ${chartCard({
        title: "Tendencia y pronóstico",
        subtitle: "Serie diaria observada y proyección a siete días.",
        className: "bi-span-8",
      })}
      ${chartCard({
        title: "Variación relativa",
        subtitle: "Cambio porcentual frente al periodo anterior.",
        className: "bi-span-4",
      })}
      ${chartCard({
        title: `Serie ${periodLabel(period).toLowerCase()}`,
        subtitle: "Volumen agregado en la granularidad seleccionada.",
        className: "bi-span-7",
      })}
      <article class="card bi-span-5">
        <div class="card__head"><div><h2>Lectura de tendencia</h2>
          <p class="muted">Señales automáticas para revisar con criterio.</p></div></div>
        <div class="card__body">
          ${(data.insights || [])
            .map(
              (text) => `
                <div class="bi-insight">
                  <span class="bi-insight__glyph" aria-hidden="true">→</span>
                  <div>${esc(text)}</div>
                </div>
              `,
            )
            .join("")}
        </div>
      </article>
    </section>

    <section class="card" style="margin-top:16px">
      <div class="card__head"><div><h2>Picos detectados</h2>
        <p class="muted">Días con desviación estándar absoluta ≥ 2.</p></div></div>
      <div class="card__body">
        ${
          data.anomalies?.length
            ? `<div class="bi-chip-row">${data.anomalies
                .map(
                  (item) => `
                    <span class="bi-chip">
                      ${esc(item.bucket)} · ${fmtNumber(item.total)} casos
                      ${item.direction === "up" ? "▲" : "▼"} z=${item.z_score}
                    </span>
                  `,
                )
                .join("")}</div>`
            : '<p class="muted" style="font-size:12px">Sin picos significativos en la ventana.</p>'
        }
      </div>
    </section>
  `;
}

function deltaCard(label, key, comparison, tone) {
  const item = comparison?.deltas?.[key] || { current: 0, previous: 0, change_rate: 0 };
  const change = Number(item.change_rate || 0) * 100;
  const arrow = change > 0 ? "▲" : change < 0 ? "▼" : "●";
  return kpiCard({
    label,
    value: fmtNumber(item.current),
    hint: `<span style="color:${
      change > 0 ? "var(--warn)" : change < 0 ? "var(--ok)" : "var(--muted)"
    }">${arrow} ${Math.abs(change).toFixed(1)}%</span> · antes ${fmtNumber(item.previous)}`,
    tone,
  });
}

async function paintTrends(body, data, period) {
  const theme = palette();
  const daily = data.series?.day || [];
  const forecast = data.forecast || [];
  const labels = [
    ...daily.map((row) => shortDate(row.bucket || row.day)),
    ...forecast.map((row) => shortDate(row.bucket)),
  ];
  const observed = [
    ...daily.map((row) => row.total),
    ...forecast.map(() => null),
  ];
  const projected = [
    ...daily.map((row, index) => (index === daily.length - 1 ? row.total : null)),
    ...forecast.map((row) => row.total),
  ];

  const trendHost = body.querySelector(".bi-span-8 [data-chart]");
  const hasTrend =
    daily.some((row) => Number(row.total || 0) > 0) ||
    forecast.some((row) => Number(row.total || 0) > 0);
  if (!hasTrend) {
    emptyChart(trendHost, "La tendencia aparecerá cuando existan casos en la ventana.");
    emptyChart(
      body.querySelector(".bi-span-4 [data-chart]"),
      "Sin periodo anterior comparable.",
    );
    emptyChart(body.querySelector(".bi-span-7 [data-chart]"), "Sin volumen agregado.");
    return;
  }
  await mountEChart(trendHost, {
    ...baseChartOption(),
    xAxis: {
      type: "category",
      data: labels,
      axisLine: { lineStyle: { color: theme.line } },
      axisTick: { show: false },
      axisLabel: { color: theme.muted, fontSize: 9, hideOverlap: true },
    },
    yAxis: {
      type: "value",
      splitLine: { lineStyle: { color: theme.line, type: "dashed" } },
      axisLabel: { color: theme.muted, fontSize: 10 },
    },
    series: [
      {
        name: "Observado",
        type: "line",
        smooth: true,
        data: observed,
        lineStyle: { color: theme.accent, width: 2.3 },
        itemStyle: { color: theme.accent },
        areaStyle: {
          color: {
            type: "linear",
            x: 0,
            y: 0,
            x2: 0,
            y2: 1,
            colorStops: [
              { offset: 0, color: `${theme.accent}44` },
              { offset: 1, color: `${theme.accent}02` },
            ],
          },
        },
      },
      {
        name: "Pronóstico",
        type: "line",
        smooth: true,
        data: projected,
        lineStyle: { color: theme.gold, width: 2, type: "dashed" },
        itemStyle: { color: theme.gold },
      },
    ],
  });

  const deltas = Object.entries(data.comparison?.deltas || {});
  await mountApex(body.querySelector(".bi-span-4 [data-chart]"), {
    chart: {
      type: "bar",
      height: 300,
      foreColor: theme.muted,
      background: "transparent",
      toolbar: { show: false },
    },
    series: [
      {
        name: "Variación",
        data: deltas.map(([, item]) => Number((item.change_rate || 0) * 100).toFixed(1)),
      },
    ],
    colors: deltas.map(([, item]) =>
      (item.change_rate || 0) >= 0 ? theme.warn : theme.ok,
    ),
    plotOptions: {
      bar: {
        horizontal: true,
        borderRadius: 4,
        barHeight: "52%",
        colors: {
          ranges: [
            { from: -1000, to: 0, color: theme.ok },
            { from: 0, to: 1000, color: theme.warn },
          ],
        },
      },
    },
    xaxis: {
      categories: deltas.map(([key]) => deltaLabel(key)),
      labels: {
        style: { fontSize: "10px", colors: [theme.inkSoft] },
        hideOverlap: true,
        trim: true,
      },
    },
    yaxis: { labels: { style: { colors: [theme.muted] } } },
    grid: { borderColor: theme.line, strokeDashArray: 3 },
    dataLabels: {
      enabled: true,
      formatter: (value) => `${value}%`,
      style: { fontSize: "10px", colors: [theme.inkSoft] },
      offsetX: 4,
    },
    tooltip: { theme: theme.dark ? "dark" : "light" },
  });

  const series = data.series?.[period] || [];
  await mountEChart(body.querySelector(".bi-span-7 [data-chart]"), {
    ...baseChartOption(),
    xAxis: {
      type: "category",
      data: series.map((row) => bucketLabel(row.bucket, period)),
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
        data: series.map((row) => row.total),
        itemStyle: { color: theme.accent, borderRadius: [4, 4, 0, 0] },
        barMaxWidth: 26,
      },
      {
        name: "Fake",
        type: "line",
        smooth: true,
        data: series.map((row) => row.fake),
        lineStyle: { color: theme.gold, width: 2 },
        itemStyle: { color: theme.gold },
      },
    ],
  });
}

function deltaLabel(key) {
  return (
    {
      total: "Casos",
      fake: "Fake",
      critical: "Críticos",
      low_confidence: "Baja confianza",
      open_cases: "Abiertos",
      definitive: "Definitivos",
    }[key] || key
  );
}

function periodLabel(period) {
  return (
    { day: "días", week: "semanas", month: "meses", quarter: "trimestres" }[period] || "días"
  );
}

function bucketLabel(value, period) {
  if (period === "day") return shortDate(value);
  return String(value || "").replace("-", " ");
}

/* --------------------------------------------------------------- auditoría */
export async function renderTimeline(host, ctx) {
  await mountBi(host, ctx, {
    active: "timeline",
    title: "Trazabilidad y auditoría",
    subtitle:
      "Actividad del historial inmutable: quién hizo qué, cuándo y sobre qué caso. La evidencia no se edita; sólo se agrega.",
    actions: '<a class="btn btn--ghost" href="#/audit">Ver historial completo</a>',
    async load(body, filters) {
      const data = await api.analytics.audit({ days: filters.days || 30 });
      body.innerHTML = timelineHtml(data);
      await paintTimeline(body, data);
    },
  });
}

function timelineHtml(data) {
  const peak = [...(data.by_day || [])].sort((a, b) => b.total - a.total)[0];
  return `
    <section class="grid grid--kpis" aria-label="Indicadores de auditoría">
      ${kpiCard({
        label: "Eventos auditables",
        value: fmtNumber(data.total),
        hint: "ventana seleccionada",
        tone: "accent",
      })}
      ${kpiCard({
        label: "Tipos de acción",
        value: fmtNumber(data.by_action?.length || 0),
        hint: "acciones distintas registradas",
        tone: "info",
      })}
      ${kpiCard({
        label: "Actores",
        value: fmtNumber(data.by_actor?.length || 0),
        hint: "usuarios con actividad",
        tone: "ok",
      })}
      ${kpiCard({
        label: "Día más activo",
        value: peak ? fmtNumber(peak.total) : "—",
        hint: peak ? `eventos el ${esc(peak.day)}` : "sin actividad",
        tone: "warn",
      })}
    </section>

    <section class="bi-grid" style="margin-top:16px">
      ${chartCard({
        title: "Acciones más frecuentes",
        subtitle: "Eventos por tipo de acción auditable.",
        className: "bi-span-6",
      })}
      ${chartCard({
        title: "Actividad por hora",
        subtitle: "Distribución horaria de los eventos.",
        className: "bi-span-6",
      })}
      <article class="card bi-span-12">
        <div class="card__head"><div><h2>Mapa de actividad</h2>
          <p class="muted">Día de la semana y hora: útil para dimensionar turnos y picos.</p></div></div>
        <div class="card__body bi-heatmap-scroll">${heatmapHtml(data.activity_heatmap)}</div>
      </article>
    </section>

    <section class="card" style="margin-top:16px">
      <div class="card__head"><div><h2>Últimos eventos</h2>
        <p class="muted">Línea de tiempo del historial inmutable.</p></div></div>
      <div class="card__body">
        <div class="bi-timeline">
          ${(data.recent || []).map(timelineItem).join("")}
        </div>
      </div>
    </section>
  `;
}

function timelineItem(event) {
  return `
    <div class="bi-timeline__item">
      <div class="bi-timeline__head">
        <strong>${esc(event.action_label || event.action)}</strong>
        <time>${esc(fmtRelative(event.created_at))}</time>
      </div>
      <p>${esc(event.description || "")}</p>
      <small>${esc(event.actor_name || event.actor || "sistema")}${
        event.case_id ? ` · ${esc(event.case_id)}` : ""
      }${event.ip_address ? ` · ${esc(event.ip_address)}` : ""}</small>
    </div>
  `;
}

function heatmapHtml(heatmap) {
  if (!heatmap?.values?.length) {
    return '<p class="muted">Sin actividad en el periodo.</p>';
  }
  const max = Math.max(1, heatmap.max);
  const cell = (value) => {
    const ratio = Math.min(1, value / max);
    return `background:color-mix(in srgb, var(--accent) ${Math.round(
      ratio * 88,
    )}%, var(--surface));`;
  };
  return `
    <div class="bi-heatmap">
      <span class="bi-heatmap__label"></span>
      ${heatmap.hours
        .map((hour) => `<span class="bi-heatmap__label">${String(hour).padStart(2, "0")}</span>`)
        .join("")}
      ${heatmap.values
        .map(
          (row, weekday) => `
            <span class="bi-heatmap__label">${esc(heatmap.weekdays[weekday])}</span>
            ${row
              .map(
                (value, hour) =>
                  `<span class="bi-heatmap__cell" style="${cell(value)}"
                    title="${esc(heatmap.weekdays[weekday])} ${String(hour).padStart(
                      2,
                      "0",
                    )}:00 · ${value} eventos"></span>`,
              )
              .join("")}
          `,
        )
        .join("")}
    </div>
  `;
}

async function paintTimeline(body, data) {
  const theme = palette();
  const actions = (data.by_action || []).slice(0, 10).reverse();
  const actionsHost = body.querySelector(".bi-span-6 [data-chart]");
  const hoursHost = body.querySelectorAll(".bi-span-6 [data-chart]")[1];
  if (!data.total) {
    emptyChart(actionsHost, "Sin eventos auditables en la ventana.");
    emptyChart(hoursHost, "Sin actividad horaria registrada.");
    return;
  }
  if (!actions.length) emptyChart(actionsHost, "Sin acciones registradas.");
  else await paintActionBars(actionsHost, actions, theme);
  await paintHourlyActivity(hoursHost, data.by_hour || [], theme);
}

async function paintActionBars(host, actions, theme) {
  await mountEChart(host, {
    ...baseChartOption(),
    grid: { left: 8, right: 16, top: 8, bottom: 8, containLabel: true },
    xAxis: {
      type: "value",
      splitLine: { lineStyle: { color: theme.line, type: "dashed" } },
      axisLabel: { color: theme.muted, fontSize: 10 },
    },
    yAxis: {
      type: "category",
      data: actions.map((row) => row.label || row.key),
      axisLabel: { color: theme.inkSoft, fontSize: 10, width: 120, overflow: "truncate" },
      axisTick: { show: false },
      axisLine: { lineStyle: { color: theme.line } },
    },
    series: [
      {
        type: "bar",
        data: actions.map((row) => row.total),
        itemStyle: { color: theme.accent, borderRadius: [0, 5, 5, 0] },
        barMaxWidth: 16,
        label: { show: true, position: "right", color: theme.muted, fontSize: 10 },
      },
    ],
  });
}

async function paintHourlyActivity(host, byHour, theme) {
  const hours = Array.from({ length: 24 }, (_, hour) => {
    const row = byHour.find((item) => Number(item.hour) === hour);
    return row ? row.total : 0;
  });
  await mountApex(host, {
    chart: {
      type: "area",
      height: 300,
      foreColor: theme.muted,
      background: "transparent",
      toolbar: { show: false },
    },
    series: [{ name: "Eventos", data: hours }],
    colors: [theme.info],
    stroke: { curve: "smooth", width: 2 },
    fill: {
      type: "gradient",
      gradient: { shadeIntensity: 0.4, opacityFrom: 0.42, opacityTo: 0.02 },
    },
    xaxis: {
      categories: Array.from({ length: 24 }, (_, hour) => `${String(hour).padStart(2, "0")}h`),
      labels: { style: { fontSize: "9px", colors: [theme.muted] }, hideOverlap: true },
      tickAmount: 8,
    },
    yaxis: { labels: { style: { colors: [theme.muted] } } },
    grid: { borderColor: theme.line, strokeDashArray: 3 },
    tooltip: { theme: theme.dark ? "dark" : "light" },
  });
}
