"""Demo local de Streamlit que consume el contrato v1 de la API antifraude.

Se ejecuta con `make demo` (o `uv run --group demo streamlit run streamlit_app.py`)
y requiere la plataforma levantada en `http://127.0.0.1:8000` (`make serve`).
"""

from __future__ import annotations

import os

import requests
import streamlit as st

API_BASE = os.getenv("ANTIFRAUDE_API", "http://127.0.0.1:8000").rstrip("/")
EMAIL = os.getenv("ANTIFRAUDE_EMAIL", "admin@antifraude.local")
PASSWORD = os.getenv("ANTIFRAUDE_PASSWORD", "Antifraude2026!")


def _login() -> requests.Session:
    """Crea una sesion autenticada contra la API."""
    session = requests.Session()
    response = session.post(
        f"{API_BASE}/api/auth/login",
        json={"email": EMAIL, "password": PASSWORD},
        timeout=10,
    )
    response.raise_for_status()
    return session


st.set_page_config(page_title="Antifraude · Demo v1", page_icon="🔎", layout="centered")
st.title("Antifraude · Contrato v1")
st.caption("Streamlit consume `POST /api/v1/predict` y muestra el contrato delgado.")

try:
    session = _login()
except requests.RequestException as exc:
    st.error(f"No se pudo iniciar sesion en la API ({API_BASE}): {exc}")
    st.stop()

uploaded = st.file_uploader("Imagen (JPEG, PNG o WebP)", type=["jpg", "jpeg", "png", "webp"])
if uploaded is not None and st.button("Analizar", type="primary"):
    with st.spinner("Analizando imagen..."):
        response = session.post(
            f"{API_BASE}/api/v1/predict",
            files={
                "image": (
                    uploaded.name,
                    uploaded.getvalue(),
                    uploaded.type or "image/jpeg",
                )
            },
            data={"assigned_to": EMAIL, "confirm_duplicate": "true"},
            timeout=120,
        )
    if response.status_code == 200:
        payload = response.json()
        left, right = st.columns(2)
        left.metric("Etiqueta", str(payload["etiqueta"]))
        right.metric("Probabilidad", f"{float(payload['probabilidad']):.2%}")
        st.caption(f"Modelo: {payload['modelo']}")
    else:
        st.error(f"{response.status_code}: {response.text}")
