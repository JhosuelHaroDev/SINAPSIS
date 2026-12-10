# SINAPSIS — Sistema de Ingesta, Normalización y Análisis de Peruanismos para Synsets en Integración Semántica

**Tesis:** *Modelo de Creación del Conocimiento para Mejorar la Riqueza Semántica del Español Peruano en WordNet*  
**Institución:** Universidad Nacional del Callao (UNAC) — Facultad de Ingeniería Industrial y de Sistemas (FIIS) — Escuela Profesional de Ingeniería de Sistemas (EPIS)  
**Línea de Investigación:** Ingeniería y Tecnología — Sistemas de Información  
**Autores (Grupo 08):** Haro Sebastian, Jhosuel David · Gomez Carrera, Jorge Alonso · Yañez Gomez, Cesar Moises  
**Aplicación en Producción:** [https://sinapsis-five.vercel.app](https://sinapsis-five.vercel.app)

---

## Descripción General

**SINAPSIS** es una plataforma web y pipeline de Procesamiento del Lenguaje Natural (PLN) y Aprendizaje Automático que operacionaliza la espiral de creación del conocimiento **SECI** (Socialización, Externalización, Combinación e Internalización) bajo el estándar **CRISP-ML(Q)** y el patrón de gobernanza **Human-in-the-Loop (HITL)**.

Su propósito es cerrar la brecha dialectal del español peruano en el **Multilingual Central Repository (MCR 3.0 — WordNet español)** a partir del corpus normativo del **Diccionario de peruanismos (DiPerú)** de la Academia Peruana de la Lengua, evaluando rigurosamente cada entrada a nivel de **acepción (Unidad de Conocimiento Explícito, UCE)** para evitar falsos positivos por homografía.

---

## Resultados Experimentales Consolidados ($N = 10{,}069$ Acepciones)

Sobre el universo censal de 9,745 entradas del DiPerú se depuraron **7,954 unigramas válidos** (100% extraídos sin fallos), destilando **10,069 UCEs** contrastadas contra el MCR 3.0 (118,972 synsets conectados; 685,848 relaciones únicas; densidad de referencia: `11.53` relaciones/synset).

| Dimensión / Componente | Indicador | Pre-Test ($O_1$) | Post-Test ($O_2$) | Variación / Desempeño | Prueba Inferencial ($\alpha = 0.05$) |
| :--- | :--- | :---: | :---: | :---: | :--- |
| **Extensión Semántica (HE1)** | Cobertura Semántica de Peruanismos (**CSP**) | 4.71% (474) | **93.22%** (9,386) | **+88.51 pp** (+8,912 acep.) | Prueba Z = 125.63 ($p < .001$) |
| **Densidad Relacional (HE2)** | Promedio de Relaciones Semánticas (**PRS Censal**) | 0.81 ($\Sigma$ 8,184) | **16.25** ($\Sigma$ 163,575) | **+15.44** (+155,391 rel.) | Wilcoxon pareado ($W = 39{,}716{,}328$, $p < .001$) |
| **Densidad en Nodos Presentes** | PRS sobre acepciones cubiertas ($\Sigma / M$) | 17.27 | **17.43** | +0.16 (Ref. MCR: 11.53) | Supera estándar MCR 3.0 |
| **Eficiencia Operativa (VI)** | Tiempo Promedio de Estructuración (**TMEP**) | 40.00 min/lema | **1.27 min/lema** | **31.5× más rápido** (-96.8%) | Wilcoxon 1 muestra ($W = 0.00$, $p < .001$) |
| **Clasificador ML POS ($\Psi$)** | Regresión Logística Multinomial L2 (`3,072` dim.) | — | **97.17% Acc.** | F1-Macro: `0.9332` · CV ($k=5$): `0.9176` | Entrenado sobre `9,193` UCEs (Test 20%: `1,839`) |

* **Consolidación HITL:** 9,142 acepciones aceptadas (`5,462` nuevos synsets vía `has_hyperonym`, `3,450` variantes vía `near_synonym`, `230` confirmadas como `variante_existente`), `657` observadas y `270` pendientes (`244` preexistentes + `26` sin candidato MCR).

---

## Arquitectura del Sistema

La plataforma sigue una arquitectura desacoplada de tres capas:

1. **Capa de Presentación y Curaduría HITL (Vercel):** Next.js 14, React 18, Tailwind CSS y ReactFlow (`NetworkViewer` para visualización interactiva de subgrafos semánticos).
2. **Capa de Lógica de Negocio, PLN y Machine Learning (Railway / Docker):** Python 3.11, FastAPI, Uvicorn, Playwright/Chromium + BeautifulSoup (extracción resiliente), OpenAI Embeddings (`text-embedding-3-large`, 3,072 dimensiones), `scikit-learn` (clasificador POS serializado) y `scipy.stats` (pruebas estadísticas).
3. **Capa de Persistencia Híbrida:**
   * **PostgreSQL 15 + `pgvector`:** máquina de estados SECI, Registros Léxicos Crudos (`JSONB`), UCEs con índice vectorial HNSW, auditoría HITL y cronometraje TMEP.
   * **MySQL 8.0 (Docker):** repositorio ontológico aislado del MCR 3.0 (release 2016) con WordNet español e Inter-Lingual-Index (ILI).

---

## Cadena de Roles Operativos (Patrón HITL)

| Rol | Etapa SECI | Rutas Principales | Función |
| :--- | :--- | :--- | :--- |
| **Ingeniero de Datos (ID)** | Socialización | `/dashboard/ingeniero`, `/dashboard/pipeline` | Ingesta automatizada desde DiPerú, inspección HTML/JSONB y limpieza de RLCs. |
| **Analista Semántico (AS)** | Externalización y Combinación | `/dashboard/analista`, `/dashboard/peruanismos` | Ejecución del pipeline de 7 pasos (remisiones, ML POS, embeddings, criba coseno, enganche HNSW) y auditoría de grafos. |
| **Lexicógrafo (LX)** | Internalización (HITL) | `/dashboard/lexicografo`, `/dashboard/buscar` | Revisión de Pre-Synsets, selección de synset/relación con cronómetro TMEP y dictamen (`Aceptar`, `Observar`, `Rechazar`). |
| **Administrador (AD)** | Supervisión y Evaluación | `/dashboard`, `/dashboard/auditoria` | Monitoreo de métricas Pre-Test vs. Post-Test (CSP, PRS, TMEP), incidencias ML y exportación de Fichas oficiales (CSV/PDF/MD). |

---

## Estructura del Repositorio

```text
SINAPSIS/
├── docker-compose.yml                  # Contenedores PostgreSQL 15 (pgvector) y MySQL 8.0 (MCR 3.0)
├── backend/
│   ├── Dockerfile                      # Imagen de producción (FastAPI + Playwright)
│   ├── requirements.txt                # Dependencias Python 3.11
│   ├── app/
│   │   ├── main.py                     # Punto de entrada FastAPI y configuración CORS
│   │   ├── core/                       # Conexión SQLAlchemy y configuración de entorno
│   │   ├── models/                     # Modelos ORM (RLC, UCE, ReferenciaMCR, AuditoriaValidacion, etc.)
│   │   ├── api/                        # Routers REST (ingeniero, analista, lexicografo, pipeline, peruanismos)
│   │   ├── nlp/                        # indexer.py, scraper.py, poblar_uce.py, vectorizar_uce.py, entrenar_clasificador_pos.py
│   │   ├── ml/                         # Modelo productivo serializado (clasificador_pos_sinapsis.joblib)
│   │   ├── services/                   # Motor de combinación ontológica (combinacion.py) y métricas (metricas.py)
│   │   ├── evaluation/                 # Análisis inferencial scipy.stats (analisis_estadistico.py)
│   │   └── maintenance/                # Utilidades de mantenimiento y reinicio operativo
│   └── scripts/                        # setup_pg_indices.py, procesar_corpus_local.py, sync_local_to_railway.py,
│                                       # generar_fichas_pdf.py, generar_excel_portafolio.py, generar_graficos_tesis.py
└── frontend/
    ├── package.json                    # Dependencias Next.js 14 / React 18 / ReactFlow
    └── src/
        ├── app/                        # Vistas por rol (ingeniero, analista, lexicografo, auditoria, buscar)
        ├── components/                 # NetworkViewer, PostTestPanel, badges y componentes UI
        ├── context/                    # Gestión de roles (RoleContext.js)
        └── services/                   # Cliente HTTP hacia FastAPI (api.js)
```

---

## Instalación y Ejecución Local

### 1. Requisitos previos
* Python `3.11+`
* Node.js `18+`
* Docker y Docker Compose

### 2. Levantar bases de datos locales
Desde la raíz del proyecto:
```bash
docker-compose up -d
```

### 3. Configurar y ejecutar el Backend (FastAPI)
Crea un archivo `backend/.env` con las variables necesarias:
```env
DATABASE_URL=postgresql://usuario:clave@localhost:5432/sinapsis_db
OPENAI_API_KEY=sk-...
```

Instala dependencias y arranca el servidor desde `backend/`:
```bash
python -m venv venv
# En Windows PowerShell:
.\venv\Scripts\Activate.ps1
pip install -r backend/requirements.txt
playwright install chromium

cd backend
python -m scripts.setup_pg_indices
uvicorn app.main:app --reload --port 8000
```

### 4. Configurar y ejecutar el Frontend (Next.js 14)
Crea `frontend/.env.local`:
```env
NEXT_PUBLIC_API_URL=http://localhost:8000
```

Instala dependencias y ejecuta el entorno de desarrollo:
```bash
cd frontend
npm install
npm run dev
```
Accede a la plataforma en `http://localhost:3000`.

---

## Scripts de Evaluación y Generación de Evidencias

Desde `backend/` (con el entorno virtual activado):

```bash
# Reentrenar el clasificador supervisado POS (Regresión Logística L2) desde PostgreSQL
python -m app.nlp.entrenar_clasificador_pos --fuente bd

# Ejecutar pruebas inferenciales (Prueba Z, Shapiro-Wilk, Wilcoxon)
python -m app.evaluation.analisis_estadistico

# Generar las 5 Fichas Oficiales UNAC en PDF (Pre-Test y Post-Test simétricos)
python -m scripts.generar_fichas_pdf --desde-bd

# Generar la Matriz Maestra de Indicadores en Excel para el Portafolio Digital
python -m scripts.generar_excel_portafolio

# Generar los gráficos estadísticos en 300 DPI (Capítulos 1 y 5)
python -m scripts.generar_graficos_tesis
```

---

## Licencia y Uso Académico

Proyecto desarrollado con fines estrictamente académicos y de investigación en la Universidad Nacional del Callao (UNAC — EPIS). Los datos lexicográficos base pertenecen al *Diccionario de peruanismos* (DiPerú) de la Academia Peruana de la Lengua y al *Multilingual Central Repository* (MCR 3.0).