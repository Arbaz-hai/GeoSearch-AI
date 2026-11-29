# GeoSearch AI

**A local-first workspace for exploring, searching, importing, and analyzing Earth-observation imagery.**

GeoSearch brings an imagery catalog, visual and metadata retrieval, map context, image comparison, and review tools into one application. A React and TypeScript frontend is served by a FastAPI backend. Scene metadata and review history are stored in SQLite; local vector indexes support the available visual-search workflows.

![Python](https://img.shields.io/badge/Python-3776AB?style=flat-square&logo=python&logoColor=white)
![React](https://img.shields.io/badge/React-20232A?style=flat-square&logo=react&logoColor=61DAFB)
![TypeScript](https://img.shields.io/badge/TypeScript-3178C6?style=flat-square&logo=typescript&logoColor=white)
![FastAPI](https://img.shields.io/badge/FastAPI-009688?style=flat-square&logo=fastapi&logoColor=white)
![SQLite](https://img.shields.io/badge/SQLite-003B57?style=flat-square&logo=sqlite&logoColor=white)

> **Scope note:** GeoSearch is an evolving research and desktop application, not a validated operational remote-sensing service. Results are exploratory and should be checked against source imagery and appropriate domain expertise. Capabilities that require optional models or external services are identified below.

## At a glance

- **Local workspace:** Run the web app on your computer, keep the catalog and indexes on local disk, and choose whether to enable optional online services.
- **Image catalog:** Import individual images, ZIP archives, or a server-local folder; inspect records, filters, previews, source files, and import progress.
- **Search and discovery:** Browse metadata, search descriptions and labels, find visually similar scenes, and explore image collections. Model-backed image chat requires optional local model setup.
- **Analysis:** Compare compatible dated scenes, inspect paired-image differences, and estimate visible class or area coverage with optional staged models.
- **Maps and integrations:** Open satellite or street-map context; optionally connect Google Drive, speech services, and an MCP client.
- **Traceability:** Preserve scene metadata, source details, import status, and analyst review history. Export supported results as JSON or CSV.

## Project illustrations

The following images are retained from an earlier project overview. They are **illustrative design and architecture concepts**, not screenshots of the current application; some components shown (including named foundation models and end-to-end operational workflows) are not implemented or validated as depicted. The implementation and limitations documented in this README take precedence.

### Product concept

![GeoSearch product concept: imagery search, map context, and temporal comparison](data/imagery/Webiste%20page%201.png)

### Earlier architecture concept

![Earlier GeoSearch AI architecture concept](data/imagery/ai%20pipeline%20latest%20and%20final.jpg)

## Current capabilities

### Imagery library and ingestion

- Browse a paginated scene catalog with category and dataset facets, text filtering, sorting, and scene details.
- Import images, ZIP archives, or folders accessible to the server. Review job progress and failures, retry interrupted work, and avoid duplicate records.
- Keep original source files available for download. GeoTIFF imports preserve their coordinate reference and extent; plain images are not assigned invented locations or dates.
- Attach verified metadata to PNG or JPEG files using a companion `image.geo.json` file or a ZIP containing both files.

### Search and assistant

- Search the catalog using stored names, descriptions, labels, and metadata.
- Find similar imagery and related scenes using the available indexed image representations.
- Optional image chat uses staged local CLIP and Ollama models for visual retrieval, query interpretation, and image questions. Answers and model interpretations can be wrong; inspect the referenced image and matching region.
- Visual collection discovery and clustering are exploratory. A ranking score is not a calibrated probability or a measure of scientific confidence.

### Maps and place context

- Use the satellite map to find places or coordinates and inspect available public map imagery.
- Use the street map to explore mapped roads and places; supported zoom levels can also show mapped building, vegetation, and water coverage.
- Map tiles, place lookup, and street-map services use external providers and require internet access. Coverage, update timing, cloud conditions, and provider availability vary. A map layer is context, not a substitute for source-scene metadata.

### Image comparison and area measurements

- Compare two images with matching views using a configurable RGB difference threshold and visible-green estimate.
- For compatible, dated library scenes, temporal analysis checks coverage, sensor, coordinate system, transform, shape, and date order before comparing. Unlocated or undated imagery is not treated as a valid temporal pair.
- Optional area-coverage models classify visible pixels for overhead imagery or ground photographs. Results are pixel-area estimates, not surveyed measurements; model coverage and confidence vary by class and image.
- Review decisions and provenance are retained for supported analyses. Exports provide records for further inspection rather than certified findings.

### Voice, Google Drive, and MCP (optional)

- Voice interaction can use local speech models and the staged Hindi voice. A configured Sarvam API can provide online transcription, translation, and speech synthesis. Recordings are limited to 29 seconds.
- Google sign-in, Drive import, and export require a Google Cloud project and user configuration. These integrations are not enabled by default.
- An MCP adapter exposes selected local workspace tools to a configured MCP client. The app/API must be running for those tools to connect.

See [Image workspace and integrations](docs/IMAGE_WORKSPACE.md) for model setup, providers, imports, voice, Google configuration, area measurement details, and MCP instructions.

## Architecture

```mermaid
flowchart LR
    SRC[Imagery and verified metadata] --> ING[Import, validation, deduplication]
    ING --> CAT[(SQLite catalog and review history)]
    ING --> IMG[Managed previews and source references]
    ING --> VEC[(Local vector index)]
    USER[Search, map, or image query] --> API[FastAPI]
    CAT --> API
    VEC --> API
    IMG --> API
    API --> UI[React and TypeScript workspace]
    CAT --> TEMP[Compatible dated-scene analysis]
    TEMP --> REVIEW[Review and supported exports]
```

The React application is served by FastAPI in production. Vite is used to develop and rebuild the frontend. SQLite stores catalog metadata and audit/review information; the local vector store supports indexed retrieval. Optional inference models run locally when staged. Runtime model downloads are disabled by the server entry point.

| Layer | Technologies |
| --- | --- |
| Web interface | React, TypeScript, Vite |
| API and application | Python, FastAPI, Uvicorn |
| Geospatial processing | Rasterio, pyproj, Shapely |
| Catalog and retrieval | SQLite, local Qdrant, optional ONNX Runtime and Ollama |

For a concise design overview and known scaling constraints, see [Architecture note](docs/ARCHITECTURE_NOTE.md). For dataset selection, retrieval methodology, and evaluation caveats, see [Methodology](docs/METHODOLOGY.md).

## Quick start on Windows

### Requirements

- Windows 10 or later
- Python 3.11 or newer
- Node.js 20 or newer with npm
- Internet access for package installation and optional dataset/model downloads

From the repository root, create the Python environment, install the baseline dependencies, and install frontend dependencies:

```powershell
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install --upgrade pip
.\.venv\Scripts\python.exe -m pip install -r requirements-core.txt
npm --prefix frontend ci
```

To load a reproducible local browsing dataset, download and import a balanced EuroSAT RGB sample:

```powershell
.\.venv\Scripts\python.exe scripts/stage_eurosat.py --per-class 100
```

This stages 100 images per each of ten published classes (1,000 images total) from the official 27,000-image EuroSAT RGB archive. The archive checksum is verified. EuroSAT RGB samples do not supply usable per-image acquisition dates or geographic transforms, so they are not located on a map or used as temporal pairs.

Start the application:

```powershell
.\start.cmd
```

Open **http://127.0.0.1:7860**. The API documentation is at **http://127.0.0.1:7860/api/docs**, and the health endpoint is **http://127.0.0.1:7860/api/health**. Keep the terminal open while using the app; press Ctrl+C to stop the server. `start.cmd` builds the frontend before starting FastAPI.

If dependencies and frontend assets are already installed or built, the backend can be started directly:

```powershell
.\.venv\Scripts\python.exe run_server.py
```

For frontend development, use a second terminal:

```powershell
npm --prefix frontend run dev
```

Vite runs the development frontend and proxies `/api` requests to the backend on port 7860. Set `HOST` or `PORT` in the server environment to change the backend bind address or port. The default bind address is `127.0.0.1`.

## Optional model setup

The baseline app and catalog do not require neural model weights. Model-backed assistant, voice, and area-analysis features need their respective optional dependencies and staged files. Follow the relevant instructions in [Image workspace and integrations](docs/IMAGE_WORKSPACE.md).

For local image chat, install [Ollama](https://ollama.com/) and stage the pinned CLIP/voice assets:

```powershell
.\.venv\Scripts\python.exe scripts/stage_assistant.py
ollama pull qwen3:0.6b
ollama pull qwen3-vl:2b-instruct
.\.venv\Scripts\python.exe scripts/index_regions.py
```

For local area-coverage models and the documented paired sample, run:

```powershell
.\.venv\Scripts\python.exe scripts/stage_area.py
```

To queue the staged LEVIR-CD+ sample for import, start GeoSearch first, then run:

```powershell
.\.venv\Scripts\python.exe scripts/stage_area.py --index
```

Model setup can require substantial download space and time. Review upstream model and dataset terms before use. The application does not claim that optional model outputs are independently validated for arbitrary imagery.

## Public read-only demo deployment

The repository includes a Vercel frontend configuration and a Dockerfile for a **read-only public demo**. Vercel serves the static frontend; Railway runs FastAPI with a persistent data volume. The backend image enables the public read-only API guard, disables API documentation, and seeds a checksum-verified sample of 20 EuroSAT RGB images per class on first startup.

1. Import this GitHub repository into Vercel with the repository root as the project root.
2. Set these Vercel project environment variables for Production (and Preview only if desired):
   - `VITE_PUBLIC_DEMO=true`
   - `VITE_API_BASE_URL=https://<your-railway-service-domain>` (no trailing slash)
3. Create a Railway project from this GitHub repository and select the root `Dockerfile` as the service builder.
4. Before the Railway service starts for the first time, attach a persistent volume mounted at `/app/data`. This stores the SQLite catalog, Qdrant index, imported samples, and previews across restarts.
5. In Railway, set `GEOSEARCH_ALLOWED_ORIGINS` to the exact Vercel production origin, for example `https://<your-project>.vercel.app`. Add any Vercel preview origins explicitly if you intend to use them; do not use `*`.
6. Configure the Railway health check path as `/api/health` and allow up to 300 seconds for the initial seed. The first start downloads the public EuroSAT archive, verifies its checksum, and indexes the balanced sample.
7. Set `VITE_API_BASE_URL` in Vercel to the Railway public domain and redeploy the frontend. Vercel API requests need this URL before the frontend build.

If the deployed UI reports a non-JSON API response, check that `VITE_API_BASE_URL` is set to the Railway backend origin (not the Vercel frontend URL) in the Vercel project, then redeploy. Without it, API requests can receive the frontend HTML fallback instead of API JSON.

In this deployment mode, visitors can browse the public sample, inspect scene details, download the sample originals, search supplied text labels, explore the satellite map, and view visual collections. Account registration, imports, image uploads, review writes, chat, and model-backed map questions are disabled; only the read-only API routes needed by the demo are allowed. The demo has no private user imagery. This mode is not a general-purpose public upload service or a multi-tenant deployment. Deployments created before setting the volume or Vercel environment variables will not have durable data or a working API connection.

### Single-owner private workspace

To enable imports, uploads, reviews, chat, and other workspace actions for one owner, keep the Railway service's `GEOSEARCH_PUBLIC_READ_ONLY=true` setting and configure `GEOSEARCH_PRIVATE_OWNER_EMAIL` to the owner's verified Google account email. Set Vercel Production variables `VITE_PRIVATE_WORKSPACE=true` and `VITE_PUBLIC_DEMO=false`. The private-workspace mode requires Google sign-in for every API route except the sign-in and public OAuth configuration endpoints; Google sign-in rejects accounts that do not match the configured owner email. The entire catalog and API become private, including the sample data. Do not deploy this mode without a persistent Railway volume and the owner's `GOOGLE_CLIENT_ID` configured. Local username/password registration is unavailable in this mode.

## Import metadata

For PNG or JPEG imagery, include a `*.geo.json` file next to the image or package it with the image in a ZIP. Example:

```json
{
  "crs": "EPSG:4326",
  "bounds": [10.0, 45.0, 10.0064, 45.0064],
  "transform": [0.0001, 0, 10.0, 0, -0.0001, 45.0064],
  "metadata": {
    "acquisition_date": "2024-01-15",
    "description": "User-supplied description",
    "sensor": "Sentinel-2 RGB",
    "dataset": "My survey"
  }
}
```

Only provide coordinates, transforms, dates, sensor information, and labels that are supported by the source data. An image without valid geospatial metadata remains unlocated. For temporal comparison, source scenes must share compatible coverage and grid geometry; reproject and resample misaligned products to a common grid before import.

Use **Local path** in the import interface for a folder or ZIP already accessible to the computer running GeoSearch. Keep that source path available during ingestion. Browser uploads can be large and require temporary disk space; the UI enforces a 32 GiB upload limit.

## Configuration and integrations

Copy `.env.example` to `.env` only when you need optional configuration. Keep `.env`, API keys, OAuth client secrets, and access tokens private; do not commit them.

| Variable | Purpose |
| --- | --- |
| `HOST`, `PORT` | Backend bind address and port; defaults to `127.0.0.1:7860`. |
| `GOOGLE_CLIENT_ID` | Google OAuth web client ID for optional sign-in. |
| `GEOSEARCH_PRIVATE_OWNER_EMAIL` | Optional verified Google email that enables single-owner private workspace mode and API authorization. |
| `GOOGLE_PROJECT_NUMBER` | Google Cloud project number used by Picker. |
| `GOOGLE_PICKER_API_KEY` | Browser API key for the Google Picker integration; restrict it to the required APIs and local origins. |
| `SARVAM_API_KEY` | Optional Sarvam speech service credential. |
| `GEOSEARCH_QWEN_MODEL` | Ollama model used for assistant query interpretation. |
| `GEOSEARCH_VISION_MODEL` | Ollama vision model used for image questions. |
| `GEOSEARCH_QDRANT_URL` | Optional remote Qdrant URL; otherwise the local embedded store is used. A new vector server requires a backfill. |
| `GEOSEARCH_PORT` | Optional port used by the MCP adapter when connecting to the local API; defaults to `7860`. |
| `GEOSEARCH_TOKEN_SECRET` | Optional explicit signing secret for a managed installation; protect it like a credential. |
| `GEOSEARCH_ALLOWED_ORIGINS` | Comma-separated exact browser origins permitted to call the API, such as a Vercel production URL. |

Google Drive and Picker setup also requires enabling the corresponding Google APIs, configuring OAuth consent and allowed origins, and granting access to the files being imported or exported. Follow the step-by-step provider notes in [Image workspace and integrations](docs/IMAGE_WORKSPACE.md).

## Data, privacy, and operational safety

- The default application is intended for local use and binds to loopback (`127.0.0.1`). Do not expose it directly to the public internet.
- Local accounts identify review authors; they are **not** a multi-tenant authorization boundary. Import and local-path endpoints are not designed as public services.
- Model weights, downloaded imagery, local indexes, account data, and generated output belong under ignored runtime data directories and are not intended for version control.
- Runtime model downloads are disabled. Optional integrations such as map/place lookup, Google Drive, or Sarvam may send requests to their providers when used.
- Keep credentials out of source control. Restrict any Google API key to the required API and origins. Use an explicit secret and suitable access controls before deploying beyond a trusted local machine.
- Stop the API before command-line staging or other operations that write to its local vector store. Use one writer for the embedded baseline.

## Reproducibility and validation

Run the test suite and build the frontend from the repository root:

```powershell
.\.venv\Scripts\python.exe -m pytest -q
npm --prefix frontend run build
```

To regenerate the documented evaluation report:

```powershell
.\.venv\Scripts\python.exe scripts/evaluate_library.py
```

The report is written to [docs/library-evaluation.json](docs/library-evaluation.json). Its checks are intentionally limited: searching known class labels is not zero-shot semantic evaluation, and a small same-library image-retrieval check is not a held-out benchmark. No general real-world temporal-change accuracy is claimed.

EuroSAT staging can be repeated safely for already imported records:

```powershell
# Download and checksum-verify the archive without importing it
.\.venv\Scripts\python.exe scripts/stage_eurosat.py --download-only

# Import the full archive instead of a balanced subset (more disk and time)
.\.venv\Scripts\python.exe scripts/stage_eurosat.py --per-class 0
```

The app also contains tests for ingestion and recovery, metadata and search workflows, map helpers, paired-image analysis, review persistence, and exports. Model-dependent checks may require staging their documented model files.

## Known limitations

- The default text search is based on stored metadata; visual search and assistant workflows depend on staged models and compatible indexes.
- Search ranking scores are not calibrated confidence values. Small local evaluation checks do not establish performance on unseen regions, sensors, seasons, or datasets.
- RGB image differences are sensitive to lighting, alignment, season, compression, and framing. They do not prove construction or environmental change.
- Class-coverage outputs are visible-pixel estimates. Perspective, resolution, segmentation quality, occlusion, and incomplete map data affect them.
- Public map and geocoding coverage is not guaranteed. Satellite imagery may be delayed, cloudy, dark, or unavailable for a location and date.
- The embedded vector store and local in-memory search paths are designed for a single local workspace, not high-concurrency or multi-tenant production deployment.

## Repository layout

```text
app/          FastAPI routes, ingestion, search, analysis, maps, and integrations
config/       Application configuration
data/         Local datasets, indexes, imagery, models, and runtime state
docs/         Architecture, methodology, evaluation, and feature setup
frontend/     React, TypeScript, and Vite application
scripts/      Dataset/model staging, indexing, and evaluation utilities
tests/        Backend workflow and analysis tests
```

## Data and third-party references

- [EuroSAT RGB dataset](https://zenodo.org/records/7711810) and [EuroSAT project](https://github.com/phelber/EuroSAT)
- [LEVIR-CD+ dataset project](https://github.com/S2Looking/Dataset)
- [NASA GIBS](https://nasa-gibs.github.io/gibs-api-docs/access-basics/), [Photon](https://github.com/komoot/photon), and [OpenFreeMap](https://openfreemap.org/)
- [Ollama](https://ollama.com/), [Qwen3](https://github.com/QwenLM/Qwen3), and [Qwen3-VL](https://ollama.com/library/qwen3-vl)

Respect the license and attribution terms of each dataset, model, map provider, and service. See the linked project documentation and source records for details.
