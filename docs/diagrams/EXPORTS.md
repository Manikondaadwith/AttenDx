# Architecture figure exports

| Figure | Repository | Publication | Presentation | Editable |
| --- | --- | --- | --- | --- |
| Research workflow | [SVG](research-workflow.svg) | [PDF](research-workflow.pdf) | [PNG](research-workflow.png) | [DOT](source/research-workflow.dot) |
| AMFN Model 3 | [SVG](model-architecture.svg) | [PDF](model-architecture.pdf) | [PNG](model-architecture.png) | [DOT](source/model-architecture.dot) |
| System architecture | [SVG](system-architecture.svg) | [PDF](system-architecture.pdf) | [PNG](system-architecture.png) | [DOT](source/system-architecture.dot) |

The SVG, PDF and PNG exports of each figure come from a single Graphviz definition. From this directory:

```sh
for figure in research-workflow model-architecture system-architecture; do
  dot -Tsvg "source/$figure.dot" -o "$figure.svg"
  dot -Tpdf "source/$figure.dot" -o "$figure.pdf"
  dot -Gdpi=250 -Tpng "source/$figure.dot" -o "$figure.png"
done
```

Use the vector PDFs for publication. At 510 pt width the workflow is comfortable; the model and system figures use denser labels and should span both columns. Do not shrink these full diagrams to a 240 pt single column. For a venue that requires a single-column layout, split a figure into panels from its editable source and retain the same connections and labels. The system diagram shows the checked-in deployment architecture; exact live provider revisions require separate verification.
