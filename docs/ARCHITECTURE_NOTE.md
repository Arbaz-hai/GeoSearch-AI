# Architecture note

The runnable application is a React/TypeScript frontend served by FastAPI, with SQLite metadata and a local persistent vector store. Vite is only needed for development or rebuilding assets. `requirements-core.txt` defines the verified baseline dependencies.

```mermaid
flowchart LR
  A[Verified imagery and metadata] --> B[Import and deduplicate]
  B --> C[SQLite catalog and provenance]
  B --> D[Image features and vector store]
  B --> E[Local preview files]
  Q[Query or reference image] --> R[Metadata or visual retrieval]
  C --> R
  D --> R
  R --> UI[React imagery workspace]
  C --> P[Compatible dated scene pairs]
  P --> CH[Image-difference baseline]
  CH --> V[Human review and audit]
  V --> EX[JSON and CSV exports]
```

The default text path is lexical metadata retrieval. The default image path uses a deterministic statistical representation. Model loading is local and optional; checkpoint files are not a claim of active inference. RemoteCLIP, Prithvi, SkySense and ChangeFormer performance has not been validated in this environment.

Previews are served only from the managed tile directory. Database, authentication-key and index files are not exposed through the former broad `/data` static mount. Original downloads resolve by indexed scene ID. The server binds to localhost; authentication is local author identification, not multi-user access isolation.

Ingestion retains independent source scenes. Temporal analysis requires matching geographic coverage, CRS, transform, shape, sensor and ordered dates. Undated/unlocated data is excluded. Review decisions survive repeated runs. Vector writes are batched during staging and retry transient Windows file locks. Interrupted scenes can be re-imported to repair missing vector records.

The baseline still uses an in-memory vector mirror with exact scanning. Stop the API before CLI ingestion, and use one writer. For large deployments, replace this with transactional vector persistence, asynchronous jobs and appropriate access control. See [methodology](METHODOLOGY.md) and [README](../README.md).
