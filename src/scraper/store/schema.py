"""The schema of the state database, as an ordered list of migrations.

`State.migrate` applies the migrations that the database has not yet had, in order, and records
each in `schema_version`. A change to the schema is a new entry at the end of `MIGRATIONS`; an
entry that has been released is never edited.

    item      one row per item, keyed by its canonical path; the columns are the fields of
              `ItemRecord`, plus the lease (`claimed_until`) and bookkeeping that is not part of
              the record (`parsed_at`, `fingerprint_digest`); the table keeps free
              space in its pages so that taking and releasing a lease is a cheap in-page update
    alias     an id that redirects to another, so that it resolves to the canonical item
    indexed   what an index target holds of an item (`IndexedRecord`)
    cursor    named discovery cursors
    snapshot  the one stored snapshot of the site's types
    run       one row per run, with its mode, scope, counts and the work the index stage did
    change    what a run did to an item
    note      one row per explanatory note document of an item (`ExplanatoryNoteRecord`)
    notes_indexed  what an explanatory notes index target holds of an item's notes
                   (`ExplanatoryNotesIndexedRecord`): the item's `notes_parsed_key` that it was
                   written for, and the embedding spec
    retired   stored files that a stage replaced while an index target may still point at them,
              kept until every target of their area holds the item as it now is

The explanatory notes of an item have their own state, so that a failing or slow explanatory notes
fetch never touches the item's legislation stages: columns of `item` that start `notes_` (what the
list of notes in the metadata is, what was fetched and when, what was parsed, a failure count, and
a lease of their own), and the `note` table for the documents.

An item's identity is kept as its parts (`type`, `year`, `number`) as well as its path, so that
the id is rebuilt from them and not by parsing the path. `year` is the id's year, as text, and may
be a regnal year; `listing_year` is the year of the listing feed the item was found under, or the
id's calendar year, and is null for an item with neither. `fingerprint_digest` is
`Fingerprint.digest`, kept beside the compressed fingerprint so that whether an index target is
current is a comparison of short strings.
"""

from __future__ import annotations

MIGRATIONS: tuple[str, ...] = (
    """
    CREATE TABLE item (
        path text PRIMARY KEY,
        type text NOT NULL,
        year text NOT NULL,
        number text NOT NULL,
        listing_year integer,
        discovered_at timestamptz NOT NULL,
        listing_updated timestamptz,
        version_hint text,
        stale boolean NOT NULL DEFAULT true,
        fetched_at timestamptz,
        xml_hash text,
        pdf_hash text,
        source_hash text,
        pdf_marker text,
        dc_modified date,
        version_label text,
        parsed_hash text,
        parsed_with text,
        parsed_source text,
        model_hash text,
        fingerprint bytea,
        fingerprint_digest text,
        parsed_at timestamptz,
        failures integer NOT NULL DEFAULT 0,
        last_error text,
        claimed_until timestamptz
    ) WITH (fillfactor = 80);

    -- The claim queries pick the least-failed, then the oldest, of the items a stage has to do.
    CREATE INDEX item_fetch_pending ON item (failures, discovered_at, path) WHERE stale;
    CREATE INDEX item_parse_pending ON item (failures, fetched_at, path)
        WHERE source_hash IS NOT NULL;
    CREATE INDEX item_index_pending ON item (failures, parsed_at, path)
        WHERE model_hash IS NOT NULL;

    CREATE TABLE alias (
        alias text PRIMARY KEY,
        canonical text NOT NULL
    );

    CREATE TABLE indexed (
        path text NOT NULL REFERENCES item (path) ON DELETE CASCADE,
        target text NOT NULL,
        fingerprint bytea NOT NULL,
        digest text NOT NULL,
        spec text NOT NULL,
        indexed_at timestamptz NOT NULL,
        PRIMARY KEY (path, target)
    );

    CREATE TABLE cursor (
        name text PRIMARY KEY,
        value text NOT NULL,
        updated_at timestamptz NOT NULL DEFAULT now()
    );

    CREATE TABLE snapshot (
        id boolean PRIMARY KEY DEFAULT true CHECK (id),
        data json NOT NULL,
        saved_at timestamptz NOT NULL DEFAULT now()
    );

    CREATE TABLE run (
        id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
        mode text,
        scope jsonb NOT NULL,
        started_at timestamptz NOT NULL DEFAULT now(),
        finished_at timestamptz,
        counts jsonb,
        provisions_to_embed integer,
        parsed_from_pdf integer,
        unknown_types text[]
    );

    CREATE TABLE change (
        id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
        run_id bigint NOT NULL REFERENCES run (id) ON DELETE CASCADE,
        path text NOT NULL,
        kind text NOT NULL,
        delta jsonb,
        source_before text,
        source_after text,
        note text
    );
    CREATE INDEX change_run ON change (run_id);
    """,
    """
    ALTER TABLE run
        ADD COLUMN indexed integer,
        ADD COLUMN records_embedded integer,
        ADD COLUMN tokens_embedded bigint;
    """,
    """
    ALTER TABLE indexed ADD COLUMN model_hash text;
    """,
    """
    ALTER TABLE item
        ADD COLUMN transcript_hash text,
        ADD COLUMN transcribed_hash text,
        ADD COLUMN transcribed_with text;
    ALTER TABLE run
        ADD COLUMN transcribed integer,
        ADD COLUMN transcribed_pages integer;
    CREATE INDEX item_transcribe_pending ON item (failures, fetched_at, path)
        WHERE pdf_hash IS NOT NULL;
    """,
    """
    ALTER TABLE item ADD COLUMN transcribed_by text;
    """,
    """
    -- `notes_marker` is a digest of the notes that the metadata lists, empty if it lists none, and
    -- null if it has not been worked out; `notes_fetched_marker` is the marker at the last fetch.
    -- `notes_hash` names the content of all the item's note documents. `notes_parsed_key` is what
    -- the last parse was of: the notes, the item's parsed model and the notes parse version.
    ALTER TABLE item
        ADD COLUMN notes_marker text,
        ADD COLUMN notes_fetched_marker text,
        ADD COLUMN notes_stale boolean NOT NULL DEFAULT false,
        ADD COLUMN notes_fetched_at timestamptz,
        ADD COLUMN notes_hash text,
        ADD COLUMN notes_parsed_key text,
        ADD COLUMN notes_parsed_at timestamptz,
        ADD COLUMN notes_failures integer NOT NULL DEFAULT 0,
        ADD COLUMN notes_error text,
        ADD COLUMN notes_claimed_until timestamptz;

    CREATE INDEX item_notes_fetch_pending ON item (notes_failures, notes_fetched_at NULLS FIRST, path)
        WHERE xml_hash IS NOT NULL AND (
            notes_stale OR coalesce(notes_marker, '?') IS DISTINCT FROM
                coalesce(notes_fetched_marker, ''));
    CREATE INDEX item_notes_parse_pending ON item (notes_failures, notes_fetched_at, path)
        WHERE notes_hash IS NOT NULL AND model_hash IS NOT NULL;

    CREATE TABLE note (
        path text NOT NULL REFERENCES item (path) ON DELETE CASCADE,
        uri text NOT NULL,
        form text NOT NULL,
        kind text NOT NULL,
        title text,
        date date,
        fallback boolean NOT NULL DEFAULT false,
        marker text,
        hash text NOT NULL,
        urls text[] NOT NULL,
        raw_hashes text[] NOT NULL,
        has_text boolean NOT NULL DEFAULT false,
        model_hash text,
        fetched_at timestamptz NOT NULL,
        PRIMARY KEY (path, uri)
    );

    CREATE TABLE notes_indexed (
        path text NOT NULL REFERENCES item (path) ON DELETE CASCADE,
        target text NOT NULL,
        digest text NOT NULL,
        spec text NOT NULL,
        indexed_at timestamptz NOT NULL,
        PRIMARY KEY (path, target)
    );

    ALTER TABLE run
        ADD COLUMN notes_fetched integer,
        ADD COLUMN notes_parsed integer,
        ADD COLUMN notes_removed integer,
        ADD COLUMN notes_planned integer;
    """,
    """
    ALTER TABLE run
        ADD COLUMN notes_indexed integer,
        ADD COLUMN notes_records_embedded integer,
        ADD COLUMN notes_tokens_embedded bigint;
    """,
    """
    -- The items whose parse is pending because their source or transcript is not the one that was
    -- parsed, which are few next to the items that have been parsed: a claim reads this index and
    -- not the whole of `item_parse_pending`.
    CREATE INDEX IF NOT EXISTS item_parse_unparsed ON item (failures, fetched_at, path)
        WHERE source_hash IS NOT NULL AND (pdf_hash IS NULL OR transcribed_hash = pdf_hash)
            AND parsed_hash IS DISTINCT FROM source_hash;
    """,
    """
    -- `area` is 'legislation' for the item's raw files, transcript and parsed model, or 'notes'
    -- for the files and models of its explanatory notes.
    CREATE TABLE retired (
        path text NOT NULL REFERENCES item (path) ON DELETE CASCADE,
        area text NOT NULL,
        digest text NOT NULL,
        retired_at timestamptz NOT NULL DEFAULT now(),
        PRIMARY KEY (path, area, digest)
    );
    """,
    """
    -- The claims of the transcribe and index stages find what is pending without walking the items
    -- in claim order. The items whose PDF is new or changed are few next to those that have been
    -- transcribed, so a claim reads this index. The index stage lists the items that a target does
    -- not hold as a set, from `item_index_candidates`, which has the columns of the item that the
    -- test and the order need so that the item rows are not read, and `indexed_current`, which has
    -- the columns of what a target holds that the test needs. No claim reads `item_index_pending`,
    -- so it is dropped.
    CREATE INDEX IF NOT EXISTS item_transcribe_new ON item (failures, fetched_at, path)
        WHERE pdf_hash IS NOT NULL AND transcribed_hash IS DISTINCT FROM pdf_hash;
    CREATE INDEX IF NOT EXISTS item_index_candidates ON item (path)
        INCLUDE (failures, parsed_at, type, listing_year, model_hash, fingerprint_digest)
        WHERE model_hash IS NOT NULL;
    CREATE INDEX IF NOT EXISTS indexed_current ON indexed (target, path)
        INCLUDE (spec, digest, model_hash);
    DROP INDEX IF EXISTS item_index_pending;
    """,
)
