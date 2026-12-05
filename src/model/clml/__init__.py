"""Conversion of the content of CLML (Crown Legislation Markup Language) documents into the model.

This package holds the layers that read what a CLML document contains, which an explanatory note
shares: its paragraphs, lists, tables, citations and footnotes are CLML too. What belongs to a
legislation document alone (its metadata block and the entry point that assembles a `Legislation`)
is in `model.legislation.clml`.

A CLML document has a metadata block, a class container that holds the structural tree, and
blocks outside the tree that the tree refers to by id. Each part of the content is converted by
one class, in its own module:

    Module          Class             Reads                          Produces
    --------------  ----------------  -----------------------------  ------------------------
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

`reader.py` holds `Reader`, which creates one converter for each layer and keeps them as its
attributes `provisions`, `blocks`, `inline` and `annotations`. The layers reach one another
through the reader. It also holds the state of the document being converted: the work id, the
root extent, the `Versions` index, the versions being resolved and the references to notes met so
far. `Reader.reset` sets it for a new document, and a reader can convert any number of documents
in turn. Whatever converts a whole document subclasses `Reader` or creates one: `Parser` in
`model.legislation.clml` for legislation, and the explanatory note converter for the blocks and
inline runs of a note.

`provisions` is in this package, not with the legislation assembly, because a quoted amendment
holds provisions: blocks and provisions call each other, so neither can be converted without the
other.

`drift.py` holds `Drift`, which records what the document contains that the model does not
understand. It is available as `Reader.drift`. Nothing in this package raises on unfamiliar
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

* `reader` uses every layer module and creates the layers.
* A layer reaches the others through the `Reader` it is given. Quoted amendments contain
  provisions, and provisions contain text, so `provisions` and `blocks` call each other this way.
  The layer modules import `reader` only for type checking.
* `blocks` also reads the element tables of `provisions`.
* Every module uses `xml`, and reports to `drift` through the reader.
* Nothing here imports `model.legislation.clml` or `model.explanatory_notes`.
"""

from model.clml.drift import Drift
from model.clml.reader import Reader

__all__ = ["Drift", "Reader"]
