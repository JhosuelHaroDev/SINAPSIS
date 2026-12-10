"""
SINAPSIS — Análisis Inferencial y Contrastación de Hipótesis (Capítulo 5)
Ubicación: backend/app/evaluation/analisis_estadistico.py

Ejecuta las pruebas definidas en la Sección 4.6 de la tesis (alfa = 0.05):
  - HE1 (CSP) : Prueba Z para diferencia de proporciones (Pre vs. Post).
  - HE2 (PRS) : Normalidad (Shapiro-Wilk) -> T-Student pareada o Wilcoxon.
  - VI (TMEP) : Normalidad (Shapiro-Wilk) -> T-Student 1 muestra o Wilcoxon
                frente a la línea base manual de 40.0 min/lema.

Uso desde backend/:
    ..\venv\Scripts\python.exe -m app.evaluation.analisis_estadistico
"""

from pathlib import Path
import math
import numpy as np
from scipy import stats

from app.core.database import SessionLocal
from app.services.metricas import (
    _evaluar_acepciones,
    _evaluar_tmep,
    TMEP_MANUAL_LEMA_MIN,
)

ALFA = 0.05
SALIDA = Path(__file__).resolve().parent.parent.parent / "artifacts" / "reportes" / "analisis_estadistico_cap5.md"


def _prueba_z_proporciones(x1: int, n1: int, x2: int, n2: int):
    if n1 == 0 or n2 == 0:
        return None, None
    p1, p2 = x1 / n1, x2 / n2
    p_pool = (x1 + x2) / (n1 + n2)
    se = math.sqrt(p_pool * (1 - p_pool) * (1 / n1 + 1 / n2))
    if se == 0:
        return 0.0, 1.0
    z = (p2 - p1) / se
    p_val = 2 * (1 - stats.norm.cdf(abs(z)))
    return float(z), float(p_val)


def _prueba_pareada(pre: np.ndarray, post: np.ndarray):
    diff = post - pre
    if len(diff) < 3:
        return {"error": f"Muestra insuficiente (n={len(diff)} < 3)."}
    if np.all(diff == diff[0]):
        return {"error": "Todas las diferencias son idénticas (varianza = 0)."}

    # Shapiro-Wilk (muestra de hasta 5,000 si n es mayor, por límite del test)
    muestra_sw = diff[:5000] if len(diff) > 5000 else diff
    sw_stat, sw_p = stats.shapiro(muestra_sw)
    es_normal = bool(sw_p > ALFA)

    if es_normal:
        stat, p_val = stats.ttest_rel(post, pre)
        prueba = "T de Student para muestras relacionadas"
    else:
        stat, p_val = stats.wilcoxon(post, pre, alternative="greater")
        prueba = "Wilcoxon (rangos con signo, unilateral >)"

    return {
        "n": int(len(diff)),
        "media_pre": float(np.mean(pre)),
        "media_post": float(np.mean(post)),
        "mediana_pre": float(np.median(pre)),
        "mediana_post": float(np.median(post)),
        "shapiro_W": float(sw_stat),
        "shapiro_p": float(sw_p),
        "es_normal": es_normal,
        "prueba": prueba,
        "estadistico": float(stat),
        "p_valor": float(p_val),
        "significativo": bool(p_val < ALFA),
    }


def main():
    with SessionLocal() as db:
        detalle, res = _evaluar_acepciones(db)
        detalle_tmep, _ = _evaluar_tmep(db)

    n = len(detalle)
    csp = res["csp"]
    prs = res["prs"]

    # 1) HE1 — Prueba Z de proporciones para CSP
    z_csp, p_csp = _prueba_z_proporciones(
        csp["pre_presentes"], n, csp["post_presentes"], n
    )

    # 2) HE2 — PRS pareado por acepción
    rel_pre = np.array([d["rel_pre"] for d in detalle], dtype=float)
    rel_post = np.array([d["rel_post"] for d in detalle], dtype=float)
    res_prs = _prueba_pareada(rel_pre, rel_post)

    # 3) VI — TMEP por lema vs. 40.0 min manual
    por_lema = {}
    for d in detalle_tmep:
        k = d["lema"].strip().lower()
        por_lema[k] = por_lema.get(k, 0.0) + d["tiempo_total_min"]
    tiempos_lema = np.array(list(por_lema.values()), dtype=float)

    if len(tiempos_lema) >= 3 and not np.all(tiempos_lema == tiempos_lema[0]):
        sw_t, sw_tp = stats.shapiro(tiempos_lema[:5000])
        if sw_tp > ALFA:
            t_stat, t_p = stats.ttest_1samp(tiempos_lema, popmean=TMEP_MANUAL_LEMA_MIN)
            t_p_uni = float(t_p / 2) if t_stat < 0 else 1.0
            prueba_t = "T de Student (1 muestra < 40 min)"
        else:
            t_stat, t_p_uni = stats.wilcoxon(tiempos_lema - TMEP_MANUAL_LEMA_MIN, alternative="less")
            prueba_t = "Wilcoxon (1 muestra < 40 min)"
        eval_tmep = {
            "n_lemas": len(tiempos_lema),
            "media_min": float(np.mean(tiempos_lema)),
            "mediana_min": float(np.median(tiempos_lema)),
            "shapiro_p": float(sw_tp),
            "prueba": prueba_t,
            "estadistico": float(t_stat),
            "p_valor": float(t_p_uni),
            "significativo": bool(t_p_uni < ALFA),
        }
    else:
        eval_tmep = {"error": f"Muestra TMEP insuficiente (lemas medidos={len(tiempos_lema)} < 3)."}

    # Construir reporte Markdown
    lineas = [
        "# Análisis Inferencial y Contrastación de Hipótesis — SINAPSIS (Cap. 5)",
        "",
        f"- **Acepciones evaluadas (N):** {n:,}",
        f"- **Nivel de significancia:** α = {ALFA}",
        "",
        "## 1. HE1 — Cobertura Semántica de Peruanismos (CSP)",
        f"- **CSP Pre-Test:** {csp['csp_pre']:.2f}% ({csp['pre_presentes']:,}/{n:,})",
        f"- **CSP Post-Test:** {csp['csp_post']:.2f}% ({csp['post_presentes']:,}/{n:,}) | Δ = +{csp['delta_csp_pp']:.2f} pp",
    ]
    if z_csp is not None:
        veredicto = "SE RECHAZA H0 (mejora significativa)" if p_csp < ALFA else "No significativa aún"
        lineas.append(f"- **Prueba Z de proporciones:** Z = {z_csp:.4f}, p = {p_csp:.6e} → **{veredicto}**")

    lineas.append("\n## 2. HE2 — Promedio de Relaciones Semánticas (PRS)")
    if "error" in res_prs:
        lineas.append(f"- ⚠️ {res_prs['error']}")
    else:
        veredicto = "SE RECHAZA H0 (mejora significativa)" if res_prs["significativo"] else "No significativa aún"
        lineas.extend([
            f"- **PRS Censal Pre → Post:** {res_prs['media_pre']:.2f} → {res_prs['media_post']:.2f}",
            f"- **Normalidad (Shapiro-Wilk):** W = {res_prs['shapiro_W']:.4f}, p = {res_prs['shapiro_p']:.6e} ({'Normal' if res_prs['es_normal'] else 'No normal'})",
            f"- **Prueba aplicada:** {res_prs['prueba']} → estadístico = {res_prs['estadistico']:.4f}, p = {res_prs['p_valor']:.6e} → **{veredicto}**",
        ])

    lineas.append("\n## 3. VI — Eficiencia Operativa (TMEP vs. 40 min manual)")
    if "error" in eval_tmep:
        lineas.append(f"- ⚠️ {eval_tmep['error']}")
    else:
        veredicto = "SE RECHAZA H0 (reducción significativa)" if eval_tmep["significativo"] else "No significativa aún"
        factor_eficiencia_lema = (
            TMEP_MANUAL_LEMA_MIN / eval_tmep["media_min"]
            if eval_tmep["media_min"] > 0
            else 0.0
        )
        reduccion_pct_lema = (
            (TMEP_MANUAL_LEMA_MIN - eval_tmep["media_min"]) / TMEP_MANUAL_LEMA_MIN * 100
        )
        lineas.extend([
            f"- **Lemas cronometrados:** {eval_tmep['n_lemas']:,}",
            f"- **TMEP promedio:** {eval_tmep['media_min']:.2f} min/lema (mediana: {eval_tmep['mediana_min']:.2f} min) vs. {TMEP_MANUAL_LEMA_MIN:.1f} min manual",
            f"- **Factor de eficiencia:** {factor_eficiencia_lema:.1f}x (-{reduccion_pct_lema:.1f}%)",
            f"- **Prueba aplicada:** {eval_tmep['prueba']} → estadístico = {eval_tmep['estadistico']:.4f}, p = {eval_tmep['p_valor']:.6e} → **{veredicto}**",
        ])

    reporte = "\n".join(lineas) + "\n"
    SALIDA.parent.mkdir(parents=True, exist_ok=True)
    SALIDA.write_text(reporte, encoding="utf-8")
    print(reporte)
    print(f" ✅ Reporte guardado en: {SALIDA}")


if __name__ == "__main__":
    main()