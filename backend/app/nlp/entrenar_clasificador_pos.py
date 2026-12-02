"""
SINAPSIS — Entrenamiento reproducible del Clasificador Gramatical ML (POS)
Ubicación: backend/app/nlp/entrenar_clasificador_pos.py

Entrena Regresión Logística (L2, class_weight='balanced') sobre embeddings de
3,072 dimensiones y exporta `backend/app/ml/clasificador_pos_sinapsis.joblib`.

Uso desde backend/:
    ..\venv\Scripts\python.exe -m app.nlp.entrenar_clasificador_pos
    ..\venv\Scripts\python.exe -m app.nlp.entrenar_clasificador_pos --fuente bd
    ..\venv\Scripts\python.exe -m app.nlp.entrenar_clasificador_pos --fuente zip
"""

import ast
import json
import argparse
from pathlib import Path
from datetime import datetime, timezone

import joblib
import numpy as np
import pandas as pd
import sklearn
from sklearn.preprocessing import LabelEncoder
from sklearn.model_selection import train_test_split, StratifiedKFold
from sklearn.linear_model import LogisticRegression
from sklearn.metrics import accuracy_score, f1_score, classification_report

from app.core.database import SessionLocal
from app.models import UnidadConocimientoExplicito

CLASES = ["n", "v", "a", "r"]
SEED = 42

BACKEND_DIR = Path(__file__).resolve().parent.parent.parent
RUTAS_ZIP = [
    BACKEND_DIR / "artifacts" / "datasets" / "uces_entrenamiento.zip",
    BACKEND_DIR / "uces_entrenamiento.zip",
]
RUTA_SALIDA = BACKEND_DIR / "app" / "ml" / "clasificador_pos_sinapsis.joblib"


def _cargar_desde_bd():
    with SessionLocal() as db:
        rows = (
            db.query(UnidadConocimientoExplicito.vector, UnidadConocimientoExplicito.pos_mcr)
            .filter(
                UnidadConocimientoExplicito.pos_mcr.in_(CLASES),
                UnidadConocimientoExplicito.vector.isnot(None),
            )
            .all()
        )
    if not rows:
        return None, None

    vecs, labels = [], []
    for vec, pos in rows:
        arr = json.loads(vec) if isinstance(vec, str) else list(vec)
        vecs.append(np.asarray(arr, dtype=np.float32))
        labels.append(pos)
    return np.vstack(vecs), np.array(labels)


def _cargar_desde_zip():
    ruta = next((r for r in RUTAS_ZIP if r.exists()), None)
    if not ruta:
        raise FileNotFoundError(
            "No se encontró uces_entrenamiento.zip en backend/artifacts/datasets/ ni en backend/."
        )
    print(f" Cargando dataset desde {ruta}...")
    df = pd.read_csv(ruta)
    df = df[df["pos_mcr"].isin(CLASES)].dropna(subset=["vector", "pos_mcr"]).reset_index(drop=True)
    X = np.vstack(df["vector"].apply(lambda v: np.array(ast.literal_eval(v), dtype=np.float32)))
    y = df["pos_mcr"].values
    return X, y


def main():
    parser = argparse.ArgumentParser(description="Entrena y exporta clasificador_pos_sinapsis.joblib")
    parser.add_argument("--fuente", choices=["auto", "bd", "zip"], default="auto")
    args = parser.parse_args()

    X, y_text, origen = None, None, ""
    if args.fuente in ("auto", "bd"):
        X_bd, y_bd = _cargar_desde_bd()
        if X_bd is not None and (args.fuente == "bd" or len(y_bd) >= 1000):
            X, y_text, origen = X_bd, y_bd, f"PostgreSQL ({len(y_bd):,} UCEs)"

    if X is None:
        X, y_text = _cargar_desde_zip()
        origen = f"uces_entrenamiento.zip ({len(y_text):,} UCEs)"

    le = LabelEncoder()
    le.fit(CLASES)
    y = le.transform(y_text)

    print(f"\n Fuente de entrenamiento : {origen}")
    print(f" Dimensiones             : {X.shape[0]:,} x {X.shape[1]}")
    print(pd.Series(y_text).value_counts().reindex(CLASES, fill_value=0).to_string())

    X_train, X_test, y_train, y_test = train_test_split(
        X, y, test_size=0.20, random_state=SEED, stratify=y
    )

    # Validación cruzada estratificada (k=5)
    skf = StratifiedKFold(n_splits=5, shuffle=True, random_state=SEED)
    f1_folds = []
    for tr_idx, val_idx in skf.split(X_train, y_train):
        m_fold = LogisticRegression(
            max_iter=1000, C=2.0, class_weight="balanced", random_state=SEED
        )
        m_fold.fit(X_train[tr_idx], y_train[tr_idx])
        pred_val = m_fold.predict(X_train[val_idx])
        f1_folds.append(f1_score(y_train[val_idx], pred_val, average="macro", zero_division=0))

    # Evaluación en Test 20%
    modelo_eval = LogisticRegression(
        max_iter=1000, C=2.0, class_weight="balanced", random_state=SEED
    )
    modelo_eval.fit(X_train, y_train)
    y_pred_text = le.inverse_transform(modelo_eval.predict(X_test))
    y_test_text = le.inverse_transform(y_test)

    acc = accuracy_score(y_test_text, y_pred_text)
    f1_macro = f1_score(y_test_text, y_pred_text, labels=CLASES, average="macro", zero_division=0)

    print("\n" + "=" * 64)
    print(f" CV F1-Macro (k=5) : {np.mean(f1_folds):.4f}")
    print(f" Test Accuracy     : {acc:.4f}")
    print(f" Test F1-Macro     : {f1_macro:.4f}")
    print("=" * 64)
    print(classification_report(y_test_text, y_pred_text, labels=CLASES, digits=4))

    # Modelo final entrenado sobre el 100% del Ground Truth para producción
    modelo_prod = LogisticRegression(
        max_iter=1000, C=2.0, class_weight="balanced", random_state=SEED
    )
    modelo_prod.fit(X, y)

    RUTA_SALIDA.parent.mkdir(parents=True, exist_ok=True)
    artefacto = {
        "modelo": modelo_prod,
        "label_encoder": le,
        "nombre_modelo": "Regresión Logística (L2)",
        "clases": list(le.classes_),
        "sklearn_version": sklearn.__version__,
        "n_entrenamiento": int(X.shape[0]),
        "origen_datos": origen,
        "metricas_eval": {
            "cv_f1_macro": round(float(np.mean(f1_folds)), 4),
            "test_accuracy": round(float(acc), 4),
            "test_f1_macro": round(float(f1_macro), 4),
        },
        "entrenado_en": datetime.now(timezone.utc).isoformat(),
    }
    joblib.dump(artefacto, RUTA_SALIDA)
    print(f" ✅ Modelo guardado en: {RUTA_SALIDA} (scikit-learn {sklearn.__version__})")


if __name__ == "__main__":
    main()