"""
SINAPSIS — Procesador Batch Local Completo (Fases 2 y 3)
Ubicación: backend/scripts/procesar_corpus_local.py

Ejecuta en bloque sobre todos los RLC extraídos en PostgreSQL local:
  1. Saneado y resolución de cadenas de remisiones (en memoria)
  2. Categorías Capa 1 (separación + arrastre + mapeo POS MCR)
  3. Ensamblado fiel del definiens
  4. Vectorización OpenAI (lotes de 500) + Clasificador ML POS (Capa 3 huérfanas)
  5. Poblado/actualización de UCEs
  6. Criba simbólica contra `forma_mcr` (en RAM) + Clasificación umbral doble
  7. Enganche semántico Fase 3 (HNSW local) + registro de `tiempo_auto_seg`

Idempotente y reanudable: no re-vectoriza UCEs con vector ni re-engancha
las que ya tienen `relaciones`, salvo que pases `--forzar-enganche`.

Uso desde backend/:
    ..\venv\Scripts\python.exe -m scripts.procesar_corpus_local
    ..\venv\Scripts\python.exe -m scripts.procesar_corpus_local --saltar-enganche
"""

import os
import time
import uuid
import argparse
from collections import Counter, defaultdict

from dotenv import load_dotenv
from openai import OpenAI
from sqlalchemy.orm.attributes import flag_modified

from app.core.database import SessionLocal
from app.models import (
    RegistroLexicoCrudo,
    UnidadConocimientoExplicito,
    ReferenciaMCR,
    FormaMCR,
    Incidencia,
)
from app.nlp.resolver_remisiones import _sanear_rlc, _procesar_remisiones, _estado_uce
from app.nlp.resolver_categorias import _clasificar_acepcion
from app.nlp.ensamblar_embedding_input import ensamblar
from app.nlp.clasificador_pos import predecir_pos_desde_vector, es_exclamacion_pura
from app.nlp.combinar_clasificar_tipo import CORTE_ALTO, CORTE_BAJO, _vec, _coseno
from app.services.combinacion import enganchar_uce, extraer_genero_proximo

load_dotenv()

EMBEDDING_MODEL = "text-embedding-3-large"
EMBEDDING_DIM = 3072
LOTE_OPENAI = 500


def _tandas(seq, n):
    for i in range(0, len(seq), n):
        yield seq[i : i + n]


def main():
    parser = argparse.ArgumentParser(description="Procesa en bloque todo el corpus RLC -> UCE -> Fase 3.")
    parser.add_argument("--saltar-enganche", action="store_true", help="Solo hasta clasificación (Pre-Test rápido).")
    parser.add_argument("--forzar-enganche", action="store_true", help="Recalcula relaciones Fase 3 aunque existan.")
    args = parser.parse_args()

    api_key = os.getenv("OPENAI_API_KEY")
    if not api_key:
        raise RuntimeError("Falta OPENAI_API_KEY en backend/.env")
    client = OpenAI(api_key=api_key)

    t_inicio = time.perf_counter()

    with SessionLocal() as db:
        db.expire_on_commit = False

        # ── 1) Cargar RLCs, sanear y resolver remisiones en memoria ──────────
        print("[1/6] Cargando RLCs, saneando y resolviendo remisiones...")
        rlcs = db.query(RegistroLexicoCrudo).all()
        if not rlcs:
            print(" No hay RLCs en registro_lexico_crudo.")
            return

        saneadas = []
        for f in rlcs:
            _sanear_rlc(f.rlc_json, saneadas)

        indice = {f.id_entrada: f.rlc_json for f in rlcs}
        st_rem, st_sub, muestras = Counter(), Counter(), []

        for f in rlcs:
            rlc = f.rlc_json
            _procesar_remisiones(rlc.get("acepciones", []), indice, f.id_entrada, st_rem, muestras)
            for sub in rlc.get("sublemas", []):
                _procesar_remisiones(sub.get("acepciones", []), indice, f.id_entrada, st_sub, muestras)

            aptas = 0
            for ac in rlc.get("acepciones", []):
                est = _estado_uce(ac)
                ac["estado_uce"] = est
                if est.startswith("apta"):
                    aptas += 1
            rlc.setdefault("conteo", {})["acepciones_aptas"] = aptas

        print(f"   ✓ {len(rlcs):,} RLCs | saneadas: {len(saneadas)} | remisiones ok: {st_rem['ok']:,}")

        # ── 2) Categorías Capa 1 + Ensamblado del definiens ──────────────────
        print("[2/6] Resolviendo categorías Capa 1 y ensamblando definiens...")
        huerfanas = []  # lista de (rlc_db, ac)

        for f in rlcs:
            rlc = f.rlc_json
            aceps = sorted(rlc.get("acepciones", []) or [], key=lambda a: (a.get("numero") or 0))
            last_pos = None
            for ac in aceps:
                if ac.get("categoria_origen") in ("inferida_ml", "inferida_llm") and ac.get("pos_mcr_estado") in (
                    "mapeada",
                    "sin_equivalente_mcr",
                ):
                    pass
                else:
                    campos, last_pos = _clasificar_acepcion(ac, last_pos)
                    for k, v in campos.items():
                        ac[k] = v

                if ac.get("estado_uce") in ("apta_propia", "apta_referida") and ac.get("pos_mcr_estado") in (
                    "mapeada",
                    "huerfana",
                ):
                    fuente = ac["glosa"] if ac.get("glosa") else ac.get("glosa_referida")
                    origen = "glosa_propia" if ac.get("glosa") else "glosa_referida"
                    ac["embedding_input_gloss"] = ensamblar(fuente)
                    ac["embedding_input_origen"] = origen

                    if ac.get("pos_mcr_estado") == "huerfana":
                        huerfanas.append((f, ac))

        print(f"   ✓ Huérfanas aptas para Clasificador ML POS: {len(huerfanas):,}")

        # ── 3) Capa 3: Vectorizar huérfanas y predecir POS con modelo ML ─────
        vectores_huerfanas = {}  # (id_rlc, numero_acepcion) -> vector
        a_vec_h = []
        for f, ac in huerfanas:
            txt = ac.get("embedding_input_gloss") or ""
            if es_exclamacion_pura(txt):
                pred = predecir_pos_desde_vector(None, txt)
                ac["categoria_gramatical"] = pred["categoria"]
                ac["categoria_origen"] = "inferida_ml"
                ac["pos_mcr"] = pred["pos_mcr"]
                ac["pos_mcr_estado"] = pred["pos_mcr_estado"]
                ac["inferencia_ml"] = pred
            elif txt:
                a_vec_h.append((f, ac))

        if a_vec_h:
            print(f"[3/6] Vectorizando y clasificando {len(a_vec_h):,} huérfanas con ML POS...")
            for tanda in _tandas(a_vec_h, LOTE_OPENAI):
                resp = client.embeddings.create(
                    model=EMBEDDING_MODEL,
                    input=[ac["embedding_input_gloss"] for _, ac in tanda],
                    dimensions=EMBEDDING_DIM,
                )
                for d in resp.data:
                    f, ac = tanda[d.index]
                    vec = d.embedding
                    vectores_huerfanas[(f.id_rlc, ac.get("numero"))] = vec
                    pred = predecir_pos_desde_vector(vec, ac.get("embedding_input_gloss"))
                    ac["categoria_gramatical"] = pred["categoria"]
                    ac["categoria_origen"] = "inferida_ml"
                    ac["pos_mcr"] = pred["pos_mcr"]
                    ac["pos_mcr_estado"] = pred["pos_mcr_estado"]
                    ac["inferencia_ml"] = pred

                    db.add(
                        Incidencia(
                            fase="capa3_ml_pos",
                            tipo="inferencia_categoria_ml",
                            id_entrada=f.id_entrada,
                            lema=f.lema,
                            numero_acepcion=ac.get("numero"),
                            glosa=ac.get("embedding_input_gloss"),
                            resultado=pred["categoria"],
                            pos_mcr=pred["pos_mcr"],
                            genero_proximo=extraer_genero_proximo(
                                ac.get("embedding_input_gloss"), pred["pos_mcr"] or "n"
                            ),
                            justificacion=pred["justificacion"],
                            confianza=pred["confianza"],
                            requiere_revision=pred["requiere_revision"],
                            detalle=pred,
                        )
                    )
        else:
            print("[3/6] Sin huérfanas pendientes de clasificación ML.")

        # ── 4) Poblar/actualizar UCEs + estado_procesamiento en RLC ──────────
        print("[4/6] Poblando UCEs y actualizando estado de RLCs...")
        existentes = {
            (u.id_rlc, u.numero_acepcion): u
            for u in db.query(UnidadConocimientoExplicito).all()
        }

        nuevas_uces = []
        for f in rlcs:
            aceps = f.rlc_json.get("acepciones", []) or []
            n_uces_f = 0
            for ac in aceps:
                if ac.get("pos_mcr_estado") != "mapeada":
                    continue
                if ac.get("estado_uce") not in ("apta_propia", "apta_referida"):
                    continue

                num = ac.get("numero")
                base = ac.get("glosa") or ac.get("glosa_referida")
                texto = ac.get("embedding_input_gloss")
                pos_raw = ac.get("pos_mcr")
                pos = "+".join(pos_raw) if isinstance(pos_raw, list) else pos_raw
                vec_h = vectores_huerfanas.get((f.id_rlc, num))

                u = existentes.get((f.id_rlc, num))
                if not u:
                    u = UnidadConocimientoExplicito(
                        id_uce=uuid.uuid4(),
                        id_rlc=f.id_rlc,
                        numero_acepcion=num,
                        lema=f.lema,
                        pos_mcr=pos,
                        base_gloss=base,
                        embedding_input_gloss=texto,
                        vector=vec_h,
                        glosa_origen=ac.get("embedding_input_origen"),
                        marcas=ac.get("marcas_clasificadas"),
                        ejemplo=ac.get("ejemplo"),
                        offset_mcr=None,
                        tipo_peruanismo="sin_clasificar",
                        relaciones={},
                        estado_revision="pendiente",
                    )
                    db.add(u)
                    existentes[(f.id_rlc, num)] = u
                    nuevas_uces.append(u)
                else:
                    if u.vector is None and vec_h is not None:
                        u.vector = vec_h
                n_uces_f += 1

            tiene_rem_pend = any(ac.get("remision_estado") == "destino_ausente" for ac in aceps)
            if tiene_rem_pend:
                f.estado_procesamiento = "remision_pendiente"
            elif n_uces_f > 0:
                f.estado_procesamiento = "procesado"
            else:
                f.estado_procesamiento = "sin_uce"
            flag_modified(f, "rlc_json")

        db.commit()
        print(f"   ✓ Total UCEs en BD: {len(existentes):,} (nuevas creadas: {len(nuevas_uces):,})")

        # ── 5) Vectorizar UCEs pendientes en lotes de 500 ────────────────────
        sin_vec = (
            db.query(UnidadConocimientoExplicito)
            .filter(UnidadConocimientoExplicito.vector.is_(None))
            .all()
        )
        sin_vec = [u for u in sin_vec if u.embedding_input_gloss]
        if sin_vec:
            print(f"[5/6] Vectorizando {len(sin_vec):,} UCEs con {EMBEDDING_MODEL} (lotes de {LOTE_OPENAI})...")
            n_tandas = (len(sin_vec) + LOTE_OPENAI - 1) // LOTE_OPENAI
            hechos = 0
            for idx, tanda in enumerate(_tandas(sin_vec, LOTE_OPENAI), 1):
                resp = client.embeddings.create(
                    model=EMBEDDING_MODEL,
                    input=[u.embedding_input_gloss for u in tanda],
                    dimensions=EMBEDDING_DIM,
                )
                for d in resp.data:
                    tanda[d.index].vector = d.embedding
                db.commit()
                hechos += len(tanda)
                print(f"   [lote {idx}/{n_tandas}] {hechos:,}/{len(sin_vec):,} vectores guardados")
        else:
            print("[5/6] Todas las UCEs ya tienen vector.")

        # ── 6) Criba simbólica (forma_mcr) + Clasificación umbral doble ──────
        print("[6/6] Ejecutando criba simbólica y clasificación (umbral doble 0.35 / 0.60)...")
        formas = defaultdict(list)
        for word, pos, offset in db.query(FormaMCR.word, FormaMCR.pos, FormaMCR.offset).all():
            formas[(word.lower(), pos)].append(offset)

        a_clasificar = (
            db.query(UnidadConocimientoExplicito)
            .filter(UnidadConocimientoExplicito.tipo_peruanismo == "sin_clasificar")
            .all()
        )

        todos_offsets = set()
        cands_map = {}
        for u in a_clasificar:
            cods = [c for c in (u.pos_mcr or "").split("+") if c]
            cands = []
            vistos = set()
            key_lema = (u.lema or "").strip().lower()
            for c in cods:
                for off in formas.get((key_lema, c), []):
                    if off not in vistos:
                        vistos.add(off)
                        cands.append(off)
            u.forma_en_mcr = bool(cands)
            u.candidatos_mcr = cands
            cands_map[u.id_uce] = cands
            todos_offsets.update(cands)

        ref_vecs = {}
        offs_list = list(todos_offsets)
        for tanda_off in _tandas(offs_list, 1000):
            for off, vec in (
                db.query(ReferenciaMCR.offset, ReferenciaMCR.vector)
                .filter(ReferenciaMCR.offset.in_(tanda_off))
                .all()
            ):
                ref_vecs[off] = _vec(vec)

        stats_tipo = Counter()
        for u in a_clasificar:
            cands = cands_map[u.id_uce]
            if not cands:
                u.tipo_peruanismo = "tipo_2_lexico"
                u.offset_mcr = None
                u.sim_mcr = None
            else:
                vp = _vec(u.vector)
                mejor_sim, mejor_off = -1.0, None
                if vp is not None:
                    for off in cands:
                        rv = ref_vecs.get(off)
                        if rv is None:
                            continue
                        s = _coseno(vp, rv)
                        if s > mejor_sim:
                            mejor_sim, mejor_off = s, off

                if mejor_off is None:
                    u.tipo_peruanismo = "indeterminado"
                    u.offset_mcr = None
                    u.sim_mcr = None
                elif mejor_sim >= CORTE_ALTO:
                    u.tipo_peruanismo = "ya_presente"
                    u.offset_mcr = mejor_off
                    u.sim_mcr = round(mejor_sim, 4)
                elif mejor_sim < CORTE_BAJO:
                    u.tipo_peruanismo = "tipo_1_semantico"
                    u.offset_mcr = mejor_off
                    u.sim_mcr = round(mejor_sim, 4)
                else:
                    u.tipo_peruanismo = "indeterminado"
                    u.offset_mcr = mejor_off
                    u.sim_mcr = round(mejor_sim, 4)
            stats_tipo[u.tipo_peruanismo] += 1

        db.commit()
        t_fase2 = time.perf_counter() - t_inicio
        t_base_por_uce = t_fase2 / max(1, len(existentes))
        print(f"   ✓ Clasificadas {len(a_clasificar):,} UCEs nuevas: {dict(stats_tipo)}")

        # ── 7) Enganche semántico Fase 3 (HNSW local) ────────────────────────
        if not args.saltar_enganche:
            q_eng = db.query(UnidadConocimientoExplicito).filter(
                UnidadConocimientoExplicito.vector.isnot(None),
                UnidadConocimientoExplicito.tipo_peruanismo != "sin_clasificar",
            )
            if not args.forzar_enganche:
                q_eng = q_eng.filter(
                    (UnidadConocimientoExplicito.relaciones.is_(None))
                    | (UnidadConocimientoExplicito.relaciones == {})
                )
            pend_eng = q_eng.all()
            print(f"\n[Fase 3] Enganchando {len(pend_eng):,} UCEs contra referencia_mcr (HNSW)...")

            t_e0 = time.perf_counter()
            for idx, u in enumerate(pend_eng, 1):
                t_u = time.perf_counter()
                enganchar_uce(db, u, commit=False)
                u.tiempo_auto_seg = round(t_base_por_uce + (time.perf_counter() - t_u), 3)
                if idx % 100 == 0 or idx == len(pend_eng):
                    db.commit()
                    vel = idx / max(0.1, time.perf_counter() - t_e0)
                    restante = (len(pend_eng) - idx) / max(0.1, vel)
                    print(f"   ... {idx:,}/{len(pend_eng):,} ({vel:.1f} UCE/s | ETA ~{restante/60:.1f} min)")

        # Resumen final del censo Pre-Test por acepción
        dist_total = dict(
            db.query(UnidadConocimientoExplicito.tipo_peruanismo, Counter)  # placeholder
            if False
            else db.query(UnidadConocimientoExplicito.tipo_peruanismo)
        ) if False else None
        conteo_final = Counter(
            t for (t,) in db.query(UnidadConocimientoExplicito.tipo_peruanismo).all()
        )
        tot = sum(conteo_final.values())
        print("\n" + "=" * 64)
        print(f" CORPUS LOCAL COMPLETADO en {(time.perf_counter() - t_inicio)/60:.1f} min")
        print(f" Total UCEs en BD: {tot:,}")
        for k in ("tipo_2_lexico", "tipo_1_semantico", "indeterminado", "ya_presente", "sin_clasificar"):
            if conteo_final[k]:
                print(f"   {k:18s}: {conteo_final[k]:6,} ({conteo_final[k]/tot*100:5.2f}%)")
        print("=" * 64)


if __name__ == "__main__":
    main()