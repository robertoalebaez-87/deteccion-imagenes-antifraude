import { api, downloadBlob } from "../api.js";
import { gauge } from "../charts.js";
import {
  PERMISSIONS,
  badgeRisk,
  badgeStatus,
  esc,
  fmtBytes,
  fmtDateTime,
  fmtMs,
  hasPermission,
  heatmapViewer,
  openModal,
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
  let mode = "file";
  let urlValue = "";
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
        <div class="seg" role="group" aria-label="Origen de la evidencia" style="margin-bottom:14px">
          <button type="button" data-source="file">Archivo local</button>
          <button type="button" data-source="url">Usar URL de imagen</button>
        </div>

        <div data-file-panel>
          <div class="dropzone" data-dropzone tabindex="0" role="button" aria-label="Seleccionar imagen">
            <div class="dropzone__icon" aria-hidden="true">↑</div>
            <h3>Arrastra la imagen aquí</h3>
            <p>o selecciónala desde tu equipo. No se comparte fuera de la plataforma.</p>
            <button class="btn btn--primary" type="button" data-browse>Seleccionar archivo</button>
            <input type="file" accept="image/jpeg,image/png,image/webp" hidden data-file />
          </div>
        </div>

        <div data-url-panel hidden>
          <label class="field">
            <span class="field__label">URL de la imagen</span>
            <div style="display:flex;gap:8px;flex-wrap:wrap">
              <input class="input" type="url" data-url style="flex:1;min-width:220px"
                placeholder="https://ejemplo.com/evidencia.jpg" value="${esc(urlValue)}" />
              <button class="btn btn--dark" type="button" data-url-preview>Vista previa</button>
            </div>
            <small class="muted">Solo http/https. Se bloquean localhost, redes privadas y direcciones reservadas.</small>
          </label>
          <p class="form-error" data-url-error hidden></p>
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
  const filePanel = layout.querySelector("[data-file-panel]");
  const urlPanel = layout.querySelector("[data-url-panel]");
  const urlInput = layout.querySelector("[data-url]");
  const urlError = layout.querySelector("[data-url-error]");
  const errorBox = layout.querySelector("[data-error]");
  const preview = layout.querySelector("[data-preview]");
  const previewImg = layout.querySelector("[data-preview-img]");
  const previewName = layout.querySelector("[data-preview-name]");
  const previewSize = layout.querySelector("[data-preview-size]");
  const resultHost = layout.querySelector("[data-result]");
  const tauInput = layout.querySelector("[data-tau]");
  const runButton = layout.querySelector("[data-run]");

  let file = null;
  let fileObjectUrl = null;
  let urlPreview = null;

  const showError = (message) => {
    errorBox.textContent = message;
    errorBox.hidden = !message;
  };
  const showUrlError = (message) => {
    urlError.textContent = message;
    urlError.hidden = !message;
  };

  const releasePreviewUrls = () => {
    if (fileObjectUrl) URL.revokeObjectURL(fileObjectUrl);
    if (urlPreview?.objectUrl) URL.revokeObjectURL(urlPreview.objectUrl);
    fileObjectUrl = null;
    urlPreview = null;
  };

  const syncPreview = () => {
    const active =
      mode === "file"
        ? file && { src: fileObjectUrl, name: file.name, size: file.size }
        : urlPreview && {
            src: urlPreview.objectUrl,
            name: urlPreview.name,
            size: urlPreview.size,
          };
    preview.hidden = !active;
    if (!active) return;
    previewImg.src = active.src;
    previewName.textContent = active.name;
    previewSize.textContent = fmtBytes(active.size);
  };

  const setMode = (next) => {
    mode = next;
    layout.querySelectorAll("[data-source]").forEach((button) => {
      const active = button.dataset.source === mode;
      button.classList.toggle("is-active", active);
      button.setAttribute("aria-pressed", String(active));
    });
    filePanel.hidden = mode !== "file";
    urlPanel.hidden = mode !== "url";
    showError("");
    showUrlError("");
    syncPreview();
  };

  const resetEvidence = () => {
    releasePreviewUrls();
    file = null;
    fileInput.value = "";
    urlInput.value = "";
    urlValue = "";
    syncPreview();
    showError("");
    showUrlError("");
    dropzone.hidden = false;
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
    if (fileObjectUrl) URL.revokeObjectURL(fileObjectUrl);
    file = candidate;
    fileObjectUrl = URL.createObjectURL(candidate);
    lastResult = null;
    resetResult();
    dropzone.hidden = true;
    syncPreview();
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

  layout.querySelectorAll("[data-source]").forEach((button) => {
    button.addEventListener("click", () => setMode(button.dataset.source));
  });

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
    accept(event.dataTransfer?.files?.[0]);
  });

  layout.querySelector("[data-url-preview]").addEventListener("click", async (event) => {
    const button = event.currentTarget;
    const value = urlInput.value.trim();
    urlValue = value;
    showUrlError("");
    if (!value) {
      showUrlError("Indica la URL de la imagen.");
      return;
    }
    let parsed;
    try {
      parsed = new URL(value);
    } catch {
      showUrlError("La URL no es válida. Ejemplo: https://sitio.com/imagen.jpg");
      return;
    }
    if (!["http:", "https:"].includes(parsed.protocol)) {
      showUrlError("Solo se permiten URLs http o https.");
      return;
    }
    setBusy(button, true);
    try {
      const blob = await api.previewImageUrl(value);
      if (urlPreview?.objectUrl) URL.revokeObjectURL(urlPreview.objectUrl);
      urlPreview = {
        objectUrl: URL.createObjectURL(blob),
        name: parsed.pathname.split("/").filter(Boolean).pop() || "imagen remota",
        size: blob.size,
      };
      lastResult = null;
      resetResult();
      syncPreview();
      toast("Vista previa cargada.", "ok");
    } catch (error) {
      showUrlError(error.message);
      toast(error.message, "error");
    } finally {
      setBusy(button, false);
    }
  });

  layout.querySelector("[data-clear]").addEventListener("click", resetEvidence);
  tauInput.addEventListener("input", () => {
    tau = tauInput.value;
  });

  const submit = (confirmDuplicate) =>
    mode === "file"
      ? api.analyze(file, {
          tau: tauInput.value,
          assignedTo: layout.querySelector("[data-assignee]").value,
          confirmDuplicate,
        })
      : api.analyzeUrl(urlValue, {
          tau: tauInput.value,
          assignedTo: layout.querySelector("[data-assignee]").value,
          confirmDuplicate,
        });

  const runAnalysis = async (button, confirmDuplicate = false) => {
    const assignedTo = layout.querySelector("[data-assignee]").value;
    if (!assignedTo) {
      showError("Selecciona un responsable antes de analizar la imagen.");
      return;
    }
    if (mode === "file" && !file) return;
    if (mode === "url" && (!urlPreview || urlInput.value.trim() !== urlValue)) {
      showUrlError("Obtén la vista previa de la URL antes de analizar.");
      return;
    }
    setBusy(button, true);
    showError("");
    try {
      const data = await submit(confirmDuplicate);
      lastResult = data;
      renderResult(resultHost, data, ctx);
      toast("Análisis completado y caso asignado.", "ok");
    } catch (error) {
      if (error.status === 409 && error.details?.duplicate) {
        setBusy(button, false);
        const proceed = await confirmDuplicateCase(
          error.details.duplicate,
          Number(error.details.matches) || 1,
        );
        if (proceed) await runAnalysis(button, true);
        return;
      }
      showError(error.message);
      toast(error.message, "error");
    } finally {
      setBusy(button, false);
    }
  };

  runButton.addEventListener("click", () => runAnalysis(runButton));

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
          <div><dt>Fuente de la evidencia</dt><dd>${esc(analysis.evidence_source_label || "Archivo local")}</dd></div>
          <div><dt>Hash SHA-256</dt><dd style="font-family:var(--mono);font-size:11px;overflow-wrap:anywhere">${esc(analysis.image_hash)}</dd></div>
          <div><dt>Modelo</dt><dd>${esc(analysis.model_version)}</dd></div>
          <div><dt>Formato</dt><dd>${esc(analysis.image_format.toUpperCase())} · ${analysis.image_width}×${analysis.image_height}</dd></div>
        </dl>

        <div class="result-actions">
          ${
            hasPermission(context.state.user, PERMISSIONS.casesRead)
              ? '<button class="btn btn--primary" type="button" data-open>Revisar caso</button>'
              : ""
          }
          ${
            hasPermission(context.state.user, PERMISSIONS.reportsGenerate)
              ? '<button class="btn" type="button" data-pdf>Descargar reporte PDF</button>'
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
    target.querySelector("[data-again]")?.addEventListener("click", resetEvidence);
    wireHeatmapViewer(target);
  }

  setMode(mode);
  if (lastResult) renderResult(resultHost, lastResult, ctx);
  if (ctx.state.pendingCase) {
    const pending = ctx.state.pendingCase;
    ctx.state.pendingCase = null;
    if (pending) ctx.openCase(pending);
  }
}

function confirmDuplicateCase(duplicate, matches) {
  return new Promise((resolve) => {
    const body = document.createElement("div");
    body.innerHTML = `
      <p style="font-size:13.5px;line-height:1.6">
        El hash SHA-256 de esta imagen ya existe en ${matches} caso(s) del sistema.
        Revisa la coincidencia antes de continuar.
      </p>
      <dl class="kv" style="margin-top:14px">
        <div><dt>Caso</dt><dd><b>${esc(duplicate.case_id)}</b></dd></div>
        <div><dt>Creado</dt><dd>${esc(fmtDateTime(duplicate.created_at))}</dd></div>
        <div><dt>Responsable</dt><dd>${esc(
          duplicate.assigned_to_name || duplicate.assigned_to || "Sin asignar",
        )}</dd></div>
        <div><dt>Resultado</dt><dd>${esc(duplicate.result_label || duplicate.result)}</dd></div>
        <div><dt>Estado</dt><dd>${esc(duplicate.status_label || duplicate.status)}</dd></div>
      </dl>
      <p class="muted" style="font-size:12px;margin-top:12px">
        Si continúas, se creará otro caso para la misma evidencia y quedará registrado en el historial.
      </p>
    `;
    const dialog = openModal({
      title: "Evidencia duplicada",
      subtitle: "Coincidencia por hash SHA-256",
      body,
      footer: `
        <button class="btn" data-cancel type="button">Cancelar</button>
        <button class="btn btn--warn" data-confirm type="button">Crear caso de todos modos</button>
      `,
    });
    dialog.element.querySelector("[data-cancel]").addEventListener("click", () => {
      dialog.close();
      resolve(false);
    });
    dialog.element.querySelector("[data-confirm]").addEventListener("click", () => {
      dialog.close();
      resolve(true);
    });
  });
}
