"use client";

import {
  FileSpreadsheet,
  FileText,
  TrendingUp,
  Award,
  Info,
  Clock,
  Users,
  FileDown,
} from "lucide-react";
import {
  getExportCspUrl,
  getExportPrsUrl,
  getExportTmepUrl,
  getExportReporteUrl,
  getExportPdfUrl,
} from "@/services/api";

export function PostTestPanel({ metricas }) {
  if (!metricas || !metricas.corpus) return null;

  const {
    corpus,
    prs,
    tmep,
    aceptadas,
    referencia_superficial_lemas: refLema,
  } = metricas;
  const csp = metricas.csp || metricas.cpw;
  const nUces = corpus.total_uces_evaluadas || 0;
  const curadores = Object.entries(tmep?.por_curador || {});

  return (
    <div className="bg-marino-900/50 border border-acento/30 rounded-xl p-6 space-y-6">
      {/* Encabezado + Exportables */}
      <div className="flex flex-col lg:flex-row lg:items-center justify-between gap-4 border-b border-marino-600/30 pb-4">
        <div>
          <div className="flex flex-wrap items-center gap-2 mb-1">
            <Award className="w-4 h-4 text-acento" />
            <span className="text-[11px] uppercase tracking-[0.2em] text-acento font-medium">
              Evaluación por Acepción (UCE) · {nUces.toLocaleString("es-PE")} acepciones evaluadas
            </span>
          </div>
          <h2 className="font-display text-xl text-niebla">
            Contraste Pre-Test vs. Post-Test (CSP, PRS y TMEP)
          </h2>
        </div>

        <div className="flex flex-wrap gap-2">
          <a
            href={getExportCspUrl()}
            download="ficha_1_csp_post_test.csv"
            className="inline-flex items-center gap-1.5 px-3 py-1.5 rounded-md bg-acento/15 border border-acento/40 text-acento hover:bg-acento hover:text-marino-900 text-xs font-medium transition-colors"
          >
            <FileSpreadsheet className="w-3.5 h-3.5" />
            Ficha 1 · CSP (.csv)
          </a>
          <a
            href={getExportPrsUrl()}
            download="ficha_2_prs_post_test.csv"
            className="inline-flex items-center gap-1.5 px-3 py-1.5 rounded-md bg-acento/15 border border-acento/40 text-acento hover:bg-acento hover:text-marino-900 text-xs font-medium transition-colors"
          >
            <FileSpreadsheet className="w-3.5 h-3.5" />
            Ficha 2 · PRS (.csv)
          </a>
          <a
            href={getExportTmepUrl()}
            download="ficha_3_tmep_post_test.csv"
            className="inline-flex items-center gap-1.5 px-3 py-1.5 rounded-md bg-acento/15 border border-acento/40 text-acento hover:bg-acento hover:text-marino-900 text-xs font-medium transition-colors"
          >
            <Clock className="w-3.5 h-3.5" />
            Ficha 3 · TMEP (.csv)
          </a>
          <a
            href={getExportReporteUrl()}
            download="reporte_post_test_sinapsis.md"
            className="inline-flex items-center gap-1.5 px-3 py-1.5 rounded-md border border-marino-600/60 text-niebla/75 hover:text-niebla hover:bg-marino-700/50 text-xs font-medium transition-colors"
          >
            <FileText className="w-3.5 h-3.5" />
            Reporte (.md)
          </a>
        </div>
      </div>

      {/* Barra de Fichas Oficiales en PDF (Pre-Test y Post-Test) */}
      <div className="flex flex-wrap items-center justify-between gap-2 bg-marino-800/50 border border-marino-600/35 rounded-lg px-4 py-2.5">
        <span className="text-[11px] uppercase tracking-wider text-niebla/60 font-medium">
          Fichas de Registro (PDF):
        </span>
        <div className="flex flex-wrap gap-2">
          {[
            { id: "csp-pre", label: "01-A · CSP Pre" },
            { id: "csp-post", label: "01-B · CSP Post" },
            { id: "prs-pre", label: "02-A · PRS Pre" },
            { id: "prs-post", label: "02-B · PRS Post" },
            { id: "tmep", label: "03 · TMEP" },
          ].map((f) => (
            <a
              key={f.id}
              href={getExportPdfUrl(f.id)}
              target="_blank"
              rel="noopener noreferrer"
              className="inline-flex items-center gap-1.5 px-2.5 py-1 rounded bg-marino-900/80 border border-acento/35 text-niebla/85 hover:bg-acento hover:text-marino-900 text-[11px] font-medium transition-colors"
            >
              <FileDown className="w-3 h-3" />
              {f.label}
            </a>
          ))}
        </div>
      </div>

      {/* Aviso de corte parcial */}
      {!corpus.censo_completo && (
        <div className="bg-marino-800/70 border border-marino-600/40 rounded-lg px-4 py-3 flex items-start gap-3 text-xs text-niebla/70">
          <Info className="w-4 h-4 text-acento flex-shrink-0 mt-0.5" />
          <p className="leading-relaxed">
            <strong className="text-niebla">Medición parcial en curso:</strong> se han procesado{" "}
            <strong className="text-acento">
              {corpus.rlc_procesados.toLocaleString("es-PE")} /{" "}
              {corpus.total_lemas_censo.toLocaleString("es-PE")}
            </strong>{" "}
            lemas ({corpus.avance_corpus_pct}% del DiPerú →{" "}
            <strong className="text-niebla">{nUces.toLocaleString("es-PE")}</strong> acepciones UCE).
            Al vectorizar todo el corpus, el Pre-Test por acepción reflejará la línea base censal
            definitiva sin sesgo por polisemia.
          </p>
        </div>
      )}

      {/* Variable Dependiente: CSP y PRS */}
      <div className="grid grid-cols-1 lg:grid-cols-2 gap-6">
        {/* Bloque CSP */}
        <div className="bg-marino-800/60 border border-marino-600/35 rounded-lg p-5 space-y-4">
          <div className="flex items-center justify-between">
            <h3 className="font-display text-base text-niebla">
              VD · Cobertura Semántica (CSP)
            </h3>
            <span className="inline-flex items-center gap-1 text-xs font-mono px-2.5 py-0.5 rounded-full bg-emerald-500/15 text-emerald-300 border border-emerald-500/30">
              <TrendingUp className="w-3 h-3" />+{(csp.delta_csp_pp ?? csp.delta_cpw_pp).toFixed(2)} pp
            </span>
          </div>

          <div className="grid grid-cols-3 gap-3">
            <div className="bg-marino-900/70 rounded-md p-3 border border-marino-600/25">
              <p className="text-[10px] uppercase tracking-wider text-niebla/45">Pre-Test</p>
              <p className="font-display text-xl text-niebla/80 mt-0.5">
                {(csp.csp_pre ?? csp.cpw_pre).toFixed(2)}%
              </p>
              <p className="text-[11px] text-niebla/40">
                {csp.pre_presentes.toLocaleString("es-PE")} acep.
              </p>
            </div>
            <div className="bg-marino-900/70 rounded-md p-3 border border-acento/40">
              <p className="text-[10px] uppercase tracking-wider text-acento">Post-Test</p>
              <p className="font-display text-xl text-acento mt-0.5">
                {(csp.csp_post ?? csp.cpw_post).toFixed(2)}%
              </p>
              <p className="text-[11px] text-niebla/55">
                {csp.post_presentes.toLocaleString("es-PE")} acep.
              </p>
            </div>
            <div className="bg-marino-900/70 rounded-md p-3 border border-marino-600/25">
              <p className="text-[10px] uppercase tracking-wider text-sky-300/80">Potencial</p>
              <p className="font-display text-xl text-sky-300 mt-0.5">
                {(csp.csp_potencial ?? csp.cpw_potencial).toFixed(2)}%
              </p>
              <p className="text-[11px] text-niebla/40">
                {csp.potencial_presentes.toLocaleString("es-PE")} acep.
              </p>
            </div>
          </div>

          <div className="space-y-1.5">
            <div className="h-2.5 bg-marino-900 rounded-full overflow-hidden relative">
              <div
                className="absolute inset-y-0 left-0 bg-sky-500/35"
                style={{ width: `${Math.min(100, csp.csp_potencial ?? csp.cpw_potencial)}%` }}
              />
              <div
                className="absolute inset-y-0 left-0 bg-emerald-400"
                style={{ width: `${Math.min(100, csp.csp_post ?? csp.cpw_post)}%` }}
              />
              <div
                className="absolute inset-y-0 left-0 bg-acento"
                style={{ width: `${Math.min(100, csp.csp_pre ?? csp.cpw_pre)}%` }}
              />
            </div>
            <div className="flex flex-wrap justify-between text-[11px] text-niebla/50">
              <span>
                Integradas T2: <strong className="text-emerald-300">+{csp.nuevos_t2}</strong>
              </span>
              <span>
                Integradas T1: <strong className="text-acento">+{csp.nuevos_t1}</strong>
              </span>
              <span>
                Brecha: <strong>{csp.post_ausentes.toLocaleString("es-PE")}</strong>
              </span>
            </div>
          </div>
        </div>

        {/* Bloque PRS */}
        <div className="bg-marino-800/60 border border-marino-600/35 rounded-lg p-5 space-y-4">
          <div className="flex items-center justify-between">
            <h3 className="font-display text-base text-niebla">
              VD · Densidad Relacional (PRS)
            </h3>
            <span className="inline-flex items-center gap-1 text-xs font-mono px-2.5 py-0.5 rounded-full bg-emerald-500/15 text-emerald-300 border border-emerald-500/30">
              +{prs.delta_relaciones.toLocaleString("es-PE")} rel.
            </span>
          </div>

          <div className="grid grid-cols-3 gap-3">
            <div className="bg-marino-900/70 rounded-md p-3 border border-marino-600/25">
              <p className="text-[10px] uppercase tracking-wider text-niebla/45">PRS Censal Pre</p>
              <p className="font-display text-xl text-niebla/80 mt-0.5">
                {prs.prs_pre_censal.toFixed(2)}
              </p>
              <p className="text-[11px] text-niebla/40">
                Σ {prs.suma_relaciones_pre.toLocaleString("es-PE")}
              </p>
            </div>
            <div className="bg-marino-900/70 rounded-md p-3 border border-acento/40">
              <p className="text-[10px] uppercase tracking-wider text-acento">PRS Censal Post</p>
              <p className="font-display text-xl text-acento mt-0.5">
                {prs.prs_post_censal.toFixed(2)}
              </p>
              <p className="text-[11px] text-niebla/55">
                Σ {prs.suma_relaciones_post.toLocaleString("es-PE")}
              </p>
            </div>
            <div className="bg-marino-900/70 rounded-md p-3 border border-marino-600/25">
              <p className="text-[10px] uppercase tracking-wider text-emerald-300/80">PRS Nuevas</p>
              <p className="font-display text-xl text-emerald-300 mt-0.5">
                {prs.prs_nuevos_integrados.toFixed(2)}
              </p>
              <p className="text-[11px] text-niebla/40">De 0.00 en Pre</p>
            </div>
          </div>

          <div className="flex flex-wrap justify-between text-[11px] text-niebla/50 pt-1 border-t border-marino-600/25">
            <span>
              PRS presentes: <strong>{prs.prs_pre_presentes.toFixed(2)}</strong> →{" "}
              <strong className="text-acento">{prs.prs_post_presentes.toFixed(2)}</strong>
            </span>
            <span>
              Ref. MCR 3.0 (synset):{" "}
              <strong className="text-niebla">{prs.prs_referencia_synset.toFixed(2)}</strong>
            </span>
          </div>
        </div>
      </div>

      {/* Variable Independiente: TMEP */}
      {tmep && (
        <div className="bg-marino-800/60 border border-marino-600/35 rounded-lg p-5 space-y-4">
          <div className="flex flex-wrap items-center justify-between gap-2">
            <div className="flex items-center gap-2">
              <Clock className="w-4 h-4 text-acento" />
              <h3 className="font-display text-base text-niebla">
                VI · Eficiencia Operativa — Tiempo Promedio de Estructuración (TMEP)
              </h3>
            </div>
            {tmep.factor_eficiencia > 0 ? (
              <span className="inline-flex items-center gap-1 text-xs font-mono px-2.5 py-0.5 rounded-full bg-emerald-500/15 text-emerald-300 border border-emerald-500/30">
                {tmep.factor_eficiencia}x más rápido por acepción (-{tmep.reduccion_pct}%)
              </span>
            ) : (
              <span className="text-xs text-niebla/45">Sin curadurías cronometradas aún</span>
            )}
          </div>

          <div className="grid grid-cols-1 sm:grid-cols-3 gap-3">
            <div className="bg-marino-900/70 rounded-md p-3 border border-marino-600/25">
              <p className="text-[10px] uppercase tracking-wider text-niebla/45">Método Manual (Acepción)</p>
              <p className="font-display text-xl text-red-300/90 mt-0.5">
                {tmep.tmep_manual_min.toFixed(1)} min
              </p>
              <p className="text-[11px] text-niebla/40">Línea base / acepción</p>
            </div>

            <div className="bg-marino-900/70 rounded-md p-3 border border-acento/40">
              <p className="text-[10px] uppercase tracking-wider text-acento">TMEP Medido (Lema)</p>
              <p className="font-display text-xl text-acento mt-0.5">
                {tmep.tmep_lema_min.toFixed(2)} min
              </p>
              <p className="text-[11px] text-niebla/55">
                Meta tesis: ≤ {tmep.tmep_meta_min.toFixed(1)} min
              </p>
            </div>

            <div className="bg-marino-900/70 rounded-md p-3 border border-marino-600/25">
              <p className="text-[10px] uppercase tracking-wider text-niebla/45">
                TMEP Medido (Acepción)
              </p>
              <p className="font-display text-xl text-niebla mt-0.5">
                {tmep.tmep_acepcion_min.toFixed(2)} min
              </p>
              <p className="text-[11px] text-niebla/45">
                Auto {tmep.tiempo_auto_prom_seg}s · HITL {tmep.tiempo_curaduria_prom_seg}s
              </p>
            </div>
          </div>

          {curadores.length > 0 && (
            <div className="flex flex-wrap items-center gap-2 pt-2 border-t border-marino-600/25 text-xs">
              <span className="inline-flex items-center gap-1.5 text-niebla/50">
                <Users className="w-3.5 h-3.5 text-acento/75" />
                Promedio por curador:
              </span>
              {curadores.map(([nombre, info]) => (
                <span
                  key={nombre}
                  className="px-2.5 py-0.5 rounded-full bg-marino-900 border border-marino-600/40 text-niebla/80"
                >
                  <strong className="text-acento">{nombre}</strong>: prom. {info.prom_seg}s
                </span>
              ))}
            </div>
          )}
        </div>
      )}

      {/* Pie de curaduría validada + referencia superficial */}
      <div className="flex flex-wrap items-center justify-between gap-3 text-xs text-niebla/55 bg-marino-900/70 border border-marino-600/30 rounded-lg px-4 py-3">
        <div className="flex flex-wrap gap-4">
          <span>
            UCEs aceptadas:{" "}
            <strong className="text-acento font-mono">{aceptadas.total.toLocaleString("es-PE")}</strong>
          </span>
          <span>
            Hiperónimos:{" "}
            <strong className="text-niebla">{aceptadas.por_relacion?.has_hyperonym || 0}</strong>
          </span>
          <span>
            Sinónimos:{" "}
            <strong className="text-emerald-300">{aceptadas.por_relacion?.near_synonym || 0}</strong>
          </span>
        </div>
        {refLema?.total > 0 && (
          <span className="text-[11px] text-niebla/40">
            Ref. superficial por forma (Fase 0): {refLema.csp_forma_pct ?? refLema.cpw_forma_pct}% (
            {refLema.presentes_forma.toLocaleString("es-PE")}/{refLema.total.toLocaleString("es-PE")})
          </span>
        )}
      </div>
    </div>
  );
}