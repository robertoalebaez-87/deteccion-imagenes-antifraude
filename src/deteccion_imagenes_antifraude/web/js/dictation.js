/**
 * Dictado por voz opcional (reconocimiento del navegador).
 *
 * No guarda audio: solo entrega el texto transcrito al campo que lo pida. Antes
 * del primer uso se pide consentimiento explícito porque el navegador puede
 * enviar el audio a los servidores de su fabricante para transcribirlo.
 */

import { openModal, toast } from "./components.js";

const CONSENT_KEY = "antifraude:voice-input";
let active = null;

export function speechRecognitionAvailable() {
  return Boolean(window.SpeechRecognition || window.webkitSpeechRecognition);
}

function allowed() {
  try {
    return localStorage.getItem(CONSENT_KEY) === "1";
  } catch {
    return false;
  }
}

function askConsent() {
  return new Promise((resolve) => {
    const dialog = openModal({
      title: "Dictado por voz",
      subtitle: "Opcional · el audio no se guarda",
      body: `<p style="font-size:13px;line-height:1.6">El reconocimiento de voz lo hace tu navegador. En algunos navegadores el audio puede enviarse a los servidores de su fabricante para transcribirlo; esta aplicación no lo recibe ni lo almacena.</p>`,
      footer: `
        <button class="btn" data-cancel type="button">Cancelar</button>
        <button class="btn btn--primary" data-accept type="button">Aceptar y dictar</button>
      `,
    });
    dialog.element.querySelector("[data-cancel]").addEventListener("click", () => {
      dialog.close();
      resolve(false);
    });
    dialog.element.querySelector("[data-accept]").addEventListener("click", () => {
      try {
        localStorage.setItem(CONSENT_KEY, "1");
      } catch {
        /* sin almacenamiento: vale para esta sesión */
      }
      dialog.close();
      resolve(true);
    });
  });
}

export async function dictate({ onText, onState } = {}) {
  if (active) {
    active.stop();
    active = null;
    onState?.(false);
    return;
  }
  const Recognition = window.SpeechRecognition || window.webkitSpeechRecognition;
  if (!Recognition) {
    toast("Este navegador no ofrece dictado por voz.", "warn");
    return;
  }
  if (!allowed() && !(await askConsent())) return;
  const recognition = new Recognition();
  active = recognition;
  recognition.lang = "es-CO";
  recognition.interimResults = false;
  recognition.maxAlternatives = 1;
  recognition.onresult = (event) => {
    const text = String(event.results?.[0]?.[0]?.transcript || "").trim();
    active = null;
    onState?.(false);
    if (text) onText?.(text);
  };
  recognition.onerror = () => {
    active = null;
    onState?.(false);
    toast("No se pudo dictar; revisa el micrófono.", "warn");
  };
  recognition.onend = () => {
    active = null;
    onState?.(false);
  };
  try {
    recognition.start();
    onState?.(true);
  } catch {
    active = null;
    onState?.(false);
  }
}
