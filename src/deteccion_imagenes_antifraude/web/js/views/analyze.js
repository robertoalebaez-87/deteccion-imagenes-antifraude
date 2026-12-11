import { api, downloadBlob } from "../api.js";
import { gauge } from "../charts.js";
import {
  PERMISSIONS,
  badgeRisk,
  badgeStatus,
  esc,
  fmtBytes,
  fmtMs,
  hasPermission,
  heatmapViewer,
  pageHeader,
  setBusy,
  toast,
  wireHeatmapViewer,
} from "../components.js";

const DEFAULT_MAX_BYTES = 10 * 1024 * 1024;
const ALLOWED = ["image/jpeg", "image/png", "image/webp"];
let tau = "";
let lastResult = null;

export async function renderAnalyze(host, ctx) {
  const capabilities = ctx.state.capabilities || {};
  const maxBytes = Number(capabilities.max_upload_bytes) || DEFAULT_MAX_BYTES;
  let assignable = [];
  try {
    assignable = await api.users.assignable();
  } catch {
    assignable = [];
  }
  const currentEmail = ctx.state.user?.email || "";

  host.innerHTML = pageHeader({
    eyebrow: "Análisis",
    title: "Evaluar una imagen",
    subtitle:
      "El score estima la probabilidad de que la imagen haya sido generada o manipulada con IA. La prioridad orienta la revisión; no sustituye el criterio del analista.",
    actions: `<button class="btn btn--ghost" data-action="docs" type="button">Documentación API</button>`,
  });

  const layout = document.createElement("div");
  layout.className = "analyze-grid";
  layout.innerHTML = `
    <section class="card">
      <div class="card__head">
        <div>
          <h2>Evidencia</h2>
          <p class="muted">JPEG, PNG o WebP · hasta ${fmtBytes(maxBytes)}</p>
        </div>
      </div>
      <div class="card__body">
        <div class="dropzone" data-dropzone tabindex="0" role="button" aria-label="Seleccionar imagen">
          <div class="dropzone__icon" aria-hidden="true">↑</div>
          <h3>Arrastra la imagen aquí</h3>
          <p>o selecciónala desde tu equipo. No se comparte fuera de la plataforma.</p>
          <button class="btn btn--primary" type="button" data-browse>Seleccionar archivo</button>
          <input type="file" accept="image/jpeg,image/png,image/webp" hidden data-file />
        </div>
        <p class="form-error" data-error hidden></p>

        <label class="field" style="margin-top:16px">
          <span class="field__label">Responsable obligatorio</span>
          <select class="select" data-assignee required>
            <option value="">Selecciona un responsable…</option>
            ${assignable
              .map(
                (user) =>
                  `<option value="${esc(user.email)}" ${
                    user.email === currentEmail ? "selected" : ""
                  }>${esc(user.full_name)} — ${esc(user.role_label)}</option>`,
              )
              .join("")}
          </select>
          <small class="muted">El caso nace asignado a esta persona y en revisión del analista. Sin responsable no se puede crear.</small>
        </label>

        <div class="preview" data-preview hidden>
          <img class="preview__img" data-preview-img alt="Vista previa de la imagen" />
          <div class="preview__meta">
            <span data-preview-name></span>
            <span data-preview-size></span>
          </div>
          <div style="display:flex;gap:8px;flex-wrap:wrap">
            <button class="btn btn--primary" type="button" data-run>Analizar imagen</button>
            <button class="btn btn--ghost" type="button" data-clear>Quitar</button>
          </div>
        </div>

        <details style="margin-top:18px">
          <summary style="cursor:pointer;font-size:12.5px;font-weight:600">Ajustes avanzados</summary>
          <label class="field" style="margin-top:12px">
            <span class="field__label">Umbral tau (opcional)</span>
            <input class="input" type="number" step="0.01" min="0.01" max="0.99" data-tau
              placeholder="Usar el umbral configurado" value="${esc(tau)}" />
            <small class="muted">Modificar el umbral solo para escenarios controlados; queda registrado en el caso.</small>
          </label>
        </details>
      </div>
    </section>

    <aside class="card" data-result>
      <div class="card__head">
        <div>
          <h2>Resultado</h2>
          <p class="muted">Score, prioridad y explicación del modelo.</p>
        </div>
      </div>
      <div class="card__body">
        <div class="empty">
          <div class="empty__icon" aria-hidden="true">◇</div>
          <h3>Aún sin analizar</h3>
          <p>Selecciona una imagen para obtener el score y crear el caso auditable.</p>
        </div>
      </div>
    </aside>
  `;
  host.append(layout);

  host.querySelector("[data-action='docs']")?.addEventListener("click", () => {
    window.open("/api/docs", "_blank", "noopener");
  });

  const dropzone = layout.querySelector("[data-dropzone]");
  const fileInput = layout.querySelector("[data-file]");
  const errorBox = layout.querySelector("[data-error]");
  const preview = layout.querySelector("[data-preview]");
  const previewImg = layout.querySelector("[data-preview-img]");
  const resultHost = layout.querySelector("[data-result]");
  const tauInput = layout.querySelector("[data-tau]");
  let file = null;

  const showError = (message) => {
    errorBox.textContent = message;
    errorBox.hidden = !message;
  };

  const clear = () => {
    file = null;
    lastResult = null;
    fileInput.value = "";
    preview.hidden = true;
    previewImg.removeAttribute("src");
    dropzone.hidden = false;
    showError("");
    resetResult();
  };

  const resetResult = () => {
    resultHost.innerHTML = `
      <div class="card__head">
        <div>
          <h2>Resultado</h2>
          <p class="muted">Score, prioridad y explicación del modelo.</p>
        </div>
      </div>
      <div class="card__body">
        <div class="empty">
          <div class="empty__icon" aria-hidden="true">◇</div>
          <h3>Aún sin analizar</h3>
          <p>Selecciona una imagen para obtener el score y crear el caso auditable.</p>
        </div>
      </div>
    `;
  };

  const accept = (candidate) => {
    if (!candidate) return;
    showError("");
    if (!ALLOWED.includes(candidate.type)) {
      showError("Formato no admitido. Usa JPEG, PNG o WebP.");
      return;
    }
    if (candidate.size > maxBytes) {
      showError(`El archivo supera ${fmtBytes(maxBytes)}.`);
      return;
    }
    file = candidate;
    lastResult = null;
    resetResult();
    const url = URL.createObjectURL(candidate);
    previewImg.src = url;
    previewImg.onload = () => URL.revokeObjectURL(url);
    layout.querySelector("[data-preview-name]").textContent = candidate.name;
    layout.querySelector("[data-preview-size]").textContent = fmtBytes(candidate.size);
    preview.hidden = false;
    dropzone.hidden = true;
  };

  layout.querySelector("[data-browse]").addEventListener("click", (event) => {
    event.stopPropagation();
    fileInput.click();
  });
  dropzone.addEventListener("click", () => fileInput.click());
  dropzone.addEventListener("keydown", (event) => {
    if (event.key === "Enter" || event.key === " ") {
      event.preventDefault();
      fileInput.click();
    }
  });
  fileInput.addEventListener("change", () => accept(fileInput.files?.[0]));

  ["dragenter", "dragover"].forEach((type) => {
    dropzone.addEventListener(type, (event) => {
      event.preventDefault();
      dropzone.classList.add("is-over");
    });
  });
  ["dragleave", "drop"].forEach((type) => {
    dropzone.addEventListener(type, (event) => {
      event.preventDefault();
      dropzone.classList.remove("is-over");
    });
  });
  dropzone.addEventListener("drop", (event) => {
    const dropped = event.dataTransfer?.files?.[0];
    accept(dropped);
  });

  layout.querySelector("[data-clear]").addEventListener("click", clear);
  tauInput.addEventListener("input", () => {
    tau = tauInput.value;
  });

  const runButton = layout.querySelector("[data-run]");
  runButton.addEventListener("click", async () => {
    if (!file) return;
    const assignedTo = layout.querySelector("[data-assignee]").value;
    if (!assignedTo) {
      showError("Selecciona un responsable antes de analizar la imagen.");
      return;
    }
    setBusy(runButton, true);
    showError("");
    try {
      const data = await api.analyze(file, { tau: tauInput.value, assignedTo });
      lastResult = data;
      renderResult(resultHost, data, ctx);
      toast("Análisis completado y caso asignado.", "ok");
    } catch (error) {
      showError(error.message);
      toast(error.message, "error");
    } finally {
      setBusy(runButton, false);
    }
  });

  function renderResult(target, data, context) {
    const analysis = data.case;
    target.innerHTML = `
      <div class="card__head">
        <div>
          <h2>${esc(analysis.id)}</h2>
          <p class="muted">Caso creado · ${fmtMs(data.latency_ms)}</p>
        </div>
        <button class="btn btn--ghost btn--sm" type="button" data-open>Ver caso</button>
      </div>
      <div class="card__body">
        <div style="display:grid;justify-items:center">
          <div class="chart" data-gauge style="max-width:260px"></div>
          <div class="result-head" style="justify-content:center;margin-top:6px">
            ${badgeRisk(analysis.risk_level)}
            ${badgeStatus(analysis.status)}
            <span class="badge badge--${analysis.result}">${esc(analysis.result_label)}</span>
          </div>
        </div>

        <div class="result-score" style="margin-top:10px;text-align:center">
          ${(Number(analysis.score) * 100).toFixed(1)}%
        </div>
        <p class="muted" style="text-align:center;font-size:12px">
          Probabilidad estimada de síntesis · umbral ${Number(analysis.threshold).toFixed(2)}
        </p>

        <p style="margin-top:16px;font-size:13px;line-height:1.6">
          ${esc(data.explanation?.human_summary || "")}
        </p>

        ${
          data.heatmap_url
            ? `<div style="margin-top:16px">${heatmapViewer({
                original: data.image_url || "",
                heatmap: data.heatmap_url,
                compact: true,
              })}</div>`
            : ""
        }

        ${
          analysis.low_confidence
            ? '<div class="flag flag--warning" style="margin-top:12px"><strong>Confianza baja</strong><span>El score está cerca del umbral. Se recomienda revisión humana antes de decidir.</span></div>'
            : ""
        }

        <dl class="kv" style="margin-top:16px">
          <div><dt>Prioridad</dt><dd>${esc(analysis.risk_label)}</dd></div>
          <div><dt>Responsable</dt><dd>${esc(analysis.assigned_to_name || "—")}</dd></div>
          <div><dt>Nivel</dt><dd>${esc(analysis.review_level_label || "Nivel 1 · Analista")}</dd></div>
          <div><dt>Modelo</dt><dd>${esc(analysis.model_version)}</dd></div>
          <div><dt>Formato</dt><dd>${esc(analysis.image_format.toUpperCase())} · ${analysis.image_width}×${analysis.image_height}</dd></div>
          <div><dt>Fuente</dt><dd>${esc(analysis.source)}</dd></div>
        </dl>

        <div class="result-actions">
          ${
            hasPermission(context.state.user, PERMISSIONS.casesRead)
              ? '<button class="btn btn--primary" type="button" data-open>Revisar caso</button>'
              : ""
          }
          ${
            hasPermission(context.state.user, PERMISSIONS.reportsGenerate)
              ? '<button class="btn" type="button" data-pdf>Descargar PDF</button>'
              : ""
          }
          <button class="btn btn--ghost" type="button" data-again>Analizar otra</button>
        </div>
      </div>
    `;

    gauge(target.querySelector("[data-gauge]"), {
      score: Number(analysis.score),
      threshold: Number(analysis.threshold),
      label: "probabilidad",
    });

    target.querySelectorAll("[data-open]").forEach((button) => {
      button.addEventListener("click", () => context.openCase(analysis.id));
    });
    target.querySelector("[data-pdf]")?.addEventListener("click", async (event) => {
      const button = event.currentTarget;
      setBusy(button, true);
      try {
        const blob = await api.cases.report(analysis.id);
        downloadBlob(blob, `${analysis.id}.pdf`);
      } catch (error) {
        toast(error.message, "error");
      } finally {
        setBusy(button, false);
      }
    });
    target.querySelector("[data-again]")?.addEventListener("click", clear);
    wireHeatmapViewer(target);
  }

  if (lastResult) renderResult(resultHost, lastResult, ctx);
  if (ctx.state.pendingCase) {
    const pending = ctx.state.pendingCase;
    ctx.state.pendingCase = null;
    if (pending) ctx.openCase(pending);
  }
}
