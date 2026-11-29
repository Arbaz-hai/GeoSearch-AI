# Measured library baseline

Generated: 2026-11-25T08:36:40.701978+00:00.

- Scenes: 1000.
- Complete vector pairs: 1000.
- Preview files present: 1000.
- Active encoder: `local-statistical-fallback`.
- Same-class image precision@10: 59.00%, across 20 deterministic queries with self-matches excluded.

Text lookup checks search supplied class labels and are integration checks, not zero-shot semantic accuracy. Image retrieval is a small in-library baseline, not a held-out estimate. No real temporal accuracy or foundation-model performance has been measured.

See [full results](library-evaluation.json), [methodology](METHODOLOGY.md), and the test commands in [README](../README.md).
