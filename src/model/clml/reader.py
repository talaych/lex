"""The layers that convert CLML content, and the state that they share.

`Reader` creates one converter for each content layer (provisions, blocks, inline runs and
annotations) and holds the state of the document being converted. The layers reach one another
through it. Whatever converts a whole CLML document builds on a `Reader`: the entry point for
legislation subclasses it, and an explanatory note creates one to convert its blocks and inline
runs. The layers are described in the `model.clml` package docstring.
"""

from __future__ import annotations

from lxml.etree import _Element

from model.clml.annotations import AnnotationParser
from model.clml.blocks import BlockParser
from model.clml.drift import Drift
from model.clml.inline import InlineParser
from model.clml.provisions import ProvisionParser
from model.extent import Extent
from model.identity import LegislationId


class Reader:
    """Converts the content of CLML documents into the model.

    A reader creates one converter for each layer and shares its state with them. Each layer
    reaches the others through the reader.

    The state of the document being converted is set with `reset`. One reader can therefore
    convert any number of documents in turn. Its `drift` accumulates across all of them.

    Attributes:
        drift: Collects the elements, attributes and values that the conversion does not
            understand.
        provisions: Converts the structural tree.
        blocks: Converts block content.
        inline: Converts inline content.
        annotations: Converts the commentaries, footnotes, margin notes, resources and citation
            lists.
        work: The identity of the document being converted.
        root_extent: The overall extent of the document, from the root `RestrictExtent`.
        versions: The `Versions/Version` elements of the document, by id. They are used to
            resolve `AltVersionRefs` on concurrent provisions.
        resolving: The ids of the `Version` elements being converted. A version that refers to
            itself is not expanded again.
        note_refs: Every reference to a note or resource met so far, as a pair of kind
            (`commentary`, `footnote`, `margin` or `resource`) and id. They are checked against
            the blocks that hold them once those have been read.
    """

    work: LegislationId
    root_extent: Extent | None
    versions: dict[str, _Element]
    resolving: set[str]
    note_refs: list[tuple[str, str]]

    def __init__(self, drift: Drift | None = None) -> None:
        """Creates a reader and one converter for each layer.

        Args:
            drift: The collector for unfamiliar content. A new one is created when omitted. Pass
                one in to share it between readers.
        """
        self.drift = drift if drift is not None else Drift()
        self.provisions = ProvisionParser(self)
        self.blocks = BlockParser(self)
        self.inline = InlineParser(self)
        self.annotations = AnnotationParser(self)

    def reset(self, work: LegislationId, root_extent: Extent | None = None) -> None:
        """Sets the state for a new document and clears what was collected for the last one.

        Args:
            work: The identity of the document.
            root_extent: The overall extent of the document, if it states one.
        """
        self.work = work
        self.root_extent = root_extent
        self.versions = {}
        self.resolving = set()
        self.note_refs = []
