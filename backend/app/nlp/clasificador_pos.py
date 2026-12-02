"""
SINAPSIS — Servicio de Inferencia Gramatical con Machine Learning (Capa 3)
Ubicación: backend/app/nlp/clasificador_pos.py
"""

from pathlib import Path
from typing import Any, Dict, Optional

import joblib
import numpy as np

RUTA_MODELO = Path(__file__).resolve().parent.parent / "ml" / "clasificador_pos_sinapsis.joblib"

POS_A_CATEGORIA = {
    "n": "sustantivo",
    "v": "verbo",
    "a": "adjetivo",
    "r": "adverbio",
}

UMBRAL_ALTA = 0.85
UMBRAL_MEDIA = 0.60

_CACHE_ARTEFACTO: Optional[Dict[str, Any]] = None


def _cargar_artefacto() -> Dict[str, Any]:
    global _CACHE_ARTEFACTO
    if _CACHE_ARTEFACTO is None:
        if not RUTA_MODELO.exists():
            raise FileNotFoundError(
                f"No se encontró el clasificador ML en {RUTA_MODELO}. "
                "Ejecuta: python -m app.nlp.entrenar_clasificador_pos"
            )
        _CACHE_ARTEFACTO = joblib.load(RUTA_MODELO)
    return _CACHE_ARTEFACTO


def es_exclamacion_pura(glosa: Optional[str]) -> bool:
    """Detecta glosas puramente exclamativas (ej. '¡Qué frío!') sin equivalente en WordNet."""
    if not glosa:
        return False
    t = glosa.strip()
    return t.startswith("¡") and t.endswith("!")


def predecir_pos_desde_vector(vector: Any, glosa: Optional[str] = None) -> Dict[str, Any]:
    """
    Predice la categoría gramatical (n, v, a, r) y nivel de confianza HITL
    a partir del embedding de 3,072 dimensiones de la glosa.
    """
    if es_exclamacion_pura(glosa):
        return {
            "categoria": "interjeccion",
            "pos_mcr": None,
            "pos_mcr_estado": "sin_equivalente_mcr",
            "probabilidad": 1.0,
            "confianza": "alta",
            "requiere_revision": False,
            "modelo": "regla_exclamacion",
            "justificacion": "Definición exclamativa pura (interjección, sin equivalente en WordNet).",
        }

    art = _cargar_artefacto()
    modelo = art["modelo"]
    encoder = art["label_encoder"]
    nombre = art.get("nombre_modelo", "Regresión Logística (L2)")

    x = np.asarray(vector, dtype=np.float32).reshape(1, -1)
    probs = modelo.predict_proba(x)[0]
    idx = int(np.argmax(probs))
    prob_max = float(probs[idx])
    pos_pred = str(encoder.inverse_transform([modelo.classes_[idx]])[0])
    cat_pred = POS_A_CATEGORIA.get(pos_pred, pos_pred)

    if prob_max >= UMBRAL_ALTA:
        confianza = "alta"
    elif prob_max >= UMBRAL_MEDIA:
        confianza = "media"
    else:
        confianza = "baja"

    requiere_rev = prob_max < UMBRAL_MEDIA
    dist_str = ", ".join(
        f"{encoder.inverse_transform([c])[0]}={p:.2f}"
        for c, p in zip(modelo.classes_, probs)
    )

    return {
        "categoria": cat_pred,
        "pos_mcr": pos_pred,
        "pos_mcr_estado": "mapeada",
        "probabilidad": round(prob_max, 4),
        "confianza": confianza,
        "requiere_revision": requiere_rev,
        "modelo": nombre,
        "justificacion": (
            f"Inferido por {nombre} (P={prob_max:.2%}; {dist_str})."
        ),
    }