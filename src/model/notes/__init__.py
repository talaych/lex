"""Explanatory notes, memoranda and policy notes of legislation, and their selection.

    note.py       `Note`: one note, as a tree of provisions plus its links to the item, whatever
                  form (XML, HTML, PDF) it was read from
    passages.py   `Passage`: the units of a note that are searched and embedded as one record
    select.py     which of an item's documents are notes to fetch, and by which route

A note is of the legislation as enacted. It is joined to the provisions of an item as they were
when the note was written, so a provision inserted later has no note.
"""
