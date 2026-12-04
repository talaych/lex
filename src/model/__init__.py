"""The legislation model, and the conversion of CLML and PDF sources into it.

Shared by the scraper (which builds and stores model instances) and the API (which serves them).
Depends only on `utils`.

The model describes one version of one item of legislation:

    legislation.py   `Legislation`: metadata (`LegislationMetadata`) plus the provision tree, and
                     the commentaries and footnotes the text refers to
    provision.py     `Provision`: a node of the tree (part, section, schedule, ...)
    content.py       the text inside provisions: inline runs and blocks
    effects.py       `Effect`: one provision of legislation changing another
    extent.py        `Extent`: the UK jurisdictions a provision is law in
    identity.py      `LegislationId`: canonical identity, including regnal-year forms
    registry.py      the document types and what each code means

Conversion into the model, by source:

    clml/            CLML (XML) into `Legislation`; the primary route
    pdf/             PDF into the body of a `Legislation`, for items with no CLML text

Output from the model:

    render/          plain text, Markdown and HTML from a `Legislation` or a `Provision`
"""
