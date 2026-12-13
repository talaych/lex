> **Note:** this document was drafted by AI and is not primarily written by the project author, unlike `legislation.md`. It is a work in progress that is being filled in as the API is built.

## The API

The `api` package is a FastAPI application. Search is served from the index; everything else about one document is read from the parsed model that the index points to. It imports `index`, `model` and `utils`, and never `scraper`.

Run it with `uvicorn api.app:create_app --factory`. `LEX_RAW_STORE` (a directory, or `az://account/container`) is required. `LEX_QDRANT_URL`, `LEX_QDRANT_API_KEY`, `LEX_QDRANT_TIMEOUT` (seconds a request to Qdrant may take, 30 by default), `LEX_INDEX_NAME` and `LEX_AUXILIARY_INDEX_NAME` say where the index is (the defaults are the local Qdrant and the `lex_provisions` and `lex_auxiliary` aliases), and `LEX_DOCUMENT_CACHE_SIZE` how many parsed documents are kept in memory. Dense queries need `AZURE_OPENAI_ENDPOINT` and `AZURE_OPENAI_API_KEY`, as for indexing. The interactive description of every endpoint is at `/docs`.

### Choosing a document

Documents are chosen with the `item` query parameter: a path such as `ukpga/2018/12` or `ukpga/Geo5/22-23/4`, or any legislation.gov.uk URI of the item or of one of its provisions. It is a query parameter, not part of the path, because item paths have a varying number of segments.

A path that names no item can still be served. The site redirects the calendar year of a regnal-era Act (`ukpga/1931/4` for `ukpga/Geo5/22-23/4`) and the number of a UK, Welsh or Northern Ireland instrument under a type that does not hold it (`uksi/2020/16` for `wsi/2020/16`, which is S.I. 2020/16), and so does the API: the item that is held is returned, and the response names it (`item` in its `document`, or the `id` of the metadata). A provision URI is read the same way. If such a path fits several items (`ukpga/1928/6` can be an Act of either of two sessions) it is 404, and the message lists the candidates; a choice is never made for the caller. `GET /legislation/resolve` is the way to find the path from a citation or a title.

### Endpoints

| Endpoint | Returns |
|---|---|
| `POST /provisions/search` | provisions that match a query, with filters on the document (type, category, legislature, year, item) and on the provision (extent, status, power-conferring, note types, part, container) |
| `POST /legislation/search` | items found by title, long title and subjects |
| `POST /legislation/search/content` | items found by what their provisions say, each with its best provisions |
| `GET /legislation/resolve?q=` | the items that a citation, title or path names, and the provision if the query gives one |
| `GET /legislation?item=` | the item's metadata, without its text |
| `GET /legislation/contents?item=&level=` | the structure: containers, and numbered provisions down to `level` |
| `GET /legislation/text?item=&format=` | the whole text, as plain text, Markdown or an HTML fragment |
| `GET /legislation/provisions?uri=&format=` or `?item=&number=&format=` | provisions by URI or number, with their text (in the format asked for), the headings above them and their children |
| `GET /legislation/definitions?item=` | the terms that the item's markup defines |
| `GET /legislation/original?item=` | the file the item was made from: its CLML, or the PDF of an item that has no CLML text |
| `POST /notes/search` | passages of explanatory notes, memoranda and policy notes, and of the notes an instrument prints (and notes by their title), with filters on the item and on the note (kind, form, whether it has text) |
| `GET /legislation/notes?item=` | the item's notes: kind, form, title, date, counts of passages, addresses, and where to read each; 404 if the item is not in the index, an empty list if it has no notes |
| `GET /legislation/notes/passages?uri=&mentions=&format=` or `?item=&number=` | the passages of the notes that explain a provision, grouped by note, each tagged with how it matches |
| `GET /legislation/notes/passage?note=&key=&format=` | one passage of a note, whole |
| `GET /legislation/notes/text?note=&format=` | a whole note, as plain text, Markdown or an HTML fragment |
| `GET /legislation/notes/original?note=` | the file a note was read from (XML or PDF; for a note printed in an instrument, the item's own file), or for an HTML note the addresses of its pages |
| `GET /legislation/coverage` | what the index holds: the number of items by type and year, and by source of text (counted over the index, so kept for ten minutes) |
| `GET /health` | whether the index can be read, its embedding, and whether the notes collection exists |

An item that is not in the index is 404. The index holds some years of some types, not all of legislation.gov.uk, so `GET /legislation/coverage` says which; a 404 for an item whose type and year it lists means the item is not on the site under that identifier. A provision with no match is 404. An item whose model file is missing is 503, which happens between a parse and the next index stage. A note that is not in the index is 404, and every notes endpoint is 503 while the notes collection does not exist; the rest of the API does not depend on it. A request that Qdrant or the embedding service does not answer (a timeout, a refused connection, a server error) is 503 with a `Retry-After` header and a detail that says to retry. Every error, including an unexpected one (500), is JSON with a `detail`.

### Search

A provision search is the index's hybrid search (a semantic and a keyword ranking, joined inside Qdrant), over the provision records. A result has the text of the record, cut at 2,000 characters, with a flag if it was cut; `GET /legislation/provisions` gives the whole text.

There are three searches, one for each job, and each says in its description when to use it. They share the filters, the paging and two options: `mode` (`hybrid`, the default, or `sparse` for the keyword ranking alone, which suits an exact phrase or a citation) and `fusion` (`dbsf` or `rrf`, how the two ranks of `hybrid` are joined).

- **`/provisions/search`** ranks provisions.
- **`/legislation/search`** ranks the document records, which hold the title, long title and subjects, so it finds an item that the query names, in full or in part, or lists the items on a subject. It does not look at the provisions.
- **`/legislation/search/content`** ranks items by what their provisions say. It is one search over all the records, grouped by item, so an item ranks by its best record and the best provisions of each are returned. The grouping is of the best 1,000 records, so the list of items can end before `offset` plus `limit` is reached. It is for "which Acts deal with this", not for finding an item by name. The long title is returned only when the item's own record is among the best.

A score orders the results of one search and is not comparable between searches. There is no reranker yet.

A hybrid search takes a fixed pool of 1,000 candidates from each of its two rankings and joins them, so the order does not depend on `limit` or `offset`: a page is a slice of one ranking, and a title search finds the same item first at any page size. It follows that a hybrid search ranks at most 1,000 results, and a request with `offset` plus `limit` over that is refused with a 422 that says so. The `sparse` mode has no pool, and pages as deep as the results go.

In a check on a small index (283 items, 8 queries that name an item or ask about a topic), the intended item was first in 8 with dense search of the document records, 7 with hybrid, 5 with sparse, and 4 with a grouped search of the provisions, which is why a search by name is a search of the document records. A larger index has not been tried.

### Finding an item by citation or title

`GET /legislation/resolve?q=` turns what a person writes into item paths. It is not a search: it answers from a catalogue of the identity and title of every item, which the API reads from the document records when it starts (about 210,000 items; a few seconds in the background, about 90 MB, read again when an hour old), and calls neither the index nor the embedding for a citation, a path or a title that matches. The first request after a start waits for it.

A query is read as a path or address, then as a citation, then as a title. It may start with a provision (`section 3 of`, `s. 17 of`, `reg. 4 of`, `art. 3 of`) or end with one (`Children Act 1989 s. 17(1)`), which is returned in `provision` with its URI if the item has it; that needs the item, so it is looked for only when there is one candidate, and a first read of a large Act takes a few seconds.

| Form | Examples | Items looked for |
|---|---|---|
| chapter | `2006 c. 46`, `c. 46 of 2006`, `1931 c. 4` | `ukpga` (and `apgb`, `aep` before 1801) by year and number; a calendar year also finds the regnal-era Acts of that year |
| regnal chapter | `22 & 23 Geo. 5 c. 4`, `22 and 23 Geo 5 c 4`, `1 Edw. 8 & 1 Geo. 6 c. 5` | the item with that regnal year and chapter |
| local Act | `1996 c. ix`, `10 & 11 Vict. c. lxxxvii` | `ukla`, `gbla` (the Roman numeral is read) |
| Northern Ireland Act | `2016 c. 5 (N.I.)` | `nia`, `apni` |
| code | `2018 asp 8`, `2014 anaw 5`, `2021 asc 1`, `2010 nawm 4` | that type |
| S.I. | `S.I. 2015/1810`, `SI 2015 No. 1810`, `S.I. 2020/16 (W. 2)`, `S.I. 2005/860 (N.I. 3)` | `uksi`, `wsi`, `nisi` (and `uksro` before 1948), all that have that number |
| other series | `S.S.I. 2002/59`, `W.S.I. 2020/16`, `S.R. 1997 No. 12`, `S.R. & O. 1919 No. 564` | `ssi`; `wsi`; `nisr`, `nisro`; `uksro`, `nisro` |
| path or address | `ukpga/2006/46`, `https://www.legislation.gov.uk/id/ukpga/2006/46/section/3` | the item; a dated, `enacted`, `made` or `data.xml` suffix is ignored |
| title | `Children Act 1989`, `the Companies Act 2006`, `Data Protection Act` | items with that title, compared without case, punctuation, a leading `the`, and the `(repealed ...)` or `(revoked)` suffix of the site; without a year, every year |

A `(W. n)` or `(N.I. n)` that the item does not have is not a match, and `detail` says what its number is. A title with its citation after it (`Data Protection Act 2018 (c. 12)`, `Human Tissue (Scotland) Act 2006 (asp 4)`) must agree with it.

The response has `resolved` (an item has what was asked for), `ambiguous` (several do: a title without a year, a citation that fits several types, or a calendar year that two sessions share), `total`, the `candidates`, each with its `item`, `type`, `year` (a calendar year, also for a regnal-era Act), `number`, `title`, `category` and `how` it was found, and `detail`. A query that no item has is `resolved: false` with no candidates, with one exception: a query that is a title is then given to the title search, and what that finds is listed with `how: "search"`, which is not a resolution, after the same title in other years (for `Data Protection Act 2020`, the Acts of 1984, 1998 and 2018). A candidate is kept only if its title shares a significant word with the query, so a query about something that does not exist often has no candidates at all. A citation of an item that is not held says so and has none.

### Request bodies

The four searches take a JSON body with these fields. A field that is not listed, at the top level or in `filters`, is refused with a 422 that names it, so a filter put beside `query` instead of inside `filters` is an error and is not ignored.

| Field | Meaning |
|---|---|
| `query` | what to look for, in words (required) |
| `limit`, `offset` | the page: 1 to 100 results (10 by default), and how many to skip |
| `mode`, `fusion` | as above |
| `filters` | an object of the conditions below; every one that is set must hold |
| `provisions` | `/legislation/search/content` only: how many of each item's best provisions to show (0 to 10, 3 by default) |

The filters that every search takes:

| Filter | Value |
|---|---|
| `types` | type codes, such as `ukpga`, `uksi`, `asp`, `nisr`; `/legislation/coverage` lists the ones held |
| `categories` | `primary`, `secondary` or `euretained` |
| `legislatures` | `uk-parliament`, `scottish-parliament`, `welsh-parliament`, `ni-assembly`, `ni-parliament`, `gb-parliament`, `old-scottish-parliament`, `irish-parliament`, `church` or `eu` |
| `year_from`, `year_to` | an inclusive range of years |
| `items` | paths such as `ukpga/2018/12` |
| `source_kinds` | `clml`, `pdf_text` or `pdf_vision` |

`/provisions/search` also takes `extent` (`E`, `W`, `S`, `N.I.`: provisions that extend to any), `exclude_status` (`Prospective`, `Repealed`, `Dead`, `Discarded`), `confers_power`, `commentary_types` (`F`, `I`, `C`, `M`, `E`, `P`, `X`), `parts` (`body`, `schedule`, `preamble`...) and `ancestor` (a container's URI). `/notes/search` also takes `note_kinds` (`explanatory_note`, `explanatory_memorandum`, `policy_note`, `executive_note`, `earlier_orders_note`), `forms` (`en_xml`, `en_html`, `pdf_text`, `pdf_raw`, `instrument`) and `has_text`.

A value that a filter does not allow is a 422 that names the value and lists the ones that are allowed, and `/openapi.json` lists them too. Type codes are case-sensitive, as the index holds them.

`extent` matches a provision whose extent includes one of the regions, and also a provision whose extent is not known whose item's legislature can legislate for one of them. An unknown extent is `null` in a result: it is true of every provision of an item read from a PDF, and of many provisions of secondary legislation. The legislatures are, for `E`, `uk-parliament`, `english-parliament`, `gb-parliament`, `church` and `eu`; for `W`, `uk-parliament`, `english-parliament`, `gb-parliament`, `welsh-parliament` and `eu`; for `S`, `uk-parliament`, `old-scottish-parliament`, `gb-parliament`, `scottish-parliament` and `eu`; for `N.I.`, `uk-parliament`, `irish-parliament`, `ni-parliament`, `ni-assembly` and `eu`. So a `null` extent is a guess from the legislature, and a stated one is the site's.

For example, the provisions about a power to make regulations, in Acts of Scotland since 2020 that have not been repealed:

```json
{"query": "power to make regulations", "limit": 5,
 "filters": {"types": ["asp"], "year_from": 2020, "exclude_status": ["Repealed"]}}
```

### Reading a document

The structure leaves out the title page and the signature. A heading group (`P1group`) is not a node of its own: its title, and its status, dates and territorial application, are given to the provisions under it, as the site writes them on the group. Provisions are listed by their URI, which `GET /legislation/provisions` takes back.

A number such as `3` finds provisions of level 1 and the containers numbered `3`, so that it finds section 3 and paragraph 3 of a schedule, and not sub-section (3) of every section; `level` asks for another level. Each match has the headings of the containers above it. A number does not match the numbered paragraphs of the notes that an instrument prints after its text (its explanatory note, and a note as to earlier commencement orders): they are not provisions, and are read as notes. A URI still finds a node of those notes that has one, and the notes are in the structure and in the text of the item.

### Where the text came from

An item with no CLML text is made from its PDF, so its text is a limited copy. `source` in the metadata (`GET /legislation`), and on each search result, says what it was made from:

- `clml`: the CLML of legislation.gov.uk, with everything the site shows.
- `pdf_text`: the text layer of the PDF. The metadata is still the CLML's. The provisions have their text, numbers, headings and the page they start on, and no extent, dates, status or notes. `ocr_layer` in the metadata's `source` says whether the text layer is character recognition laid over page images, and so may hold recognition errors.
- `pdf_vision`: a transcription of the PDF's page images by a vision model, for a PDF with no usable text layer, or a scan. It has the same content as `pdf_text`, and `transcriber` names the model, effort and prompt, and, for pages that a second model made when the first one's response was cut short, those pages and that model.

The provisions of a PDF have ids and URIs made from their printed numbers, as CLML's are (`.../section/12/2`, `.../schedule/2/paragraph/4`), and `page` is the page where each starts. What the first-level provisions are called (section, article, regulation, rule) is a guess from the type of the item and its title. The search filters take `source_kinds` to leave PDF copies in or out.

`GET /legislation/original` returns the file as it was downloaded, with its media type, so that a reader can check a result against the print page. The PDF is the original for both PDF kinds. It is read from the blob store by the hash that `source.content_hash` holds, and is gone, with a 503, between a new download of the item and its next parse.

### Formats

`format` on `/legislation/text`, `/legislation/provisions` and the notes endpoints that return text is `text` (the default, the text that is indexed), `markdown` or `html`; the response says which in its `format` field. Markdown and HTML are rendered from the stored model, so they carry what the plain text leaves out: applied amendments in square brackets, tables, extents of concurrent variants, and the commentaries and footnotes that the text cites, as footnotes at the end (Markdown) or in an `aside` (HTML). HTML is a fragment with `class` and `data-*` attributes for provision kinds, levels, extents and URIs; text is escaped, and only `http(s)` and site-relative addresses are linked. Search results are always plain text. `children=false` leaves out sub-provisions in every format.

### Definitions

The list is only what the source's markup marks as a defined term (a `Term` element with an id), with the paragraph that holds it. Coverage varies: in a sample, every definition of the Acts of the Scottish Parliament was marked, about a tenth of those of statutory instruments, and none of those of Acts of the UK Parliament. An empty list is not evidence that an item defines nothing, so the endpoint's description says that the interpretation provisions should be read too. Where a definition goes on in sub-paragraphs, those are in the provision's text and not in the entry. Terms in text that the item inserts into other legislation (quoted amendments) are not listed.

### Explanatory notes

"Explanatory note" covers two things, and both are notes of the item: they are held in their own collection (`lex_auxiliary`), served by the notes endpoints and found by `/notes/search`.

- Notes published apart from the item, which explain it: the explanatory notes of an Act or Measure, the explanatory memorandum of a statutory instrument or Order, the policy note or executive note of a Scottish instrument. They are not part of the item's text.
- Notes that an instrument prints itself, after its text (form `instrument`): the "Explanatory Note (This note is not part of the Regulations)" that most statutory instruments end with (kind `explanatory_note`), and the "Note as to Earlier Commencement Orders" that a commencement order can print (kind `earlier_orders_note`). They are read from the item's own source and are in the item's text and its structure, as the site shows them on the whole-instrument page. They are not law, so they are not in provision search, which has no record for them, and a number lookup does not find their paragraphs (`GET /legislation/provisions` by URI still reads a node that has one). Their `GET /legislation/notes/original` is the item's own file, as `GET /legislation/original` gives it.

An item has none, one or several notes (a memorandum can be revised and published again, and an instrument can print one note and also have a memorandum). `note` in the notes endpoints is the identity of a note, as `GET /legislation/notes` gives it (the address of the note on the site, or of its PDF), and `key` is the key of one of its passages.

A note is read from one of these forms, and `form` says which:

- `en_xml`: the XML of the notes (Acts to about 2015, the Acts of the devolved legislatures and of Northern Ireland, and some Orders).
- `en_html`: the pages of the notes (Acts from about 2016), one for each division.
- `instrument`: the note an instrument prints after its text, from the item's own CLML or PDF. Its `note` is the URI of the note in the item (such as `.../id/uksi/2020/350/note`), and its one file is the item's own.
- `pdf_text` and `pdf_raw`: a PDF (the memoranda of statutory instruments, Scottish policy and executive notes, and the PDF of an Act's notes when the Act has no other form). A PDF with a text layer is read to text (`pdf_text`). One with no usable text layer is only held as a file (`pdf_raw`, `has_text` false): it has no passages and no text, is found by its title, and `GET /legislation/notes/text` for it is 409.

A passage is the text under one heading, with its numbered paragraphs: the notes on one section, or one heading of an HTML note or of a PDF. The notes of a provision are found by the links that the passages hold, which are made best effort and differ by form (the full rules are in `index.md`):

- XML notes link by the provisions that their headings and text cite. HTML notes link by headings such as `Section 5` or `Part 2` (a `Part 2` under a schedule is that schedule's Part, not the Act's), and by the sections, schedules, parts and schedule paragraphs that their text cites in words (`section 12(3)`, `paragraph 4 of Schedule 2`), which are `mention` links. A passage that names a part, chapter or schedule is linked to it, and so explains the provisions in it.
- The memoranda and policy notes of instruments are linked to the item as a whole, and to no provision. For a provision of such an item `GET /legislation/notes/passages` has no passage, and its `hint` says that the item has notes that are not joined to it; read them with `GET /legislation/notes/text`.
- A heading that is a topic with no number, or a citation that the item has no provision for, is not linked to a provision. Nothing is guessed from words. A heading that begins with a bare number that the item has no section or schedule paragraph for (`66D: Interpretation`) is a provision that the Act inserts into another Act, and is linked to nothing. In the text of an HTML note a citation that goes on to another enactment (`section 5 of the Finance Act 2014`) or follows `new` is not the item's.
- A note describes the Act as enacted. A provision inserted later is not in it, and the note of an amending Act does not link to the provisions it amends in other Acts. `GET /legislation/notes/passages` therefore gives the provision's own `status`, `start` and `end` and the amendments that change it as a whole (`changes`, the amendment notes that insert, substitute, repeal or omit it), and its `hint` says when the provision has been repealed or omitted (or has ended), inserted, substituted or amended since the Act was passed, so that a note is not read as describing current law. The hint is made from the provision's own amendment notes and status, and a provision that an instrument amended without such a note is not flagged.

An empty result for a provision is therefore not evidence that it has no commentary. `match` on a passage says how it is linked to the provision asked for: `title` (its heading names the provision), `container` (its heading names the part, chapter or schedule that holds it) or `mention` (its text cites it, which `mentions=true` includes; the response counts those it left out). Passages are linked to the unit that the index holds as one record (a section with its sub-provisions, or a schedule whose paragraphs are not records of their own), so section 6(2) has the passages of section 6, and a paragraph of such a schedule those of the schedule.

A note search ranks passages by their text, and notes by their title, with the same `mode`, `fusion` and paging as the other searches. A result has the text cut at 2,000 characters, the note, the provisions that its heading names (`explains`) and the addresses to read the whole passage and the whole note. `has_text` chooses the passages of notes that have text (`true`) or the notes that have none (`false`).

`GET /legislation/notes/text` and `GET /legislation/notes/passage` render from the stored note, in the formats above: footnotes of a note are carried as for an item, text is escaped in HTML, and only `http(s)` and site-relative addresses are linked.

`GET /legislation/notes/original` returns the XML (`application/xml`) or PDF (`application/pdf`) that the note was read from, read from the blob store by the hash in the index record, with `Content-Disposition: inline`, `X-Content-Type-Options: nosniff` and a `Content-Security-Policy` that allows nothing: the file is downloaded data and is never run or sniffed. An HTML note is several pages and is not served: the response is JSON with their `urls` on legislation.gov.uk.

### Not yet

Effects (what an item amended and what amended it).
