## The API

The `api` package is a FastAPI application. Search is served from the index; everything else about one document is read from the parsed model that the index points to. It imports `index`, `model` and `utils`, and never `scraper`.

Run it with `uvicorn api.app:create_app --factory`. `LEX_RAW_STORE` (a directory, or `az://account/container`) is required. `LEX_QDRANT_URL`, `LEX_QDRANT_API_KEY`, `LEX_QDRANT_TIMEOUT` (seconds a request to Qdrant may take, 30 by default), `LEX_INDEX_NAME` and `LEX_AUXILIARY_INDEX_NAME` say where the index is (the defaults are the local Qdrant and the `lex_provisions` and `lex_auxiliary` aliases), and `LEX_DOCUMENT_CACHE_SIZE` how many parsed documents are kept in memory. Dense queries need `AZURE_OPENAI_ENDPOINT` and `AZURE_OPENAI_API_KEY`, as for indexing. The interactive description of every endpoint is at `/docs`. The schema at `/openapi.json` is written for a client that has only it, such as an agent: its overview gives the order of work (resolve, search, read the structure, read provisions) and the cautions below (what in force, extent, source and notes do and do not say, the limits of search, what each status code means), and each endpoint, parameter and field says what it needs where it is used. Keep them in step with this document. The schema leaves out the models that no endpoint uses, and shows `cited_by` of an item's metadata (set for EU items) as bare objects.

### Choosing a document

Documents are chosen with the `item` query parameter: a path such as `ukpga/2018/12` or `ukpga/Geo5/22-23/4`, or any legislation.gov.uk URI of the item or of one of its provisions. It is a query parameter, not part of the path, because item paths have a varying number of segments.

The address of a provision is accepted wherever an item is, and so are the other forms of address that the site uses. A word after the address that chooses a version, a language or a format (a date such as `/2020-01-01`, `/enacted`, `/made`, `/prospective`, `/welsh`, `/data.xml`, `/data.pdf`, `/contents`) is ignored, and so is a query string or fragment: **an address always names the latest version of the item, which is the only one held**, whatever version it asks for. A suffix of region names after a provision (`/scotland`, `/england+wales`, `/ni`, `/scotland+ni`; `northern-ireland` is read as `ni`) chooses among the concurrent variants of the provision (see *Reading a document*); it applies to a provision and is ignored on an address of the whole item.

A path that names no item can still be served. The site redirects the calendar year of a regnal-era Act (`ukpga/1931/4` for `ukpga/Geo5/22-23/4`) and the number of a UK, Welsh or Northern Ireland instrument under a type that does not hold it (`uksi/2020/16` for `wsi/2020/16`, which is S.I. 2020/16), and so does the API: the item that is held is returned, and the response names it (`item` in its `document`, or the `id` of the metadata). A provision URI is read the same way. If such a path fits several items (`ukpga/1928/6` can be an Act of either of two sessions) it is 404, and the message lists the candidates; a choice is never made for the caller. `GET /legislation/resolve` is the way to find the path from a citation or a title.

### Endpoints

| Endpoint | Returns |
|---|---|
| `POST /provisions/search` | provisions that match a query, with filters on the document (type, category, legislature, year, item) and on the provision (extent, whether it is in force, status, power-conferring, note types, part, container) |
| `POST /legislation/search` | items found by title, long title and subjects |
| `POST /legislation/search/content` | items found by what their provisions say, each with its best provisions |
| `GET /legislation/resolve?q=` | the items that a citation, title or path names, and the provision if the query gives one |
| `GET /legislation?item=&effects=` | the item's metadata, without its text, and whether the item as a whole is in force (`currency`); for secondary legislation, the Acts and instruments it says it is made under (`made_under`); the unapplied effects are counted, and listed only with `effects=true` |
| `GET /legislation/contents?item=&level=` | the structure: containers, and numbered provisions down to `level`, each with whether it is in force; for the URI of a provision, part or schedule, the structure below it |
| `GET /legislation/text?item=&format=` | the whole text, as plain text, Markdown or an HTML fragment; for the URI of a provision, part or schedule, only its text |
| `GET /legislation/provisions?uri=&format=` or `?item=&number=&part=&format=` | provisions by URI or number, with their text (in the format asked for), whether each is in force, the notes that its text cites (`commentaries`), the headings above them and their children |
| `GET /legislation/definitions?item=&term=` | the terms that the item's markup defines, or those that match a term, and where its interpretation provisions are |
| `GET /legislation/original?item=` | the file the item was made from: its CLML, or the PDF of an item that has no CLML text |
| `POST /notes/search` | passages of explanatory notes, memoranda and policy notes, and of the notes an instrument prints (and notes by their title), with filters on the item and on the note (kind, form, whether it has text) |
| `GET /legislation/notes?item=` | the item's notes: kind, form, title, date, counts of passages, addresses, and where to read each; 404 if the item is not in the index, an empty list if it has no notes |
| `GET /legislation/notes/passages?uri=&mentions=&format=` or `?item=&number=` | the passages of the notes that explain a provision, grouped by note, each tagged with how it matches |
| `GET /legislation/notes/passage?note=&key=&format=` | one passage of a note, whole |
| `GET /legislation/notes/text?note=&format=` | a whole note, as plain text, Markdown or an HTML fragment |
| `GET /legislation/notes/original?note=` | the file a note was read from (XML or PDF; for a note printed in an instrument, the item's own file), or for an HTML note the addresses of its pages |
| `GET /legislation/coverage` | what the index holds: the number of items by type and year, and by source of text (counted over the index, so kept for ten minutes) |
| `GET /health` | whether the index can be read, its embedding, and whether the notes collection exists |

An item that has no text here (its source holds metadata only, `has_text` false in its metadata) answers `text`, `contents` and `definitions` with 200, empty, and a `detail` that says so and gives its address on legislation.gov.uk; `provisions` is a 404 with the same message. An item that is not in the index is 404. The index holds some years of some types, not all of legislation.gov.uk, so `GET /legislation/coverage` says which; a 404 for an item whose type and year it lists means the item is not on the site under that identifier. A provision with no match is 404. An item whose model file is missing is 503, which happens between a parse and the next index stage. A note that is not in the index is 404, and every notes endpoint is 503 while the notes collection does not exist; the rest of the API does not depend on it. A request that Qdrant or the embedding service does not answer (a timeout, a refused connection, a server error) is 503 with a `Retry-After` header and a detail that says to retry. Every error, including an unexpected one (500), is JSON with a `detail`. What to do: a 404 means the identifier or provision is not held (find the path with `GET /legislation/resolve`, and the types and years held with `GET /legislation/coverage`; for a scan or PDF item, check `GET /legislation/original`, as a provision can be missing from a copy); a 422 means the request is wrong and its message names the field and the allowed values, or the 1,000-result limit of a hybrid search; a 409 is a note that is only a file; a 503 is to be retried after the `Retry-After` seconds (or, for a missing model file or notes collection, later).

### Search

A provision search is the index's hybrid search (a semantic and a keyword ranking, joined inside Qdrant), over the provision records. A result has the text of the record, cut at 2,000 characters, with a flag if it was cut; `GET /legislation/provisions` gives the whole text.

There are three searches, one for each job, and each says in its description when to use it. They share the filters, the paging and two options: `mode` (`hybrid`, the default, or `sparse` for the keyword ranking alone, which suits an exact distinctive word or phrase; neither finds an item by its citation, which is `GET /legislation/resolve`) and `fusion` (`dbsf` or `rrf`, how the two ranks of `hybrid` are joined).

- **`/provisions/search`** ranks provisions.
- **`/legislation/search`** ranks the document records, which hold the title, long title and subjects, so it finds an item that the query names, in full or in part, or lists the items on a subject. It does not look at the provisions.
- **`/legislation/search/content`** ranks items by what their provisions say. It is one search over all the records, grouped by item, so an item ranks by its best record and the best provisions of each are returned. The grouping is of the best 1,000 records, so the list of items can end before `offset` plus `limit` is reached. It is for "which Acts deal with this", not for finding an item by name. The long title is returned only when the item's own record is among the best.

A score orders the results of one search and is not comparable between searches, and there is no relevance threshold: a search returns the nearest matches even when nothing in the index answers the question (a case, a guidance document or a bill, which are not held, gets provisions that merely share words), so a client must check that the item or provision answers it. Searches include repealed items and EU-derived ones (`categories` `euretained`) unless filtered. There is no reranker yet.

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
| EU act | `Regulation (EU) 2016/679`, `Regulation (EC) No 1907/2006`, `Directive 2000/78/EC`, `Commission Implementing Decision (EU) 2021/914`, `Regulation (EEC) No 1408/71` | `eur`, `eudr` or `eudn` by the noun; the number and the year are tried in both orders, and a year of two digits is read as 19xx |
| code | `2018 asp 8`, `2014 anaw 5`, `2021 asc 1`, `2010 nawm 4` | that type |
| S.I. | `S.I. 2015/1810`, `SI 2015 No. 1810`, `S.I. 2020/16 (W. 2)`, `S.I. 2005/860 (N.I. 3)` | `uksi`, `wsi`, `nisi` (and `uksro` before 1948), all that have that number |
| other series | `S.S.I. 2002/59`, `W.S.I. 2020/16`, `S.R. 1997 No. 12`, `S.R. & O. 1919 No. 564` | `ssi`; `wsi`; `nisr`, `nisro`; `uksro`, `nisro` |
| path or address | `ukpga/2006/46`, `https://www.legislation.gov.uk/id/ukpga/2006/46/section/3` | the item; a dated, `enacted`, `made` or `data.xml` suffix is ignored |
| title | `Children Act 1989`, `the Companies Act 2006`, `Data Protection Act` | items with that title, compared without case, punctuation, a leading `the`, and the `(repealed ...)` or `(revoked)` suffix of the site; without a year, every year |

Treaties (`eut`) have no year and no number, so they are found by title or path (`eut/teec`). A nickname such as GDPR or REACH is not a citation or a title and is not read.

A `(W. n)` or `(N.I. n)` that the item does not have is not a match, and `detail` says what its number is. A title with its citation after it (`Data Protection Act 2018 (c. 12)`, `Human Tissue (Scotland) Act 2006 (asp 4)`) must agree with it.

The response has `resolved` (an item has what was asked for), `ambiguous` (several do: a title without a year, a citation that fits several types, or a calendar year that two sessions share), `total`, the `candidates`, each with its `item`, `type`, `year` (a calendar year, also for a regnal-era Act), `number`, `title`, `category` and `how` it was found, and `detail`. A query that no item has is `resolved: false` with no candidates, with one exception: a query that is a title is then given to the title search, and what that finds is listed with `how: "search"`, which is not a resolution, after the same title in other years (for `Data Protection Act 2020`, the Acts of 1984, 1998 and 2018). A candidate is kept only if its title shares a significant word with the query, so a query about something that does not exist often has no candidates at all. A citation of an item that is not held says so and has none. A candidate of which the index holds no provision records has a `note` that says so: the latest version on the site is repealed or revoked in full (every provision is elided), or the source is metadata only. `GET /legislation/text` of such an item answers with the same `detail`, as do `contents` and `definitions`.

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
| `items` | exact item paths such as `ukpga/2018/12` (`ukpga/Geo5/22-23/4` for an Act before 1963); a URL, a provision path or the calendar-year alias of a regnal Act matches nothing, and is not an error |
| `source_kinds` | `clml`, `pdf_text` or `pdf_vision` |

`/provisions/search`, `/legislation/search` and `/legislation/search/content` also take `made_under` (see below). `/provisions/search` also takes `extent` (`E`, `W`, `S`, `N.I.`: provisions that extend to any), `in_force` and `in_force_on` (see below), `exclude_status` (`Prospective`, `Repealed`, `Dead`, `Discarded`: leaves out provisions whose `status` has any of them, and nothing else), `confers_power`, `commentary_types` (`F`, `I`, `C`, `M`, `E`, `P`, `X`: provisions with a note of one of those types, described under "Notes on a provision"), `parts` (`body`, `schedule`, `preamble`...) and `ancestor` (a container's URI). `/legislation/search/content` takes `in_force` and `in_force_on` as well, which apply to the provisions it searches. `/legislation/search` does not take them: the records it searches are those of the items, which hold no dates or status of a provision. `/notes/search` also takes `note_kinds` (`explanatory_note`, `explanatory_memorandum`, `policy_note`, `executive_note`, `earlier_orders_note`), `forms` (`en_xml`, `en_html`, `pdf_text`, `pdf_raw`, `instrument`) and `has_text`.

A value that a filter does not allow is a 422 that names the value and lists the ones that are allowed, and `/openapi.json` lists them too. Type codes are case-sensitive, as the index holds them.

`extent` matches a provision whose extent includes one of the regions, and also a provision whose extent is not known whose item's legislature can legislate for one of them. An unknown extent is `null` in a result: it is true of every provision of an item read from a PDF, and of many provisions of secondary legislation. The legislatures are, for `E`, `uk-parliament`, `english-parliament`, `gb-parliament`, `church` and `eu`; for `W`, `uk-parliament`, `english-parliament`, `gb-parliament`, `welsh-parliament` and `eu`; for `S`, `uk-parliament`, `old-scottish-parliament`, `gb-parliament`, `scottish-parliament` and `eu`; for `N.I.`, `uk-parliament`, `irish-parliament`, `ni-parliament`, `ni-assembly` and `eu`. So a `null` extent is a guess from the legislature, and a stated one is the site's.

For example, the provisions about a power to make regulations, in Acts of Scotland since 2020 that are in force:

```json
{"query": "power to make regulations", "limit": 5,
 "filters": {"types": ["asp"], "year_from": 2020, "in_force": true}}
```

### Instruments made under a power

An instrument says in its enacting text which powers it exercises ("in exercise of the powers conferred by sections 108(1) and (5) and 110(6) of the Digital Economy Act 2017"). Nothing else in the data names them, so the index reads that text (`model.legislation.enabling`; the rules are in its docstring) and stores two document fields on every record of the item: `made_under`, the paths of the Acts and instruments named, and `made_under_provisions`, the URIs of the top-level provisions named (`.../id/ukpga/2017/30/section/108`; a sub-section is its section, and a paragraph of a Schedule is its Schedule). Any item can be a parent, an instrument as well as an Act: the Air Navigation (Restriction of Flying) Regulations are made under article 239 of `uksi/2016/765`.

The filter `made_under` takes a list of items or provisions, as paths or legislation.gov.uk addresses, and matches a record that has any of them in either field. An item (`ukpga/2017/30`) matches the instruments made under any provision of it; a provision (`ukpga/2017/30/section/108`, or its address, or `.../section/108/1`) matches those that name that provision. The filter is refused with a 422 for a value that is not an item, a section, article, regulation, rule, paragraph or schedule. It combines with the other filters, so "SIs of 2018 made under the Digital Economy Act 2017" is `{"types": ["uksi"], "year_from": 2018, "year_to": 2018, "made_under": ["ukpga/2017/30"]}`; on `/provisions/search` it restricts the provisions to those of the instruments. A path that is the calendar year of a regnal-era Act is not an alias here: use the item's own path (`ukpga/Vict/59-60/48`).

`GET /legislation` returns `made_under`, which it reads from the stored model when asked: for each parent its `item`, `title`, the `provisions` named (`section 108(1)`, with the top-level `uri` that the filter takes), the `text` of the sentence that names it, and `via`, how the parent was identified (`link` from a citation or a note in the text, `title`, `chapter` from a footnote such as `1984 c.27`, `back_reference` for "that Act").

What it does not find: an instrument that is revoked in whole (the site blanks its preamble), most Northern Ireland Orders in Council (they have no enacting formula), a power that the text gives in a recital ("Whereas by section 9 of ... it is provided") with no words of a power, a parent that the text names only as "the above-mentioned enactments", and a parent that the index does not hold by title (Acts of the Parliament of Northern Ireland that are not indexed, and EU instruments, which are not read). On a sample of 325 instruments drawn at random and read blind, the parents were found with a precision of 91% and a recall of 96%, and the provisions with 90% and 97% (before the rule that leaves out an Act named only for what it amended, which raised the parents to 94% and 96%); it is better for CLML and a PDF with a text layer (parents 97% and 100%) than for a transcribed PDF, mostly old Northern Ireland and UK statutory rules and orders (78% and 89%). About 89% of secondary items have a parent in the index; the sample's reading found 94% with one.

### Reading a document

The structure leaves out the title page and the signature. A heading group (`P1group`) is not a node of its own: its title, and its status, dates and territorial application, are given to the provisions under it, as the site writes them on the group. Provisions are listed by their URI, which `GET /legislation/provisions` takes back.

A number such as `3` finds provisions of level 1 and the containers numbered `3`, so that it finds section 3 and paragraph 3 of every schedule, and not sub-section (3) of every section; `level` asks for another level, and `part` (`body`, `schedule`, `preamble`, `appendix`, `other`) only the provisions in that part of the document: `number=3&part=body` is section 3 alone. A container answers to its label, as `Schedule 2`, `Part 3` or `Chapter 2` (not to `2` or `sch 2`), and `Part 3` is the Part of the body and of every schedule that has one, so add `part=body`. The whole of a container comes back with it (the Data Protection Act's Part 3 is 100 KB): `children=false` lists its heading alone, and `GET /legislation/contents` with the container's URI lists what is in it. A sub-provision is read by its URI, as `.../section/3/2`; `level=2` finds sub-section `(2)` of every section. The introduction of an item, which is its preamble or the enabling powers and citation of an instrument, is at `<item URI>/introduction`. Each match has the headings of the containers above it. A number does not match the numbered paragraphs of the notes that an instrument prints after its text (its explanatory note, and a note as to earlier commencement orders): they are not provisions, and are read as notes. A URI still finds a node of those notes that has one, and the notes are in the structure and in the text of the item.

`GET /legislation/text` and `GET /legislation/contents` are of the whole item, unless `item` is the URI of a provision, a part or a schedule. Then `text` is the text of that provision and everything below it, as `GET /legislation/provisions` has it, with the provision's address in `uri`, and `contents` is the structure below it, down to `level` (or the provision's own level, if that is deeper). A URI that the item does not have is a 404. A whole Act is megabytes of text and hundreds of kilobytes of structure, so a part is the better request.

**Concurrent variants.** A provision can have several versions that differ by extent, such as section 34 of the Environmental Protection Act 1990, which has one for England and Wales and one for Scotland. They share a URI and are told apart by their extent; the site gives each an address that ends in the regions (`/ukpga/1990/43/section/34/scotland`, `/section/34/england+wales`). The API lists every version: `contents` has a node for each, `provisions` returns each, and both give the `variant` suffix, which is also the end of the `url` of a provision. A suffix after the URI in `uri=` or `item=` returns the versions whose extent covers every region named, which is how the site chooses: `/england` finds the England and Wales version, and `/scotland` a Scotland and Northern Ireland one. A suffix that no version covers is a 404, and a URI with no suffix returns all versions. In the text of a whole item, or of a part, each version of a provision that has variants starts with a line that names its extent, `[Extent: E+W]` in plain text and `*Extent: E+W*` in Markdown (HTML has `data-extent` and the class `variant` on each); the extents of the other provisions are not shown there, but `extent` of each provision in `provisions` and `contents` is. A provision read alone is rendered alone, without the text of its other versions. HTML ids are unique in what is returned, except those of defined terms that the source repeats: what is inside a variant has none.

### Whether something is in force

The index holds the latest text of each item, with what the source says about each provision. Three fields of a provision carry that, and none of them is "in force" by itself:

- `status`: what the source states, one or more of `Prospective` (not yet in force; the site also gives it to some provisions that have since been omitted, which then have no text), `Repealed`, `Dead` and `Discarded`. An empty `status` means that the source states none. It does not mean that the provision is in force: the source often states no status for a provision that was repealed, and shows only an `end` date or the dots of the repeal.
- `start`: the date on which the current text of the provision took effect. It is the start of this version of the text, which an amendment or a commencement sets, so it is not the date on which the provision first came into force: a section in force since 2018 and amended last month has last month's date. For a repealed provision it is the date of the repeal. It is null for a provision that has not changed since enactment, and for every provision of an item made from a PDF.
- `end`: the date from which the text no longer has effect. The provision is not in force on that date or after (the site's version of the item for that day does not show it as in force). It is null if the source gives none.

A provision's dates and status are its own, or those of its heading group (`P1group`) when it has none; they are not inherited from the part or schedule above it. Both dates are in the CLML as `RestrictStartDate` and `RestrictEndDate`.

`in_force` is the answer worked out from them, for today, on every provision that the API returns (`/provisions/search`, `/legislation/search/content`, `/legislation/provisions` and the nodes of `/legislation/contents`). It is `false` if the provision has a status, has an `end` that is today or earlier, or has a `start` after today. In a response that reads the provision itself (`/legislation/provisions` and `/legislation/contents`, not a search hit) it is also `false` if the text is nothing but the dots of a repeal, which is how many repealed provisions look. If none of that holds it is `true` for an item that is revised (`status` `revised` in its record, from CLML), because the site applies later changes to those, and `null` for an item as made or as enacted (`final`), or made from a PDF, whose later changes are not applied or not known. A `null` is "not known". It does not say that the provision is in force or that it is not.

The filters `in_force` and `in_force_on` put the same test to the index. `in_force: true` keeps the provisions that are not known to be out of force on the date: those with no status, no `end` on or before it and no `start` after it. A provision with no dates passes, which includes every provision of an item as made and made from a PDF (their `in_force` is `null` in the result), so add `source_kinds: ["clml"]` to leave the PDF copies out. `in_force: false` keeps the provisions that are known to be out of force. The date is today in UTC, or `in_force_on`; `in_force_on` on its own is `in_force: true`. Only the latest text of a provision is held, so for a past date the filter asks whether the current text was in force then: a provision whose text has been amended since has a `start` after the date and is not found, though an earlier text of it was in force. `exclude_status` is not the same: it tests `status` alone, and so leaves out nothing that the source marks only by an `end` date or by dots. A hit's own `in_force` is always for today, whatever the filter's date.

Partial commencement is not in any of these. A provision in force "for specified purposes" has no status and its `start` is the date of that commencement; the notes (`commentaries`) say so. The changes that the editors have not yet applied to the text (`unapplied_effects` in `GET /legislation`) are not in them either, and an unapplied change is not a change that is not in force.

For an item as a whole:

- `GET /legislation` gives `currency`: `in_force` (`false` if the item has ended or has not started, `true` if any of it is in force, `null` if that is not known), `ended` (the date it ended, when known), `basis` (where that is read from) and the counts `provisions` and `provisions_not_in_force`, of the numbered provisions (sections, articles, rules and the paragraphs of schedules). The evidence is taken in this order: a status or an end date on the whole text (the root or the body, as for `ukpga/1984/35`, whose body ended on 1.3.2000, and `uksi/2020/684`, which is `Repealed` throughout); the mark that the site adds to the title of an item it knows has ended (`(repealed 1.3.2000)`, `(Repealed)`, `(revoked)`, `(expired)`); then whether every numbered provision is known not to be in force (`ukpga/1976/74`, whose provisions all have an `end`). An item that none of these shows to have ended is `true` if it is revised and `null` if not. An item that is repealed in part is `true`, so read the counts: the Data Protection Act 1998 has 279 of 285 provisions not in force.
- A hit and the `document` of any response have `in_force`, which is `false` if the title has the mark of an item that has ended, and `null` if it does not. That is all that a search can tell without reading the item, and `null` does not mean that the item is in force: the Data Protection Act 1998 has no mark.

### Notes on a provision

The site prints notes with a provision, and they say how, when and by what it changed. `GET /legislation/provisions` lists the ones that the provision's text cites as `commentaries`, in the order they first appear (the same order in which the Markdown and HTML renderings number them, and under the same `label`, such as `F3`). A note has its `id`, `label`, `type`, `text` (plain text, with its dates) and `citations`: what it cites, each with the words of the citation, the `/id/` URI of the item or provision, the `item` path, and `operative` if the markup marks it as the provision of an amending item that makes the change. For an amendment (`F`) the citations are the provision that was amended, the amending item and its provisions, and the instrument that brought the change into force: "S. 3(8) omitted (30.9.2026) by virtue of Data (Use and Access) Act 2025 (c. 18), ss. 118(3), 142(1); S.I. 2026/1015, reg. 2(b)" is `ukpga/2018/12/section/3/8`, `ukpga/2025/18` (with `section/118/3` operative) and `uksi/2026/1015`.

The types are those that the site prints under its headings:

| Type | The site's heading | What it is |
|---|---|---|
| `F` | Textual Amendments | words inserted, substituted or omitted, or the provision repealed, by an enactment that the note cites |
| `C` | Modifications etc. (not altering text) | an application, exclusion or modification that leaves the text as it is |
| `I` | Commencement Information | when, and by what, the provision came into force |
| `M` | Marginal Citations | the year and number of an Act or instrument that the text names, such as `1981 c. 61.` It is a citation, not an amendment |
| `E` | Extent Information | such as the extent of one of two versions of a provision for different parts of the UK |
| `P` | Subordinate Legislation Made | instruments made under the provision |
| `X` | Editorial Information | a caveat, such as that a schedule's text is as originally enacted and has not been updated |

A provision's list is those of its own text and, unless `children` is false, of its sub-provisions, so the notes of a section with many amended subsections are many (the Data Protection Act 2018, section 3, has 16 amendment notes), and one note that several subsections cite is listed once. A note attached to a part, chapter or schedule that holds the provision (the site's "Part I modified by ..." notes) is on that container's response and not on the provision's. The `commentaries` of a response add to its size: in a sample of provisions the response was 1.7 to 2.9 times as large (`number=8` in the Data Protection Act 2018, which is section 8 and paragraph 8 of 16 schedules, with their sub-provisions: 31 KB without and 57 KB with), and `commentaries=false` leaves them out. The notes are in every format, as they are in the text of the Markdown and HTML ones. The number of notes is not the number of changes: one note covers an amendment made by several provisions, and the editors' list of effects (`unapplied_effects`, and the changes pages of the site) is another count.

### Where the text came from

An item with no CLML text is made from its PDF, so its text is a limited copy. `source` in the metadata (`GET /legislation`), and on each search result, says what it was made from:

- `clml`: the CLML of legislation.gov.uk, with everything the site shows.
- `pdf_text`: the text layer of the PDF. The metadata is still the CLML's. The provisions have their text, numbers, headings and the page they start on, and no extent, dates, status or notes. `ocr_layer` in the metadata's `source` says whether the text layer is character recognition laid over page images, and so may hold recognition errors.
- `pdf_vision`: a transcription of the PDF's page images by a vision model, for a PDF with no usable text layer, or a scan. It has the same content as `pdf_text`, and `transcriber` names the model, effort and prompt, and, for pages that a second model made when the first one's response was cut short, those pages and that model.

The provisions of a PDF have ids and URIs made from their printed numbers, as CLML's are (`.../section/12/2`, `.../schedule/2/paragraph/4`), and `page` is the page where each starts. What the first-level provisions are called (section, article, regulation, rule) is a guess from the type of the item and its title. The search filters take `source_kinds` to leave PDF copies in or out.

`GET /legislation/original` returns the file as it was downloaded, with its media type, so that a reader can check a result against the print page. It is served as data that is never run or sniffed: with `Content-Disposition: inline`, `X-Content-Type-Options: nosniff` and a `Content-Security-Policy` that allows nothing. The PDF is the original for both PDF kinds. It is read from the blob store by the hash that `source.content_hash` holds, and is gone, with a 503, between a new download of the item and its next parse.

### Formats

`format` on `/legislation/text`, `/legislation/provisions` and the notes endpoints that return text is `text` (the default, the text that is indexed), `markdown` or `html`; the response says which in its `format` field. Markdown and HTML are rendered from the stored model, so they carry what the plain text leaves out: applied amendments in square brackets, tables, the extent of concurrent variants (plain text names it too, on the line before each variant), and the commentaries and footnotes that the text cites, as footnotes at the end (Markdown) or in an `aside` (HTML). HTML is a fragment with `class` and `data-*` attributes for provision kinds, levels, extents and URIs; text is escaped, and only `http(s)` and site-relative addresses are linked. Search results are always plain text. `children=false` leaves out sub-provisions in every format.

### Definitions

The list is only what the source's markup marks as a defined term (a `Term` element with an id), with the paragraph that holds it. Coverage varies. Acts of the Scottish Parliament mark nearly every definition, and Acts of the UK Parliament mark many of theirs: the Equality Act 2010 has 187 entries, the Data Protection Act 2018 299 and the Companies Act 2006 467. In a sample about a tenth of the definitions of statutory instruments were marked, and many instruments have none. A definition that the source does not mark is not listed (the Equality Act's "detriment", the Companies Act's "subsidiary"), nor is a term with no id, such as one that an amendment inserted (the Data Protection Act's "the Commission", in section 3(8A)), nor a term in text that the item inserts into other legislation (a quoted amendment). So a term that is not listed may still be defined: read the interpretation provisions. Where a definition goes on in sub-paragraphs, those are in the provision's text and not in the entry, and a term defined for several purposes has an entry for each.

A whole list is up to 124 KB (the Companies Act 2006), so `term=` asks for one: it matches the term itself, then longer terms that contain it, without case or quotation marks, each group in document order, and `limit` caps the entries (`total` is the number that matched). `match` is `exact` if entries define the term itself, `partial` if only longer terms were found, and absent if none. Unless the match is `exact`, or if the list is empty, `interpretation` gives up to twelve provisions of the item whose headings mark them as interpretation or definitions, with those that index the defined expressions first (Schedule 28 and section 214 of the Equality Act, Schedule 8 and sections 1174 and 1262 of the Companies Act), then the general ones: where a term that is not listed would be defined.

### Metadata

`GET /legislation` returns everything but the text. The effects of other legislation that have not been applied to the text yet (`unapplied_effects`) can be hundreds of kilobytes for an Act that is much amended (646 KB for the Taxes Management Act 1970, against 2 KB without them), so they are counted in `unapplied_effects_count` and listed only with `effects=true`.

### Explanatory notes

"Explanatory note" covers two things, and both are notes of the item: they are held in their own collection (`lex_auxiliary`), served by the notes endpoints and found by `/notes/search`.

- Notes published apart from the item, which explain it: the explanatory notes of an Act or Measure, the explanatory memorandum of a statutory instrument or Order, the policy note or executive note of a Scottish instrument. They are not part of the item's text.
- Notes that an instrument prints itself, after its text (form `instrument`): the "Explanatory Note (This note is not part of the Regulations)" that most statutory instruments end with (kind `explanatory_note`), and the "Note as to Earlier Commencement Orders" that a commencement order can print (kind `earlier_orders_note`). They are read from the item's own source and are in the item's text and its structure, as the site shows them on the whole-instrument page. They are not law, so they are not in provision search, which has no record for them, and a number lookup does not find their paragraphs (`GET /legislation/provisions` by URI still reads a node that has one). Their `GET /legislation/notes/original` is the item's own file, as `GET /legislation/original` gives it.

An item has none, one or several notes (a memorandum can be revised and published again, and an instrument can print one note and also have a memorandum). `note` in the notes endpoints is the identity of a note, as `GET /legislation/notes` gives it (the address of the note on the site, or of its PDF), and `key` is the key of one of its passages.

A note is read from one of these forms, and `form` says which:

- `en_xml`: the XML of the notes (Acts to about 2015, the Acts of the devolved legislatures and of Northern Ireland, and some Orders).
- `en_html`: the pages of the notes (Acts from about 2016), one for each division.
- `instrument`: the note an instrument prints after its text, from the item's own CLML or PDF. Its `note` is the URI of the note in the item (such as `.../id/uksi/2020/350/note`), and its one file is the item's own.
- `no_english`: a note that the site has only in Welsh. It is kept as a record (`has_text` false) with no passages and no text, is found by its title, and `GET /legislation/notes/text` for it is 409.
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

The effects that have been applied to the text (what an item amended and what amended it): only the effects not yet applied are given, by `GET /legislation`.
