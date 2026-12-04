"""Conversion of the annotation blocks of a CLML document.

The `Commentaries`, `Footnotes` and `MarginNotes` blocks sit beside the text, not inside it.
Provisions and inline text refer to their entries by id. `AnnotationParser` reads each block into
a dictionary of notes keyed by id.
"""

from __future__ import annotations

from collections.abc import Iterator
from typing import TYPE_CHECKING

from lxml.etree import _Element

from model.clml.xml import check_attributes, children, local
from model.legislation import Commentary, CommentaryType, Footnote, MarginNote

if TYPE_CHECKING:
    from model.clml.parser import Parser


class AnnotationParser:
    """Converts the annotation blocks found under the root element.

    Attributes:
        parser: The parser that owns this converter. The content of each note is converted by
            its `blocks` layer.
        drift: The collector that receives unfamiliar content. It is the parser's.
    """

    def __init__(self, parser: Parser) -> None:
        """Creates the converter.

        Args:
            parser: The parser that owns it.
        """
        self.parser = parser
        self.drift = parser.drift

    def parse_commentaries(self, root: _Element) -> dict[str, Commentary]:
        """Parses the `Commentaries` block.

        Each commentary keeps its `Source` and has its content converted into blocks. Its `Type`
        is read as a `CommentaryType`. A missing or unrecognised type is reported to drift and
        read as `X` (other information), so that the note is kept. An entry with no `id` is
        reported and skipped.

        Args:
            root: The root `Legislation` element.

        Returns:
            The commentaries by id. The result is empty if the block is absent.
        """
        out: dict[str, Commentary] = {}
        for element in self._find_entries(root, "Commentaries", "Commentary"):
            ident = element.get("id")
            if not ident:
                self.drift.bad_value("Commentary", "id", "")
                continue
            check_attributes(element, ("id", "Type", "Source"), self.drift)
            raw = element.get("Type")
            try:
                kind = CommentaryType(raw)
            except ValueError:
                self.drift.bad_value("Commentary", "Type", raw or "")
                kind = CommentaryType.X
            out[ident] = Commentary(
                id=ident,
                type=kind,
                source=element.get("Source"),
                content=self.parser.blocks.parse_blocks(element),
            )
        return out

    def parse_footnotes(self, root: _Element) -> dict[str, Footnote]:
        """Parses the `Footnotes` block.

        A footnote's number is the text of its `Number` child when it has one. Otherwise the
        footnotes are numbered from 1:

        1. Those that the text refers to, in the order of their first reference.
        2. Those that it does not refer to, in the order they are listed.

        An entry with no `id` is reported and skipped.

        Args:
            root: The root `Legislation` element.

        Returns:
            The footnotes by id. The result is empty if the block is absent.
        """
        numbers: dict[str, int] = {}
        for ref in root.iter("{*}FootnoteRef"):
            if (target := ref.get("Ref")) is not None:
                numbers.setdefault(target, len(numbers) + 1)
        out: dict[str, Footnote] = {}
        for element in self._find_entries(root, "Footnotes", "Footnote"):
            ident = element.get("id")
            if not ident:
                self.drift.bad_value("Footnote", "id", "")
                continue
            check_attributes(element, ("id",), self.drift)
            label = element.find("{*}Number")
            if label is not None:
                check_attributes(label, (), self.drift)
                number = " ".join("".join(label.itertext()).split())
            else:
                number = str(numbers.setdefault(ident, len(numbers) + 1))
            skip = () if label is None else (label,)
            out[ident] = Footnote(
                id=ident, number=number, content=self.parser.blocks.parse_blocks(element, skip)
            )
        return out

    def parse_margin_notes(self, root: _Element) -> dict[str, MarginNote]:
        """Parses the `MarginNotes` block.

        An entry with no `id` is reported to drift and skipped.

        Args:
            root: The root `Legislation` element.

        Returns:
            The margin notes by id. The result is empty if the block is absent.
        """
        out: dict[str, MarginNote] = {}
        for element in self._find_entries(root, "MarginNotes", "MarginNote"):
            ident = element.get("id")
            if not ident:
                self.drift.bad_value("MarginNote", "id", "")
                continue
            check_attributes(element, ("id",), self.drift)
            out[ident] = MarginNote(id=ident, content=self.parser.blocks.parse_blocks(element))
        return out

    def _find_entries(self, root: _Element, block: str, entry: str) -> Iterator[_Element]:
        """Yields the `entry` children of the `block` child of `root`.

        Children of the block with any other name are reported to drift.
        """
        container = root.find(f"{{*}}{block}")
        if container is None:
            return
        for child in children(container):
            name = local(child)
            if name == entry:
                yield child
            else:
                self.drift.unknown_element(name, block)
