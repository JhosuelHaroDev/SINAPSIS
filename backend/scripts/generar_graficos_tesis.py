r"""
SINAPSIS — Generador de Gráficos Académicos (300 DPI, estilo APA 7)
Ubicación: backend/scripts/generar_graficos_tesis.py

Genera 8 figuras PNG en alta resolución dentro de `backend/artifacts/graficos_tesis/`:
  - Capítulo 1 (Realidad Problemática actualizada): fig01, fig02, fig03
  - Capítulo 5 (Resultados y Discusión):            fig04, fig05, fig06, fig07, fig08

Uso desde la carpeta backend/:
  Remove-Item Env:DATABASE_URL -ErrorAction SilentlyContinue
  ..\venv\Scripts\python.exe -m scripts.generar_graficos_tesis
"""

import json
import time
from collections import Counter
from pathlib import Path

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np
from sklearn.linear_model import LogisticRegression
from sklearn.metrics import accuracy_score, confusion_matrix, f1_score
from sklearn.model_selection import train_test_split
from sklearn.preprocessing import LabelEncoder

from app.core.database import SessionLocal
from app.models import UnidadConocimientoExplicito
from app.services.metricas import (
    PRS_REFERENCIA_SYNSET,
    TMEP_MANUAL_LEMA_MIN,
    TMEP_META_MIN,
    _evaluar_acepciones,
    _evaluar_tmep,
)

BACKEND_DIR = Path(__file__).resolve().parent.parent
OUT_DIR = BACKEND_DIR / "artifacts" / "graficos_tesis"

# Paleta institucional sobria (estilo académico UNAC / APA 7)
C_NAVY = "#0F2942"
C_BLUE = "#2563EB"
C_SLATE = "#64748B"
C_CORAL = "#DC2626"
C_AMBER = "#D97706"
C_GREEN = "#059669"
C_TEAL = "#0D9488"
C_LIGHT = "#E2E8F0"

plt.rcParams.update({
    "font.family": "DejaVu Sans",
    "font.size": 10,
    "axes.titlesize": 11.5,
    "axes.titleweight": "bold",
    "axes.labelsize": 10,
    "axes.edgecolor": "#94A3B8",
    "axes.linewidth": 0.8,
    "xtick.color": "#1E293B",
    "ytick.color": "#1E293B",
    "figure.facecolor": "white",
    "axes.facecolor": "white",
})


def _estilo_ejes(ax, grid_axis="y"):
    ax.spines["top"].set_visible(False)
    ax.spines["right"].set_visible(False)
    if grid_axis:
        ax.grid(axis=grid_axis, linestyle="--", alpha=0.35, color="#94A3B8")
        ax.set_axisbelow(True)


def _guardar(fig, nombre: str):
    ruta = OUT_DIR / nombre
    fig.savefig(ruta, dpi=300, bbox_inches="tight", facecolor="white")
    plt.close(fig)
    print(f"   ✓ {nombre}")


# ── FIGURA 1 (Cap. 1): Déficit de Extensión Semántica (Pre-Test CSP) ─────────
def fig01_cap1_deficit_csp(res: dict):
    csp = res["csp"]
    aus = csp["pre_ausentes"]
    pres = csp["pre_presentes"]
    n_tot = res["corpus"]["total_uces_evaluadas"]
    pct_aus = (aus / n_tot) * 100
    pct_pres = (pres / n_tot) * 100

    fig, ax = plt.subplots(figsize=(8.2, 4.0))
    etiquetas = [
        "Acepciones Ausentes\n(Brecha Semántica)",
        "Acepciones Cubiertas\nen WordNet (MCR 3.0)",
    ]
    valores = [aus, pres]
    colores = [C_CORAL, C_BLUE]

    bars = ax.barh(etiquetas, valores, color=colores, height=0.52, edgecolor="#1E293B", linewidth=0.7)
    ax.invert_yaxis()
    ax.set_xlim(0, n_tot * 1.24)
    ax.set_xlabel("Cantidad de Acepciones Peruanas (UCE)")
    ax.set_title("Déficit de Extensión Semántica en WordNet — Línea Base Pre-Test (Indicador CSP)", pad=12, color=C_NAVY)
    _estilo_ejes(ax, grid_axis="x")

    for bar, val, pct in zip(bars, valores, [pct_aus, pct_pres]):
        ax.text(
            val + n_tot * 0.015,
            bar.get_y() + bar.get_height() / 2,
            f"{val:,} acep. ({pct:.2f}%)",
            va="center",
            ha="left",
            fontsize=10,
            fontweight="bold",
            color="#0F172A",
        )

    ax.text(
        0.99, -0.22,
        f"Fuente: Elaboración propia a partir del contraste DiPerú (N = {n_tot:,} acepciones) vs. MCR 3.0 (2016).",
        transform=ax.transAxes, ha="right", fontsize=8.3, style="italic", color="#475569",
    )
    _guardar(fig, "fig01_cap1_deficit_csp.png")


# ── FIGURA 2 (Cap. 1): Desconexión Estructural (Pre-Test PRS) ────────────────
def fig02_cap1_desconexion_prs(res: dict):
    prs = res["prs"]
    csp = res["csp"]

    fig, ax = plt.subplots(figsize=(7.2, 4.6))
    categorias = [
        "Español Estándar\n(Referencia MCR 3.0)",
        f"Peruanismos DiPerú\n(PRS Censal Pre-Test)",
    ]
    valores = [PRS_REFERENCIA_SYNSET, prs["prs_pre_censal"]]
    colores = [C_SLATE, C_AMBER]

    bars = ax.bar(categorias, valores, color=colores, width=0.48, edgecolor="#1E293B", linewidth=0.8)
    ax.set_ylim(0, max(valores) * 1.25)
    ax.set_ylabel("Promedio de Relaciones Semánticas (PRS)")
    ax.set_title("Desconexión Estructural Pre-Test — Densidad Relacional Promedio (Indicador PRS)", pad=12, color=C_NAVY)
    _estilo_ejes(ax, grid_axis="y")

    notas = [
        f"{valores[0]:.2f}\n(685,848 rel. / 118,972 synsets)",
        f"{valores[1]:.2f}\n(Σ = {prs['suma_relaciones_pre']:,} rel. / {res['corpus']['total_uces_evaluadas']:,} acep.)",
    ]
    for bar, val, txt in zip(bars, valores, notas):
        ax.text(
            bar.get_x() + bar.get_width() / 2,
            val + 0.35,
            txt,
            ha="center",
            va="bottom",
            fontsize=9.2,
            fontweight="bold",
            color="#0F172A",
        )

    ax.annotate(
        f"Brecha estructural: -{((valores[0] - valores[1]) / valores[0]) * 100:.1f}%\n"
        f"({csp['pre_ausentes']:,} acep. sin conexiones)",
        xy=(1, valores[1] + 0.2),
        xytext=(0.56, valores[0] * 0.56),
        fontsize=8.8,
        color="#7C2D12",
        bbox=dict(boxstyle="round,pad=0.4", facecolor="#FEF3C7", edgecolor=C_AMBER, linewidth=0.9),
        arrowprops=dict(arrowstyle="->", color=C_AMBER, lw=1.2),
    )

    ax.text(
        0.99, -0.18,
        "Fuente: Elaboración propia a partir del análisis de grafo del MCR 3.0 (wei_spa-30_relation).",
        transform=ax.transAxes, ha="right", fontsize=8.3, style="italic", color="#475569",
    )
    _guardar(fig, "fig02_cap1_desconexion_prs.png")


# ── FIGURA 3 (Cap. 1): Ineficiencia Operativa Proyectada (TMEP) ──────────────
def fig03_cap1_ineficiencia_tmep():
    fig, ax = plt.subplots(figsize=(7.2, 4.4))
    etiquetas = [
        "Curación Lexicográfica\nManual (Tradicional)",
        "Modelo Dinámico Algorítmico\n(Meta Operacional)",
    ]
    valores = [TMEP_MANUAL_LEMA_MIN, TMEP_META_MIN]
    colores = [C_CORAL, C_GREEN]

    bars = ax.bar(etiquetas, valores, color=colores, width=0.46, edgecolor="#1E293B", linewidth=0.8)
    ax.set_ylim(0, 48)
    ax.set_ylabel("Tiempo Promedio de Estructuración (min / lema)")
    ax.set_title("Ineficiencia Operativa en la Estructuración Léxica (Indicador TMEP)", pad=12, color=C_NAVY)
    _estilo_ejes(ax, grid_axis="y")

    ax.text(bars[0].get_x() + bars[0].get_width() / 2, 40.9, "40.0 min", ha="center", va="bottom", fontsize=10.5, fontweight="bold")
    ax.text(bars[1].get_x() + bars[1].get_width() / 2, 2.9, "≤ 2.0 min\n(meta 20×)", ha="center", va="bottom", fontsize=10, fontweight="bold", color="#065F46")

    ax.text(
        0.99, -0.18,
        "Fuente: Elaboración propia — Proyección métrica basada en tiempos lexicográficos de referencia.",
        transform=ax.transAxes, ha="right", fontsize=8.3, style="italic", color="#475569",
    )
    _guardar(fig, "fig03_cap1_ineficiencia_tmep.png")


# ── FIGURA 4 (Cap. 5): Embudo SECI y Clasificación Tipológica del Corpus ─────
def fig04_cap5_embudo_seci(db, res: dict):
    conteo_tipo = Counter(t for (t,) in db.query(UnidadConocimientoExplicito.tipo_peruanismo).all())
    conteo_rev = Counter(e for (e,) in db.query(UnidadConocimientoExplicito.estado_revision).all())
    n_uce = sum(conteo_tipo.values())

    fig, (ax1, ax2) = plt.subplots(1, 2, figsize=(11.5, 4.6))

    # Panel A: Clasificación semántica híbrida (Fase 3)
    tipos_ord = [
        ("Tipo 2 · Léxico nuevo", conteo_tipo["tipo_2_lexico"], C_NAVY),
        ("Indeterminado (zona gris)", conteo_tipo["indeterminado"], C_AMBER),
        ("Tipo 1 · Semántico nuevo", conteo_tipo["tipo_1_semantico"], C_BLUE),
        ("Ya presente (cos ≥ 0.60)", conteo_tipo["ya_presente"], C_TEAL),
    ]
    labels_a = [x[0] for x in tipos_ord]
    vals_a = [x[1] for x in tipos_ord]
    cols_a = [x[2] for x in tipos_ord]

    bars1 = ax1.barh(labels_a, vals_a, color=cols_a, height=0.55, edgecolor="#1E293B", linewidth=0.6)
    ax1.invert_yaxis()
    ax1.set_xlim(0, max(vals_a) * 1.32)
    ax1.set_xlabel("Cantidad de Acepciones (UCE)")
    ax1.set_title("A. Clasificación Semántica Híbrida (Fase 3)", color=C_NAVY, pad=10)
    _estilo_ejes(ax1, grid_axis="x")
    for b, v in zip(bars1, vals_a):
        ax1.text(v + 120, b.get_y() + b.get_height() / 2, f"{v:,} ({v/n_uce*100:.1f}%)", va="center", fontsize=9, fontweight="bold")

    # Panel B: Consolidación tras Curaduría HITL (Fase 4)
    estados_ord = [
        ("Aceptadas (Integradas + Verif.)", conteo_rev["aceptado"], C_GREEN),
        ("Observadas (Revisión pendiente)", conteo_rev["observado"], C_AMBER),
        ("Pendientes (Preexist. / sin cand.)", conteo_rev["pendiente"], C_SLATE),
        ("Rechazadas", conteo_rev.get("rechazado", 0), C_CORAL),
    ]
    labels_b = [x[0] for x in estados_ord]
    vals_b = [x[1] for x in estados_ord]
    cols_b = [x[2] for x in estados_ord]

    bars2 = ax2.barh(labels_b, vals_b, color=cols_b, height=0.55, edgecolor="#1E293B", linewidth=0.6)
    ax2.invert_yaxis()
    ax2.set_xlim(0, max(vals_b) * 1.32)
    ax2.set_xlabel("Cantidad de Acepciones (UCE)")
    ax2.set_title("B. Dictamen de Curaduría HITL (Fase 4)", color=C_NAVY, pad=10)
    _estilo_ejes(ax2, grid_axis="x")
    for b, v in zip(bars2, vals_b):
        ax2.text(v + 120, b.get_y() + b.get_height() / 2, f"{v:,} ({v/n_uce*100:.1f}%)", va="center", fontsize=9, fontweight="bold")

    fig.suptitle(
        f"Distribución del Universo Censal Depurado (7,954 unigramas → {n_uce:,} acepciones UCE)",
        fontsize=12.5, fontweight="bold", color=C_NAVY, y=1.02,
    )
    fig.tight_layout()
    _guardar(fig, "fig04_cap5_embudo_seci.png")


# ── FIGURA 5 (Cap. 5): Matriz de Confusión del Modelo ML Reentrenado ─────────
def fig05_cap5_matriz_confusion_ml(db):
    clases = ["n", "v", "a", "r"]
    etiquetas_axis = ["n (Sust.)", "v (Verb.)", "a (Adj.)", "r (Adv.)"]

    rows = (
        db.query(UnidadConocimientoExplicito.vector, UnidadConocimientoExplicito.pos_mcr)
        .filter(
            UnidadConocimientoExplicito.pos_mcr.in_(clases),
            UnidadConocimientoExplicito.vector.isnot(None),
        )
        .all()
    )

    vecs, labels = [], []
    for vec, pos in rows:
        arr = json.loads(vec) if isinstance(vec, str) else list(vec)
        vecs.append(np.asarray(arr, dtype=np.float32))
        labels.append(pos)

    X = np.vstack(vecs)
    y_text = np.array(labels)

    le = LabelEncoder()
    le.fit(clases)
    y = le.transform(y_text)

    X_train, X_test, y_train, y_test = train_test_split(
        X, y, test_size=0.20, random_state=42, stratify=y
    )
    modelo = LogisticRegression(max_iter=1000, C=2.0, class_weight="balanced", random_state=42)
    modelo.fit(X_train, y_train)
    y_pred_text = le.inverse_transform(modelo.predict(X_test))
    y_test_text = le.inverse_transform(y_test)

    acc = accuracy_score(y_test_text, y_pred_text)
    f1_m = f1_score(y_test_text, y_pred_text, labels=clases, average="macro", zero_division=0)
    cm = confusion_matrix(y_test_text, y_pred_text, labels=clases)
    cm_norm = cm.astype(float) / np.maximum(cm.sum(axis=1, keepdims=True), 1)

    fig, ax = plt.subplots(figsize=(6.8, 5.6))
    im = ax.imshow(cm_norm, interpolation="nearest", cmap="Blues", vmin=0.0, vmax=1.0)
    cbar = fig.colorbar(im, ax=ax, fraction=0.046, pad=0.04)
    cbar.set_label("Proporción por clase real (Recall)", fontsize=9)

    ax.set_xticks(np.arange(len(clases)))
    ax.set_yticks(np.arange(len(clases)))
    ax.set_xticklabels(etiquetas_axis, fontsize=9.5)
    ax.set_yticklabels(etiquetas_axis, fontsize=9.5)
    ax.set_xlabel("Categoría Predicha (pos_mcr)", fontweight="bold")
    ax.set_ylabel("Categoría Real (Ground Truth DiPerú)", fontweight="bold")
    ax.set_title(
        f"Matriz de Confusión — Regresión Logística (L2)\n"
        f"Corpus: {len(y_text):,} UCEs · Test 20%: n = {len(y_test_text):,} · Acc = {acc*100:.2f}% · F1-Macro = {f1_m:.4f}",
        color=C_NAVY, pad=12, fontsize=10.5,
    )

    for i in range(cm.shape[0]):
        for j in range(cm.shape[1]):
            color_txt = "white" if cm_norm[i, j] > 0.55 else "#0F172A"
            ax.text(
                j, i,
                f"{cm[i, j]:,}\n({cm_norm[i, j]*100:.1f}%)",
                ha="center", va="center", color=color_txt, fontsize=9.5, fontweight="bold",
            )

    fig.tight_layout()
    _guardar(fig, "fig05_cap5_matriz_confusion_ml.png")


# ── FIGURA 6 (Cap. 5): Contraste Pre-Test vs. Post-Test CSP (HE1) ────────────
def fig06_cap5_contraste_csp(res: dict):
    csp = res["csp"]
    acep = res["aceptadas"]["por_relacion"]
    n_tot = res["corpus"]["total_uces_evaluadas"]

    fig, (ax1, ax2) = plt.subplots(1, 2, figsize=(11.4, 4.6), gridspec_kw={"width_ratios": [1.1, 1]})

    # Panel A: Pre vs Post CSP (%)
    etiquetas = ["Pre-Test (O₁)\nMCR 3.0 Basal", "Post-Test (O₂)\nTras SINAPSIS"]
    vals = [csp["csp_pre"], csp["csp_post"]]
    conteos = [csp["pre_presentes"], csp["post_presentes"]]

    bars = ax1.bar(etiquetas, vals, color=[C_CORAL, C_GREEN], width=0.46, edgecolor="#1E293B", linewidth=0.8)
    ax1.set_ylim(0, 114)
    ax1.set_ylabel("Cobertura Semántica de Peruanismos — CSP (%)")
    ax1.set_title("A. Contraste Pre-Test vs. Post-Test (HE1)", color=C_NAVY, pad=10)
    _estilo_ejes(ax1, grid_axis="y")

    for b, v, cnt in zip(bars, vals, conteos):
        ax1.text(
            b.get_x() + b.get_width() / 2, v + 2.0,
            f"{v:.2f}%\n({cnt:,} / {n_tot:,})",
            ha="center", va="bottom", fontsize=9.8, fontweight="bold", color="#0F172A",
        )

    ax1.annotate(
        f"Δ = +{csp['delta_csp_pp']:.2f} pp\nPrueba Z = 125.63 (p < .001)",
        xy=(1, csp["csp_post"] - 4),
        xytext=(0.12, 62),
        fontsize=9, fontweight="bold", color="#065F46",
        bbox=dict(boxstyle="round,pad=0.45", facecolor="#ECFDF5", edgecolor=C_GREEN, linewidth=1.0),
        arrowprops=dict(arrowstyle="->", color=C_GREEN, lw=1.4),
    )

    # Panel B: Composición final del universo de 10,069 acepciones
    comp_labels = [
        "Nuevo synset\n(has_hyperonym)",
        "Variante sinónima\n(near_synonym)",
        "Preexistentes\n(Pre-Test O₁)",
        "Brecha residual\n(Obs. / Pend.)",
    ]
    comp_vals = [
        acep.get("has_hyperonym", 0),
        acep.get("near_synonym", 0),
        csp["pre_presentes"],
        csp["post_ausentes"],
    ]
    comp_cols = [C_NAVY, C_BLUE, C_TEAL, C_SLATE]

    bars2 = ax2.barh(comp_labels, comp_vals, color=comp_cols, height=0.55, edgecolor="#1E293B", linewidth=0.6)
    ax2.invert_yaxis()
    ax2.set_xlim(0, max(comp_vals) * 1.35)
    ax2.set_xlabel("Cantidad de Acepciones (UCE)")
    ax2.set_title("B. Composición Post-Test por Mecanismo", color=C_NAVY, pad=10)
    _estilo_ejes(ax2, grid_axis="x")
    for b, v in zip(bars2, comp_vals):
        ax2.text(v + 90, b.get_y() + b.get_height() / 2, f"{v:,} ({v/n_tot*100:.1f}%)", va="center", fontsize=8.8, fontweight="bold")

    fig.tight_layout()
    _guardar(fig, "fig06_cap5_contraste_csp.png")


# ── FIGURA 7 (Cap. 5): Contraste Pre-Test vs. Post-Test PRS (HE2) ────────────
def fig07_cap5_contraste_prs(res: dict):
    prs = res["prs"]

    fig, ax = plt.subplots(figsize=(8.6, 4.8))
    grupos = ["PRS Censal\n(Σ rel. / 10,069)", "PRS Acepciones\nPresentes", "PRS Acepciones\nRecién Integradas"]
    pre_vals = [prs["prs_pre_censal"], prs["prs_pre_presentes"], 0.0]
    post_vals = [prs["prs_post_censal"], prs["prs_post_presentes"], prs["prs_nuevos_integrados"]]

    x = np.arange(len(grupos))
    w = 0.34

    b1 = ax.bar(x - w / 2, pre_vals, w, label="Pre-Test (O₁)", color=C_SLATE, edgecolor="#1E293B", linewidth=0.7)
    b2 = ax.bar(x + w / 2, post_vals, w, label="Post-Test (O₂ — SINAPSIS)", color=C_NAVY, edgecolor="#1E293B", linewidth=0.7)

    ax.axhline(
        PRS_REFERENCIA_SYNSET, color=C_AMBER, linestyle="--", linewidth=1.6,
        label=f"Referencia MCR 3.0 español ({PRS_REFERENCIA_SYNSET:.2f} rel./synset)",
    )

    ax.set_xticks(x)
    ax.set_xticklabels(grupos, fontsize=9.8)
    ax.set_ylim(0, 22.0)
    ax.set_ylabel("Promedio de Relaciones Semánticas (PRS)")
    ax.set_title("Contraste Pre-Test vs. Post-Test de Densidad Relacional Semántica (HE2)", color=C_NAVY, pad=12)
    _estilo_ejes(ax, grid_axis="y")
    ax.legend(frameon=True, facecolor="white", edgecolor=C_LIGHT, loc="upper left", fontsize=8.8)

    for b, v in zip(b1, pre_vals):
        ax.text(b.get_x() + b.get_width() / 2, v + 0.35, f"{v:.2f}", ha="center", va="bottom", fontsize=9.2, fontweight="bold", color="#334155")
    for b, v in zip(b2, post_vals):
        ax.text(b.get_x() + b.get_width() / 2, v + 0.35, f"{v:.2f}", ha="center", va="bottom", fontsize=9.5, fontweight="bold", color=C_NAVY)

    ax.text(
        0.99, 0.96,
        f"Σ relaciones: {prs['suma_relaciones_pre']:,} → {prs['suma_relaciones_post']:,} (+{prs['delta_relaciones']:,})\n"
        f"Δ PRS Censal: +{prs['delta_prs_censal']:.2f} (Wilcoxon p < .001)",
        transform=ax.transAxes, ha="right", va="top", fontsize=8.8, fontweight="bold", color="#065F46",
        bbox=dict(boxstyle="round,pad=0.45", facecolor="#ECFDF5", edgecolor=C_GREEN, linewidth=0.9),
    )

    fig.tight_layout()
    _guardar(fig, "fig07_cap5_contraste_prs.png")


# ── FIGURA 8 (Cap. 5): Eficiencia Operativa Real Medida (TMEP) ───────────────
def fig08_cap5_eficiencia_tmep(detalle_tmep: list, res_tmep: dict):
    # Agrupar tiempo total por lema (en minutos)
    por_lema = {}
    for d in detalle_tmep:
        k = d["lema"].strip().lower()
        por_lema[k] = por_lema.get(k, 0.0) + d["tiempo_total_min"]
    tiempos = np.array(list(por_lema.values()), dtype=float)

    fig, (ax1, ax2) = plt.subplots(1, 2, figsize=(11.5, 4.6), gridspec_kw={"width_ratios": [1, 1.15]})

    # Panel A: Manual vs Meta vs Medido
    etiquetas = ["Curación Manual\n(Línea Base)", "Meta Operacional\n(Propuesta)", "SINAPSIS Medido\n(Real HITL)"]
    vals = [TMEP_MANUAL_LEMA_MIN, TMEP_META_MIN, res_tmep["tmep_lema_min"]]
    factor_eficiencia_lema = (
        TMEP_MANUAL_LEMA_MIN / res_tmep["tmep_lema_min"]
        if res_tmep["tmep_lema_min"] > 0
        else 0.0
    )
    reduccion_pct_lema = (
        (TMEP_MANUAL_LEMA_MIN - res_tmep["tmep_lema_min"]) / TMEP_MANUAL_LEMA_MIN * 100
    )
    cols = [C_CORAL, C_AMBER, C_GREEN]

    bars = ax1.bar(etiquetas, vals, color=cols, width=0.50, edgecolor="#1E293B", linewidth=0.8)
    ax1.set_ylim(0, 48)
    ax1.set_ylabel("Tiempo Promedio por Lema (minutos)")
    ax1.set_title("A. Contraste TMEP vs. Método Manual", color=C_NAVY, pad=10)
    _estilo_ejes(ax1, grid_axis="y")

    ax1.text(bars[0].get_x() + bars[0].get_width() / 2, 40.9, "40.00 min", ha="center", va="bottom", fontsize=9.8, fontweight="bold")
    ax1.text(bars[1].get_x() + bars[1].get_width() / 2, 2.9, "2.00 min", ha="center", va="bottom", fontsize=9.5, fontweight="bold", color="#92400E")
    ax1.text(
        bars[2].get_x() + bars[2].get_width() / 2, vals[2] + 0.9,
        f"{vals[2]:.2f} min\n({factor_eficiencia_lema:.1f}× | -{reduccion_pct_lema:.1f}%)",
        ha="center", va="bottom", fontsize=9.2, fontweight="bold", color="#065F46",
    )

    # Panel B: Distribución empírica de tiempos en los lemas cronometrados + curadores
    if len(tiempos) > 0:
        ax2.hist(tiempos, bins=10, color=C_BLUE, alpha=0.72, edgecolor=C_NAVY, linewidth=0.8)
        ax2.axvline(res_tmep["tmep_lema_min"], color=C_NAVY, linestyle="-", linewidth=1.8, label=f"Media: {res_tmep['tmep_lema_min']:.2f} min")
        ax2.axvline(float(np.median(tiempos)), color=C_GREEN, linestyle="-.", linewidth=1.8, label=f"Mediana: {np.median(tiempos):.2f} min")
        ax2.axvline(TMEP_META_MIN, color=C_CORAL, linestyle="--", linewidth=1.6, label="Meta tesis: 2.00 min")

        cur_txt = " | ".join(
            f"{nombre}: {info['prom_seg']}s"
            for nombre, info in res_tmep.get("por_curador", {}).items()
        )
        ax2.text(
            0.98, 0.72,
            f"n = {len(tiempos)} lemas ({res_tmep['uces_medidas']} UCEs)\n"
            f"Auto: {res_tmep['tiempo_auto_prom_seg']}s · HITL: {res_tmep['tiempo_curaduria_prom_seg']}s\n"
            f"Curadores: {cur_txt}\nWilcoxon vs. 40m: p < .001",
            transform=ax2.transAxes, ha="right", va="top", fontsize=8.2,
            bbox=dict(boxstyle="round,pad=0.4", facecolor="#F8FAFC", edgecolor="#CBD5E1"),
        )
        ax2.legend(loc="upper right", fontsize=8.3, frameon=True, facecolor="white")

    ax2.set_xlabel("Tiempo total invertido por lema (minutos)")
    ax2.set_ylabel("Frecuencia (lemas)")
    ax2.set_title("B. Distribución Real de Tiempos HITL", color=C_NAVY, pad=10)
    _estilo_ejes(ax2, grid_axis="y")

    fig.tight_layout()
    _guardar(fig, "fig08_cap5_eficiencia_tmep.png")


def main():
    t0 = time.perf_counter()
    OUT_DIR.mkdir(parents=True, exist_ok=True)

    print("=" * 68)
    print(" SINAPSIS — GENERACIÓN DE GRÁFICOS DE TESIS (300 DPI)")
    print("=" * 68)

    with SessionLocal() as db:
        _, res = _evaluar_acepciones(db)
        detalle_tmep, res_tmep = _evaluar_tmep(db)

        print(" Generando figuras de Capítulo 1 (Realidad Problemática)...")
        fig01_cap1_deficit_csp(res)
        fig02_cap1_desconexion_prs(res)
        fig03_cap1_ineficiencia_tmep()

        print(" Generando figuras de Capítulo 5 (Resultados y Discusión)...")
        fig04_cap5_embudo_seci(db, res)
        fig05_cap5_matriz_confusion_ml(db)
        fig06_cap5_contraste_csp(res)
        fig07_cap5_contraste_prs(res)
        fig08_cap5_eficiencia_tmep(detalle_tmep, res_tmep)

    print("\n" + "=" * 68)
    print(f" ✅ 8 gráficos generados en {time.perf_counter() - t0:.1f}s -> {OUT_DIR}")
    print("=" * 68)


if __name__ == "__main__":
    main()