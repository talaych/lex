> **Note:** this document was drafted by AI and is not primarily written by the project author, unlike `legislation.md`. It is a work in progress that is being filled in from the CLML user guide and from real documents.

## Crown Legislation Markup Language (CLML)

CLML is the XML format legislation.gov.uk uses to represent legislation. Lex's legislation model is a thin wrapper around it. [The user guide is here](https://legislation.github.io/clml-schema/userguide.html), and the schema is at `https://www.legislation.gov.uk/schema/legislation.xsd`.

The same schema covers UK primary and secondary legislation and the EU legislation published on legislation.gov.uk. Published documents do not always conform to it (duplicate ids, extent values such as `S.` that are not in the allowed list, misplaced elements), so the schema is a reference for what elements and attributes mean, not something to validate against strictly.

### Document structure
The root is `Legislation`, which holds:
* `ukm:Metadata`: everything about the document that is not its text.
* One of `Primary`, `Secondary` or `EURetained`: the text. Each holds prelims (the title page and preamble), `Body` (or `EUBody`), `Schedules`, and for secondary legislation `Appendix`, `ExplanatoryNotes` and `EarlierOrders`.
* Out-of-line blocks that the text refers to by id: `Footnotes`, `MarginNotes`, `Versions`, `Resources` (images and other attachments) and `Commentaries`.

The root also carries `DocumentURI` (the version served), `IdURI` (the stable identifier), `NumberOfProvisions`, and for a revised document the extent and start date of the version.

An item with no text in CLML, such as an Act that only exists as a PDF, still returns a document, but with metadata only: no `Primary` or `Secondary` element and `NumberOfProvisions="0"`.

### Metadata
Metadata is mostly Dublin Core (`dc:title`, `dc:description`, `dc:subject`, `dc:identifier`, `dc:language`) plus `ukm:` elements:
* `PrimaryMetadata` or `SecondaryMetadata` (or EU equivalents) holds the classification (`DocumentCategory`: primary, secondary or EU origin; `DocumentMainType`; `DocumentStatus`: final, revised or draft), `Year`, `Number`, and the dates: `EnactmentDate` for primary, and `Made`, `Laid`, `ComingIntoForce` and a few others for secondary.
* `Supersedes`, `SupersededBy` and `Correction` link drafts to the instrument made from them, and instruments to ones that correct them.
* `Notes`, `CorrectionSlips`, `Alternatives` (PDFs), `ImpactAssessments`, `OtherDocuments` and similar list associated documents.
* `Statistics` counts paragraphs and images (generated on request by the site).
* EU documents add the EUR-Lex identifiers, treaty, creator and subject, extraction timestamps, and the raw EUR-Lex notice in a different, unprefixed vocabulary.
* `ukm:UnappliedEffects` lists effects not yet applied to the text.

`Number` is the chapter for primary legislation, the registered number for secondary legislation, and the number given by the EU for EU legislation. Alternative numbers (`AlternativeNumber`, with a category: commencement, legal series, Scottish, N.I., Welsh, regnal) cover the regnal-year form of early Acts and secondary series.

### Provisions and hierarchy
Containers, outermost first: `Body`, `Part`, `Chapter`, `Pblock` (cross-heading), `PsubBlock`, and `P1group` (a section heading together with its section). Schedules sit in `Schedules`, each with its own `ScheduleBody`. EU documents use `EUPart`, `EUTitle`, `EUChapter`, `EUSection` and `Article`.

Numbered provisions are `P1` to `P6`. Each has a `Pnumber` and a `P1para` to `P6para`, and the next level nests inside the `para`:
```
<P1group>
  <Title>…</Title>
  <P1><Pnumber>1</Pnumber>
    <P1para>
      <P2><Pnumber>1</Pnumber>
        <P2para><Text>…</Text></P2para>
      </P2>
    </P1para>
  </P1>
</P1group>
```
Whatever belongs to a paragraph (lists, tables, text) is a child of the paragraph, not a sibling, unlike HTML. Primary legislation's `P1` is a section; secondary legislation's `P1` is a regulation, article or rule.

### Identifiers and URIs
Structural elements carry an `id` built from the type and number (`section-19`, `section-19-2`, `part-III-chapter-I`, `schedule-4-paragraph-6`). The website turns these into `/id/` URIs (`…/section/19/2`), which stay the same across versions, and into document URIs for each version (`…/section/19/2/2014-04-01`). Large single-use blocks have fixed relative URIs: `introduction`, `body`, `signature`, `note`.

Pre-1963 Acts are identified by regnal year (`ukpga/Geo5/22-23/4`), and two Acts in one calendar year can share a number. Duplicate ids are only allowed inside an alternative `Version`.

### Versions and time
Each element at P1 level and above can carry:
* `RestrictStartDate`: the date this version of the provision starts applying.
* `RestrictEndDate`: the date it is replaced by a newer version. Absent on the current version.
* `Status`: one or more of `Prospective`, `Repealed`, `Dead`, `Discarded`, for provisions not in force.
* `ConfersPower`: the provision gives power to make secondary legislation.
* `BlanketAmendment`: it amends an open-ended set of other provisions.
* `Concurrent` and `AltVersionRefs`: two or more versions of the same provision at the same time, for different extents (see Extent).
* `Match`: added by the site to say whether the provision is in force, when serving a page.

In recent revised data, start and end dates on a provision also change on every ancestor up to the root. For older legislation, they only change on the amended provision.

What a dated version document records about time:
* The root of a modern revised document has `RestrictStartDate` and `RestrictEndDate` for the version as a whole. Its metadata also has `dct:valid` (the date the version starts) and `replaces` and `isReplacedBy` links to the neighbouring versions. In the older Act checked (`ukpga/Geo5/22-23/4`), the root has no start or end date, only `dct:valid` and the links.
* A provision's dates say when that provision's own text started and stopped applying, so within one document they differ from provision to provision. In a snapshot, an end date can lie after the snapshot's date (the provision is already known to be replaced on that later date), and the provisions that never changed keep their original start date. The enacted or made document has no start or end dates at all, on the root or on provisions.
* A provision that has been passed but is not yet in force sits in the current revised document with `Status="Prospective"` and, in the examples, no dates. A date after the last version returns the last version, not a separate prospective one.
* A request for part of a document (e.g. `…/section/6/2007-09-01/data.xml`) returns the provision inside its ancestors (`Body`, `Part`, `Pblock`, …). The root's start and end dates are those of the whole document's version, while the `replaces` and `isReplacedBy` links in the metadata describe the versions of that provision, so the two can differ.

The `Versions` block holds alternative versions of parts of the text, for different languages or formats, and for concurrent extents. It is separate from the dated versions of the whole document, which are separate resources (see `feeds.md`).

### Extent
`RestrictExtent` lists the jurisdictions in which a provision is law, joined with `+`: `E+W` (England and Wales are one jurisdiction, so `E` and `W` alone are rarely used), `S`, `N.I.`, for example `E+W+S+N.I.` (shown as "UK" on the website). A provision that does not say takes the value of its parent. `TerritorialApplication` is a newer attribute of the same form. In the examples, the values seen are `E+W+S+N.I.`, `E+W+S`, `E+W`, `S` and `E+W+N.I.`.

Some amendment markers carry an `Extent` as well (`Addition`, `Repeal`), and in real data it sometimes has spellings outside the allowed list (`S.`, `E.W.`).

Where an amendment applies to a smaller area than the provision it amends, the provision has one concurrent version per extent. A concurrent version has its own `RestrictExtent` and holds only the amendments that apply in that extent.

### Annotations
Revised documents mark applied amendments in the text with `Addition`, `Substitution` and `Repeal`, each carrying a `ChangeId` and a `CommentaryRef`. They wrap every run of amended text, nest when later amendments touch earlier ones, and a repeal is now normally just dots with a commentary. `Repeal` with `RetainText="true"` is a repeal for some extents only.

`Commentaries` holds the notes the markers refer to. Each `Commentary` has a `Type`:
* `F`: an amendment, including repeals, with authority to change the text.
* `I`: when the provision comes into force.
* `C`: a change in meaning or application without a change to the text.
* `M`: a note of the year and number of an Act or instrument named in the text.
* `E`: the geographical extent.
* `P`: a power under the provision that has been exercised.
* `X`: anything else a reader needs to know.

The commentary text cites the affecting provisions with `Citation` and `CitationSubRef`. These carry `URI`s, and `CitationSubRef` points at a provision by `SectionRef`.

Effects are the structured form of the same information (what changed what, how, when it applies, whether it has been applied). They are not in the text, but in the changes feeds (see `feeds.md`) and, for those not yet applied, in `ukm:UnappliedEffects`.

### Text content
Text is mixed content: `Text` holds words with inline markup (`Emphasis`, `Strong`, `Term`, `Citation`, `InlineAmendment` and so on). Taking the text of a provision means:
* Walking only the `Primary`, `Secondary` or `EURetained` subtree. Footnotes, commentaries, versions and resources are siblings outside it, and are reached by reference (`FootnoteRef` and `CommentaryRef` to `Footnotes` and `Commentaries`).
* Dropping `CommentaryRef` and `FootnoteRef` but keeping the text after them.
* Treating `Addition` and `Substitution` as transparent wrappers, whose text is part of the provision. `Repeal` always has `RetainText="true"` in the examples, with real text inside.
* Dropping the dot runs (`. . . .`) that stand in for repealed text. These sit in plain `Text`, not inside `Repeal`, on provisions marked `Status="Repealed"`.
* Normalising whitespace per `Text` or `Title`. Some documents are pretty-printed, so whitespace between blocks means nothing, while in compact ones whitespace between inline siblings does.

Numbers and labels: `Pnumber` holds the bare number, and the punctuation around it is implied (a full stop after a `P1`, brackets for `P2` to `P7`) unless `PuncBefore` or `PuncAfter` overrides it. In ordered lists, `ListItem` has a `NumberOverride` carrying its label in most revised documents (168 of 174 items in ukpga/2018/12, 24 of 34 in ukpga/1985/67) but never in enacted ones, where the label is worked out from the list's `Type` and `Decoration`.

Quoted amendments: `BlockAmendment` and `InlineAmendment` hold text of another enactment (with its own `Pnumber`s and no ids), as it will read once the amendment is made.

Where a `Repeal` with `SubstitutionRef` is followed by its `Addition` for a smaller extent, both texts are present (28 cases in the examples), so naive concatenation gives both. What to do with these is undecided.

Tables are XHTML `table` elements inside `Tabular`, with cells that hold inline text or `Para` blocks, and many empty cells. Images, formulae (MathML), forms, `Figure`, `Definition`, `Span`, `MarginNote`, `Attachment`, `Appendix`, `DecoratedGroup` and `IncludedDocument` are described in the user guide but do not occur in the ten examples, so they are not checked against real data.
