"""Explanatory notes, memoranda and policy notes of legislation, and their selection.

"Explanatory notes" is the umbrella term for the explanatory notes of an Act, the explanatory
memoranda of an instrument and the policy and executive notes of a Scottish instrument.

    explanatory_note.py   `ExplanatoryNote`: one explanatory note, as a tree of provisions plus its
                          links to the item, whatever form (XML, HTML, PDF) it was read from
    passages.py           `Passage`: the units of an explanatory note that are searched and
                          embedded as one record
    select.py             which of an item's documents are explanatory notes to fetch, and by
                          which route

An explanatory note is of the legislation as enacted. It is joined to the provisions of an item as
they were when the note was written, so a provision inserted later has no note.
"""
