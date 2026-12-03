# Architecture figures

| Figure | SVG | Vector PDF | Raster |
| --- | --- | --- | --- |
| Research workflow | [SVG](research-workflow.svg) | [PDF](research-workflow.pdf) | [PNG](research-workflow.png) |
| AMFN Model 3 | [SVG](model-architecture.svg) | [PDF](model-architecture.pdf) | [PNG](model-architecture.png) |
| AttenDx system architecture | [SVG](system-architecture.svg) | [PDF](system-architecture.pdf) | [PNG](system-architecture.png) |

The [editable Python source](source/render.py) draws the official SVGs using only the standard library. Run from the repository root with Inkscape and DejaVu Sans installed:

```sh
python docs/diagrams/source/render.py
for figure in docs/diagrams/*.svg; do
  inkscape "$figure" --export-filename="${figure%.svg}.pdf"
  inkscape "$figure" --export-width=2362 --export-filename="${figure%.svg}.png"
done
```

The checked-in PNGs use a losslessly stored indexed palette (128 colors) to reduce file size without changing dimensions. The PDFs retain vector shapes and text.

Use the vector PDFs at approximately 180 mm (510 pt, two-column width). Main labels are about 9.5–11.3 pt at that scale. The figures are too dense to shrink as a whole to an 85 mm single column; the model figure has four labeled subpanels for placement as needed. The 2,362-pixel PNGs exceed 300 pixels per inch at 180 mm. The workflow distinguishes held-out development evaluation from the historical retrospective evaluation. The system figure documents the application's component and data paths, not deployment revision or live readiness.
