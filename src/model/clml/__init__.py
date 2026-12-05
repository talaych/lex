"""Conversion of CLML (Crown Legislation Markup Language) documents into the legislation model.

A CLML document has a metadata block, a class container that holds the structural tree, and
blocks outside the tree that the tree refers to by id. Each part is converted by one class, in
its own module:

    Module          Class             Reads                          Produces
    --------------  ----------------  -----------------------------  ------------------------
    metadata.py     MetadataParser    the `ukm:Metadata` block and   `LegislationMetadata`
                                      the root attributes
    provisions.py   ProvisionParser   the structure under            the `Provision` tree
                                      `Primary`, `Secondary` or
                                      `EURetained`: parts,
                                      sections, schedules, ...
    blocks.py       BlockParser       block content: paragraphs,     blocks, in document order
                                      lists, tables, figures,
                                      formulae, quoted amendments,
                                      front matter
    inline.py       InlineParser      inline content: text, marks,   inline runs
                                      citations, links, amendment
                                      marks, note references, MathML
    annotations.py  AnnotationParser  the `Commentaries`,            `Commentary`, `Footnote`,
                                      `Footnotes`, `MarginNotes`     `MarginNote` and
                                      and `Resources` blocks         `Resource`
    provisions.py   ProvisionParser   concurrent variants of a       `Provision.concurrent`
                                      provision, from `Versions`

`parser.py` holds `Parser`, the entry point, which is re-exported here. `Parser(source, drift)`
creates one converter for each layer and keeps them as its attributes `metadata`, `provisions`,
`blocks`, `inline` and `annotations`. The layers reach one another through the parser.

`Parser` has three operations:

* `Parser.parse` converts a whole document into a `Legislation`.
* `Parser.parse_metadata` converts only the metadata.
* The static `Parser.has_text` reports whether the document has a class container.

A document with no class container, such as an item that exists only as a PDF, yields metadata
only. `parse_metadata` serves that case, and the PDF fallbacks in `model.legislation.pdf` build on
it. A parser can convert any number of documents in turn. `Parser.parse` lists the steps it takes.

`drift.py` holds `Drift`, which records what the document contains that the model does not
understand. It is available as `Parser.drift`. Nothing in this package raises on unfamiliar
content. `xml.py` holds the helpers for reading elements, attributes and values, which every
other module shares.

Element names are dispatched through tables:

* `provisions.STRUCTURAL_KINDS` maps the structural elements to the kind of provision they
  become. `provisions.PARA_WRAPPERS` names the wrappers that hold the content of a provision, and
  `provisions.CLASS_CONTAINERS` the class containers.
* `InlineParser.handlers` maps the inline elements to the methods that convert them.
* `BlockParser.handlers` does the same for blocks. These are paragraphs, lists, tables, figures,
  images, forms, formulae, key lists, wrappers that are replaced by their content, quoted
  amendments, and `blocks.TAGGED_BLOCKS`, the named elements of the front matter, signatures and
  notes.

The handler tables are built when the converter is created. An element in none of them is
converted to a fallback node and reported to drift. A top-level element becomes a provision of
kind `OTHER`.

The content of a provision is its blocks and its child provisions in document order. Text can
follow child provisions (the words that close a list of paragraphs), and a quoted amendment mixes
text and provisions. The two are therefore kept in one list, not two.

The modules depend on each other as follows:

* `parser` uses every layer module and creates the layers.
* A layer reaches the others through the `Parser` it is given. Quoted amendments contain
  provisions, and provisions contain text, so `provisions` and `blocks` call each other this way.
  The layer modules import `parser` only for type checking.
* `blocks` also reads the element tables of `provisions`.
* Every module uses `xml`, and reports to `drift` through the parser.
"""

from model.clml.drift import Drift
from model.clml.parser import Parser

__all__ = ["Drift", "Parser"]
