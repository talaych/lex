"""Markdown rendering."""

from __future__ import annotations

from model.legislation import Legislation
from model.provision import Provision
from model.render.options import RenderOptions


def to_markdown(node: Legislation | Provision, options: RenderOptions | None = None) -> str:
    """Render a document or provision as Markdown: headings for structural levels, numbered
    provisions with their printed numbers, lists with their labels, tables, amendments in
    square brackets, repealed text as dots, and annotations after the text that cites them."""
    raise NotImplementedError
