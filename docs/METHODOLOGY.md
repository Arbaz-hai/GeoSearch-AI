# Dataset selection and recommended methodology

Updated 25 November 2026 (Asia/Kolkata).

## Recommendation

Use a small, reproducible local retrieval baseline first, then introduce one evaluated remote-sensing text/image encoder. Keep temporal change detection as a separate, spatially constrained task with paired data. Adding several foundation models before validating their inputs and output dimensions increases complexity without establishing better results.

The implemented application follows this separation: a catalog, metadata retrieval, visual similarity, compatible temporal-pair analysis, and an auditable human review step. Model availability is reported from the running backend, rather than implied by branding or checkpoint filenames.

## Dataset choice

| Dataset | Appropriate use | Decision |
| --- | --- | --- |
| EuroSAT RGB | Labeled Sentinel-2 land-cover browsing and class-based retrieval checks | Downloaded the official 94.7 MB archive; imported a balanced 1,000-image sample across ten classes. Full 27,000-image archive retained. |
| EuroSAT multispectral | Methods requiring the original spectral bands | Consider when implementing band-aware encoders and spectral indices. The official multispectral archive is substantially larger. RGB cannot substitute for missing NIR/SWIR bands. |
| OSCD | Temporal change detection on paired Sentinel-2 observations | Recommended next benchmark for this task, rather than pairing independent EuroSAT samples. Not downloaded or evaluated in this change. |

Sources: [EuroSAT official release](https://zenodo.org/records/7711810), [EuroSAT project](https://github.com/phelber/EuroSAT), [OSCD author page](https://rcdaudt.github.io/oscd/).

EuroSAT is a practical initial choice for this local product, not a universal best dataset. Production data should match the intended area, sensor, resolution, season and query vocabulary. The RGB distribution used here does not provide usable per-image dates or transforms, so the importer explicitly leaves them absent. Published labels remain distinguishable from model predictions.

## Reproducible ingestion

1. Download from the publisher and verify the release checksum before extraction.
2. Select a fixed-seed, class-balanced sample; record selected filenames, labels, source URL, checksum and import outcomes.
3. Preserve genuine geographic metadata and acquisition dates. Convert geographic query bounds to WGS84; retain source transforms for alignment checks.
4. Store one scene-level search unit for these small samples. Preserve an independent image representation; do not register it against whichever unrelated scene happened to arrive previously.
5. Persist metadata, previews, vector IDs and processing provenance. Retry incomplete records without duplicating completed scenes.
6. Batch vector persistence. Keep a single writer for the local baseline; introduce a transactional vector service and background ingestion jobs before a larger deployment.

## Retrieval

The installed text baseline searches source descriptions and dataset labels. Unrelated text/image hash spaces are never compared as if they were learned aligned embeddings. Lexical matches and vector matches can be combined only when a compatible neural encoder is actually running.

Image queries and indexed images use the same preprocessing convention. The installed statistical representation supplies a lightweight appearance baseline. Similar-scene search uses canonical scene IDs and excludes the reference image. Results show a ranking score, not a calibrated confidence percentage.

For the next model-backed stage, evaluate RemoteCLIP with a matching architecture, checkpoint and tokenizer. Start with a manageable ViT-B/32 configuration and preserve its native feature dimensions. Pin the checkpoint revision and record preprocessing versions. Rebuild the whole affected index after any encoder change; do not interpolate incompatible embeddings or mix model versions. RemoteCLIP's official implementation and paper support its relevance to remote-sensing retrieval, but do not establish accuracy on this project's own tasks: [official RemoteCLIP repository](https://github.com/ChenDelong1999/RemoteCLIP), [paper](https://arxiv.org/abs/2306.11029).

Use metadata filtering before vector ranking. Evaluate hybrid retrieval against both lexical-only and image-encoder-only baselines. Tune blending or reciprocal-rank fusion on validation queries, not on the final test set. At larger scale, retain SQLite/PostgreSQL metadata and a single maintained vector backend; avoid three redundant indexes without a measured use case.

## Temporal change analysis

Only compare observations with compatible sensors, geographic coverage, transform, array shape and ordered dates. Unlocated or undated images are excluded. The current implementation deliberately uses exact compatible grids, rather than approximating overlap by cropping unrelated arrays.

The installed detector is an image-difference baseline. Co-registration, quality masking and radiometric handling are available, but this does not constitute a validated ChangeFormer model. RGB inputs do not provide real NDVI/NDBI evidence. Candidate labels and scores require review; brightness changes alone do not prove construction or land-cover conversion.

For a production detector, use OSCD or a representative paired collection with human change masks. Validate registration before inference, use actual band definitions and cloud masks, and measure precision/recall, F1 and IoU at an appropriate spatial unit. Split by geographic area and time to prevent nearby scenes leaking between train and test. Include unchanged pairs, seasonal changes, cloud/shadow conditions and sensor artifacts in the evaluation. Tune thresholds on validation data. Preserve accepted/rejected decisions across repeated analysis and keep export provenance.

## Validation and product behavior

The regression suite covers ingestion, deduplication, recovery after interrupted vector writes, text/image searches, filters, real projected GeoTIFF metadata, preview boundaries, local accounts, compatible temporal comparison, review persistence, exports and full-dimensional clustering.

The dataset report checks completeness and class retrieval. Text label lookup is an integration sanity check: because labels are searchable, it is not evidence of semantic understanding. The small image retrieval check excludes self-matches but remains an in-library estimate. A future retrieval benchmark needs independently written queries, disjoint geographic splits, Recall@K / mAP, per-class results and latency measurements. No real temporal accuracy has been measured in the present work.

The interface reflects these limits: no fabricated map points or dates, no claimed active neural models, clear empty states, source attribution in scene details, and errors with actionable retry paths. The design uses restrained color, consistent spacing and imagery as the primary content.
