> **Note:** this document was drafted by AI and is not primarily written by the project author, unlike `legislation.md`. It is a work in progress that is being filled in as the feeds are explored.

## Feeds from legislation.gov.uk

Legislation.gov.uk publishes machine-readable data about legislation. This document records what the feeds are, what they return, and what Lex uses them for. [The official documentation is here.](https://legislation.github.io/data-documentation/formats/atom.html)

All feeds are Atom, paginated with `next` links and OpenSearch elements (`totalResults`, `startIndex`, `itemsPerPage`). No authentication is needed.

### Listing feeds
Lists of legislation, which Lex's bulk scraper walks. They can be narrowed by type and year, e.g. `/ukpga/data.feed`, `/uksi/2020/data.feed`, or `/all/data.feed` for everything of the main types.

Each entry is one item of legislation, identified by its `/id/` URI, with its title, type, year, number, enactment or made date, subject tags, long title, and links to every available format (XML, RDF, AKN, HTML, PDF) and its table of contents. An entry says that an item exists; it does not say which version is current or whether CLML is available. An item that exists only as a PDF is listed like any other, and its `data.xml` answers 200 with a metadata-only document of about 2 KB (48 of the 148 documents in a sample across the types were like this).

A feed also carries facets: counts by type and by year. These are the cheapest way to know how many items to expect.

Pages hold 20 entries by default; `results-count` raises this (200 and 1000 both work). `leg:morePages` on a first page is not a page count (it said 12 for a feed of about 880 pages), and there is no `last` link; `os:totalResults` is on year-level feeds but not on `/all/data.feed` or `/ukpga/data.feed`. Pages are newest first, so paging a type feed does not walk its years in order.

What the listings show about types, from `/all/data.feed`, the per-type feeds and the table of legislation types on `/developer/uris`:
* `/all/data.feed` has 30 type facets (`eur`, `uksi`, `eudn`, `ukla`, `nisr`, `ukpga`, `ssi`, `nisro`, `wsi`, `eudr`, `apgb`, `ukppa`, `aep`, `nisi`, `asp`, `uksro`, `apni`, `gbla`, `ukcm`, `nia`, `ukmo`, `aosp`, `ukci`, `aip`, `anaw`, `asc`, `mwa`, `eut`, `mnia`, `ukmd`, in descending order of size), and for `eur` and `eudn` four more facets (`ukamended=true` and `ukamended=false`) that count the same items again.
* Four more types have feeds of their own and are not in the `/all` facets: impact assessments `ukia` and the draft instruments `ukdsi`, `sdsi` and `nidsr`. Their feeds list items up to 2027 (the draft and impact assessment feeds carry future years).
* `/developer/uris` also lists `gbppa` (Great Britain private and personal Acts, 1707 to 1800), `wdsi` (Welsh draft statutory instruments) and `nidsi` (Northern Ireland draft Orders in Council). `/gbppa/data.feed` and `/wdsi/data.feed` are valid feeds with no items. `/nidsi/data.feed` answers 404, as does an invented code (`/zzzz/data.feed`), so `nidsi` has no feed and is not in the registry.
* The EU treaties (`eut`) are five items with slug ids and no year or number (`/id/eut/teu`, `teec`, `euratom`, `eea-agreement`, `withdrawal-agreement`). `/eut/data.feed` has no year facets, and guessed `/eut/{year}/{number}/data.xml` addresses return 404.
* Impact assessments are not `Legislation` documents: `/ukia/{year}/{number}/data.xml` answers 200 with a short document (about 2 KB) whose root is `ImpactAssessment`, with the PDF as its only alternative.

### Publication log
`/update/data.feed` records every publication, republication and withdrawal of a resource on the site, which is what Lex's update scraper reads. It can be filtered by date, content type, document type, year, number, format, language and more.

An entry names the exact resource published (including which version, e.g. a revised point in time), its format, and whether it is new or a republication. Content types are `legislation`, `associated-documents`, `changes` and `draft`. Pages hold 20 entries.

Known quirk: the `next` link on the first page is malformed. Page numbers should be built rather than followed.

### Changes to legislation (effects)
`/changes/affected/{type}/{year}/{number}/data.feed` lists the effects on an item (what amended it, and how), and `/changes/affecting/...` those it has on others. Each entry is one effect, with the provisions involved, the kind of change, whether it has been applied, and in-force dates. Pages hold 50 entries.

The publication log only signals that an item's effects were updated; the effects themselves are fetched from these feeds.

### Versions
An item can have many versions: the enacted or made version, and dated revised versions ('points in time'). `/{type}/{year}/{number}/resources/data.xml` returns the item's metadata without its text, including one `hasVersion` link per version, oldest first. The same metadata sits at the top of every `data.xml`. For example, `ukpga/2020/17` has 53 versions, and `ukpga/2003/44` has 205.

Versions are fetched by path:
* `/data.xml` is the latest revised version, or the original version if there is no revised one. For an item with only the original version the server redirects (HTTP 307) to the original's own address: `/enacted/data.xml` for primary legislation, `/made/data.xml` for secondary, `/adopted/data.xml` for EU items, `/created/data.xml` for ministerial orders (`ukmo`) and `/sld/created/data.xml` for church instruments (`ukci`). Of the 60 redirects in the larger sample, 24 were to `enacted`, 24 to `made`, 5 to `adopted` and 7 to `created`.
* `/enacted/data.xml` and `/made/data.xml` are the original version.
* `/{yyyy-mm-dd}/data.xml` is whichever version was in force on that date. Dates before the first version return 404, and dates after the latest return the latest version, so there is no separate prospective version to fetch. Welsh versions are under `/{date}/welsh/`.

The first revised version of an older Act is dated 1991-02-01, not its enactment date. The listing feed already shows whether an item has revised versions: the default link ends in `/enacted` or `/made` if not, and in the date of the latest version if so.

A response echoes the date requested, so the interval a version really covers is read from its metadata (`dct:valid`, `RestrictStartDate`, `RestrictEndDate`). Neighbouring versions are linked by `dct:replaces` and `dct:isReplacedBy`.

### Related documents
Associated documents are separate from the legislation's own XML. Kinds include:
* Explanatory notes (Acts), and explanatory memoranda (SIs, including drafts).
* UK Impact Assessments (`ukia`), which are items in their own right and can be attached to more than one piece of legislation.
* Scottish policy notes and impact assessments, correction slips, tables of origins, and miscellaneous 'other documents'.

Formats differ by kind:
* Explanatory notes for Acts are available as XML (UK Acts to about 2015, and NI and Scottish Acts), as HTML pages (UK Acts from about 2016), and as PDF. In the XML form, each paragraph cites the provisions it explains, so notes can be tied to sections. The HTML form has only section headings.
* Explanatory memoranda and impact assessments are PDF only.

A legislation item's metadata lists its associated documents (`ukm:Notes`, `ukm:ImpactAssessments`, `ukm:CorrectionSlips`), so these links come with the item's own metadata. `/ukia/data.feed` lists impact assessments with their parents. The publication log only starts on 5 July 2023, so it is useful for updates but cannot list associated documents that already exist.

A `/notes/data.xml` request often returns a successful response containing only metadata, so check for content rather than the status code.

### Other formats and responses
Legislation is available as CLML XML (`data.xml`), Akoma Ntoso (`data.akn`), HTML (`data.htm`, `data.xht`, `data.html`), RDF and PDF. Redirects are normal, e.g. `ukpga/1931/4` redirects to `ukpga/Geo5/22-23/4`, so the canonical identity comes from the final URL.

A status of 200 does not mean that the body is a `Legislation` document. A `/notes/data.xml` request can return metadata only, and `/ukia/.../data.xml` returns an `ImpactAssessment` root. Check the root element, not only the status, before storing or parsing a response.

Error pages are HTML, not XML. A 404 (a real "not found": a date before the first version, an invented code) returns `text/html;charset=utf-8` of about 12 KB, and so does a 500. XML responses are `application/xml;charset=utf-8` and feeds `application/atom+xml;charset=utf-8`. An HTTP 500 body must not be saved as `.xml`. Requests occasionally return a transient HTTP 500, seen on dated versions and notes requests that had not been cached (`X-Cache: Miss` on the first hit); retrying succeeded (in one case on the third try).

### Rate limits
No limit was reached:
* About 350 HTTP requests (288 requests, of which 153 were for documents and 135 for feeds, and 60 redirect hops) were sent strictly one after another at one per 1.05 seconds. Every response was 200 except the two real 404s for guessed treaty addresses. There was no 403, no 429, no 5xx and no retry. An earlier exploration of about 75 requests also met no limit.
* The fastest rate that was sustained is about 0.95 requests a second, which was the ceiling chosen. Faster rates and concurrent requests were not tried.
* No response carries a rate-limit header: no `Retry-After`, `X-RateLimit-*` or `RateLimit-*`. Responses come through CloudFront (`X-Cache`), and are cacheable (`Cache-Control: max-age=3600`, with `Last-Modified`).
* Latency had a median of 0.12 s and a 95th percentile of 0.83 s, with a maximum of 16.4 s. Documents that are cached return in 10 to 30 ms. Cold large documents are slow: a 5 MB Act as enacted (`ukpga/2006/46/enacted`) took 9.5 s, and a listing of 1000 entries (`results-count=1000` on `/ukpga/`, 2.2 MB) about 5 s.
* None of the 153 document requests in the larger sample returned a 500. They were all undated or original-version requests, and the 500s seen earlier were on dated versions and notes.
