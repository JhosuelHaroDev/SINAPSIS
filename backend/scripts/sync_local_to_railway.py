"""
SINAPSIS — Sincronización por bloques de Local (Docker) -> Railway
Ubicación: backend/scripts/sync_local_to_railway.py

Transfiere desde PostgreSQL local a Railway:
  1. control_extraccion_lemas (actualiza estados y reintentos)
  2. registro_lexico_crudo (RLCs completos)
  3. unidad_conocimiento_explicito (UCEs + vectores 3072d + relaciones Fase 3)
  4. incidencias_procesamiento (auditoría ML / limpieza)
  5. linea_base_mcr (snapshot Pre-Test)

NO toca `referencia_mcr.vector` ni `forma_mcr` en Railway (ya cargados).

Uso desde backend/:
    $env:RAILWAY_DATABASE_URL="TU_DATABASE_PUBLIC_URL_DE_RAILWAY"
    ..\venv\Scripts\python.exe -m scripts.sync_local_to_railway
    Remove-Item Env:RAILWAY_DATABASE_URL
"""

import os
import json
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


def main():
    railway_url = os.getenv("RAILWAY_DATABASE_URL")
    if not railway_url:
        raise RuntimeError("Define la variable de entorno RAILWAY_DATABASE_URL antes de ejecutar.")

    local_url = _local_url()
    src = _conectar(local_url)
    dst = _conectar(railway_url)

    try:
        scur = src.cursor()
        dcur = dst.cursor()

        # Conteos en origen (local)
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

        print("=" * 64)
        print(" SINCRONIZACIÓN LOCAL (DOCKER) -> RAILWAY")
        print("=" * 64)
        print(f"   RLC a sincronizar             : {n_rlc:,}")
        print(f"   UCE (+ vectores + relaciones) : {n_uce:,}")
        print(f"   Incidencias ML / auditoría    : {n_inc:,}")
        print(f"   Línea base Pre-Test           : {n_base:,}")
        print(f"   Auditoría / tiempos TMEP      : {n_aud:,}")
        print("   ⚠️  Se limpiarán datos operativos previos en Railway")
        print("       (referencia_mcr y forma_mcr quedan INTACTOS).")
        print("=" * 64)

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

        # 1) Sincronizar control_extraccion_lemas (UPSERT por url_origen)
        print("[1/5] Sincronizando control_extraccion_lemas...")
        scur.execute("""
            SELECT id_lema, lema, url_origen, estado_seci,
                   fecha_indexacion, ultima_actualizacion, reintentos_fallidos
            FROM control_extraccion_lemas;
        """)
        cel_rows = scur.fetchall()
        # Reemplazamos para garantizar que los UUID id_lema coincidan 1:1 con RLC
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

        # 3) Sincronizar unidad_conocimiento_explicito (+ vectores) en bloques de 100
        print("[3/5] Sincronizando unidad_conocimiento_explicito (+ vectores 3072d)...")
        scur.execute("""
            SELECT id_uce, id_rlc, numero_acepcion, lema, pos_mcr,
                   base_gloss, embedding_input_gloss, vector::text,
                   glosa_origen, marcas, ejemplo, forma_en_mcr, candidatos_mcr,
                   offset_mcr, tipo_peruanismo, relaciones, sim_mcr,
                   estado_revision, notas_revision, tiempo_auto_seg, creado_en
            FROM unidad_conocimiento_explicito;
        """)
        hechos = 0
        while True:
            lote = scur.fetchmany(100)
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

        # 5) Sincronizar linea_base_mcr si está cargada en local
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
    finally:
        src.close()
        dst.close()


if __name__ == "__main__":
    main()