"""Reading the text layer of a PDF, for any kind of document.

Nothing here knows what the document is. The modules work on pages of lines of segments:

    extract.py    pages and lines from the PDF's text layer (`read_pages`), and the thresholds
                  that say whether a PDF has a text layer
    furniture.py  page numbers and running headers and footers, told by their repetition
    lines.py      joining the lines of a paragraph, and telling the lines of a table

The legislation conversion (`model.legislation.pdf`) and the explanatory note conversion
(`model.explanatory_notes.pdf`) both build on this package and do not depend on each other.
"""
