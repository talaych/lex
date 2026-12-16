## Feeds from legislation.gov.uk

Legislation.gov.uk publishes machine-readable data about legislation. This document records what the feeds are, what they return, and what Lex uses them for. [The official documentation is here.](https://legislation.github.io/data-documentation/formats/atom.html)

All feeds are Atom, paginated with `next` links and OpenSearch elements (`totalResults`, `startIndex`, `itemsPerPage`). No authentication is needed.

### Listing feeds
Lists of legislation, which Lex's bulk scraper walks. They can be narrowed by type and year, e.g. `/ukpga/data.feed`, `/uksi/2020/data.feed`, or `/all/data.feed` for everything of the main types.

Each entry is one item of legislation, identified by its `/id/` URI, with its title, type, year, number, enactment or made date, subject tags, long title, and links to every available format (XML, RDF, AKN, HTML, PDF) and its table of contents. 

An entry says that an item exists; it does not say which version is current or whether CLML is available. An item that exists only as a PDF is listed like any other, and its `data.xml` answers 200 with a metadata-only document.

A feed also carries facets: counts by type and by year. These are the cheapest way to know how many items to expect. `/{type}/data.feed?results-count=1` returns one entry and the year facets of the type (`facetYear`, the bar chart of the type's page), so the count for every year of a type is one request.

The facets can disagree with the entries:
* `/uksi/data.feed` and `/uksi/{year}/data.feed` are grouped feeds that also list `wsi` and `nisi` items. Their year facets total all three types, and `facetType` carries the count of each type on its own (the `uksi` value is the count of `uksi` items alone).
* An item can be listed under two years, so year totals can exceed the type's total (`ukla/Vict/16-17/163` is under both 1852 and 1853, and so year sum for `ukla` is one more than the count in `/all`).

Pages hold 20 entries by default; `results-count` raises this (200 and 1000 both work). 

Surprisingly, `leg:morePages` on a first page is not a page count (it said 12 for a feed of about 880 pages), and there is no `last` link; `os:totalResults` is on year-level feeds but not on `/all/data.feed` or `/ukpga/data.feed`. 

Pages are newest first, so paging a type feed does not walk its years in order. Pages are asked for with `page=N` (the first page has no `page` parameter), and a walk ends at the first page with no `next` link or no entries.

From the listings, we get the following information about types, from `/all/data.feed`, the per-type feeds and the table of legislation types on `/developer/uris`:
* `/all/data.feed` has 30 type facets (`eur`, `uksi`, `eudn`, `ukla`, `nisr`, `ukpga`, `ssi`, `nisro`, `wsi`, `eudr`, `apgb`, `ukppa`, `aep`, `nisi`, `asp`, `uksro`, `apni`, `gbla`, `ukcm`, `nia`, `ukmo`, `aosp`, `ukci`, `aip`, `anaw`, `asc`, `mwa`, `eut`, `mnia`, `ukmd`, in descending order of size), and for `eur` and `eudn` four more facets (`ukamended=true` and `ukamended=false`) that count the same items again.
* Four more types have feeds of their own and are not in the `/all` facets: impact assessments `ukia` and the draft instruments `ukdsi`, `sdsi` and `nidsr`. Their feeds list items up to 2027 (the draft and impact assessment feeds carry future years).
* `/developer/uris` also lists `gbppa` (Great Britain private and personal Acts, 1707 to 1800), `wdsi` (Welsh draft statutory instruments) and `nidsi` (Northern Ireland draft Orders in Council). `/gbppa/data.feed` and `/wdsi/data.feed` are valid feeds with no items. `/nidsi/data.feed` answers 404, as does an invented code (`/zzzz/data.feed`), so `nidsi` has no feed and is not in the registry.
* The EU treaties (`eut`) are five items with slug ids and no year or number (`/id/eut/teu`, `teec`, `euratom`, `eea-agreement`, `withdrawal-agreement`). `/eut/data.feed` has no year facets, and guessed `/eut/{year}/{number}/data.xml` addresses return 404.
* Impact assessments are not `Legislation` documents: `/ukia/{year}/{number}/data.xml` answers 200 with a short document (about 2 KB) whose root is `ImpactAssessment`, with the PDF as its only alternative.

### Publication log
`/update/data.feed` records every publication, republication and withdrawal of a resource on the site, which is what Lex's update scraper reads. It can be filtered by date, content type, document type, year, number, format, language and more.

An entry names the exact resource published (including which version, e.g. a revised point in time), its format, and whether it is new or a republication. Content types are `legislation`, `associated-documents`, `changes` and `draft`. Pages hold 20 entries. The `associated-documents` part, which Lex reads for explanatory notes, is described under Related documents.

Known quirk: the `next` link on the first page is malformed (it appends `?page=2` to a URL that already has a query, and following it returns the first page again). The `next` link of later pages is well formed. Page numbers should be built (`page=N`) rather than followed.

### Changes to legislation (effects)
`/changes/affected/{type}/{year}/{number}/data.feed` lists the effects on an item (what amended it, and how), and `/changes/affecting/...` those it has on others. Each entry is one effect, with the provisions involved, the kind of change, whether it has been applied, and in-force dates. Pages hold 50 entries.

The publication log only signals that an item's effects were updated; the effects themselves are fetched from these feeds.

### Versions
An item can have many versions: the enacted or made version, and dated revised versions ('points in time'). `/{type}/{year}/{number}/resources/data.xml` returns the item's metadata without its text, including one `hasVersion` link per version, oldest first. The same metadata sits at the top of every `data.xml`. For example, `ukpga/2020/17` has 53 versions, and `ukpga/2003/44` has 205.

Versions are fetched by path:
* `/data.xml` is the latest revised version, or the original version if there is no revised one. For an item with only the original version the server redirects (HTTP 307) to the original's own address: `/enacted/data.xml` for primary legislation, `/made/data.xml` for secondary, `/adopted/data.xml` for EU items, `/created/data.xml` for ministerial orders (`ukmo`) and `/sld/created/data.xml` for church instruments (`ukci`).
* `/enacted/data.xml` and `/made/data.xml` are the original version.
* `/{yyyy-mm-dd}/data.xml` is whichever version was in force on that date. Dates before the first version return 404, and dates after the latest return the latest version, so there is no separate prospective version to fetch. Welsh versions are under `/{date}/welsh/`.

The first revised version of an older Act is dated 1991-02-01, not its enactment date. The listing feed already shows whether an item has revised versions: the default link ends in `/enacted` or `/made` if not, and in the date of the latest version if so.

A response echoes the date requested, so the interval a version really covers is read from its metadata (`dct:valid`, `RestrictStartDate`, `RestrictEndDate`). Neighbouring versions are linked by `dct:replaces` and `dct:isReplacedBy`.

### Related documents
Associated documents are separate from the legislation's own XML. Kinds include:
* Explanatory notes (Acts), and explanatory memoranda (SIs, including drafts).
* UK Impact Assessments (`ukia`), which are items in their own right and can be attached to more than one piece of legislation.
* Scottish policy notes and impact assessments, correction slips, tables of origins, and miscellaneous 'other documents'.

A legislation item's metadata lists its associated documents (`ukm:Notes`, `ukm:ImpactAssessments`, `ukm:CorrectionSlips`), so these links come with the item's own metadata. `/ukia/data.feed` lists impact assessments with their parents.

Formats differ by kind. Impact assessments, correction slips and most other documents are PDFs (a few are videos). Explanatory notes take three forms, described next.

#### Explanatory notes
The notes of an item can be XML (`en.xsd`), static HTML or PDF, and the metadata does not say which. Every announced note has the same `ukm:Notes` entry, and `ukm:Notes/ukm:Alternatives` lists its PDF (see `working_notes/clml.md`).

* **XML**: Common for UK Acts from 1999 to about mid-2015, and the Acts of the Scottish, Welsh and Northern Ireland legislatures to date, and Northern Ireland Orders in Council 2002 to 2009 (explanatory memoranda). Each paragraph of an XML note cites the provisions it explains.
* **HTML**: UK Acts from about 2016: every Act of 2016 or later that had a notes route was HTML, and none had XML. The pages have headings and no links to provisions. No HTML notes were found for a type other than `ukpga`, though not every type was probed.
* **PDF**: the only form of the explanatory memoranda of UK statutory instruments (`uksiem`, also on `nisi`) and Northern Ireland ones (`nisrem`), and of the Scottish executive notes (`ssien`, 2005 to 2011) and policy notes (`ssipn`, from 2013, with `ssirpn` for a revised one). An item can have more than one (`_001`; "Revised ... Explanatory Memorandum"). The PDFs of Acts' notes (`ukpgaen`, `aspen`, `niaen`, `anawen`, `ascen`, `mwaen`, from 2005 for UK Acts) repeat the XML or HTML notes. Welsh Acts and Measures list an `_en` and a bilingual `_mi` PDF. Welsh statutory instruments list no memorandum. Most are typeset with a text layer. In a sample of 172 PDFs of notes and neighbouring documents, 5 were scans with a recognition layer: 4 EU correction slips and one other document (`nisrod_20260204`).
* **None**: the Finance and Appropriation Acts and some others have no notes at all, and an announced note can be only a PDF (`ukpga/2022/42`).

Secondary legislation usually also prints an Explanatory Note in its own text, after its schedules ('This note is not part of the Order'), and commencement orders often add a Note as to Earlier Commencement Orders. These are elements of the item's own XML (`ExplanatoryNotes` and `EarlierOrders`; see `working_notes/clml.md`), not associated documents, and are distinct from the explanatory memorandum PDF, so they must be read out of the legislation document.

Routes, for an item `/{type}/{year}/{number}`:
* `/notes/data.xml` is the whole XML note, English, in one request (the largest seen is 1.9 MB). There are also `/notes/contents/data.xml`, `/notes/division/{d}/data.xml` and, for one section, `/section/{s}/notes/data.xml`.
* `/notes/division/{k}/index.htm` is one page of an HTML note. `/notes/contents` redirects to division 1. The left-hand table of contents of every page links to every division as `../{k}/index.htm`, so division 1 lists them all. Divisions are a flat sequence (8 to 29 in 9 Acts), and one past the end is a 404. There is no single-document route (`data.htm` and `data.pdf` are 404) and no per-section one.
* A PDF is named by the item's metadata, not by a pattern that holds in general (`/pdfs/ukpgaen_{year}{number:04}_en.pdf`, `/pdfs/uksiem_{year}{number:04}_en.pdf`).

The status of a request does not say whether there is a note. `/notes/data.xml` of an item whose notes are only a PDF answers 200 with an `EN` that holds only metadata (2 to 4 KB), a stub, and so do `/memorandum/data.xml` of an instrument and the section route of an HTML note. `/notes/data.xml` of an item with HTML notes, or with none, is a 404. Check for `ExplanatoryNotes/Body`, not the status. The `DocumentURI` of the `Note` in the item's metadata predicts it (see `working_notes/clml.md`).

The Welsh XML note is at `/notes/welsh/data.xml`. It has the same `IdURI` as the English one, and `?language=cy` is ignored, so a note is not identified by `IdURI` alone.

The headers of a note say nothing of its content. `Last-Modified` and `ETag` of the HTML pages are the time of the site's deployment (every page of every Act, 2015 to 2026, showed one time). `dc:modified` of an XML note is a processing date, not the date of the PDF. The `Date` in the `meta` of an HTML page is its publication date, which can be months after Royal Assent (the PDF is available at Royal Assent). The text is what changes, so change is detected by a hash of the content.

#### Publication log of associated documents
`/update/associated-documents/data.feed` is the part of the publication log for associated documents. It starts on 5 July 2023 (its earliest entry is an explanatory memorandum of `uksi/2023/751`), so it is for updates: it cannot list the documents that already existed, and an event before that date is not recoverable, including whether a note was republished. It takes filters, among them `event`, `format` (`xml`, `pdf` or `html5`) and `republished`, and Lex reads the whole stream and chooses the note events itself. An entry's `Item_Published` is the resource, and `dc:identifier` is its item. Counts of events, not of documents, when last made: 10,278 published (10,017 PDF, 175 XML, 86 HTML5) and 322 withdrawn.

What it carries for notes:
* `xml`: the notes of Scottish and Northern Ireland Acts (`.../notes/data.xml`), often published two or three times in a day. It does not carry the XML notes of UK Acts or Welsh ones.
* `html5`: the notes of UK Acts, one event for each Act, at `.../notes/division/1/index.htm`. In the first page of 20, all were new, none was republished, and there was no withdrawal of HTML notes.
* `pdf`: explanatory memoranda and policy notes of instruments, with the PDFs of every other kind of associated document. An impact assessment has two entries, one for each side of its association.

### Other formats and responses
Legislation is available as CLML XML (`data.xml`), Akoma Ntoso (`data.akn`), HTML (`data.htm`, `data.xht`, `data.html`), RDF and PDF. Redirects are normal, e.g. `ukpga/1931/4` redirects to `ukpga/Geo5/22-23/4`, so the canonical identity comes from the final URL.

A status of 200 does not mean that the body is a `Legislation` document. A `/notes/data.xml` request can return metadata only, and `/ukia/.../data.xml` returns an `ImpactAssessment` root. Check the root element, not only the status, before storing or parsing a response.

Error pages are HTML, not XML. A 404 (a real "not found": a date before the first version, an invented code) returns `text/html;charset=utf-8` of about 12 KB, and so does a 500. XML responses are `application/xml;charset=utf-8` and feeds `application/atom+xml;charset=utf-8`. An HTTP 500 body must not be saved as `.xml`. Requests occasionally return a transient HTTP 500, seen on dated versions and notes requests that had not been cached (`X-Cache: Miss` on the first hit); retrying succeeded (in one case on the third try).

### Caching and change signals
Feeds and documents come through CloudFront.
* The query string is part of the cache key. A throwaway parameter (`cb=<unique value>`) forces `X-Cache: Miss` and a freshly generated response, with the same entries and no trace of the parameter in the feed's links; repeating the value gives a hit. A `Cache-Control: no-cache` request header is ignored.
* Listings carry `Cache-Control: max-age=3600` and can be an hour stale. The publication log carries `max-age=300`, so it is at most five minutes stale.
* A listing entry's `<updated>` and the `dc:modified` of its document move on editorial changes without a new version date: a revised item's latest version can be weeks or months older than both. A trigger keyed on the version date (the default link of the entry) misses such changes. `<updated>` can also move when `dc:modified` does not, so it is a trigger, not proof of a change. `?sort=modified` is honoured on type listings.
* `Last-Modified` equals `dc:modified` at the level of the day. The CLML documents sampled had no `ETag`, so a conditional request is not a way to check for change.
* The same content can come back in a different byte order: regenerating `ukpga/2026/22` changed only the order of the attributes of its `UnappliedEffect` elements. A hash of the bytes can report a change that is not one, so it can show that a document is unchanged but not that it has changed.

### Source oddities
Items that are odd at the source and are served as they are:
* `/ukpga/Geo5Sess2/13/3` and `/ukpga/Geo5Sess2/13/4` answer with HTTP 300, a choice between the address and the plain `/ukpga/Geo5/13/{n}`, which the site cannot tell apart. The text is that of the plain address.
* `uksi/1997/1953` has metadata only (`NumberOfProvisions="0"`) and lists no PDF. `eur/1972/2813` has no XML and lists no PDF either.
* `ukla/Edw7/9/112` answers its XML with HTTP 500.
* The PDF of `nisro/1933/131` is corrupt (truncated) and cannot be read.

### Rate limits
No limit was reached:
* About 350 HTTP requests (288 requests, of which 153 were for documents and 135 for feeds, and 60 redirect hops) were sent strictly one after another at one per 1.05 seconds. Every response was 200 except the two real 404s for guessed treaty addresses. There was no 403, no 429, no 5xx and no retry. An earlier exploration of about 75 requests also met no limit.
* The fastest rate that was sustained is about 0.95 requests a second, which was the ceiling chosen. Faster rates and concurrent requests were not tried.
* No response carries a rate-limit header: no `Retry-After`, `X-RateLimit-*` or `RateLimit-*`. Responses come through CloudFront (`X-Cache`), and are cacheable (`Cache-Control: max-age=3600`, with `Last-Modified`).
* Latency had a median of 0.12 s and a 95th percentile of 0.83 s, with a maximum of 16.4 s. Documents that are cached return in 10 to 30 ms. Cold large documents are slow: a 5 MB Act as enacted (`ukpga/2006/46/enacted`) took 9.5 s, and a listing of 1000 entries (`results-count=1000` on `/ukpga/`, 2.2 MB) about 5 s.
* None of the 153 document requests in the larger sample returned a 500. They were all undated or original-version requests, and the 500s seen earlier were on dated versions and notes.
