"""Conversion of the out-of-line annotation blocks of a CLML document: `Commentaries` and
`Footnotes`. Provisions and text refer to their entries by id."""

from __future__ import annotations

from lxml.etree import _Element

from model.clml.context import ParseContext
from model.legislation import Commentary, Footnote


def parse_commentaries(root: _Element, ctx: ParseContext) -> dict[str, Commentary]:
    """The `Commentaries` block, by commentary id. Each entry's `Type` is read into
    `CommentaryType` and its content into blocks."""
    raise NotImplementedError


def parse_footnotes(root: _Element, ctx: ParseContext) -> dict[str, Footnote]:
    """The `Footnotes` block, by footnote id."""
    raise NotImplementedError
