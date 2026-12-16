> **Note:** this document was drafted by AI and is not primarily written by the project author, unlike `legislation.md`. It is a work in progress that is being filled in as the index is built.

## The index

The `index` package turns a parsed `Legislation` into records for search, writes them to Qdrant, and reads them back for the API. The scraper writes through it and the API reads through it, so neither knows how the store is laid out.

### Collections

A Qdrant instance that is shared with other work holds collections with a `lex_` prefix.

| Collection | Holds | Status |
|---|---|---|
| `lex_provisions` | a document record and provision records for each item (`kind` = `document` or `provision`) | built |
| `lex_auxiliary` | the explanatory notes, memoranda and policy notes of an item, and the notes that an instrument prints after its text (`kind` = `note` or `passage`), joined to the provision records by URI | built |

The name is an alias. The collection behind it is named for its embedding spec, such as `lex_provisions__<spec id>`. A new spec is filled in as a new collection, and the alias moves to it when it is complete, so the API never reads a half-built one. The spec is stored in the collection's metadata, and the reader embeds a query as the records were embedded.

### Records

A **document record** has the title, the long title and the subjects. The title page of the document repeats the metadata, so it has no record of its own.

A **provision record** is rooted at the first numbered provision (`P1` to `P7`) reached going down the tree, and holds the text of the provision and of everything below it. These are records too:

- the preamble (enacting words, introductory text, recitals), an included fragment and any other structure the model does not name;
- a container with no container or numbered provision below it, such as a schedule that holds only paragraphs and tables;
- the text that a container holds directly, as a record rooted at the container, when it also has provisions below it.

Parts, chapters, cross-headings and heading groups have no record of their own. Their headings are in the breadcrumb of the records below them. A signature block has no record. The explanatory note that an instrument prints after its text, and its note as to earlier commencement orders, have none: they are not law, so a provision search and a number lookup do not reach them. They stay in the item's tree and its text, and `lex_auxiliary` holds them as notes of the item (form `instrument`). A provision with no text (a repealed provision is only an elision, which the text shows as dots) has none either, and stays in the document store.

A provision with concurrent variants for other extents has a record for each variant. A variant nested inside a record is part of that record's text, and it and the provision it varies each start with a line that names its extent (`[Extent: E+W]`).

A record whose text is over the limit of the embedding model's input (8,191 tokens for `text-embedding-3-large`) is split at sub-provision boundaries into chunks. A single paragraph or table that is over the limit is cut at line ends, and a line at word ends. Tokens are counted with the model's own tokeniser (`cl100k_base`), which the embedder carries together with the limit, and a little room is left for the line breaks. A collection with no dense vectors splits records at the same limit, so it has the same records.

The id of a point is a hash of the item, the key of the provision the record is rooted at (the key of `model.fingerprint`) and the chunk number, so writing a record again replaces it.

### The text that is embedded

```
<document title> > <Part heading> > <Chapter heading> > ...
<number> <title>
<the text of the provision and of everything below it>
```

The document title in the breadcrumb leaves out the status that the site appends to the title of a repealed or revoked item, such as `(revoked)` or `(repealed 5.11.1993)`, so a change of status does not change the text of every record of the item.

The text of a provision is made by `model.render.text`: its blocks and then its child provisions, in order. A child starts with its printed number and title, and a child with no title shares its line with the first line of its text, as `(a) (i) text`. The item of an ordered list starts with its printed label, as `(a) text`. Repealed text is the dots that the source shows. Text that an amendment quotes is in the quotation marks that the site prints, the closing mark followed by the text that runs on. Table rows are lines with the cells joined by ` | `. Markup, note references and tables of contents are left out. The same text, without the breadcrumb and header, is stored in the payload as `text` for display in results. Richer display (Markdown, HTML) is rendered from the stored model with `model.render.markdown` and `model.render.html`, not from the index; the API's `format` parameter picks one.

The text of a record is a deterministic function of the model. `TEXT_VERSION` in `spec.py` is part of the spec.

`BUILD_VERSION` in `spec.py` is not: it is the version of which records an item has and what their fields are, for a change to the builder that leaves the text of the remaining records as it was (such as which kinds of provision have a record). It is part of the item's token (`item_token`: the fingerprint's digest followed by `+b<version>`), which the points carry as `item_token` and the state stores as the digest of what an index target holds of an item. Raising it makes every item pending once, in the same collection with the same spec, and every held record out of date. The writer then compares each record's text hash with the stored one, so it embeds only the records whose text changed, updates the fields of the rest, and deletes the records that are no longer made, because they do not carry the new token.

### Vectors

- **Sparse** vectors are always present, and Qdrant makes them: the text of a record and the text of a query are sent as a `Document` for the `Qdrant/bm25` model, and the collection applies the inverse document frequency (`Modifier.IDF`), so there are no corpus statistics to keep. This needs a Qdrant version with BM25 inference (the local one, 1.20.3, has it).
- **Dense** vectors are present when there is an embedder (`text-embedding-3-large` at 1,024 dimensions is the intended one). `OpenAIEmbedder` works with OpenAI and with an Azure OpenAI deployment, and `OpenAIEmbedder.from_env()` reads the deployment from the environment. Dense vectors are stored with INT8 scalar quantisation: the quantised vectors are held in memory and searched, and the full vectors are kept on disk and read only to rescore the best matches.
- Dense vectors are cached by the hash of the text, per spec (`EmbeddingCache`), so a rebuild never pays twice for a text.

A search joins the sparse and dense ranks inside Qdrant (`dbsf` or `rrf`). Without dense vectors a search is lexical only.

### Payload

The fields are defined in `records.py` as tuples, with how each is indexed and, for the fields that come from the document, how each is read from it. Fields marked D there are denormalised from the document onto every record of the item, so a change to the document's metadata is one `set_payload` and never an embedding. The record fields are the position of the record (`order`, `chunk`, `uri`, `ancestors`, `part`, `unit`, `level`, `number_label`, `heading`), what applies to it (`extent` with the extent inherited, `status`, `start` and `end` as the provision's own or its heading group's and not inherited from the containers above it, `confers_power` and `blanket_amendment` true if the root or anything below it has the flag, `commentary_types` of the notes it has, and for a body read from a PDF the `page` the provision starts on) and what is shown (`breadcrumb`, `text`). The document fields include `source_kind` (`clml`, `pdf_text` or `pdf_vision`, which a search can filter on) and `ocr_layer`. The provisions collection has two more document fields, `made_under` and `made_under_provisions` (`MADE_UNDER_FIELDS`): the paths of the Acts and instruments that a secondary item says it is made under, and the URIs of the top-level provisions it names. They are made at build time by `made_under_fields` from the item's enacting text (`model.legislation.enabling`) and the catalogue, and are in the document fields' hash, so a new parent that the catalogue resolves refreshes the item's records with no embedding.

The catalogue (`catalogue.py`) holds the path, title, year, category, source and alternative numbers of every item, read from the document records. It resolves a title with its year to the item that has it (`Snapshot.parent`), and a citation, a serial number or a title for the API's resolver. The API reads it when it starts. `Index.catalogue` reads it once, from the alias (or, with no alias, the collection) the first time a builder needs it, so an item that is indexed in the same run is not in it, and an instrument whose parent is indexed later gets the parent when it is indexed again. A collection that exists gets the payload indexes that its schema has and it lacks when `Index.ensure` runs.

Not in Qdrant: annotations, footnotes, effects, versions, related items, associated documents, block structure. The parsed model that the parse stage stores holds them.

The document record also has `model`, the hash of the item's parsed model in the blob store (`utils.blobs`), so that a reader that has the document record can fetch the model. An item is pending for an index target until the target holds the model hash that the item has now, which is how a new parse moves the pointer. A file that a scraper stage replaces (a raw file, a transcript or a parsed model) is not deleted while a target holds the item: it is listed in the state's `retired` table and deleted once the item's model is parsed from its current source and every target holds that model. So between a parse and the next index stage a reader still finds the model that the record points at, and the raw files that the model names. The files of explanatory notes are kept in the same way until every notes target holds the notes as they now are.

Bookkeeping fields: `text_hash` (of the embedded text), `payload_hash` (of the record's own fields), `doc_hash` (of the document fields) and `item_token` (the digest of the item's fingerprint and the build version).

### Writing an item

`Index.apply(legislation)` compares the records that the model gives with the points that the collection holds for the item, by point id and the three hashes. It keeps no record of what it wrote before, and applying the same version twice writes nothing.

1. A new record, or one whose text hash differs, is embedded and upserted.
2. A record with the same text but other fields is updated by `set_payload`, with no embedding. Fields that the new version no longer has are removed. A change to the document's metadata is one operation for all the item's records.
3. Points of the item whose token is not the new one are deleted, last, once every current point has the new token. If a run stops part-way, the old records are still there and the item can be applied again.

`Index.plan(legislation)` does the comparison and writes nothing: the records that would be embedded and their tokens, for a dry run. `Index.apply_plans(plans)` writes the plans of several items, embedding their texts together (deduplicated, through the cache) so that requests are full however small the items are; each item is written on its own, and one that fails does not stop the others. If the embedding service fails for the group, items are embedded one at a time. Each thread has its own Qdrant client, because the client's handling of texts that the server embeds is not safe to share.

The document title is in the breadcrumb of every record, so a change to the title is a change to the text of every record of the item. The site adds `(repealed)` or `(revoked)` to the titles of such items.

### Reading

`Searcher.search(query, filters)` runs a hybrid search over the alias, which is `lex_provisions` or `lex_auxiliary`. `Filters` takes the item, type, category, legislature, year range, extent, statuses to exclude, `in_force` (with `in_force_on`, a date; today if absent), `confers_power`, note types, part, URI and ancestor, and for the notes the note, its kind and form, whether it has text, and the join keys (`refs_title`, `refs_inline`, `refs_container`, and `joins` for any of the three). A search is `hybrid`, or `sparse` for the keyword ranking alone. Each of the two rankings of a hybrid search gives the fusion a pool of `POOL` (1,000) candidates, whatever `limit` and `offset` are, so the fused order is the same for every page; a hybrid search asks for no more than `POOL` results (`RankDepthError`). `Filters.in_force` is a condition on the three fields of a record that hold what the source says of its currency, so it needs no field of its own and is evaluated at query time: `true` leaves out the records that have any `status`, an `end` on or before the date or a `start` after it (`reader.out_of_force` is the same test in Python), so a record with none of the three, as every record of an item made from a PDF, is kept; `false` keeps the ones that have any. The document record holds none of the three, so it is always kept by `true`. `Filters.extent` matches the provisions that extend to a region and those with no stated extent (the field is absent from the payload) whose `legislature` can legislate for it. `Searcher.search_groups(query, filters)` runs the same search for the best `POOL` records and groups them by a field (the item, by default) in the client, ranking a group by its best record and returning its best records: the grouping that Qdrant does gives a different order for a different `limit`. `Searcher.lookup(filters)` returns records by their fields in document order, and `Searcher.document(item)` the document record of an item. The searches that the API offers are in `docs/api.md`.

### Running it locally

`docker compose up -d qdrant` starts Qdrant on port 6340 (HTTP) and 6341 (gRPC).

Dense embedding reads `AZURE_OPENAI_ENDPOINT` and `AZURE_OPENAI_API_KEY` (and optionally `AZURE_OPENAI_EMBEDDING_DEPLOYMENT`, `AZURE_OPENAI_EMBEDDING_DIMENSIONS` and `AZURE_OPENAI_API_VERSION`) from the environment. They are kept in `.env`, which is not committed, and a command is run with `uv run --env-file .env`. The tokeniser downloads its vocabulary on first use; set `TIKTOKEN_CACHE_DIR` to keep it in a directory where there is no route to the download.

### Filling the index

`python -m scraper index [--types ...] [--years ...] [--no-dense] [--dry-run]` indexes the items that are parsed and not yet in the collection, and `python -m scraper publish` moves the alias to the collection when nothing is pending. `LEX_QDRANT_URL`, `LEX_QDRANT_API_KEY`, `LEX_INDEX_NAME` and `LEX_EMBEDDING_CACHE` are the settings. `--dry-run` reports the records and tokens that would be embedded and writes nothing.

`index-explanatory-notes` and `publish --explanatory-notes` do the same for `lex_auxiliary`, whose alias is `LEX_AUXILIARY_INDEX_NAME`; `run --index` runs the provisions stage and then the explanatory notes stage. An item's explanatory notes are pending when they are parsed as they are now (the notes, the item's parsed model and the notes parse version are the `notes_parsed_key` of the parse) and the collection does not hold that key for the current spec. An item with no fetched notes is pending as well, because the notes it prints are read from its parsed model: it is indexed to no records if it has none of either kind, which deletes any that the collection held. The state keeps the key that each collection was written for (`notes_indexed`). The key includes the item's model, so a new parse of the item is pending in the notes collection: the item's notes are parsed again against it, and their records are written again with new join keys and, because the embedded text does not depend on them, no new vector. The vectors are cached with those of the provisions.

Embedding is limited by the deployment's quota, not by the batching: the deployment in use allows 250,000 tokens a minute (and sends it back in `x-ratelimit-limit-tokens`), so a bulk build runs at about 200,000 tokens a minute whatever the concurrency. `AZURE_OPENAI_EMBEDDING_TPM` tells the embedder the quota, and it spaces its requests to stay under it. The quota is shared with whatever else uses the deployment.

## Explanatory notes: `lex_auxiliary`

The explanatory notes of an item (`model.explanatory_notes`: explanatory notes of Acts and Measures, explanatory memoranda of statutory instruments, policy and executive notes of Scottish instruments, and the notes that an instrument prints after its own text) are indexed apart from the provisions, in their own collection with the same writer, spec and cache. `build_explanatory_notes.py` makes the records of an item's notes together, from the notes and the item's parsed `Legislation`, which the joins are made against. Its text builder has its own version, `AUX_TEXT_VERSION` in `spec.py`, so a change to the text of notes never changes the spec of the provisions collection.

### Records

A **note record** (`kind` = `note`) for each note holds the title of the note and the hashes that a reader needs: `model`, the hash of the stored parsed note in the blob store, and `raw`, the hashes of the files it was made from (the XML, the pages of an HTML note, the PDF), with their `urls`, so that the API can serve the note and its original file. A note with no usable text (a PDF with no text layer, `has_text` false) has this record only.

The notes that an instrument prints after its text are made from the item's parsed `Legislation` (`model.explanatory_notes.instrument`), not from a stored note: the "Explanatory Note" of an instrument (`note_kind` `explanatory_note`) and its "Note as to Earlier Commencement Orders" (`earlier_orders_note`), both with `form` `instrument`. Their note address is the URI of the node in the item (`.../note`, `.../earlier-orders`), and their `urls` is the item's page. They have no `model` and no `raw`, because there is no stored note and no file of their own; a reader derives the note again from the item's model, which gives the same passages and keys. The whole printed note is one passage (split into chunks if it is long), whose numbered paragraphs, where the instrument numbers them, are in `paragraphs`. The note holds the links that its text makes to the item's own provisions, and the passage is otherwise joined to the item. These nodes are not provision records, as the section above says.

A **passage record** (`kind` = `passage`) for each passage of the note: the notes on one provision (XML), the text under one heading (HTML, and the sections of a PDF), or the text of a division that has no heading below it. Numbered paragraphs stay in the passage that holds them, and their numbers are in `paragraphs`. A passage over the limit of the embedding model is split into chunks as a provision record is (`chunking.py`).

All records carry the document fields of the item (the `DOCUMENT_FIELDS` of the provisions, so a search of notes filters by type, year, category, legislature and the rest in the same way) and `item`, its path. All the records of an item are written together and replaced together: an item with no notes of either kind is written as no records, which deletes any that it had, so that the records of an item whose notes are all gone are deleted by `item`. The id of a point is made from the item, the note, the passage key and the chunk.

### The text that is embedded

```
<document title> > <kind of note> > <heading of a division> > ...
<heading of the passage, as printed: "Section 5: Title">
<the text of the passage>
```

The text of a passage is made as that of a provision is: paragraphs and list items as lines, with their printed numbers, and table rows as lines with the cells joined by ` | `. The same text, without the breadcrumb and heading, is `text` in the payload. The note record embeds the title of the item and of the note, which is all that a note with no text has to be found by.

### Payload

The record fields of the collection are the tuple `EXPLANATORY_NOTE_RECORD_FIELDS` in `build_explanatory_notes.py`, in addition to the document fields and the bookkeeping fields of the provisions.

| Field | Indexed | On | Holds |
|---|---|---|---|
| `kind` | keyword | both | `note` or `passage` |
| `note` | keyword | both | the identity of the note: its address on the site, or of its PDF |
| `note_kind` | keyword | both | `explanatory_note`, `explanatory_memorandum`, `policy_note`, `executive_note` or `earlier_orders_note` |
| `form` | keyword | both | `en_xml`, `en_html`, `pdf_text`, `pdf_raw`, `no_english` or `instrument` (printed in the item) |
| `has_text` | bool | note | false for a file with no usable text |
| `model`, `raw`, `urls` | | note | the hash of the stored parsed note, the hashes of its raw files, their addresses; a note of form `instrument` has no `model` and no `raw` |
| `note_date`, `note_ocr_layer` | | note | the date of the note as the source gives it; whether a PDF's text is a recognition layer |
| `heading` | | both | the printed heading of the passage, or the title of the note |
| `breadcrumb` | | passage | the headings above the passage |
| `key`, `order`, `chunk` | `order`, `chunk` | passage | the passage's key in the note, its position in the note, the chunk |
| `paragraphs` | | passage | the numbers of its numbered paragraphs |
| `page` | | passage | for a PDF, the page where it starts |
| `join` | keyword | passage | `explicit`, `heading` or `item`: the strongest way it is joined |
| `refs_title` | keyword | passage | roots of the provision records that the heading of the passage names |
| `refs_inline` | keyword | passage | roots of the provision records that its text cites, and containers that its text cites |
| `refs_container` | keyword | passage | containers (parts, chapters, schedules with provisions below) that the heading names |
| `ref_unresolved` | | passage | the cited URIs that the item has no provision for |
| `text` | | passage | the text of the passage |

### The joins

A join key is a URI in the terms of the provision records, so that the notes on a provision are found by a filter on its `uri` and its `ancestors`: `refs_title` or `refs_inline` holds the `uri` of the record, or `refs_container` holds one of its `ancestors`. A record rooted at a container (a schedule that has only paragraphs and tables, or the text that a container holds directly) is in `refs_title` and `refs_inline` like any other, and a container with records below it is also in `refs_container`. `Searcher` takes this as `Filters.joins`.

The links of a passage are those that the note holds (`ExplanatoryNote.refs`: `ProvisionRef`s, each with the URI cited, its role in the passage, how it was joined and what it resolved to when the note was parsed). They are put into the payload against the item's parsed model, with `rooting.py`, which finds the root of every provision record by the walk that makes the records:

- A URI that is in a record gives the record's root: `section/5/2/a` gives `section/5`. A heading link is `refs_title` and a link in the text is `refs_inline`.
- A URI that the item has as a container gives `refs_container` for a heading link, and `refs_inline` for a link in the text.
- A URI that the item does not hold, such as a sub-provision with no address of its own, is walked up to the nearest address that the item does hold, inside the item, and joins to that. A paragraph of a schedule that the item does not hold joins to the schedule.
- A range (`Sections 70 to 74`) is every record from the root of the first to the root of the last, in document order, if both are found; otherwise its ends are joined alone.
- A URI with no prefix in the item is kept in `ref_unresolved`, and is not joined. Nothing is guessed from the words of a heading or of the text.
- `join` is the strongest of the ways that the passage's links were made (`explicit` for a citation in XML or in the text of an HTML note, `heading` for a heading parsed in HTML or in the PDF of an Act, `item` for none), counting only links that found a provision. A passage that is joined to the item only has `join` `item` and no keys: it is the text about the whole item.

The keys are computed when the notes are indexed, from the stored note and the stored item. A change to how a note is joined, or a new parse of the item that moves a record's root or adds or removes a provision, changes the keys and nothing in the text, so it is a `set_payload` with no embedding, and `item_token` moves for all the item's records. A change to the tree of a note, such as which headings a heading is nested under, changes the breadcrumb of the passages below it, which is in their text, so those passages are embedded again.

### What is joined

The join is best effort and follows what each form of note says:

- **XML notes** (Acts to about 2015, and the Acts of the devolved legislatures and Northern Ireland, and memoranda of Northern Ireland Orders) are joined by the explicit citations (`CitationSubRef`) of the headings and the text. A paragraph reference that has lost its schedule, or a chapter that has lost its part, is repaired from the commentary that holds it, and used only if the item has the provision.
- **HTML notes** (Acts from about 2016) are joined by their headings: `Section N`, `Sections N-M`, `Paragraph N` with the schedule that holds it, `Part N`, `Chapter N`, `Schedule N`. With a Schedule open, a `Part N` is a Part of that Schedule if it is below `h2`, or if it is not above the Part of the Act that the commentary is in, or if it has no title, and otherwise it is a Part of the Act. A section heading ends a Schedule unless its number is not above the highest section named so far. A heading that is a topic with no number is joined to nothing, except where the note puts it under a Schedule or Part that names it. A heading that begins with a bare number is the item's section (or schedule paragraph, in a Schedule) if it has one, and otherwise a provision that the Act inserts into another Act, joined to the item as a whole. The text of a passage is read for citations in words (`section 12(3)`, `sections 5 to 7`, `Schedule 2`, `Part 3`, `paragraph 4 of Schedule 2`, `Chapter 2 of Part 3`), which are `refs_inline` and have `join` `explicit`: only a provision that the item has is linked, a citation that goes on to another enactment (`section 5 of the Finance Act 2014`, `of PACE`, `to the 2003 Act`) or follows `new` is not, and a `paragraph` or `chapter` that names no Schedule or Part is not read.
- **PDF memoranda and policy notes** of statutory instruments are joined to the item as a whole, passage by passage in order, and to no provision.
- **PDF notes of Acts**, which are used only when the Act has no XML or HTML note, are joined by their `Section N: Title` headings.
- **Notes that an instrument prints** are joined by the citations in their text whose URI is a provision of the item, and otherwise to the item as a whole. They cite the item's own provisions as plain words (`regulation 5`), which are not read, so in practice they are joined to the item.

What is not joined: notes describe an Act as enacted, so a provision inserted later is not in them, and a note of an amending Act does not link to the provisions it amends in other Acts (a heading such as `790A` that names a provision inserted into another Act has no match). A reference that does not resolve is kept in `ref_unresolved` and the passage stays attached to its item.

