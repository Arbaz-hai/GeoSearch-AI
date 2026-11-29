import base64
from io import BytesIO

import numpy as np
from PIL import Image, ImageOps

from app.pipelines.area_coverage import PALETTE, pair_report


def preview(image, photo=False):
    stream = BytesIO()
    if photo and max(image.size) > 128:
        image.save(stream, format="JPEG", quality=84)
        mime = "image/jpeg"
    else:
        image.save(stream, format="PNG", compress_level=2)
        mime = "image/png"
    return f"data:{mime};base64," + base64.b64encode(stream.getvalue()).decode(
        "ascii"
    )


def read_photo(file, max_edge=512):
    with Image.open(file) as source:
        if source.width * source.height > 80_000_000:
            raise ValueError("Choose an image under 80 megapixels.")
        source.thumbnail((max_edge, max_edge), Image.Resampling.LANCZOS)
        return ImageOps.exif_transpose(source).convert("RGB")


def green_fraction(rgb):
    r, g, b = rgb.transpose(2, 0, 1)
    # Relative green dominance is a visible-colour proxy, not a vegetation index.
    mask = (g > 1.12 * r) & (g > 1.12 * b) & (2 * g - r - b > 15)
    return 100 * mask.mean()


def compare_pair(before, after, threshold=24, *, segmenter=None, view="aerial"):
    edge = 1024 if segmenter is not None and view == "aerial" else 512
    a, b = read_photo(before, edge), read_photo(after, edge)
    if abs((a.width / a.height) / (b.width / b.height) - 1) > 0.02:
        raise ValueError("Crop both images to the same framing and aspect ratio first.")
    size = a.size if a.width <= b.width else b.size
    a, b = (
        a.resize(size, Image.Resampling.LANCZOS),
        b.resize(size, Image.Resampling.LANCZOS),
    )
    a_model, b_model = a, b
    a = ImageOps.contain(a, (min(a.width, 512), min(a.height, 512)), Image.Resampling.LANCZOS)
    b = b.resize(a.size, Image.Resampling.LANCZOS)
    size = a.size
    first, last = np.asarray(a, np.float32), np.asarray(b, np.float32)
    changed = np.sqrt(np.mean((last - first) ** 2, axis=2)) >= threshold
    overlay = last.copy()
    overlay[changed] = 0.45 * overlay[changed] + 0.55 * np.array([255, 50, 90])
    p, q = green_fraction(first), green_fraction(last)
    changed_pct = round(float(changed.mean() * 100), 2)
    delta = round(float(q - p), 2)
    direction = "increased" if delta > 0 else "decreased"
    cover = (
        f"Green cover {direction} by {abs(delta):g} percentage points."
        if delta
        else "Green cover was unchanged."
    )
    coverage = {"available": False, "reason": "Area models are unavailable."}
    if segmenter is not None:
        first_mask, reason = segmenter.mask(a_model, view)
        if first_mask is not None:
            last_mask, reason = segmenter.mask(b_model, view)
            if last_mask is not None:
                coverage, transitions = pair_report(first_mask, last_mask, view)
                for label, mask in (("before_mask", first_mask), ("after_mask", last_mask)):
                    display_mask = np.asarray(Image.fromarray(mask).resize(size, Image.Resampling.NEAREST))
                    coverage[label] = preview(Image.fromarray(PALETTE[display_mask]))
                transitions = np.asarray(Image.fromarray(transitions).resize(size, Image.Resampling.NEAREST))
                highlighted = last.copy()
                highlighted[transitions] = .35 * highlighted[transitions] + .65 * np.array([255, 70, 115])
                coverage["change_overlay"] = preview(Image.fromarray(highlighted.astype("uint8")), photo=True)
        if reason:
            coverage = {"available": False, "reason": reason}
    return {
        "coverage": coverage,
        "changed_pct": changed_pct,
        "similar_pct": round(100 - changed_pct, 2),
        "green_before": round(float(p), 2),
        "green_after": round(float(q), 2),
        "green_delta": delta,
        "summary": f"{changed_pct:g}% of corresponding pixels changed at this sensitivity. {cover}",
        "threshold": threshold,
        "width": size[0],
        "height": size[1],
        "before": preview(a, photo=True),
        "after": preview(b, photo=True),
        "overlay": preview(Image.fromarray(overlay.astype("uint8")), photo=True),
    }
