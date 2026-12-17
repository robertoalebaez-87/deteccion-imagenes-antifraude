import { api } from "../api.js";
import {
  emptyState,
  esc,
  fmtDateTime,
  pageHeader,
  setBusy,
  skeletonTable,
  toast,
} from "../components.js";

const TYPE_LABELS = {
  hash: "SHA-256",
  phash: "pHash",
  domain: "Dominio",
  email: "Correo",
};

const TYPE_HELP = {
  hash: "Hash exacto de la evidencia (64 hex).",
  phash: "Huella perceptual de 16 hex; coincide con distancia de Hamming ≤ 6.",
  domain: "Dominio o subdominio de la URL de origen.",
  email: "Correo de una cuenta operativa bajo vigilancia.",
};

function formValue(form, name) {
  return new FormData(form).get(name)?.toString().trim() || "";
}

function resetForm(form) {
  form.reset();
  delete form.dataset.edit;
  form.querySelector("[data-submit]").textContent = "Agregar";
  form.querySelector("[data-cancel]").hidden = true;
  form.querySelector("[data-error]").hidden = true;
}

export async function renderWatchlist(host) {
  host.innerHTML = pageHeader({
    eyebrow: "Gobierno",
    title: "Listas de vigilancia",
    subtitle:
      "Hashes, dominios y correos que deben priorizarse cuando aparezcan en una evidencia. Cada alta, cambio o baja queda auditada.",
  });

  const card = document.createElement("section");
  card.className = "card";
  card.innerHTML = `
    <div class="card__body">
      <form data-form style="display:grid;gap:10px;grid-template-columns:repeat(auto-fit,minmax(180px,1fr));align-items:end">
        <label class="field">
          <span class="field__label">Tipo</span>
          <select class="select" name="entry_type">
            ${Object.entries(TYPE_LABELS)
              .map(([value, label]) => `<option value="${value}">${label}</option>`)
              .join("")}
          </select>
        </label>
        <label class="field">
          <span class="field__label">Valor</span>
          <input class="input" name="value" maxlength="254" required />
          <small class="muted" data-help>${TYPE_HELP.hash}</small>
        </label>
        <label class="field">
          <span class="field__label">Etiqueta</span>
          <input class="input" name="label" maxlength="120" placeholder="Ej.: documento alterado 2026" />
        </label>
        <div style="display:flex;gap:8px;justify-content:flex-end">
          <button class="btn" type="button" data-cancel hidden>Cancelar</button>
          <button class="btn btn--primary" type="submit" data-submit>Agregar</button>
        </div>
        <p class="form-error" data-error hidden></p>
      </form>
    </div>
    <div data-table>${skeletonTable(5)}</div>
  `;
  host.append(card);

  const form = card.querySelector("[data-form]");
  const tableHost = card.querySelector("[data-table]");
  const errorBox = form.querySelector("[data-error]");
  const help = form.querySelector("[data-help]");

  form.entry_type.addEventListener("change", () => {
    help.textContent = TYPE_HELP[form.entry_type.value] || "";
  });
  form.querySelector("[data-cancel]").addEventListener("click", () => resetForm(form));

  const load = async () => {
    tableHost.innerHTML = skeletonTable(5);
    try {
      const entries = await api.watchlist.list();
      if (!entries.length) {
        tableHost.innerHTML = `<div class="card__body">${emptyState({
          title: "Sin entradas",
          message: "Agrega un hash, dominio o correo para priorizar coincidencias.",
        })}</div>`;
        return;
      }
      tableHost.innerHTML = `
        <div class="table-wrap">
          <table class="table">
            <thead><tr><th>Tipo</th><th>Valor</th><th>Etiqueta</th><th>Estado</th><th>Creada</th><th></th></tr></thead>
            <tbody>
              ${entries
                .map(
                  (entry) => `
                <tr>
                  <td>${esc(TYPE_LABELS[entry.entry_type] || entry.entry_type)}</td>
                  <td style="font-family:var(--mono);font-size:12px;overflow-wrap:anywhere">${esc(entry.value)}</td>
                  <td>${esc(entry.label || "—")}</td>
                  <td><span class="badge badge--${entry.active ? "ok" : "not_available"}">${entry.active ? "Activa" : "Inactiva"}</span></td>
                  <td>${esc(fmtDateTime(entry.created_at))}</td>
                  <td>
                    <div class="row-actions" style="display:flex;gap:6px;justify-content:flex-end">
                      <button class="btn btn--ghost btn--sm" type="button" data-edit="${entry.id}">Editar</button>
                      <button class="btn btn--ghost btn--sm" type="button" data-toggle="${entry.id}">${entry.active ? "Desactivar" : "Activar"}</button>
                      <button class="btn btn--ghost btn--sm" type="button" data-delete="${entry.id}">Eliminar</button>
                    </div>
                  </td>
                </tr>
              `,
                )
                .join("")}
            </tbody>
          </table>
        </div>
      `;
      const byId = new Map(entries.map((entry) => [String(entry.id), entry]));
      tableHost.querySelectorAll("[data-edit]").forEach((button) => {
        button.addEventListener("click", () => {
          const entry = byId.get(button.dataset.edit);
          if (!entry) return;
          form.dataset.edit = String(entry.id);
          form.entry_type.value = entry.entry_type;
          form.value.value = entry.value;
          form.label.value = entry.label;
          help.textContent = TYPE_HELP[entry.entry_type] || "";
          form.querySelector("[data-submit]").textContent = "Actualizar";
          form.querySelector("[data-cancel]").hidden = false;
          form.scrollIntoView({ behavior: "smooth", block: "center" });
        });
      });
      tableHost.querySelectorAll("[data-toggle]").forEach((button) => {
        button.addEventListener("click", async () => {
          const entry = byId.get(button.dataset.toggle);
          if (!entry) return;
          try {
            await api.watchlist.update(entry.id, { active: !entry.active });
            toast("Estado actualizado.", "ok");
            await load();
          } catch (error) {
            toast(error.message, "error");
          }
        });
      });
      tableHost.querySelectorAll("[data-delete]").forEach((button) => {
        button.addEventListener("click", async () => {
          const entry = byId.get(button.dataset.delete);
          if (!entry) return;
          if (!window.confirm(`¿Eliminar la entrada ${entry.value}?`)) return;
          try {
            await api.watchlist.remove(entry.id);
            toast("Entrada eliminada.", "ok");
            await load();
          } catch (error) {
            toast(error.message, "error");
          }
        });
      });
    } catch (error) {
      tableHost.innerHTML = `<div class="card__body"><p class="form-error">${esc(
        error.message,
      )}</p></div>`;
      toast(error.message, "error");
    }
  };

  form.addEventListener("submit", async (event) => {
    event.preventDefault();
    const button = form.querySelector("[data-submit]");
    const payload = {
      entry_type: form.entry_type.value,
      value: formValue(form, "value"),
      label: formValue(form, "label"),
    };
    errorBox.hidden = true;
    setBusy(button, true);
    try {
      if (form.dataset.edit) {
        await api.watchlist.update(form.dataset.edit, {
          value: payload.value,
          label: payload.label,
        });
        toast("Entrada actualizada.", "ok");
      } else {
        await api.watchlist.create(payload);
        toast("Entrada agregada.", "ok");
      }
      resetForm(form);
      await load();
    } catch (error) {
      errorBox.textContent = error.message;
      errorBox.hidden = false;
    } finally {
      setBusy(button, false);
    }
  });

  await load();
}
