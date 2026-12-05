"""Maintainer-facing scraper that copies legislation.gov.uk and builds the index from it.

The package is for those who maintain the index and is not part of the user-facing API. It
depends on `model`, `index` and `utils`, and `api` never imports it. It does not know how the index is
stored: it hands parsed models to `index.Index`.

Work flows through these stages. Bulk scraping and update scraping differ only in the first; the
rest is shared:

    discover     find the items to process and what is known about them from the feeds
    fetch        download each item's raw source (CLML, or its PDF if it has no CLML text)
    transcribe   decide how each PDF is read, and have a vision model transcribe those that need it
    parse        convert the raw source into the model and compare it with what was parsed before
    fetch explanatory notes
                 download each item's explanatory notes, memoranda and policy notes (XML, HTML or
                 PDF, as the site holds them), keeping a hash of each so that only what changed is
                 stored again
    parse explanatory notes
                 convert the explanatory notes into `ExplanatoryNote` models, linked to the
                 provisions of the item's own parsed model
    index        write the items whose parsed model the index does not hold as it is now, embedding
                 the texts that need it, in batches across items

Each stage reads and writes durable state, so a stage can run on its own, be interrupted and
resumed, and be repeated without effect. `Scraper.run` discovers first; then each worker thread
fetches an item and parses it straight away (an item with a PDF waits for the transcribe stage,
which is the only one that pays for a model), and anything still pending a parse is parsed last.
The explanatory notes stages follow, because an explanatory note is joined to the provisions of the
item it belongs to. An item's explanatory notes have their own state, failure count and lease
(`item.notes_*` and the `note` table), so an explanatory notes failure never demotes the item's
other stages. The explanatory notes fetch is driven by the notes that the item's metadata lists, by
the publication log of associated documents, which update discovery reads, and by an optional slow
sweep of the notes fetched longest ago.

The state is in two places:

* The raw store (`utils.blobs`) holds downloaded files, the transcripts of PDFs and the parsed
  model of each item (gzipped JSON, which the index stage and the API read), and the raw files and
  parsed models of its explanatory notes, all named by the hash of their content. A namespace of it,
  `pages`, caches the pages that a vision model has done. Only the latest of each is kept. The
  downloaded files are the source of truth; everything else can be rebuilt from them.
* The state database (`store.state`, Postgres) holds one record per item with the hashes and
  watermarks of each stage, what each index collection holds of each item, the discovery cursors,
  and a record of what each run changed.

What was parsed is compared with what was parsed before, and what was indexed with what is now
parsed, by fingerprints of the model (`model.fingerprint`). A fingerprint holds a hash of the
text and of the other data of every provision, and of the document's metadata, so the difference
between two says which provisions need re-embedding, which need only their data updated, and
which items are new. The raw bytes are only a cheap first check, because the same document can
serialise differently from one request to the next.

    config.py          settings, and the scope (types, years, items) of a run
    http.py            the rate-limited HTTP client for legislation.gov.uk, and the download of the
                       PDFs that an item's metadata lists
    feeds/             the Atom feeds: listings, the publication log, the type facets
    runner.py          `Runner`, the machinery that runs a stage (the run, the pool of worker
                       threads, the failure records), which the stages derive from
    legislation/       the stages of an item's legislation text: the work on one item (`fetch`,
                       `transcribe`, `parse`), the vision model client (`vision`), and
                       `LegislationStages`, which runs them (`stages`)
    explanatory_notes/ the stages of an item's explanatory notes: the work on one item (`fetch`,
                       `parse`), and `ExplanatoryNoteStages`, which runs them (`stages`)
    source.py          an item's stored files: its CLML metadata, its transcript and its parsed
                       model, and the markers of its explanatory notes
    report.py          what a run did to each item, and the counts for the run
    store/             the state database (`State`, made of the parts for each area, and its
                       records and schema); the raw store is `utils.blobs`
    scraper.py         `Scraper`, which derives from both areas' stages, and adds discovery and
                       `run`
    cli.py             the command line
"""
