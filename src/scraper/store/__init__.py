"""Durable storage for the scraper: the state database.

    state.py              `State`, the state database (Postgres), made of the parts below, with
                          discovery, the cursors, the snapshot and the runs; it re-exports the
                          records
    base.py               `StateBase`: the connection pool, the migration and the lease that a stage
                          takes on the rows it claims
    legislation.py        `LegislationState`: the fetch, transcribe, parse and index stages of an
                          item's legislation, and what each index target holds of it
    explanatory_notes.py  `ExplanatoryNoteState`: the stages of an item's explanatory notes
    records.py            the records that the methods take and return (`ItemRecord`,
                          `ExplanatoryNoteRecord`, `IndexedRecord`,
                          `ExplanatoryNotesIndexedRecord`) and what builds them from a row
    schema.py             the state database's schema, as a list of migrations that `State.migrate`
                          applies

`legislation` and `explanatory_notes` do not import each other, nor `state`; `base` and `records`
import neither. The raw store, which holds the downloaded files and the parsed models named by
content hash, is `utils.blobs`. It is kept apart from the state database because they scale
differently: the raw store is large and written once, and the state is small and updated
constantly. A file is written to the raw store before the state row that refers to it is
committed, and a superseded file is deleted after, so a crash leaves at worst an unreferenced file
or a file to fetch again, never a record that points at nothing. While an index target may still
point at a superseded file, it is listed in `retired` instead, and deleted once every target holds
the item as it now is.
"""
