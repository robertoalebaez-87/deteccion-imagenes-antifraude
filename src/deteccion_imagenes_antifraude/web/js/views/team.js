import { api } from "../api.js";
import {
  PERMISSIONS,
  emptyState,
  esc,
  fmtBytes,
  fmtDateTime,
  hasPermission,
  openModal,
  pageHeader,
  setBusy,
  skeletonTable,
  toast,
} from "../components.js";

const ROLE_LABELS = {
  admin: "Administrador",
  support: "Soporte TI",
  supervisor: "Supervisor",
  analyst: "Analista",
  auditor: "Auditor",
};

const ROLE_HELP = {
  admin: "Control total: usuarios, configuración y supervisión de la cadena de revisión.",
  support:
    "Ingesta: carga imágenes, crea casos y los asigna únicamente a analistas. No cierra casos ni valida decisiones.",
  supervisor:
    "Nivel 2: recibe las dudas del analista, clasifica, cierra el caso, ajusta prioridad y reasigna.",
  analyst:
    "Nivel 1: revisa la imagen asignada, clasifica (Real/Fake) y cierra o escala a supervisión con nota obligatoria.",
  auditor:
    "Autoridad final: revisa los casos cerrados y confirma el cierre definitivo o los devuelve con motivo.",
};

export async function renderTeam(host, ctx) {
  const canManage = hasPermission(ctx.state.user, PERMISSIONS.usersManage);

  host.innerHTML = pageHeader({
    eyebrow: "Equipo",
    title: "Usuarios y roles",
    subtitle:
      "El acceso se gobierna por rol y cada acción queda atribuida a una persona. Desactiva cuentas en lugar de compartir credenciales.",
    actions: canManage
      ? '<button class="btn btn--primary" type="button" data-action="new">Nuevo usuario</button>'
      : "",
  });

  if (!canManage) {
    host.insertAdjacentHTML(
      "beforeend",
      `<div class="card"><div class="card__body">${emptyState({
        title: "Acceso restringido",
        message:
          "Solo administración puede gestionar usuarios. Si necesitas un cambio de rol, contacta al administrador.",
      })}</div></div>`,
    );
    return;
  }

  const card = document.createElement("section");
  card.className = "card";
  card.innerHTML = `<div data-table>${skeletonTable(6)}</div>`;
  host.append(card);

  const tableHost = card.querySelector("[data-table]");

  const load = async () => {
    tableHost.innerHTML = skeletonTable(6);
    try {
      const users = await api.users.list();
      tableHost.innerHTML = `
        <div class="table-wrap">
          <table class="table">
            <thead>
              <tr>
                <th>Persona</th><th>Rol</th><th>Estado</th>
                <th>Último acceso</th><th>Creado</th><th></th>
              </tr>
            </thead>
            <tbody>${users.map((user) => userRow(user, ctx)).join("")}</tbody>
          </table>
        </div>
      `;
      tableHost.querySelectorAll("[data-edit]").forEach((button) => {
        button.addEventListener("click", () => {
          const user = users.find((item) => item.id === button.dataset.edit);
          if (user) openEditor(user, ctx, load);
        });
      });
    } catch (error) {
      tableHost.innerHTML = `<div class="card__body"><p class="form-error">${esc(
        error.message,
      )}</p></div>`;
      toast(error.message, "error");
    }
  };

  host.querySelector("[data-action='new']")?.addEventListener("click", () => {
    openCreate(ctx, load);
  });

  await load();
}

function userRow(user, ctx) {
  const isSelf = user.id === ctx.state.user.id;
  return `
    <tr>
      <td>
        <div style="display:flex;align-items:center;gap:10px">
          <span class="avatar" style="width:30px;height:30px;font-size:11px">${esc(
            initials(user.full_name),
          )}</span>
          <div style="display:grid;line-height:1.25">
            <strong style="font-size:13px">${esc(user.full_name)} ${
              isSelf ? '<span class="chip">tú</span>' : ""
            }</strong>
            <small class="muted" style="font-size:11.5px">${esc(user.email)}</small>
          </div>
        </div>
      </td>
      <td>
        <span class="badge badge--in_review" title="${esc(ROLE_HELP[user.role] || "")}">${
          esc(user.role_label || ROLE_LABELS[user.role] || user.role)
        }</span>
      </td>
      <td>
        ${
          user.is_active
            ? '<span class="badge badge--low"><span class="dot"></span>Activo</span>'
            : '<span class="badge badge--discarded"><span class="dot"></span>Inactivo</span>'
        }
        ${
          user.must_change_password
            ? '<small class="muted" style="display:block;font-size:10.5px;margin-top:2px">Cambio pendiente</small>'
            : ""
        }
      </td>
      <td class="muted" style="font-size:12px">${esc(
        user.last_login_at ? fmtDateTime(user.last_login_at) : "Nunca",
      )}</td>
      <td class="muted" style="font-size:12px">${esc(fmtDateTime(user.created_at))}</td>
      <td style="text-align:right">
        <button class="btn btn--sm" type="button" data-edit="${esc(user.id)}">Editar</button>
      </td>
    </tr>
  `;
}

function initials(name) {
  return String(name || "?")
    .split(/\s+/)
    .slice(0, 2)
    .map((part) => part[0]?.toUpperCase() || "")
    .join("");
}

function openCreate(ctx, reload) {
  const form = document.createElement("form");
  form.innerHTML = `
    <label class="field">
      <span class="field__label">Nombre completo</span>
      <input class="input" name="full_name" required minlength="2" maxlength="120" />
    </label>
    <label class="field" style="margin-top:12px">
      <span class="field__label">Correo corporativo</span>
      <input class="input" name="email" type="email" required />
    </label>
    <label class="field" style="margin-top:12px">
      <span class="field__label">Rol</span>
      <select class="select" name="role">
        ${Object.entries(ROLE_LABELS)
          .map(
            ([value, label]) =>
              `<option value="${value}" ${value === "analyst" ? "selected" : ""}>${label}</option>`,
          )
          .join("")}
      </select>
      <small class="muted" data-role-help>${esc(ROLE_HELP.analyst)}</small>
    </label>
    <label class="field" style="margin-top:12px">
      <span class="field__label">Contraseña temporal</span>
      <input class="input" name="password" type="text" required minlength="10" />
      <small class="muted">Mínimo 10 caracteres, con al menos una letra y un número. Se pedirá cambiarla al ingresar.</small>
    </label>
    <p class="form-error" data-error hidden></p>
  `;
  form.querySelector("[name='role']").addEventListener("change", (event) => {
    form.querySelector("[data-role-help]").textContent = ROLE_HELP[event.target.value] || "";
  });

  const dialog = openModal({
    title: "Nuevo usuario",
    subtitle: "La cuenta queda auditada desde el primer acceso.",
    body: form,
    footer: `
      <button class="btn" data-cancel type="button">Cancelar</button>
      <button class="btn btn--primary" data-save type="button">Crear usuario</button>
    `,
  });

  const errorBox = form.querySelector("[data-error]");
  dialog.element.querySelector("[data-cancel]").addEventListener("click", dialog.close);
  dialog.element.querySelector("[data-save]").addEventListener("click", async (event) => {
    const button = event.currentTarget;
    const payload = {
      full_name: form.querySelector("[name='full_name']").value.trim(),
      email: form.querySelector("[name='email']").value.trim(),
      role: form.querySelector("[name='role']").value,
      password: form.querySelector("[name='password']").value,
    };
    if (!form.reportValidity()) return;
    setBusy(button, true);
    try {
      await api.users.create(payload);
      toast("Usuario creado. Comparte la contraseña temporal por un canal seguro.", "ok");
      dialog.close();
      reload();
    } catch (error) {
      errorBox.textContent = error.message;
      errorBox.hidden = false;
      setBusy(button, false);
    }
  });
  void ctx;
}

function openEditor(user, ctx, reload) {
  const isSelf = user.id === ctx.state.user.id;
  const form = document.createElement("form");
  form.innerHTML = `
    <label class="field">
      <span class="field__label">Nombre completo</span>
      <input class="input" name="full_name" value="${esc(user.full_name)}" required minlength="2" maxlength="120" />
    </label>
    <label class="field" style="margin-top:12px">
      <span class="field__label">Rol</span>
      <select class="select" name="role" ${isSelf ? "disabled" : ""}>
        ${Object.entries(ROLE_LABELS)
          .map(
            ([value, label]) =>
              `<option value="${value}" ${value === user.role ? "selected" : ""}>${label}</option>`,
          )
          .join("")}
      </select>
      <small class="muted">${esc(ROLE_HELP[user.role] || "")}</small>
    </label>
    <label class="field" style="margin-top:12px">
      <span class="field__label">Nueva contraseña (opcional)</span>
      <input class="input" name="password" type="text" minlength="10" placeholder="Dejar vacío para no cambiarla" />
    </label>
    <div style="margin-top:16px;display:flex;align-items:center;gap:10px">
      <input type="checkbox" id="active-${esc(user.id)}" name="is_active" ${
        user.is_active ? "checked" : ""
      } ${isSelf ? "disabled" : ""} />
      <label for="active-${esc(user.id)}" style="font-size:13px">Cuenta activa</label>
    </div>
    <p class="form-error" data-error hidden></p>
  `;

  const dialog = openModal({
    title: user.full_name,
    subtitle: user.email,
    body: form,
    footer: `
      <button class="btn" data-cancel type="button">Cancelar</button>
      <button class="btn btn--primary" data-save type="button">Guardar cambios</button>
    `,
  });

  const errorBox = form.querySelector("[data-error]");
  dialog.element.querySelector("[data-cancel]").addEventListener("click", dialog.close);
  dialog.element.querySelector("[data-save]").addEventListener("click", async (event) => {
    const button = event.currentTarget;
    const payload = {
      full_name: form.querySelector("[name='full_name']").value.trim(),
    };
    if (!isSelf) {
      payload.role = form.querySelector("[name='role']").value;
      payload.is_active = form.querySelector("[name='is_active']").checked;
    }
    const password = form.querySelector("[name='password']").value;
    if (password) payload.password = password;
    if (!form.reportValidity()) return;

    setBusy(button, true);
    try {
      await api.users.update(user.id, payload);
      toast("Usuario actualizado.", "ok");
      dialog.close();
      reload();
    } catch (error) {
      errorBox.textContent = error.message;
      errorBox.hidden = false;
      setBusy(button, false);
    }
  });
}

/* --------------------------------------------------------------- sistema */
export async function renderSystem(host, ctx) {
  host.innerHTML = pageHeader({
    eyebrow: "Sistema",
    title: "Capacidades del despliegue",
    subtitle:
      "Estado de detectores, correo y contratos de la API. Esta vista es informativa y refleja la configuración activa del servidor.",
    actions: `
      <button class="btn btn--ghost" type="button" data-action="swagger">Swagger UI</button>
      <button class="btn btn--ghost" type="button" data-action="redoc">ReDoc</button>
    `,
  });

  const body = document.createElement("div");
  body.innerHTML = skeletonTable(5);
  host.append(body);

  host.querySelector("[data-action='swagger']").addEventListener("click", () => {
    window.open("/api/docs", "_blank", "noopener");
  });
  host.querySelector("[data-action='redoc']").addEventListener("click", () => {
    window.open("/api/redoc", "_blank", "noopener");
  });

  try {
    const capabilities = ctx.state.capabilities || (await api.capabilities());
    const health = await api.health();
    body.innerHTML = `
      <div class="grid grid--two">
        <section class="card">
          <div class="card__head">
            <div><h2>Servicio</h2><p class="muted">Estado y versión</p></div>
          </div>
          <div class="card__body">
            <dl class="kv">
              <div><dt>Estado</dt><dd><span class="badge badge--low"><span class="dot"></span>${esc(
                health.status,
              )}</span></dd></div>
              <div><dt>Versión</dt><dd>${esc(health.version)}</dd></div>
              <div><dt>Hora del servidor</dt><dd>${esc(fmtDateTime(health.time))}</dd></div>
              <div><dt>Correo</dt><dd>${
                capabilities.email_configured
                  ? `Configurado · ${esc(capabilities.smtp_from || "")}`
                  : "Sin configurar"
              }</dd></div>
              <div><dt>Ingesta</dt><dd>${fmtBytes(
                capabilities.max_upload_bytes,
              )} por imagen · ${capabilities.max_batch_files} por lote</dd></div>
            </dl>
          </div>
        </section>

        <section class="card">
          <div class="card__head">
            <div><h2>Roles</h2><p class="muted">Permisos por perfil</p></div>
          </div>
          <div class="card__body">
            <div class="flag-list">
              ${Object.entries(ROLE_LABELS)
                .map(
                  ([role, label]) => `
                  <div class="flag">
                    <strong>${label}</strong>
                    <span>${esc(ROLE_HELP[role] || "")}</span>
                  </div>
                `,
                )
                .join("")}
            </div>
          </div>
        </section>
      </div>

      <section class="card" style="margin-top:16px">
        <div class="card__head">
          <div><h2>Detectores</h2><p class="muted">Modelos y heurísticas registradas</p></div>
        </div>
        <div class="card__body">
          ${
            capabilities.detectors?.length
              ? `<div class="table-wrap"><table class="table">
                   <thead><tr><th>Detector</th><th>Estado</th><th>Descripción</th></tr></thead>
                   <tbody>${capabilities.detectors
                     .map(
                       (detector) => `
                       <tr>
                         <td><strong style="font-size:12.5px">${esc(detector.label)}</strong></td>
                         <td><span class="badge badge--${
                           detector.available ? "low" : "discarded"
                         }"><span class="dot"></span>${
                           detector.available ? "Disponible" : "No disponible"
                         }</span></td>
                         <td class="muted" style="font-size:12px">${esc(detector.description || "")}</td>
                       </tr>
                     `,
                     )
                     .join("")}</tbody>
                 </table></div>`
              : '<p class="muted">No hay detectores registrados.</p>'
          }
        </div>
      </section>
    `;
  } catch (error) {
    body.innerHTML = `<div class="card"><div class="card__body"><p class="form-error">${esc(
      error.message,
    )}</p></div></div>`;
    toast(error.message, "error");
  }
}
