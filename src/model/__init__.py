"""The legislation model, and the conversion of CLML and PDF sources into it.

The model is shared by the scraper, which builds and stores model instances, and the API, which
serves them. It depends only on `utils`.

The model describes one version of one item of legislation. These modules define it:

    legislation/     `Legislation`: metadata (`LegislationMetadata`) plus the provision tree, and
                     the commentaries, footnotes and margin notes the text refers to
    provision.py     `Provision`: a node of the tree (part, section, schedule, ...)
    content.py       the text inside provisions: inline runs and blocks
    effects.py       `Effect`: one provision of legislation changing another
    extent.py        `Extent`: the UK jurisdictions a provision is law in
    identity.py      `LegislationId`: canonical identity, in calendar, regnal or named form
    registry.py      the document types and what each code means
    fingerprint.py   `Fingerprint`: a summary of a document that says what changed between two
                     versions of it, and `diff`, which compares two

The explanatory notes that accompany an item are modelled apart from it:

    explanatory_notes/  `ExplanatoryNote`: an explanatory note, memorandum or policy note of an
                     item, as a tree of provisions with its links to the item's provisions; its
                     `Passage`s, the units that are searched; and the choice of an item's
                     explanatory notes to fetch

These packages convert a source into the model:

    legislation/clml/ CLML (XML) into a `Legislation`, which is the primary route
    legislation/pdf/  PDF into the body of a `Legislation`, for items with no CLML text

Two packages read their sources without knowing what the document is. Both legislation and
explanatory notes use them:

    clml/            the content of a CLML document: provisions, blocks, inline runs, annotations
                     and the drift report
    pdf/             pages of lines of segments, page furniture, joined lines and table rows

The model is rendered for reading by:

    render/          plain text, Markdown and HTML from a `Legislation`, an `ExplanatoryNote` or a
                     `Provision`
"""
