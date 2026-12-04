"""Markdown rendering of a document or provision."""

from __future__ import annotations

from model.legislation import Legislation
from model.provision import Provision
from model.render.options import RenderOptions


def to_markdown(node: Legislation | Provision, options: RenderOptions | None = None) -> str:
    """Renders a document or provision as Markdown.

    The output has:

    * Headings for the structural levels.
    * Numbered provisions, with their printed numbers.
    * Lists, with their labels.
    * Tables.
    * Amendments in square brackets.
    * Repealed text as dots.
    * Annotations after the text that cites them.

    Args:
        node: The document or provision to render.
        options: The render options. The defaults are used when this is None.

    Returns:
        The Markdown.
    """
    raise NotImplementedError
