# Model and dataset provenance

Verified local state: 25 November 2026 (Asia/Kolkata).

## EuroSAT RGB

- Authors: Patrick Helber, Benjamin Bischke, Andreas Dengel and Damian Borth.
- Official release: https://zenodo.org/records/7711810
- Project: https://github.com/phelber/EuroSAT
- DOI: 10.5281/zenodo.7711810.
- Archive: `EuroSAT_RGB.zip`, approximately 94.7 MB, containing 27,000 RGB samples.
- Publisher MD5: `f46e308c4d50d4bf32fedad2d3d62f3b`; verified before import.
- Local archive: `data/downloads/EuroSAT_RGB.zip`.
- Imported selection: 100 images per class, ten classes, seed 42; 1,000 scenes total.
- Per-image filenames, labels, scene IDs and staging outcomes: `data/eurosat-manifest.json`.
- The dataset publisher refers users to Copernicus Sentinel data terms. Preserve source attribution and review those terms for downstream use. This project does not invent an additional dataset license.

The RGB JPEG import supplies no verified per-image acquisition date, coordinate or geotransform. These fields remain absent. Published classes are reference annotations, not model predictions. EuroSAT is excluded from temporal comparisons.

## Models and algorithms actually running

No neural checkpoints were downloaded or staged as part of this work. The local inventory reports missing model weights.

| Function | Active implementation |
| --- | --- |
| Text search | Word-based metadata and class-label retrieval |
| Image similarity | Statistical image features and cosine ranking |
| Vector retrieval | Local persistent vector store with exact cosine scanning |
| Visual grouping | Full-dimensional k-means; NumPy implementation when scikit-learn is absent |
| Change detection | Quality-aware image-difference baseline on compatible scene pairs |
| Query parsing | Local rule-based fallback |
| Captioning | Supplied metadata and filenames; no BLIP predictions |

Optional model adapters remain experimental. Source registry entries in `config/config.yaml` are not evidence of installed, licensed, compatible or evaluated checkpoints. Verify checkpoint revision, architecture, input bands, preprocessing and native embedding dimensions before staging. See [methodology](METHODOLOGY.md).

## Audit and reproducibility

SQLite stores scene/tile identifiers, processing steps and review decisions. Change exports carry recorded provenance. The application does not claim cryptographic hashes for every tile or model artifact; only the EuroSAT archive checksum above was verified against a publisher value.

The current work is a local development implementation. It does not establish organizational affiliation, certification, operational approval, formal air-gap compliance or production model accuracy. The former unsupported declarations have been removed.
