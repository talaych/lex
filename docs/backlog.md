# Backlog

A list of items to triage and work on. IDs such as P-33 are entries in `working_notes/parsing_logic.md`.

## Data coverage

### 1. Applied amendment effects

Only the effects that the editors have not yet applied are held (`unapplied_effects` in `GET /legislation`, read from the item's own CLML).

The effects that have been applied to the text are not: "what amended this item" and "what did this item amend" cannot be answered, and neither can a search over them. The scraper does not fetch the `/changes/affected/...` and `/changes/affecting/...` feeds, and the publication log's `changes` entries are not acted on.

Sketch: fetch each item's `affected` feed (and `affecting` on demand) in `scraper.feeds`, store the entries as `model.effects.Effect` records beside the item (the model already describes the feed's entry, including `InForce` dates), and let the update scraper refetch an item's effects when the log lists a `changes` entry for it. In `api`, add the effects of an item or provision to `GET /legislation` and `GET /legislation/provisions`, and a reverse lookup by affecting item.

### 2. Point-in-time access

The scope decision is to keep the latest version only; this is a possible extension and not a defect.

Only the latest version of an item is kept, so "what did section 5 say on 1 January 2015" has no answer, and `in_force_on` asks only whether the current text was in force on the date (a provision amended since has a later `start` and is not found).

Sketch: store the dated versions that an item's `Versions` metadata lists (`/{date}/data.xml`) as further models of the item keyed by version date, index only the latest for search, and serve an earlier one by date from `api.documents`.

## Model fidelity

### 3. Provision dates against the site's point-in-time answer

A provision's `start` and `end` are kept as written and are not inherited down the tree, because old data does not cascade. Whether that matches what legislation.gov.uk shows for a date is not checked, and `Match="false"` (with its `Status`) is read and dropped (P-09).

The effect is that `in_force_on` may disagree with the site for a provision whose dates sit on its container, and that `Dead` and `Discarded` are treated as out of force on the strength of the CLML guide alone.

This requires further investigation?

### 4. Provisions and footnotes held inside blocks

`walk`, `find` and `walk_blocks` do not reach provisions inside table cells, `IntroductoryText` blocks or quoted amendments (P-32, T-40, D-29), a provision in a table cell takes no extent from its surroundings (P-33), and footnotes defined in cells stay unnumbered in place and are not in `Legislation.footnotes` (T-35). Such provisions are the document's own text and have URIs (the EEA Agreement and some Acts hold hundreds in cells), but they have no records and no extent.

Sketch: include table-cell and `IntroductoryText` provisions in the tree walks and exclude quoted ones (another work's provisions); pass the enclosing extent into cells in `model.clml.provisions`; give cell footnotes the document's numbering; then decide whether the index builds records for them.

### 5. Free text in an effect's provision containers

The text inside `AffectedProvisions`, `AffectingProvisions`, `CommencementAuthority` and `Commenced` is not read ("specified provision(s)", and the editorial tail of a commencement note), so an effect carries structured references but not legislation.gov.uk's wording (M-39).

Sketch: read the `Commenced` text into the effect and report other non-blank text to drift, once the site's "Changes to legislation" panel is compared with the effect's fields.

### 6. Bare "Laid before the Assembly" in Northern Ireland statutory rules

A bare "Laid before the Assembly" (Northern Ireland statutory rules) gives `laid_before` of `None`, because the body is not named.

Sketch: map the bare "Assembly" to the Northern Ireland Assembly for `nisr` in `model.legislation.clml.prelims` and the matching PDF reader.

### 7. Long titles of items made from a PDF

The long title of an item made from a PDF is not extracted, so `description` is empty for those items.

Sketch: read an Act's long title (the words after its chapter number) in `model.legislation.pdf`.

### 8. Item-level coming-into-force date for Acts

An Act has no item-level coming-into-force date, only the dates of its provisions.

Sketch: if a single date is wanted, derive it from the `I` commentaries and provision `start` dates.

## PDF-derived data

### 9. Miscellaneous transcription and recognition errors

The text layer of a scanned PDF and the vision transcript of an old print can hold word errors:

* the long s read as `f` or `l` ('Malfters' for 'Maltsters', 'fhall' for 'shall', 'whole' for 'whose')
* a catchword repeated at a page break
* a margin heading one provision late
* a fee-table row numbered as a paragraph.

`ocr_layer` is false for some bitonal scans that carry a hidden recognition layer.

The errors are rare (a few words in a thousand in a sample, none in an amount or date) but they impair exact-word search and are not flagged.

Possible solutions: a post-pass in `model.legislation.pdf.transcript` that repairs the long-s confusions with a word list and flags uncertain words; detect an image-covered page with a hidden text layer when setting `ocr_layer`; cross-check margin headings against provision order.

### 10. Annotated reprints and partial extracts held as the item

Pre-1988 instruments that have only a PDF are often a commercial reprint. The PDF carries later amendments as inline notes ("Words substituted by art. 2 of S.I. 2005/2766 as from 5.12.05") and running headers that become text or headings.

Some PDFs reproduce only part of the instrument: `uksi/1987/1971` holds only Schedule 1 (about 77% of the PDF's words), and its regulations are absent.

The item's version label says `made`, and nothing tells a reader that the text is partial or annotated.

Sketch: record the PDF's page count and the pages that provisions cover on `Source`, detect editorial amendment notes ("as from <date>") in `model.legislation.pdf.structure` and keep them as notes and not as headings or text, and expose a coverage figure from the API.

### 11. Made dates of items built from a PDF

An instrument built from a PDF has its made, laid and in-force dates read from what it prints (`model.legislation.pdf.dates`, including `ORDER, DATED <date>, MADE BY` for Northern Ireland orders before 1974).

Items whose print gives none of these still have no made date: many `nisro`, `uksro` and `ukcm` items and some `uksi`. The share left is not measured.

Sketch: re-run the census of PDF-built items by type and year, then read a `dated <date>` or `Made <date>` from the title block and from the final signature line, per type.

### 12. Neighbouring text in a PDF with no item marker

A PDF cut from a bound volume is trimmed to the item's own text by the chapter number or `year No. n` that the item prints (`model.legislation.pdf.bounds`). Where no marker is found, nothing is cut, so the text of the item before or after can become provisions of it. This happens for:

* Acts before 1800
* many local Acts
* items whose transcript lost or garbled the heading
* `uksi` of the 1950s that print no marker.

In a sample of 300 per type, 2 of `ukpga` and about 19 of `uksi` started mid-text.

Sketch: add a check that flags an item whose first text begins mid-sentence or that holds a second chapter or number marker, and use the volume's neighbouring items (the previous and next number, whose print is known) to find the cut.

## API and index

### 13. Item-level in-force filter on `/legislation/search`

The document records hold no dates or status, so that search cannot be limited to items in force, and a hit shows only the title mark of an item that has ended (the Data Protection Act 1998 shows `null` though 279 of its 285 provisions are out of force).

`/legislation/search/content` can filter provisions but not items.

Sketch: add the item's `ended` date or an `in_force` value (from `api.outline`'s item currency, which reads the root status, the title mark and the provisions) to `DOCUMENT_FIELDS` in `index.records`, backfilled with `set_payload` over the records without re-embedding, then accept `in_force` and `in_force_on` on the item search.

### 14. `in_force` for explanatory-note passages

`GET /legislation/notes/passage` and the note search describe a linked provision's `status`, `start` and `end` and carry no `in_force`, so a note on a repealed section looks current.

Sketch: compute `in_force` for the linked provision in `api.explanatory_notes` with the same test as `api.outline`, and a filter on the passage records.

### 15. Search over amendment notes

The notes that the site prints with a provision (what amended it, when, by what) can be read through `commentaries` and filtered by type (`commentary_types`), but their text is not indexed, so "provisions amended by the Data (Use and Access) Act 2025" cannot be searched.

The effect kind and effective date are inside the free text of a note and are not fields.

Sketch: index the `F` and `I` note citations (the affecting item and provisions) as keyword fields in `index.records`, and read the kind and date into note fields in `model.legislation.clml`.

### 16. Enabling-power reading

`model.legislation.enabling` finds the Acts and instruments that an instrument is made under, with about 90% of parents found on the fresh samples. It does not read:

* recitals ("Whereas by section 5 ... it is provided")
* "the above-mentioned enactments"
* powers given in an unnumbered Schedule
* an EU parent (an instrument made under the European Communities Act or an EU regulation).

Recall on old PDF-built items rests on few examples (14 old `nisro` and `uksro` items) and is unmeasured.

`made_under` is a filter on the three legislation searches but not on `/notes/search`, because the notes collection holds no such field.

Sketch: extend the sentence rules in `enabling.py` for the recital and "above-mentioned" forms and for EU citations (resolved by `eur` or `eudr` path); measure recall on a labelled sample of old PDF items per type; add `made_under` to the notes records in `index.build_explanatory_notes` from the parent item's fields.

### 17. Explanatory-note linking, measured on small samples

HTML-note passages are joined to provisions by their headings and by the provisions they cite. Mention precision comes from 80 samples read by one person and is not a labelled set.

Notes of Acts that are PDF-derived (`pdf_text` with `join_headings`) are not measured at all.

Sketch: draw a labelled sample of passages and of mentions per note form, score precision and recall by form, and tune `model.explanatory_notes.passages` and `citations` from the misses.

## Scraper

### 18. Handling large EU PDFs

A few EU PDFs are very large:

* `eur/2018/688`, the Combined Nomenclature annex: 6,351 pages, 205 MB, 47.8 million characters, taking many minutes and about 3.5 GB to parse
* `eur/2020/1577`: 1,063 pages.

Nothing in the runner keeps them out of a batch with a memory limit, so one such item can exhaust a worker.

Sketch: in `scraper.runner`, run items whose stored PDF exceeds a page or size threshold alone or in a separate low-concurrency pass, and parse the pages of `model.pdf.extract.read_pages` as a stream so that a long document's layout objects are not all held at once.

### 19. Test suite

Totally missing!
