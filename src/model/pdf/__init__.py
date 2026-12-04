"""Fallback conversion of a PDF into the body of a legislation document.

This is for items that have no CLML text. A PDF supplies only the text. The metadata always
comes from the item's CLML metadata (`model.clml.Parser.parse_metadata`), which exists even when
the item has no CLML text. A fallback takes that metadata and fills in the body:

    pdf bytes --extract--> pages of lines --structure--> provisions --build--> Legislation

    extract.py     pages and lines from the PDF, from its text layer or by OCR
    structure.py   page furniture removed, lines joined, headings and numbered provisions inferred
    build.py       assembles a `Legislation` from metadata plus provisions
    select.py      chooses which of an item's PDFs to use

The two fallbacks differ only in extraction: one reads the text layer, the other uses OCR.

The result is a limited copy. Provisions carry text, numbers and headings, but not extent, dates,
status or annotations. `source.kind` records that the body came from a PDF, so consumers can
tell.

Deciding which fallback applies to an item, fetching the PDF, and replacing a fallback when CLML
text later appears are the scraper's concern. Everything here works on bytes and models.

The functions in this package are interfaces only: each raises `NotImplementedError`.
"""
