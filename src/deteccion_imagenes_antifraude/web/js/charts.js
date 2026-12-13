/**
 * Gráficos SVG sin dependencias externas.
 * Diseñados para el tablero ejecutivo: ejes discretos, lectura clara y
 * adaptación al ancho del contenedor.
 */

const NS = "http://www.w3.org/2000/svg";

function svgEl(tag, attrs = {}) {
  const node = document.createElementNS(NS, tag);
  Object.entries(attrs).forEach(([key, value]) => {
    if (value !== undefined && value !== null) node.setAttribute(key, String(value));
  });
  return node;
}

function clear(target) {
  target.replaceChildren();
}

function empty(target, message = "Sin datos en el periodo") {
  clear(target);
  const box = document.createElement("div");
  box.className = "chart-empty";
  box.textContent = message;
  target.append(box);
}

function niceMax(value) {
  if (!value || value <= 0) return 4;
  const magnitude = Math.pow(10, Math.floor(Math.log10(value)));
  const normalized = value / magnitude;
  const step = normalized <= 1 ? 1 : normalized <= 2 ? 2 : normalized <= 5 ? 5 : 10;
  return step * magnitude;
}

function fmt(value) {
  return new Intl.NumberFormat("es").format(value);
}

/* ------------------------------------------------------------------ línea */
export function lineChart(target, { labels = [], series = [], height = 230 } = {}) {
  if (!labels.length || !series.some((item) => item.values?.some((v) => v > 0))) {
    empty(target);
    return;
  }
  clear(target);

  const width = 720;
  const padding = { top: 16, right: 14, bottom: 28, left: 38 };
  const innerW = width - padding.left - padding.right;
  const innerH = height - padding.top - padding.bottom;
  const max = niceMax(Math.max(...series.flatMap((item) => item.values), 1));
  const svg = svgEl("svg", {
    viewBox: `0 0 ${width} ${height}`,
    role: "img",
    "aria-label": "Serie temporal de casos",
  });

  const defs = svgEl("defs");
  const gradient = svgEl("linearGradient", { id: "areaGradient", x1: "0", y1: "0", x2: "0", y2: "1" });
  gradient.append(
    svgEl("stop", { offset: "0%", "stop-color": "#8b1a28", "stop-opacity": "0.22" }),
    svgEl("stop", { offset: "100%", "stop-color": "#8b1a28", "stop-opacity": "0.01" }),
  );
  defs.append(gradient);
  svg.append(defs);

  const x = (index) => padding.left + (labels.length === 1 ? innerW / 2 : (index / (labels.length - 1)) * innerW);
  const y = (value) => padding.top + innerH - (value / max) * innerH;

  for (let tick = 0; tick <= 4; tick += 1) {
    const value = (max / 4) * tick;
    const yy = y(value);
    svg.append(
      svgEl("line", {
        x1: padding.left,
        x2: width - padding.right,
        y1: yy,
        y2: yy,
        stroke: "#e9e3d6",
        "stroke-width": 1,
      }),
    );
    const text = svgEl("text", {
      x: padding.left - 8,
      y: yy + 3.5,
      "text-anchor": "end",
      "font-size": 9,
      fill: "#8b8d8a",
    });
    text.textContent = fmt(Math.round(value));
    svg.append(text);
  }

  const step = Math.max(1, Math.ceil(labels.length / 8));
  labels.forEach((label, index) => {
    if (index % step !== 0 && index !== labels.length - 1) return;
    const text = svgEl("text", {
      x: x(index),
      y: height - 8,
      "text-anchor": "middle",
      "font-size": 9,
      fill: "#8b8d8a",
    });
    text.textContent = label;
    svg.append(text);
  });

  series.forEach((item, seriesIndex) => {
    const points = item.values.map((value, index) => `${x(index)},${y(value)}`).join(" ");
    if (item.fill !== false && seriesIndex === 0) {
      const area = `${padding.left},${padding.top + innerH} ${points} ${
        width - padding.right
      },${padding.top + innerH}`;
      svg.append(svgEl("polygon", { points: area, fill: "url(#areaGradient)" }));
    }
    svg.append(
      svgEl("polyline", {
        points,
        fill: "none",
        stroke: item.color || "#8b1a28",
        "stroke-width": 2.2,
        "stroke-linejoin": "round",
        "stroke-linecap": "round",
      }),
    );
    item.values.forEach((value, index) => {
      const dot = svgEl("circle", {
        cx: x(index),
        cy: y(value),
        r: 2.6,
        fill: "#fffdf9",
        stroke: item.color || "#8b1a28",
        "stroke-width": 1.6,
      });
      const title = svgEl("title");
      title.textContent = `${item.name || "Casos"} · ${labels[index]}: ${fmt(value)}`;
      dot.append(title);
      svg.append(dot);
    });
  });

  target.append(svg);
}

/* ----------------------------------------------------------------- dona */
export function donutChart(target, { segments = [], centerLabel = "", centerValue = "" } = {}) {
  const total = segments.reduce((acc, item) => acc + Number(item.value || 0), 0);
  if (!total) {
    empty(target);
    return;
  }
  clear(target);

  const size = 220;
  const radius = 78;
  const stroke = 22;
  const circumference = 2 * Math.PI * radius;
  const svg = svgEl("svg", {
    viewBox: `0 0 ${size} ${size}`,
    role: "img",
    "aria-label": "Distribución por nivel de riesgo",
  });
  const group = svgEl("g", { transform: `rotate(-90 ${size / 2} ${size / 2})` });
  let offset = 0;

  segments.forEach((segment) => {
    const value = Number(segment.value || 0);
    if (!value) return;
    const length = (value / total) * circumference;
    const arc = svgEl("circle", {
      cx: size / 2,
      cy: size / 2,
      r: radius,
      fill: "none",
      stroke: segment.color,
      "stroke-width": stroke,
      "stroke-dasharray": `${Math.max(length - 2, 0)} ${circumference - Math.max(length - 2, 0)}`,
      "stroke-dashoffset": -offset,
      "stroke-linecap": "butt",
    });
    const title = svgEl("title");
    title.textContent = `${segment.label}: ${fmt(value)}`;
    arc.append(title);
    group.append(arc);
    offset += length;
  });
  svg.append(group);

  const valueText = svgEl("text", {
    x: size / 2,
    y: size / 2 - 4,
    "text-anchor": "middle",
    "font-family": "Georgia, serif",
    "font-size": 30,
    fill: "#16181c",
  });
  valueText.textContent = centerValue || fmt(total);
  const labelText = svgEl("text", {
    x: size / 2,
    y: size / 2 + 16,
    "text-anchor": "middle",
    "font-size": 9.5,
    "letter-spacing": "1.2",
    fill: "#8b8d8a",
  });
  labelText.textContent = (centerLabel || "TOTAL").toUpperCase();
  svg.append(valueText, labelText);
  target.append(svg);
}

/* --------------------------------------------------------------- barras */
export function barChart(target, { labels = [], values = [], color = "#8b1a28", height = 210 } = {}) {
  const total = values.reduce((acc, value) => acc + Number(value || 0), 0);
  if (!total) {
    empty(target);
    return;
  }
  clear(target);

  const width = 620;
  const padding = { top: 12, right: 8, bottom: 26, left: 30 };
  const innerW = width - padding.left - padding.right;
  const innerH = height - padding.top - padding.bottom;
  const max = niceMax(Math.max(...values, 1));
  const slot = innerW / values.length;
  const barWidth = Math.max(8, slot * 0.58);
  const svg = svgEl("svg", {
    viewBox: `0 0 ${width} ${height}`,
    role: "img",
    "aria-label": "Distribución del score",
  });

  [0, 0.5, 1].forEach((ratio) => {
    const yy = padding.top + innerH - ratio * innerH;
    svg.append(
      svgEl("line", {
        x1: padding.left,
        x2: width - padding.right,
        y1: yy,
        y2: yy,
        stroke: "#e9e3d6",
      }),
    );
  });

  values.forEach((value, index) => {
    const barHeight = (Number(value) / max) * innerH;
    const xx = padding.left + slot * index + (slot - barWidth) / 2;
    const rect = svgEl("rect", {
      x: xx,
      y: padding.top + innerH - barHeight,
      width: barWidth,
      height: Math.max(barHeight, Number(value) ? 2 : 0),
      rx: 3,
      fill: color,
      opacity: 0.86,
    });
    const title = svgEl("title");
    title.textContent = `${labels[index]}: ${fmt(value)}`;
    rect.append(title);
    svg.append(rect);
    if (index % 2 === 0) {
      const text = svgEl("text", {
        x: padding.left + slot * index + slot / 2,
        y: height - 8,
        "text-anchor": "middle",
        "font-size": 8.5,
        fill: "#8b8d8a",
      });
      text.textContent = labels[index];
      svg.append(text);
    }
  });

  target.append(svg);
}

/* -------------------------------------------------------------- medidor */
export function gauge(target, { score = 0, threshold = 0.5, label = "probabilidad" } = {}) {
  clear(target);
  const size = 240;
  const cx = size / 2;
  const cy = size / 2;
  const radius = 92;
  const stroke = 16;
  const startAngle = -Math.PI / 2;
  const clamped = Math.max(0, Math.min(1, Number(score) || 0));
  const alert = clamped >= threshold;

  const pointAt = (ratio, r = radius) => {
    const angle = startAngle + Math.PI * 2 * ratio;
    return [cx + r * Math.cos(angle), cy + r * Math.sin(angle)];
  };

  const svg = svgEl("svg", {
    viewBox: `0 0 ${size} ${size}`,
    role: "img",
    class: "gauge",
    "aria-label": `Score ${(clamped * 100).toFixed(1)} por ciento`,
  });

  const arcPath = (from, to) => {
    const [x1, y1] = pointAt(from);
    const [x2, y2] = pointAt(to);
    const large = to - from > 0.5 ? 1 : 0;
    return `M ${x1} ${y1} A ${radius} ${radius} 0 ${large} 1 ${x2} ${y2}`;
  };

  // Riel completo: el medidor es un círculo y el relleno arranca arriba.
  svg.append(
    svgEl("circle", {
      cx,
      cy,
      r: radius,
      fill: "none",
      class: "gauge__track",
      "stroke-width": stroke,
    }),
  );

  if (clamped > 0.995) {
    svg.append(
      svgEl("circle", {
        cx,
        cy,
        r: radius,
        fill: "none",
        class: alert ? "gauge__value gauge__value--alert" : "gauge__value",
        "stroke-width": stroke,
      }),
    );
  } else if (clamped > 0.005) {
    svg.append(
      svgEl("path", {
        d: arcPath(0, clamped),
        fill: "none",
        class: alert ? "gauge__value gauge__value--alert" : "gauge__value",
        "stroke-width": stroke,
        "stroke-linecap": "round",
      }),
    );
  }

  // Marca del umbral sobre el riel.
  const [tx1, ty1] = pointAt(threshold, radius - stroke / 2 - 3);
  const [tx2, ty2] = pointAt(threshold, radius + stroke / 2 + 3);
  svg.append(
    svgEl("line", {
      x1: tx1,
      y1: ty1,
      x2: tx2,
      y2: ty2,
      class: "gauge__threshold",
      "stroke-width": 2,
    }),
  );

  const value = svgEl("text", {
    x: cx,
    y: cy - 4,
    "text-anchor": "middle",
    "font-family": "Georgia, serif",
    "font-size": 36,
    class: "gauge__value-text",
  });
  value.textContent = `${(clamped * 100).toFixed(1)}%`;

  const caption = svgEl("text", {
    x: cx,
    y: cy + 16,
    "text-anchor": "middle",
    "font-size": 9,
    "letter-spacing": "1.4",
    class: "gauge__caption",
  });
  caption.textContent = label.toUpperCase();

  const tau = svgEl("text", {
    x: cx,
    y: cy + 34,
    "text-anchor": "middle",
    "font-size": 10,
    class: "gauge__tau",
  });
  tau.textContent = `umbral ${Number(threshold).toFixed(2)}`;

  svg.append(value, caption, tau);
  target.append(svg);
}

export function legend(target, segments = []) {
  clear(target);
  segments.forEach((segment) => {
    const item = document.createElement("span");
    const swatch = document.createElement("i");
    swatch.style.background = segment.color;
    item.append(swatch, document.createTextNode(`${segment.label} (${fmt(segment.value)})`));
    target.append(item);
  });
}
