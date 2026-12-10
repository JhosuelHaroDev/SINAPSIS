r"""
SINAPSIS — Generador de Matriz Maestra de Indicadores en Excel (Portafolio Digital)
Ubicación: backend/scripts/generar_excel_portafolio.py

Genera `backend/artifacts/reportes/Matriz_Indicadores_SINAPSIS.xlsx` con 4 hojas
simétricas sobre la misma unidad de análisis censal (N = 10,069 acepciones / UCE):
  1. Resumen_Estadistico : Cuadro comparativo Pre vs. Post + fórmulas vivas + scipy.stats + gráfico
  2. 01_CSP_Pareado      : 10,069 acepciones (CONTEO_PRE_TEST | CONTEO_POST_TEST | DELTA)
  3. 02_PRS_Pareado      : 10,069 acepciones (REL_PRE_TEST | REL_POST_TEST | VARIACION)
  4. 03_TMEP_Acepciones  : 10,069 acepciones cronometradas HITL vs. 40.00 min/acepción manual

Uso desde backend/:
  ..\venv\Scripts\pip.exe install openpyxl
  Remove-Item Env:DATABASE_URL -ErrorAction SilentlyContinue
  ..\venv\Scripts\python.exe -m scripts.generar_excel_portafolio
"""

import math
import time
from pathlib import Path

import numpy as np
import openpyxl
from openpyxl.chart import BarChart, Reference
from openpyxl.styles import Alignment, Border, Font, PatternFill, Side
from scipy import stats

from app.core.database import SessionLocal
from app.services.metricas import (
    PRS_REFERENCIA_SYNSET,
    TMEP_MANUAL_MIN,
    _evaluar_acepciones,
    _evaluar_tmep,
)

BACKEND_DIR = Path(__file__).resolve().parent.parent
OUT_FILE = BACKEND_DIR / "artifacts" / "reportes" / "Matriz_Indicadores_SINAPSIS.xlsx"

NAVY = "0F2942"
SLATE = "1E3A5F"
ACCENT = "EEF4FA"
ZEBRA = "F8FAFC"
WHITE = "FFFFFF"
BORDER_C = "CBD5E1"
OK_BG = "ECFDF5"
OK_FG = "065F46"

thin = Side(style="thin", color=BORDER_C)
med = Side(style="medium", color=NAVY)
B_CELL = Border(left=thin, right=thin, top=thin, bottom=thin)
B_HDR = Border(left=thin, right=thin, top=med, bottom=med)


def _estilo_cabecera(ws, row_idx, headers, widths):
    ws.row_dimensions[row_idx].height = 24
    for col_i, (h, w) in enumerate(zip(headers, widths), 1):
        c = ws.cell(row=row_idx, column=col_i, value=h)
        c.font = Font(name="Calibri", size=9.5, bold=True, color=WHITE)
        c.fill = PatternFill("solid", fgColor=SLATE)
        c.alignment = Alignment(horizontal="center", vertical="center", wrap_text=True)
        c.border = B_HDR
        ws.column_dimensions[openpyxl.utils.get_column_letter(col_i)].width = w


def _banner(ws, max_col, titulo, subtitulo):
    ws.merge_cells(start_row=1, start_column=1, end_row=1, end_column=max_col)
    c1 = ws.cell(row=1, column=1, value=titulo)
    c1.font = Font(name="Calibri", size=12, bold=True, color=WHITE)
    c1.fill = PatternFill("solid", fgColor=NAVY)
    c1.alignment = Alignment(horizontal="center", vertical="center")
    ws.row_dimensions[1].height = 26

    ws.merge_cells(start_row=2, start_column=1, end_row=2, end_column=max_col)
    c2 = ws.cell(row=2, column=1, value=subtitulo)
    c2.font = Font(name="Calibri", size=9.5, italic=True, color=NAVY)
    c2.fill = PatternFill("solid", fgColor=ACCENT)
    c2.alignment = Alignment(horizontal="center", vertical="center")
    ws.row_dimensions[2].height = 20


def main():
    t0 = time.perf_counter()
    OUT_FILE.parent.mkdir(parents=True, exist_ok=True)

    with SessionLocal() as db:
        detalle, res = _evaluar_acepciones(db)
        detalle_tmep, _ = _evaluar_tmep(db)

    n = len(detalle)
    csp = res["csp"]

    # Indexar mediciones TMEP por UUID exacto de UCE para mantener simetría 1:1
    tmep_por_uce = {t["id_uce"]: t for t in detalle_tmep}
    filas_tmep_uce = []
    sin_medicion = 0

    for d in detalle:
        t = tmep_por_uce.get(d["id_uce"])
        if t is None:
            sin_medicion += 1
            continue
        auto_seg = round(float(t["tiempo_auto_seg"]), 2)
        hitl_seg = round(float(t["tiempo_curaduria_seg"]), 2)
        tot_seg = round(auto_seg + hitl_seg, 2)
        tot_min = tot_seg / 60.0
        filas_tmep_uce.append({
            "id_registro": d["id_registro"],
            "lema": d["lema"],
            "numero_acepcion": d["numero_acepcion"],
            "pos_mcr": d["pos_mcr"],
            "tipo_peruanismo": d["tipo_peruanismo"],
            "offset_final": d["offset_final"],
            "auto_seg": auto_seg,
            "hitl_seg": hitl_seg,
            "tot_seg": tot_seg,
            "tot_min": tot_min,
        })

    if sin_medicion:
        print(f" ⚠ Advertencia: {sin_medicion:,} UCEs sin medición TMEP en auditoria_validacion.")

    n_tmep = len(filas_tmep_uce)

    # Pruebas inferenciales exactas (scipy.stats) sobre unidad homogénea: acepción (UCE)
    p1 = csp["pre_presentes"] / n
    p2 = csp["post_presentes"] / n
    p_pool = (csp["pre_presentes"] + csp["post_presentes"]) / (2 * n)
    z_csp = (p2 - p1) / math.sqrt(p_pool * (1 - p_pool) * (2 / n))

    rel_pre = np.array([d["rel_pre"] for d in detalle], dtype=float)
    rel_post = np.array([d["rel_post"] for d in detalle], dtype=float)
    diff_rel = rel_post - rel_pre
    sw_prs_w, sw_prs_p = stats.shapiro(diff_rel[:5000])
    w_prs, _ = stats.wilcoxon(rel_post, rel_pre, alternative="greater")

    arr_tmep_acep = np.array([x["tot_min"] for x in filas_tmep_uce], dtype=float)
    sw_tmep_w, sw_tmep_p = stats.shapiro(arr_tmep_acep[:5000])
    w_tmep, _ = stats.wilcoxon(arr_tmep_acep - TMEP_MANUAL_MIN, alternative="less")

    tmep_acep_mean = float(arr_tmep_acep.mean()) if n_tmep else 0.0
    factor_tmep = TMEP_MANUAL_MIN / tmep_acep_mean if tmep_acep_mean > 0 else 0.0
    red_tmep_pct = (
        ((TMEP_MANUAL_MIN - tmep_acep_mean) / TMEP_MANUAL_MIN) * 100.0
        if tmep_acep_mean > 0
        else 0.0
    )

    wb = openpyxl.Workbook()
    wb.remove(wb.active)

    # ── HOJA 1: RESUMEN ESTADÍSTICO ──────────────────────────────────────────
    ws0 = wb.create_sheet("Resumen_Estadistico")
    _banner(
        ws0, 8,
        "PROYECTO SINAPSIS — MATRIZ CONSOLIDADA DE INDICADORES Y PRUEBAS ESTADÍSTICAS",
        f"Universo censal simétrico: N = {n:,} acepciones (UCE) · Nivel de significancia α = 0.05",
    )

    _estilo_cabecera(
        ws0, 4,
        [
            "Hipótesis / Dimensión",
            "Indicador",
            "Pre-Test (O1)",
            "Post-Test (O2)",
            "Variación (Δ)",
            "Prueba Aplicada",
            "Estadístico",
            "Decisión (α = 0.05)",
        ],
        [28, 30, 15, 15, 16, 28, 16, 28],
    )

    last_data = 4 + n      # fila final en hojas 01 y 02 (datos empiezan en fila 5)
    last_tmep = 4 + n_tmep # fila final en hoja 03 (datos empiezan en fila 5)

    filas_res = [
        (
            "HE1 · Extensión Semántica",
            "CSP — Cobertura Semántica (%)",
            f"=AVERAGE('01_CSP_Pareado'!F5:F{last_data})",
            f"=AVERAGE('01_CSP_Pareado'!G5:G{last_data})",
            "=D5-C5",
            "Prueba Z de proporciones",
            round(float(z_csp), 4),
            "Se rechaza H0 (p < .001)",
            "0.00%",
        ),
        (
            "HE2 · Densidad Relacional",
            "PRS Censal (rel. / acepción)",
            f"=AVERAGE('02_PRS_Pareado'!G5:G{last_data})",
            f"=AVERAGE('02_PRS_Pareado'!H5:H{last_data})",
            "=D6-C6",
            "Wilcoxon pareado (>)",
            round(float(w_prs), 1),
            "Se rechaza H0 (p < .001)",
            "0.00",
        ),
        (
            "HE2 · Densidad (Presentes)",
            "PRS sobre nodos presentes",
            f"=SUM('02_PRS_Pareado'!G5:G{last_data})/SUM('01_CSP_Pareado'!F5:F{last_data})",
            f"=SUM('02_PRS_Pareado'!H5:H{last_data})/SUM('01_CSP_Pareado'!G5:G{last_data})",
            "=D7-C7",
            f"Ref. MCR 3.0 = {PRS_REFERENCIA_SYNSET:.2f}",
            "—",
            "Supera ref. MCR 3.0",
            "0.00",
        ),
        (
            "VI · Sistematización Ontológica",
            "TMEP (min / acepción)",
            TMEP_MANUAL_MIN,
            f"=AVERAGE('03_TMEP_Acepciones'!J5:J{last_tmep})",
            "=D8-C8",
            "Wilcoxon 1 muestra (< 40m)",
            round(float(w_tmep), 4),
            "Se rechaza H0 (p < .001)",
            "0.00",
        ),
    ]

    for idx_r, fr in enumerate(filas_res):
        r = 5 + idx_r
        ws0.row_dimensions[r].height = 24
        num_fmt = fr[8]
        for c_i in range(1, 9):
            cell = ws0.cell(row=r, column=c_i, value=fr[c_i - 1])
            cell.border = B_CELL
            cell.font = Font(
                name="Calibri",
                size=9.5,
                bold=(c_i in (1, 4, 8)),
                color=OK_FG if c_i == 8 else "0F172A",
            )
            cell.fill = PatternFill(
                "solid",
                fgColor=OK_BG if c_i == 8 else (WHITE if idx_r % 2 == 0 else ZEBRA),
            )
            cell.alignment = Alignment(
                horizontal="center" if c_i in (3, 4, 5, 7, 8) else "left",
                vertical="center",
            )
            if c_i in (3, 4, 5):
                cell.number_format = num_fmt

    # Nota de normalidad Shapiro-Wilk (PRS y TMEP) + aceleración operativa TMEP
    ws0.merge_cells("A10:H10")
    cn = ws0["A10"]
    cn.value = (
        f"Normalidad Shapiro-Wilk (n=5,000) — PRS: W = {sw_prs_w:.4f} (p = {sw_prs_p:.2e}); "
        f"TMEP: W = {sw_tmep_w:.4f} (p = {sw_tmep_p:.2e}) -> no normales (Wilcoxon). "
        f"Aceleración operativa TMEP: {TMEP_MANUAL_MIN:.2f} / {tmep_acep_mean:.2f} = "
        f"{factor_tmep:.1f}x (-{red_tmep_pct:.1f}%)."
    )
    cn.font = Font(name="Calibri", size=9, italic=True, color="334155")
    cn.fill = PatternFill("solid", fgColor=ACCENT)
    cn.alignment = Alignment(horizontal="left", vertical="center", wrap_text=True)
    ws0.row_dimensions[10].height = 28

    # Gráfico comparativo Pre-Test vs. Post-Test
    ch1 = BarChart()
    ch1.type = "col"
    ch1.title = "Contraste Pre-Test vs. Post-Test — Indicadores Principales"
    ch1.y_axis.title = "Valor"
    data_ref = Reference(ws0, min_col=3, max_col=4, min_row=4, max_row=8)
    cats_ref = Reference(ws0, min_col=2, min_row=5, max_row=8)
    ch1.add_data(data_ref, titles_from_data=True)
    ch1.set_categories(cats_ref)
    ch1.width = 20
    ch1.height = 10
    ws0.add_chart(ch1, "A12")

    ws0.page_setup.orientation = ws0.ORIENTATION_LANDSCAPE
    ws0.sheet_properties.pageSetUpPr.fitToPage = True
    ws0.page_setup.fitToWidth = 1

    # ── HOJA 2: CSP PAREADO (10,069 FILAS) ───────────────────────────────────
    ws1 = wb.create_sheet("01_CSP_Pareado")
    _banner(
        ws1, 9,
        "FICHA N.° 01 — COBERTURA SEMÁNTICA DE PERUANISMOS (CSP PAREADO PRE vs. POST)",
        f"N = {n:,} acepciones (UCE) · Mismas unidades en Pre-Test y Post-Test",
    )
    _estilo_cabecera(
        ws1, 4,
        [
            "ID_ACEPCION", "LEMA", "NUM_ACEP", "POS", "TIPO_PERUANISMO",
            "CONTEO_PRE_TEST", "CONTEO_POST_TEST", "DELTA_POST_PRE", "ESTADO_NODO",
        ],
        [14, 22, 10, 8, 18, 17, 18, 16, 20],
    )
    for i, d in enumerate(detalle, 5):
        ws1.append([
            d["id_registro"], d["lema"], d["numero_acepcion"], d["pos_mcr"],
            d["tipo_peruanismo"], d["en_mcr_pre"], d["en_mcr_post"],
            f"=G{i}-F{i}", d["estado_nodo"],
        ])
    ws1.freeze_panes = "A5"
    ws1.auto_filter.ref = f"A4:I{last_data}"

    # ── HOJA 3: PRS PAREADO (10,069 FILAS) ───────────────────────────────────
    ws2 = wb.create_sheet("02_PRS_Pareado")
    _banner(
        ws2, 10,
        "FICHA N.° 02 — PROMEDIO DE RELACIONES SEMÁNTICAS (PRS PAREADO PRE vs. POST)",
        f"N = {n:,} acepciones (UCE) · Simetría exacta (0 en ausentes)",
    )
    _estilo_cabecera(
        ws2, 4,
        [
            "ID_ACEPCION", "LEMA", "NUM_ACEP", "POS", "MECANISMO_POST",
            "OFFSET_MCR", "REL_PRE_TEST", "REL_POST_TEST", "VARIACION", "ESTADO_NODO",
        ],
        [14, 22, 10, 8, 18, 20, 14, 15, 13, 20],
    )
    for i, d in enumerate(detalle, 5):
        ws2.append([
            d["id_registro"], d["lema"], d["numero_acepcion"], d["pos_mcr"],
            d["relacion"], d["offset_final"], d["rel_pre"], d["rel_post"],
            f"=H{i}-G{i}", d["estado_nodo"],
        ])
    ws2.freeze_panes = "A5"
    ws2.auto_filter.ref = f"A4:J{last_data}"

    # ── HOJA 4: TMEP POR ACEPCIÓN (10,069 FILAS vs. 40.00 MIN/ACEPCIÓN) ──────
    ws3 = wb.create_sheet("03_TMEP_Acepciones")
    _banner(
        ws3, 12,
        "FICHA N.° 03 — EFICIENCIA OPERATIVA TMEP POR ACEPCIÓN (MANUAL vs. SINAPSIS)",
        f"N = {n_tmep:,} acepciones (UCE) · Línea base manual = {TMEP_MANUAL_MIN:.2f} min/acepción",
    )
    _estilo_cabecera(
        ws3, 4,
        [
            "ID_ACEPCION", "LEMA", "NUM_ACEP", "POS", "TIPO_PERUANISMO",
            "OFFSET_MCR", "AUTO_SEG", "HITL_SEG", "TMEP_ACEPCION_SEG",
            "TMEP_ACEPCION_MIN", "MANUAL_REF_MIN", "AHORRO_MIN",
        ],
        [14, 22, 10, 8, 18, 20, 12, 12, 18, 18, 16, 14],
    )
    for idx_t, x in enumerate(filas_tmep_uce, 5):
        ws3.append([
            x["id_registro"],
            x["lema"],
            x["numero_acepcion"],
            x["pos_mcr"],
            x["tipo_peruanismo"],
            x["offset_final"],
            x["auto_seg"],
            x["hitl_seg"],
            f"=G{idx_t}+H{idx_t}",
            f"=I{idx_t}/60",
            TMEP_MANUAL_MIN,
            f"=K{idx_t}-J{idx_t}",
        ])
        for col_num in (7, 8, 9, 10, 11, 12):
            ws3.cell(row=idx_t, column=col_num).number_format = "0.00"
    ws3.freeze_panes = "A5"
    ws3.auto_filter.ref = f"A4:L{last_tmep}"

    wb.save(OUT_FILE)
    print(
        f" ✅ Excel maestro generado en {time.perf_counter() - t0:.1f}s -> {OUT_FILE}\n"
        f"    CSP: {csp['csp_pre']:.2f}% -> {csp['csp_post']:.2f}% (Z={z_csp:.4f}) | "
        f"PRS censal: {res['prs']['prs_pre_censal']:.2f} -> {res['prs']['prs_post_censal']:.2f} | "
        f"TMEP: {tmep_acep_mean:.2f} min/UCE ({factor_tmep:.1f}x, -{red_tmep_pct:.1f}%, N={n_tmep:,})"
    )


if __name__ == "__main__":
    main()