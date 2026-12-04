"""HTML rendering."""

from __future__ import annotations

from model.legislation import Legislation
from model.provision import Provision
from model.render.options import RenderOptions


def to_html(
    node: Legislation | Provision, options: RenderOptions | None = None, *, fragment: bool = True
) -> str:
    """Render a document or provision as HTML with semantic elements and CSS classes for
    provision kinds, amendments, repealed text and extent. `fragment` omits the surrounding
    `html` and `body` elements. Text is escaped."""
    raise NotImplementedError
