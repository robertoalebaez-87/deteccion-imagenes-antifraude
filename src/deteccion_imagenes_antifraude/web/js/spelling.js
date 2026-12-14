/**
 * Sugerencias ortográficas para las observaciones.
 *
 * Se engancha a cada textarea y solo aplica cambios cuando el analista pulsa
 * "Aplicar": nunca corrige el texto por su cuenta.
 */

import { api } from "./api.js";
import { esc } from "./components.js";

const ATTACHED = "spellingAttached";

export function attachSpelling(root = document) {
  root.querySelectorAll("textarea").forEach((textarea) => {
    if (textarea.dataset[ATTACHED]) return;
    textarea.dataset[ATTACHED] = "1";
    textarea.setAttribute("spellcheck", "true");
    textarea.setAttribute("lang", "es");

    const panel = document.createElement("div");
    panel.className = "spelling";
    panel.innerHTML = `
      <div class="spelling__bar">
        <button class="btn btn--ghost btn--sm" type="button" data-spelling-check>
          Revisar ortografía
        </button>
        <span class="spelling__status" data-spelling-status></span>
      </div>
      <div class="spelling__results" data-spelling-results hidden></div>
    `;
    const anchor = textarea.closest("label") || textarea;
    anchor.insertAdjacentElement("afterend", panel);

    const button = panel.querySelector("[data-spelling-check]");
    const status = panel.querySelector("[data-spelling-status]");
    const results = panel.querySelector("[data-spelling-results]");
    let current = [];

    const applyAll = () => {
      const ordered = [...current].sort((left, right) => right.start - left.start);
      let value = textarea.value;
      ordered.forEach((item) => {
        if (!item.suggestions.length) return;
        value = value.slice(0, item.start) + item.suggestions[0] + value.slice(item.end);
      });
      textarea.value = value;
      textarea.dispatchEvent(new Event("input", { bubbles: true }));
      void check();
    };

    const applyOne = (index) => {
      const item = current[index];
      if (!item?.suggestions.length) return;
      const value = textarea.value;
      textarea.value =
        value.slice(0, item.start) + item.suggestions[0] + value.slice(item.end);
      textarea.dispatchEvent(new Event("input", { bubbles: true }));
      void check();
    };

    const render = () => {
      results.hidden = false;
      if (!current.length) {
        results.innerHTML = '<p class="muted">Sin sugerencias ortográficas.</p>';
        return;
      }
      results.innerHTML = `
        <ul>
          ${current
            .map(
              (item, index) => `
              <li>
                <strong>${esc(item.word)}</strong>
                ${
                  item.suggestions.length
                    ? `→ ${esc(item.suggestions[0])}
                       <button class="btn btn--ghost btn--sm" type="button" data-apply="${index}">Aplicar</button>`
                    : '<span class="muted">sin sugerencia</span>'
                }
              </li>`,
            )
            .join("")}
        </ul>
        <button class="btn btn--sm" type="button" data-apply-all>Aplicar todas</button>
      `;
      results.querySelectorAll("[data-apply]").forEach((applyButton) => {
        applyButton.addEventListener("click", () => applyOne(Number(applyButton.dataset.apply)));
      });
      results.querySelector("[data-apply-all]")?.addEventListener("click", applyAll);
    };

    const check = async () => {
      const text = textarea.value.trim();
      if (!text) {
        current = [];
        status.textContent = "";
        results.hidden = true;
        return;
      }
      button.disabled = true;
      status.textContent = "Revisando…";
      try {
        const data = await api.spelling.check(textarea.value);
        current = data.suggestions || [];
        status.textContent = current.length
          ? `${current.length} palabra(s) por revisar`
          : "Sin observaciones";
        render();
      } catch (error) {
        status.textContent = error.message;
      } finally {
        button.disabled = false;
      }
    };

    button.addEventListener("click", check);
  });
}
