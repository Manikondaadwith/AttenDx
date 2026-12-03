# AttenDx architecture figures

**Research:** Multimodal Neuroimaging and Behavioral Feature Fusion for ADHD Classification

| Official figure | SVG | Vector PDF | 2,600 px PNG |
| --- | --- | --- | --- |
| 1. AMFN Model 3 — Multimodal Classification Architecture | [SVG](model-architecture.svg) | [PDF](model-architecture.pdf) | [PNG](model-architecture.png) |
| 2. AttenDx — Layered System Architecture | [SVG](system-architecture.svg) | [PDF](system-architecture.pdf) | [PNG](system-architecture.png) |

**Figure 1.** Resting-state EEG, structural MRI, and cognitive measurements each produce a modality score. The EEG residual MLP combines its linear skip and bounded nonlinear term before the sigmoid. MRI blends the metadata-only and joint logistic regression scores within each fitted member. The two cognitive classifier means are pooled after independent eight-member averaging. Shrinkage-weighted late fusion is followed by fusion-head standardization and a second, calibrator-specific normalization before the sigmoid. The calibrated cutoff is `0.8233600276082677`. If a calibrated score exactly equals that cutoff, a head-standardized score below `-0.5979124618052899` is NoDX; otherwise it is ADHD-associated. Only original NIH Toolbox Flanker and Card Sort measures are represented in this research architecture. Browser-task proxies are not equivalent measurements.

**Figure 2.** A React/Vite browser frontend uses the Vercel gateway to reach FastAPI in the private Hugging Face Space. New science jobs use the scientific worker and frozen model; saved reports and local Amoeba explanations read existing records and artifacts. Amoeba's general Groq conversation and the independent Gmail delivery worker are separate paths. Turso stores account, job, and report records; private file storage holds recordings and artifacts.

The [research workflow](research-workflow.svg) is supplementary methodology documentation ([vector PDF](research-workflow.pdf), [PNG](research-workflow.png)), not a third primary architecture figure.

## Reproduction

The [editable Python source](source/render.py) draws the official SVGs with the standard library. From the repository root, with Inkscape and DejaVu Sans installed:

```sh
python docs/diagrams/source/render.py
for name in model-architecture system-architecture; do
  src="docs/diagrams/$name"
  SOURCE_DATE_EPOCH=1796313600 inkscape "$src.svg" --export-filename="$src.pdf"
  inkscape "$src.svg" --export-width=2600 --export-filename="$src.png"
done
# Optional: match the checked-in indexed PNG encoding (requires Pillow).
python - <<'PY'
from pathlib import Path
from PIL import Image
for name in ("model-architecture", "system-architecture"):
    p = Path("docs/diagrams", f"{name}.png")
    with Image.open(p) as image:
        indexed = image.convert("RGB").quantize(128, Image.Quantize.MEDIANCUT, dither=Image.Dither.NONE)
    indexed.save(p, optimize=True)
PY
```

Place vector PDFs at about 180 mm (510 pt, two-column width). Node labels are approximately 7 pt at that width. The landscape figures are not designed to be shrunk to a single 85 mm column. At 180 mm the PNGs provide over 360 pixels per inch.
