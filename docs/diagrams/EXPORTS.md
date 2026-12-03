# Architecture figures

| Figure | Web | Print | Slides |
| --- | --- | --- | --- |
| Research workflow | [SVG](research-workflow.svg) | [PDF](research-workflow.pdf) | [PNG](research-workflow.png) |
| AMFN Model 3 | [SVG](model-architecture.svg) | [PDF](model-architecture.pdf) | [PNG](model-architecture.png) |
| AttenDx system architecture | [SVG](system-architecture.svg) | [PDF](system-architecture.pdf) | [PNG](system-architecture.png) |

All three figures share an [editable drawing script](source/render.py). To regenerate the exports from the repository root, use Python 3 and Inkscape with DejaVu Sans installed:

```sh
python docs/diagrams/source/render.py
for figure in docs/diagrams/*.svg; do
  inkscape "$figure" --export-filename="${figure%.svg}.pdf"
  inkscape "$figure" --export-width=1200 --export-filename="${figure%.svg}.png"
done
```

Use the vector PDFs for print. At journal scale, use a two-column figure so all labels remain readable. The figures show the model and application design. See the [release notes](../release-verification.md) for verified deployment revisions.
