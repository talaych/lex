"""Fallback conversion of a PDF into the body of a legislation document, for items with no CLML
text.

A PDF supplies only the text. The metadata always comes from the item's CLML metadata
(`model.clml.parse_metadata`), which exists even when the item has no CLML text, so a fallback
takes that metadata and fills in the body:

    pdf bytes --extract--> pages of lines --structure--> provisions --build--> Legislation

    extract.py     pages and lines from the PDF: from its text layer, or by OCR
    structure.py   page furniture removed, lines joined, headings and numbered provisions inferred
    build.py       assembles a `Legislation` from metadata plus provisions
    select.py      chooses which of an item's PDFs to use

The two fallbacks differ only in extraction. The result is a limited copy: provisions carry text,
numbers and headings, but not extent, dates, status or annotations, and `source.kind` records
that the body came from a PDF so consumers can tell. Deciding which fallback applies to an item,
fetching the PDF, and replacing a fallback when CLML text later appears are the scraper's
concern; everything here works on bytes and models.
"""
