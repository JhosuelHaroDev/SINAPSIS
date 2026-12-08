"use client";

import { useState, useEffect, useRef, useMemo, useCallback } from "react";
import { useRouter } from "next/navigation";
import {
  ArrowLeft,
  Search,
  Check,
  AlertTriangle,
  X,
  GitBranch,
  History,
  Sparkles,
  BookOpen,
  Clock,
  Pause,
  Play,
  User,
  ListChecks,
  CheckCircle2,
} from "lucide-react";
import {
  fetchPropuestaDetalle,
  revisarPropuesta,
  buscarSynsetsMCR,
} from "@/services/api";
import NetworkViewer from "@/components/NetworkViewer";
import { TipoBadge } from "@/components/peruanismos/TipoBadge";
import { LoadingSpinner } from "@/components/ui/LoadingSpinner";
import { Toast } from "@/components/ui/Toast";

const RELACION_OPCIONES = [
  {
    id: "has_hyperonym",
    label: "Hiperónimo (crear synset)",
    desc: "Concepto propio que se enlaza como hipónimo bajo el synset elegido.",
  },
  {
    id: "near_synonym",
    label: "Sinónimo (agregar variante)",
    desc: "Equivalente léxico directo que se integra dentro del synset existente.",
  },
  {
    id: "variante_existente",
    label: "Ya cubierto en WordNet",
    desc: "El sentido ya está representado en el MCR sin necesidad de inserción.",
  },
];

const ESTADO_STYLES = {
  pendiente: "bg-acento/15 text-acento border-acento/30",
  observado: "bg-amber-500/15 text-amber-300 border-amber-500/30",
  aceptado: "bg-emerald-500/15 text-emerald-300 border-emerald-500/30",
  rechazado: "bg-red-500/15 text-red-300 border-red-500/30",
};

function formatearCronometro(segundos) {
  const mins = Math.floor(segundos / 60);
  const secs = Math.floor(segundos % 60);
  return `${String(mins).padStart(2, "0")}:${String(secs).padStart(2, "0")}`;
}

export default function PropuestaDetallePage({ params }) {
  const router = useRouter();
  const { id } = params;

  const [data, setData] = useState(null);
  const [loading, setLoading] = useState(true);
  const [saving, setSaving] = useState(false);
  const [toast, setToast] = useState({ message: "", type: "info" });

  // Multi-curador + Cronómetro inteligente TMEP
  const [curador, setCurador] = useState("Curador 1");
  const [elapsedSec, setElapsedSec] = useState(0);
  const [manualPaused, setManualPaused] = useState(false);
  const [tabHidden, setTabHidden] = useState(false);

  // Estado curatorial editable
  const [notas, setNotas] = useState("");
  const [selectedSynset, setSelectedSynset] = useState(null);
  const [tipoRelacion, setTipoRelacion] = useState("has_hyperonym");
  const [rightTab, setRightTab] = useState("candidatos"); // "candidatos" | "grafo"

  // Buscador manual MCR
  const [isSearchOpen, setIsSearchOpen] = useState(false);
  const [searchTerm, setSearchTerm] = useState("");
  const [searchResults, setSearchResults] = useState([]);
  const [isSearching, setIsSearching] = useState(false);
  const searchTimeoutRef = useRef(null);

  useEffect(() => {
    if (typeof window !== "undefined") {
      const saved = localStorage.getItem("sinapsis_curador");
      if (saved) setCurador(saved);
    }
  }, []);

  useEffect(() => {
    const onVisibility = () => {
      setTabHidden(document.visibilityState === "hidden");
    };
    document.addEventListener("visibilitychange", onVisibility);
    return () => document.removeEventListener("visibilitychange", onVisibility);
  }, []);

  useEffect(() => {
    if (loading || !data || saving || manualPaused || tabHidden) return;
    const timer = setInterval(() => {
      setElapsedSec((prev) => prev + 1);
    }, 1000);
    return () => clearInterval(timer);
  }, [loading, data, saving, manualPaused, tabHidden]);

  useEffect(() => {
    const load = async () => {
      setLoading(true);
      setElapsedSec(0);
      setManualPaused(false);
      setRightTab("candidatos");
      try {
        const res = await fetchPropuestaDetalle(id);
        setData(res);
        setNotas(res.propuesta?.notas_revision || "");
        setSelectedSynset(res.synset_mas_cercano || res.relaciones?.synset_objetivo || null);
        setTipoRelacion(
          res.relaciones?.relacion_propuesta ||
            (res.clasificacion?.tipo === "ya_presente" ? "variante_existente" : "has_hyperonym")
        );
      } catch (err) {
        setToast({ message: `Error cargando ficha: ${err.message}`, type: "error" });
      } finally {
        setLoading(false);
      }
    };
    load();
  }, [id]);

  const handleDecision = useCallback(
    async (decision) => {
      if (saving) return;
      if ((decision === "rechazar" || decision === "observar") && !notas.trim()) {
        setToast({
          message: "Escribe un motivo en las notas para observar o rechazar la propuesta.",
          type: "error",
        });
        return;
      }

      setSaving(true);
      try {
        const offsetOriginal = data?.synset_mas_cercano?.offset || null;
        const nuevoOffset =
          selectedSynset && selectedSynset.offset !== offsetOriginal
            ? selectedSynset.offset
            : null;

        await revisarPropuesta(
          id,
          decision,
          notas,
          nuevoOffset,
          tipoRelacion,
          curador.trim() || "Curador 1",
          Math.max(1, elapsedSec)
        );
        router.push("/dashboard/lexicografo");
      } catch (err) {
        setToast({ message: `Error al guardar decisión: ${err.message}`, type: "error" });
        setSaving(false);
      }
    },
    [saving, notas, data, selectedSynset, id, tipoRelacion, curador, elapsedSec, router]
  );

  // Atajo Ctrl+Enter para aceptar rápidamente
  useEffect(() => {
    const onKeyDown = (e) => {
      if ((e.ctrlKey || e.metaKey) && e.key === "Enter" && !loading && data && !saving) {
        e.preventDefault();
        handleDecision("aceptar");
      }
    };
    window.addEventListener("keydown", onKeyDown);
    return () => window.removeEventListener("keydown", onKeyDown);
  }, [handleDecision, loading, data, saving]);

  const liveUceForGraph = useMemo(() => {
    if (!data) return null;
    const baseRel = data.relaciones || {};
    const aristasBase = Array.isArray(baseRel.relaciones_grafo) ? baseRel.relaciones_grafo : [];
    const secundarias = aristasBase.filter((a) => !a.principal);

    const etiquetaMap = {
      near_synonym: "sinónimo (near_synonym)",
      has_hyperonym: "es un / hiperónimo (has_hyperonym)",
      variante_existente: "ya en WordNet",
    };

    const aristasVivas = selectedSynset
      ? [
          {
            tipo: tipoRelacion,
            etiqueta: etiquetaMap[tipoRelacion] || tipoRelacion,
            target_offset: selectedSynset.offset,
            target_sinonimos: selectedSynset.sinonimos,
            target_glosa: selectedSynset.glosa_es || selectedSynset.glosa_en,
            score: selectedSynset.similitud ?? selectedSynset.score_coseno ?? null,
            principal: true,
          },
          ...secundarias.filter((s) => s.target_offset !== selectedSynset.offset),
        ]
      : aristasBase;

    return {
      lema: data.peruanismo.lema,
      pos_mcr: data.peruanismo.pos,
      numero_acepcion: data.peruanismo.numero_acepcion,
      base_gloss: data.peruanismo.glosa,
      tipo_peruanismo: data.clasificacion.tipo,
      relaciones: {
        ...baseRel,
        relacion_propuesta: tipoRelacion,
        relaciones_grafo: aristasVivas,
      },
    };
  }, [data, selectedSynset, tipoRelacion]);

  const handleSearchChange = (e) => {
    const val = e.target.value;
    setSearchTerm(val);
    if (searchTimeoutRef.current) clearTimeout(searchTimeoutRef.current);

    if (val.trim().length < 2) {
      setSearchResults([]);
      return;
    }

    searchTimeoutRef.current = setTimeout(async () => {
      setIsSearching(true);
      try {
        const results = await buscarSynsetsMCR(val, data?.peruanismo?.pos);
        setSearchResults(results);
      } catch {
        setSearchResults([]);
      } finally {
        setIsSearching(false);
      }
    }, 350);
  };

  if (loading) return <LoadingSpinner text="Cargando ficha de curaduría…" />;
  if (!data) {
    return (
      <div className="py-16 text-center space-y-3">
        <p className="text-red-300 text-sm">No se pudo cargar la propuesta.</p>
        <button
          onClick={() => router.push("/dashboard/lexicografo")}
          className="text-xs text-acento underline"
        >
          Volver a la bandeja
        </button>
      </div>
    );
  }

  const { peruanismo, clasificacion, relaciones, propuesta, historial_auditoria } = data;
  const candidatosTop = Array.isArray(relaciones?.candidatos) ? relaciones.candidatos : [];
  const evidenciaCriba = relaciones?.evidencia_criba;
  const ultimoHistorial = historial_auditoria?.[0];

  const handleSeleccionarHomografo = () => {
    if (!evidenciaCriba?.offset_homografo) return;
    setSelectedSynset({
      offset: evidenciaCriba.offset_homografo,
      sinonimos: evidenciaCriba.sinonimos_homografo || peruanismo.lema,
      glosa_es: evidenciaCriba.glosa_es_homografo,
      similitud: evidenciaCriba.sim_homografo,
    });
    setTipoRelacion("variante_existente");
  };

  return (
    <div className="w-full max-w-[1600px] mx-auto space-y-4 pb-8">
      <Toast
        message={toast.message}
        type={toast.type}
        onClose={() => setToast({ message: "", type: "info" })}
      />

      {/* Cabecera compacta en una sola franja */}
      <div className="flex flex-wrap items-center justify-between gap-3 bg-marino-900/60 border border-marino-600/35 rounded-lg px-4 py-3">
        <div className="flex flex-wrap items-center gap-3 min-w-0">
          <button
            onClick={() => router.back()}
            className="inline-flex items-center gap-1 text-xs px-2.5 py-1.5 rounded-md border border-marino-600/50 text-niebla/70 hover:text-acento hover:border-acento/40 transition-colors"
          >
            <ArrowLeft className="w-3.5 h-3.5" />
            Volver
          </button>

          <h1 className="font-display text-2xl text-niebla leading-none">{peruanismo.lema}</h1>

          <span className="text-xs font-mono px-2 py-0.5 rounded bg-marino-800 border border-marino-600/50 text-niebla/75">
            {peruanismo.pos} · #{peruanismo.numero_acepcion}
          </span>

          <TipoBadge tipo={clasificacion.tipo} />

          <span className="text-xs text-niebla/45 hidden xl:inline truncate">
            {clasificacion.tipo_legible}
          </span>
        </div>

        <div className="flex flex-wrap items-center gap-2">
          <span className="inline-flex items-center gap-1.5 text-xs px-2.5 py-1 rounded-md bg-marino-800/80 border border-marino-600/40 text-niebla/75">
            <User className="w-3.5 h-3.5 text-acento/80" />
            {curador}
          </span>

          <div
            className={`inline-flex items-center gap-2 px-2.5 py-1 rounded-md border text-xs font-mono ${
              manualPaused
                ? "bg-amber-500/10 border-amber-500/35 text-amber-300"
                : "bg-marino-800 border-acento/40 text-acento"
            }`}
            title="Tiempo activo de curaduría (auto-pausa al cambiar de pestaña)"
          >
            <Clock className="w-3.5 h-3.5" />
            <span>{formatearCronometro(elapsedSec)}</span>
            <button
              type="button"
              onClick={() => setManualPaused((p) => !p)}
              aria-label={manualPaused ? "Reanudar cronómetro" : "Pausar cronómetro"}
              className="p-0.5 rounded hover:bg-marino-700/60 transition-colors"
            >
              {manualPaused ? <Play className="w-3 h-3" /> : <Pause className="w-3 h-3" />}
            </button>
          </div>

          <span
            className={`text-[11px] uppercase tracking-wider px-2.5 py-1 rounded-full border font-medium ${
              ESTADO_STYLES[propuesta.estado_revision] || ESTADO_STYLES.pendiente
            }`}
          >
            {propuesta.estado_revision}
          </span>
        </div>
      </div>

      {/* Aviso multi-curador si ya fue revisada */}
      {propuesta.estado_revision !== "pendiente" && ultimoHistorial && (
        <div className="bg-amber-500/10 border border-amber-500/30 rounded-lg px-4 py-2.5 flex items-center gap-2.5 text-xs text-amber-200">
          <AlertTriangle className="w-4 h-4 text-amber-400 flex-shrink-0" />
          <p>
            Ficha ya evaluada como <strong>{propuesta.estado_revision}</strong> por{" "}
            <strong>{ultimoHistorial.lexicografo_id || "un curador"}</strong>. Guardar una nueva
            decisión quedará registrado como reevaluación.
          </p>
        </div>
      )}

      {/* Cockpit Principal: 2 columnas optimizadas sin scroll */}
      <div className="grid grid-cols-1 xl:grid-cols-12 gap-4 items-start">
        {/* ═══ COLUMNA IZQUIERDA (5 cols): Evidencia DiPerú + Decisión inmediata ═══ */}
        <div className="xl:col-span-5 space-y-4">
          {/* Evidencia DiPerú */}
          <div className="bg-marino-900/50 border border-marino-600/35 rounded-lg p-4 space-y-3.5">
            <div className="flex items-center justify-between border-b border-marino-600/30 pb-2.5">
              <div className="flex items-center gap-2">
                <BookOpen className="w-4 h-4 text-acento" />
                <h2 className="font-display text-base text-niebla">Evidencia DiPerú (UCE)</h2>
              </div>
              <span className="text-[10px] uppercase tracking-wider text-niebla/45">
                {peruanismo.glosa_origen === "glosa_referida" ? "Remisión" : "Glosa propia"}
              </span>
            </div>

            <p className="text-[15px] text-niebla leading-relaxed">{peruanismo.glosa}</p>

            {peruanismo.ejemplo && (
              <p className="text-xs text-niebla/75 italic border-l-2 border-acento/60 pl-3 py-0.5">
                «{peruanismo.ejemplo}»
              </p>
            )}

            <div className="flex flex-wrap items-center gap-2">
              {relaciones?.genero_proximo && (
                <span className="text-[11px] bg-marino-800 border border-acento/30 text-niebla/80 px-2.5 py-0.5 rounded-md">
                  <strong className="text-acento">Género próximo:</strong>{" "}
                  <span className="font-mono">{relaciones.genero_proximo}</span>
                </span>
              )}

              {peruanismo.marcas &&
                Object.entries(peruanismo.marcas)
                  .filter(([, v]) => Array.isArray(v) && v.length > 0)
                  .flatMap(([cat, list]) =>
                    list.map((m, idx) => (
                      <span
                        key={`${cat}-${idx}`}
                        title={m.expansion || undefined}
                        className="text-[11px] bg-marino-800 border border-marino-600/50 text-niebla/75 px-2 py-0.5 rounded-md"
                      >
                        <strong className="capitalize text-acento/80">{cat}:</strong> {m.abrev}
                      </span>
                    ))
                  )}
            </div>

            {/* Evidencia de criba (Homógrafo MCR) con selección en 1 clic */}
            {evidenciaCriba && evidenciaCriba.offset_homografo && (
              <div className="bg-red-950/25 border border-red-500/30 rounded-md p-3 space-y-1.5">
                <div className="flex items-center justify-between gap-2">
                  <p className="text-[10px] uppercase tracking-wider text-red-300 font-semibold">
                    Homógrafo MCR · cos{" "}
                    {evidenciaCriba.sim_homografo != null
                      ? evidenciaCriba.sim_homografo.toFixed(3)
                      : "—"}
                  </p>
                  <button
                    type="button"
                    onClick={handleSeleccionarHomografo}
                    className="inline-flex items-center gap-1 text-[11px] px-2 py-0.5 rounded bg-sky-500/15 border border-sky-400/40 text-sky-300 hover:bg-sky-500/30 transition-colors"
                    title="Usa este synset y marca el peruanismo como ya cubierto en WordNet"
                  >
                    <CheckCircle2 className="w-3 h-3" />
                    Es este sentido (Ya cubierto)
                  </button>
                </div>
                <p className="text-xs text-niebla/90">
                  <strong>{evidenciaCriba.sinonimos_homografo}</strong>{" "}
                  <span className="font-mono text-niebla/45">({evidenciaCriba.offset_homografo})</span>
                </p>
                {evidenciaCriba.glosa_es_homografo && (
                  <p className="text-xs text-niebla/60 leading-snug">
                    {evidenciaCriba.glosa_es_homografo}
                  </p>
                )}
              </div>
            )}
          </div>

          {/* Panel de Decisión Curatorial — SIEMPRE visible sin scroll */}
          <div className="bg-marino-900/70 border border-acento/35 rounded-lg p-4 space-y-3">
            <div className="flex items-center justify-between">
              <h2 className="font-display text-base text-acento">Decisión Lexicográfica</h2>
              <span className="text-[11px] text-niebla/45">Atajo: Ctrl + Enter = Aceptar</span>
            </div>

            <textarea
              value={notas}
              onChange={(e) => setNotas(e.target.value)}
              placeholder="Notas u observaciones (obligatorio para observar o rechazar)…"
              rows={2}
              className="w-full bg-marino-800 border border-marino-600/50 rounded-md p-2.5 text-sm text-niebla placeholder:text-niebla/35 focus:border-acento focus:outline-none resize-none"
            />

            <div className="grid grid-cols-3 gap-2.5">
              <button
                disabled={saving}
                onClick={() => handleDecision("aceptar")}
                className="inline-flex items-center justify-center gap-1.5 py-2.5 rounded-md bg-emerald-600/25 hover:bg-emerald-600/40 text-emerald-200 border border-emerald-500/45 text-xs sm:text-sm font-semibold transition-colors disabled:opacity-40"
              >
                <Check className="w-4 h-4" />
                Aceptar
              </button>

              <button
                disabled={saving || !notas.trim()}
                onClick={() => handleDecision("observar")}
                title={!notas.trim() ? "Escribe una nota para observar" : ""}
                className="inline-flex items-center justify-center gap-1.5 py-2.5 rounded-md bg-amber-500/15 hover:bg-amber-500/30 text-amber-200 border border-amber-500/35 text-xs sm:text-sm font-medium transition-colors disabled:opacity-35 disabled:cursor-not-allowed"
              >
                <AlertTriangle className="w-4 h-4" />
                Observar
              </button>

              <button
                disabled={saving || !notas.trim()}
                onClick={() => handleDecision("rechazar")}
                title={!notas.trim() ? "Escribe un motivo para rechazar" : ""}
                className="inline-flex items-center justify-center gap-1.5 py-2.5 rounded-md bg-red-500/15 hover:bg-red-500/30 text-red-200 border border-red-500/35 text-xs sm:text-sm font-medium transition-colors disabled:opacity-35 disabled:cursor-not-allowed"
              >
                <X className="w-4 h-4" />
                Rechazar
              </button>
            </div>
          </div>
        </div>

        {/* ═══ COLUMNA DERECHA (7 cols): Enganche MCR + Top-5 completos / Grafo ═══ */}
        <div className="xl:col-span-7 bg-marino-900/50 border border-marino-600/35 rounded-lg p-4 space-y-4">
          {/* Header derecho con switch Candidatos / Grafo + Buscador */}
          <div className="flex flex-wrap items-center justify-between gap-2 border-b border-marino-600/30 pb-2.5">
            <div className="flex items-center gap-2">
              <Sparkles className="w-4 h-4 text-acento" />
              <h2 className="font-display text-base text-niebla">Enganche en WordNet (MCR)</h2>
            </div>

            <div className="flex items-center gap-2">
              <div className="inline-flex bg-marino-800 p-0.5 rounded-md border border-marino-600/40">
                <button
                  type="button"
                  onClick={() => setRightTab("candidatos")}
                  className={`inline-flex items-center gap-1.5 px-2.5 py-1 rounded text-xs transition-colors ${
                    rightTab === "candidatos"
                      ? "bg-acento text-marino-900 font-semibold"
                      : "text-niebla/65 hover:text-niebla"
                  }`}
                >
                  <ListChecks className="w-3.5 h-3.5" />
                  Candidatos ({candidatosTop.length})
                </button>
                <button
                  type="button"
                  onClick={() => setRightTab("grafo")}
                  className={`inline-flex items-center gap-1.5 px-2.5 py-1 rounded text-xs transition-colors ${
                    rightTab === "grafo"
                      ? "bg-acento text-marino-900 font-semibold"
                      : "text-niebla/65 hover:text-niebla"
                  }`}
                >
                  <GitBranch className="w-3.5 h-3.5" />
                  Grafo
                </button>
              </div>

              <button
                type="button"
                onClick={() => {
                  setRightTab("candidatos");
                  setIsSearchOpen((v) => !v);
                }}
                className={`inline-flex items-center gap-1.5 text-xs px-2.5 py-1.5 rounded-md border transition-colors ${
                  isSearchOpen
                    ? "bg-acento/15 border-acento/50 text-acento"
                    : "border-marino-600/50 text-niebla/75 hover:text-acento hover:border-acento/40"
                }`}
              >
                <Search className="w-3.5 h-3.5" />
                {isSearchOpen ? "Cerrar" : "Buscar MCR"}
              </button>
            </div>
          </div>

          {/* Selector de Tipo de Relación */}
          <div className="grid grid-cols-1 sm:grid-cols-3 gap-2">
            {RELACION_OPCIONES.map((op) => {
              const active = tipoRelacion === op.id;
              return (
                <button
                  key={op.id}
                  type="button"
                  onClick={() => setTipoRelacion(op.id)}
                  title={op.desc}
                  className={`text-left px-3 py-2 rounded-md border text-xs transition-all ${
                    active
                      ? "bg-acento/15 border-acento text-acento font-semibold"
                      : "bg-marino-800/60 border-marino-600/40 text-niebla/65 hover:text-niebla"
                  }`}
                >
                  {op.label}
                </button>
              );
            })}
          </div>

          {rightTab === "candidatos" ? (
            <div className="space-y-3">
              {/* Buscador manual inline */}
              {isSearchOpen && (
                <div className="bg-marino-800 border border-acento/40 rounded-lg p-3 space-y-2">
                  <input
                    type="text"
                    value={searchTerm}
                    onChange={handleSearchChange}
                    placeholder={`Buscar sinónimo o glosa en MCR (POS: ${peruanismo.pos})…`}
                    className="w-full bg-marino-900 border border-marino-600/60 rounded-md px-3 py-1.5 text-sm text-niebla focus:border-acento focus:outline-none"
                    autoFocus
                  />
                  {isSearching && <p className="text-xs text-niebla/50">Buscando synsets…</p>}
                  {searchResults.length > 0 && (
                    <div className="max-h-48 overflow-y-auto divide-y divide-marino-600/30 border border-marino-600/40 rounded-md bg-marino-900">
                      {searchResults.map((res) => (
                        <button
                          key={res.offset}
                          type="button"
                          onClick={() => {
                            setSelectedSynset(res);
                            setIsSearchOpen(false);
                            setSearchTerm("");
                            setSearchResults([]);
                          }}
                          className="w-full text-left px-3 py-2 hover:bg-marino-700/60 transition-colors"
                        >
                          <div className="flex justify-between gap-2 text-xs">
                            <span className="font-semibold text-acento-claro">{res.sinonimos}</span>
                            <span className="font-mono text-niebla/45 flex-shrink-0">{res.offset}</span>
                          </div>
                          <p className="text-[11px] text-niebla/60 truncate">
                            {res.glosa_es || res.glosa_en || "Sin glosa"}
                          </p>
                        </button>
                      ))}
                    </div>
                  )}
                </div>
              )}

              {/* Synset objetivo activo */}
              {selectedSynset ? (
                <div className="bg-marino-800/85 border border-acento/40 rounded-lg px-4 py-3 space-y-1">
                  <div className="flex items-center justify-between gap-2">
                    <div className="flex items-center gap-2 min-w-0">
                      <span className="text-[10px] uppercase tracking-widest text-acento font-semibold flex-shrink-0">
                        Seleccionado:
                      </span>
                      <span className="text-sm font-semibold text-niebla truncate">
                        {selectedSynset.sinonimos}
                      </span>
                    </div>
                    <div className="flex items-center gap-2 flex-shrink-0">
                      {(selectedSynset.similitud != null || selectedSynset.score_coseno != null) && (
                        <span className="text-[11px] font-mono text-acento">
                          {((selectedSynset.similitud ?? selectedSynset.score_coseno) * 100).toFixed(1)}%
                        </span>
                      )}
                      <span className="text-[11px] font-mono text-niebla/60 bg-marino-900 px-2 py-0.5 rounded border border-marino-600/40">
                        {selectedSynset.offset}
                      </span>
                    </div>
                  </div>
                  <p className="text-xs text-niebla/75 leading-snug">
                    {selectedSynset.glosa_es || selectedSynset.glosa_en || "Sin definición disponible."}
                  </p>
                </div>
              ) : (
                <div className="p-3 rounded-lg border border-marino-600/30 bg-marino-800/40 text-xs text-niebla/50">
                  Sin synset asignado aún. Usa el buscador MCR.
                </div>
              )}

              {/* TODOS los candidatos Top-5 visibles sin scroll */}
              {candidatosTop.length > 0 && (
                <div className="space-y-1.5">
                  <p className="text-[10px] uppercase tracking-widest text-niebla/45">
                    Top-{candidatosTop.length} Candidatos sugeridos (clic para elegir)
                  </p>
                  <div className="space-y-1.5">
                    {candidatosTop.map((cand, idx) => {
                      const isSelected = selectedSynset?.offset === cand.offset;
                      return (
                        <button
                          key={cand.offset}
                          type="button"
                          onClick={() => setSelectedSynset(cand)}
                          className={`w-full text-left px-3 py-2 rounded-md border text-xs transition-colors flex items-start justify-between gap-3 ${
                            isSelected
                              ? "bg-acento/15 border-acento text-niebla"
                              : "bg-marino-800/40 border-marino-600/30 text-niebla/75 hover:bg-marino-700/40 hover:border-marino-500"
                          }`}
                        >
                          <div className="min-w-0 flex-1">
                            <div className="flex items-center gap-2">
                              <span className="text-[10px] font-mono text-niebla/45">#{idx + 1}</span>
                              <span className="font-semibold text-niebla truncate">{cand.sinonimos}</span>
                              <span className="text-[10px] font-mono text-niebla/40 flex-shrink-0">
                                {cand.offset}
                              </span>
                            </div>
                            <p className="text-[11px] text-niebla/60 mt-0.5 line-clamp-1">
                              {cand.glosa_es || cand.glosa_en || "Sin glosa"}
                            </p>
                          </div>
                          <span className="font-mono text-xs text-acento font-medium flex-shrink-0">
                            {(cand.score_coseno * 100).toFixed(1)}%
                          </span>
                        </button>
                      );
                    })}
                  </div>
                </div>
              )}
            </div>
          ) : (
            <NetworkViewer uceData={liveUceForGraph} />
          )}
        </div>
      </div>

      {/* Historial de Auditoría (solo si existe) */}
      {historial_auditoria?.length > 0 && (
        <div className="bg-marino-900/40 border border-marino-600/30 rounded-lg px-5 py-4 space-y-2">
          <div className="flex items-center gap-2">
            <History className="w-4 h-4 text-acento/80" />
            <h2 className="font-display text-sm text-niebla">
              Historial de decisiones ({historial_auditoria.length})
            </h2>
          </div>
          <div className="divide-y divide-marino-600/20">
            {historial_auditoria.map((h) => (
              <div key={h.id} className="py-2 text-xs flex flex-wrap items-center justify-between gap-2">
                <div className="flex flex-wrap items-center gap-2">
                  <span className="uppercase font-semibold text-acento">{h.decision}</span>
                  <span className="text-niebla/70">· {h.lexicografo_id || "Curador"}</span>
                  {h.tiempo_curaduria_seg != null && (
                    <span className="text-niebla/55 font-mono">· {h.tiempo_curaduria_seg}s</span>
                  )}
                  {h.tipo_relacion && (
                    <span className="text-niebla/60 font-mono">· {h.tipo_relacion}</span>
                  )}
                  {h.offset_final && (
                    <span className="text-niebla/50 font-mono">· {h.offset_final}</span>
                  )}
                  {h.notas && <span className="text-niebla/70">— {h.notas}</span>}
                </div>
                <span className="text-niebla/40">
                  {h.creado_en ? new Date(h.creado_en).toLocaleString("es-PE") : "—"}
                </span>
              </div>
            ))}
          </div>
        </div>
      )}
    </div>
  );
}