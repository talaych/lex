"""Conversion of CLML text content into inline runs and blocks."""

from __future__ import annotations

from collections.abc import Callable, Mapping

from lxml.etree import _Element

from model.clml.context import ParseContext
from model.content import Block, Inline


InlineHandler = Callable[[_Element, ParseContext], list[Inline]]
BlockHandler = Callable[[_Element, ParseContext], list[Block]]

# Converters for the CLML text elements the model interprets, by element name. An element not
# listed here is converted to a fallback node and reported to drift.
INLINE_HANDLERS: Mapping[str, InlineHandler] = {}
BLOCK_HANDLERS: Mapping[str, BlockHandler] = {}


def parse_inline(element: _Element, ctx: ParseContext) -> list[Inline]:
    """The mixed content of `element` as inline runs: text, marks, citations, amendments, note
    references, and elisions (runs of dots standing for repealed text). Each child element is
    converted by the handler for its name in `INLINE_HANDLERS`. Whitespace is normalised."""
    raise NotImplementedError


def parse_blocks(element: _Element, ctx: ParseContext) -> list[Block]:
    """The block content of `element` (paragraphs, lists, tables, quoted amendments) in order.
    Each child element is converted by the handler for its name in `BLOCK_HANDLERS`. Child
    provisions of `element` are not blocks and are left to `provisions.parse_provision`; a quoted
    amendment's provisions are converted by calling it."""
    raise NotImplementedError
