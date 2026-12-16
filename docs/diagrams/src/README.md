# Diagram generator

`../pipeline.svg` is generated, not drawn by hand: edit `gen_pipeline.py`, then run, from `docs/diagrams`

```bash
uv run --no-project --with pillow python src/gen_pipeline.py pipeline.svg
uv run --no-project --with cairosvg python src/render_png.py pipeline.svg pipeline.png
```

The first command writes the SVG and the second a 2x PNG of it. Text is measured with the DejaVu fonts in `/usr/share/fonts/truetype/dejavu/` to wrap it, so they must be installed.

| File | What it does |
|---|---|
| `gen_pipeline.py` | The text and layout of the diagram: sources, the six stages, the store lanes, the API, and the numbered notes |
| `pipeline_lib.py` | Drawing helpers: boxes, stages, store lanes, arrows, numbered notes, legend |
| `render_png.py` | Renders an SVG to a PNG at 2x with CairoSVG |

Names and commands in backticks are set in a fixed-width font. A section sign (`§`) in a string is a space that must not wrap, as in `note§1`.
