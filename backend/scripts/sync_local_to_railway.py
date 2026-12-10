"""
SINAPSIS — Sincronización por bloques de Local (Docker) -> Railway
Ubicación: backend/scripts/sync_local_to_railway.py

Modos disponibles:
  - Modo rápido (--solo-tmep): actualiza únicamente `tiempo_auto_seg` en UCEs y
    reemplaza `auditoria_validacion` dentro de una sola transacción atómica (~5s,
    sin re-subir vectores 3072d y sin ventana de caída en producción).
  - Modo completo (sin flags): transfiere las 6 tablas operativas desde cero.
    NO toca `referencia_mcr` ni `forma_mcr` en Railway.

Uso desde backend/:
    $env:RAILWAY_DATABASE_URL="TU_DATABASE_PUBLIC_URL_DE_RAILWAY"

    # Opción recomendada hoy (solo tiempos TMEP + auditoría):
    ..\venv\Scripts\python.exe -m scripts.sync_local_to_railway --solo-tmep

    # Opción completa (si también cambiaron RLCs, vectores o relaciones):
    ..\venv\Scripts\python.exe -m scripts.sync_local_to_railway

    Remove-Item Env:RAILWAY_DATABASE_URL
"""

import argparse
import json
import os
import time
import psycopg2
from psycopg2.extras import execute_values
from dotenv import load_dotenv

load_dotenv()


def _local_url() -> str:
    return (
        f"postgresql://{os.getenv('DB_USER')}:{os.getenv('DB_PASSWORD')}"
        f"@{os.getenv('DB_HOST', 'localhost')}:{os.getenv('DB_PORT', '5432')}"
        f"/{os.getenv('DB_NAME', 'sinapsis_db')}"
    )


def _conectar(dsn: str):
    return psycopg2.connect(
        dsn,
        keepalives=1,
        keepalives_idle=20,
        keepalives_interval=10,
        keepalives_count=5,
    )


def _to_json_str(val):
    if val is None:
        return None
    if isinstance(val, str):
        return val
    return json.dumps(val, ensure_ascii=False)


def _resumen_tmep(cur):
    cur.execute("""
        WITH por_uce AS (
            SELECT
                u.id_uce,
                COALESCE(u.tiempo_auto_seg, 0.0) AS t_auto,
                SUM(COALESCE(a.tiempo_curaduria_seg, 0.0)) AS t_cur
            FROM auditoria_validacion a
            JOIN unidad_conocimiento_explicito u ON a.id_uce = u.id_uce
            WHERE a.tiempo_curaduria_seg IS NOT NULL
            GROUP BY u.id_uce, u.tiempo_auto_seg
        )
        SELECT COUNT(*), COALESCE(AVG((t_auto + t_cur) / 60.0), 0.0)
        FROM por_uce;
    """)
    return cur.fetchone()


def _verificar_paridad(scur, dcur):
    print("\nVerificando paridad Local vs. Railway...")
    tablas = [
        "registro_lexico_crudo",
        "unidad_conocimiento_explicito",
        "auditoria_validacion",
    ]
    for tbl in tablas:
        scur.execute(f"SELECT COUNT(*) FROM {tbl};")
        c_loc = scur.fetchone()[0]
        dcur.execute(f"SELECT COUNT(*) FROM {tbl};")
        c_rwy = dcur.fetchone()[0]
        ok = "✓" if c_loc == c_rwy else "⚠"
        print(f"   {ok} {tbl:<32} Local: {c_loc:>7,} | Railway: {c_rwy:>7,}")

    n_loc, tmep_loc = _resumen_tmep(scur)
    n_rwy, tmep_rwy = _resumen_tmep(dcur)
    ok_tmep = "✓" if (n_loc == n_rwy and abs(tmep_loc - tmep_rwy) < 1e-4) else "⚠"
    print(
        f"   {ok_tmep} {'TMEP (min/acepción)':<32} "
        f"Local: {tmep_loc:.2f} ({n_loc:,}) | Railway: {tmep_rwy:.2f} ({n_rwy:,})"
    )


def sync_solo_tmep(src, dst):
    scur = src.cursor()
    dcur = dst.cursor()

    scur.execute("SELECT id_uce::text, tiempo_auto_seg FROM unidad_conocimiento_explicito;")
    local_uces = scur.fetchall()
    local_ids = {r[0] for r in local_uces}

    dcur.execute("SELECT id_uce::text FROM unidad_conocimiento_explicito;")
    rwy_ids = {r[0] for r in dcur.fetchall()}

    faltantes_en_rwy = local_ids - rwy_ids
    sobrantes_en_rwy = rwy_ids - local_ids

    scur.execute("SELECT COUNT(*) FROM auditoria_validacion;")
    n_aud_loc = scur.fetchone()[0]
    dcur.execute("SELECT COUNT(*) FROM auditoria_validacion;")
    n_aud_rwy = dcur.fetchone()[0]

    print("=" * 66)
    print(" SINCRONIZACIÓN RÁPIDA (--solo-tmep): LOCAL -> RAILWAY")
    print("=" * 66)
    print(f"   UCEs en Local / Railway       : {len(local_ids):,} / {len(rwy_ids):,}")
    print(f"   Desfase de UUIDs              : faltantes={len(faltantes_en_rwy):,}, sobrantes={len(sobrantes_en_rwy):,}")
    print(f"   Auditorías Local -> Railway   : {n_aud_loc:,} (actual en Railway: {n_aud_rwy:,})")
    print("   Operación 100% atómica (no toca vectores, RLCs ni MCR).")
    print("=" * 66)

    if faltantes_en_rwy or sobrantes_en_rwy:
        raise RuntimeError(
            "Los UUIDs de unidad_conocimiento_explicito no coinciden 1:1 entre Local y Railway. "
            "Ejecuta la sincronización completa (sin --solo-tmep)."
        )

    if input(" Escribe 'SYNC TMEP' para continuar: ").strip() != "SYNC TMEP":
        print(" Cancelado.")
        return

    t0 = time.time()

    scur.execute("""
        SELECT id_uce, lexicografo_id, decision, offset_sugerido,
               offset_final, tipo_relacion, notas, tiempo_curaduria_seg, creado_en
        FROM auditoria_validacion
        ORDER BY id ASC;
    """)
    aud_rows = scur.fetchall()

    try:
        print("\n[1/2] Actualizando tiempo_auto_seg en unidad_conocimiento_explicito...")
        execute_values(
            dcur,
            """
            UPDATE unidad_conocimiento_explicito AS u
            SET tiempo_auto_seg = v.tiempo_auto_seg
            FROM (VALUES %s) AS v(id_uce, tiempo_auto_seg)
            WHERE u.id_uce = v.id_uce;
            """,
            local_uces,
            template="(%s::uuid, %s::double precision)",
            page_size=1000,
        )

        print("[2/2] Reemplazando auditoria_validacion...")
        dcur.execute("DELETE FROM auditoria_validacion;")
        if aud_rows:
            execute_values(
                dcur,
                """
                INSERT INTO auditoria_validacion
                    (id_uce, lexicografo_id, decision, offset_sugerido,
                     offset_final, tipo_relacion, notas, tiempo_curaduria_seg, creado_en)
                VALUES %s;
                """,
                aud_rows,
                page_size=1000,
            )

        dst.commit()
    except Exception:
        dst.rollback()
        raise

    print(f"\n ✅ Sincronización TMEP completada en {time.time() - t0:.1f}s.")
    _verificar_paridad(scur, dcur)


def sync_completo(src, dst):
    scur = src.cursor()
    dcur = dst.cursor()

    scur.execute("SELECT COUNT(*) FROM registro_lexico_crudo;")
    n_rlc = scur.fetchone()[0]
    scur.execute("SELECT COUNT(*) FROM unidad_conocimiento_explicito;")
    n_uce = scur.fetchone()[0]
    scur.execute("SELECT COUNT(*) FROM incidencias_procesamiento;")
    n_inc = scur.fetchone()[0]
    scur.execute("SELECT COUNT(*) FROM linea_base_mcr;")
    n_base = scur.fetchone()[0]
    scur.execute("SELECT COUNT(*) FROM auditoria_validacion;")
    n_aud = scur.fetchone()[0]

    print("=" * 66)
    print(" SINCRONIZACIÓN COMPLETA: LOCAL (DOCKER) -> RAILWAY")
    print("=" * 66)
    print(f"   RLC a sincronizar             : {n_rlc:,}")
    print(f"   UCE (+ vectores + relaciones) : {n_uce:,}")
    print(f"   Incidencias ML / auditoría    : {n_inc:,}")
    print(f"   Línea base Pre-Test           : {n_base:,}")
    print(f"   Auditoría / tiempos TMEP      : {n_aud:,}")
    print("   ⚠️  Se limpiarán datos operativos previos en Railway")
    print("       (referencia_mcr y forma_mcr quedan INTACTOS).")
    print("=" * 66)

    if input(" Escribe 'SYNC RAILWAY' para continuar: ").strip() != "SYNC RAILWAY":
        print(" Cancelado.")
        return

    t0 = time.time()

    # 0) Limpiar tablas operativas en Railway para evitar colisiones de FK
    print("\n[0/5] Limpiando tablas operativas en Railway...")
    dcur.execute("DELETE FROM auditoria_validacion;")
    dcur.execute("DELETE FROM unidad_conocimiento_explicito;")
    dcur.execute("DELETE FROM registro_lexico_crudo;")
    dcur.execute("DELETE FROM incidencias_procesamiento;")
    dcur.execute("DELETE FROM jobs_pipeline;")
    dst.commit()

    # 1) Sincronizar control_extraccion_lemas
    print("[1/5] Sincronizando control_extraccion_lemas...")
    scur.execute("""
        SELECT id_lema, lema, url_origen, estado_seci,
               fecha_indexacion, ultima_actualizacion, reintentos_fallidos
        FROM control_extraccion_lemas;
    """)
    cel_rows = scur.fetchall()
    dcur.execute("DELETE FROM control_extraccion_lemas;")
    execute_values(
        dcur,
        """
        INSERT INTO control_extraccion_lemas
            (id_lema, lema, url_origen, estado_seci, fecha_indexacion, ultima_actualizacion, reintentos_fallidos)
        VALUES %s;
        """,
        cel_rows,
        page_size=1000,
    )
    dst.commit()
    print(f"   ✓ {len(cel_rows):,} lemas sincronizados.")

    # 2) Sincronizar registro_lexico_crudo en bloques de 300
    print("[2/5] Sincronizando registro_lexico_crudo...")
    scur.execute("""
        SELECT id_rlc, id_lema, id_entrada, lema, num_acepciones,
               rlc_json, texto_plano, estado_limpieza, estado_procesamiento, fecha_extraccion
        FROM registro_lexico_crudo;
    """)
    hechos = 0
    while True:
        lote = scur.fetchmany(300)
        if not lote:
            break
        datos = [
            (r[0], r[1], r[2], r[3], r[4], _to_json_str(r[5]), r[6], r[7], r[8], r[9])
            for r in lote
        ]
        execute_values(
            dcur,
            """
            INSERT INTO registro_lexico_crudo
                (id_rlc, id_lema, id_entrada, lema, num_acepciones,
                 rlc_json, texto_plano, estado_limpieza, estado_procesamiento, fecha_extraccion)
            VALUES %s;
            """,
            datos,
            page_size=300,
        )
        dst.commit()
        hechos += len(lote)
        print(f"   ... {hechos:,}/{n_rlc:,} RLCs")

    # 3) Sincronizar unidad_conocimiento_explicito (+ vectores) usando cursor de servidor
    print("[3/5] Sincronizando unidad_conocimiento_explicito (+ vectores 3072d)...")
    hechos = 0
    with src.cursor(name="cur_uces_stream") as ucur:
        ucur.itersize = 100
        ucur.execute("""
            SELECT id_uce, id_rlc, numero_acepcion, lema, pos_mcr,
                   base_gloss, embedding_input_gloss, vector::text,
                   glosa_origen, marcas, ejemplo, forma_en_mcr, candidatos_mcr,
                   offset_mcr, tipo_peruanismo, relaciones, sim_mcr,
                   estado_revision, notas_revision, tiempo_auto_seg, creado_en
            FROM unidad_conocimiento_explicito;
        """)
        while True:
            lote = ucur.fetchmany(100)
            if not lote:
                break
            datos = [
                (
                    r[0], r[1], r[2], r[3], r[4], r[5], r[6], r[7], r[8],
                    _to_json_str(r[9]), r[10], r[11], _to_json_str(r[12]),
                    r[13], r[14], _to_json_str(r[15]), r[16], r[17], r[18], r[19], r[20],
                )
                for r in lote
            ]
            execute_values(
                dcur,
                """
                INSERT INTO unidad_conocimiento_explicito
                    (id_uce, id_rlc, numero_acepcion, lema, pos_mcr,
                     base_gloss, embedding_input_gloss, vector,
                     glosa_origen, marcas, ejemplo, forma_en_mcr, candidatos_mcr,
                     offset_mcr, tipo_peruanismo, relaciones, sim_mcr,
                     estado_revision, notas_revision, tiempo_auto_seg, creado_en)
                VALUES %s;
                """,
                datos,
                page_size=100,
            )
            dst.commit()
            hechos += len(lote)
            if hechos % 500 == 0 or hechos == n_uce:
                print(f"   ... {hechos:,}/{n_uce:,} UCEs")

    # 3.5) Sincronizar auditoria_validacion (decisiones + tiempos TMEP)
    print("[3.5/5] Sincronizando auditoria_validacion...")
    scur.execute("""
        SELECT id_uce, lexicografo_id, decision, offset_sugerido,
               offset_final, tipo_relacion, notas, tiempo_curaduria_seg, creado_en
        FROM auditoria_validacion
        ORDER BY id ASC;
    """)
    aud_rows = scur.fetchall()
    if aud_rows:
        execute_values(
            dcur,
            """
            INSERT INTO auditoria_validacion
                (id_uce, lexicografo_id, decision, offset_sugerido,
                 offset_final, tipo_relacion, notas, tiempo_curaduria_seg, creado_en)
            VALUES %s;
            """,
            aud_rows,
            page_size=500,
        )
        dst.commit()
    print(f"   ✓ {len(aud_rows):,} registros de auditoría sincronizados.")

    # 4) Sincronizar incidencias_procesamiento
    print("[4/5] Sincronizando incidencias_procesamiento...")
    scur.execute("""
        SELECT fase, tipo, id_entrada, lema, numero_acepcion, glosa,
               resultado, pos_mcr, genero_proximo, justificacion,
               confianza, requiere_revision, detalle, creado_en
        FROM incidencias_procesamiento;
    """)
    inc_rows = [
        (r[0], r[1], r[2], r[3], r[4], r[5], r[6], r[7], r[8], r[9], r[10], r[11], _to_json_str(r[12]), r[13])
        for r in scur.fetchall()
    ]
    if inc_rows:
        execute_values(
            dcur,
            """
            INSERT INTO incidencias_procesamiento
                (fase, tipo, id_entrada, lema, numero_acepcion, glosa,
                 resultado, pos_mcr, genero_proximo, justificacion,
                 confianza, requiere_revision, detalle, creado_en)
            VALUES %s;
            """,
            inc_rows,
            page_size=500,
        )
        dst.commit()
    print(f"   ✓ {len(inc_rows):,} incidencias sincronizadas.")

    # 5) Sincronizar linea_base_mcr
    print("[5/5] Sincronizando linea_base_mcr...")
    scur.execute("SELECT id_peruanismo, lema, en_mcr_pre, synsets_pre, relaciones_pre FROM linea_base_mcr;")
    base_rows = scur.fetchall()
    if base_rows:
        execute_values(
            dcur,
            """
            INSERT INTO linea_base_mcr (id_peruanismo, lema, en_mcr_pre, synsets_pre, relaciones_pre)
            VALUES %s
            ON CONFLICT (id_peruanismo) DO UPDATE SET
                lema = EXCLUDED.lema,
                en_mcr_pre = EXCLUDED.en_mcr_pre,
                synsets_pre = EXCLUDED.synsets_pre,
                relaciones_pre = EXCLUDED.relaciones_pre;
            """,
            base_rows,
            page_size=2000,
        )
        dst.commit()
    print(f"   ✓ {len(base_rows):,} filas de línea base sincronizadas.")

    print(f"\n ✅ Sincronización completada en {time.time() - t0:.1f}s.")
    _verificar_paridad(scur, dcur)


def main():
    parser = argparse.ArgumentParser(description="Sincroniza PostgreSQL local (Docker) -> Railway.")
    parser.add_argument(
        "--solo-tmep",
        action="store_true",
        help="Actualiza solo tiempo_auto_seg y auditoria_validacion de forma atómica (~5s).",
    )
    args = parser.parse_args()

    railway_url = os.getenv("RAILWAY_DATABASE_URL")
    if not railway_url:
        raise RuntimeError("Define la variable de entorno RAILWAY_DATABASE_URL antes de ejecutar.")

    local_url = _local_url()
    src = _conectar(local_url)
    dst = _conectar(railway_url)

    try:
        if args.solo_tmep:
            sync_solo_tmep(src, dst)
        else:
            sync_completo(src, dst)
    finally:
        src.close()
        dst.close()


if __name__ == "__main__":
    main()