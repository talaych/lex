"""Conversion of the annotation blocks of a CLML document.

The `Commentaries`, `Footnotes` and `MarginNotes` blocks sit beside the text, not inside it.
Provisions and inline text refer to their entries by id. `AnnotationParser` reads each block into
a dictionary of notes keyed by id. It reads the `Resources` block, which the images and included
documents of the text refer to, in the same way.
"""

from __future__ import annotations

from collections.abc import Iterator
from typing import TYPE_CHECKING, Any, Literal

from lxml.etree import _Element

from model.clml.xml import build_node, check_attributes, check_children, children, local, serialise
from model.content import Resource, ResourceVersion
from model.legislation import Commentary, CommentaryType, Footnote, MarginNote

if TYPE_CHECKING:
    from model.clml.parser import Parser


class AnnotationParser:
    """Converts the annotation and resource blocks found under the root element.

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
        is read as a `CommentaryType`. A missing or unrecognised type is reported to drift. The
        commentary is kept with no `type`, and an unrecognised value is kept in `raw_type`.

        An entry with no `id` is reported and skipped. When several entries have the same `id`,
        the first is kept and each later one is reported and skipped.

        Args:
            root: The root `Legislation` element.

        Returns:
            The commentaries by id. The result is empty if the block is absent.
        """
        out: dict[str, Commentary] = {}
        for ident, element in self._find_entries(root, "Commentaries", "Commentary"):
            check_attributes(element, ("id", "Type", "Source"), self.drift)
            raw = element.get("Type")
            try:
                kind = CommentaryType(raw)
            except ValueError:
                self.drift.bad_value("Commentary", "Type", raw or "")
                kind = None
            out[ident] = Commentary(
                id=ident,
                type=kind,
                raw_type=raw if kind is None else None,
                source=element.get("Source"),
                content=self.parser.blocks.parse_blocks(element),
            )
        return out

    def parse_footnotes(self, root: _Element) -> dict[str, Footnote]:
        """Parses the `Footnotes` block.

        A footnote's number is the text of its `Number` child when it has one. The other
        footnotes are numbered from 1, and a footnote with a `Number` does not take a number
        from that sequence. The order is:

        1. The footnotes that the text refers to, in the order of their first reference. A
           reference to a footnote that is not listed is ignored.
        2. The footnotes that the text does not refer to, in the order they are listed.

        An entry with no `id` is reported and skipped. When several entries have the same `id`,
        the first is kept and each later one is reported and skipped.

        Args:
            root: The root `Legislation` element.

        Returns:
            The footnotes by id. The result is empty if the block is absent.
        """
        entries = list(self._find_entries(root, "Footnotes", "Footnote"))
        labels = {ident: self._read_label(element) for ident, element in entries}
        automatic = [ident for ident, _ in entries if labels[ident] is None]
        referred = dict.fromkeys(ref.get("Ref") for ref in root.iter("{*}FootnoteRef"))
        order = [i for i in referred if i in automatic]
        order += [i for i in automatic if i not in referred]
        numbers = {ident: str(n) for n, ident in enumerate(order, 1)}
        out: dict[str, Footnote] = {}
        for ident, element in entries:
            check_attributes(element, ("id",), self.drift)
            label = element.find("{*}Number")
            skip = () if label is None else (label,)
            out[ident] = Footnote(
                id=ident,
                number=numbers.get(ident, labels[ident]),
                content=self.parser.blocks.parse_blocks(element, skip),
            )
        return out

    def _read_label(self, footnote: _Element) -> str | None:
        """Returns the text of the `Number` child of a footnote, or None if there is none.

        A `Number` with no text is reported to drift and read as none.
        """
        label = footnote.find("{*}Number")
        if label is None:
            return None
        check_attributes(label, (), self.drift)
        text = " ".join("".join(label.itertext()).split())
        if not text:
            self.drift.bad_value("Number", "text", "")
        return text or None

    def parse_margin_notes(self, root: _Element) -> dict[str, MarginNote]:
        """Parses the `MarginNotes` block.

        An entry with no `id` is reported to drift and skipped. When several entries have the same
        `id`, the first is kept and each later one is reported and skipped.

        Args:
            root: The root `Legislation` element.

        Returns:
            The margin notes by id. The result is empty if the block is absent.
        """
        out: dict[str, MarginNote] = {}
        for ident, element in self._find_entries(root, "MarginNotes", "MarginNote"):
            check_attributes(element, ("id",), self.drift)
            out[ident] = MarginNote(id=ident, content=self.parser.blocks.parse_blocks(element))
        return out

    def _find_entries(
        self, root: _Element, block: str, entry: str
    ) -> Iterator[tuple[str, _Element]]:
        """Yields the id and element of each `entry` child of the `block` child of `root`.

        Children of the block with any other name are reported to drift. So is an entry that has
        no `id` and an entry whose `id` repeats that of an earlier one. Neither is yielded.
        """
        container = root.find(f"{{*}}{block}")
        if container is None:
            return
        seen: set[str] = set()
        for child in children(container):
            name = local(child)
            if name != entry:
                self.drift.unknown_element(name, block)
                continue
            ident = child.get("id")
            if not ident:
                self.drift.bad_value(entry, "id", "")
            elif ident in seen:
                self.drift.duplicate_id(entry, ident)
            else:
                seen.add(ident)
                yield ident, child

    def parse_resources(self, root: _Element) -> dict[str, Resource]:
        """Parses the `Resources` block.

        The block holds `Resource` elements, directly or in a `ResourceGroup`. Each resource keeps
        its versions: files located by reference (`ExternalVersion`), and content held in the
        document (`InternalVersion`, as base64 text or as XML). A resource with no `id` is
        reported to drift and skipped. When several resources have the same `id`, the first is
        kept and each later one is reported and skipped. An internal version with no content is
        reported and skipped.

        Args:
            root: The root `Legislation` element.

        Returns:
            The resources by id. The result is empty if the block is absent.
        """
        out: dict[str, Resource] = {}
        container = root.find("{*}Resources")
        if container is None:
            return out
        check_attributes(container, (), self.drift)
        for child in children(container):
            name = local(child)
            if name == "Resource":
                self._add_resource(child, None, out)
            elif name == "ResourceGroup":
                check_attributes(child, ("id",), self.drift)
                for member in children(child):
                    if local(member) == "Resource":
                        self._add_resource(member, child.get("id"), out)
                    else:
                        self.drift.unknown_element(local(member), name)
            else:
                self.drift.unknown_element(name, "Resources")
        return out

    def _add_resource(self, element: _Element, group: str | None, out: dict[str, Resource]) -> None:
        """Converts a `Resource` and adds it to `out`, unless its `id` is missing or repeated."""
        ident = element.get("id")
        if not ident:
            self.drift.bad_value("Resource", "id", "")
            return
        if ident in out:
            self.drift.duplicate_id("Resource", ident)
            return
        check_attributes(element, ("id",), self.drift)
        versions: list[ResourceVersion] = []
        for child in children(element):
            name = local(child)
            if name == "ExternalVersion":
                check_children(child, (), self.drift)
                versions.append(self._parse_version(child, "external"))
            elif name == "InternalVersion":
                if (version := self._parse_internal_version(child)) is not None:
                    versions.append(version)
            else:
                self.drift.unknown_element(name, "Resource")
        out[ident] = Resource(id=ident, group=group, versions=versions)

    def _parse_internal_version(self, element: _Element) -> ResourceVersion | None:
        """Converts an `InternalVersion`, which holds `BinaryContent` or `XMLcontent`.

        Returns:
            The version, or None if the element has neither kind of content.
        """
        check_children(element, ("BinaryContent", "XMLcontent"), self.drift)
        body = next(
            (c for c in children(element) if local(c) in ("BinaryContent", "XMLcontent")), None
        )
        if body is None:
            self.drift.bad_value("InternalVersion", "content", "")
            return None
        if local(body) == "BinaryContent":
            check_attributes(body, ("Format",), self.drift)
            return self._parse_version(
                element,
                "binary",
                format=body.get("Format"),
                data="".join((body.text or "").split()),
            )
        check_attributes(body, (), self.drift)
        data = "".join(serialise(c) for c in children(body))
        return self._parse_version(element, "xml", data=data)

    def _parse_version(
        self, element: _Element, kind: Literal["external", "binary", "xml"], **fields: Any
    ) -> ResourceVersion:
        """Converts an `ExternalVersion` or an `InternalVersion` into a `ResourceVersion`."""
        mapping = {"id": "id", "Width": "width", "Height": "height"}
        if kind == "external":
            mapping |= {"URI": "uri", "Format": "format"}
        return build_node(ResourceVersion, element, self.drift, mapping, kind=kind, **fields)
