/**
 * Punto de entrada de la SPA antifraude.
 * Enrutado por hash, sesión basada en cookie HttpOnly y vistas por rol.
 */

import { api, ApiError } from "./api.js";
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
  banner: document.getElementById("password-banner"),
  footer: document.getElementById("footer-meta"),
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

async function route() {
  if (!state.user) return;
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

  document.querySelectorAll("[data-action='password']").forEach((button) => {
    if (button.closest("#user-dropdown")) return;
    button.addEventListener("click", () => openPasswordModal(false));
  });

  window.addEventListener("hashchange", route);
  window.addEventListener("api:unauthorized", () => {
    if (!state.user) return;
    state.user = null;
    toast("La sesión expiró. Ingresa nuevamente.", "warn");
    showLogin();
  });

  window.addEventListener("keydown", (event) => {
    if (event.key === "Escape") {
      dropdown.hidden = true;
      userMenu?.setAttribute("aria-expanded", "false");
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
