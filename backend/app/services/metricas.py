"""
====================================================================
SINAPSIS — Servicio de Métricas Pre-Test / Post-Test (CSP, PRS, TMEP)
Ubicación: backend/app/services/metricas.py
====================================================================
Calcula los tres indicadores oficiales de la matriz de operacionalización:
  - CSP  (Extensión Semántica): % de acepciones peruanas cubiertas en WordNet.
  - PRS  (Densidad Relacional): promedio de relaciones por acepción.
  - TMEP (Sistematización Ontológica): tiempo promedio por acepción (min/UCE)
         comparado contra la línea base manual de 40.0 min/acepción.
====================================================================
"""

import csv
import io
from collections import defaultdict
from datetime import datetime, timezone
from typing import Any, Dict, List, Tuple

from sqlalchemy import func
from sqlalchemy.orm import Session

from app.models import (
    ControlExtraccionLema,
    RegistroLexicoCrudo,
    UnidadConocimientoExplicito,
    ReferenciaMCR,
    LineaBaseMCR,
    AuditoriaValidacion,
)

# Referencias empíricas de la tesis
PRS_REFERENCIA_SYNSET = 11.53   # 685,848 relaciones únicas / 118,972 synsets en MCR 3.0
TMEP_MANUAL_MIN = 40.0          # Línea base de curación manual por acepción
TMEP_MANUAL_LEMA_MIN = 40.0     # Línea base histórica de curación manual por lema
TMEP_META_MIN = 2.0             # Objetivo operacional del modelo algorítmico


def _contar_marcas_semanticas(marcas: Any) -> int:
    if not isinstance(marcas, dict):
        return 0
    total = 0
    for clave in ("dominio", "diatopica", "registro"):
        vals = marcas.get(clave)
        if isinstance(vals, list):
            total += len(vals)
    return total


def _obtener_offset_pre(uce: UnidadConocimientoExplicito) -> str | None:
    rel = uce.relaciones if isinstance(uce.relaciones, dict) else {}
    ev = rel.get("evidencia_criba") if isinstance(rel.get("evidencia_criba"), dict) else {}
    return ev.get("offset_homografo") or uce.offset_mcr


def _relaciones_aportadas_uce(uce: UnidadConocimientoExplicito, grados_mcr: Dict[str, int]) -> int:
    rel = uce.relaciones if isinstance(uce.relaciones, dict) else {}
    tipo_rel = rel.get("relacion_propuesta") or "has_hyperonym"

    if tipo_rel == "variante_existente" or uce.tipo_peruanismo == "ya_presente":
        return 0
    if tipo_rel == "near_synonym":
        return max(grados_mcr.get(uce.offset_mcr or "", 0), 2)
    return 3 + _contar_marcas_semanticas(uce.marcas)


def _evaluar_tmep(db: Session) -> Tuple[List[Dict[str, Any]], Dict[str, Any]]:
    """Calcula TMEP por acepción y lema combinando tiempo automático y curaduría HITL."""
    U = UnidadConocimientoExplicito
    A = AuditoriaValidacion

    filas = (
        db.query(A, U)
        .join(U, A.id_uce == U.id_uce)
        .order_by(A.creado_en.asc())
        .all()
    )

    por_uce: Dict[str, Dict[str, Any]] = {}
    for aud, uce in filas:
        uid = str(uce.id_uce)
        t_cur = float(aud.tiempo_curaduria_seg) if aud.tiempo_curaduria_seg is not None else 0.0
        if uid not in por_uce:
            por_uce[uid] = {
                "id_uce": uid,
                "lema": uce.lema,
                "numero_acepcion": uce.numero_acepcion,
                "pos_mcr": uce.pos_mcr,
                "tipo_peruanismo": uce.tipo_peruanismo,
                "decision_final": aud.decision,
                "curador": aud.lexicografo_id or "lexicografo_demo",
                "tiempo_auto_seg": float(uce.tiempo_auto_seg or 0.0),
                "tiempo_curaduria_seg": t_cur,
                "tiene_medicion_curaduria": aud.tiempo_curaduria_seg is not None,
                "revisiones": 1,
                "fecha": aud.creado_en.isoformat() if aud.creado_en else None,
            }
        else:
            por_uce[uid]["tiempo_curaduria_seg"] += t_cur
            por_uce[uid]["tiene_medicion_curaduria"] = (
                por_uce[uid]["tiene_medicion_curaduria"] or (aud.tiempo_curaduria_seg is not None)
            )
            por_uce[uid]["decision_final"] = aud.decision
            por_uce[uid]["curador"] = aud.lexicografo_id or por_uce[uid]["curador"]
            por_uce[uid]["revisiones"] += 1
            por_uce[uid]["fecha"] = aud.creado_en.isoformat() if aud.creado_en else por_uce[uid]["fecha"]

    detalle_tmep = []
    medidos = [r for r in por_uce.values() if r["tiene_medicion_curaduria"]]
    lemas_medidos = set()
    suma_auto = 0.0
    suma_cur = 0.0
    por_curador = defaultdict(lambda: {"uces": 0, "seg": 0.0})

    for idx, r in enumerate(medidos, 1):
        t_tot = r["tiempo_auto_seg"] + r["tiempo_curaduria_seg"]
        suma_auto += r["tiempo_auto_seg"]
        suma_cur += r["tiempo_curaduria_seg"]
        lemas_medidos.add(r["lema"].strip().lower())
        por_curador[r["curador"]]["uces"] += 1
        por_curador[r["curador"]]["seg"] += t_tot

        detalle_tmep.append({
            "id_registro": f"TMEP-{idx:05d}",
            **r,
            "tiempo_total_seg": round(t_tot, 2),
            "tiempo_total_min": round(t_tot / 60.0, 4),
        })

    n_uces = len(medidos)
    n_lemas = len(lemas_medidos)
    suma_total = suma_auto + suma_cur

    tmep_acep_raw = (suma_total / n_uces) / 60.0 if n_uces else 0.0
    tmep_lema_raw = (suma_total / n_lemas) / 60.0 if n_lemas else 0.0

    tmep_acep_min = round(tmep_acep_raw, 2)
    tmep_lema_min = round(tmep_lema_raw, 2)
    t_auto_prom_seg = round(suma_auto / n_uces, 2) if n_uces else 0.0
    t_cur_prom_seg = round(suma_cur / n_uces, 2) if n_uces else 0.0

    factor_eficiencia = round(TMEP_MANUAL_MIN / tmep_acep_raw, 1) if tmep_acep_raw > 0 else 0.0
    reduccion_pct = (
        round(((TMEP_MANUAL_MIN - tmep_acep_raw) / TMEP_MANUAL_MIN) * 100.0, 1)
        if tmep_acep_raw > 0
        else 0.0
    )

    resumen_tmep = {
        "uces_medidas": n_uces,
        "lemas_medidos": n_lemas,
        "tiempo_auto_prom_seg": t_auto_prom_seg,
        "tiempo_curaduria_prom_seg": t_cur_prom_seg,
        "tmep_acepcion_min": tmep_acep_min,
        "tmep_lema_min": tmep_lema_min,
        "tmep_manual_min": TMEP_MANUAL_MIN,
        "tmep_meta_min": TMEP_META_MIN,
        "factor_eficiencia": factor_eficiencia,
        "reduccion_pct": reduccion_pct,
        "por_curador": {
            k: {
                "uces": v["uces"],
                "prom_seg": round(v["seg"] / max(1, v["uces"]), 1),
            }
            for k, v in por_curador.items()
        },
    }
    return detalle_tmep, resumen_tmep


def _evaluar_acepciones(db: Session) -> Tuple[List[Dict[str, Any]], Dict[str, Any]]:
    """Evalúa todas las UCEs procesadas con unidad homogénea por acepción."""
    total_lemas_censo = db.query(func.count(ControlExtraccionLema.id_lema)).scalar() or 0
    rlc_extraidos = db.query(func.count(RegistroLexicoCrudo.id_rlc)).scalar() or 0
    rlc_procesados = (
        db.query(func.count(RegistroLexicoCrudo.id_rlc))
        .filter(RegistroLexicoCrudo.estado_procesamiento != "pendiente")
        .scalar() or 0
    )

    ref_lemas_total = db.query(func.count(LineaBaseMCR.id_peruanismo)).scalar() or 0
    ref_lemas_pres = (
        db.query(func.count(LineaBaseMCR.id_peruanismo))
        .filter(LineaBaseMCR.en_mcr_pre == 1)
        .scalar() or 0
    )

    uces = (
        db.query(UnidadConocimientoExplicito)
        .order_by(
            UnidadConocimientoExplicito.lema.asc(),
            UnidadConocimientoExplicito.numero_acepcion.asc(),
        )
        .all()
    )

    offsets = set()
    for u in uces:
        if u.offset_mcr:
            offsets.add(u.offset_mcr)
        off_pre = _obtener_offset_pre(u)
        if off_pre:
            offsets.add(off_pre)

    grados_mcr: Dict[str, int] = {}
    if offsets:
        for off, nrel in (
            db.query(ReferenciaMCR.offset, ReferenciaMCR.num_relaciones)
            .filter(ReferenciaMCR.offset.in_(list(offsets)))
            .all()
        ):
            grados_mcr[off] = nrel or 0

    detalle: List[Dict[str, Any]] = []
    n_total = len(uces)

    pre_presentes = 0
    post_presentes = 0
    potencial_presentes = 0
    nuevos_t2 = 0
    nuevos_t1 = 0
    nuevos_indet = 0

    suma_rel_pre = 0
    suma_rel_post = 0
    suma_rel_nuevos = 0

    desglose_tipo = defaultdict(int)
    desglose_relacion = defaultdict(int)
    total_aceptadas = 0

    for idx, u in enumerate(uces, 1):
        rel_dict = u.relaciones if isinstance(u.relaciones, dict) else {}
        tipo_rel = rel_dict.get("relacion_propuesta")
        estado_rev = u.estado_revision or "pendiente"

        es_pre = (
            u.tipo_peruanismo == "ya_presente"
            or (estado_rev == "aceptado" and tipo_rel == "variante_existente")
        )
        en_pre = 1 if es_pre else 0
        off_pre = _obtener_offset_pre(u) if es_pre else None
        rel_pre = grados_mcr.get(off_pre, 0) if (es_pre and off_pre) else 0

        pre_presentes += en_pre
        suma_rel_pre += rel_pre

        es_nueva_aceptada = (
            not es_pre
            and estado_rev == "aceptado"
            and tipo_rel != "variante_existente"
        )

        if es_nueva_aceptada:
            en_post = 1
            rel_nuevas = _relaciones_aportadas_uce(u, grados_mcr)
            rel_post = rel_nuevas
            total_aceptadas += 1
            desglose_tipo[u.tipo_peruanismo] += 1
            desglose_relacion[tipo_rel or "has_hyperonym"] += 1

            if u.tipo_peruanismo == "tipo_2_lexico":
                nuevos_t2 += 1
            elif u.tipo_peruanismo == "tipo_1_semantico":
                nuevos_t1 += 1
            else:
                nuevos_indet += 1

            suma_rel_nuevos += rel_nuevas
            estado_nodo = "Integrada (T1)" if u.tipo_peruanismo == "tipo_1_semantico" else "Integrada (Nueva)"
        elif es_pre:
            en_post = 1
            rel_nuevas = 0
            rel_post = rel_pre
            estado_nodo = "Ya presente"
            if estado_rev == "aceptado":
                total_aceptadas += 1
                desglose_relacion["variante_existente"] += 1
        else:
            en_post = 0
            rel_nuevas = 0
            rel_post = 0
            estado_nodo = "Rechazada" if estado_rev == "rechazado" else "Ausente (Pendiente)"

        post_presentes += en_post
        suma_rel_post += rel_post

        es_potencial = (
            en_post == 1
            or (estado_rev in ("pendiente", "observado") and u.offset_mcr is not None)
        )
        if es_potencial:
            potencial_presentes += 1

        detalle.append({
            "id_registro": f"UCE-{idx:05d}",
            "id_uce": str(u.id_uce),
            "lema": u.lema,
            "numero_acepcion": u.numero_acepcion,
            "pos_mcr": u.pos_mcr,
            "tipo_peruanismo": u.tipo_peruanismo,
            "relacion": tipo_rel or "—",
            "offset_final": u.offset_mcr or "",
            "en_mcr_pre": en_pre,
            "en_mcr_post": en_post,
            "rel_pre": rel_pre,
            "rel_post": rel_post,
            "variacion_rel": rel_nuevas,
            "estado_revision": estado_rev,
            "estado_nodo": estado_nodo,
        })

    nuevos_totales = nuevos_t2 + nuevos_t1 + nuevos_indet

    csp_pre = round((pre_presentes / n_total) * 100, 2) if n_total else 0.0
    csp_post = round((post_presentes / n_total) * 100, 2) if n_total else 0.0
    csp_potencial = round((potencial_presentes / n_total) * 100, 2) if n_total else 0.0

    prs_pre_pres = round(suma_rel_pre / pre_presentes, 2) if pre_presentes else 0.0
    prs_post_pres = round(suma_rel_post / post_presentes, 2) if post_presentes else 0.0
    prs_pre_censal = round(suma_rel_pre / n_total, 2) if n_total else 0.0
    prs_post_censal = round(suma_rel_post / n_total, 2) if n_total else 0.0
    prs_nuevos = round(suma_rel_nuevos / nuevos_totales, 2) if nuevos_totales else 0.0

    avance_corpus_pct = (
        round((rlc_procesados / total_lemas_censo) * 100, 1)
        if total_lemas_censo
        else 0.0
    )

    _, resumen_tmep = _evaluar_tmep(db)

    csp_bloque = {
        "pre_presentes": pre_presentes,
        "pre_ausentes": n_total - pre_presentes,
        "post_presentes": post_presentes,
        "post_ausentes": n_total - post_presentes,
        "nuevos_integrados": nuevos_totales,
        "nuevos_t2": nuevos_t2,
        "nuevos_t1": nuevos_t1,
        "nuevos_indet": nuevos_indet,
        "csp_pre": csp_pre,
        "csp_post": csp_post,
        "delta_csp_pp": round(csp_post - csp_pre, 2),
        "csp_potencial": csp_potencial,
        "potencial_presentes": potencial_presentes,
        # Aliases temporales de compatibilidad para frontend antes de 6B
        "cpw_pre": csp_pre,
        "cpw_post": csp_post,
        "delta_cpw_pp": round(csp_post - csp_pre, 2),
        "cpw_potencial": csp_potencial,
    }

    resumen = {
        "unidad_analisis": "acepcion_uce",
        "fecha_calculo": datetime.now(timezone.utc).isoformat(),
        "corpus": {
            "total_lemas_censo": total_lemas_censo,
            "rlc_extraidos": rlc_extraidos,
            "rlc_procesados": rlc_procesados,
            "avance_corpus_pct": avance_corpus_pct,
            "total_uces_evaluadas": n_total,
            "censo_completo": total_lemas_censo > 0 and rlc_procesados >= total_lemas_censo,
        },
        "csp": csp_bloque,
        "cpw": csp_bloque,
        "prs": {
            "suma_relaciones_pre": suma_rel_pre,
            "suma_relaciones_post": suma_rel_post,
            "delta_relaciones": suma_rel_post - suma_rel_pre,
            "prs_pre_presentes": prs_pre_pres,
            "prs_post_presentes": prs_post_pres,
            "delta_prs_presentes": round(prs_post_pres - prs_pre_pres, 2),
            "prs_pre_censal": prs_pre_censal,
            "prs_post_censal": prs_post_censal,
            "delta_prs_censal": round(prs_post_censal - prs_pre_censal, 2),
            "prs_nuevos_integrados": prs_nuevos,
            "prs_referencia_synset": PRS_REFERENCIA_SYNSET,
        },
        "tmep": resumen_tmep,
        "aceptadas": {
            "total": total_aceptadas,
            "por_tipo": dict(desglose_tipo),
            "por_relacion": dict(desglose_relacion),
        },
        "referencia_superficial_lemas": {
            "total": ref_lemas_total,
            "presentes_forma": ref_lemas_pres,
            "csp_forma_pct": round((ref_lemas_pres / ref_lemas_total) * 100, 2) if ref_lemas_total else 0.0,
            "cpw_forma_pct": round((ref_lemas_pres / ref_lemas_total) * 100, 2) if ref_lemas_total else 0.0,
        },
    }
    return detalle, resumen


def calcular_metricas_post_test(db: Session) -> Dict[str, Any]:
    _, resumen = _evaluar_acepciones(db)
    return resumen


def generar_csv_ficha_csp(db: Session) -> str:
    """Genera Ficha de Registro N.º 1 (CSP Pre-Test vs Post-Test por acepción/UCE)."""
    detalle, res = _evaluar_acepciones(db)
    buf = io.StringIO()
    writer = csv.writer(buf)
    writer.writerow([
        "ID_ACEPCION", "LEMA", "NUM_ACEP", "POS", "TIPO_PERUANISMO",
        "CONTEO_PRE_TEST", "CONTEO_POST_TEST", "ESTADO_NODO",
    ])

    for d in detalle:
        writer.writerow([
            d["id_registro"], d["lema"], d["numero_acepcion"], d["pos_mcr"],
            d["tipo_peruanismo"], d["en_mcr_pre"], d["en_mcr_post"], d["estado_nodo"],
        ])

    csp = res["csp"]
    n_tot = res["corpus"]["total_uces_evaluadas"]
    writer.writerow([])
    writer.writerow([
        "TOTALES", f"Acepciones evaluadas: {n_tot}", "", "", "",
        f"Sigma_pre={csp['pre_presentes']}", f"Sigma_post={csp['post_presentes']}",
        f"Integradas=+{csp['nuevos_integrados']} (T2:{csp['nuevos_t2']} | T1:{csp['nuevos_t1']})",
    ])
    writer.writerow([
        "METRICA", "CSP = (Sigma / N_acepciones) * 100", "", "", "",
        f"CSP_pre={csp['csp_pre']}%", f"CSP_post={csp['csp_post']}%",
        f"Delta=+{csp['delta_csp_pp']} pp",
    ])
    return buf.getvalue()


generar_csv_ficha_cpw = generar_csv_ficha_csp


def generar_csv_ficha_prs(db: Session) -> str:
    """Genera Ficha de Registro N.º 2 (PRS Pre-Test vs Post-Test por acepción/UCE)."""
    detalle, res = _evaluar_acepciones(db)
    buf = io.StringIO()
    writer = csv.writer(buf)
    writer.writerow([
        "ID_ACEPCION", "LEMA", "NUM_ACEP", "POS", "RELACION", "OFFSET_MCR",
        "REL_PRE_TEST", "REL_POST_TEST", "VARIACION", "ESTADO_NODO",
    ])

    for d in detalle:
        var_str = f"+{d['variacion_rel']}" if d["variacion_rel"] > 0 else "0"
        writer.writerow([
            d["id_registro"], d["lema"], d["numero_acepcion"], d["pos_mcr"],
            d["relacion"], d["offset_final"], d["rel_pre"], d["rel_post"],
            var_str, d["estado_nodo"],
        ])

    prs = res["prs"]
    csp = res["csp"]
    n_tot = res["corpus"]["total_uces_evaluadas"]
    writer.writerow([])
    writer.writerow([
        "TOTALES", f"N_acepciones={n_tot}", "", "", "", "",
        f"Sigma_pre={prs['suma_relaciones_pre']}",
        f"Sigma_post={prs['suma_relaciones_post']}",
        f"Delta=+{prs['delta_relaciones']}", "",
    ])
    writer.writerow([
        "METRICA_CENSAL", "PRS_censal = Sigma_rel / N_acepciones", "", "", "", "",
        f"PRS_pre={prs['prs_pre_censal']}",
        f"PRS_post={prs['prs_post_censal']}",
        f"Delta={prs['delta_prs_censal']:+.2f}",
        f"Ref_MCR_synset={prs['prs_referencia_synset']}",
    ])
    writer.writerow([
        "METRICA_PRESENTES", f"Pre={csp['pre_presentes']} | Post={csp['post_presentes']}", "", "", "", "",
        f"PRS_pre={prs['prs_pre_presentes']}",
        f"PRS_post={prs['prs_post_presentes']}",
        f"Delta={prs['delta_prs_presentes']:+.2f}",
        f"PRS_nuevos={prs['prs_nuevos_integrados']}",
    ])
    return buf.getvalue()


def generar_csv_ficha_tmep(db: Session) -> str:
    """Genera Ficha de Registro N.º 3 (TMEP — Tiempo Promedio de Estructuración por Peruanismo)."""
    detalle, tmep = _evaluar_tmep(db)
    buf = io.StringIO()
    writer = csv.writer(buf)
    writer.writerow([
        "ID_MEDICION", "LEMA", "NUM_ACEP", "POS", "TIPO_PERUANISMO", "CURADOR",
        "DECISION", "TIEMPO_AUTO_SEG", "TIEMPO_CURADURIA_SEG",
        "TIEMPO_TOTAL_SEG", "TIEMPO_TOTAL_MIN", "FECHA",
    ])

    for d in detalle:
        writer.writerow([
            d["id_registro"], d["lema"], d["numero_acepcion"], d["pos_mcr"],
            d["tipo_peruanismo"], d["curador"], d["decision_final"],
            round(d["tiempo_auto_seg"], 2), round(d["tiempo_curaduria_seg"], 2),
            d["tiempo_total_seg"], d["tiempo_total_min"], d["fecha"],
        ])

    writer.writerow([])
    writer.writerow([
        "RESUMEN", f"Lemas={tmep['lemas_medidos']} | Acepciones={tmep['uces_medidas']}",
        "", "", "", "", "",
        f"Prom_auto={tmep['tiempo_auto_prom_seg']}s",
        f"Prom_curaduria={tmep['tiempo_curaduria_prom_seg']}s",
        f"TMEP_acep={tmep['tmep_acepcion_min']} min/acep",
        f"TMEP_lema_ref={tmep['tmep_lema_min']} min/lema",
        f"Eficiencia={tmep['factor_eficiencia']}x vs {tmep['tmep_manual_min']} min/acep manual",
    ])
    return buf.getvalue()


def generar_reporte_markdown_post_test(db: Session) -> str:
    """Genera reporte consolidado Pre-Test vs Post-Test (CSP, PRS y TMEP)."""
    _, res = _evaluar_acepciones(db)
    corp = res["corpus"]
    csp = res["csp"]
    prs = res["prs"]
    tmep = res["tmep"]
    acep = res["aceptadas"]
    sup = res["referencia_superficial_lemas"]

    return f"""# Reporte Comparativo Pre-Test vs. Post-Test — SINAPSIS

**Fecha de generación:** {res['fecha_calculo']}
**Unidad de análisis:** Acepción léxica (UCE) — libre de sesgo por polisemia y homografía
**Avance del corpus:** {corp['rlc_procesados']:,} / {corp['total_lemas_censo']:,} lemas procesados ({corp['avance_corpus_pct']}%) · **{corp['total_uces_evaluadas']:,} acepciones (UCE) evaluadas**
**Fuente de referencia:** MCR 3.0 release 2016 (685,848 relaciones únicas en 118,972 synsets)

## 1. Cobertura Semántica de Peruanismos (CSP)

| Métrica | Pre-Test | Post-Test (Validado) | Variación (Δ) |
|---|---:|---:|---:|
| Acepciones cubiertas en WordNet | {csp['pre_presentes']:,} | {csp['post_presentes']:,} | +{csp['nuevos_integrados']:,} |
| Acepciones ausentes (brecha) | {csp['pre_ausentes']:,} | {csp['post_ausentes']:,} | -{csp['nuevos_integrados']:,} |
| **CSP (%)** | **{csp['csp_pre']:.2f}%** | **{csp['csp_post']:.2f}%** | **+{csp['delta_csp_pp']:.2f} pp** |
| CSP Potencial (incl. enganchadas pendientes) | — | {csp['csp_potencial']:.2f}% | +{csp['csp_potencial'] - csp['csp_pre']:.2f} pp |

> *Referencia superficial (Fase 0 por lema):* {sup['csp_forma_pct']:.2f}% ({sup['presentes_forma']:,}/{sup['total']:,} lemas).

## 2. Promedio de Relaciones Semánticas (PRS)

| Indicador | Pre-Test | Post-Test (Validado) | Variación (Δ) |
|---|---:|---:|---:|
| Total de relaciones semánticas (Σ) | {prs['suma_relaciones_pre']:,} | {prs['suma_relaciones_post']:,} | +{prs['delta_relaciones']:,} |
| **PRS censal (Σ / N acepciones)** | **{prs['prs_pre_censal']:.2f}** | **{prs['prs_post_censal']:.2f}** | **{prs['delta_prs_censal']:+.2f}** |
| PRS sobre acepciones presentes | {prs['prs_pre_presentes']:.2f} | {prs['prs_post_presentes']:.2f} | {prs['delta_prs_presentes']:+.2f} |
| PRS de acepciones recién integradas | 0.00 | {prs['prs_nuevos_integrados']:.2f} | +{prs['prs_nuevos_integrados']:.2f} |
| Referencia MCR 3.0 (relaciones únicas / synset) | {prs['prs_referencia_synset']:.2f} | {prs['prs_referencia_synset']:.2f} | — |

## 3. Tiempo Promedio de Estructuración por Peruanismo (TMEP)

| Indicador | Manual (Tradicional) | SINAPSIS (Medido HITL) | Mejora |
|---|---:|---:|---:|
| **TMEP por acepción (min/acepción)** | **{tmep['tmep_manual_min']:.2f} min** | **{tmep['tmep_acepcion_min']:.2f} min** | **{tmep['factor_eficiencia']}x (-{tmep['reduccion_pct']}%)** |
| TMEP agregado por lema (min/lema) | — | {tmep['tmep_lema_min']:.2f} min | — |
| Tiempo automático promedio (Fases 1-3) | — | {tmep['tiempo_auto_prom_seg']:.2f} s | — |
| Tiempo curaduría humana promedio (Fase 4) | — | {tmep['tiempo_curaduria_prom_seg']:.2f} s | — |
| Muestra medida | — | {tmep['lemas_medidos']:,} lemas ({tmep['uces_medidas']:,} UCEs) | — |

## 4. Desglose de Curaduría Lexicográfica (UCEs Aceptadas)

- **Total de acepciones aceptadas:** {acep['total']:,}
- **Nuevas integraciones:** {csp['nuevos_integrados']:,} (Tipo 2 léxico: {csp['nuevos_t2']:,} · Tipo 1 semántico: {csp['nuevos_t1']:,} · Indeterminado curado: {csp['nuevos_indet']:,})
- **Por mecanismo de integración:** {acep['por_relacion']}
"""