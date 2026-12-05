"""Durable storage for the scraper.

    raw.py     the raw store: downloaded files and parsed models, named by content hash
    state.py   the state database (Postgres): items, what each index target holds, cursors, runs
               and changes
    schema.py  the state database's schema, as a list of migrations that `State.migrate` applies

The raw store and the state database are kept apart because they scale differently. The raw store is large and written once,
and the state is small and updated constantly. A file is written to the raw store before the state
row that refers to it is committed, and a superseded file is deleted after, so a crash leaves at
worst an unreferenced file or a file to fetch again, never a record that points at nothing.
"""
