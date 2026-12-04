"""Conversion of CLML (Crown Legislation Markup Language) documents into the legislation model.

A CLML document has a metadata block, a class container holding the structural tree, and
out-of-line blocks that the tree refers to by id. Each is handled by one module:

    CLML                                               module            produces
    ukm:Metadata, and the root element's attributes    metadata.py       LegislationMetadata
    Primary / Secondary / EURetained: the structure    provisions.py     Provision tree
      (parts, sections, paragraphs, schedules, ...)
    Text inside the structure (Text, lists, tables,    inline.py         Inline runs and Blocks
      quoted amendments, citations, amendment marks)
    Commentaries, Footnotes                            annotations.py    Commentary, Footnote
    Versions (concurrent variants of a provision)      provisions.py     Provision.concurrent,
                                                                         found through context.py

`parse.py` is the entry point. It reads the metadata, indexes the `Versions` block in the
`ParseContext`, converts the class container, reads the annotation blocks, and assembles a
`Legislation`. A document with no class container (an item that exists only as a PDF) yields
metadata only; `parse_metadata` serves that case and the PDF fallbacks build on it.

`context.py` holds the state shared during one conversion. `drift.py` records anything in the
document the model does not understand; nothing in this package raises on unfamiliar content.

Element names are dispatched through two tables: `provisions.STRUCTURAL_KINDS` for structural
elements and `inline.INLINE_HANDLERS` and `inline.BLOCK_HANDLERS` for text elements. A name in
none of them is converted to a fallback node and reported to drift.

Dependencies: `parse` uses `metadata`, `provisions`, `inline` and `annotations`; `provisions`
and `inline` call each other (quoted amendments contain provisions, and provisions contain text);
every module uses `context` and `drift`.
"""
