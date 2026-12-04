"""HTML rendering of a document or provision."""

from __future__ import annotations

from model.legislation import Legislation
from model.provision import Provision
from model.render.options import RenderOptions


def to_html(
    node: Legislation | Provision, options: RenderOptions | None = None, *, fragment: bool = True
) -> str:
    """Renders a document or provision as HTML.

    The output uses semantic elements, with CSS classes for provision kinds, amendments,
    repealed text and extent. Text is escaped.

    Args:
        node: The document or provision to render.
        options: The render options. The defaults are used when this is None.
        fragment: Whether to leave out the surrounding `html` and `body` elements.

    Returns:
        The HTML.
    """
    raise NotImplementedError
