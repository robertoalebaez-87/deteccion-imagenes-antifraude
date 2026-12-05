const workbench = document.getElementById("workbench");
const dropzone = document.getElementById("dropzone");
const fileInput = document.getElementById("file-input");
const status = document.getElementById("status");
const photo = document.getElementById("photo");
const preview = document.getElementById("preview");
const fileMeta = document.getElementById("file-meta");
const instrument = document.getElementById("instrument");
const evidence = document.getElementById("evidence");
const recommendation = document.getElementById("recommendation");
const recValue = document.getElementById("rec-value");
const recNote = document.getElementById("rec-note");
const scale = document.getElementById("scale");
const scaleFill = document.getElementById("scale-fill");
const scaleThreshold = document.getElementById("scale-threshold");
const thresholdTag = document.getElementById("threshold-tag");
const scaleNeedle = document.getElementById("scale-needle");
const thresholdChip = document.getElementById("threshold-chip");
const scoreValue = document.getElementById("score-value");
const scoreDelta = document.getElementById("score-delta");
const labelValue = document.getElementById("label-value");
const confidenceValue = document.getElementById("confidence-value");
const flags = document.getElementById("flags");
const whySection = document.getElementById("why");
const whySummary = document.getElementById("why-summary");
const whyReasons = document.getElementById("why-reasons");
const toggleSaliency = document.getElementById("toggle-saliency");
const hashValue = document.getElementById("hash-value");
const copyHash = document.getElementById("copy-hash");
const modelValue = document.getElementById("model-value");
const sourceValue = document.getElementById("source-value");
const createdValue = document.getElementById("created-value");
const retentionValue = document.getElementById("retention-value");
const auditLine = document.getElementById("audit-line");
const tauInput = document.getElementById("tau-input");
const tauOutput = document.getElementById("tau-output");
const historySection = document.getElementById("history");
const historyList = document.getElementById("history-list");
const historyCount = document.getElementById("history-count");
const clearHistory = document.getElementById("clear-history");
const batchSection = document.getElementById("batch");
const batchList = document.getElementById("batch-list");
const batchCount = document.getElementById("batch-count");
const batchSummary = document.getElementById("batch-summary");
const serviceStatus = document.getElementById("service-status");
const serviceText = document.getElementById("service-text");

const MAX_BYTES = 10 * 1024 * 1024;
const MAX_BATCH = 20;
const HISTORY_LIMIT = 12;
const ALLOWED_TYPES = ["image/jpeg", "image/png", "image/webp"];
const ALLOWED_SUFFIXES = [".jpg", ".jpeg", ".png", ".webp"];
const RECOMMENDATIONS = {
  review_priority: {
    text: "Revisión prioritaria",
    kind: "priority",
    note: "Score ≥ τ · el caso sube a revisión.",
  },
  standard_flow: {
    text: "Flujo estándar",
    kind: "standard",
    note: "Score < τ · sigue el proceso habitual.",
  },
};

const historyItems = [];
let currentObjectUrl = null;
let currentSaliencySrc = null;
let preSaliencySrc = "";
let showingSaliency = false;
let currentHash = "";
let copyTimer = null;
let controller = null;
let elapsedTimer = null;
let elapsedStarted = 0;
let elapsedSubject = "Analizando la imagen";
let batchItems = [];

// ---------- Utilidades ----------

function setState(state) {
  workbench.dataset.state = state;
}

function setStatus(kind, message) {
  status.hidden = false;
  status.dataset.kind = kind;
  status.textContent = message;
}

function clearStatus() {
  status.hidden = true;
  status.textContent = "";
  delete status.dataset.kind;
}

function formatBytes(bytes) {
  if (bytes < 1024) return `${bytes} B`;
  if (bytes < 1024 * 1024) return `${(bytes / 1024).toFixed(1)} KB`;
  return `${(bytes / (1024 * 1024)).toFixed(1)} MB`;
}

function formatDate(iso) {
  const date = new Date(iso);
  if (Number.isNaN(date.getTime())) return iso;
  return date.toLocaleString("es-CO", { dateStyle: "medium", timeStyle: "short" });
}

function extensionFor(type) {
  if (type === "image/png") return "png";
  if (type === "image/webp") return "webp";
  return "jpg";
}

function normalizeFile(file) {
  const name = file.name || "";
  const hasSuffix = ALLOWED_SUFFIXES.some((suffix) => name.toLowerCase().endsWith(suffix));
  if (hasSuffix || !ALLOWED_TYPES.includes(file.type)) return file;
  return new File([file], `imagen.${extensionFor(file.type)}`, { type: file.type });
}

function validate(file) {
  if (!ALLOWED_TYPES.includes(file.type)) {
    return "Formato no soportado: usa JPEG, PNG o WebP.";
  }
  if (file.size > MAX_BYTES) {
    return `La imagen pesa ${formatBytes(file.size)}: el límite es 10 MB.`;
  }
  return "";
}

function showPreview(file) {
  if (currentObjectUrl) URL.revokeObjectURL(currentObjectUrl);
  currentObjectUrl = URL.createObjectURL(file);
  currentSaliencySrc = null;
  showingSaliency = false;
  toggleSaliency.hidden = true;
  toggleSaliency.textContent = "Mapa de calor";
  preview.src = currentObjectUrl;
  preview.alt = `Vista previa de ${file.name}`;
  fileMeta.textContent = `${file.name} · ${formatBytes(file.size)}`;
  photo.hidden = false;
}

// ---------- Estado del servicio ----------

async function checkService() {
  try {
    const response = await fetch("/health", { cache: "no-store" });
    if (!response.ok) throw new Error(String(response.status));
    serviceStatus.dataset.state = "online";
    serviceText.textContent = "Servicio en línea";
  } catch {
    serviceStatus.dataset.state = "offline";
    serviceText.textContent = "Servicio no disponible";
  }
}

// ---------- Carga y espera ----------

function startElapsed(subject) {
  stopElapsed();
  elapsedSubject = subject || "Analizando la imagen";
  elapsedStarted = Date.now();
  setStatus("loading", `${elapsedSubject}… 0 s`);
  elapsedTimer = setInterval(() => {
    const seconds = Math.round((Date.now() - elapsedStarted) / 1000);
    setStatus("loading", `${elapsedSubject}… ${seconds} s`);
  }, 1000);
}

function stopElapsed() {
  if (elapsedTimer) {
    clearInterval(elapsedTimer);
    elapsedTimer = null;
  }
}

async function submitFile(rawFile) {
  const file = normalizeFile(rawFile);
  const problem = validate(file);
  if (problem) {
    setState("error");
    setStatus("error", problem);
    return;
  }

  if (controller) controller.abort();
  controller = new AbortController();
  const signal = controller.signal;

  showPreview(file);
  setState("loading");
  startElapsed();
  recommendation.dataset.rec = "none";
  recValue.textContent = "Analizando";
  recNote.textContent = "";
  scoreValue.textContent = "—";
  scoreDelta.textContent = "";
  instrument.hidden = false;
  evidence.hidden = true;

  const body = new FormData();
  body.append("image", file);
  body.append("tau", tauInput.value);

  try {
    const response = await fetch("/predict", { method: "POST", body, signal });
    const data = await response.json().catch(() => null);
    if (!response.ok) {
      const detail = data && data.detail;
      const message =
        (detail && typeof detail === "object" && detail.error) ||
        (typeof detail === "string" ? detail : `El servicio respondió ${response.status}.`);
      throw new Error(message);
    }
    renderResult(data);
    addToHistory(file, data);
  } catch (error) {
    if (error.name === "AbortError") return;
    setState("error");
    setStatus("error", `${error.message} Puedes volver a intentarlo con otra imagen.`);
    recValue.textContent = "Sin lectura";
    recNote.textContent = "";
    recommendation.dataset.rec = "none";
  } finally {
    if (controller && controller.signal === signal) {
      controller = null;
      stopElapsed();
    }
  }
}

// ---------- Lotes ----------

function handleFiles(fileList) {
  const files = Array.from(fileList || []);
  if (files.length === 0) return;
  if (files.length === 1) {
    submitFile(files[0]);
    return;
  }
  submitBatch(files);
}

async function submitBatch(rawFiles) {
  const files = rawFiles.slice(0, MAX_BATCH).map(normalizeFile);
  if (controller) controller.abort();
  controller = new AbortController();
  const signal = controller.signal;

  batchItems = files.map((file) => ({
    file,
    name: file.name,
    status: "pending",
    data: null,
    error: null,
    thumb: URL.createObjectURL(file),
  }));
  batchSection.hidden = false;
  photo.hidden = true;
  instrument.hidden = true;
  evidence.hidden = true;
  setState("loading");
  startElapsed("Analizando lote");

  const valid = [];
  for (const item of batchItems) {
    const problem = validate(item.file);
    if (problem) {
      item.status = "error";
      item.error = problem;
    } else {
      valid.push(item);
    }
  }
  renderBatch();

  if (valid.length === 0) {
    stopElapsed();
    setState("error");
    setStatus("error", "Ninguna imagen del lote es válida.");
    return;
  }

  const body = new FormData();
  for (const item of valid) body.append("images", item.file);
  body.append("tau", tauInput.value);

  try {
    const response = await fetch("/predict/batch", { method: "POST", body, signal });
    const data = await response.json().catch(() => null);
    if (!response.ok) {
      const detail = data && data.detail;
      const message =
        (detail && typeof detail === "object" && detail.error) ||
        (typeof detail === "string" ? detail : `El servicio respondió ${response.status}.`);
      throw new Error(message);
    }
    applyBatchResponse(data, valid);
    const first = batchItems.find((item) => item.status === "ok");
    if (first) {
      showPreview(first.file);
      instrument.hidden = false;
      renderResult(first.data);
      clearStatus();
    } else {
      setState("error");
      setStatus("error", "El lote terminó sin resultados válidos.");
    }
  } catch (error) {
    if (error.name === "AbortError") return;
    for (const item of valid) {
      if (item.status === "pending") {
        item.status = "error";
        item.error = error.message;
      }
    }
    setState("error");
    setStatus("error", `${error.message} Puedes volver a intentarlo.`);
  } finally {
    if (controller && controller.signal === signal) {
      controller = null;
      stopElapsed();
    }
    renderBatch();
  }
}

function applyBatchResponse(data, valid) {
  const queues = new Map();
  for (const item of valid) {
    const list = queues.get(item.name) || [];
    list.push(item);
    queues.set(item.name, list);
  }
  const take = (filename) => {
    const list = queues.get(filename);
    if (list && list.length) return list.shift();
    return valid.find((item) => item.status === "pending") || null;
  };
  for (const record of data.results || []) {
    const item = take(record.filename);
    if (!item) continue;
    item.status = "ok";
    item.data = record;
    addToHistory(item.file, record);
  }
  for (const failure of data.errors || []) {
    const item = take(failure.filename);
    if (!item) continue;
    item.status = "error";
    item.error = failure.error;
  }
}

function renderBatch() {
  batchList.innerHTML = "";
  const ok = batchItems.filter((item) => item.status === "ok");
  const failed = batchItems.filter((item) => item.status === "error");
  const priority = ok.filter((item) => item.data.recommendation === "review_priority").length;
  const mean = ok.length
    ? ok.reduce((sum, item) => sum + Number(item.data.score), 0) / ok.length
    : null;

  const parts = [`${batchItems.length} ${batchItems.length === 1 ? "imagen" : "imágenes"}`];
  if (ok.length && mean !== null) parts.push(`media ${mean.toFixed(2)}`);
  if (priority) parts.push(`${priority} prioridad`);
  if (failed.length) parts.push(`${failed.length} con error`);
  batchSummary.textContent = parts.join(" · ");
  batchCount.textContent = String(batchItems.length);

  for (const item of batchItems) {
    const li = document.createElement("li");
    const button = document.createElement("button");
    button.type = "button";
    button.className = "batch-item";
    button.dataset.status = item.status;

    let thumb;
    if (item.thumb) {
      thumb = document.createElement("img");
      thumb.className = "batch-thumb";
      thumb.src = item.thumb;
      thumb.alt = "";
    } else {
      thumb = document.createElement("span");
      thumb.className = "batch-thumb-empty";
      thumb.textContent = "IMG";
    }

    const name = document.createElement("span");
    name.className = "batch-name";
    name.textContent = item.name;
    const sub = document.createElement("small");
    if (item.status === "error") {
      sub.dataset.kind = "error";
      sub.textContent = item.error;
    } else if (item.status === "pending") {
      sub.textContent = "en cola";
    } else {
      const record = item.data.audit_line != null ? ` · registro #${item.data.audit_line}` : "";
      sub.textContent = `${String(item.data.image_hash).slice(0, 10)}…${record}`;
    }
    name.append(sub);

    const score = document.createElement("span");
    score.className = "batch-score";
    score.textContent =
      item.status === "ok" ? Number(item.data.score).toFixed(2) : item.status === "error" ? "—" : "…";

    const chip = document.createElement("span");
    chip.className = "batch-chip";
    if (item.status === "ok") {
      chip.dataset.rec = recommendationKind(item.data);
      chip.textContent = recommendationText(item.data);
    } else if (item.status === "error") {
      chip.dataset.rec = "error";
      chip.textContent = "Error";
    } else {
      chip.textContent = "En cola";
    }

    button.append(thumb, name, score, chip);
    if (item.status === "ok") {
      button.addEventListener("click", () => {
        if (item.file) {
          showPreview(item.file);
        } else if (item.thumb) {
          preview.src = item.thumb;
          preview.alt = "Imagen de ejemplo";
          photo.hidden = false;
        }
        renderResult(item.data);
        instrument.scrollIntoView({ block: "start" });
      });
    }
    li.append(button);
    batchList.append(li);
  }
  batchSection.hidden = batchItems.length === 0;
}

// ---------- Render del resultado ----------

function renderResult(data) {
  const score = Number(data.score);
  const threshold = Number(data.threshold);
  const scorePct = Math.max(0, Math.min(100, score * 100));
  const thresholdPct = Math.max(0, Math.min(100, threshold * 100));
  const confidence = Math.max(score, 1 - score) * 100;
  const label = data.label === "fake" ? "Fake" : "Real";
  const delta = score - threshold;
  const rec = RECOMMENDATIONS[data.recommendation] ?? {
    text: String(data.recommendation),
    kind: "none",
    note: "",
  };

  setState("result");
  clearStatus();

  recommendation.dataset.rec = rec.kind;
  recValue.textContent = rec.text;
  recNote.textContent = rec.note;

  scale.dataset.label = data.label;
  scaleFill.style.width = `${scorePct}%`;
  scaleThreshold.style.left = `${thresholdPct}%`;
  scaleNeedle.style.left = `${scorePct}%`;
  thresholdChip.textContent = threshold.toFixed(2);
  thresholdTag.textContent = `τ ${threshold.toFixed(2)}`;
  const tagShift = thresholdPct < 6 ? 0 : thresholdPct > 94 ? -100 : -50;
  thresholdTag.style.transform = `translateX(${tagShift}%)`;
  scale.setAttribute(
    "aria-label",
    `Score de fake ${scorePct.toFixed(1)} por ciento, umbral ${threshold.toFixed(2)}, etiqueta ${label}`,
  );

  scoreValue.textContent = score.toFixed(2);
  scoreDelta.textContent = `${delta >= 0 ? "+" : "−"}${Math.abs(delta).toFixed(2)} vs τ`;
  labelValue.textContent = label;
  confidenceValue.textContent = `${confidence.toFixed(1)}%`;

  flags.innerHTML = "";
  const notes = [];
  if (data.low_confidence) {
    notes.push({
      kind: "low",
      text: "El modelo dudó: su probabilidad máxima quedó bajo el piso de confianza (0.60). Conviene revisión humana.",
    });
  }
  if (data.source === "external") {
    notes.push({
      kind: "external",
      text: "La imagen salió del perímetro: se procesó en un Space externo (MaaS).",
    });
  }
  for (const note of notes) {
    const item = document.createElement("li");
    item.dataset.kind = note.kind;
    item.textContent = note.text;
    flags.append(item);
  }
  flags.hidden = notes.length === 0;

  whyReasons.innerHTML = "";
  const explanation = data.explanation;
  if (explanation && Array.isArray(explanation.reasons)) {
    whySummary.textContent = explanation.summary || "";
    for (const reason of explanation.reasons) {
      const item = document.createElement("li");
      item.textContent = reason;
      whyReasons.append(item);
    }
    whySection.hidden = false;
  } else {
    whySection.hidden = true;
  }

  currentSaliencySrc = data.saliency_png || null;
  showingSaliency = false;
  toggleSaliency.textContent = "Mapa de calor";
  toggleSaliency.hidden = !currentSaliencySrc;

  currentHash = data.image_hash;
  hashValue.textContent = `${data.image_hash.slice(0, 12)}…${data.image_hash.slice(-8)}`;
  hashValue.title = data.image_hash;
  modelValue.textContent = data.model_version;
  sourceValue.textContent = data.source === "external" ? "Externo (MaaS)" : "Local";
  createdValue.textContent = formatDate(data.created_at);
  retentionValue.textContent = `${data.retention_days} días`;
  auditLine.textContent = data.audit_line != null ? `#${data.audit_line} · audit.jsonl` : "—";

  evidence.hidden = false;
}

// ---------- Copiar hash ----------

async function copyCurrentHash() {
  if (!currentHash) return;
  try {
    await navigator.clipboard.writeText(currentHash);
    copyHash.textContent = "Copiado";
  } catch {
    copyHash.textContent = "No se pudo copiar";
  }
  clearTimeout(copyTimer);
  copyTimer = setTimeout(() => {
    copyHash.textContent = "Copiar";
  }, 1600);
}

// ---------- Historial ----------

function recommendationKind(data) {
  if (data.recommendation === "review_priority") return "priority";
  if (data.recommendation === "standard_flow") return "standard";
  return "none";
}

function recommendationText(data) {
  const known = RECOMMENDATIONS[data.recommendation];
  return known ? known.text : String(data.recommendation);
}

function addToHistory(file, data, name, demoSrc) {
  historyItems.unshift({
    file,
    data,
    demoSrc,
    name: name || (file ? file.name : "sin nombre"),
    at: new Date(data.created_at || Date.now()),
  });
  if (historyItems.length > HISTORY_LIMIT) historyItems.pop();
  renderHistory();
}

function renderHistory() {
  historyList.innerHTML = "";
  for (const item of historyItems) {
    const li = document.createElement("li");
    const button = document.createElement("button");
    button.type = "button";
    button.className = "history-item";

    const time = document.createElement("span");
    time.className = "history-time";
    time.textContent = item.at.toLocaleTimeString("es-CO", {
      hour: "2-digit",
      minute: "2-digit",
    });

    const name = document.createElement("span");
    name.className = "history-name";
    name.textContent = item.name;
    const hash = document.createElement("small");
    hash.textContent = `${String(item.data.image_hash).slice(0, 10)}…`;
    name.append(hash);

    const score = document.createElement("span");
    score.className = "history-score";
    score.textContent = Number(item.data.score).toFixed(2);

    const chip = document.createElement("span");
    chip.className = "history-chip";
    chip.dataset.rec = recommendationKind(item.data);
    chip.textContent = recommendationText(item.data);

    button.append(time, name, score, chip);
    button.addEventListener("click", () => {
      if (item.file) {
        showPreview(item.file);
      } else if (item.demoSrc) {
        preview.src = item.demoSrc;
        preview.alt = "Imagen de ejemplo";
        photo.hidden = false;
      }
      renderResult(item.data);
      instrument.scrollIntoView({ block: "start" });
    });
    li.append(button);
    historyList.append(li);
  }
  historyCount.textContent = String(historyItems.length);
  historySection.hidden = historyItems.length === 0;
}

clearHistory.addEventListener("click", () => {
  historyItems.length = 0;
  renderHistory();
});

// ---------- τ ----------

tauInput.addEventListener("input", () => {
  tauOutput.textContent = Number(tauInput.value).toFixed(2);
});

// ---------- Entrada de archivos ----------

fileInput.addEventListener("change", () => {
  handleFiles(fileInput.files);
  fileInput.value = "";
});

dropzone.addEventListener("dragover", (event) => {
  event.preventDefault();
  dropzone.classList.add("is-over");
});

dropzone.addEventListener("dragleave", () => {
  dropzone.classList.remove("is-over");
});

dropzone.addEventListener("drop", (event) => {
  event.preventDefault();
  dropzone.classList.remove("is-over");
  handleFiles(event.dataTransfer && event.dataTransfer.files);
});

for (const type of ["dragover", "drop"]) {
  document.addEventListener(type, (event) => event.preventDefault());
}

document.addEventListener("paste", (event) => {
  const items = (event.clipboardData && event.clipboardData.items) || [];
  const files = [];
  for (const item of items) {
    if (item.type && item.type.startsWith("image/")) {
      const file = item.getAsFile();
      if (file) files.push(file);
    }
  }
  if (files.length) {
    event.preventDefault();
    handleFiles(files);
  }
});

copyHash.addEventListener("click", copyCurrentHash);

toggleSaliency.addEventListener("click", () => {
  if (!currentSaliencySrc) return;
  if (!showingSaliency) {
    preSaliencySrc = preview.src;
    preview.src = currentSaliencySrc;
    preview.alt = "Mapa de calor: zonas que más pesaron en la predicción";
    toggleSaliency.textContent = "Imagen original";
  } else {
    preview.src = preSaliencySrc;
    preview.alt = "Imagen en análisis";
    toggleSaliency.textContent = "Mapa de calor";
  }
  showingSaliency = !showingSaliency;
});

// ---------- Modo demostración (?demo=1 | ?demo=2) ----------
// Permite revisar el diseño sin cargar el modelo. Nunca llama a /predict.

const DEMO_CASES = {
  1: {
    image_hash: "9f3a7c1e5b2d8f4a6c0e1b3d5f7a9c2e4b6d8f0a1c3e5b7d9f1a3c5e7b9d1f3a",
    label: "fake",
    score: 0.87,
    model_version: "king1oo1/deepfake-model@a1b2c3d",
    threshold: 0.5,
    source: "local",
    low_confidence: false,
    recommendation: "review_priority",
    created_at: "2026-12-05T18:30:00Z",
    retention_days: 365,
    audit_line: 12,
    explanation: {
      summary: "El modelo favorece la clase fake: score 0.87 ≥ τ 0.50.",
      reasons: [
        "Probabilidad estimada de imagen sintética: 87.0%, por encima del umbral τ=0.50 (+37.0 puntos).",
        "La probabilidad máxima supera el piso de confianza (0.60).",
        "El score es una probabilidad global de la imagen completa: el modelo no señala artefactos concretos. El mapa de calor resalta las zonas que más pesaron en su clase dominante.",
      ],
    },
    saliency_png: demoSaliency(),
  },
  2: {
    image_hash: "4c1d0b8e2f6a9d3c5e7b1f4a8c0d2e6b9f3a5c7e1d4b8f0a2c6e9d3b5f7a1c4e",
    label: "real",
    score: 0.38,
    model_version: "shoaibliaq/deepfake-detector-api-v2",
    threshold: 0.5,
    source: "external",
    low_confidence: true,
    recommendation: "standard_flow",
    created_at: "2026-12-05T18:42:00Z",
    retention_days: 365,
    audit_line: 13,
    explanation: {
      summary: "El modelo favorece la clase real: score 0.38 < τ 0.50.",
      reasons: [
        "Probabilidad estimada de imagen sintética: 38.0%, por debajo del umbral τ=0.50 (-12.0 puntos).",
        "El modelo no es concluyente: su probabilidad máxima quedó por debajo del piso de confianza (0.60). Conviene revisión humana.",
        "La inferencia se hizo en un Space externo (MaaS), no en el modelo local.",
        "El score es una probabilidad global de la imagen completa: el modelo no señala artefactos concretos. El mapa de calor resalta las zonas que más pesaron en su clase dominante.",
      ],
    },
    saliency_png: demoSaliency(),
  },
};

function demoPortrait() {
  const grid = Array.from(
    { length: 17 },
    (_, i) => `<line x1="${i * 60}" y1="0" x2="${i * 60}" y2="720"/>`,
  ).join("");
  const svg = `<svg xmlns="http://www.w3.org/2000/svg" width="960" height="720" viewBox="0 0 960 720">
    <rect width="960" height="720" fill="#d6d2c8"/>
    <g stroke="#bcb6a8" stroke-width="1">${grid}</g>
    <circle cx="640" cy="250" r="210" fill="#c2b49c" opacity=".8"/>
    <rect x="120" y="330" width="330" height="240" fill="#8d867a" opacity=".55"/>
    <rect x="300" y="120" width="190" height="190" fill="#a89f8e" opacity=".7"/>
    <path d="M0 620 L960 520 L960 720 L0 720 Z" fill="#a39a88" opacity=".6"/>
  </svg>`;
  return `data:image/svg+xml;charset=utf-8,${encodeURIComponent(svg)}`;
}

function demoSaliency() {
  const grid = Array.from(
    { length: 17 },
    (_, i) => `<line x1="${i * 60}" y1="0" x2="${i * 60}" y2="720"/>`,
  ).join("");
  const svg = `<svg xmlns="http://www.w3.org/2000/svg" width="960" height="720" viewBox="0 0 960 720">
    <rect width="960" height="720" fill="#d6d2c8"/>
    <g stroke="#bcb6a8" stroke-width="1">${grid}</g>
    <circle cx="640" cy="250" r="210" fill="#c2b49c" opacity=".8"/>
    <rect x="120" y="330" width="330" height="240" fill="#8d867a" opacity=".55"/>
    <rect x="300" y="120" width="190" height="190" fill="#a89f8e" opacity=".7"/>
    <path d="M0 620 L960 520 L960 720 L0 720 Z" fill="#a39a88" opacity=".6"/>
    <defs>
      <radialGradient id="heat"><stop offset="0" stop-color="#9d1c25" stop-opacity=".7"/><stop offset="1" stop-color="#9d1c25" stop-opacity="0"/></radialGradient>
    </defs>
    <circle cx="640" cy="250" r="270" fill="url(#heat)"/>
    <circle cx="250" cy="450" r="190" fill="url(#heat)" opacity=".65"/>
  </svg>`;
  return `data:image/svg+xml;charset=utf-8,${encodeURIComponent(svg)}`;
}

function runDemo(key) {
  const data = DEMO_CASES[key];
  if (!data) return;
  const src = demoPortrait();
  preview.src = src;
  preview.alt = "Imagen de ejemplo para revisar el diseño";
  fileMeta.textContent = `caso-${key === "1" ? "042" : "057"}.jpg · 1.2 MB · ejemplo`;
  photo.hidden = false;
  instrument.hidden = false;
  renderResult(data);
  const name = `caso-${key === "1" ? "042" : "057"}.jpg · ejemplo`;
  if (!historyItems.some((item) => item.name === name)) {
    addToHistory(null, data, name, src);
  }
  setStatus("demo", "Modo demostración: cifras de ejemplo; no se analizó ninguna imagen.");
}

function runDemoBatch() {
  const src = demoPortrait();
  const cases = [
    { name: "caso-042.jpg · ejemplo", data: DEMO_CASES[1] },
    { name: "caso-057.jpg · ejemplo", data: DEMO_CASES[2] },
    { name: "captura.gif · ejemplo", error: "Formato no soportado: usa JPEG, PNG o WebP." },
  ];
  batchItems = cases.map((entry) => ({
    file: null,
    name: entry.name,
    status: entry.error ? "error" : "ok",
    data: entry.data || null,
    error: entry.error || null,
    thumb: entry.error ? null : src,
  }));
  renderBatch();
  const first = batchItems.find((item) => item.status === "ok");
  preview.src = src;
  preview.alt = "Imagen de ejemplo";
  fileMeta.textContent = first.name;
  photo.hidden = false;
  instrument.hidden = false;
  renderResult(first.data);
  for (const item of batchItems) {
    if (item.data) addToHistory(null, item.data, item.name, src);
  }
  setStatus("demo", "Modo demostración: lote de ejemplo; no se analizó ninguna imagen.");
}

checkService();
const demoParam = new URLSearchParams(window.location.search).get("demo");
if (demoParam === "lote") {
  runDemoBatch();
} else if (demoParam) {
  runDemo(demoParam);
}
