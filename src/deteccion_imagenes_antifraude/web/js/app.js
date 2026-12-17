/**
 * Punto de entrada de la SPA antifraude.
 * Enrutado por hash, sesión basada en cookie HttpOnly y vistas por rol.
 */

import { api, ApiError } from "./api.js";
import { dictate } from "./dictation.js";
import {
  PERMISSIONS,
  esc,
  hasPermission,
  icon,
  openModal,
  setBusy,
  toast,
} from "./components.js";
import { attachSpelling } from "./spelling.js";
import { openCaseDetail, renderCases } from "./views/cases.js";
import { renderDashboard } from "./views/dashboard.js";
import { renderAnalyze } from "./views/analyze.js";
import { renderAudit } from "./views/audit.js";
import { renderSystem, renderTeam } from "./views/team.js";
import { renderWatchlist } from "./views/watchlist.js";
import { renderBiOverview, renderOperations, renderRisk } from "./views/intelligence.js";
import { renderModel, renderTimeline, renderTrends } from "./views/analytics.js";
import { renderExplorer } from "./views/explorer.js";

const ROUTES = {
  dashboard: {
    title: "Tablero",
    group: "Operación",
    icon: "dashboard",
    permission: PERMISSIONS.dashboardRead,
    render: renderDashboard,
  },
  analyze: {
    title: "Analizar",
    group: "Operación",
    icon: "analyze",
    permission: PERMISSIONS.analysisRun,
    render: renderAnalyze,
  },
  cases: {
    title: "Casos",
    group: "Operación",
    icon: "cases",
    permission: PERMISSIONS.casesRead,
    render: renderCases,
  },
  bi: {
    title: "Resumen BI",
    group: "Inteligencia",
    icon: "chart",
    permission: PERMISSIONS.dashboardRead,
    render: renderBiOverview,
  },
  operations: {
    title: "Operación",
    group: "Inteligencia",
    icon: "dashboard",
    permission: PERMISSIONS.dashboardRead,
    render: renderOperations,
  },
  risk: {
    title: "Riesgo",
    group: "Inteligencia",
    icon: "risk",
    permission: PERMISSIONS.dashboardRead,
    render: renderRisk,
  },
  explorer: {
    title: "Explorador",
    group: "Inteligencia",
    icon: "cases",
    permission: PERMISSIONS.casesRead,
    render: renderExplorer,
  },
  model: {
    title: "Analítica IA",
    group: "Inteligencia",
    icon: "spark",
    permission: PERMISSIONS.dashboardRead,
    render: renderModel,
  },
  trends: {
    title: "Tendencias",
    group: "Inteligencia",
    icon: "chart",
    permission: PERMISSIONS.dashboardRead,
    render: renderTrends,
  },
  timeline: {
    title: "Trazabilidad",
    group: "Inteligencia",
    icon: "timeline",
    permission: PERMISSIONS.auditRead,
    render: renderTimeline,
  },
  audit: {
    title: "Auditoría",
    group: "Gobierno",
    icon: "audit",
    permission: PERMISSIONS.auditRead,
    render: renderAudit,
  },
  team: {
    title: "Equipo",
    group: "Gobierno",
    icon: "users",
    permission: PERMISSIONS.usersManage,
    render: renderTeam,
  },
  watchlist: {
    title: "Listas de vigilancia",
    group: "Gobierno",
    icon: "risk",
    permission: PERMISSIONS.watchlistManage,
    render: renderWatchlist,
  },
  system: {
    title: "Sistema",
    group: "Gobierno",
    icon: "settings",
    permission: PERMISSIONS.dashboardRead,
    render: renderSystem,
  },
};

const state = {
  user: null,
  capabilities: null,
  current: null,
  pendingCase: null,
  assistantCase: null,
  assistantHistory: [],
  paletteMatches: [],
  paletteIndex: 0,
};

const els = {
  boot: document.getElementById("boot"),
  login: document.getElementById("login"),
  app: document.getElementById("app"),
  view: document.getElementById("view"),
  nav: document.getElementById("nav"),
  sidebar: document.getElementById("sidebar"),
  scrim: document.getElementById("scrim"),
  role: document.getElementById("sidebar-role"),
  name: document.getElementById("user-name"),
  roleLabel: document.getElementById("user-role"),
  initials: document.getElementById("user-initials"),
  dropdown: document.getElementById("user-dropdown"),
  userMenu: document.getElementById("user-menu"),
  alertsToggle: document.getElementById("alerts-toggle"),
  alertsMenu: document.getElementById("alerts-menu"),
  alertsCount: document.getElementById("alerts-count"),
  banner: document.getElementById("password-banner"),
  footer: document.getElementById("footer-meta"),
  assistant: document.getElementById("assistant"),
  assistantToggle: document.getElementById("assistant-toggle"),
  assistantClose: document.getElementById("assistant-close"),
  assistantLog: document.getElementById("assistant-log"),
  assistantSuggestions: document.getElementById("assistant-suggestions"),
  assistantForm: document.getElementById("assistant-form"),
  assistantContext: document.getElementById("assistant-context"),
  assistantAvatar: document.getElementById("assistant-avatar"),
  assistantVoice: document.getElementById("assistant-voice"),
  palette: document.getElementById("command-palette"),
  paletteInput: document.getElementById("palette-input"),
  paletteList: document.getElementById("palette-list"),
  paletteMic: document.getElementById("palette-mic"),
};

/* ------------------------------------------------------------------ sesión */
async function boot() {
  wireLogin();
  wireShell();
  try {
    const user = await api.me();
    await startSession(user);
  } catch (error) {
    if (!(error instanceof ApiError) || error.status !== 401) {
      toast(error.message, "error");
    }
    showLogin();
  } finally {
    els.boot.hidden = true;
  }
}

async function startSession(user) {
  state.user = user;
  try {
    state.capabilities = await api.capabilities();
  } catch {
    state.capabilities = null;
  }
  els.login.hidden = true;
  els.app.hidden = false;
  paintUser();
  buildNav();
  void loadAlerts();
  route();
  if (user.must_change_password) {
    els.banner.hidden = false;
    openPasswordModal(true);
  } else {
    els.banner.hidden = true;
  }
}

function showLogin() {
  state.user = null;
  state.capabilities = null;
  els.app.hidden = true;
  els.login.hidden = false;
  els.boot.hidden = true;
  const email = document.querySelector("#login-form [name='email']");
  if (email) setTimeout(() => email.focus(), 60);
}

function paintUser() {
  const user = state.user;
  if (!user) return;
  els.name.textContent = user.full_name;
  els.roleLabel.textContent = user.role_label;
  els.role.textContent = user.role_label;
  els.initials.textContent = initials(user.full_name);
  els.footer.textContent = `${user.email} · ${state.capabilities ? "servicio en línea" : "servicio parcial"}`;
}

function initials(name) {
  return String(name || "?")
    .split(/\s+/)
    .slice(0, 2)
    .map((part) => part[0]?.toUpperCase() || "")
    .join("");
}

function wireLogin() {
  const form = document.getElementById("login-form");
  const errorBox = document.getElementById("login-error");
  const submit = document.getElementById("login-submit");
  const reveal = form.querySelector("[data-reveal]");

  reveal?.addEventListener("click", () => {
    const input = form.querySelector("[name='password']");
    const show = input.type === "password";
    input.type = show ? "text" : "password";
    reveal.textContent = show ? "Ocultar" : "Ver";
    reveal.setAttribute("aria-label", show ? "Ocultar contraseña" : "Mostrar contraseña");
  });

  form.addEventListener("submit", async (event) => {
    event.preventDefault();
    errorBox.hidden = true;
    const data = new FormData(form);
    const email = String(data.get("email") || "").trim();
    const password = String(data.get("password") || "");
    const otp = String(data.get("otp") || "").trim();
    if (!email || !password) {
      errorBox.textContent = "Completa correo y contraseña.";
      errorBox.hidden = false;
      return;
    }
    setBusy(submit, true);
    try {
      const session = await api.login(email, password, otp);
      form.reset();
      await startSession(session.user);
      if (location.hash === "" || location.hash === "#/") {
        location.hash = "#/dashboard";
      } else {
        route();
      }
    } catch (error) {
      errorBox.textContent = error.message;
      errorBox.hidden = false;
    } finally {
      setBusy(submit, false);
    }
  });
}

/* -------------------------------------------------------------------- nav */
function buildNav() {
  const allowed = Object.entries(ROUTES).filter(([, route]) =>
    hasPermission(state.user, route.permission),
  );
  const groups = new Map();
  allowed.forEach(([key, route]) => {
    if (!groups.has(route.group)) groups.set(route.group, []);
    groups.get(route.group).push([key, route]);
  });

  els.nav.innerHTML = [...groups.entries()]
    .map(
      ([group, items]) => `
        <p class="nav__group">${esc(group)}</p>
        ${items
          .map(
            ([key, route]) => `
            <a class="nav__link" href="#/${key}" data-route="${key}">
              ${icon(route.icon)}
              <span>${esc(route.title)}</span>
            </a>
          `,
          )
          .join("")}
      `,
    )
    .join("");
}

function markActive(routeKey) {
  els.nav.querySelectorAll(".nav__link").forEach((link) => {
    link.classList.toggle("is-active", link.dataset.route === routeKey);
  });
}

/* ----------------------------------------------------------------- router */
function currentRouteKey() {
  const raw = location.hash.replace(/^#\/?/, "");
  const key = raw.split("?")[0] || "dashboard";
  return ROUTES[key] ? key : "dashboard";
}

let routeInFlight = false;
let routeAgain = false;

async function route() {
  if (!state.user) return;
  if (routeInFlight) {
    // Hay una vista pintando: al terminar se repinta la ruta vigente.
    routeAgain = true;
    return;
  }
  routeInFlight = true;
  try {
    do {
      routeAgain = false;
      await renderRoute();
    } while (routeAgain);
  } finally {
    routeInFlight = false;
  }
}

async function renderRoute() {
  const key = currentRouteKey();
  const routeDef = ROUTES[key];
  if (!hasPermission(state.user, routeDef.permission)) {
    toast("Tu rol no tiene acceso a esa sección.", "warn");
    if (state.current !== "dashboard" && hasPermission(state.user, PERMISSIONS.dashboardRead)) {
      location.hash = "#/dashboard";
      return;
    }
  }
  state.current = key;
  markActive(key);
  window.closeSidebarInApp?.();
  document.title = `${routeDef.title} · Antifraude`;
  window.dispatchEvent(new CustomEvent("bi:teardown"));
  els.view.innerHTML = "";
  els.view.focus({ preventScroll: true });
  try {
    await routeDef.render(els.view, context);
  } catch (error) {
    els.view.innerHTML = `<div class="card"><div class="card__body"><p class="form-error">${esc(
      error.message,
    )}</p></div></div>`;
    toast(error.message, "error");
  }
}

const context = {
  state,
  navigate(hash) {
    if (location.hash === hash) route();
    else location.hash = hash;
  },
  openCase(caseId) {
    if (!hasPermission(state.user, PERMISSIONS.casesRead)) {
      toast("Tu rol no puede consultar casos.", "warn");
      return;
    }
    openCaseDetail(caseId, context, () => route());
  },
  refreshUser: async () => {
    try {
      state.user = await api.me();
      paintUser();
      buildNav();
    } catch {
      /* la sesión expiró: el manejador global redirige */
    }
  },
};

/* ------------------------------------------------------------------ tema */
const THEME_KEY = "antifraude:theme";

function currentTheme() {
  const stored = localStorage.getItem(THEME_KEY);
  if (stored === "light" || stored === "dark") return stored;
  return window.matchMedia?.("(prefers-color-scheme: dark)").matches ? "dark" : "light";
}

function applyTheme(theme, { notify = true } = {}) {
  document.documentElement.dataset.theme = theme;
  localStorage.setItem(THEME_KEY, theme);
  document.querySelectorAll("[data-theme-icon]").forEach((node) => {
    node.textContent = theme === "dark" ? "☀" : "☾";
  });
  document
    .querySelectorAll("#theme-toggle")
    .forEach((node) => node.setAttribute("aria-pressed", String(theme === "dark")));
  if (notify) window.dispatchEvent(new CustomEvent("theme:change", { detail: { theme } }));
}

applyTheme(currentTheme(), { notify: false });

/* ------------------------------------------------------------------ shell */
function wireShell() {
  const toggle = document.getElementById("menu-toggle");
  const themeToggle = document.getElementById("theme-toggle");
  const closeBtn = document.getElementById("sidebar-close");
  const scrim = els.scrim;
  const search = document.getElementById("global-search");
  const userMenu = els.userMenu;
  const dropdown = els.dropdown;

  const openSidebar = () => {
    els.sidebar.classList.add("is-open");
    scrim.hidden = false;
  };
  const closeSidebar = () => {
    els.sidebar.classList.remove("is-open");
    scrim.hidden = true;
  };
  window.closeSidebarInApp = closeSidebar;

  toggle?.addEventListener("click", openSidebar);
  closeBtn?.addEventListener("click", closeSidebar);
  scrim?.addEventListener("click", closeSidebar);

  themeToggle?.addEventListener("click", () => {
    applyTheme(currentTheme() === "dark" ? "light" : "dark");
  });

  const submitSearch = () => {
    const value = search.querySelector("input").value.trim();
    if (!value) return;
    if (!hasPermission(state.user, PERMISSIONS.casesRead)) {
      toast("Tu rol no puede consultar casos.", "warn");
      return;
    }
    sessionStorage.setItem("antifraude:search", value);
    context.navigate("#/cases");
  };
  search?.addEventListener("submit", (event) => {
    event.preventDefault();
    submitSearch();
  });

  userMenu?.addEventListener("click", () => {
    const open = dropdown.hidden;
    dropdown.hidden = !open;
    userMenu.setAttribute("aria-expanded", String(open));
  });

  dropdown?.addEventListener("click", async (event) => {
    const action = event.target.closest("[data-action]")?.dataset.action;
    if (!action) return;
    dropdown.hidden = true;
    userMenu.setAttribute("aria-expanded", "false");
    if (action === "password") openPasswordModal(false);
    if (action === "mfa") openMfaModal();
    if (action === "logout") await logout();
  });

  document.addEventListener("click", (event) => {
    if (!dropdown || dropdown.hidden) return;
    if (userMenu?.contains(event.target) || dropdown.contains(event.target)) return;
    dropdown.hidden = true;
    userMenu?.setAttribute("aria-expanded", "false");
  });

  const closeAlerts = () => {
    if (!els.alertsMenu) return;
    els.alertsMenu.hidden = true;
    els.alertsToggle?.setAttribute("aria-expanded", "false");
  };
  els.alertsToggle?.addEventListener("click", () => {
    const open = els.alertsMenu.hidden;
    els.alertsMenu.hidden = !open;
    els.alertsToggle.setAttribute("aria-expanded", String(open));
    if (open) void loadAlerts();
  });
  els.alertsMenu?.addEventListener("click", (event) => {
    const action = event.target.closest("[data-alert-action]")?.dataset.alertAction;
    if (!action) return;
    closeAlerts();
    context.navigate(action);
  });
  document.addEventListener("click", (event) => {
    if (!els.alertsMenu || els.alertsMenu.hidden) return;
    if (els.alertsToggle?.contains(event.target) || els.alertsMenu.contains(event.target)) return;
    closeAlerts();
  });

  document.querySelectorAll("[data-action='password']").forEach((button) => {
    if (button.closest("#user-dropdown")) return;
    button.addEventListener("click", () => openPasswordModal(false));
  });

  wireAssistant();
  wirePalette();

  window.addEventListener("hashchange", route);
  window.addEventListener("api:unauthorized", () => {
    if (!state.user) return;
    state.user = null;
    toast("La sesión expiró. Ingresa nuevamente.", "warn");
    showLogin();
  });

  window.addEventListener("keydown", (event) => {
    if ((event.ctrlKey || event.metaKey) && event.key.toLowerCase() === "k") {
      event.preventDefault();
      togglePalette();
      return;
    }
    if (event.key === "Escape") {
      dropdown.hidden = true;
      userMenu?.setAttribute("aria-expanded", "false");
      if (els.palette && !els.palette.hidden) closePalette();
      if (els.assistant && !els.assistant.hidden) toggleAssistant(false);
      closeAlerts();
      closeSidebar();
    }
    if (event.key === "/" && document.activeElement?.tagName !== "INPUT") {
      const input = search?.querySelector("input");
      if (input && !els.app.hidden) {
        event.preventDefault();
        input.focus();
      }
    }
  });
}

async function logout() {
  try {
    await api.logout();
  } catch {
    /* la sesión pudo expirar antes */
  }
  state.user = null;
  state.current = null;
  sessionStorage.removeItem("antifraude:search");
  showLogin();
  toast("Sesión cerrada.", "ok");
}

/* ------------------------------------------------------------- asistente */
const ASSISTANT_PROMPTS = [
  "¿Por qué este caso tiene esta prioridad?",
  "¿Qué significan el score y el umbral?",
  "¿Qué debo revisar primero?",
  "Resume la evidencia del caso",
];

function wireAssistant() {
  if (!els.assistant || !els.assistantToggle) return;
  els.assistantToggle.addEventListener("click", () => toggleAssistant());
  els.assistantClose?.addEventListener("click", () => toggleAssistant(false));
  els.assistantForm?.addEventListener("submit", submitAssistantMessage);
  state.voiceEnabled = voicePreference();
  refreshSpeechVoices();
  updateVoiceButton();
  els.assistantVoice?.addEventListener("click", () => {
    state.voiceEnabled = !state.voiceEnabled;
    saveVoicePreference(state.voiceEnabled);
    updateVoiceButton();
    if (state.voiceEnabled) {
      speakAssistant("Voz local activada.");
    } else {
      stopSpeaking();
    }
  });
  els.assistantSuggestions?.addEventListener("click", (event) => {
    const button = event.target.closest("[data-suggestion]");
    if (!button) return;
    const input = els.assistantForm.querySelector("input");
    input.value = button.textContent;
    els.assistantForm.requestSubmit();
  });
  els.assistantLog?.addEventListener("click", (event) => {
    const button = event.target.closest("[data-feedback]");
    if (!button) return;
    const index = Number(button.closest("[data-message-index]")?.dataset.messageIndex);
    const message = state.assistantHistory[index];
    if (!message) return;
    message.feedback =
      message.feedback === button.dataset.feedback ? null : button.dataset.feedback;
    saveAssistantHistory();
    renderAssistantLog();
  });
  els.assistant.addEventListener("keydown", (event) => {
    if (event.key !== "Escape") return;
    // Cierra solo el asistente, no el modal del caso que queda detrás.
    event.stopPropagation();
    toggleAssistant(false);
  });
  window.addEventListener("case:context", (event) => {
    state.assistantCase = event.detail?.caseId || null;
    if (els.assistantContext) {
      els.assistantContext.textContent = state.assistantCase
        ? `Caso ${state.assistantCase}`
        : "Sin caso abierto";
    }
    loadAssistantHistory();
    if (els.assistant && !els.assistant.hidden) void refreshAssistantMenu();
  });
  renderAssistantSuggestions();
  loadAssistantHistory();
}

function toggleAssistant(force) {
  if (!els.assistant) return;
  const open = force ?? els.assistant.hidden;
  els.assistant.hidden = !open;
  els.assistantToggle?.setAttribute("aria-expanded", String(open));
  if (open) {
    loadAssistantHistory();
    void refreshAssistantMenu();
    els.assistantForm?.querySelector("input")?.focus();
  } else {
    stopSpeaking();
  }
}

async function refreshAssistantMenu() {
  if (!state.user) return;
  try {
    const result = await api.aiRun({
      capability: "review_menu",
      caseId: state.assistantCase,
      screen: state.current,
    });
    renderAssistantSuggestions(result.details?.suggestions, result.details?.menu);
  } catch {
    /* se conserva el menú por defecto */
  }
}

/* ------------------------------------------------------ voz y avatar local */
const VOICE_KEY = "antifraude:assistant:voice";
let speechVoices = [];
let pendingSpeech = null;
let waitingForVoices = false;

function voicePreference() {
  try {
    return localStorage.getItem(VOICE_KEY) === "1";
  } catch {
    return false;
  }
}

function saveVoicePreference(value) {
  try {
    localStorage.setItem(VOICE_KEY, value ? "1" : "0");
  } catch {
    /* sin almacenamiento: vale solo para esta sesión */
  }
}

function updateVoiceButton() {
  if (!els.assistantVoice) return;
  els.assistantVoice.setAttribute("aria-pressed", String(state.voiceEnabled));
  els.assistantVoice.setAttribute(
    "aria-label",
    state.voiceEnabled ? "Desactivar voz local" : "Activar voz local",
  );
  els.assistantVoice.classList.toggle("is-active", state.voiceEnabled);
}

function refreshSpeechVoices() {
  speechVoices = window.speechSynthesis?.getVoices?.() || [];
}

function localVoice() {
  if (!speechVoices.length) refreshSpeechVoices();
  // Solo voces instaladas en el equipo: nunca se envía el texto a la nube.
  const voices = speechVoices.filter((voice) => voice.localService);
  return (
    voices.find((voice) => String(voice.lang).toLowerCase().startsWith("es")) ||
    voices[0] ||
    null
  );
}

function retryWhenVoicesArrive(text) {
  pendingSpeech = text;
  if (waitingForVoices) return;
  waitingForVoices = true;
  window.speechSynthesis?.addEventListener?.(
    "voiceschanged",
    () => {
      waitingForVoices = false;
      refreshSpeechVoices();
      const pending = pendingSpeech;
      pendingSpeech = null;
      if (pending) speakAssistant(pending);
    },
    { once: true },
  );
  toast("Cargando las voces del sistema; reintenta en un momento.", "info");
}

function speakAssistant(text) {
  if (!state.voiceEnabled || !text) return;
  const synth = window.speechSynthesis;
  if (!synth || typeof window.SpeechSynthesisUtterance !== "function") {
    toast("Este navegador no ofrece síntesis de voz.", "warn");
    return;
  }
  const voice = localVoice();
  if (!voice) {
    retryWhenVoicesArrive(text);
    return;
  }
  pendingSpeech = null;
  synth.cancel();
  const utterance = new SpeechSynthesisUtterance(text);
  utterance.voice = voice;
  utterance.lang = voice.lang || "es-CO";
  utterance.rate = 1;
  utterance.onstart = () => setAssistantAvatar("speaking");
  utterance.onend = () => setAssistantAvatar("idle");
  utterance.onerror = () => setAssistantAvatar("idle");
  synth.speak(utterance);
}

function stopSpeaking() {
  pendingSpeech = null;
  try {
    window.speechSynthesis?.cancel();
  } catch {
    /* navegador sin soporte */
  }
  setAssistantAvatar("idle");
}

function setAssistantAvatar(value) {
  els.assistantAvatar?.setAttribute("data-state", value);
}

function assistantKey() {
  return `antifraude:assistant:${state.assistantCase || "global"}`;
}

function loadAssistantHistory() {
  try {
    const raw = sessionStorage.getItem(assistantKey());
    state.assistantHistory = raw ? JSON.parse(raw) : [];
  } catch {
    state.assistantHistory = [];
  }
  renderAssistantLog();
}

function saveAssistantHistory() {
  try {
    sessionStorage.setItem(
      assistantKey(),
      JSON.stringify(state.assistantHistory.slice(-40)),
    );
  } catch {
    /* almacenamiento no disponible: el chat sigue en memoria */
  }
}

function renderAssistantLog() {
  if (!els.assistantLog) return;
  els.assistantLog.innerHTML = state.assistantHistory.length
    ? state.assistantHistory
        .map((message, index) => assistantMessageHtml(message, index))
        .join("")
    : `<p class="assistant__empty">Pregunta por el score, la prioridad, los metadatos o los pasos de revisión.</p>`;
  els.assistantLog.scrollTop = els.assistantLog.scrollHeight;
}

function assistantMessageHtml(message, index) {
  const citations = message.citations || [];
  const sources = message.sources || [];
  const isUser = message.role === "user";
  return `
    <div class="assistant__msg assistant__msg--${isUser ? "user" : "bot"}${
      message.typing ? " is-typing" : ""
    }" data-message-index="${index}">
      <p>${esc(message.text)}</p>
      ${
        citations.length
          ? `<p class="assistant__cites">${citations
              .map((citation) => `<span>${esc(citation)}</span>`)
              .join("")}</p>`
          : ""
      }
      ${
        sources.length
          ? `<p class="assistant__sources">${sources
              .map((source) => {
                const url = /^https?:\/\//i.test(source.url || "") ? source.url : "#";
                return `<a href="${esc(url)}" target="_blank" rel="noopener noreferrer">${esc(
                  source.label,
                )}</a>`;
              })
              .join("")}</p>`
          : ""
      }
      ${
        isUser || message.typing
          ? ""
          : `<p class="assistant__feedback">
               <button type="button" data-feedback="up" aria-label="Respuesta útil" aria-pressed="${
                 message.feedback === "up"
               }">👍</button>
               <button type="button" data-feedback="down" aria-label="Respuesta no útil" aria-pressed="${
                 message.feedback === "down"
               }">👎</button>
             </p>`
      }
    </div>`;
}

function renderAssistantSuggestions(items, menu) {
  if (!els.assistantSuggestions) return;
  const groups =
    menu && Object.keys(menu).length
      ? menu
      : { Sugerencias: items || ASSISTANT_PROMPTS };
  els.assistantSuggestions.innerHTML = Object.entries(groups)
    .map(
      ([label, options]) => `
        <div class="assistant__menu-group">
          <span class="assistant__menu-label">${esc(label)}</span>
          <div class="assistant__menu-options">
            ${(options || [])
              .map((text) => `<button type="button" data-suggestion>${esc(text)}</button>`)
              .join("")}
          </div>
        </div>`,
    )
    .join("");
}

async function submitAssistantMessage(event) {
  event.preventDefault();
  const input = els.assistantForm.querySelector("input");
  const message = input.value.trim();
  if (!message) return;
  input.value = "";
  state.assistantHistory.push({ role: "user", text: message });
  state.assistantHistory.push({
    role: "bot",
    text: "Analizando el contexto…",
    typing: true,
  });
  renderAssistantLog();
  setAssistantAvatar("thinking");
  const button = els.assistantForm.querySelector("button[type='submit']");
  setBusy(button, true);
  const removeTyping = () => {
    if (state.assistantHistory.at(-1)?.typing) state.assistantHistory.pop();
  };
  try {
    const result = await api.aiRun({
      capability: "review_chat",
      caseId: state.assistantCase,
      question: message,
      screen: state.current,
    });
    removeTyping();
    state.assistantHistory.push({
      role: "bot",
      text: result.text,
      citations: result.citations || [],
      sources: result.details?.sources || [],
    });
    renderAssistantSuggestions(result.details?.suggestions, result.details?.menu);
    setAssistantAvatar("idle");
    speakAssistant(result.text);
  } catch (error) {
    removeTyping();
    setAssistantAvatar("idle");
    state.assistantHistory.push({ role: "bot", text: error.message });
  } finally {
    saveAssistantHistory();
    renderAssistantLog();
    setBusy(button, false);
  }
}

/* ----------------------------------------------------------------- alertas */
async function loadAlerts() {
  if (!state.user || !els.alertsMenu) return;
  try {
    renderAlerts(await api.alerts());
  } catch {
    /* el cliente HTTP ya avisa si la sesión expiró */
  }
}

function renderAlerts(data) {
  const alerts = data.alerts || [];
  const total = Number(data.total) || 0;
  if (els.alertsCount) {
    els.alertsCount.textContent = total > 99 ? "99+" : String(total);
    els.alertsCount.hidden = total === 0;
  }
  els.alertsToggle?.setAttribute("aria-label", `Alertas operativas (${total})`);
  if (!alerts.length) {
    els.alertsMenu.innerHTML = '<p class="alerts__empty">Sin alertas pendientes.</p>';
    return;
  }
  els.alertsMenu.innerHTML = `
    <div class="alerts__head"><span>Alertas operativas</span><span>${total}</span></div>
    ${alerts
      .map(
        (alert) => `
        <button class="alert-item" type="button" role="menuitem" ${
          alert.action ? `data-alert-action="${esc(alert.action)}"` : ""
        }>
          <span class="alert-item__title">
            <i class="alert-dot alert-dot--${esc(alert.severity)}"></i>
            ${esc(alert.title)} <span class="muted">(${Number(alert.count) || 0})</span>
          </span>
          <span class="alert-item__detail">${esc(alert.detail)}</span>
          ${
            (alert.case_ids || []).length
              ? `<span class="alert-item__cases">${alert.case_ids
                  .map((id) => `<span class="alert-item__case">${esc(id)}</span>`)
                  .join("")}</span>`
              : ""
          }
        </button>`,
      )
      .join("")}
  `;
}

/* ----------------------------------------------------- paleta de comandos */
function wirePalette() {
  if (!els.palette || !els.paletteInput) return;
  els.paletteInput.addEventListener("input", () => {
    state.paletteIndex = 0;
    renderPalette();
  });
  els.paletteInput.addEventListener("keydown", (event) => {
    if (event.key === "ArrowDown") {
      event.preventDefault();
      movePalette(1);
    }
    if (event.key === "ArrowUp") {
      event.preventDefault();
      movePalette(-1);
    }
    if (event.key === "Enter") {
      event.preventDefault();
      runPaletteCommand();
    }
    if (event.key === "Escape") {
      event.preventDefault();
      event.stopPropagation();
      closePalette();
    }
  });
  els.paletteList?.addEventListener("click", (event) => {
    const item = event.target.closest("[data-palette-index]");
    if (!item) return;
    state.paletteIndex = Number(item.dataset.paletteIndex);
    runPaletteCommand();
  });
  els.palette.querySelectorAll("[data-palette-close]").forEach((node) => {
    node.addEventListener("click", closePalette);
  });
  els.paletteMic?.addEventListener("click", () =>
    dictate({
      onText: runVoiceCommand,
      onState: (active) => {
        els.paletteMic?.classList.toggle("is-active", active);
        els.paletteMic?.setAttribute("aria-pressed", String(active));
      },
    }),
  );
}

function togglePalette() {
  if (!els.palette) return;
  if (els.palette.hidden) {
    openPalette();
  } else {
    closePalette();
  }
}

function openPalette() {
  if (!els.palette || !state.user) return;
  els.palette.hidden = false;
  els.paletteInput.value = "";
  state.paletteIndex = 0;
  renderPalette();
  els.paletteInput.focus();
}

function closePalette() {
  if (els.palette) els.palette.hidden = true;
}

function movePalette(step) {
  const total = state.paletteMatches.length;
  if (!total) return;
  state.paletteIndex = (state.paletteIndex + step + total) % total;
  renderPalette();
}

function renderPalette() {
  state.paletteMatches = paletteCommands(els.paletteInput?.value || "");
  if (state.paletteIndex >= state.paletteMatches.length) {
    state.paletteIndex = Math.max(0, state.paletteMatches.length - 1);
  }
  if (!els.paletteList) return;
  els.paletteList.innerHTML = state.paletteMatches.length
    ? state.paletteMatches
        .map(
          (command, index) => `
          <li
            id="palette-option-${index}"
            class="palette__item${index === state.paletteIndex ? " is-active" : ""}"
            role="option"
            aria-selected="${index === state.paletteIndex}"
            data-palette-index="${index}"
          >
            <span class="palette__group">${esc(command.group)}</span>
            <span class="palette__label">${esc(command.label)}</span>
            ${command.hint ? `<span class="palette__hint">${esc(command.hint)}</span>` : ""}
          </li>`,
        )
        .join("")
    : '<li class="palette__empty">Sin resultados</li>';
  els.paletteInput?.setAttribute(
    "aria-activedescendant",
    state.paletteMatches.length ? `palette-option-${state.paletteIndex}` : "",
  );
}

function paletteCommands(query) {
  if (!state.user) return [];
  const commands = [];
  Object.entries(ROUTES).forEach(([key, route]) => {
    if (!hasPermission(state.user, route.permission)) return;
    commands.push({
      group: "Ir a",
      label: route.title,
      hint: route.group,
      safe: true,
      run: () => context.navigate(`#/${key}`),
    });
  });
  commands.push(
    {
      group: "Asistente",
      label: "Abrir el asistente de revisión",
      hint: "✦",
      safe: true,
      run: () => toggleAssistant(true),
    },
    {
      group: "Tema",
      label: "Cambiar entre tema claro y oscuro",
      hint: "☾",
      safe: true,
      run: () => applyTheme(currentTheme() === "dark" ? "light" : "dark"),
    },
    {
      group: "Alertas",
      label: "Actualizar alertas operativas",
      hint: "🔔",
      safe: true,
      run: () => {
        void loadAlerts();
        toast("Alertas actualizadas.", "ok");
      },
    },
    {
      group: "Sesión",
      label: "Cerrar sesión",
      hint: "Salir",
      run: () => void logout(),
    },
  );
  if (state.assistantCase) {
    commands.push(
      {
        group: "Caso abierto",
        label: "¿Por qué este caso tiene esta prioridad?",
        hint: state.assistantCase,
        safe: true,
        run: () => askAssistant("¿Por qué este caso tiene esta prioridad?"),
      },
      {
        group: "Caso abierto",
        label: "Resumir la evidencia del caso",
        hint: state.assistantCase,
        safe: true,
        run: () => askAssistant("Resume la evidencia del caso"),
      },
    );
  }
  const clean = (query || "").trim();
  if (clean) {
    const caseId = /(C-\d{8}-[A-Z0-9]{4,})/i.exec(clean)?.[1] || null;
    if (caseId) {
      commands.unshift({
        group: "Casos",
        label: `Buscar el caso ${caseId.toUpperCase()}`,
        hint: "Enter",
        safe: true,
        run: () => {
          sessionStorage.setItem("antifraude:search", caseId);
          context.navigate("#/cases");
        },
      });
    }
    commands.push({
      group: "Asistente",
      label: `Preguntar: “${clean}”`,
      hint: "Enter",
      run: () => askAssistant(clean),
    });
  }
  if (!clean) return commands.slice(0, 10);
  const tokens = _commandTokens(clean);
  if (!tokens.length) {
    const normalized = clean.toLowerCase();
    return commands
      .filter((command) =>
        `${command.group} ${command.label} ${command.hint || ""}`.toLowerCase().includes(normalized),
      )
      .slice(0, 10);
  }
  return commands
    .map((command, order) => ({ command, order, score: _commandScore(command, tokens) }))
    .filter((entry) => entry.score > 0)
    .sort((a, b) => b.score - a.score || a.order - b.order)
    .map((entry) => entry.command)
    .slice(0, 10);
}

const _COMMAND_STOPWORDS = new Set([
  "abre",
  "abrir",
  "busca",
  "buscar",
  "como",
  "con",
  "cual",
  "dame",
  "de",
  "del",
  "el",
  "en",
  "es",
  "esa",
  "ese",
  "eso",
  "ir",
  "la",
  "las",
  "los",
  "me",
  "muestra",
  "mostrar",
  "o",
  "para",
  "por",
  "que",
  "quiero",
  "un",
  "una",
  "ve",
  "y",
  "ya",
]);

function _commandTokens(text) {
  const normalized = text
    .toLowerCase()
    .normalize("NFD")
    .replace(/[\u0300-\u036f]/g, "");
  return normalized
    .split(/[^a-z0-9]+/)
    .filter((token) => token.length > 2 && !_COMMAND_STOPWORDS.has(token));
}

function _commandScore(command, tokens) {
  const haystack = `${command.group} ${command.label} ${command.hint || ""}`
    .toLowerCase()
    .normalize("NFD")
    .replace(/[\u0300-\u036f]/g, "");
  return tokens.reduce((total, token) => total + (haystack.includes(token) ? 1 : 0), 0);
}

function runPaletteCommand() {
  const command = state.paletteMatches[state.paletteIndex];
  if (!command) return;
  closePalette();
  command.run();
}

function askAssistant(question) {
  toggleAssistant(true);
  const input = els.assistantForm?.querySelector("input");
  if (!input) return;
  input.value = question;
  els.assistantForm.requestSubmit();
}

/* ----------------------------------------------------------- dictado por voz */
function runVoiceCommand(text) {
  els.paletteInput.value = text;
  state.paletteIndex = 0;
  renderPalette();
  const command = state.paletteMatches[0];
  if (command?.safe) {
    runPaletteCommand();
    return;
  }
  els.paletteInput.focus();
  toast("Pulsa Enter para ejecutar lo dictado.", "info");
}

/* --------------------------------------------------------------- password */
function openPasswordModal(forced) {
  const form = document.createElement("form");
  form.innerHTML = `
    <label class="field">
      <span class="field__label">Contraseña actual</span>
      <input class="input" name="current" type="password" autocomplete="current-password" required />
    </label>
    <label class="field" style="margin-top:12px">
      <span class="field__label">Nueva contraseña</span>
      <input class="input" name="next" type="password" autocomplete="new-password" required minlength="10" />
      <small class="muted">Mínimo 10 caracteres, con al menos una letra y un número.</small>
    </label>
    <label class="field" style="margin-top:12px">
      <span class="field__label">Repetir nueva contraseña</span>
      <input class="input" name="repeat" type="password" autocomplete="new-password" required minlength="10" />
    </label>
    <p class="form-error" data-error hidden></p>
    ${
      forced
        ? '<p class="muted" style="font-size:12px;margin-top:12px">Debes cambiar la contraseña temporal antes de operar.</p>'
        : ""
    }
  `;

  const dialog = openModal({
    title: "Cambiar contraseña",
    subtitle: forced ? "Primer ingreso" : "Seguridad de la cuenta",
    body: form,
    dismissible: !forced,
    footer: `
      ${
        forced
          ? '<button class="btn btn--ghost" data-force-logout type="button">Cerrar sesión</button>'
          : '<button class="btn" data-cancel type="button">Cancelar</button>'
      }
      <button class="btn btn--primary" data-save type="button">Actualizar contraseña</button>
    `,
  });

  const errorBox = form.querySelector("[data-error]");
  const close = () => dialog.close();
  dialog.element.querySelector("[data-cancel]")?.addEventListener("click", close);
  dialog.element.querySelector("[data-force-logout]")?.addEventListener("click", () => {
    dialog.close();
    void logout();
  });
  dialog.element.querySelector("[data-save]").addEventListener("click", async (event) => {
    const button = event.currentTarget;
    const values = new FormData(form);
    const current = String(values.get("current") || "");
    const next = String(values.get("next") || "");
    const repeat = String(values.get("repeat") || "");

    if (!current || !next) {
      errorBox.textContent = "Completa todos los campos.";
      errorBox.hidden = false;
      return;
    }
    if (next !== repeat) {
      errorBox.textContent = "La nueva contraseña no coincide.";
      errorBox.hidden = false;
      return;
    }
    if (next.length < 10 || !/[A-Za-z]/.test(next) || !/\d/.test(next)) {
      errorBox.textContent =
        "La contraseña debe tener al menos 10 caracteres, una letra y un número.";
      errorBox.hidden = false;
      return;
    }

    setBusy(button, true);
    try {
      await api.changePassword(current, next);
      state.user.must_change_password = false;
      els.banner.hidden = true;
      toast("Contraseña actualizada.", "ok");
      dialog.close();
      await context.refreshUser();
    } catch (error) {
      errorBox.textContent = error.message;
      errorBox.hidden = false;
      setBusy(button, false);
    }
  });
}

/* --------------------------------------------------------------------- MFA */
function openMfaModal() {
  const enabled = Boolean(state.user?.mfa_enabled);
  const body = document.createElement("div");
  body.innerHTML = enabled
    ? `
      <p class="muted" style="font-size:12.5px;margin-bottom:12px">
        MFA está activo. Para desactivarlo confirma tu contraseña y un código del
        autenticador (o uno de recuperación).
      </p>
      <label class="field">
        <span class="field__label">Contraseña actual</span>
        <input class="input" name="password" type="password" autocomplete="current-password" required />
      </label>
      <label class="field" style="margin-top:12px">
        <span class="field__label">Código MFA</span>
        <input class="input" name="code" inputmode="numeric" autocomplete="one-time-code" required />
      </label>
      <p class="form-error" data-error hidden></p>
    `
    : `
      <p class="muted" style="font-size:12.5px;margin-bottom:12px">
        Agrega un segundo factor con cualquier aplicación autenticadora
        (Google Authenticator, Authy, 1Password…).
      </p>
      <div data-setup hidden>
        <p class="field__label">Secreto</p>
        <code data-secret style="display:block;padding:8px;background:var(--surface-2);border-radius:6px;overflow-wrap:anywhere"></code>
        <p class="field__label" style="margin-top:10px">URI otpauth</p>
        <code data-uri style="display:block;font-size:11px;overflow-wrap:anywhere"></code>
        <label class="field" style="margin-top:12px">
          <span class="field__label">Código de 6 dígitos</span>
          <input class="input" name="code" inputmode="numeric" autocomplete="one-time-code" maxlength="6" />
        </label>
      </div>
      <div data-recovery hidden>
        <p class="field__label">Guarda estos códigos de recuperación (solo se muestran una vez):</p>
        <pre data-codes style="white-space:pre-wrap;padding:10px;background:var(--surface-2);border-radius:6px"></pre>
      </div>
      <p class="form-error" data-error hidden></p>
    `;

  const dialog = openModal({
    title: "Autenticación en dos pasos",
    subtitle: enabled ? "MFA activo" : "MFA inactivo",
    body,
    footer: enabled
      ? '<button class="btn" data-cancel type="button">Cancelar</button><button class="btn btn--warn" data-disable type="button">Desactivar</button>'
      : '<button class="btn" data-cancel type="button">Cancelar</button><button class="btn btn--primary" data-start type="button">Generar secreto</button><button class="btn btn--primary" data-enable type="button" hidden>Confirmar</button>',
  });
  const errorBox = body.querySelector("[data-error]");
  const fail = (message) => {
    errorBox.textContent = message;
    errorBox.hidden = false;
  };
  dialog.element.querySelector("[data-cancel]").addEventListener("click", dialog.close);

  if (enabled) {
    dialog.element.querySelector("[data-disable]").addEventListener("click", async (event) => {
      const button = event.currentTarget;
      const password = body.querySelector("input[name='password']").value;
      const code = body.querySelector("input[name='code']").value.trim();
      if (!password || !code) {
        fail("Completa contraseña y código.");
        return;
      }
      setBusy(button, true);
      try {
        await api.mfaDisable(password, code);
        state.user.mfa_enabled = false;
        toast("Autenticación en dos pasos desactivada.", "ok");
        dialog.close();
        await context.refreshUser();
      } catch (error) {
        fail(error.message);
        setBusy(button, false);
      }
    });
    return;
  }

  const start = dialog.element.querySelector("[data-start]");
  const enable = dialog.element.querySelector("[data-enable]");
  const setup = body.querySelector("[data-setup]");
  const recovery = body.querySelector("[data-recovery]");
  start.addEventListener("click", async () => {
    setBusy(start, true);
    try {
      const result = await api.mfaSetup();
      body.querySelector("[data-secret]").textContent = result.secret;
      body.querySelector("[data-uri]").textContent = result.otpauth_url;
      setup.hidden = false;
      start.hidden = true;
      enable.hidden = false;
      body.querySelector("input[name='code']").focus();
    } catch (error) {
      fail(error.message);
      setBusy(start, false);
    }
  });
  enable.addEventListener("click", async () => {
    const code = body.querySelector("input[name='code']").value.trim();
    if (!code) {
      fail("Escribe el código del autenticador.");
      return;
    }
    setBusy(enable, true);
    try {
      const result = await api.mfaEnable(code);
      setup.hidden = true;
      enable.hidden = true;
      recovery.hidden = false;
      body.querySelector("[data-codes]").textContent = result.recovery_codes.join("\n");
      state.user.mfa_enabled = true;
      toast("Autenticación en dos pasos activada.", "ok");
      await context.refreshUser();
    } catch (error) {
      fail(error.message);
      setBusy(enable, false);
    }
  });
}

/* -------------------------------------------------------- búsqueda global */
const globalSearch = document.getElementById("global-search");
if (globalSearch) {
  globalSearch.querySelector("input")?.addEventListener("input", () => {
    const value = globalSearch.querySelector("input").value.trim();
    if (value) sessionStorage.setItem("antifraude:search", value);
  });
}

/* ------------------------------------------------------------ ortografía */
let spellingFrame = 0;
const spellingObserver = new MutationObserver(() => {
  if (spellingFrame) return;
  spellingFrame = requestAnimationFrame(() => {
    spellingFrame = 0;
    attachSpelling(document);
  });
});
spellingObserver.observe(document.body, { childList: true, subtree: true });
attachSpelling(document);

/* --------------------------------------------------------------- arranque */
boot();
