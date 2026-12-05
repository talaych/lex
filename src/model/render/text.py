"""Plain-text rendering of a document, note or provision, for indexing and embedding.

The text is made of lines: one for each paragraph, list item and heading, and one for each table
row, with the cells joined by ` | `. A provision that is a child of the one rendered starts with
its number and title, and its text follows. Markup, note references and elisions are left out,
and so is a table of contents (`Contents*` blocks), which repeats headings that the provisions
hold. A concurrent variant of a provision follows the provision that it varies, so that no text
is lost.
"""

from __future__ import annotations

from collections.abc import Sequence

from pydantic import BaseModel

from model import content
from model.explanatory_notes.explanatory_note import ExplanatoryNote
from model.extent import Extent
from model.legislation import Legislation
from model.provision import Content, Provision
from model.render.format import number_label

# An inline run joins the text around it; anything else that holds text starts a new line.
_INLINE = (
    content.Text,
    content.Marked,
    content.Citation,
    content.Link,
    content.Amendment,
    content.NoteRef,
    content.Elision,
    content.Math,
    content.Image,
    content.FallbackInline,
)


def to_text(
    node: Legislation | ExplanatoryNote | Provision,
    *,
    include_children: bool = True,
    include_titles: bool = True,
) -> str:
    """Returns the plain text of a document, a note or a provision.

    Markup, annotation references and elisions are removed, and whitespace is normalised.

    Args:
        node: The document, note or provision to render.
        include_children: Whether to include the text of child provisions.
        include_titles: Whether to include the titles of provisions. Their numbers stay.

    Returns:
        The text, with a line break between lines.
    """
    return "\n".join(
        to_lines(node, include_children=include_children, include_titles=include_titles)
    )


def to_lines(
    node: Legislation | ExplanatoryNote | Provision,
    *,
    include_children: bool = True,
    include_titles: bool = True,
) -> list[str]:
    """Returns the lines of a document, a note or a provision; see `to_text`.

    A provision's lines start with its number and title.
    """
    lines = _Lines(include_children, include_titles)
    if isinstance(node, Legislation | ExplanatoryNote):
        for provision in node.body:
            _provision(provision, lines)
    else:
        _provision(node, lines)
    return lines.finish()


def content_lines(
    items: Sequence[Content], *, include_children: bool = True, include_titles: bool = True
) -> list[str]:
    """Returns the lines of some items of a provision's content, in order.

    A child provision among the items is read as a child, with its number and title.
    """
    lines = _Lines(include_children, include_titles)
    for item in items:
        _item(item, lines)
    return lines.finish()


def inline_text(runs: Sequence[content.Inline]) -> str:
    """Returns the text of inline runs as one line, with whitespace folded."""
    lines = _Lines(True, True)
    _walk(list(runs), lines)
    return " ".join(lines.finish())


def header(provision: Provision) -> str:
    """Returns the first line of a provision: its number and title, as `12. Citation`."""
    return " ".join(
        part for part in (number_label(provision), inline_text(provision.title)) if part
    )


def heading(provision: Provision) -> str:
    """Returns the heading of a container: its number and title, as `Part 1: Title`."""
    number = provision.number or ""
    title = inline_text(provision.title)
    return f"{number}: {title}" if number and title else number or title


class _Lines:
    """Collects lines: inline text joins the current line, and `flush` ends it."""

    def __init__(self, include_children: bool, include_titles: bool) -> None:
        self.include_children = include_children
        self.include_titles = include_titles
        self._lines: list[str] = []
        self._buffer: list[str] = []
        self._lead = ""

    def add(self, text: str) -> None:
        """Appends text to the current line."""
        self._buffer.append(text)

    def lead(self, text: str) -> None:
        """Sets text that goes in front of the next line that has content."""
        self._lead = text

    def clear_lead(self) -> None:
        """Drops a lead that no line has taken."""
        self._lead = ""

    def flush(self) -> None:
        """Ends the current line. A line with no content is dropped."""
        line = " ".join("".join(self._buffer).split())
        self._buffer.clear()
        if line:
            self._lines.append(f"{self._lead} {line}" if self._lead else line)
            self._lead = ""

    def finish(self) -> list[str]:
        """Ends the current line and returns the lines."""
        self.flush()
        return self._lines


def _is_contents(node: BaseModel) -> bool:
    """True for a `Tagged` block of a table of contents: `Contents` or one of its entries."""
    return isinstance(node, content.Tagged) and node.tag.startswith("Contents")


def _walk(node: object, lines: _Lines) -> None:
    """Appends the text of a node, or of a list of nodes, to `lines`."""
    if isinstance(node, list):
        for item in node:
            _walk(item, lines)
    elif isinstance(node, Provision):
        if lines.include_children:
            _provision(node, lines)
    elif isinstance(node, BaseModel) and not isinstance(node, Extent) and not _is_contents(node):
        if isinstance(node, _INLINE):
            _inline(node, lines)
        elif isinstance(node, content.Row):
            _row(node, lines)
        else:
            lines.flush()
            for name in type(node).model_fields:
                value = getattr(node, name)
                if isinstance(value, list | BaseModel):
                    _walk(value, lines)
            lines.flush()


def _inline(node: BaseModel, lines: _Lines) -> None:
    """Appends the text of an inline run, and of the runs inside it."""
    if isinstance(node, content.Text):
        lines.add(node.text)
    elif isinstance(node, content.Image):
        lines.add(node.description or "")
    elif not isinstance(node, content.Elision | content.NoteRef):
        for name in type(node).model_fields:
            value = getattr(node, name)
            if isinstance(value, list):
                _walk(value, lines)


def _row(row: content.Row, lines: _Lines) -> None:
    """Appends a table row as one line, with the cells joined by ` | `."""
    lines.flush()
    cells = []
    for cell in row.cells:
        inner = _Lines(lines.include_children, lines.include_titles)
        _walk(cell.blocks, inner)
        cells.append(" ".join(inner.finish()))
    lines.add(" | ".join(cell for cell in cells if cell))
    lines.flush()


def _item(item: Content, lines: _Lines) -> None:
    """Appends one item of a provision's content."""
    if isinstance(item, Provision):
        if lines.include_children:
            _provision(item, lines)
    else:
        _walk(item, lines)


def _provision(provision: Provision, lines: _Lines) -> None:
    """Appends a provision: its number and title, its content, then its variants."""
    lines.flush()
    label = number_label(provision)
    title = inline_text(provision.title) if lines.include_titles else ""
    if title:
        lines.add(f"{label} {title}" if label else title)
        lines.flush()
    else:
        # A provision with no title has its number in front of its first line of text.
        lines.lead(label)
    for item in provision.content:
        _item(item, lines)
    lines.flush()
    lines.clear_lead()
    for variant in provision.concurrent:
        _provision(variant, lines)
