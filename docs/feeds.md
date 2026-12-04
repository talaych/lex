> **Note:** this document was drafted by AI and is not primarily written by the project author, unlike `legislation.md`. It is a work in progress that is being filled in as the feeds are explored.

## Feeds from legislation.gov.uk

Legislation.gov.uk publishes machine-readable data about legislation. This document records what the feeds are, what they return, and what Lex uses them for. [The official documentation is here.](https://legislation.github.io/data-documentation/formats/atom.html)

All feeds are Atom, paginated with `next` links and OpenSearch elements (`totalResults`, `startIndex`, `itemsPerPage`). No authentication is needed.

### Listing feeds
Lists of legislation, which Lex's bulk scraper walks. They can be narrowed by type and year, e.g. `/ukpga/data.feed`, `/uksi/2020/data.feed`, or `/all/data.feed` for everything.

Each entry is one item of legislation, identified by its `/id/` URI, with its title, type, year, number, enactment or made date, subject tags, long title, and links to every available format (XML, RDF, AKN, HTML, PDF) and its table of contents. An entry says that an item exists; it does not say which version is current or whether CLML is available.

A feed also carries facets: counts by type and by year. These are the cheapest way to know how many items to expect.

Pages hold 20 entries by default; `results-count` raises this (200 and 1000 both work).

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
* `/data.xml` is the latest revised version, or the enacted or made version if there is no revised one (the server redirects to `/enacted` or `/made`).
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

### Other formats and limits
Legislation is available as CLML XML (`data.xml`), Akoma Ntoso (`data.akn`), HTML (`data.htm`, `data.xht`, `data.html`), RDF and PDF. Requests occasionally return a transient HTTP 500, especially for dated versions not yet cached; retrying succeeds. Redirects are normal, e.g. `ukpga/1931/4` redirects to `ukpga/Geo5/22-23/4`, so the canonical identity comes from the final URL.

TBC. Rate limits.
