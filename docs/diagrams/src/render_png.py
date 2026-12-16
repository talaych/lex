# Render an SVG to a PNG at 2x, as the reference diagrams were.
# usage: uv run --no-project --with cairosvg python render_png.py in.svg out.png
import sys, cairosvg
cairosvg.svg2png(url=sys.argv[1], write_to=sys.argv[2], scale=2, background_color="white")
