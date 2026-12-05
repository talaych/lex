"""Rendering of legislation as plain text, Markdown and HTML.

The model stores facts such as bare numbers, raw list labels, elisions and amendment runs. This
package turns them into a form for reading. It renders a `Legislation`, an `ExplanatoryNote` (the
explanatory notes of an item) or a `Provision` of either. `text`, `markdown` and `html` hold one
renderer each, `options` holds the settings they share, and `format` holds the formatting rules that
more than one renderer uses.
"""
