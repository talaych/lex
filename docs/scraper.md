## The scraper

The `scraper` package is for maintaining the index. It copies legislation.gov.uk into a raw store, converts what it copies into the legislation model, and hands parsed models to the index. It imports `model`, `index` and `utils`; `api` never imports it, and it does not know how the index is stored. The feeds it reads are described in `feeds.md`, the markup in `working_notes/clml.md`, and the index it writes in `index.md`.

Everything is a **stage** that reads and writes durable state, so any stage can run alone, be interrupted and resumed, and be repeated without effect. Bulk scraping and update scraping differ only in discovery; the rest is shared.

The diagram below shows the overall flow. Its source and the commands that regenerate it are in `diagrams/src/`.

![The scraper's data pipeline](diagrams/pipeline.png)

### Stages

| Command | What it does | Reads | Writes |
|---|---|---|---|
| `discover` | finds the items in scope and marks those that need fetching | listing feeds or publication logs; the type snapshot | `item` rows (new, or `stale`), cursors |
| `fetch` | downloads each marked item: its CLML, and its PDF if the CLML has no text | `{path}/data.xml`, the PDF named by the metadata | raw store (XML, PDF), `item`, `alias` |
| `transcribe` | decides how each PDF is read, and has a vision model transcribe those that need it | raw PDF, the item's CLML metadata, the model | raw store (transcript), page cache |
| `parse` | converts the raw source into a `Legislation`, fingerprints it and compares it with the last fingerprint | raw XML, PDF, transcript | raw store (parsed model, gzipped JSON), `item` (fingerprint), `change` |
| `fetch-explanatory-notes` | downloads the notes, memoranda and policy notes that the metadata lists | the notes' own URLs | raw store, `note`, `item.notes_*` |
| `parse-explanatory-notes` | converts them into `ExplanatoryNote` models linked to the item's provisions | raw notes, the item's parsed model | raw store, `note`, `item.notes_parsed_key` |
| `index` | writes the items whose parsed model the provisions collection does not hold as it is | parsed models | Qdrant, `indexed` |
| `index-explanatory-notes` | the same for the notes collection | parsed notes and models | Qdrant, `notes_indexed` |
| `run` | `discover`, then each worker fetches and parses an item at once; then `transcribe`, `parse` of what waits, the notes stages, and with `--index` both index stages | all of the above | all of the above |

Maintenance commands:

| Command | What it does |
|---|---|
| `migrate` | creates the state database's schema or brings it up to date (see *State*) |
| `snapshot` | takes a new snapshot of the site's types and years from the type facets, replacing the stored one |
| `publish [--explanatory-notes] [--force]` | points the API's alias at the collection of the current embedding spec, once nothing is pending in it (exit 1 if items are pending, unless `--force`) |

Every command prints the counts of its run. `python -m scraper <command> --help` lists the options. Stage commands and `run` take the scope (below) and `--limit N`; `--dry-run` (`transcribe`, the notes stages, the index stages) counts what would be done and writes nothing; `fetch` takes `--refresh-pdf`; `transcribe` takes `--redo`; `fetch-explanatory-notes` takes `--older-than DAYS`; the index stages and `run` take `--no-dense`.

In `run`, an item that has a PDF is fetched but not parsed until the transcribe stage has decided how its PDF is read; the transcribe stage is the only one that spends money on a model. The notes stages come after the items, because a note is linked to the provisions of the item's parsed model, and the notes index comes last for the same reason. `run` leaves the index stages out unless `--index` is given.

### Modes

`discover` and `run` take `--mode`:

| Mode | Marks for fetching | Use it for |
|---|---|---|
| `full` (default) | every item in scope that the listings name | the first load of a scope, and an occasional sweep. It fetches every item again, and the hashes decide whether anything changed |
| `listing` | items that are new, or whose listing `<updated>` differs from the stored one | a second pass over a scope that a first pass did not finish (it does not refetch what was fetched), and a cheaper periodic refresh. It can miss a change that does not move `<updated>` |
| `update` | the items that the publication log names as published since the cursor | routine updates |

Points that matter in use:

- The fetch stage claims every item that is marked, whatever mode marked it. An interrupted pass is resumed with `fetch` (or `run` in `listing` mode), not by discovering again in `full` mode, which marks the whole scope once more.
- Listing walks go through the feed of each type and year in the snapshot. Nothing is kept of a walk that is interrupted, so it starts again; the marks it made stand. A type that the site lists and the registry does not know is reported and skipped.
- The listing's `<updated>` is stored only together with the mark to fetch, so a stored value that differs from the site's always has a fetch behind it. The version date is not a trigger: editorial updates happen without a new version.
- `update` reads the publication log from its cursor less `LEX_UPDATE_LOOKBACK_DAYS` (7), which lets late-surfacing entries in. The cursor is kept for each scope and moves to the time the pass began, after the pass has finished. A log is ordered by time, so `update` refuses a range of years. It marks items of the types in scope whose event is a publication in English. The log starts in July 2023, so it cannot fill a gap older than that; use a listing walk.
- The same pass reads the log of associated documents, with a cursor of its own. An event that concerns an item's explanatory notes (a publication or a withdrawal) marks the item for a fetch and its notes for a notes fetch, which finds what changed by content hash.
- A listing walk sets both cursors of its scope if they are not set, so that the first `update` after a bulk load reads the logs from before the load. A walk of another scope does not.
- `--ids` marks the named items directly, without reading any feed.

### Scope

A run covers a **scope**, given by `--types ukpga,uksi`, `--years 1988` or `--years 1988-2000`, `--ids ukpga/2018/12,...` and `--include-eu`. An unset field does not restrict.

- Types are the registry's codes (see `legislation.md`). A code that is not in the registry, or is not legislation (an impact assessment), is out of scope. EU-derived types are out of scope unless `--include-eu` is given.
- Years are those of the listing feeds, which for a regnal-form Act is the calendar year of the Act, so they are applied to the listing and not to the id. An item with no year (a treaty) is in scope unless a year limit is set. `listing_year` on the item row holds the year it was found under.
- `ids` stands alone: only those items, whatever else is set.
- The scope's **key** is the first 12 hex characters of the SHA-256 of its types, years, `include_eu` and ids. The discovery cursors are kept for each key, so an `update` pass covers what that scope's own passes have read.

Settings that do not change between runs come from the environment, as `LEX_` and the field's name in capitals (`LEX_WORKERS`). The Postgres DSN and the raw store are required.

| Variable | Default | Meaning |
|---|---|---|
| `LEX_DATABASE_DSN` | required | the Postgres connection string |
| `LEX_RAW_STORE` | required | a directory, or `az://account/container` (reached with the default Azure credentials, or `AZURE_STORAGE_CONNECTION_STRING` if set) |
| `LEX_WORKERS` | 16 | threads that fetch, parse or index at once |
| `LEX_REQUESTS_PER_SECOND` | 4 | the most requests a second across all threads (the site allows 5) |
| `LEX_MAX_RETRIES`, `LEX_BACKOFF_SECONDS`, `LEX_TIMEOUT_SECONDS` | 4, 2, 120 | retries per request, the first retry delay (later ones double), request timeout |
| `LEX_RESULTS_COUNT` | 1000 | entries requested per listing page (a smaller value helps when the site answers large pages with errors) |
| `LEX_UPDATE_LOOKBACK_DAYS` | 7 | the floor under the publication-log cursor |
| `LEX_BASE_URL`, `LEX_USER_AGENT` | the site, `lex-scraper` | |
| `LEX_TRANSCRIPTION_POLICY` | `all_scanned` | how readily a vision model reads a PDF (see *PDFs*) |
| `LEX_QDRANT_URL`, `LEX_QDRANT_API_KEY` | local, none | where the index stages write |
| `LEX_INDEX_NAME`, `LEX_AUXILIARY_INDEX_NAME` | `lex_provisions`, `lex_auxiliary` | the aliases of the two collections |
| `LEX_EMBEDDING_CACHE` | none | a directory that keeps embedded vectors by text hash |
| `LEX_VISION_*` | | the vision model's deployment, effort, resolution, workers, fallback model and retries (`VisionSettings`) |

Dense vectors need `AZURE_OPENAI_ENDPOINT` and `AZURE_OPENAI_API_KEY`, as `index.md` says; the vision model uses them too unless `AZURE_OPENAI_PDF_ENDPOINT` and `AZURE_OPENAI_PDF_API_KEY` are set. Without a vision model, a PDF that needs one fails in the transcribe stage and stays pending.

### State

The state is in Postgres, so that several workers, in threads or processes, can share it. `python -m scraper migrate` applies the migrations in `store/schema.py` that the database has not had, in order, under an advisory lock; a released migration is never edited.

| Table | Holds |
|---|---|
| `item` | one row per item, keyed by canonical path: its identity and listing year; what discovery saw (`listing_updated`, `version_hint`); the hashes of each stage (`xml_hash`, `pdf_hash`, `transcript_hash`, `source_hash`, `parsed_hash`, `model_hash`); the parse version and parsed source kind; the compressed fingerprint and its digest; a failure count and last error; a lease; and the `notes_*` columns of the explanatory notes track |
| `alias` | an id that redirects to another (a regnal-year path, an item filed under another type), so that it resolves to the canonical item |
| `indexed` | for each item and index target, the fingerprint token, parsed model and embedding spec the target was written for |
| `note` | one row per explanatory note document of an item: form, kind, marker, content hash, the raw files and the parsed model |
| `notes_indexed` | for each item and notes target, the notes parse key and spec the target was written for |
| `cursor` | named discovery cursors: `publication-log/<scope key>` and `notes-log/<scope key>` |
| `snapshot` | the one stored snapshot of the site's types and the years each has |
| `run`, `change` | one row per run (mode, scope, counts, the work of each stage), and what each run did to each item, with the delta of provisions |
| `retired` | stored files that a stage replaced while an index target may still point at them |

**Pending is a comparison, not a queue.** A stage is pending on an item when two stored values differ, so an interrupted stage leaves the item pending and nothing to repair:

| Stage | An item is pending when |
|---|---|
| fetch | `stale` is set: new, named by discovery, or its last fetch failed |
| transcribe | it has a PDF whose route was not decided for this PDF under this policy |
| parse | `source_hash` differs from `parsed_hash`, or `parsed_with` is not `PARSE_VERSION`; a PDF item waits for transcribe |
| index | the target has no row for it with the item's current fingerprint token, parsed model and spec |
| fetch notes | `notes_stale` is set, or the marker of the notes that the metadata lists differs from the one at the last notes fetch |
| parse notes | it has a parsed model and `notes_parsed_key` (notes hash, model hash, notes parse version) is not current |
| index notes | its notes are parsed as now and the notes target does not hold that key for the spec |

**Claiming.** A stage takes batches of pending items in one statement that picks and leases the rows (`FOR UPDATE SKIP LOCKED`, then `claimed_until = now() + lease`), so concurrent claimers skip each other's rows. A lease lasts an hour; one that runs out (a worker died) makes the item claimable again. Claims are ordered by failure count, then by age, so an item that keeps failing goes to the back. A batch is 8 items per worker, at least 480, so that waiting for a claim is small next to the work. The notes stages have their own lease and failure count (`notes_claimed_until`, `notes_failures`), so a failing notes fetch never demotes the item's other stages and is not blocked by them.

**Parse versions.** `PARSE_VERSION` (in `legislation/parse.py`) names the conversion. It is raised whenever a change to the model or the parser can alter the output; every item parsed with another value is then pending a parse, with no refetch. A change to what a fingerprint covers is `FINGERPRINT_VERSION`, and `diff` treats an older fingerprint as entirely changed. The notes parse has its own `EXPLANATORY_NOTES_PARSE_VERSION`, and the index its `BUILD_VERSION` (which is part of the token that an `indexed` row stores, so raising it makes every item pending in the same collection once).

### Raw store

The raw store (`utils.blobs`) is a directory or an Azure blob container of immutable, content-addressed files, named by the SHA-256 of their content (`<first two hex>/<hash>`). Writing is idempotent and a reader can hold a file while a newer one is written. It holds:

- the CLML of each item (for an item with no text, the metadata-only document) and, for such an item, its PDF;
- the transcript of a PDF, gzipped JSON, with the identity of the model, effort and prompt that made it;
- the parsed model of each item, gzipped JSON, which the index stages and the API read, so nothing is parsed again after the parse stage;
- the raw files and parsed models of an item's explanatory notes;
- a namespace, `pages`, that caches the pages a vision model has done, under keys made of the page image and the model's identity.

Only the latest of each is kept. A file is written before the state row that refers to it is committed and a superseded file is deleted after, so a crash leaves at worst an unreferenced file or a file to fetch again, never a row that points at nothing. While an index target may still point at a superseded file (a reader follows a record to its parsed model and on to the raw files), the file is listed in `retired` and deleted once the index stage has written the item as it now is; if no target holds the item it is deleted at once. The downloaded files are the source of truth; everything else can be rebuilt from them.

### Change detection

Two levels decide what a run did.

- **Raw hash.** The fetch stage stores the response under its hash and compares it with the stored one. If the XML and PDF hashes are unchanged the item is `unchanged` and nothing is parsed. The hash is only a cheap first check: the same document can serialise differently from one request to the next (the attribute order of an element, import timestamps), so a changed hash proves nothing.
- **Model fingerprint** (`model.fingerprint`). The parse stage builds the model and fingerprints it: a hash of each provision's text, a hash of the rest of its data (number, extent, dates, status, commentary references, structure), and a hash of the metadata, with the fetch's own volatile fields left out. It compares that with the stored fingerprint. A new raw hash with the same fingerprint is `unchanged`.

The comparison is a `Delta`: `added`, `removed`, `text_changed` and `data_changed` provision keys, and whether the metadata changed. Only `added` and `text_changed` provisions need embedding (`to_embed`); the rest are rewritten into the index without a new vector. The run records this as a `ChangeKind` for each item (`report.py`), counted in the run's report and stored in `change` unless unchanged:

| Kind | Meaning |
|---|---|
| `new` | parsed for the first time; the delta covers the whole item |
| `changed` | parsed again, and the delta is not empty |
| `unchanged` | fetched or parsed again, and the fingerprint is the same |
| `upgraded` | the source went from a PDF to CLML; the delta covers the whole item |
| `failed` | a stage failed on the item, which stays pending |
| `known` | a stage failed on the item as the register of known failures says it does |
| `gone` | the site has no legislation at the item's address (a 404, or a document that is not legislation) |

The kinds are for reporting. The stages decide what to do from stored hashes and fingerprints, never from these records.

### Fetch

An item is fetched with one request, `{path}/data.xml`, which answers with the latest revised version and whose metadata lists the item's versions and associated documents. Redirects are followed, each hop through the rate limiter; the canonical id is read from the document, and a requested id that differs from it is recorded as an alias (any item filed under the alias is removed). The response is classified before anything is stored, because the site answers a success status for documents that are not legislation text: CLML with text is the source; CLML with metadata only means the item exists as a PDF, so the PDF is fetched too (`choose_pdf` picks it from the metadata); another root element, an HTML error page or a 404 stores nothing (`gone`). The XML and PDF are stored only after both have been fetched. A PDF is downloaded again only if its metadata marker (address, date, size) changed, unless `--refresh-pdf` is given. The metadata also gives the marker of the explanatory notes it lists, at no request.

### PDFs

An item with no CLML text is converted from its PDF, a limited copy (text, numbers, headings and pages, but no extent, dates, status or annotations). The conversions are in `model.legislation.pdf`; the scraper decides which to use and pays for the model.

- **Routing** (`transcribe`). `choose_route` reads the first pages of the PDF and chooses the text layer or a vision model: a model for a PDF with no usable text layer, or whose text does not match the item's title. With `all_scanned` (the default) it is also used for every scanned PDF, whatever recognition layer it carries; with `only_unusable_text` the text layer is used whenever it belongs to the item. The decision is made again when the PDF or the policy changes, and not when the model or prompt does, which would pay for the corpus again.
- **Transcripts.** The model gets each page as an image (one request per page) and returns its text in the form `TRANSCRIPTION_PROMPT` asks for, which the parse stage reads as it reads a text layer. Finished pages are cached, so a repeat pays only for the rest. If a page fails after its retries the whole transcription fails and the item stays pending, because a missing page would put the next page's text in the wrong provision. A page whose response is cut short (content filter, output limit, or a script the page does not print) is sent to a second model. A transcript is kept as long as its PDF, and a later choice of the text layer does not replace it. `transcribe --redo` transcribes again the PDFs whose transcript another model, effort or prompt made; `--dry-run` counts the items and pages.
- **Supplied pages.** A page that no model can transcribe is given by hand in `legislation/supplied_pages.toml`, keyed by the SHA-256 of the PDF and the page number, and used in place of the models for that PDF only; a new PDF of the item goes to the models again. The transcript names such pages.
- **Parsed source.** The parse stage reads the transcript if there is one, and otherwise the text layer, so it needs no network. `source.kind` of the model is `clml`, `pdf_vision` or `pdf_text`, and a body from a higher-ranked kind is never replaced by a lower one. An item whose PDF the site lists but does not serve is kept as metadata with no text.

### Explanatory notes

An item's notes (the notes of an Act, the memoranda of an instrument, the policy notes of a Scottish one) are a separate track with their own columns and lease. The fetch stage tries, for each document the metadata lists: the XML notes resource, then the HTML notes (every division of the page), then the PDF the metadata names (the only source for an instrument; for an Act, a fallback used when there is no XML or HTML note). A route that finds nothing is not an error; an item with no notes has none. A note has changed when the hash of its content changes (the bytes of XML and PDF; the text of the article of each HTML page, so that a layout change does not count); an unchanged note keeps its files and parsed model, and a note the site no longer has is dropped. The notes are fetched again, PDFs included, when the publication log names them, and `--older-than DAYS` sweeps those last fetched longer ago than that. The parse links the notes to the item's parsed model, so it is repeated when the model changes. The notes an instrument prints after its text are read from its parsed model when they are indexed, so every item with a parsed model passes through the notes parse and index stages. How notes are joined to provisions is in `index.md`.

### Index hand-off

The scraper never talks to Qdrant except through `index.Index`. The stages keep, for each item and **target** (a collection, whose name carries the embedding spec id), what the target holds: the fingerprint token, the parsed model and the spec. The index stage diffs the item's current values against that row and hands the difference to the index, so several parses between index runs, an index run that stopped halfway, a new `BUILD_VERSION` and a new embedding spec all come to the same thing, items that are pending in that target. A new spec fills a new collection while the old one serves; `publish` moves the alias when nothing is pending.

A batch of items is read from the raw store and planned in the pool (`Index.plan` compares the records with what the collection holds); the texts that need embedding are then embedded together across the batch, so requests are full however small the items are, and each item is written on its own. If the embedding service fails for a batch the items are embedded one at a time, so only the failing item is lost. Items written get an `indexed` row; those that fail are recorded and stay pending. `--dry-run` plans only and reports the records and tokens that would be embedded. The collections and records are described in `index.md`.

### Failures

- **Requests.** The HTTP client retries server errors, 429 and network failures, up to `LEX_MAX_RETRIES` times per hop, with a doubling delay; a `Retry-After` header sets the delay (up to 60 seconds), and a 429 or 503 holds back every thread. A 404 is a response, not an error. The site answers some uncached first requests with a transient error, so retries are routine.
- **Items.** A stage that fails on an item records it (`failures` goes up, `last_error` is kept), counts it in the run as `failed`, and leaves it pending. It keeps its claim until the pass ends, so the pass does not take it again; the next pass tries it afresh, behind the items that have not failed. Nothing stops a run: other items go on. Schema or data drift in the source is a logged warning, never a failure.
- **Known failures.** `known_failures.toml` lists items that a stage fails on because of their source (the site returns an error, a PDF is corrupt, an item has neither text nor PDF). An entry names the item, the stage (`fetch`, `transcribe`, `parse`, `index`, `fetch notes`, `parse notes`, `index notes`), a piece of the error text, and the reason. Every run still processes a listed item. If it fails with an error that holds the entry's text, the failure is `known`: logged as a warning, recorded in the state like any other, and not counted against the run. Any other error is a failure. If the stage succeeds on a listed item the run says so (`known_fixed`), and the entry is to be removed. A person keeps the file; no run edits it. An invalid file stops a run before it starts work.
- **Exit codes.** 0 on success; 1 if any item failed, other than known failures (`publish` also returns 1 when items are pending and `--force` is not given); 2 for a usage error, a bad scope, a missing required setting or an invalid register.

### Common tasks

- **First load of a scope.** `run --types ukpga --index` in `full` mode; if it stops, `run --mode listing` with the same scope carries on without refetching what is stored; then `publish`.
- **Routine update.** `run --mode update --index` (the scope is the same each time, so its cursor advances).
- **After a parser change.** Judge the change on a sample with `scripts/parse_diff.py`. Raise `PARSE_VERSION`, then `parse` and `index` (and the notes stages, whose keys include the item's model); nothing is refetched.
- **After an embedding spec change.** `index` into the new collection, then `publish`.
- **Reading the PDFs again with another model or prompt.** `transcribe --redo`, then `parse`.

### Maintainer tools

`scripts/` holds tools for the maintainer. They are not part of the package or its commands; each reads the `LEX_*` settings as the scraper does, never writes to the state, the raw store or the index, and documents its options in its module docstring:

- `check_status.py`: the state at a glance: items pending for each stage in a scope, failed items (marked where the known-failures register covers them), cursors, recent runs and the Qdrant collections.
- `update_gap.py`: walks the publication log from a date and compares its events with the state, to find items republished since they were fetched, items not held, and notes behind.
- `check_coverage.py`: compares the site's per-type, per-year counts (facets) with the items held, parsed and indexed; `--paths` compares the listed items themselves, and `--public-lex` adds the public Lex export.
- `parse_item.py`: parses stored items again as the parse stage does, without keeping the result, and shows the outcome, the drift, a traceback or a diff with the stored model.
- `parse_diff.py`: parses a sample of stored items again (by type, source, year or ids, per stratum or in all) and reports new failures, the changes the parse stage would record, and the differences from the stored models grouped by path; `--save` and `--against` compare two versions of the code.
- `clml/fetch_schema.py` and `clml/schema_probe.py`: download the CLML schema, and inject what the schema allows into stored documents to find what the converter keeps, reports as drift, or drops without a word.
- `transcript_leaks.py`: scans stored vision transcripts for pages where the model wrote something other than the page (the prompt, a reply, garbled characters).
