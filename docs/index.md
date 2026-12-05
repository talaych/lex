> **Note:** this document was drafted by AI and is not primarily written by the project author, unlike `legislation.md`. It is a work in progress that is being filled in as the index is built.

## The index

The `index` package turns a parsed `Legislation` into records for search, writes them to Qdrant, and reads them back for the API. The scraper writes through it and the API reads through it, so neither knows how the store is laid out.

### Collections

A Qdrant instance that is shared with other work holds collections with a `lex_` prefix.

| Collection | Holds | Status |
|---|---|---|
| `lex_provisions` | a document record and provision records for each item (`kind` = `document` or `provision`) | built |
| `lex_auxiliary` | text published beside legislation, such as explanatory notes (`kind` = `note`), joined to provisions by URI | not yet |

The name is an alias. The collection behind it is named for its embedding spec, `lex_provisions__<spec id>`. A new spec is filled in as a new collection, and the alias moves to it when it is complete, so the API never reads a half-built one. The spec is stored in the collection's metadata, and the reader embeds a query as the records were embedded.

### Records

A **document record** has the title, the long title and the subjects. The title page of the document repeats the metadata, so it has no record of its own.

A **provision record** is rooted at the first numbered provision (`P1` to `P7`) reached going down the tree, and holds the text of the provision and of everything below it. These are records too:

- the preamble (enacting words, introductory text, recitals), an explanatory note, an earlier-orders section, an included fragment and any other structure the model does not name;
- a container with no container or numbered provision below it, such as a schedule that holds only paragraphs and tables;
- the text that a container holds directly, as a record rooted at the container, when it also has provisions below it.

Parts, chapters, cross-headings and heading groups have no record of their own. Their headings are in the breadcrumb of the records below them. A signature block has no record. A provision with no text (a repealed provision is only an elision) has none either, and stays in the document store.

A provision with concurrent variants for other extents has a record for each variant. A variant nested inside a record is part of that record's text.

A record whose text is over the limit of the embedding model's input (8,191 tokens for `text-embedding-3-large`) is split at sub-provision boundaries into chunks. A single paragraph or table that is over the limit is cut at line ends, and a line at word ends. Tokens are counted with the model's own tokeniser (`cl100k_base`), which the embedder carries together with the limit, and a little room is left for the line breaks. A collection with no dense vectors splits records at the same limit, so it has the same records.

The id of a point is a hash of the item, the key of the provision the record is rooted at (the key of `model.fingerprint`) and the chunk number, so writing a record again replaces it.

### The text that is embedded

```
<document title> > <Part heading> > <Chapter heading> > ...
<number> <title>
<the text of the provision and of everything below it>
```

The document title in the breadcrumb leaves out the status that the site appends to the title of a repealed or revoked item, such as `(revoked)` or `(repealed 5.11.1993)`, so a change of status does not change the text of every record of the item.

The text of a provision is made by `model.render.text`: its blocks and then its child provisions, in order. A child starts with its printed number and title. Table rows are lines with the cells joined by ` | `. Markup, note references, elisions and tables of contents are left out. The same text, without the breadcrumb and header, is stored in the payload as `text` for display in results. Richer display (Markdown, HTML) is rendered from the stored model with `model.render.markdown` and `model.render.html`, not from the index; the API's `format` parameter picks one.

The text of a record is a deterministic function of the model. `TEXT_VERSION` in `spec.py` is part of the spec.

### Vectors

- **Sparse** vectors are always present, and Qdrant makes them: the text of a record and the text of a query are sent as a `Document` for the `Qdrant/bm25` model, and the collection applies the inverse document frequency (`Modifier.IDF`), so there are no corpus statistics to keep. This needs a Qdrant version with BM25 inference (the local one, 1.20.3, has it).
- **Dense** vectors are present when there is an embedder (`text-embedding-3-large` at 1,024 dimensions is the intended one). `OpenAIEmbedder` works with OpenAI and with an Azure OpenAI deployment, and `OpenAIEmbedder.from_env()` reads the deployment from the environment. Dense vectors are stored with INT8 scalar quantisation.
- Dense vectors are cached by the hash of the text, per spec (`EmbeddingCache`), so a rebuild never pays twice for a text.

A search joins the sparse and dense ranks inside Qdrant (`dbsf` or `rrf`). Without dense vectors a search is lexical only.

### Payload

The fields are defined in `records.py` as tuples, with how each is indexed and, for the fields that come from the document, how each is read from it. Fields marked D there are denormalised from the document onto every record of the item, so a change to the document's metadata is one `set_payload` and never an embedding. The record fields are the position of the record (`order`, `chunk`, `uri`, `ancestors`, `part`, `unit`, `level`, `number_label`, `heading`), what applies to it (`extent` with the extent inherited, `status`, `start` and `end` as the provision's own and not inherited, `confers_power` and `blanket_amendment` true if the root or anything below it has the flag, `commentary_types` of the notes it has, and for a body read from a PDF the `page` the provision starts on) and what is shown (`breadcrumb`, `text`). The document fields include `source_kind` (`clml`, `pdf_text` or `pdf_vision`, which a search can filter on) and `ocr_layer`.

Not in Qdrant: annotations, footnotes, effects, versions, related items, associated documents, block structure. The parsed model that the parse stage stores holds them.

The document record also has `model`, the hash of the item's parsed model in the blob store (`utils.blobs`), so that a reader that has the document record can fetch the model. An item is pending for an index target until the target holds the model hash that the item has now, which is how a new parse moves the pointer. A parse deletes the superseded model file at once, so between a parse and the next index stage the pointer is to a file that is gone, and a read of the item fails until the index stage has run.

Bookkeeping fields: `text_hash` (of the embedded text), `payload_hash` (of the record's own fields), `doc_hash` (of the document fields) and `item_token` (the digest of the item's fingerprint).

### Writing an item

`Index.apply(legislation)` compares the records that the model gives with the points that the collection holds for the item, by point id and the three hashes. It keeps no record of what it wrote before, and applying the same version twice writes nothing.

1. A new record, or one whose text hash differs, is embedded and upserted.
2. A record with the same text but other fields is updated by `set_payload`, with no embedding. Fields that the new version no longer has are removed. A change to the document's metadata is one operation for all the item's records.
3. Points of the item whose token is not the new one are deleted, last, once every current point has the new token. If a run stops part-way, the old records are still there and the item can be applied again.

`Index.plan(legislation)` does the comparison and writes nothing: the records that would be embedded and their tokens, for a dry run. `Index.apply_plans(plans)` writes the plans of several items, embedding their texts together (deduplicated, through the cache) so that requests are full however small the items are; each item is written on its own, and one that fails does not stop the others. If the embedding service fails for the group, items are embedded one at a time. Each thread has its own Qdrant client, because the client's handling of texts that the server embeds is not safe to share.

The document title is in the breadcrumb of every record, so a change to the title is a change to the text of every record of the item. The site adds `(repealed)` or `(revoked)` to the titles of such items.

### Reading

`Searcher.search(query, filters)` runs a hybrid search over the alias. `Filters` takes the item, type, category, legislature, year range, extent, statuses to exclude, `confers_power`, note types, part, URI and ancestor. A search is `hybrid`, or `sparse` for the keyword ranking alone. `Searcher.search_groups(query, filters)` runs the same search and groups the records by a field (the item, by default), ranking a group by its best record and returning its best records. `Searcher.lookup(filters)` returns records by their fields in document order, and `Searcher.document(item)` the document record of an item. The searches that the API offers are in `docs/api.md`.

### Running it locally

`docker compose up -d qdrant` starts Qdrant on port 6340 (HTTP) and 6341 (gRPC).

Dense embedding reads `AZURE_OPENAI_ENDPOINT` and `AZURE_OPENAI_API_KEY` (and optionally `AZURE_OPENAI_EMBEDDING_DEPLOYMENT`, `AZURE_OPENAI_EMBEDDING_DIMENSIONS` and `AZURE_OPENAI_API_VERSION`) from the environment. They are kept in `.env`, which is not committed, and a command is run with `uv run --env-file .env`. The tokeniser downloads its vocabulary on first use; set `TIKTOKEN_CACHE_DIR` to keep it in a directory where there is no route to the download.

### Filling the index

`python -m scraper index [--types ...] [--years ...] [--no-dense] [--dry-run]` indexes the items that are parsed and not yet in the collection, and `python -m scraper publish` moves the alias to the collection when nothing is pending. `LEX_QDRANT_URL`, `LEX_QDRANT_API_KEY`, `LEX_INDEX_NAME` and `LEX_EMBEDDING_CACHE` are the settings. `--dry-run` reports the records and tokens that would be embedded and writes nothing.

Embedding is limited by the deployment's quota, not by the batching: the deployment in use allows 250,000 tokens a minute (and sends it back in `x-ratelimit-limit-tokens`), so a bulk build runs at about 200,000 tokens a minute whatever the concurrency. `AZURE_OPENAI_EMBEDDING_TPM` tells the embedder the quota, and it spaces its requests to stay under it. The quota is shared with whatever else uses the deployment.
