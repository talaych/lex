"""Plain-text rendering, used for indexing and embedding."""

from __future__ import annotations

from model.legislation import Legislation
from model.provision import Provision


def to_text(
    node: Legislation | Provision, *, include_children: bool = True, include_titles: bool = True
) -> str:
    """The text of a document or provision with markup, annotation references and elisions
    removed, and whitespace normalised."""
    raise NotImplementedError
