/**
 * Cliente HTTP de la API antifraude.
 * Centraliza errores, credenciales de sesión y descarga de archivos.
 */

export class ApiError extends Error {
  constructor(message, status = 0, code = 0, details = null) {
    super(message);
    this.name = "ApiError";
    this.status = status;
    this.code = code;
    this.details = details;
  }
}

const JSON_HEADERS = { Accept: "application/json" };
const SAFE_METHODS = new Set(["GET", "HEAD", "OPTIONS"]);

function csrfToken() {
  const match = document.cookie.match(/(?:^|;\s*)antifraude_csrf=([^;]+)/);
  return match ? decodeURIComponent(match[1]) : "";
}

async function request(path, { method = "GET", body, headers = {}, as = "json" } = {}) {
  const init = {
    method,
    credentials: "same-origin",
    headers: { ...JSON_HEADERS, ...headers },
  };
  if (!SAFE_METHODS.has(method.toUpperCase())) {
    const token = csrfToken();
    if (token) init.headers["X-CSRF-Token"] = token;
  }

  if (body instanceof FormData) {
    init.body = body;
    delete init.headers["Content-Type"];
    init.headers.Accept = "application/json";
  } else if (body !== undefined) {
    init.headers["Content-Type"] = "application/json";
    init.body = JSON.stringify(body);
  }

  let response;
  try {
    response = await fetch(path, init);
  } catch (error) {
    throw new ApiError(
      "No se pudo contactar el servidor. Verifica tu conexión.",
      0,
      0,
      String(error),
    );
  }

  if (
    response.status === 401 &&
    !path.endsWith("/auth/login") &&
    !path.endsWith("/auth/logout")
  ) {
    window.dispatchEvent(new CustomEvent("api:unauthorized"));
  }

  if (!response.ok) {
    let payload = null;
    try {
      payload = await response.json();
    } catch {
      payload = null;
    }
    const message =
      payload?.error ||
      payload?.detail?.error ||
      (typeof payload?.detail === "string" ? payload.detail : null) ||
      `La operación falló (HTTP ${response.status}).`;
    throw new ApiError(message, response.status, payload?.code ?? 0, payload?.details);
  }

  if (as === "blob") {
    return response.blob();
  }
  if (as === "text") {
    return response.text();
  }
  if (response.status === 204) {
    return null;
  }
  return response.json();
}

function appendAnalysisOptions(form, { tau, assignedTo, confirmDuplicate } = {}) {
  if (assignedTo) {
    form.append("assigned_to", String(assignedTo));
  }
  if (tau !== undefined && tau !== null && tau !== "") {
    form.append("tau", String(tau));
  }
  if (confirmDuplicate) {
    form.append("confirm_duplicate", "true");
  }
}

function query(params = {}) {
  const search = new URLSearchParams();
  Object.entries(params).forEach(([key, value]) => {
    if (value === undefined || value === null || value === "") return;
    if (Array.isArray(value)) {
      value.forEach((item) => search.append(key, item));
      return;
    }
    search.set(key, String(value));
  });
  const encoded = search.toString();
  return encoded ? `?${encoded}` : "";
}

export const api = {
  // ------------------------------------------------------------- sesión
  login(email, password, otp) {
    return request("/api/auth/login", {
      method: "POST",
      body: { email, password, ...(otp ? { otp } : {}) },
    });
  },
  logout() {
    return request("/api/auth/logout", { method: "POST" });
  },
  me() {
    return request("/api/auth/me");
  },
  changePassword(currentPassword, newPassword) {
    return request("/api/auth/password", {
      method: "POST",
      body: { current_password: currentPassword, new_password: newPassword },
    });
  },
  mfaSetup() {
    return request("/api/auth/mfa/setup", { method: "POST" });
  },
  mfaEnable(code) {
    return request("/api/auth/mfa/enable", { method: "POST", body: { code } });
  },
  mfaDisable(password, code) {
    return request("/api/auth/mfa/disable", {
      method: "POST",
      body: { password, code },
    });
  },

  // ------------------------------------------------------------ sistema
  capabilities() {
    return request("/api/capabilities");
  },
  alerts() {
    return request("/api/alerts");
  },
  health() {
    return request("/api/health");
  },
  aiRun({ capability, caseId, question, screen } = {}) {
    return request("/api/ai/run", {
      method: "POST",
      body: {
        capability,
        case_id: caseId || null,
        question: question || null,
        screen: screen || null,
      },
    });
  },
  semanticSearch(query, limit = 8) {
    return request(`/api/ai/search?q=${encodeURIComponent(query)}&limit=${limit}`);
  },
  semanticIndex() {
    return request("/api/ai/index", { method: "POST" });
  },

  // ----------------------------------------------------------- análisis
  analyze(file, { tau, assignedTo, confirmDuplicate } = {}) {
    const form = new FormData();
    form.append("image", file, file.name);
    appendAnalysisOptions(form, { tau, assignedTo, confirmDuplicate });
    return request("/api/analyze", { method: "POST", body: form });
  },
  analyzeUrl(url, { tau, assignedTo, confirmDuplicate } = {}) {
    const form = new FormData();
    form.append("imagen_url", url);
    appendAnalysisOptions(form, { tau, assignedTo, confirmDuplicate });
    return request("/api/analyze", { method: "POST", body: form });
  },
  previewImageUrl(url) {
    return request("/api/analyze/url-preview", {
      method: "POST",
      body: { url },
      as: "blob",
    });
  },
  analyzeBatch(files, { tau, assignedTo } = {}) {
    const form = new FormData();
    files.forEach((file) => form.append("images", file, file.name));
    appendAnalysisOptions(form, { tau, assignedTo });
    return request("/api/analyze/batch", { method: "POST", body: form });
  },

  // -------------------------------------------------------------- casos
  cases: {
    list(params) {
      return request(`/api/cases${query(params)}`);
    },
    responsibles() {
      return request("/api/cases/responsibles");
    },
    get(caseId) {
      return request(`/api/cases/${encodeURIComponent(caseId)}`);
    },
    status(caseId, status, reason = "", decision) {
      return request(`/api/cases/${encodeURIComponent(caseId)}/status`, {
        method: "POST",
        body: { status, reason, decision: decision || null },
      });
    },
    validate(caseId, confirmed, reason = "") {
      return request(`/api/cases/${encodeURIComponent(caseId)}/validate`, {
        method: "POST",
        body: { confirmed, reason },
      });
    },
    risk(caseId, riskLevel, reason = "") {
      return request(`/api/cases/${encodeURIComponent(caseId)}/risk`, {
        method: "POST",
        body: { risk_level: riskLevel, reason },
      });
    },
    assign(caseId, email) {
      return request(`/api/cases/${encodeURIComponent(caseId)}/assign`, {
        method: "POST",
        body: { email },
      });
    },
    bulkAssign(caseIds, email) {
      return request("/api/cases/bulk/assign", {
        method: "POST",
        body: { case_ids: caseIds, email },
      });
    },
    bulkRisk(caseIds, riskLevel, reason = "") {
      return request("/api/cases/bulk/risk", {
        method: "POST",
        body: { case_ids: caseIds, risk_level: riskLevel, reason },
      });
    },
    notes(caseId) {
      return request(`/api/cases/${encodeURIComponent(caseId)}/notes`);
    },
    addNote(caseId, note) {
      return request(`/api/cases/${encodeURIComponent(caseId)}/notes`, {
        method: "POST",
        body: { note },
      });
    },
    editNote(caseId, noteId, note) {
      return request(
        `/api/cases/${encodeURIComponent(caseId)}/notes/${encodeURIComponent(noteId)}`,
        { method: "PATCH", body: { note } },
      );
    },
    audit(caseId) {
      return request(`/api/cases/${encodeURIComponent(caseId)}/audit`);
    },
    feedback(caseId) {
      return request(`/api/cases/${encodeURIComponent(caseId)}/feedback`);
    },
    recordFeedback(caseId, payload) {
      return request(`/api/cases/${encodeURIComponent(caseId)}/feedback`, {
        method: "POST",
        body: payload,
      });
    },
    links(caseId) {
      return request(`/api/cases/${encodeURIComponent(caseId)}/links`);
    },
    linkCase(caseId, linkedCaseId, reason = "") {
      return request(`/api/cases/${encodeURIComponent(caseId)}/links`, {
        method: "POST",
        body: { linked_case_id: linkedCaseId, reason },
      });
    },
    unlinkCase(caseId, linkedCaseId) {
      return request(
        `/api/cases/${encodeURIComponent(caseId)}/links/${encodeURIComponent(linkedCaseId)}`,
        { method: "DELETE" },
      );
    },
    async report(caseId) {
      return request(`/api/cases/${encodeURIComponent(caseId)}/report`, { as: "blob" });
    },
    verify(caseId) {
      return request(`/api/cases/${encodeURIComponent(caseId)}/verify`);
    },
    package(caseId) {
      return request(`/api/cases/${encodeURIComponent(caseId)}/package`, { as: "blob" });
    },
    exportCsv(params) {
      return request(`/api/cases/export${query(params)}`, { as: "blob" });
    },
  },

  sendReport(caseId, recipients, message = "") {
    return request("/api/send-report", {
      method: "POST",
      body: { case_id: caseId, recipients, message },
    });
  },

  // ----------------------------------------------------------- tablero
  dashboard(params) {
    return request(`/api/dashboard${query(params)}`);
  },

  // -------------------------------------------------- inteligencia / BI
  analytics: {
    overview(params) {
      return request(`/api/analytics/overview${query(params)}`);
    },
    trends(params) {
      return request(`/api/analytics/trends${query(params)}`);
    },
    risk(params) {
      return request(`/api/analytics/risk${query(params)}`);
    },
    model(params) {
      return request(`/api/analytics/model${query(params)}`);
    },
    drift(params) {
      return request(`/api/analytics/drift${query(params)}`);
    },
    audit(params) {
      return request(`/api/analytics/audit${query(params)}`);
    },
    exportReport(format, params) {
      return request(`/api/analytics/export/${format}${query(params)}`, { as: "blob" });
    },
  },

  // -------------------------------------------------- listas de vigilancia
  watchlist: {
    list() {
      return request("/api/watchlist");
    },
    create(payload) {
      return request("/api/watchlist", { method: "POST", body: payload });
    },
    update(entryId, payload) {
      return request(`/api/watchlist/${encodeURIComponent(entryId)}`, {
        method: "PATCH",
        body: payload,
      });
    },
    remove(entryId) {
      return request(`/api/watchlist/${encodeURIComponent(entryId)}`, {
        method: "DELETE",
      });
    },
  },

  // ------------------------------------------------------------ ortografía
  spelling: {
    check(text) {
      return request("/api/spelling/check", { method: "POST", body: { text } });
    },
  },

  // ---------------------------------------------------------- auditoría
  audit: {
    list(params) {
      return request(`/api/audit${query(params)}`);
    },
    actions() {
      return request("/api/audit/actions");
    },
  },

  // ------------------------------------------------------------ usuarios
  users: {
    list() {
      return request("/api/users");
    },
    assignable() {
      return request("/api/users/assignable");
    },
    create(payload) {
      return request("/api/users", { method: "POST", body: payload });
    },
    update(userId, payload) {
      return request(`/api/users/${encodeURIComponent(userId)}`, {
        method: "PATCH",
        body: payload,
      });
    },
  },
};

export function downloadBlob(blob, filename) {
  const url = URL.createObjectURL(blob);
  const link = document.createElement("a");
  link.href = url;
  link.download = filename;
  document.body.append(link);
  link.click();
  link.remove();
  setTimeout(() => URL.revokeObjectURL(url), 4000);
}
