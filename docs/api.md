> **Note:** this document was drafted by AI and is not primarily written by the project author, unlike `legislation.md`. It is a work in progress that is being filled in as the API is built.

## The API

The `api` package is a FastAPI application. Search is served from the index; everything else about one document is read from the parsed model that the index points to. It imports `index`, `model` and `utils`, and never `scraper`.

Run it with `uvicorn api.app:create_app --factory`. `LEX_RAW_STORE` (a directory, or `az://account/container`) is required. `LEX_QDRANT_URL`, `LEX_QDRANT_API_KEY` and `LEX_INDEX_NAME` say where the index is (the defaults are the local Qdrant and the `lex_provisions` alias), and `LEX_DOCUMENT_CACHE_SIZE` how many parsed documents are kept in memory. Dense queries need `AZURE_OPENAI_ENDPOINT` and `AZURE_OPENAI_API_KEY`, as for indexing. The interactive description of every endpoint is at `/docs`.

### Choosing a document

Documents are chosen with the `item` query parameter: a path such as `ukpga/2018/12` or `ukpga/Geo5/22-23/4`, or any legislation.gov.uk URI of the item or of one of its provisions. It is a query parameter, not part of the path, because item paths have a varying number of segments.

### Endpoints

| Endpoint | Returns |
|---|---|
| `POST /provisions/search` | provisions that match a query, with filters on the document (type, category, legislature, year, item) and on the provision (extent, status, power-conferring, note types, part, container) |
| `POST /legislation/search` | items found by title, long title and subjects |
| `POST /legislation/search/content` | items found by what their provisions say, each with its best provisions |
| `GET /legislation?item=` | the item's metadata, without its text |
| `GET /legislation/contents?item=&level=` | the structure: containers, and numbered provisions down to `level` |
| `GET /legislation/text?item=&format=` | the whole text, as plain text, Markdown or an HTML fragment |
| `GET /legislation/provisions?uri=&format=` or `?item=&number=&format=` | provisions by URI or number, with their text (in the format asked for), the headings above them and their children |
| `GET /legislation/definitions?item=` | the terms that the item's markup defines |
| `GET /legislation/original?item=` | the file the item was made from: its CLML, or the PDF of an item that has no CLML text |
| `GET /health` | whether the index can be read, and its embedding |

An item that is not in the index is 404. A provision with no match is 404. An item whose model file is missing is 503, which happens between a parse and the next index stage.

### Search

A provision search is the index's hybrid search (a semantic and a keyword ranking, joined inside Qdrant), over the provision records. A result has the text of the record, cut at 2,000 characters, with a flag if it was cut; `GET /legislation/provisions` gives the whole text.

There are three searches, one for each job, and each says in its description when to use it. They share the filters, the paging and two options: `mode` (`hybrid`, the default, or `sparse` for the keyword ranking alone, which suits an exact phrase or a citation) and `fusion` (`dbsf` or `rrf`, how the two ranks of `hybrid` are joined).

- **`/provisions/search`** ranks provisions.
- **`/legislation/search`** ranks the document records, which hold the title, long title and subjects, so it finds an item that the query names, in full or in part, or lists the items on a subject. It does not look at the provisions.
- **`/legislation/search/content`** ranks items by what their provisions say. It is one search over all the records, grouped by item with Qdrant's group-by, so an item ranks by its best record and the best provisions of each are returned. It is for "which Acts deal with this", not for finding an item by name. The long title is returned only when the item's own record is among the best.

A score orders the results of one search and is not comparable between searches. There is no reranker yet.

In a check on a small index (283 items, 8 queries that name an item or ask about a topic), the intended item was first in 8 with dense search of the document records, 7 with hybrid, 5 with sparse, and 4 with a grouped search of the provisions, which is why a search by name is a search of the document records. A larger index has not been tried.

### Reading a document

The structure leaves out the title page and the signature. A heading group (`P1group`) is not a node of its own: its title is given to the provisions under it. Provisions are listed by their URI, which `GET /legislation/provisions` takes back.

A number such as `3` finds provisions of level 1 and the containers numbered `3`, so that it finds section 3 and paragraph 3 of a schedule, and not sub-section (3) of every section; `level` asks for another level. Each match has the headings of the containers above it.

### Where the text came from

An item with no CLML text is made from its PDF, so its text is a limited copy. `source` in the metadata (`GET /legislation`), and on each search result, says what it was made from:

- `clml`: the CLML of legislation.gov.uk, with everything the site shows.
- `pdf_text`: the text layer of the PDF. The metadata is still the CLML's. The provisions have their text, numbers, headings and the page they start on, and no extent, dates, status or notes. `ocr_layer` in the metadata's `source` says whether the text layer is character recognition laid over page images, and so may hold recognition errors.
- `pdf_vision`: a transcription of the PDF's page images by a vision model, for a PDF with no usable text layer, or a scan. It has the same content as `pdf_text`, and `transcriber` names the model, effort and prompt.

The provisions of a PDF have ids and URIs made from their printed numbers, as CLML's are (`.../section/12/2`, `.../schedule/2/paragraph/4`), and `page` is the page where each starts. What the first-level provisions are called (section, article, regulation, rule) is a guess from the type of the item and its title. The search filters take `source_kinds` to leave PDF copies in or out.

`GET /legislation/original` returns the file as it was downloaded, with its media type, so that a reader can check a result against the print page. The PDF is the original for both PDF kinds. It is read from the blob store by the hash that `source.content_hash` holds, and is gone, with a 503, between a new download of the item and its next parse.

### Formats

`format` on `/legislation/text` and `/legislation/provisions` is `text` (the default, the text that is indexed), `markdown` or `html`; the response says which in its `format` field. Markdown and HTML are rendered from the stored model, so they carry what the plain text leaves out: applied amendments in square brackets, repealed text as dots, tables, list labels, extents of concurrent variants, and the commentaries and footnotes that the text cites, as footnotes at the end (Markdown) or in an `aside` (HTML). HTML is a fragment with `class` and `data-*` attributes for provision kinds, levels, extents and URIs; text is escaped, and only `http(s)` and site-relative addresses are linked. Search results are always plain text. `children=false` leaves out sub-provisions in every format.

### Definitions

The list is only what the source's markup marks as a defined term (a `Term` element with an id), with the paragraph that holds it. Coverage varies: in a sample, every definition of the Acts of the Scottish Parliament was marked, about a tenth of those of statutory instruments, and none of those of Acts of the UK Parliament. An empty list is not evidence that an item defines nothing, so the endpoint's description says that the interpretation provisions should be read too. Where a definition goes on in sub-paragraphs, those are in the provision's text and not in the entry. Terms in text that the item inserts into other legislation (quoted amendments) are not listed.

### Not yet

Notes (`lex_auxiliary`) and effects (what an item amended and what amended it).
