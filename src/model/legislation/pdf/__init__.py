"""Fallback conversion of a PDF into the body of a legislation document.

This is for items that have no CLML text. A PDF supplies only the text. The metadata always
comes from the item's CLML metadata (`model.legislation.clml.Parser.parse_metadata`), which exists
even when the item has no CLML text. A fallback takes that metadata and fills in the body. There are
two ways to read the PDF, and both end in the same rules for structure:

    PDF bytes --read_pages--> pages of lines --layout--> chunks --structure--> provisions
    PDF page images --Transcriber--> transcript --transcript--> chunks --structure--> provisions

    layout.py      page furniture, margin notes and footnotes taken out; lines gathered into chunks
    transcript.py  the prompt for a vision model and the reading of its transcript into chunks
    chunks.py      the `Chunk`, the block of text that both readings produce
    bounds.py      the item's own chunks, cut from the run of pages of a bound volume
    labels.py      numbering labels (`1.`, `(a)`, `Article 1`)
    structure.py   provisions inferred from chunks
    notes.py       the explanatory note and earlier-orders note taken out of the chunks first
    ids.py         the CLML ids and URIs of the provisions, made from their numbers
    route.py       which of the two readings to use, by `TranscriptionPolicy`
    build.py       assembles a `Legislation` from metadata plus provisions
    select.py      chooses which of an item's PDFs to use

Reading the text layer into pages of lines, and recognising page furniture, are generic and live in
`model.pdf`; the modules here start from its pages.

The result is a limited copy. Provisions carry text, numbers, headings and the page they start
on, but not extent, dates, status or annotations. An instrument's explanatory note and its note as
to earlier commencement orders are top-level provisions of their own kind, as in CLML.
`source.kind` records how the body was read, so consumers can tell, and `SourceKind.supersedes`
says which of two bodies of one item is kept.

Fetching the PDF, calling a vision model, storing the PDF and the transcript, and replacing a
fallback when CLML text later appears are the scraper's concern (`scraper.legislation.transcribe`).
Everything here works on bytes and models.
"""
