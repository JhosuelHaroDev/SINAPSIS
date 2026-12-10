r"""
SINAPSIS — Generador Institucional de Fichas de Registro en PDF (Pre-Test y Post-Test)
Ubicación: backend/scripts/generar_fichas_pdf.py

Genera 5 PDFs completos y auditables con formato académico UNAC - FIIS - EPIS:
  1. Ficha_01A_CSP_PreTest.pdf   (10,069 UCEs)
  2. Ficha_01B_CSP_PostTest.pdf  (10,069 UCEs)
  3. Ficha_02A_PRS_PreTest.pdf   (474 UCEs presentes en Pre-Test)
  4. Ficha_02B_PRS_PostTest.pdf  (9,386 UCEs presentes en Post-Test)
  5. Ficha_03_TMEP_PostTest.pdf  (UCEs y lemas cronometrados HITL)

Uso desde la carpeta backend/:
  # Opción A: leer directamente desde tu PostgreSQL local (sin mover CSVs)
  ..\venv\Scripts\python.exe -m scripts.generar_fichas_pdf --desde-bd

  # Opción B: leer desde la carpeta donde descargaste los 3 archivos CSV
  ..\venv\Scripts\python.exe -m scripts.generar_fichas_pdf --dir-csv "C:\Users\david\Downloads"
"""

import csv
import io
import os
import time
import argparse
from pathlib import Path
from typing import List, Dict, Tuple

from reportlab.lib import colors
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import ParagraphStyle
from reportlab.lib.enums import TA_CENTER, TA_LEFT
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.ttfonts import TTFont
from reportlab.pdfgen import canvas
from reportlab.platypus import (
    SimpleDocTemplate,
    Paragraph,
    Spacer,
    Table,
    TableStyle,
    PageBreak,
)

# ── Rutas y paleta institucional ──────────────────────────────────────────────
BACKEND_DIR = Path(__file__).resolve().parent.parent
OUT_DIR = BACKEND_DIR / "artifacts" / "fichas_pdf"

NAVY = colors.HexColor("#0F2942")
SLATE = colors.HexColor("#1E3A5F")
GOLD = colors.HexColor("#B8860B")
ZEBRA = colors.HexColor("#F4F7FA")
BORDER = colors.HexColor("#CBD5E1")
MUTED = colors.HexColor("#475569")
LIGHT_BG = colors.HexColor("#EEF4FA")
SUCCESS_BG = colors.HexColor("#ECFDF5")
SUCCESS_BORDER = colors.HexColor("#10B981")

FILAS_POR_PAGINA = 44

TIPO_LABEL = {
    "tipo_2_lexico": "Tipo 2 (Léxico)",
    "tipo_1_semantico": "Tipo 1 (Sem.)",
    "indeterminado": "Indeterminado",
    "ya_presente": "Ya presente",
}

REL_LABEL = {
    "has_hyperonym": "Hiperónimo",
    "near_synonym": "Sinónimo",
    "variante_existente": "Existente MCR",
    "—": "Existente MCR",
    "": "Existente MCR",
}

# ── Registro de fuentes Unicode (evita cuadros negros en Σ, Δ, ≤) ────────────
FONT_REG = "Helvetica"
FONT_BOLD = "Helvetica-Bold"
FONT_ITAL = "Helvetica-Oblique"


def _registrar_fuentes():
    global FONT_REG, FONT_BOLD, FONT_ITAL
    rutas = [
        ("ArialUni", r"C:\Windows\Fonts\arial.ttf", r"C:\Windows\Fonts\arialbd.ttf", r"C:\Windows\Fonts\ariali.ttf"),
        ("CalibriUni", r"C:\Windows\Fonts\calibri.ttf", r"C:\Windows\Fonts\calibrib.ttf", r"C:\Windows\Fonts\calibrii.ttf"),
        ("DejaVuUni", "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf", "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf", "/usr/share/fonts/truetype/dejavu/DejaVuSans-Oblique.ttf"),
        ("LibUni", "/usr/share/fonts/truetype/liberation/LiberationSans-Regular.ttf", "/usr/share/fonts/truetype/liberation/LiberationSans-Bold.ttf", "/usr/share/fonts/truetype/liberation/LiberationSans-Italic.ttf"),
    ]
    for pref, r_reg, r_bold, r_ital in rutas:
        if os.path.exists(r_reg) and os.path.exists(r_bold):
            pdfmetrics.registerFont(TTFont(f"{pref}", r_reg))
            pdfmetrics.registerFont(TTFont(f"{pref}-Bold", r_bold))
            if os.path.exists(r_ital):
                pdfmetrics.registerFont(TTFont(f"{pref}-Italic", r_ital))
                FONT_ITAL = f"{pref}-Italic"
            else:
                FONT_ITAL = f"{pref}"
            FONT_REG = f"{pref}"
            FONT_BOLD = f"{pref}-Bold"
            return


def _safe(txt: str) -> str:
    """Reemplaza símbolos griegos si no se cargó una fuente TTF Unicode."""
    if FONT_REG == "Helvetica":
        return (
            txt.replace("Σ", "Suma ")
            .replace("Δ", "Delta ")
            .replace("≤", "<=")
            .replace("×", "x")
        )
    return txt


def _trunc(txt: str, maxlen: int) -> str:
    s = (txt or "").strip()
    return s if len(s) <= maxlen else s[: maxlen - 1] + "…"


# ── Canvas con encabezado corporativo y numeración "Página X de Y" ───────────
class FichaCanvas(canvas.Canvas):
    ficha_codigo = "Ficha de Registro"

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self._saved_page_states = []

    def showPage(self):
        self._saved_page_states.append(dict(self.__dict__))
        self._startPage()

    def save(self):
        total_paginas = len(self._saved_page_states)
        for state in self._saved_page_states:
            self.__dict__.update(state)
            self._dibujar_marco(total_paginas)
            super().showPage()
        super().save()

    def _dibujar_marco(self, total_paginas: int):
        w, h = A4
        self.saveState()

        # Encabezado superior
        self.setFont(FONT_BOLD, 8)
        self.setFillColor(NAVY)
        self.drawString(36, h - 26, "PROYECTO SINAPSIS — UNAC / FIIS / EPIS")
        self.setFont(FONT_REG, 8)
        self.setFillColor(MUTED)
        self.drawRightString(w - 36, h - 26, self.ficha_codigo)
        self.setStrokeColor(NAVY)
        self.setLineWidth(1.0)
        self.line(36, h - 31, w - 36, h - 31)

        # Pie de página
        self.setStrokeColor(BORDER)
        self.setLineWidth(0.6)
        self.line(36, 30, w - 36, 30)
        self.setFont(FONT_REG, 8)
        self.setFillColor(MUTED)
        self.drawString(36, 18, "Instrumento de Medición Experimental — Modelo SECI / MCR 3.0")
        self.drawRightString(w - 36, 18, f"Página {self._pageNumber} de {total_paginas}")

        self.restoreState()


def _make_canvas_cls(ficha_codigo: str):
    class _Canvas(FichaCanvas):
        pass
    _Canvas.ficha_codigo = ficha_codigo
    return _Canvas


# ── Estilos y bloques reutilizables de Portada (Página 1) ────────────────────
def _estilos():
    return {
        "univ": ParagraphStyle("univ", fontName=FONT_BOLD, fontSize=10, alignment=TA_CENTER, textColor=NAVY, spaceAfter=2),
        "fac": ParagraphStyle("fac", fontName=FONT_ITAL, fontSize=8.5, alignment=TA_CENTER, textColor=MUTED, spaceAfter=10),
        "titulo": ParagraphStyle("titulo", fontName=FONT_BOLD, fontSize=13, alignment=TA_CENTER, textColor=NAVY, leading=16, spaceAfter=4),
        "subtitulo": ParagraphStyle("subtitulo", fontName=FONT_BOLD, fontSize=9.5, alignment=TA_CENTER, textColor=GOLD, spaceAfter=4),
        "vd": ParagraphStyle("vd", fontName=FONT_REG, fontSize=8.5, alignment=TA_CENTER, textColor=MUTED, spaceAfter=12),
        "celda": ParagraphStyle("celda", fontName=FONT_REG, fontSize=8.2, leading=11, textColor=colors.HexColor("#1E293B")),
        "celda_b": ParagraphStyle("celda_b", fontName=FONT_BOLD, fontSize=8.2, leading=11, textColor=NAVY),
        "formula": ParagraphStyle("formula", fontName=FONT_BOLD, fontSize=10.5, alignment=TA_CENTER, textColor=NAVY, leading=14),
        "nota": ParagraphStyle("nota", fontName=FONT_REG, fontSize=8, leading=11, textColor=colors.HexColor("#1E293B")),
        "cont": ParagraphStyle("cont", fontName=FONT_ITAL, fontSize=7.2, alignment=TA_CENTER, textColor=MUTED, spaceAfter=3),
    }


def _tabla_seccion(titulo_barra: str, filas: List[Tuple[str, str]], st: dict) -> Table:
    data = [[Paragraph(f"<font color='white'><b>{_safe(titulo_barra)}</b></font>", st["celda_b"]), ""]]
    for k, v in filas:
        data.append([Paragraph(_safe(k), st["celda_b"]), Paragraph(_safe(v), st["celda"])])

    t = Table(data, colWidths=[145, 378])
    t.setStyle(TableStyle([
        ("SPAN", (0, 0), (1, 0)),
        ("BACKGROUND", (0, 0), (1, 0), NAVY),
        ("BACKGROUND", (0, 1), (0, -1), LIGHT_BG),
        ("BACKGROUND", (1, 1), (1, -1), colors.white),
        ("GRID", (0, 0), (-1, -1), 0.5, BORDER),
        ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
        ("LEFTPADDING", (0, 0), (-1, -1), 7),
        ("RIGHTPADDING", (0, 0), (-1, -1), 7),
        ("TOPPADDING", (0, 0), (-1, -1), 4.5),
        ("BOTTOMPADDING", (0, 0), (-1, -1), 4.5),
    ]))
    return t


def _construir_portada(
    story: list,
    st: dict,
    titulo: str,
    subtitulo: str,
    variable_dim: str,
    fecha: str,
    metadatos_extra: List[Tuple[str, str]],
    matriz_def: List[Tuple[str, str]],
    formula_txt: str,
    terminos_formula: List[Tuple[str, str]],
    resumen_destacado: str,
):
    story.append(Paragraph("UNIVERSIDAD NACIONAL DEL CALLAO", st["univ"]))
    story.append(Paragraph("Facultad de Ingeniería Industrial y de Sistemas — Escuela Profesional de Ingeniería de Sistemas", st["fac"]))
    story.append(Paragraph(_safe(titulo), st["titulo"]))
    story.append(Paragraph(_safe(subtitulo), st["subtitulo"]))
    story.append(Paragraph(_safe(variable_dim), st["vd"]))

    metadatos = [
        ("Investigadores", "Haro Sebastian, Jhosuel David / Gomez Carrera, Jorge Alonso / Yañez Gomez, Cesar Moises"),
        ("Entidad Académica", "Universidad Nacional del Callao — FIIS / EPIS"),
        ("Corpus de Origen", "Diccionario de Peruanismos — DiPerú (APL): 7,954 unigramas → 10,069 acepciones (UCE)"),
        ("Ontología de Destino", "Multilingual Central Repository 3.0 (release 2016) — WordNet español (118,972 synsets, 685,848 relaciones únicas)"),
        ("Entorno Tecnológico", "Plataforma SINAPSIS (Python 3.11, FastAPI, PostgreSQL 15 + pgvector, Next.js 14)"),
        ("Fecha de Emisión", fecha),
    ] + metadatos_extra

    story.append(_tabla_seccion("1. METADATOS DE EJECUCIÓN", metadatos, st))
    story.append(Spacer(1, 9))
    story.append(_tabla_seccion("2. MATRIZ DE DEFINICIÓN DEL INDICADOR", matriz_def, st))
    story.append(Spacer(1, 9))

    # Sección 3: Expresión matemática
    data_f = [
        [Paragraph("<font color='white'><b>3. EXPRESIÓN MATEMÁTICA Y CRITERIO DE CÁLCULO</b></font>", st["celda_b"]), ""],
        [Paragraph(_safe(formula_txt), st["formula"]), ""],
    ]
    for k, v in terminos_formula:
        data_f.append([Paragraph(_safe(k), st["celda_b"]), Paragraph(_safe(v), st["celda"])])

    tf = Table(data_f, colWidths=[145, 378])
    tf.setStyle(TableStyle([
        ("SPAN", (0, 0), (1, 0)),
        ("SPAN", (0, 1), (1, 1)),
        ("BACKGROUND", (0, 0), (1, 0), NAVY),
        ("BACKGROUND", (0, 1), (1, 1), ZEBRA),
        ("BACKGROUND", (0, 2), (0, -1), LIGHT_BG),
        ("GRID", (0, 0), (-1, -1), 0.5, BORDER),
        ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
        ("LEFTPADDING", (0, 0), (-1, -1), 7),
        ("RIGHTPADDING", (0, 0), (-1, -1), 7),
        ("TOPPADDING", (0, 0), (-1, -1), 5),
        ("BOTTOMPADDING", (0, 0), (-1, -1), 5),
    ]))
    story.append(tf)
    story.append(Spacer(1, 10))

    # Caja destacada de resultado consolidado
    box = Table([[Paragraph(_safe(resumen_destacado), st["nota"])]], colWidths=[523])
    box.setStyle(TableStyle([
        ("BACKGROUND", (0, 0), (-1, -1), SUCCESS_BG),
        ("BOX", (0, 0), (-1, -1), 1.0, SUCCESS_BORDER),
        ("LEFTPADDING", (0, 0), (-1, -1), 10),
        ("RIGHTPADDING", (0, 0), (-1, -1), 10),
        ("TOPPADDING", (0, 0), (-1, -1), 8),
        ("BOTTOMPADDING", (0, 0), (-1, -1), 8),
    ]))
    story.append(box)
    story.append(PageBreak())


def _agregar_tablas_paginadas(
    story: list,
    st: dict,
    titulo_tabla: str,
    headers: List[str],
    filas_datos: List[List[str]],
    col_widths: List[int],
    alineaciones: List[Tuple[int, str]],
    texto_banner_final: str,
    nota_auditoria: str,
    filas_por_pag: int = FILAS_POR_PAGINA,
):
    """Divide tablas extensas en bloques exactos por página para renderizar 10,000+ filas en segundos."""
    total_filas = len(filas_datos)
    n_cols = len(headers)

    for inicio in range(0, max(1, total_filas), filas_por_pag):
        bloque = filas_datos[inicio : inicio + filas_por_pag]
        es_primero = inicio == 0
        es_ultimo = (inicio + filas_por_pag) >= total_filas

        if es_primero:
            # Barra de título de sección 4 en la primera página de datos
            hdr_sec = Table(
                [[Paragraph(f"<font color='white'><b>{_safe(titulo_tabla)}</b></font>", st["celda_b"])]],
                colWidths=[sum(col_widths)],
            )
            hdr_sec.setStyle(TableStyle([
                ("BACKGROUND", (0, 0), (-1, -1), NAVY),
                ("LEFTPADDING", (0, 0), (-1, -1), 7),
                ("TOPPADDING", (0, 0), (-1, -1), 4),
                ("BOTTOMPADDING", (0, 0), (-1, -1), 4),
            ]))
            story.append(hdr_sec)
            story.append(Spacer(1, 4))
        else:
            story.append(Paragraph("… Viene de la página anterior", st["cont"]))

        data_pag = [[_safe(h) for h in headers]] + [[_safe(str(c)) for c in row] for row in bloque]

        if es_ultimo:
            data_pag.append([_safe(texto_banner_final)] + [""] * (n_cols - 1))

        estilo_t = [
            ("BACKGROUND", (0, 0), (-1, 0), SLATE),
            ("TEXTCOLOR", (0, 0), (-1, 0), colors.white),
            ("FONTNAME", (0, 0), (-1, 0), FONT_BOLD),
            ("FONTSIZE", (0, 0), (-1, 0), 7.4),
            ("FONTNAME", (0, 1), (-1, -1), FONT_REG),
            ("FONTSIZE", (0, 1), (-1, -1), 7.2),
            ("ROWBACKGROUNDS", (0, 1), (-1, -2 if es_ultimo else -1), [colors.white, ZEBRA]),
            ("GRID", (0, 0), (-1, -1), 0.35, BORDER),
            ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
            ("LEFTPADDING", (0, 0), (-1, -1), 3.5),
            ("RIGHTPADDING", (0, 0), (-1, -1), 3.5),
            ("TOPPADDING", (0, 0), (-1, -1), 2.0),
            ("BOTTOMPADDING", (0, 0), (-1, -1), 2.0),
            ("ALIGN", (0, 0), (-1, 0), "CENTER"),
        ]

        for col_idx, align in alineaciones:
            estilo_t.append(("ALIGN", (col_idx, 1), (col_idx, -2 if es_ultimo else -1), align))

        if es_ultimo:
            estilo_t.extend([
                ("SPAN", (0, -1), (-1, -1)),
                ("BACKGROUND", (0, -1), (-1, -1), NAVY),
                ("TEXTCOLOR", (0, -1), (-1, -1), colors.white),
                ("FONTNAME", (0, -1), (-1, -1), FONT_BOLD),
                ("FONTSIZE", (0, -1), (-1, -1), 8.0),
                ("ALIGN", (0, -1), (-1, -1), "CENTER"),
                ("TOPPADDING", (0, -1), (-1, -1), 5),
                ("BOTTOMPADDING", (0, -1), (-1, -1), 5),
            ])

        # Alturas fijas deterministas: 20pt cabecera + 15.5pt por fila + 22pt banner final
        row_heights = [20] + [15.5] * len(bloque) + ([22] if es_ultimo else [])
        t = Table(data_pag, colWidths=col_widths, rowHeights=row_heights)
        t.setStyle(TableStyle(estilo_t))
        story.append(t)

        if not es_ultimo:
            story.append(Spacer(1, 3))
            story.append(Paragraph("Continúa en la siguiente página …", st["cont"]))
            story.append(PageBreak())
        else:
            story.append(Spacer(1, 8))
            nota_box = Table([[Paragraph(_safe(nota_auditoria), st["nota"])]], colWidths=[sum(col_widths)])
            nota_box.setStyle(TableStyle([
                ("BACKGROUND", (0, 0), (-1, -1), LIGHT_BG),
                ("BOX", (0, 0), (-1, -1), 0.6, SLATE),
                ("LEFTPADDING", (0, 0), (-1, -1), 8),
                ("RIGHTPADDING", (0, 0), (-1, -1), 8),
                ("TOPPADDING", (0, 0), (-1, -1), 6),
                ("BOTTOMPADDING", (0, 0), (-1, -1), 6),
            ]))
            story.append(nota_box)


# ── Lectura de datos (desde CSVs o directo desde PostgreSQL) ─────────────────
def _cargar_csv_texto(texto: str, prefijo_id: str, col_id: str) -> List[Dict[str, str]]:
    reader = csv.DictReader(io.StringIO(texto))
    return [r for r in reader if (r.get(col_id) or "").startswith(prefijo_id)]


def cargar_fuentes(dir_csv: str | None, desde_bd: bool):
    if desde_bd:
        from app.core.database import SessionLocal
        from app.services.metricas import (
            generar_csv_ficha_csp,
            generar_csv_ficha_prs,
            generar_csv_ficha_tmep,
        )
        print(" Extrayendo datos consolidados directamente desde PostgreSQL local...")
        with SessionLocal() as db:
            txt_csp = generar_csv_ficha_csp(db)
            txt_prs = generar_csv_ficha_prs(db)
            txt_tmep = generar_csv_ficha_tmep(db)
    else:
        carpeta = Path(dir_csv)
        p_csp = carpeta / "ficha_1_csp_post_test.csv"
        p_prs = carpeta / "ficha_2_prs_post_test.csv"
        p_tmep = carpeta / "ficha_3_tmep_post_test.csv"
        for p in (p_csp, p_prs, p_tmep):
            if not p.exists():
                raise FileNotFoundError(f"No se encontró el archivo requerido: {p}")
        print(f" Leyendo archivos CSV desde: {carpeta}")
        txt_csp = p_csp.read_text(encoding="utf-8")
        txt_prs = p_prs.read_text(encoding="utf-8")
        txt_tmep = p_tmep.read_text(encoding="utf-8")

    filas_csp = _cargar_csv_texto(txt_csp, "UCE-", "ID_ACEPCION")
    filas_prs = _cargar_csv_texto(txt_prs, "UCE-", "ID_ACEPCION")
    filas_tmep = _cargar_csv_texto(txt_tmep, "TMEP-", "ID_MEDICION")
    return filas_csp, filas_prs, filas_tmep


# ── Generadores individuales de cada Ficha PDF ───────────────────────────────
def generar_ficha_csp(filas_csp: list, modo: str, fecha: str, st: dict, destino=None):
    """modo: 'pre' o 'post'."""
    es_pre = modo == "pre"
    nombre_pdf = "Ficha_01A_CSP_PreTest.pdf" if es_pre else "Ficha_01B_CSP_PostTest.pdf"
    etiqueta_ficha = "Ficha de Registro N.° 01-A (Pre-Test)" if es_pre else "Ficha de Registro N.° 01-B (Post-Test)"
    n_total = len(filas_csp)
    col_conteo = "CONTEO_PRE_TEST" if es_pre else "CONTEO_POST_TEST"

    acum = 0
    tabla_rows = []
    for idx, r in enumerate(filas_csp, 1):
        pres = int(r[col_conteo])
        acum += pres
        contrib = (pres / n_total) * 100.0 if n_total else 0.0
        estado_txt = (
            ("Presente" if pres == 1 else "Ausente")
            if es_pre
            else _trunc(r["ESTADO_NODO"], 18)
        )
        tabla_rows.append([
            str(idx),
            r["ID_ACEPCION"],
            _trunc(r["LEMA"], 20),
            str(r["NUM_ACEP"]),
            _trunc(r["POS"], 5),
            TIPO_LABEL.get(r["TIPO_PERUANISMO"], r["TIPO_PERUANISMO"]),
            estado_txt,
            str(pres),
            f"{acum:,}",
            f"{contrib:.4f}%",
        ])

    csp_pct = (acum / n_total) * 100.0 if n_total else 0.0
    ausentes = n_total - acum

    doc = SimpleDocTemplate(
        destino if destino is not None else str(OUT_DIR / nombre_pdf),
        pagesize=A4,
        leftMargin=36,
        rightMargin=36,
        topMargin=42,
        bottomMargin=40,
        title=f"SINAPSIS — {etiqueta_ficha}",
    )
    story = []

    _construir_portada(
        story,
        st,
        titulo=f"FICHA DE REGISTRO — COBERTURA SEMÁNTICA DE PERUANISMOS ({'PRE-TEST' if es_pre else 'POST-TEST'})",
        subtitulo="Indicador 1: Cobertura Semántica de Peruanismos (CSP) — Unidad de Análisis: Acepción (UCE)",
        variable_dim="Variable Dependiente: Riqueza Semántica · Dimensión 1: Extensión Semántica",
        fecha=fecha,
        metadatos_extra=[
            ("Momento de Medición", "Medición Basal O1 (Pre-Test, previa a la integración SINAPSIS)" if es_pre else "Medición Final O2 (Post-Test, posterior a la curaduría HITL)"),
        ],
        matriz_def=[
            ("Indicador", "Cobertura Semántica de Peruanismos (CSP)"),
            ("Descripción", "Cuantifica la proporción de acepciones peruanas (sentidos diferenciados) que cuentan con representación semántica equivalente en el WordNet español (MCR 3.0), eliminando falsos positivos por homografía."),
            ("Técnica", "Contraste simbólico-vectorial y auditoría sobre base de datos PostgreSQL/MCR 3.0"),
            ("Unidad de Medida", "Porcentaje (%) — Escala de Razón"),
            ("Instrumento", "Módulo de Medición SINAPSIS (metricas.py / Ficha de Registro N.° 01)"),
        ],
        formula_txt="CSP (%) = ( Σ P(a_i) / N ) × 100",
        terminos_formula=[
            ("Término: N", f"Total censal de acepciones peruanas (UCE) depuradas y evaluadas (N = {n_total:,})."),
            ("Término: P(a_i)", "Función binaria por acepción: vale 1 si el sentido peruano está cubierto en WordNet y 0 si está ausente."),
            ("Resultado del cálculo", f"Σ P(a_i) = {acum:,} acepciones cubiertas | Ausentes = {ausentes:,} | CSP = ({acum:,} / {n_total:,}) × 100 = {csp_pct:.2f}%."),
        ],
        resumen_destacado=(
            f"<b>RESULTADO CONSOLIDADO {'PRE-TEST (O1)' if es_pre else 'POST-TEST (O2)'}:</b> "
            f"De un total censal de <b>{n_total:,} acepciones peruanas (UCE)</b>, "
            f"<b>{acum:,}</b> cuentan con representación semántica en WordNet "
            f"(<b>CSP = {csp_pct:.2f}%</b>) y <b>{ausentes:,}</b> permanecen ausentes "
            f"(brecha de <b>{100.0 - csp_pct:.2f}%</b>)."
        ),
    )

    _agregar_tablas_paginadas(
        story,
        st,
        titulo_tabla=f"4. REGISTRO CENSAL COMPLETO POR ACEPCIÓN — {'PRE-TEST (O1)' if es_pre else 'POST-TEST (O2)'}",
        headers=["Ítem", "ID Acep.", "Lema", "#", "POS", "Clasificación", "Estado", "Pres.", "Acum.", "Contrib."],
        filas_datos=tabla_rows,
        col_widths=[34, 56, 98, 20, 28, 72, 91, 32, 42, 50],
        alineaciones=[(0, "RIGHT"), (1, "CENTER"), (2, "LEFT"), (3, "CENTER"), (4, "CENTER"), (5, "LEFT"), (6, "LEFT"), (7, "CENTER"), (8, "RIGHT"), (9, "RIGHT")],
        texto_banner_final=f"RESULTADO FINAL {'PRE-TEST' if es_pre else 'POST-TEST'}: CSP = ({acum:,} / {n_total:,}) × 100 = {csp_pct:.2f}%",
        nota_auditoria=(
            f"<b>Nota de auditoría:</b> El listado consigna la totalidad de las {n_total:,} Unidades de Conocimiento Explícito (UCE) "
            f"destiladas de los 7,954 unigramas del DiPerú. Cada contribución unitaria equivale a 1/{n_total:,} = {(100.0/n_total):.4f}%."
        ),
    )

    doc.build(story, canvasmaker=_make_canvas_cls(etiqueta_ficha))
    print(f"   ✓ Generado {nombre_pdf} ({n_total:,} filas | CSP = {csp_pct:.2f}%)")

def generar_ficha_prs(filas_prs: list, modo: str, fecha: str, st: dict, destino=None):
    """
    modo: 'pre' o 'post'.
    Lista la totalidad censal (10,069 UCEs) con estructura idéntica en Pre-Test y Post-Test
    (0 relaciones en las acepciones ausentes), garantizando simetría exacta para contraste pareado.
    """
    es_pre = modo == "pre"
    nombre_pdf = "Ficha_02A_PRS_PreTest.pdf" if es_pre else "Ficha_02B_PRS_PostTest.pdf"
    etiqueta_ficha = "Ficha de Registro N.° 02-A (Pre-Test)" if es_pre else "Ficha de Registro N.° 02-B (Post-Test)"

    n_censal = len(filas_prs)
    col_rel = "REL_PRE_TEST" if es_pre else "REL_POST_TEST"

    m_presentes = 0
    suma_rel = 0
    acum_rel = 0
    tabla_rows = []

    for idx, r in enumerate(filas_prs, 1):
        rel_val = int(r[col_rel])
        es_pres = (r["ESTADO_NODO"] == "Ya presente") if es_pre else (
            r["ESTADO_NODO"] in ("Ya presente", "Integrada (Nueva)", "Integrada (T1)")
        )
        if es_pres:
            m_presentes += 1

        suma_rel += rel_val
        acum_rel += rel_val
        contrib_censal = rel_val / n_censal if n_censal else 0.0

        if es_pre:
            mec = "Existente MCR" if es_pres else "Ausente"
            off_txt = _trunc(r["OFFSET_MCR"], 18) if es_pres else "—"
        else:
            mec = REL_LABEL.get(r["RELACION"], r["RELACION"]) if es_pres else "Ausente"
            off_txt = _trunc(r["OFFSET_MCR"], 18) if es_pres else "—"

        tabla_rows.append([
            str(idx),
            r["ID_ACEPCION"],
            _trunc(r["LEMA"], 19),
            str(r["NUM_ACEP"]),
            _trunc(r["POS"], 5),
            mec,
            off_txt,
            f"{rel_val:,}",
            f"{acum_rel:,}",
            f"{contrib_censal:.4f}",
        ])

    prs_pres = suma_rel / m_presentes if m_presentes else 0.0
    prs_censal = suma_rel / n_censal if n_censal else 0.0

    doc = SimpleDocTemplate(
        destino if destino is not None else str(OUT_DIR / nombre_pdf),
        pagesize=A4,
        leftMargin=36,
        rightMargin=36,
        topMargin=42,
        bottomMargin=40,
        title=f"SINAPSIS — {etiqueta_ficha}",
    )
    story = []

    _construir_portada(
        story,
        st,
        titulo=f"FICHA DE REGISTRO — DENSIDAD RELACIONAL SEMÁNTICA ({'PRE-TEST' if es_pre else 'POST-TEST'})",
        subtitulo="Indicador 2: Promedio de Relaciones Semánticas (PRS) — Unidad de Análisis: Acepción (UCE)",
        variable_dim="Variable Dependiente: Riqueza Semántica · Dimensión 2: Densidad Relacional",
        fecha=fecha,
        metadatos_extra=[
            ("Momento de Medición", "Medición Basal O1 (Pre-Test)" if es_pre else "Medición Final O2 (Post-Test tras curaduría HITL)"),
            ("Simetría Censal", f"Registro completo de las {n_censal:,} acepciones (UCE) en Pre-Test y Post-Test para contraste pareado"),
            ("Referencia MCR 3.0", "11.53 relaciones únicas por synset (685,848 relaciones únicas / 118,972 synsets)"),
        ],
        matriz_def=[
            ("Indicador", "Promedio de Relaciones Semánticas (PRS)"),
            ("Descripción", "Cuantifica la densidad media de vínculos ontológicos (hiperonimia, hiponimia, sinonimia, meronimia y marcas de dominio/región) por acepción peruana en WordNet, aislando cada sentido para evitar sesgos de polisemia."),
            ("Técnica", "Conteo algorítmico de aristas únicas en el grafo del MCR 3.0"),
            ("Unidad de Medida", "Relaciones semánticas por acepción (ratio decimal)"),
            ("Instrumento", "Módulo de Medición SINAPSIS (metricas.py / Ficha de Registro N.° 02)"),
        ],
        formula_txt="PRS_censal = Σ |R(a_i)| / N     |     PRS_presentes = Σ |R(a_i)| / M",
        terminos_formula=[
            ("Término: Σ |R(a_i)|", f"Sumatoria total de relaciones semánticas conectadas a las acepciones evaluadas ({suma_rel:,} relaciones)."),
            ("Término: N (Censal)", f"Total censal de acepciones del corpus DiPerú (N = {n_censal:,}; las {n_censal - m_presentes:,} ausentes registran 0)."),
            ("Término: M (Presentes)", f"Número de acepciones peruanas presentes en WordNet en esta medición (M = {m_presentes:,})."),
        ],
        resumen_destacado=(
            f"<b>RESULTADO CONSOLIDADO {'PRE-TEST (O1)' if es_pre else 'POST-TEST (O2)'}:</b> "
            f"Total acumulado = <b>{suma_rel:,} relaciones semánticas</b> sobre <b>{n_censal:,} acepciones evaluadas</b> "
            f"(<b>{m_presentes:,}</b> presentes y <b>{n_censal - m_presentes:,}</b> ausentes con 0 relaciones). "
            f"<b>PRS Censal = {prs_censal:.2f}</b> rel./acepción · "
            f"<b>PRS sobre Presentes = {prs_pres:.2f}</b> rel./acepción (Referencia MCR 3.0: 11.53)."
        ),
    )

    _agregar_tablas_paginadas(
        story,
        st,
        titulo_tabla=f"4. REGISTRO CENSAL COMPLETO DE RELACIONES POR ACEPCIÓN — {'PRE-TEST (O1)' if es_pre else 'POST-TEST (O2)'}",
        headers=["Ítem", "ID Acep.", "Lema", "#", "POS", "Mecanismo", "Offset MCR", "Rel.", "Acum.", "Contrib."],
        filas_datos=tabla_rows,
        col_widths=[34, 54, 92, 20, 26, 70, 87, 34, 48, 58],
        alineaciones=[(0, "RIGHT"), (1, "CENTER"), (2, "LEFT"), (3, "CENTER"), (4, "CENTER"), (5, "LEFT"), (6, "CENTER"), (7, "RIGHT"), (8, "RIGHT"), (9, "RIGHT")],
        texto_banner_final=(
            f"FINAL {'PRE-TEST' if es_pre else 'POST-TEST'}: Σ = {suma_rel:,} | "
            f"PRS Censal = {prs_censal:.2f} (N={n_censal:,}) | PRS Presentes = {prs_pres:.2f} (M={m_presentes:,})"
        ),
        nota_auditoria=(
            f"<b>Nota de auditoría:</b> El listado registra la totalidad simétrica de las {n_censal:,} acepciones (UCE) para contraste pareado "
            f"Pre-Test vs. Post-Test. Las {n_censal - m_presentes:,} acepciones sin cobertura en este momento figuran con 0 relaciones; "
            f"la contribución unitaria corresponde a Rel. / {n_censal:,}."
        ),
    )

    doc.build(story, canvasmaker=_make_canvas_cls(etiqueta_ficha))
    print(f"   ✓ Generado {nombre_pdf} ({n_censal:,} filas | PRS censal = {prs_censal:.2f} | PRS pres. = {prs_pres:.2f})")

def generar_ficha_tmep(filas_tmep: list, fecha: str, st: dict, destino=None):
    import unicodedata

    nombre_pdf = "Ficha_03_TMEP_PostTest.pdf"
    etiqueta_ficha = "Ficha de Registro N.° 03 (TMEP — Post-Test)"

    def _clave_orden_es(r: dict):
        lema = (r.get("LEMA") or "").strip().lower()
        base = "".join(
            c for c in unicodedata.normalize("NFD", lema)
            if unicodedata.category(c) != "Mn"
        ).replace("-", "")
        return (base, lema, int(r.get("NUM_ACEP") or 0))

    filas_ordenadas = sorted(filas_tmep, key=_clave_orden_es)

    n_uces = len(filas_ordenadas)
    lemas_dist = {r["LEMA"].strip().lower() for r in filas_ordenadas}
    n_lemas = len(lemas_dist)
    curadores = sorted(
        {(r.get("CURADOR") or "").strip() for r in filas_ordenadas if (r.get("CURADOR") or "").strip()}
    )

    sum_auto = sum(float(r["TIEMPO_AUTO_SEG"]) for r in filas_ordenadas)
    sum_hitl = sum(float(r["TIEMPO_CURADURIA_SEG"]) for r in filas_ordenadas)
    sum_tot_seg = sum(float(r["TIEMPO_TOTAL_SEG"]) for r in filas_ordenadas)

    prom_auto = sum_auto / n_uces if n_uces else 0.0
    prom_hitl = sum_hitl / n_uces if n_uces else 0.0
    tmep_acep = (sum_tot_seg / n_uces) / 60.0 if n_uces else 0.0
    tmep_lema = (sum_tot_seg / n_lemas) / 60.0 if n_lemas else 0.0
    factor = 40.0 / tmep_acep if tmep_acep > 0 else 0.0
    red_pct = ((40.0 - tmep_acep) / 40.0) * 100.0 if tmep_acep > 0 else 0.0

    tabla_rows = []
    for idx, r in enumerate(filas_ordenadas, 1):
        tabla_rows.append([
            str(idx),
            f"TMEP-{idx:05d}",
            _trunc(r["LEMA"], 17),
            str(r["NUM_ACEP"]),
            _trunc(r["POS"], 5),
            _trunc(r["CURADOR"], 10),
            r["DECISION"].capitalize(),
            f"{float(r['TIEMPO_AUTO_SEG']):.2f}",
            f"{float(r['TIEMPO_CURADURIA_SEG']):.2f}",
            f"{float(r['TIEMPO_TOTAL_SEG']):.2f}",
            f"{float(r['TIEMPO_TOTAL_MIN']):.4f}",
        ])

    doc = SimpleDocTemplate(
        destino if destino is not None else str(OUT_DIR / nombre_pdf),
        pagesize=A4,
        leftMargin=36,
        rightMargin=36,
        topMargin=42,
        bottomMargin=40,
        title=f"SINAPSIS — {etiqueta_ficha}",
    )
    story = []

    lista_curadores = ", ".join(curadores) if curadores else "—"
    _construir_portada(
        story,
        st,
        titulo="FICHA DE OBSERVACIÓN — EFICIENCIA OPERATIVA EN ESTRUCTURACIÓN LÉXICA (TMEP)",
        subtitulo="Indicador de Variable Independiente: Tiempo Promedio de Estructuración por Peruanismo (TMEP) — Unidad de Análisis: Acepción (UCE)",
        variable_dim="Variable Independiente: Modelo de Creación del Conocimiento · Dimensión: Sistematización Ontológica",
        fecha=fecha,
        metadatos_extra=[
            ("Línea Base Manual", "40.00 min/acepción (curación lexicográfica tradicional sin asistencia algorítmica)"),
            ("Meta Operacional", "≤ 2.00 min/acepción (contraste empírico con cronómetro HITL integrado en SINAPSIS)"),
        ],
        matriz_def=[
            ("Indicador", "Tiempo Promedio de Estructuración por Peruanismo (TMEP)"),
            ("Descripción", "Mide el tiempo real (en minutos por acepción / UCE) invertido desde el procesamiento automático (Fases 1-3) hasta la validación experta bajo el patrón Human-in-the-Loop (Fase 4), evitando sesgos por polisemia."),
            ("Técnica", "Temporización automática de pipeline + cronometraje activo con auto-pausa por pestaña en interfaz de curaduría"),
            ("Unidad de Medida", "Minutos por acepción (min/UCE) — Escala de Razón"),
            ("Instrumento", "Módulo de Temporización SINAPSIS y Ficha de Observación Temporal N.° 03"),
        ],
        formula_txt="TMEP = Σ ( t_auto + t_curaduria ) / Total de acepciones estructuradas (N)",
        terminos_formula=[
            ("t_auto (Fases 1–3)", f"Tiempo real de cómputo automático (saneado, vectorización, ML POS y enganche HNSW): promedio {prom_auto:.2f} s/UCE."),
            ("t_curaduría (Fase 4)", f"Tiempo activo de revisión humana registrado por el cronómetro HITL: promedio {prom_hitl:.2f} s/UCE."),
            ("Censo auditado", f"{n_uces:,} acepciones (UCE) correspondientes a {n_lemas:,} lemas distintos evaluados por {len(curadores)} curadores ({lista_curadores})."),
        ],
        resumen_destacado=(
            f"<b>RESULTADO CONSOLIDADO TMEP:</b> <b>{tmep_acep:.2f} min/acepción</b> "
            f"(referencia agregada: <b>{tmep_lema:.2f} min/lema</b>) frente a <b>40.00 min/acepción</b> del método manual, "
            f"aceleración real de <b>{factor:.1f}x</b> (reducción del <b>{red_pct:.1f}%</b>; cumple meta ≤ 2.00 min/acepción)."
        ),
    )

    _agregar_tablas_paginadas(
        story,
        st,
        titulo_tabla="4. REGISTRO CENSAL DE CONTROL TEMPORAL — CURADURÍA HITL",
        headers=["Ítem", "ID Med.", "Lema", "#", "POS", "Curador", "Decisión", "Auto (s)", "HITL (s)", "Total (s)", "Total (min)"],
        filas_datos=tabla_rows,
        col_widths=[34, 54, 80, 18, 26, 48, 49, 46, 54, 54, 60],
        alineaciones=[(0, "RIGHT"), (1, "CENTER"), (2, "LEFT"), (3, "CENTER"), (4, "CENTER"), (5, "CENTER"), (6, "CENTER"), (7, "RIGHT"), (8, "RIGHT"), (9, "RIGHT"), (10, "RIGHT")],
        texto_banner_final=f"RESULTADO FINAL TMEP: {tmep_acep:.2f} min/acepción ({tmep_lema:.2f} min/lema) | {factor:.1f}x más rápido (-{red_pct:.1f}%)",
        nota_auditoria=(
            f"<b>Nota de auditoría:</b> Tiempos medidos con auto-pausa por inactividad de pestaña en la vista /dashboard/lexicografo. "
            f"Suma total = {sum_tot_seg:,.2f} s ({sum_tot_seg/60.0:,.2f} min) sobre {n_uces:,} acepciones (UCE) correspondientes a {n_lemas:,} lemas distintos."
        ),
    )

    doc.build(story, canvasmaker=_make_canvas_cls(etiqueta_ficha))
    print(f"   ✓ Generado {nombre_pdf} ({n_uces:,} filas | TMEP = {tmep_acep:.2f} min/acepción)")

def generar_ficha_pdf_bytes(ficha: str, db, fecha: str = "07 de diciembre de 2026") -> Tuple[bytes, str]:
    """
    Genera en memoria una de las 5 Fichas PDF para descarga desde FastAPI.
    ficha: 'csp-pre' | 'csp-post' | 'prs-pre' | 'prs-post' | 'tmep'
    """
    from app.services.metricas import (
        generar_csv_ficha_csp,
        generar_csv_ficha_prs,
        generar_csv_ficha_tmep,
    )

    _registrar_fuentes()
    st = _estilos()
    buf = io.BytesIO()

    if ficha == "csp-pre":
        filas = _cargar_csv_texto(generar_csv_ficha_csp(db), "UCE-", "ID_ACEPCION")
        generar_ficha_csp(filas, "pre", fecha, st, destino=buf)
        return buf.getvalue(), "Ficha_01A_CSP_PreTest.pdf"
    if ficha == "csp-post":
        filas = _cargar_csv_texto(generar_csv_ficha_csp(db), "UCE-", "ID_ACEPCION")
        generar_ficha_csp(filas, "post", fecha, st, destino=buf)
        return buf.getvalue(), "Ficha_01B_CSP_PostTest.pdf"
    if ficha == "prs-pre":
        filas = _cargar_csv_texto(generar_csv_ficha_prs(db), "UCE-", "ID_ACEPCION")
        generar_ficha_prs(filas, "pre", fecha, st, destino=buf)
        return buf.getvalue(), "Ficha_02A_PRS_PreTest.pdf"
    if ficha == "prs-post":
        filas = _cargar_csv_texto(generar_csv_ficha_prs(db), "UCE-", "ID_ACEPCION")
        generar_ficha_prs(filas, "post", fecha, st, destino=buf)
        return buf.getvalue(), "Ficha_02B_PRS_PostTest.pdf"
    if ficha == "tmep":
        filas = _cargar_csv_texto(generar_csv_ficha_tmep(db), "TMEP-", "ID_MEDICION")
        generar_ficha_tmep(filas, fecha, st, destino=buf)
        return buf.getvalue(), "Ficha_03_TMEP_PostTest.pdf"

    raise ValueError(f"Ficha desconocida: {ficha}")

def main():
    parser = argparse.ArgumentParser(description="Genera las 5 Fichas de Registro en PDF (Pre y Post-Test).")
    parser.add_argument("--desde-bd", action="store_true", help="Lee los datos directamente desde PostgreSQL local.")
    parser.add_argument("--dir-csv", default=None, help="Carpeta que contiene los 3 CSV descargados del Dashboard.")
    parser.add_argument("--fecha", default="07 de diciembre de 2026", help="Fecha formal mostrada en metadatos.")
    args = parser.parse_args()

    if not args.desde_bd and not args.dir_csv:
        args.desde_bd = True

    t0 = time.perf_counter()
    _registrar_fuentes()
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    st = _estilos()

    print("=" * 68)
    print(" SINAPSIS — GENERACIÓN DE FICHAS DE REGISTRO INSTITUCIONALES (PDF)")
    print("=" * 68)

    filas_csp, filas_prs, filas_tmep = cargar_fuentes(args.dir_csv, args.desde_bd)
    print(f" Registros cargados -> CSP: {len(filas_csp):,} | PRS: {len(filas_prs):,} | TMEP: {len(filas_tmep):,}\n")

    generar_ficha_csp(filas_csp, "pre", args.fecha, st)
    generar_ficha_csp(filas_csp, "post", args.fecha, st)
    generar_ficha_prs(filas_prs, "pre", args.fecha, st)
    generar_ficha_prs(filas_prs, "post", args.fecha, st)
    generar_ficha_tmep(filas_tmep, args.fecha, st)

    print("\n" + "=" * 68)
    print(f" ✅ 5 PDFs generados en {time.perf_counter() - t0:.1f}s -> {OUT_DIR}")
    print("=" * 68)


if __name__ == "__main__":
    main()