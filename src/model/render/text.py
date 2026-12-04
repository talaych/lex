"""Plain-text rendering of a document or provision, for indexing and embedding."""

from __future__ import annotations

from model.legislation import Legislation
from model.provision import Provision


def to_text(
    node: Legislation | Provision, *, include_children: bool = True, include_titles: bool = True
) -> str:
    """Returns the plain text of a document or provision.

    Markup, annotation references and elisions are removed, and whitespace is normalised.

    Args:
        node: The document or provision to render.
        include_children: Whether to include the text of child provisions.
        include_titles: Whether to include the titles of provisions.

    Returns:
        The text.
    """
    raise NotImplementedError
