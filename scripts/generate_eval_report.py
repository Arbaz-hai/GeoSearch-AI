"""Compatibility entry point for the measured library baseline report."""
from pathlib import Path
import json
import sys
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from scripts.evaluate_library import main

if __name__ == '__main__':
    main()
    root = Path(__file__).resolve().parents[1]
    report = json.loads((root / 'docs/library-evaluation.json').read_text())
    content = f'''# Measured library baseline

Generated: {report['generated_at']}.

- Scenes: {report['scene_count']}.
- Complete vector pairs: {report['complete_vector_pairs']}.
- Preview files present: {report['preview_files_present']}.
- Active encoder: `{report['active_text_encoder']}`.
- Same-class image precision@10: {report['image_retrieval']['same_class_precision_at_10']:.2%}, across {report['image_retrieval']['queries']} deterministic queries with self-matches excluded.

Text lookup checks search supplied class labels and are integration checks, not zero-shot semantic accuracy. Image retrieval is a small in-library baseline, not a held-out estimate. No real temporal accuracy or foundation-model performance has been measured.

See [full results](library-evaluation.json), [methodology](METHODOLOGY.md), and the test commands in [README](../README.md).
'''
    (root / 'docs/EVALUATION_REPORT.md').write_text(content, encoding='utf-8')
