> **Note:** this document is an agent-maintained log

## Parsing logic

This document is a log of the parsing logic that the converter introduces. CLML defines what a document may contain. The converter in `src/model/clml` (the content) and `src/model/legislation/clml` (the metadata and the entry point) reads CLML and builds the model in `src/model`. Wherever it goes beyond copying a defined attribute, child or enumeration into a field, it makes a choice, infers a convention from data, or applies a heuristic. Each of those is an entry here. What CLML itself defines is described in `clml.md`. The PDF fallback in `src/model/legislation/pdf`, which builds the body of an item that has no CLML text, makes its choices in the same way. Its entries, prefix `F`, come in their own section. The explanatory notes, memoranda and policy notes of an item (`src/model/explanatory_notes`, with the stages of `src/scraper` and `src/index` that fetch, parse and join them) make theirs in the same way again. Their entries, prefix `N`, come last in a section of their own. Both sets are shorter, with no necessity and sufficiency arguments, and are not counted in the figures below or listed in the Summary, Concerns or Assumptions register.

It is written for maintainers who must decide whether a rule is safe to change or remove. Each entry says what the rule is for, what it assumes, why it is or is not needed, whether it gives the right result for every input it may meet, and what remains to be done about it.

The converter code was last reviewed against commit `0acfed5074bf5ff2ec4d33360cb196c5c4a993ca`.

There are 150 entries and 207 premises in the register that are Observed, Unverified or Contradicted. The Summary table lists the entries with their rating and status. The Decisions needed and Deferred sections list what waits for the maintainer. The Concerns section lists the entries that are not Closed, ranked by rating. The Assumptions register lists the premises.

### How entries are classified

Each entry has a basis.

- **A**: read from the definition. This appears only beside another letter, because a plain read of a defined value is not an entry.
- **B**: inferred from data. The guide and the schema are silent or unclear, and the rule follows what documents show.
- **C**: a design choice. The definition permits other rules and the project picked one.
- **D**: a heuristic. A pattern or a test stands in for knowledge that the converter does not have.

Where an entry has two or more letters, each applies to a different part of the rule.

Each entry lists numbered premises. A premise is **Defined** if the user guide or the schema states it, **Observed** if it is true in the sample documents, and **Unverified** if it is assumed and nothing checks it. A premise that was assumed and is shown false by the schema, the guide or a document is **Contradicted**. The sample documents are CLML documents fetched from legislation.gov.uk that were used to look for counterexamples. They are not part of the repository. The Assumptions register collects every Observed, Unverified and Contradicted premise in one place.

### How entries are argued and rated

Necessity and sufficiency are argued from the stated premises, not from how many sample documents behave well. Necessity asks what would be lost if the rule were removed, given its purpose, and whether a simpler rule would serve. Sufficiency asks whether the rule gives the right result for every input its premises allow, and what happens when a premise fails. The arguments are case analyses over the inputs that the schema and the guide allow. A count of sample documents that parse cleanly is not an argument. A document or a hand-built input on which a rule fails is a counterexample and settles the question against the rule. The **Evidence** line of an entry records such counterexamples and the facts used to check Observed premises. It never offers a count as proof that a rule holds. A synthetic input is a small document written by hand to exercise one rule.

For the same reason an Observed premise is a weaker thing than it sounds. It holds for the documents seen. An entry that depends on one is only as strong as the unseen documents allow.

Necessity and sufficiency each begin with a bold verdict.

- **Yes.** For necessity, removing or simplifying the rule would lose something, given its purpose. For sufficiency, the rule gives the right result for every input that its premises allow.
- **No.** For necessity, the rule can be removed or simplified with no loss. For sufficiency, an input that the premises allow gives a wrong result, or loses data.
- **Qualified yes.** The answer is yes on a condition. The first sentence names the condition, for example "Only if premise 2 holds."
- **Qualified no.** The answer is no except on a condition. The first sentence names the condition in the same way.

A qualified verdict agrees with the premises it names. If the premise is Unverified, the verdict says that the rule holds only if it does. If the premise is Contradicted, the verdict says where the rule fails.

Each entry has one rating.

- **Sound**: necessity and sufficiency follow from Defined premises, or from premises that cannot fail for inputs the definitions allow.
- **Conditional**: the argument holds if the named premises hold. The entry names them, and the register shows which of them are Observed, Unverified or Contradicted.
- **Weak**: the rule is looser or stricter than its purpose or the definition, or it loses or misreads data the definition allows, or it relies on a premise that is likely to fail.
- **Wrong**: a counterexample exists. Some input that the definitions allow, or a real document, gives a result that contradicts the definition or the rule's own purpose.

Each entry ends with a status that says how much of the advice on the rule is done.

- **Closed.** Nothing remains. The status says what was done and where it is documented or decided, or that the rule is kept as it is. A Closed entry can be rated Conditional, because a premise is Observed or Unverified and no step can settle it. The status then names the premise.
- **Part open.** Part of the advice is done and part remains. The status names both.
- **Open.** None of the advice is done. An Open item may wait for a case to appear in the data, such as a document that carries a binary resource version. It may be a decision that the maintainer has deferred, such as whether the tree walks reach provisions held in blocks. It may also be a change that has not been made.

Two terms recur. **Drift** is a line reported to the `Drift` collector while conversion carries on. **Silent** means that no drift line is produced.

References to code have the form `module:function`, where the module is a file in `src/model`, `src/model/clml` or `src/model/legislation/clml` (`parser` and `metadata` are in the last). The `N` entries name files in `src/model/explanatory_notes` (`xml`, `html`, `pdf`, `select`, `passages`), `src/scraper` (`explanatory_notes.fetch`, `explanatory_notes.parse`, `scraper`, `feeds.publication_log`) and `src/index` (`build_explanatory_notes`, `rooting`). An ID prefix names the area: `M` for metadata and the root, `P` for the provision tree, `T` for the text content, `D` for the model and its identity types, `F` for the PDF fallback and `N` for explanatory notes.

## Summary

The table lists every entry, by area and then ID. The basis letters are explained in the introduction. The status is the short form of the entry's own.

| ID | Area | Rule | Basis | Rating | Status |
|---|---|---|---|---|---|
| M-01 | Metadata | Reject input that is not XML, has no `Legislation` root, no readable identity, names a part of an item, or has no `Metadata`. Everything else is drift. | C | Conditional | Part open: `huge_tree` undecided |
| M-02 | Metadata | The work identity is the root `IdURI`, else `dc:identifier`. | B | Conditional | Open: no fallback when `IdURI` is unreadable |
| M-03 | Metadata | An identity is `type/YYYY/number`, `type/reign/years/number` (any letter-initial reign) or `type/name`, after the type check. | B, D | Conditional | Open: year pattern is `\d{4}`, not `[0-9]{4}` |
| M-04 | Metadata | Read eight root attributes, keep eight in `attrs`, skip seven, report the rest. Root `Status` is read. | C | Conditional | Open: `xml:lang` not read as a language source |
| M-05 | Metadata | Read `Commentaries`, `Footnotes`, `MarginNotes`, `Versions`, `Resources`, `CitationLists`. Skip `Contents`. Report other root children in `parse` only. | C | Conditional | Open: foreign-namespace children not reported |
| M-07 | Metadata | Fill the source's schema version from the root `SchemaVersion`. | C | Sound | Closed |
| M-08 | Metadata | Year is `Year/@Value` if `\d{4}`, else the id year, else `None`. | C, D | Conditional | Open: pattern and mismatch report |
| M-09 | Metadata | Number is `Number/@Value`, else the number in the id. | C | Conditional | Open: mismatch report and draft meaning |
| M-10 | Metadata | `has_text` is true if the root has a `Primary`, `Secondary` or `EURetained` child. | B | Conditional | Open: require a body-level child, report a second container |
| M-11 | Metadata | Reject a document whose `dc:identifier` continues beyond the work path with a segment that is not a version, language or view. | C, D | Conditional | Closed |
| M-12 | Metadata | Index `Versions` children by id (last wins). Report references to notes and resources that are absent. | C | Conditional | Open: duplicate and missing `Version` ids |
| M-13 | Metadata | The class element is the first of the three metadata variants. `eu` is filled from `EUMetadata`. | B, C | Conditional | Open: derive `eu` from the chosen element, report a second one |
| M-14 | Metadata | Report unknown `ukm:` children of `Metadata` and the class element. Names inside list containers and Atom relations are not checked. | C | Weak | Open: check list-container names and Atom relations |
| M-15 | Metadata | `ConfersPower` and `BlanketAmendment` are kept as lists of provisions. `Statistics` is not read. | A | Conditional | Closed |
| M-16 | Metadata | `DocumentCurrentStatus` is read into a `CurrentStatus` record. | A, C | Sound | Closed |
| M-17 | Metadata | `DepartmentCode` and `Citations` are read. The extraction timestamps are not read. | A, C | Conditional | Closed |
| M-18 | Metadata | Title is the first English `dc:title`, a missing title is reported. Description is the `LongTitle` of the prelims, else the first English `dc:description`; dots are no description. Subjects lose `scheme` and are not language-filtered. | C | Weak | Open: subject `scheme` and Welsh filter |
| M-19 | Metadata | Language is `dc:language`, else `en`. Nothing enforces English only. | C | Conditional | Open: state English only, read `xml:lang` |
| M-20 | Metadata | Read the classification enums. `DocumentMainType` is kept raw and reported if unregistered. The CLML category is carried. | A, B, C | Conditional | Closed |
| M-21 | Metadata | A version is original if `final`, or if the status is unreadable and the `DocumentURI` suffix names an original. `revised` is false for `final`, true for `revised`. | B | Conditional | Closed |
| M-22 | Metadata | An original version is labelled `enacted`, `made` or `adopted` by CLML category, with the suffix as fallback. | B, C | Conditional | Closed |
| M-23 | Metadata | Other versions are labelled by the start date, else `latest`. | B, C | Conditional | Closed |
| M-24 | Metadata | `valid_from` is `dct:valid`, else the root start date. | B | Conditional | Closed |
| M-25 | Metadata | `valid_to` is the root end date, else a later `isReplacedBy` date. | B | Conditional | Open: report a root end date not after the start |
| M-26 | Metadata | Neighbour labels come from the first `replaces` and `isReplacedBy` link title, else the address. | A, D | Conditional | Open: match on `hreflang`, strip `/welsh` |
| M-27 | Metadata | Dates are read with an optional time. Singletons take the first. Unreadable ones are dropped. An instrument whose metadata gives no laying or coming into force gets it from its prelims, and keeps the printed wording that is not one date. | A, C | Conditional | Open: report a repeated singleton and a missing `Class` |
| M-28 | Metadata | An `AlternativeNumber` is kept only if it has `Category` and `Value`. | C | Weak | Open: report a skipped entry |
| M-29 | Metadata | `Supersedes` and `SupersededBy` are read as strings, in that order, before corrections. | A, C | Conditional | Open: normalise the `URI` |
| M-30 | Metadata | A `Correction` gets a built `/id/` URI from class, year and number. | A, C | Conditional | Open: check a real `Correction` |
| M-31 | Metadata | `Notes/Alternatives`, `CorrectionSlips` and each `Note` are listed. | A, B, C | Conditional | Closed |
| M-32 | Metadata | An unknown `ukm:` list whose children all carry `URI` is read as `OTHER` documents. | D | Weak | Open: require `Date` as well as `URI` |
| M-33 | Metadata | Skip associated documents with `Language` exactly `Welsh`. `Mixed` sets `bilingual`. | D | Conditional | Open: match `welsh` and `cy` case-insensitively |
| M-34 | Metadata | A fixed set of attributes is read for every associated document, and `Type` for an `OtherDocument`. `Size` is bytes. | C | Conditional | Open: report a negative size |
| M-35 | Metadata | An effect with no `EffectId`, `AffectedURI` or `AffectingURI` is reported and skipped. | C | Conditional | Open: decide on id-less effects if they occur |
| M-36 | Metadata | Flags default to false, empty strings become `None`, `Type` defaults to `""`. | C | Conditional | Open: make `RequiresApplied` and `Applied` optional |
| M-37 | Metadata | "Same as affected", in any spelling by its letters, is a flag on either effects extent. | A, B | Conditional | Closed |
| M-38 | Metadata | English text is the first element not tagged exactly `cy`. | D | Conditional | Open: compare on the language subtag |
| M-39 | Metadata | Effect provisions are `ProvisionRef` records of kind section, range start, range end or citation. | C | Weak | Open: deferred until worked examples are reviewed (container text) |
| M-40 | Metadata | Fixed read and skipped sets for effect attributes and children. `New` and `NewRandomSeq` are read. | C | Conditional | Closed |
| M-41 | Metadata | Timestamps use `datetime.fromisoformat`. A zone is neither required nor normalised. | D | Weak | Open: normalise timestamps with no zone |
| M-42 | Metadata | EU identifiers, treaties, creators, subjects and alternative names are records that keep code, URI, label and scheme. | C | Conditional | Closed |
| M-43 | Metadata | The EUR-Lex notice is kept as an XML string. | C | Sound | Closed |
| M-44 | Metadata | An `eut` item is identified by a name, with no year and a number equal to the name. | C | Conditional | Closed |
| M-46 | Metadata | Every unread Dublin Core element is kept by local name, except blank and Welsh-tagged ones. | C | Conditional | Part open: blank, Welsh-tagged elements and `scheme` undecided |
| M-47 | Metadata | The missing and found flags of a range are folded into its end sections. | C | Conditional | Open: separate field for the origin undecided |
| M-50 | Metadata | An optional boolean is `None` when absent and read by `flag` when present, so an unreadable one is false. | C | Conditional | Open: return `None` for an unreadable value |
| M-51 | Metadata | `Affected` and `Affecting` are kept as messages. The royal-assent date and three section attributes of an effect are kept in fields of their own. | B, C | Conditional | Closed |
| P-01 | Provisions | Element names collapse into 18 `ProvisionKind` values. The original name stays in `tag` and the digit in `level`. | C | Conditional | Part open: say that depth is in `tag` and `level`. Separate `Group` kind undecided. |
| P-02 | Provisions | An unlisted element in a provision position becomes an OTHER provision, with drift. | C | Conditional | Closed |
| P-03 | Provisions | `Include` is a provision of kind `include` that keeps its `FragmentRef`. | C | Conditional | Closed |
| P-04 | Provisions | The first `Pnumber` or `Number` child is the number. | C | Sound | Closed |
| P-05 | Provisions | Prelims read no number, title or direct `CommentaryRef`. Their items stay as content in source order. | C | Sound | Closed |
| P-07 | Provisions | The class container is flattened. Children inherit the root extent. The container's attributes are kept in `attrs`. | A, C | Conditional | Closed |
| P-08 | Provisions | `Schedules` and `Attachments` are lifted. A HEADING is made only if a kept field is set. | C | Weak | Open: add `id` and `uri` to the kept fields. Report `AltVersionRefs`. |
| P-09 | Provisions | `Match` is accepted and not kept. | C | Conditional | Open: report `Match="false"` with neither `Status` nor an end date. |
| P-10 | Provisions | `AltDates` and `ValidDates` are kept as the whitespace-separated tokens written. | C | Sound | Open: typed form undecided until first read. |
| P-11 | Provisions | Eight further attributes are accepted and not kept. | C | Weak | Open: keep or report `Concurrent`. Correct the `Provision` docstring. |
| P-12 | Provisions | One union allow-list of attributes applies to every structural element, with `Layout`, `Type` and `FragmentRef` added for their elements. | C | Weak | Part open: a per-element table is not made |
| P-13 | Provisions | An unreadable extent is kept as an empty `Extent` with its raw text, marked explicit. Children skip it. | C | Conditional | Closed |
| P-14 | Provisions | `TerritorialApplication` is the element's own value, else its group's, and is not inherited from other ancestors. | C | Conditional | Open: document non-inheritance. Semantics unconfirmed. |
| P-15 | Provisions | `RestrictStartDate`, `RestrictEndDate`, `Status`, `AltDates`, `ValidDates`, `ConfersPower` and `BlanketAmendment` are the element's own value, else its group's, and are not inherited from other ancestors. | C | Sound | Closed |
| P-17 | Provisions | `Status` tokens are split, unknown ones reported and dropped, and the rest kept as a set. | C | Sound | Closed |
| P-19 | Provisions | The URI is `IdURI`, else derived from an id with a structural prefix, never inside a quotation. | B, D | Conditional | Open: check premise 3 when such an element appears. |
| P-20 | Provisions | The heading is the first `Title`, or the first `Title` of the first `TitleBlock`. The rest of the block leads the content. | C | Weak | Open: decide whether `title` joins several titles. |
| P-21 | Provisions | A `Pn` with no heading takes the `Title` of its group. | C | Conditional | Part open: copy vs accessor undecided. |
| P-22 | Provisions | Commentary and footnote references are collected from different places, unevenly. | C | Conditional | Part open: correct the `commentary_refs` comment. |
| P-23 | Provisions | Direct `CommentaryRef` children go to `commentary_refs` and out of the content. | C | Sound | Closed |
| P-24 | Provisions | `number` is the plain text of the runs. A retained repeal beats its replacing addition, with drift. | C | Conditional | Part open: same choice for body text undecided. |
| P-25 | Provisions | Every kind of whitespace is folded to one space in `number`. | C | Sound | Closed |
| P-26 | Provisions | `number_runs` is kept unless the runs are one `Text` equal to `number` apart from note references. | C | Conditional | Closed |
| P-27 | Provisions | The number, heading and direct `CommentaryRef`s are left out of the content and their tails stay. | C | Conditional | Closed |
| P-28 | Provisions | Variants are the `Concurrent`-marked children of the referenced `Version`. | C | Conditional | Open: report a version with no variant. |
| P-29 | Provisions | A `Version` whose `Language` is set and is not English is skipped, silently. | C | Conditional | Part open: report each skip. |
| P-30 | Provisions | A version already being converted is not converted again. | C | Sound | Open: report the skip to drift. |
| P-31 | Provisions | A variant with no `RestrictExtent` takes the extent of the main provision's parent. | A, C | Conditional | Open: report a variant with no `RestrictExtent`. |
| P-32 | Provisions | Every `P` is a child provision of kind `PARAGRAPH`. `walk_blocks` reads through it. | C | Conditional | Open: reach into blocks deferred by the maintainer. A `P` in a note or figure waits for a case in the data. |
| P-33 | Provisions | A provision's extent is its own, else its parent's. Quotations and table cells start from none. | A, C | Weak | Open: pass the enclosing extent to table cells. |
| P-34 | Provisions | `Align`, `Layout` and `Type` are read into fields on the elements that carry them, and only where the document states them. | A | Sound | Closed |
| T-01 | Text | Runs of ASCII whitespace collapse to one space. `xml:space` is ignored. | C | Conditional | Open: document `xml:space` or honour `preserve` |
| T-02 | Text | A paragraph is one flow. A leading space after a flow that ends in one is dropped, and the ends are stripped. Note references, elisions and images count as content. Empty marks are dropped. | C | Conditional | Open: count a `Math` run with no token text as content, if such formulae are seen |
| T-03 | Text | Non-ASCII spaces are content and are not collapsed. | C | Conditional | Open: one definition of whitespace in every helper |
| T-04 | Text | A bounded run of three or more dots becomes an `Elision`. | D | Weak | Open: document as a heuristic. Normalise elision whitespace. Reword the `Elision` docstring |
| T-05 | Text | A run of exactly four dots is an `Elision` of three plus a full stop. | B | Conditional | Open: document the four-dot split as an interpretation |
| T-06 | Text | `DotPadding`, `LinePadding` and `BoxPadding` become one space. | A, C | Conditional | Open: distinct runs for `BoxPadding` and `DotPadding` (optional) |
| T-07 | Text | Eighteen inline elements become `Marked` runs named by the lower-cased tag. | C | Sound | Closed |
| T-08 | Text | Typed fields for chosen attributes of citations, links and amendments. The rest are kept in `attrs`, and the unknown ones are reported. | B, C | Sound | Open: reading of a retained `Repeal` beside an `Addition` in body text is undecided |
| T-09 | Text | Note markers become `NoteRef` and their content is ignored. Dangling references are reported and kept. | A, C | Sound | Closed |
| T-10 | Text | Unknown inline elements become `FallbackInline`. Handlers match on local name. | C | Conditional | Open: namespace matching (optional) |
| T-11 | Text | An element is inline if its name is in the inline handler table. | C | Sound | Closed |
| T-12 | Text | Groups that normalise to no runs give no paragraph. | C | Sound | Closed |
| T-13 | Text | Wrappers are replaced by their content. The `id` moves to the first paragraph, or is reported and lost. | C | Weak | Open: how to keep a wrapper `id` that cannot move is undecided |
| T-14 | Text | Sixty-eight names become `Tagged` blocks. Other block elements are fallbacks. | B | Conditional | Closed |
| T-15 | Text | List attributes are copied as strings. Labels are not stored. | A, C | Conditional | Open: validate `Start`. Document an empty `NumberOverride` |
| T-16 | Text | A table is rows and cells. Each cell is converted like a provision's content. | A, C | Sound | Closed |
| T-17 | Text | `Tabular` headings, `TableText` and `Subtable` are `Tagged`. Its tables take its restrictions, `id`, `IdURI` and other attributes. `Orientation` defaults to portrait. | C | Conditional | Part open: tables of a `Tabular` with no `id` share nothing |
| T-18 | Text | `BlockAmendment` and `BlockExtract` are one `QuotedAmendment` with a `tag` and separate target and source classes. | A, C | Conditional | Closed |
| T-19 | Text | `AppendText` attaches to the quotation before it, as normalised runs. | A, C | Weak | Open: keep the leading space of `append_text` |
| T-20 | Text | An unreadable commentary `Type` is reported and kept raw, with `type` None. | C | Sound | Open: explicit unknown enum member is undecided |
| T-21 | Text | A note or resource with no id is skipped. The first of a repeated id is kept and later ones are reported. | C | Conditional | Part open: content of a skipped entry undecided |
| T-22 | Text | A footnote's number is its `Number` child, else its order of first reference among the footnotes without one. | A, C | Conditional | Open: count the provision `FootnoteRef` attribute, if it appears |
| T-23 | Text | Attribute names lose their namespace. | C | Conditional | Open: keep the `xml:` prefix. Report a collision everywhere |
| T-24 | Text | `find_first` takes the first of several names found. The container search passes an unordered set. | C | Weak | Open: pass a tuple. Report a second container |
| T-25 | Text | `element_text` and `child_text` read only the leading text. | C | Conditional | Open: read all descendant text or report mixed content |
| T-26 | Text | `last_segment` is the text after the last slash. | C | Conditional | Open: parse the URI |
| T-27 | Text | A blank value is absent, with no report. | C | Conditional | Open: state per attribute whether blank means absent |
| T-28 | Text | A date is the first `YYYY-MM-DD` at the start of the string. | B, C | Weak | Open: match the whole string |
| T-30 | Text | `flag` reads `true`, `1`, `false` and `0`. Absent is false. | C | Conditional | Closed |
| T-31 | Text | `build_node` maps attributes, keeps the rest and reports the unknown. It carries a two-attribute precedence that no caller uses. | C | Conditional | Open: remove the precedence or fix its empty-value handling |
| T-33 | Text | A `Text` keeps `id`, `Align` and `Hanging`. A list keeps a fixed set. The rest is reported and dropped. | A, C | Conditional | Closed |
| T-34 | Text | Table spans are ASCII positive integers that default to 1. Misplaced children are kept in a cell of their own. | A, C | Sound | Closed |
| T-35 | Text | A footnote defined in a table cell stays in the cell as `Tagged`, unnumbered. | C | Conditional | Open: deferred until worked examples from legislation.gov.uk are reviewed |
| T-36 | Text | MathML is a `Math` run. A `Formula` keeps its runs, number and legend. Alternative versions are ids only. | C | Conditional | Closed |
| T-37 | Text | `Image` is a run, and a block only as a child of `Figure`. | A, C | Sound | Closed |
| T-38 | Text | `Resources` are read into a store with external, binary and XML versions. | A, C | Conditional | Open: test a binary or XML version when one appears |
| T-39 | Text | `Figure`, `Form`, `IncludedDocument` and `KeyList` are blocks that keep their children in order. | A, C | Sound | Closed |
| T-40 | Text | A block may hold provisions. `walk` and `find` do not enter blocks. | C | Conditional | Open: deferred until worked examples from legislation.gov.uk are reviewed |
| T-41 | Text | A table of contents, and the `Correction` and `LaidDraft` headnotes, are `Tagged` blocks. The table is left out of the text hash. | B, C | Conditional | Closed |
| T-42 | Text | `CitationLists` is read into a store of lists of `Citation` runs by id. | A, C | Conditional | Closed |
| T-43 | Text | `DecoratedGroup`, `GroupItem` and `GroupItemRef` are `Tagged` blocks. | A, C | Conditional | Closed |
| T-44 | Text | Attributes of a part with no node of its own are kept in the holder's `attrs` as `Part.name`. | A, C | Conditional | Closed |
| T-45 | Text | Attributes of the note and resource blocks and entries are kept. A footnote may hold provisions. | A, C | Conditional | Closed |
| D-01 | Model | An extent is read through a table of spellings, all or nothing, and an unreadable value is None with one report. | A, B, C, D | Conditional | Closed |
| D-02 | Model | A region is one of four codes, England and Wales are separate, and `all_regions` is the four-region extent. | A, C | Conditional | Closed |
| D-03 | Model | An `Extent` carries `raw`, which is part of its equality and hash. | C | Weak | Open: exclude `raw` from equality and hash |
| D-04 | Model | `slug` joins the site's lower-case country names with `+`. It has no form for the exact-extent operator and no unqualified form for all four regions. | C | Weak | Open: add the `=` and unqualified forms, or remove `slug` |
| D-06 | Model | Three `EuropeanEconomicCommunity*` main types are aliased to `eur`, `eudr` and `eudn`. | B | Conditional | Closed |
| D-07 | Model | Each registry type has a fixed category, which the document's own category does not change. The two agree for every sample document that has a category. | C | Conditional | Part open: report a category that differs from the type's |
| D-08 | Model | Each registry type has one legislature, some by analogy. | C | Conditional | Open: say which rows are placed by analogy |
| D-09 | Model | A six-value citation style is attached to each type, and 19 of 36 are `OTHER`. | C | Weak | Part open: remove or replace the field, undecided |
| D-10 | Model | `first_year` and `last_year` are set for `ukpga` and `ukia` only. | C | Weak | Open: remove, or complete with open upper bounds |
| D-11 | Model | `is_legislation` is false for `ukia` and the four draft types. | C | Conditional | Closed |
| D-14 | Model | `year` is the path text, empty for named items, and `is_regnal` and `calendar_year` follow from it. | C | Weak | Open: match ASCII digits with a full match |
| D-15 | Model | `normalise_uri` rewrites scheme and host of a provision `IdURI` to `http://www.legislation.gov.uk`. | B, C | Conditional | Part open: whether to normalise link URIs is undecided |
| D-19 | Model | A value outside a closed enum is reported and dropped, except `main_type` and `raw_type`. | A, C | Conditional | Closed |
| D-21 | Model | `extent` is the effective extent, `extent_explicit` says whether it was stated, and `None` is unstated. | A, C | Conditional | Part open: state that `None` means unstated |
| D-22 | Model | An absent flag is false, except for four tri-state fields. | A, C | Conditional | Closed |
| D-26 | Model | `is_repealed` infers repeal from `Repealed` status, else from elision-only content when the status is empty. | A, D | Conditional | Part open: maintainer to confirm that other statuses are never repealed by inference |
| D-27 | Model | A container whose children are all repealed is repealed. | D | Weak | Part open: say that it means all content repealed, or remove the clause |
| D-29 | Model | `walk` yields a node, its children, then its variants, and omits provisions held in blocks. | C | Weak | Open: deferred until worked examples are reviewed |
| D-30 | Model | `find` returns the first provision with a given URI, ignoring variants, though URIs repeat. | C | Weak | Open: report repeated URIs or return all matches. Reach into blocks deferred |
| D-31 | Model | An item is a provision if its `kind` is a `ProvisionKind` value. | C | Conditional | Part open: assert the two sets are disjoint |
| D-34 | Model | Relations, associated documents and current status share one shape each, with an `OTHER` kind. | A, C | Conditional | Part open: keep the element name for `OTHER`. Confirm `CurrentStatus` placement |
| D-37 | Model | `Marked`, `Link` and `Citation` each stand for several CLML elements and keep the other attributes. | C | Conditional | Part open: mark sub-references |
| D-39 | Model | `Addition`, `Substitution` and `Repeal` are one `Amendment` class. | A, C | Conditional | Part open: settle the choice for body text |
| D-41 | Model | The registry is a closed list of 36 rows, and an identity needs a registered code. | B, C | Conditional | Closed |
| D-42 | Model | An exact-text table of known source errors reads as no extent without a report. | B, C | Conditional | Part open: per-source override is a later scraper concern |
| D-43 | Model | An unreadable extent is an empty explicit extent on a provision and None elsewhere. | C | Weak | Open: choose one representation |
| D-46 | Model | MathML is kept as XML text in `Math` runs inside typed `Formula` runs. | A, C | Conditional | Closed |
| D-51 | Model | `Drift` logs the first occurrence of each description and counts all, and raises nothing. | C | Conditional | Part open: state the one-collector-per-document guidance |
| D-52 | Model | Attributes that every element may have are kept in `attrs`, with no report. | A, C | Conditional | Closed |

Entries by area and rating:

| Area | Entries | Wrong | Weak | Conditional | Sound |
|---|---|---|---|---|---|
| Metadata and root | 47 | 0 | 6 | 38 | 3 |
| Provision tree | 31 | 0 | 5 | 17 | 9 |
| Text content | 43 | 0 | 5 | 28 | 10 |
| Model and identity | 29 | 0 | 9 | 20 | 0 |
| Total | 150 | 0 | 25 | 103 | 22 |

Entries by area and status:

| Area | Entries | Closed | Part open | Open |
|---|---|---|---|---|
| Metadata and root | 47 | 17 | 2 | 28 |
| Provision tree | 31 | 13 | 6 | 12 |
| Text content | 43 | 17 | 2 | 24 |
| Model and identity | 29 | 8 | 13 | 8 |
| Total | 150 | 55 | 23 | 72 |

### Entries that cover several IDs

Some IDs are cited in entries but have no entry of their own, because the rule they name is documented under another entry. Each is documented once, under the ID in the second column. The IDs are listed so that references to them resolve.

| Other ID | Documented under |
|---|---|
| M-06 | D-01 |
| M-45 | D-41 |
| M-48 | D-01, D-42 |
| M-49 | T-38 |
| P-06 | T-13 |
| P-16 | T-28 |
| P-18 | T-30 |
| T-29 | D-01 |
| T-32 | P-32 |
| D-05 | M-20 |
| D-12 | M-03 |
| D-13 | M-03 |
| D-16 | P-19 |
| D-17 | P-19 |
| D-18 | P-01 |
| D-20 | T-20 |
| D-23 | P-09, P-10, P-11 |
| D-24 | P-26 |
| D-25 | P-21 |
| D-28 | T-04 |
| D-32 | P-07, P-08 |
| D-33 | T-21 |
| D-35 | M-08, M-09, M-18, M-19 |
| D-36 | T-14 |
| D-38 | T-15, T-16 |
| D-40 | M-44 |
| D-44 | P-32 |
| D-45 | T-16 |
| D-47 | T-37, T-38 |
| D-48 | M-39, M-47 |
| D-49 | M-46 |
| D-50 | T-21 |

## Decisions needed

These items need a decision from the maintainer. The entry named for each holds the options.

- **Timestamps (M-41).** Whether a timestamp with no zone is normalised, so that aware and naive values can be compared.
- **Optional booleans (M-36, M-50).** Whether `RequiresApplied` and `Applied` become optional booleans, and whether an unreadable optional boolean becomes `None` and not false.
- **English only (M-19).** Whether the converter enforces English only, and whether `xml:lang` is read as a second source of the language.
- **Subject `scheme` (M-18).** Whether each subject keeps its `scheme`.
- **Parser limits (M-01).** Whether to parse with `huge_tree`, which lifts the libxml2 limits on very large documents.
- **Repeal by inference (D-26).** Confirm that statuses other than `Repealed` are never repealed by inference.
- **Placement of `CurrentStatus` (D-34).** Confirm that `CurrentStatus` stays on `LegislationMetadata`, where it covers primary and EU documents.
- **A retained repeal beside its replacing addition in body text (P-24, T-08, D-39).** The number takes the retained repeal and keeps both runs. Body text keeps both runs and chooses neither. This is the open question recorded in `clml.md`.
- **Fields with no consumer (D-04, D-09, D-10).** Whether to remove `Extent.slug`, the citation style and the year span of a type, or to complete them.
- **A container whose children are all repealed (D-27).** Whether to document that the clause means all content repealed, or to remove it.

## Deferred by the maintainer

These decisions are deferred until worked examples from legislation.gov.uk are reviewed. The entries are Open.

- **Provisions held inside blocks.** Whether `walk`, `find` and `walk_blocks` reach provisions held in table cells, `IntroductoryText` blocks and quoted amendments. See P-32, T-40 and D-29.
- **Footnotes defined in table cells.** Whether they enter `Legislation.footnotes`, with numbers. See T-35.
- **Free text in effect provision containers.** Whether the text inside the containers, in particular the whole `Commenced` text, is kept, reported or left out. See M-39.

## Concerns

The entries below are the ones whose status is Part open or Open. They are ranked by the damage a failure does. Loss or misreading of data that the document holds comes before malformed input that passes, and that comes before a false report. Each line gives the entry, the premises in the register that it depends on, and what remains. The entry holds the full advice. The items that wait for the maintainer are in the two sections above.

### Rated Wrong

No entry is rated Wrong.

### Rated Weak

There are 25 Weak entries, and each is Part open or Open. They fall into three groups, in the order of the damage they do.

**Data that the document holds is lost, misread or unreachable** (14 entries).

- **D-29** (A-179, A-180) `walk`: order and scope. Open: Deferred until worked examples are reviewed.
- **P-33** (A-122) A provision's extent is its own `RestrictExtent`, else the enclosing provision's. Open: Pass the enclosing extent to table cells.
- **M-39** (A-062, A-063) Provision references of an effect. Open: Deferred until worked examples are reviewed (container text).
- **P-11** (A-090, A-091, A-092, A-093) Other attributes accepted and not kept: `DocumentURI`, `NumberOfProvisions`, `NumberFormat`, `FragmentId`, `Version`, `shortId`, `Concurrent`, `AltVersionRefs`. Open: Keep or report `Concurrent`. Correct the `Provision` docstring.
- **P-08** (A-084, A-086, A-087) `Schedules` and `Attachments` are not provisions, and their kept fields decide whether a HEADING is made. Open: Add `id` and `uri` to the kept fields. Report `AltVersionRefs`.
- **M-28** Alternative numbers. Open: Report a skipped entry.
- **M-18** (A-023, A-027, A-028, A-029, A-030) Descriptive fields: title, description, subjects, modified and the Atom links. Open: Subject `scheme` and Welsh filter.
- **T-19** (A-143, A-144) `AppendText` attaches to the quotation before it. Open: Keep the leading space of `append_text`.
- **T-13** (A-134, A-135, A-136) Wrappers are replaced by their content, and the wrapper's `id` moves to the first paragraph. Open: How to keep a wrapper `id` that cannot move is undecided.
- **P-20** (A-103, A-104) The heading is the first `Title`, or the first `Title` of the first `TitleBlock`. Open: Decide whether `title` joins several titles.
- **D-30** (A-179, A-181, A-182) `find`: first match, no variants. Open: Report repeated URIs or return all matches. Reach into blocks deferred.
- **D-43** (A-190, A-191) What an unreadable extent becomes, by field. Open: Choose one representation.
- **D-03** (A-163, A-164) `raw` is part of an extent's identity. Open: Exclude `raw` from equality and hash.
- **D-27** (A-178) `is_repealed`: the rule for containers. Part open: Say that it means all content repealed, or remove the clause.

**The rule accepts more than the definition** (8 entries).

- **M-41** (A-067, A-068) Timestamps. Open: Normalise timestamps with no zone.
- **T-28** (A-153) Dates are read from a prefix. Open: Match the whole string.
- **D-14** (A-172) The form of `year`, `is_regnal` and `calendar_year`. Open: Match ASCII digits with a full match.
- **T-04** (A-127) Elision pattern: three or more dots with optional whitespace, bounded by non-word, non-dot characters. Open: Document as a heuristic. Normalise elision whitespace. Reword the `Elision` docstring.
- **T-24** `find_first` takes the first of several names in order. Open: Pass a tuple. Report a second container.
- **M-32** (A-052) The heuristic for an unfamiliar list of documents. Open: Require `Date` as well as `URI`.
- **M-14** (A-023) The vocabulary check. Open: Check list-container names and Atom relations.
- **P-12** (A-095) One allow-list of attributes is applied to every structural element. Part open: A per-element table is not made.


**Fields with no consumer** (3 entries).

- **D-09** (A-168) Citation style enumeration. Part open: Remove or replace the field, undecided.
- **D-10** (A-169, A-170) Year ranges. Open: Remove, or complete with open upper bounds.
- **D-04** URL slug. Open: Add the `=` and unqualified forms, or remove `slug`.

### Conditional on an Unverified premise

There are 52 entries. Each is sound only if an Unverified or Contradicted premise holds. A premise can be settled in one of two ways. Either check it against documents the converter has not seen, or make the converter report the case where it fails.

- **M-01** (A-002, A-003) Documents that are rejected with ValueError. Part open: `huge_tree` undecided.
- **M-03** (A-007) Grammar of an identity. Open: Year pattern is `\d{4}`, not `[0-9]{4}`.
- **M-05** (A-010) Which root children are read, skipped and reported. Open: Foreign-namespace children not reported.
- **M-09** (A-014) The number, with a fallback to the id. Open: Mismatch report and draft meaning.
- **M-10** (A-016) What "has text" means. Open: Require a body-level child, report a second container.
- **M-12** (A-020, A-021) Indexing `Versions` and reporting dangling references. Open: Duplicate and missing `Version` ids.
- **M-19** (A-032) Language default and Welsh documents. Open: State English only, read `xml:lang`.
- **M-25** (A-045) Interval end: the root end date, else a later `isReplacedBy` date. Open: Report a root end date not after the start.
- **M-26** (A-046) The neighbour links. Open: Match on `hreflang`, strip `/welsh`.
- **M-27** (A-048, A-200) Reading the dates. Open: Report a repeated singleton and a missing `Class`.
- **M-29** (A-049) Supersession links. Open: Normalise the `URI`.
- **M-30** (A-050) Corrections. Open: Check a real `Correction`.
- **M-33** (A-054) The language filter on associated documents. Open: Match `welsh` and `cy` case-insensitively.
- **M-36** (A-058) Defaults and empty values for effects and in-force items. Open: Make `RequiresApplied` and `Applied` optional.
- **M-38** (A-028) Choosing the English text of a repeated element. Open: Compare on the language subtag.
- **M-46** (A-074, A-075, A-150) Dublin Core elements that no field reads are kept by local name. Part open: Blank, Welsh-tagged elements and `scheme` undecided.
- **P-01** (A-081, A-082) The kind table collapses CLML elements into 18 kinds. Part open: Say that depth is in `tag` and `level`. Separate `Group` kind undecided.
- **P-09** (A-089) `Match` is accepted and not kept. Open: Report `Match="false"` with neither `Status` nor an end date.
- **P-14** (A-099) `TerritorialApplication` is not inherited from ancestors, except from the group that wraps the provision. Open: Document non-inheritance. Semantics unconfirmed.
- **P-19** (A-101, A-102) A provision's URI is `IdURI`, else a URI derived from a structural `id`. Open: Check premise 3 when such an element appears.
- **P-21** (A-106) A `Pn` in a `Pngroup` takes the group's `Title` when it has none. Part open: Copy vs accessor undecided.
- **P-22** (A-107) Which note references are collected into `commentary_refs` and `footnote_refs`. Part open: Correct the `commentary_refs` comment.
- **P-24** (A-109, A-110) `number` is the plain text of the runs, with a retained repeal preferred to its replacing addition. Part open: Same choice for body text undecided.
- **P-28** (A-114) Concurrent variants are the children of the referenced `Version` that are marked `Concurrent`. Open: Report a version with no variant.
- **P-29** (A-115, A-116, A-117) Versions in a language other than English are skipped by `Language`. Part open: Report each skip.
- **P-31** (A-118) A variant inherits the extent of the main provision's parent unless it has its own. Open: Report a variant with no `RestrictExtent`.
- **P-32** (A-119, A-120, A-192) Every `P` is a child provision of kind PARAGRAPH. Open: Reach into blocks deferred by the maintainer. A `P` in a note or figure waits for a case in the data.
- **T-01** (A-123) ASCII whitespace runs collapse to one space. Open: Document `xml:space` or honour `preserve`.
- **T-02** (A-123) A paragraph is one flow: a space is dropped when the flow already ends in one, and the flow is stripped at both ends. Open: Count a `Math` run with no token text as content, if such formulae are seen.
- **T-03** (A-126) Non-ASCII spaces are content. Open: One definition of whitespace in every helper.
- **T-05** (A-127, A-129, A-130) A run of exactly four dots is an elision of three plus a full stop. Open: Document the four-dot split as an interpretation.
- **T-06** (A-131) Padding characters become a space. Open: Distinct runs for `BoxPadding` and `DotPadding` (optional).
- **T-10** (A-132) Unknown inline elements become `FallbackInline`, and elements are matched by local name. Open: Namespace matching (optional).
- **T-15** (A-139) Lists: labels are computed later, and the list attributes are copied. Open: Validate `Start`. Document an empty `NumberOverride`.
- **T-17** (A-140) `Tabular` titles are `Tagged`, its tables take its restrictions, and `Orientation` defaults to portrait. Part open: Tables of a `Tabular` with no `id` share nothing.
- **T-21** (A-198) Notes and resources with no id are skipped, and the first of a repeated id is kept. Part open: Content of a skipped entry undecided.
- **T-22** (A-146, A-147) Footnote numbers. Open: Count the provision `FootnoteRef` attribute, if it appears.
- **T-23** (A-149) Attribute names lose their namespace. Open: Keep the `xml:` prefix. Report a collision everywhere.
- **T-25** (A-150) `element_text` and `child_text` read only the leading text. Open: Read all descendant text or report mixed content.
- **T-27** (A-152) Blank values are absent, with no report. Open: State per attribute whether blank means absent.
- **T-31** (A-139) `build_node` precedence, empty values and unknown attributes. Open: Remove the precedence or fix its empty-value handling.
- **T-35** (A-160) Footnotes that a table cell defines stay in the cell. Open: Deferred until worked examples from legislation.gov.uk are reviewed.
- **T-38** (A-079, A-197) `Resources` are a store of resources with their versions. Open: Test a binary or XML version when one appears.
- **T-40** (A-120) A block may hold provisions, and `walk` and `find` do not enter blocks. Open: Deferred until worked examples from legislation.gov.uk are reviewed.
- **D-07** (A-166) A registry `category` beside CLML's `DocumentCategory`. Part open: Report a category that differs from the type's.
- **D-08** (A-166, A-167) Curated legislature per type. Open: Say which rows are placed by analogy.
- **D-21** (A-118, A-176) The effective extent of a provision, and what `None` means. Part open: State that `None` means unstated.
- **D-26** (A-127) `is_repealed`: repeal inferred from the content. Part open: Maintainer to confirm that other statuses are never repealed by inference.
- **D-34** (A-184) Metadata consolidation and the `OTHER` fallback. Part open: Keep the element name for `OTHER`. Confirm `CurrentStatus` placement.
- **D-37** (A-185) Generic marks, merged links and merged citations. Part open: Mark sub-references.
- **D-42** (A-189) A table of known source errors in extents. Part open: Per-source override is a later scraper concern.
- **D-51** (A-199) The drift collector. Part open: State the one-collector-per-document guidance.

### Conditional on an Observed premise

There are 12 entries. They hold for the documents seen, or by a definition that the code does not enforce. The fix for each is the one in its entry, mostly to report a violation to drift or to assert the invariant.

- **M-02** (A-004, A-005) Where the work identity comes from. Open: No fallback when `IdURI` is unreadable.
- **M-04** (A-008, A-009) Which root attributes are read, left out and reported. Open: `xml:lang` not read as a language source.
- **M-08** (A-011) The metadata year, with a fallback to the id. Open: Pattern and mismatch report.
- **M-13** (A-022) Choosing the class element, and deciding the document is EU. Open: Derive `eu` from the chosen element, report a second one.
- **M-34** (A-055, A-201) Which attributes of an associated document are read. Open: Report a negative size.
- **M-35** (A-056) An effect without an `EffectId` is skipped. Open: Decide on id-less effects if they occur.
- **M-47** (A-076) Range flags are folded into the end sections of a range. Open: Separate field for the origin undecided.
- **M-50** (A-080) An unreadable optional boolean is read as false. Open: Return `None` for an unreadable value.
- **T-26** (A-151) `last_segment` is the last path segment of a URI. Open: Parse the URI.
- **D-15** (A-173) URI normalisation. Part open: Whether to normalise link URIs is undecided.
- **D-31** The block-or-provision discriminator. Part open: Assert the two sets are disjoint.
- **D-39** (A-186) Shape of an `Amendment` run. Part open: Settle the choice for body text.

### Sound, with an item open

There are 4 entries. Their rules follow from Defined premises. Each has a small addition or a decision left.

- **P-10** `AltDates` and `ValidDates` are kept as the tokens written. Open: Typed form undecided until first read.
- **P-30** A version already being converted is not converted again. Open: Report the skip to drift.
- **T-08** Attributes of citations, links and amendments are kept. Open: Reading of a retained `Repeal` beside an `Addition` in body text is undecided.
- **T-20** An unreadable commentary `Type` is kept raw. Open: Explicit unknown enum member is undecided.

## Assumptions register

Every Observed, Unverified or Contradicted premise that an entry relies on, with duplicates merged. There are 207 premises: 93 Observed, 101 Unverified and 13 Contradicted.

- **Observed**: true of the sample documents. It is evidence that the premise holds there and nothing more.
- **Unverified**: assumed. Nothing in the converter or the definitions checks it.
- **Contradicted**: assumed by the converter, and shown false by the schema, the guide or a document. It is kept here because the entries that name it depend on it.

The entry IDs name the entries whose argument uses the premise. Premises that the definitions state (Defined) are not listed. The numbers are stable labels and are not reused, so a row can sit out of order within its area.

### Metadata and root

| No. | Premise | Status | Entries |
|---|---|---|---|
| A-001 | Failed downloads arrive as HTML or truncated XML. | Observed | M-01 |
| A-002 | No input makes pydantic raise during model construction. | Unverified | M-01 |
| A-003 | No legitimate document exceeds the libxml2 limits without `huge_tree`. | Unverified | M-01 |
| A-004 | Every real document carries a root `IdURI` that names the work. | Observed | M-02 |
| A-005 | `dc:identifier` is a legislation.gov.uk URI that may end in a version date or a provision path. | Observed | M-02 |
| A-006 | Every item identifier has one of the three shapes, a reign is a letter-initial alphanumeric word and a number is letters and digits. | Observed | M-03 |
| A-007 | The input to `LegislationId.parse` is an item identifier and no other path whose type is registered and whose shape fits. | Unverified | M-03 |
| A-008 | The root `xml:lang` agrees with `dc:language` where both exist. | Observed | M-04, M-19 |
| A-009 | Roots carry none of the fragment attributes `AltDates`, `ValidDates`, `ConfersPower`, `BlanketAmendment`, `Concurrent`, `FragmentId` or `Version`. | Observed | M-04 |
| A-010 | The only root child outside the legislation namespace is `ukm:Metadata`. | Unverified | M-05 |
| A-011 | The metadata year equals the year in a non-regnal id. | Observed | M-08 |
| A-012 | The metadata number equals the number in the id for items other than drafts. | Observed | M-09 |
| A-013 | For drafts the metadata number differs from the number in the id. | Observed | M-09 |
| A-014 | Consumers identify an item by `id` and not by `number`. | Unverified | M-09 |
| A-015 | An item that exists only as a PDF has no class container. | Observed | M-10 |
| A-016 | A document that has a class container has text. | Unverified | M-10 |
| A-017 | A whole-item `dc:identifier` is the item's address optionally followed by version, language and view segments, and a part's continues with a provision path. | Observed | M-11 |
| A-018 | The set of version, language and view segments is complete. | Unverified | M-11 |
| A-019 | A document without a usable `dc:identifier` is whole. | Unverified | M-11 |
| A-020 | Ids of `Version` elements are unique and present. | Unverified | M-12 |
| A-021 | A document holds every commentary, footnote and margin note that it refers to, as the key references of the schema require. Three sample documents refer to commentaries that `Commentaries` lacks. | Contradicted | M-12, T-09 |
| A-022 | A document is of EU origin exactly when it has `EUMetadata`, and `dct:alternative` occurs only on EU documents. | Observed | M-13, M-46 |
| A-023 | An Atom link other than `replaces` and `isReplacedBy` carries nothing the model needs. | Unverified | M-14, M-18 |
| A-024 | The `ConfersPower` and `BlanketAmendment` lists occur in the metadata-only resource and not in the full document. | Observed | M-15 |
| A-026 | No sample document has `DepartmentCode` or `Citations`. | Observed | M-17 |
| A-027 | A document has a `dc:title`. | Observed | M-18 |
| A-028 | Only the first English element of a repeated one matters. | Unverified | M-18, M-38 |
| A-029 | An empty title is an acceptable placeholder. | Unverified | M-18 |
| A-030 | A `dc:subject` is fully described by its text. | Contradicted | M-18 |
| A-031 | A document with no `dc:language` is English. | Observed | M-19 |
| A-032 | Welsh documents are filtered out before the parser. | Unverified | M-19 |
| A-033 | A Welsh document is told by `dc:language="cy"`. | Observed | M-19 |
| A-034 | Every registered code is on the site's type listing. | Observed | M-20 |
| A-035 | The registry's category of a type equals the `DocumentCategory` of every document of that type that has one. | Observed | M-20, D-07 |
| A-036 | The suffix of `DocumentURI` names the original version and the site serves the words interchangeably. | Observed | M-21 |
| A-037 | The four suffix words are the complete set. | Unverified | M-21 |
| A-038 | The site's word for an original version follows the CLML category, and it is `created` for ministerial orders and church instruments. | Observed | M-22 |
| A-039 | The category is readable on an original version. | Unverified | M-22 |
| A-040 | A version's key is its start date, which equals `dct:valid`. | Observed | M-23, M-24 |
| A-041 | The date in `DocumentURI` is the requested date and may fall inside a longer version. | Observed | M-23 |
| A-042 | Every revised document has a start date. | Observed | M-23 |
| A-043 | Where `dct:valid` is absent the root start date is the start of the version. | Unverified | M-24 |
| A-044 | The title of `isReplacedBy` is the start of the next version, and a stale link on the latest version names a date before its start. | Observed | M-25 |
| A-045 | A link dated after the start is correct, and the root end date of an older version is correct. | Unverified | M-25 |
| A-046 | A document has at most one `replaces` and one `isReplacedBy` link in its language, and the last segment of an address is a label. | Unverified | M-26 |
| A-047 | The title of a neighbour link is a date or a word. | Observed | M-26 |
| A-048 | Singleton date elements occur once in secondary metadata. | Unverified | M-27 |
| A-049 | The `URI` of a `Supersedes` is in the canonical host form. | Unverified | M-29 |
| A-050 | Delivered corrections behave as the guide's example shows. | Unverified | M-30 |
| A-051 | A `Note`'s `DocumentURI` addresses the notes resource and its `IdURI` is the id of the same resource. | Observed | M-31 |
| A-052 | A `ukm:` list whose children all carry `URI` is a list of associated documents. | Unverified | M-32 |
| A-053 | The `Language` of an associated document is absent, `Welsh` or `Mixed`. | Observed | M-33 |
| A-054 | A Welsh associated document is marked by `Language` alone. | Unverified | M-33 |
| A-055 | `Size` is in bytes. | Observed | M-34 |
| A-056 | Every effect carries an `EffectId`. | Observed | M-35 |
| A-057 | `RequiresApplied` is present on every effect. | Observed | M-36 |
| A-058 | An absent `Applied` means not applied. | Unverified | M-36 |
| A-059 | An empty `Qualification` means no qualification. | Observed | M-36 |
| A-060 | The text "SAME AS AFFECTED" with its letters joined by `+` recurs on effects extents (2,447 values in 34 files, and 2,444 in the documents that convert). | Observed | M-37, D-01, D-42 |
| A-061 | English titles are untagged or not `cy`, and Welsh text is tagged `cy`. | Observed | M-38 |
| A-062 | The sections' `URI` is the corrected form where it differs from the range's. | Observed | M-39 |
| A-063 | The mixed text in a provision container carries nothing that the references lack. The sentence after a citation in the `Commenced` of `aip/Geo2/13/8` and the words that open 42 `AffectedProvisions` and 50 `AffectingProvisions` are not in the references. | Contradicted | M-39 |
| A-064 | The class, year and number of an effect agree with its URIs. | Observed | M-40 |
| A-065 | `affectingLegislation` is free text. | Observed | M-40 |
| A-067 | Every timestamp has a zone suffix. | Contradicted | M-41 |
| A-068 | The accepted forms are those of XML Schema. | Contradicted | M-41 |
| A-069 | A treaty `Code` is an entry in the authority table and not always a URI. | Observed | M-42 |
| A-070 | Each EU identifier occurs once. | Unverified | M-42 |
| A-071 | EU treaties are identified by a name only, no other type is, and the treaty's `Name/@Value` is the name in its id. Each of the five treaty names is a word that starts with a letter and holds letters, digits and hyphens. | Observed | M-44 |
| A-072 | The registry holds every type that the site serves for items. | Unverified | D-41 |
| A-073 | A path whose first segment is not a type, such as `effect/...`, is not an item. | Observed | D-41 |
| A-074 | A blank or Welsh-tagged Dublin Core element carries nothing the model needs. | Unverified | M-46 |
| A-075 | No two unread `dc:` and `dct:` elements share a local name. | Unverified | M-46 |
| A-076 | A range's `FoundStart` and `FoundEnd` agree with its sections' `FoundRef`. | Observed | M-47 |
| A-077 | The off-list forms of an extent are spelling variants and parentheses: `S.`, `E.W.` and `(E+W)`. | Observed | D-01 |
| A-078 | A value with one unknown extent term is unreliable as a whole, and full stops and spaces inside a term carry no meaning. | Unverified | D-01 |
| A-079 | Binary and XML resource versions behave as the schema says. None occurs in the data. | Unverified | T-38 |
| A-080 | Each optional boolean attribute holds a valid `xsd:boolean`. | Observed | M-50 |
| A-200 | A time that XML Schema allows can be read by `time.fromisoformat`. `24:00:00` is valid XML Schema and is rejected. | Contradicted | M-27 |
| A-201 | `Type` of an `OtherDocument` is a short label (`signlang`), and no other kind of associated document has one. | Observed | M-34 |
| A-202 | `Affected` and `Affecting` hold one of three messages that the site generates, and never name an item. | Observed | M-51 |
| A-203 | Each of `AffectingCommencementSections`, `AffectedExtentSections` and `AffectingExtentSections` holds one `/id/` URI, and `AffectingRoyalAssent` a date. | Observed | M-51 |
| A-204 | `AffectingCommencementSections` is not a copy of the `CommencementAuthority` child. | Observed | M-51 |

### Provision tree

| No. | Premise | Status | Entries |
|---|---|---|---|
| A-081 | Dispatch is on the local name only, so a name means the same thing in any namespace or position. | Unverified | P-01 |
| A-082 | Consumers that need depth use `tag` and `level`, not `kind`. | Unverified | P-01 |
| A-083 | An unknown element in a provision position has the grammar of a structural element (a heading, then content). | Unverified | P-02 |
| A-084 | Loose text and tails between the children of a container, `Schedules` or `Attachments` carry nothing. | Unverified | P-02, P-08 |
| A-085 | No class container in the data has an attribute. | Observed | P-07 |
| A-086 | The only information on `Schedules` and `Attachments` is a heading and the fragment attributes. | Unverified | P-08 |
| A-087 | A `Schedules` carries no `id` or `IdURI` that identifies it. One carries a generated id. | Observed | P-08 |
| A-088 | Every `Match="false"` has a non-empty `Status` or a `RestrictEndDate`. | Observed | P-09 |
| A-089 | `Match` never carries a fact that `status` and the dates lack. | Unverified | P-09 |
| A-090 | `DocumentURI` is `IdURI` plus a version label that duplicates the document version or the extent. | Observed | P-11 |
| A-091 | `NumberFormat` is always `default`. | Observed | P-11 |
| A-092 | `shortId` adds nothing to `id` and `IdURI`. | Unverified | P-11 |
| A-093 | `Concurrent` is implied by `concurrent` being non-empty. | Contradicted | P-11 |
| A-095 | An attribute allowed on one structural element is harmless on another. | Unverified | P-12 |
| A-096 | A consumer reads an extent with no regions as unreadable and not as "applies nowhere". | Unverified | P-13 |
| A-097 | The nearest ancestor that names a region is the best estimate for the descendants of an unreadable extent. | Unverified | P-13 |
| A-098 | A known source error in an extent does not occur on a provision. | Unverified | P-13 |
| A-099 | `TerritorialApplication` has no inheritance rule, and an ancestor's value does not apply to descendants. | Unverified | P-14 |
| A-100 | Every element with both an `id` and an `IdURI` has a derivation that reproduces the `IdURI`. | Observed | P-19 |
| A-101 | Where `IdURI` is absent and the id begins with a structural token, the derivation is right. | Unverified | P-19 |
| A-102 | An id without a structural prefix names no provision of this document. | Unverified | P-19 |
| A-103 | With several titles the first is the heading and the rest are secondary. | Contradicted | P-20 |
| A-104 | Only the first `TitleBlock` of an element matters. | Unverified | P-20 |
| A-105 | The children of a group have no title of their own in the sample. | Observed | P-21 |
| A-106 | Repeating a group's title and its commentary references on each child harms no consumer. | Unverified | P-21 |
| A-107 | The asymmetry between commentary and footnote references from a heading has no meaning. | Unverified | P-22 |
| A-108 | Headings that hold a `FootnoteRef` occur in the sample. | Observed | P-22 |
| A-109 | A retained repeal and its replacing addition are siblings in a number. | Unverified | P-24 |
| A-110 | Alternatives other than a linked retained repeal and addition are rare enough to be concatenated. | Unverified | P-24 |
| A-111 | No number in the sample holds a retained repeal beside a replacing addition. | Observed | P-24 |
| A-112 | The position of a note reference within a number does not matter. | Unverified | P-26, P-27 |
| A-113 | Every `Version` that holds a provision has one child marked `Concurrent` with its own `RestrictExtent`. | Observed | P-28, P-31 |
| A-114 | Any other child of a referenced `Version` is not a variant. | Unverified | P-28 |
| A-115 | An alternative in another language always carries a `Language` other than English. | Unverified | P-29 |
| A-116 | A `Version` marked `notApplicable` holds no text in another language. | Unverified | P-29 |
| A-117 | A version in another language can hold children marked `Concurrent`. | Unverified | P-29 |
| A-118 | A concurrent variant without its own `RestrictExtent` inherits from the parent of the main provision. | Unverified | P-31, D-21 |
| A-119 | A `P` occurs only where provisions are wanted. | Unverified | P-32 |
| A-120 | A consumer can reach provisions held in blocks by walking the blocks, and does not need them in `walk` and `find`. | Unverified | P-32, T-40 |
| A-121 | The `P` elements of the sample carry restrictions and identifiers (249 extents, 248 starts, 149 ids), and a generated `P` id names no provision. | Observed | P-32 |
| A-122 | A provision inside a table cell has no extent from its surroundings. | Contradicted | P-33 |
| A-207 | No published document has an `Include`. | Observed | P-03 |

### Text content

| No. | Premise | Status | Entries |
|---|---|---|---|
| A-123 | Whitespace in mixed content is authored with no meaning, and a pretty-printer never adds whitespace beside an inline element. | Unverified | T-01, T-02 |
| A-124 | No element carries `xml:space="preserve"`. | Observed | T-01 |
| A-125 | Non-ASCII spaces are deliberate content. | Observed | T-03 |
| A-126 | Downstream code treats U+00A0 and U+0020 as different where it matters. | Unverified | T-03 |
| A-127 | A bounded run of three or more dots always means repealed text, never a leader or blank. Elisions are not split across nodes, the ASCII dot is the only marker, and original text has no such run for another reason. | Unverified | T-04, T-05, D-26 |
| A-128 | The fourth dot of a four-dot run is sentence punctuation. Observed for the 74 runs that follow a note marker. | Observed | T-05 |
| A-129 | A run of five or more dots holds no punctuation. | Unverified | T-05 |
| A-130 | The fourth dot of a four-dot run that is the first text of an amendment element, or sits in a contents title, is sentence punctuation. | Unverified | T-05 |
| A-131 | Padding characters carry no content, and a box is not a blank to fill in. | Unverified | T-06 |
| A-132 | No foreign-namespace element shares a local name with a handled CLML element. | Unverified | T-10 |
| A-134 | A wrapper `id` is followed by a first block that is a free paragraph, and that block is the right target. The nine wrapper ids in the data meet it. | Observed | T-13 |
| A-135 | `ScheduleBody` and the other bodies add no information beyond their position and `id`. | Unverified | T-13 |
| A-136 | The boundary between sibling wrappers of one provision is not needed. | Unverified | T-13 |
| A-137 | The `TAGGED_BLOCKS` list and the handlers cover the block elements that occur in the data. | Observed | T-14 |
| A-138 | Unknown block elements hold only text and nested markup. | Unverified | T-14 |
| A-139 | A list label can be computed from `Type`, `Start`, `Decoration` and `NumberOverride`, an empty `NumberOverride` means none, and an empty attribute can be stored as an empty string. | Unverified | T-15, T-31 |
| A-140 | A `Tabular` that has no `id` needs no identity of its own in the model. | Unverified | T-17 |
| A-141 | `Subtable` does not occur. | Observed | T-17 |
| A-142 | `NumberFormat` on a quotation is a typesetting hint with no meaning. | Unverified | T-18 |
| A-143 | `AppendText` never starts or ends with a meaningful space. One value, `" and"`, does. | Contradicted | T-19 |
| A-144 | Nothing that produces output sits between `AppendText` and its quotation. | Observed | T-19 |
| A-145 | Note and resource ids are unique within a document. The schema enforces it for `Footnote` only. | Observed | T-21 |
| A-146 | Footnotes are numbered in the order of first reference. | Unverified | T-22 |
| A-147 | A footnote is referred to by a `FootnoteRef` element, not by the provision attribute. No document uses the attribute. | Unverified | T-22 |
| A-148 | No element has two attributes with the same local name. | Observed | T-23 |
| A-149 | An unqualified `lang` and `xml:lang` need not be told apart. | Unverified | T-23, D-52 |
| A-150 | Dublin Core elements hold only text, and interior whitespace needs no normalisation. | Unverified | M-46, T-25 |
| A-151 | URIs given to `last_segment` have no query or fragment, and the last segment is the label. | Observed | T-26 |
| A-152 | A blank attribute value carries no information for the attributes read through `parse_value`. It does for `PuncBefore` and `PuncAfter`, which are read elsewhere. | Unverified | T-27 |
| A-153 | Whatever follows the date in a date value is a time or a zone. Date-time values occur in 52 `Date` attributes of one document. | Observed | T-28 |
| A-154 | Boolean attributes are written `true` or `false` only. | Observed | T-30 |
| A-155 | An absent boolean attribute means false, and no consumer needs "absent" told from "false". | Unverified | T-30, D-22 |
| A-156 | No call maps two attributes to one field. | Observed | T-31 |
| A-157 | A `P` occurs only where a walk converts provisions, and every `P` with an `id` has an `IdURI`. | Observed | P-32 |
| A-158 | A consumer that draws a paragraph reads `align` and `hanging` against the schema's lists of values. | Unverified | T-33 |
| A-159 | A footnote defined in a table cell is referred to from the same document (198 footnotes in four EU documents). | Observed | T-35 |
| A-160 | A renderer can number or show the footnotes that a cell defines. | Unverified | T-35 |
| A-161 | The alternative versions of a formula carry nothing that the MathML lacks. | Unverified | T-36 |
| A-206 | The entries of a `Contents` repeat headings that the document holds, so a search loses nothing without them. Observed in part: 761 of 1,106 `ContentsTitle` texts equal a heading of the same document. | Observed | T-41 |
| A-208 | A `Contents` entry holds a number, a title and nested entries, and nothing else. | Observed | T-41 |
| A-209 | No published document has a `CitationLists` block or a `CitationListRef`. | Observed | T-42 |
| A-210 | No published document in the data has a `DecoratedGroup`, `GroupItem` or `GroupItemRef`. | Observed | T-43 |
| A-211 | No stored `Where`, `Key` or `AppendText` has an attribute. | Observed | T-44 |
| A-212 | No stored note, resource, block or version has an attribute other than `id`, `Type`, `Source` and `URI`, and no footnote holds a `Division`. | Observed | T-45 |

### Model and identity

| No. | Premise | Status | Entries |
|---|---|---|---|
| A-162 | No indexed document needs `E.U.` to be represented. | Unverified | D-02 |
| A-163 | Consumers compare extents by region set and not by text. | Unverified | D-03 |
| A-164 | The same extent set is never written two ways. | Contradicted | D-03 |
| A-165 | The EEC main types are served under `eur`, `eudr` and `eudn`, and nothing needs the EEC and EU forms told apart. | Unverified | D-06 |
| A-166 | A type has one category and one legislature for all time, and any category suits a type outside legislation. | Unverified | D-07, D-08 |
| A-167 | The placement by analogy is right for the rows the table omits. | Unverified | D-08 |
| A-168 | Citation forms can share one enum value without loss. | Unverified | D-09 |
| A-169 | The two year spans in the registry agree with the type facets of the feed. | Observed | D-10 |
| A-170 | The span of a type is fixed, and the upper year bound stays ahead of the data. | Unverified | D-10 |
| A-171 | A draft instrument and an impact assessment are not legislation. | Unverified | D-11 |
| A-172 | A year of four digits is a calendar year. | Observed | D-14 |
| A-173 | `http://www.legislation.gov.uk` is the form of every `IdURI`, and `https://www.legislation.gov.uk` occurs in 174 other `URI` values. | Observed | D-15 |
| A-174 | Losing an out-of-list enum value is acceptable if reported. | Unverified | D-19 |
| A-175 | Fifty-one of 132 documents with text have no root `RestrictExtent`. | Observed | D-21 |
| A-176 | An absent root extent means "not stated". | Unverified | D-21 |
| A-177 | A repealed provision's text is replaced by dots. | Observed | D-26 |
| A-178 | A heading whose children are all repealed is repealed, an empty provision is not, and variants need not be considered. | Unverified | D-27 |
| A-179 | Variants belong after a node's subtree in a walk, and the caller of `find` wants the main variant. | Unverified | D-29, D-30 |
| A-180 | Every provision of a document is a child of a provision. | Contradicted | D-29 |
| A-181 | Variants share the main provision's URI. | Observed | D-30 |
| A-182 | A URI identifies one provision. | Contradicted | D-30 |
| A-183 | Documents attached to the explanatory note are told apart by their position under `Notes`. | Observed | D-34 |
| A-184 | An unlisted associated kind can safely be called `OTHER`. | Unverified | D-34 |
| A-185 | A consumer needs nothing beyond the mark name, and a `CitationSubRef` always has a `CitationRef`. | Unverified | D-37 |
| A-186 | A `Repeal` with `RetainText` keeps real text. | Observed | D-39 |
| A-187 | A feed that answers 200 with zero results marks a routable code, and 404 does not. | Observed | D-41 |
| A-188 | The site's table of types lists every supported code, and unlisted main types are not served. | Unverified | D-41 |
| A-189 | The list of known source errors in extents is complete. | Unverified | D-42 |
| A-190 | No unreadable provision extent occurs in the 238 documents. | Observed | D-43 |
| A-191 | A consumer tells an unreadable extent from an absent one by `extent_explicit` or the report. | Unverified | D-43 |
| A-192 | A consumer reads a provision's own text through `walk_blocks`. | Unverified | P-32 |
| A-193 | A `Tabular` that has an `id` has an `IdURI` and a `DocumentURI` too (62 elements in six documents). | Observed | T-17 |
| A-194 | A `Formula` occurs in block position, in all 185 cases. | Observed | D-46 |
| A-195 | The token text of a `Math` run is adequate for search. | Unverified | D-46 |
| A-196 | No `ResourceRef` is dangling, and `Orientation="block"` occurs. | Observed | T-37, T-38 |
| A-197 | Binary and XML resource versions are small enough to hold in the model. | Unverified | T-38 |
| A-198 | The first of two elements with one id is the one that the text refers to. | Unverified | T-21 |
| A-199 | The number of distinct drift descriptions is small, and a description needs no document identity. | Unverified | D-51 |

## Entries

### Metadata and root

The entry point (`parser.py`), the Dublin Core and Atom metadata, the version label and interval, dates, relations, associated documents, unapplied effects and EU metadata, and the root-level blocks (`Versions`, `Resources`). Items that copy an attribute or child straight into a field are not entries.

#### M-01 Documents that are rejected with ValueError

- **Where**: `parser:_load`, `parser:Parser._open`, `parser:Parser._parse_metadata_block`, `parser:Parser._check_whole_item`.
- **Purpose**: Model invariant. A `Legislation` always has an identity and always comes from a whole CLML item. An HTML error page, a truncated download or a fragment must not become an empty or misleading model.
- **The rule**: `ValueError` is raised in five cases.
  1. The bytes are not well-formed XML under a parser with entities, DTDs and network access off.
  2. The root is not `{legislation}Legislation`.
  3. The identity cannot be read (M-02, M-03, D-41).
  4. The `dc:identifier` names a part of the item (M-11).
  5. There is no `ukm:Metadata` child. This is raised when the metadata block is read, so `Parser.has_text`, which only loads the document, does not raise it.

  Everything else is drift.
- **Basis**: C. What is fatal is a choice.
- **Premises**:
  1. Failed downloads arrive as HTML or truncated XML (Observed: of the 238 sample files, 26 have a root other than `Legislation`, mostly HTML pages and impact assessments, and 6 are not well-formed).
  2. The schema makes `Metadata` optional (Defined: the root content model has `minOccurs="0"` for it). The converter requires it as a design choice, because identity, classification and version have no other source.
  3. No input reaches model construction in a way that makes pydantic raise (Unverified). A pydantic `ValidationError` is a `ValueError`, so such a failure would look like a rejection.
  4. No legitimate document exceeds the libxml2 limits that apply without `huge_tree`, namely a single text node over 10 MB and nesting over 256 levels (Unverified).
- **Necessity**: **Qualified yes.** Only the rejection of a missing `Metadata` is a choice. Rejecting non-XML input and non-`Legislation` roots is necessary, because there is nothing to read. A model without a title, classification and version would need invented values, so the `Metadata` choice is a sound one.
- **Sufficiency**: **Qualified yes.** It holds only if premises 3 and 4 hold, and it rejects a schema-valid document with no `Metadata` by design. The checks run in a fixed order and each failure has its own message, so a bad input is rejected before any model is built. A well-formed document with a text node over 10 MB is rejected as "not parseable". Nothing checks premise 3.
- **Evidence**: A synthetic document with an 11 MB `dc:description` is rejected with "Text node too long". A synthetic root with no `Metadata` raises "document has no ukm:Metadata". Of the 238 sample files, 202 convert and 36 raise: 26 for the root, 6 for malformed XML and 4 for a part of an item.
- **Rating**: Conditional (premises 3 and 4).
- **Status**: **Part open.** The rejection of a `Metadata`-less document is listed in the `Parser.parse` docstring and in `docs/working_notes/clml.md`, and argued as a scope choice here. Whether to parse with `huge_tree=True` is not decided.

#### M-02 Where the work identity comes from

- **Where**: `parser:Parser._open`.
- **Purpose**: Model invariant. `Legislation.id` must be the stable identity shared by every version of an item.
- **The rule**: Read `IdURI` on the root. If it is absent or empty, use the text of `ukm:Metadata/dc:identifier`. Parse the result with `LegislationId.parse` (M-03). A value that does not parse raises `ValueError`. There is no second attempt when `IdURI` is present but unreadable.
- **Basis**: B. The guide does not say which source names the work. In some documents `dc:identifier` echoes the requested date or part, so `IdURI` is the stable one.
- **Premises**:
  1. `IdURI` names the work, without version or language (Defined: `OptionalURIs` documents it as the URI "to the id").
  2. `IdURI` is optional on the root (Defined: the root takes `OptionalURIs`).
  3. Every real document carries `IdURI` (Observed: all 206 sample documents with a `Legislation` root).
  4. `dc:identifier`, when used, is a legislation.gov.uk URI that may end in a version date or a provision path (Observed). The guide's pre-publication examples show `urn:isbn:...` (Defined), which does not parse.
- **Necessity**: **Yes.** The fallback is necessary for schema-valid documents that lack `IdURI` (premise 2). Without it they would be rejected. Preferring `IdURI` is necessary, because the identifier can name the requested version or a part.
- **Sufficiency**: **Qualified yes.** It holds only if premises 3 and 4 hold. For documents with `IdURI` the identity is right whenever the grammar in M-03 accepts the value. When `IdURI` is present and unreadable, `ValueError` is raised even if `dc:identifier` is good. A pre-publication `urn:isbn:` identifier raises `ValueError`.
- **Evidence**: A synthetic `IdURI="urn:x"` with a good `dc:identifier` is rejected. A synthetic root with no `IdURI` and a dated `dc:identifier` reads the identity from the identifier. Every one of the 206 sample documents has `IdURI`.
- **Rating**: Conditional (premises 3 and 4).
- **Status**: **Open.** `_open` makes no second attempt with `dc:identifier` when `IdURI` is unreadable.

#### M-03 Grammar of an identity

*Also covers D-12 and D-13.*

- **Where**: `identity:LegislationId.parse`, called from `parser:Parser._open`.
- **Purpose**: Accept the identity of every real item, including pre-1963 regnal ones, and refuse paths that are not items. A failure rejects the whole document (M-01).
- **The rule**: The host, a leading `id/`, a query and a fragment are removed and the path is split on `/`. The first segment must be a registered type (D-41). The rest is tested by position.
  - For a type identified by name, a name is the identity (M-44).
  - A four-digit second segment and an alphanumeric third segment that is not a session word give `type/YYYY/number`.
  - A four-digit second segment, a session word (`Sess`, then letters and digits) and an alphanumeric number give `type/YYYY/session/number`. `year` is `YYYY/session`, as in `aosp/1540/SessDec3/10`.
  - Otherwise three more segments give `type/reign/years/number`. The reign is any word that starts with a letter and holds letters and digits. The years are a number or two joined by a hyphen. The number is alphanumeric. `year` is `reign/years`.

  Segments after the number (a provision path, a version, `made`) are ignored. Nothing else parses.
- **Basis**: B for the shapes, which follow the guide's identifier section and the data. D for the reign test, which accepts any letter-initial word instead of a list of monarchs.
- **Premises**:
  1. An item identifier has one of the four shapes (Observed: every item-shaped `/id/` reference in the downloaded data parses, apart from five `eud` references that fail the type check in D-41. The data holds 180,659 distinct references, most of them effect ids and listing paths).
  2. A reign is a letter-initial alphanumeric word (Observed: `Geo5`, `Edw8and1Geo6`, `Cha2Sess4`, `Anne`).
  3. A number is letters and digits (Observed in the references above, including roman numerals and ISBNs such as `011079768X`).
  4. The input is an item identifier and no other path whose type is registered and whose shape fits (Unverified).
  5. A session after a calendar year is the word `Sess` followed by letters and digits (Observed: `SessDec3` and `SessMar14`, the sessions of the three Acts that the `aosp` feed for 1540 lists; no other calendar year is followed by a session).
- **Necessity**: **Yes.** Some test is necessary to tell `ukpga/Geo5/22-23/4` from a non-item. A positional test needs no vocabulary, so it covers reigns that have not been seen. The type check (D-41) and the number pattern keep it from accepting arbitrary paths.
- **Sufficiency**: **Qualified yes.** It holds only if premises 4 and 5 hold, and the rule is looser than the schema in three ways. Every observed item identity is read, including the two Acts of the Irish Parliament with a session in the reign (`aip/Cha2Sess4/14-15/3`) and the three Acts of the Old Scottish Parliament of 1540 with a session after the year (`aosp/1540/SessDec3/10`). Paths that are not items are refused: `ukpga/2018/data.feed`, `changes/2018/12`, `ukpga/2018`. `ukpga/Foo/1/2` is accepted as a regnal identity. `\d` matches non-ASCII digits, so `ukpga/٢٠١٨/12` is accepted with the year `٢٠١٨`. The `$` anchor admits a trailing newline, so a year of `2018` followed by a newline is accepted. None of these occurs in the data.
- **Evidence**: Direct calls give the results above. The two `aip` documents and all five `eut` documents of the sample convert.
- **Rating**: Conditional (premises 4 and 5).
- **Status**: **Open.** The calendar-year pattern in `identity` is `^\d{4}$`, and `[0-9]{4}` with an end-of-string anchor is not used.

#### M-04 Which root attributes are read, kept, left out and reported

- **Where**: `parser:_ROOT_ATTR_READ`, `parser:_ROOT_ATTR_KEPT`, `parser:_ROOT_ATTR_SKIPPED`, `parser:Parser._parse_metadata_block`.
- **Purpose**: Fidelity, with a scope decision. Keep identity, extent, dates, status and schema version, and every other attribute that the document states about itself. Leave out what is derived or is not about the item.
- **The rule**: `DocumentURI`, `IdURI`, `SchemaVersion`, `RestrictExtent`, `RestrictStartDate`, `RestrictEndDate`, `TerritorialApplication` and `Status` are read. `AltDates`, `ValidDates`, `ConfersPower`, `BlanketAmendment`, `AltVersionRefs`, `id`, `xml:space` and `xml:base` are kept as written in `LegislationMetadata.attrs`, by local name. `NumberOfProvisions`, `schemaLocation`, `lang`, `Match`, `Concurrent`, `FragmentId` and `Version` are left out on purpose, `Match` for the reason given in P-09. Any other root attribute is drift. Matching is by local name, so a namespaced attribute with the same local name counts. `Status` holds whitespace-separated tokens read into a set of the same `Status` values that provisions use (P-17). A token outside the enumeration is reported and dropped. The check runs for `parse` and for `parse_metadata`. The attributes of the class container (P-07) and of the note and resource blocks (T-45) are added to the same dictionary, under the name of the element.
- **Basis**: C. The schema's fragment attributes `Concurrent`, `FragmentId` and `Version` describe the fragment that the site served and not an item.
- **Premises**:
  1. `NumberOfProvisions` is derived from the text (Defined: the schema says it is added automatically when published).
  2. `xml:lang` repeats `dc:language` (Observed: of the 19 roots that carry it, 16 are `en` and 3 are `cy`, and each agrees with its `dc:language`).
  3. Roots carry none of the fragment attributes (Observed: none of the 39,337 stored roots has `AltDates`, `ValidDates`, `ConfersPower`, `BlanketAmendment`, `Concurrent`, `FragmentId` or `Version`).
  4. A root `Status` says why the item as a whole is not in force (Defined: the schema's `FragmentAttributes/Status`, with the values `Prospective`, `Dead`, `Discarded` and `Repealed`).
- **Necessity**: **Yes.** Skipping derived data loses nothing a user could see. Reading `Status` is necessary, because three sample roots (EU decisions and a regulation) carry `Repealed`. Keeping the other attributes the schema defines on a root is necessary for a copy of the document, and reporting the rest is necessary for the drift policy to mean anything.
- **Sufficiency**: **Qualified yes.** It holds only if premises 2 and 3 hold. A document with `xml:lang="cy"` and no `dc:language` reads as English (M-19), silently. A root with `Concurrent`, `FragmentId` or `Version` is accepted and the value lost, silently. A namespaced attribute whose local name is `lang` is accepted as the skipped one.
- **Evidence**: Over the 206 roots no attribute falls outside the read and skipped sets, and over the 39,337 roots of the census none has an attribute that is kept in `attrs`. `Match` is on the root of four other documents, such as `ssi/2008/163`. A synthetic `Status="Repealed Frozen"` reads as `{Repealed}` with one drift line for `Frozen`. A hand-built root with `AltDates`, `ValidDates`, `ConfersPower="true"`, `BlanketAmendment`, `id`, `xml:space`, `xml:base` and `AltVersionRefs` keeps all eight in `attrs` with no drift line, and one with `Concurrent`, `FragmentId` and `Version` gives no line and no value.
- **Rating**: Conditional (premises 2 and 3).
- **Status**: **Open.** `lang` is in the skipped set, so `xml:lang` is not read as a second source of the language (M-19).

#### M-05 Which root children are read, skipped and reported

- **Where**: `parser:_ROOT_CHILD_READ`, `parser:_ROOT_CHILD_SKIPPED`, `parser:Parser._check_root`.
- **Purpose**: Fidelity and drift detection for the part of the document outside the class container.
- **The rule**: `Commentaries`, `Footnotes`, `MarginNotes`, `Versions`, `Resources` and `CitationLists` are read (M-12, T-38, T-42 and the note entries). `Contents` is skipped. A `Contents` inside a schedule, an appendix or a quotation is not a root child and is kept (T-41). Any other child in the legislation namespace is drift. Children in other namespaces are not checked. The check and the reads happen in `Parser.parse` only. The check runs for every document, including one with no class container. The reads run only when there is a container (M-10). `parse_metadata` reads the metadata block and neither checks nor reads the root's other children.
- **Basis**: C.
- **Premises**:
  1. `Contents` is a table of contents and so repeats the structure (Defined by the guide).
  2. The only root child outside the legislation namespace is `ukm:Metadata` (Unverified).
  3. A metadata-only parse needs none of the other blocks (a scope decision).
- **Necessity**: **Yes.** Skipping `Contents` loses nothing, since it is generated from the structure. Reading the six blocks is necessary because text refers to them by id.
- **Sufficiency**: **Qualified yes.** It holds only if premise 2 holds. Every legislation-namespace child is read, skipped or reported. A foreign-namespace child is dropped without drift.
- **Evidence**: Over the sample no root has a child outside the known sets. A synthetic `<Foo/>` gives one drift line under `parse` and none under `parse_metadata`. A hand-built `CitationLists` is read into `Legislation.citation_lists` with no drift line. A synthetic `<Foo/>` in a document with no class container is reported under `parse`. A synthetic foreign-namespace child gives none under either.
- **Rating**: Conditional (premise 2).
- **Status**: **Open.** Foreign-namespace root children are not reported.

#### M-07 Filling the source's schema version

- **Where**: `parser:Parser._parse_metadata_block`.
- **Purpose**: Convenience. Record which CLML schema version the stored body was written to.
- **The rule**: If the caller's `Source` is of kind CLML and has no `schema_version`, a copy is made with the root `SchemaVersion`, which may be `None`. A caller-supplied version wins. A source of another kind is not changed.
- **Basis**: C.
- **Premises**:
  1. The root `SchemaVersion` describes the document (Defined: the attribute group says so).
- **Necessity**: **No.** It is a convenience. The caller could read the attribute itself, so removing the rule loses nothing that cannot be rebuilt.
- **Sufficiency**: **Yes.** The rule is sound. When the attribute is absent the schema's default (2.2) would apply under validation, but the model stores `None`, which means "not stated". That is a representation choice, not an error.
- **Evidence**: A synthetic `SchemaVersion="2.4"` is filled for a CLML source, kept at the caller's `9` when given, and not filled for a PDF source.
- **Rating**: Sound.
- **Status**: **Closed.** Keep as is.

#### M-08 The metadata year, with a fallback to the id

*Also covers D-35.*

- **Where**: `parser:Parser._read_year`, `parser:_calendar_year`.
- **Purpose**: Model invariant. `year` is a calendar year or `None`. For a regnal id it is the calendar year of the metadata.
- **The rule**: Take `ukm:Year/@Value` if, once stripped, it matches `\d{4}`. Otherwise report it and use the calendar year of the id. A regnal id or an id with no year gives `None`. A missing or blank `Year` is reported only when the id has a year, so a treaty (M-44) is not reported.
- **Basis**: D for the four-digit test, C for the fallback.
- **Premises**:
  1. `Year` is free text in the schema (Defined: `xsd:string`), so a check is needed to produce an integer.
  2. For a non-regnal id the metadata year equals the year in the id (Observed: all 202 converted sample documents).
  3. A regnal id has no calendar year in it (Defined by the id grammar, M-03).
- **Necessity**: **Qualified yes.** The check is necessary because the type is free text. The fallback is only a convenience for documents with no usable `Year`, which the schema forbids for primary and secondary metadata.
- **Sufficiency**: **Qualified yes.** It holds only if premise 2 holds, and the pattern admits two odd forms. `\d` matches non-ASCII digits and `int` converts them, so `٢٠٢٠` reads as 2020 with no drift. The value `0000` is accepted. A metadata year that disagrees with the id year is believed without a report. For a regnal id with no `Year` the result is `None` and one drift line.
- **Evidence**: Synthetic Arabic-Indic digits read as 2020. Synthetic `0000` reads as 0. A synthetic `Year` of 2019 under an id of 2020 reads as 2019. The regnal documents of the sample have metadata years such as 1625 (`aep/Cha1/1/7`), 1705 (`aip/Anne/4/8`) and 1931.
- **Rating**: Conditional (premise 2).
- **Status**: **Open.** The pattern is `\d{4}` and a disagreement between the metadata year and the id year is not reported.

#### M-09 The number, with a fallback to the id

*Also covers D-35.*

- **Where**: `parser:Parser._parse_metadata_block`.
- **Purpose**: Model invariant. `number` is a required string.
- **The rule**: `number` is `ukm:Number/@Value`, stripped, or the number in the id if that is absent or blank.
- **Basis**: C.
- **Premises**:
  1. `Number` is optional for some metadata (Defined: an unnumbered draft has only an ISBN, and a treaty has none).
  2. For items other than drafts the metadata number equals the number in the id (Observed: all of them in the sample, including roman-numeral local Acts).
  3. For drafts the metadata number, where there is one, is a different kind of value from the number in the id (Observed: five sample drafts carry a `Number` such as `304` or `1393`, and their ids end in an ISBN or a ten-digit number).
  4. Consumers identify an item by `id` and not by `number` (Unverified).
- **Necessity**: **Yes.** Some value is necessary because the field is required. The metadata is the displayed number and the id is the only other source.
- **Sufficiency**: **Qualified yes.** It holds only if premise 4 holds. The result is always a string. For a draft it is the draft's own number when given and the ISBN-like id number otherwise, so `number` means different things for different drafts. A disagreement between the two sources is not reported.
- **Evidence**: Four sample drafts (two `nidsr`, one `sdsi`, one `ukdsi`) have no `Number` and read the id's number. Five (`nidsr/2014/9780337995033`, `sdsi/2003/0110617177`, `sdsi/2012/9780111017708`, `ukdsi/2009/9780111487624`, `ukdsi/2022/9780348241150`) have one that differs from the id.
- **Rating**: Conditional (premise 4).
- **Status**: **Open.** A disagreement between the two sources is not reported, and the meaning of `number` for a draft is not stated in the model or the docs.

#### M-10 What "has text" means

- **Where**: `parser:Parser.parse`, `parser:Parser.has_text`, `parser:_find_class_container`, `parser:Parser._parse_metadata_block`.
- **Purpose**: Tell an item whose text is in CLML from one that is metadata only (a PDF-only item), so that the PDF fallbacks can be used.
- **The rule**: `has_text` is true if the root has a `Primary`, `Secondary` or `EURetained` child. The search takes the names from a set, so if two containers were present the one found would depend on hash order, and nothing reports it. If there is no container, `parse` returns the metadata alone. The root children are checked (M-05), but the blocks in M-05 are not read.
- **Basis**: B. The guide does not define it.
- **Premises**:
  1. An item that exists only as a PDF has no class container (Observed: the 70 converted sample documents with `has_text` false have no root child but `Metadata`).
  2. A document with a container has text (Unverified).
  3. At most one container exists (Defined: the schema allows a choice of one).
- **Necessity**: **Yes.** Some test is necessary. `NumberOfProvisions="0"` is an alternative signal that is deliberately not read (M-04), and it would be wrong as a test, since only 51 of the 70 documents without a container carry it.
- **Sufficiency**: **Qualified yes.** It holds only if premise 2 holds. Premise 2 fails for an empty container, which gives `has_text=True` with an empty body and no drift. Premise 3 is Defined, but a document that broke it would be read silently from one arbitrary container.
- **Evidence**: A synthetic `<Secondary/>` gives `has_text=True` and `body=[]`. A synthetic `Primary` beside a `Secondary` converts one of them with no drift. A synthetic document with no container and a stray `<Foo/>` gives `has_text=False` and one drift line for `Foo`.
- **Rating**: Conditional (premise 2).
- **Status**: **Open.** The container is not required to hold a body-level child (`Body` or `EUBody`), and a second container is not reported.

#### M-11 Parts of an item are rejected

- **Where**: `parser:Parser._check_whole_item`, `parser:_VERSION_SEGMENT`.
- **Purpose**: Model invariant. A `Legislation` is one version of one whole item. The site serves parts of an item from the same URL scheme (`/introduction`, `/section/6`), and the root of such a part carries the whole item's `IdURI`, dates and extent. Only the `dc:identifier` shows that the text is partial.
- **The rule**: Take the path of `dc:identifier` after `normalise_uri`. If it is on legislation.gov.uk, and after an optional `id/` begins with the path of the work (M-03), and what follows holds any segment that does not fully match `YYYY-MM-DD`, `enacted`, `made`, `adopted`, `created`, `prospective`, `sld`, `welsh` or `contents`, then `ValueError` is raised. A missing identifier, one on another host, and one that does not begin with the work path are accepted.
- **Basis**: C for rejecting rather than flagging. A flag would still return a record whose label and interval are those of the whole item. D for the list of version, language and view segments, which stands in for the site's URL grammar.
- **Premises**:
  1. A whole-item document has a `dc:identifier` that is the address of the item, optionally followed by version, language and view segments (Observed: all 206 sample documents with a `Legislation` root have one, and for the 202 that convert, none continues beyond those segments).
  2. A part of an item has a `dc:identifier` that continues with a provision path (Observed: `/introduction`, `/section/6`, `/section/6/<date>`).
  3. The set of version, language and view segments is complete (Unverified: `sld` and `prospective` are not in the guide, and `prospective` was not met in an identifier).
  4. A document without a usable `dc:identifier` is whole (Unverified: the schema makes every Dublin Core element optional).
- **Necessity**: **Yes.** A check is necessary if parts can reach the parser, and they can, as the site returns them for the same URL forms. The identifier is the only signal on the root.
- **Sufficiency**: **Qualified yes.** It holds only if premises 3 and 4 hold. A part whose identifier continues with a provision segment is rejected. A part with no identifier, or one off the site, is accepted as a whole item (premise 4). A whole item whose identifier carries a segment outside the list is rejected. For example `/data.xml` is, which would reject a good document with a clear message.
- **Evidence**: The four sample fragments (the introduction of `ukpga/2018/12` and three `ukpga/1985/67` section documents) are rejected. Synthetic `/article/3`, `/body` and `/data.xml` are rejected. `/welsh`, a document with no identifier and one on another host are accepted.
- **Rating**: Conditional (premises 3 and 4).
- **Status**: **Closed.** Keep as is. The segment list is held in `_VERSION_SEGMENT` and in `docs/working_notes/clml.md`, and is extended if the site adds a view or format name. The rating is Conditional because premises 3 and 4 are Unverified: the segment list may be incomplete, and a document with no usable `dc:identifier` is taken as whole.

#### M-12 Indexing `Versions` and reporting dangling references

- **Where**: `parser:Parser._index_versions`, `parser:Parser._check_references`.
- **Purpose**: Let concurrent provisions find their `Version` elements, and report notes and resources that a reference names but the document lacks.
- **The rule**: Every child of `Versions` with a non-empty `id` is stored under that id. A later child with the same id replaces an earlier one without a report. A child with no id is skipped without a report. After conversion each reference recorded in `note_refs` (to a commentary, footnote, margin note or resource) is checked against what was read, and an absent one is drift. A footnote defined in a table cell counts as present. Both steps run only when the document has a class container. The attributes of `Versions` itself (`id`, `xml:lang`, `xml:space`, `xml:base`, `AltVersionRefs`) are checked and kept in `LegislationMetadata.attrs` as `Versions.<name>` (T-45). The attributes of a `Version` other than `id` (`Class`, `Description`, `Language`, `RestrictOutput` and the common ones) are not read here: `Language` is read by P-29, and the others are accepted and not kept.
- **Basis**: C.
- **Premises**:
  1. Ids of `Version` elements are unique and present (Unverified. The guide only says that duplicate element ids are allowed inside an alternative `Version`).
  2. Every child of `Versions` is a `Version` (Defined by the schema).
  3. A complete document holds every note and resource it refers to (Defined: the schema has key references for footnotes, margin notes and commentaries. Three sample documents break it, see Evidence).
- **Necessity**: **Qualified yes.** The index is necessary for resolving `AltVersionRefs`. The reference check is only a diagnostic and does not change the output.
- **Sufficiency**: **Qualified yes.** It holds only if premise 1 holds. A duplicate `Version` id silently keeps the last, while a duplicate note or resource id keeps the first (T-21), so the two rules differ. A child with no id vanishes. Because fragments are rejected (M-11), a reference to an absent note is a real fault and not a part-document artefact.
- **Evidence**: In the sample `Description` is on 152 `Version` elements, `RestrictOutput` on 137, `Class` on 36 (`graphic` on 29, `text` on 7) and `Language` on 7, none of which the model keeps except to filter on `Language`. A synthetic pair of `Version id="v1"` and a `Version` with no id give one index entry and no drift. A synthetic reference to a missing commentary and a missing footnote gives two drift lines. Three sample documents have references that the check reports. `ukpga/1996/56` and `ukpga/2010/4` each name one commentary that `Commentaries` lacks, and `eut/eea-agreement` names four. The fault is in the source.
- **Rating**: Conditional (premise 1).
- **Status**: **Open.** Duplicate and missing `Version` ids are not reported, and the last of a repeated id wins.

#### M-13 Choosing the class element, and deciding the document is EU

- **Where**: `metadata:class_metadata`, `metadata:MetadataParser.parse_eu`.
- **Purpose**: Find the one element that holds classification, numbers, dates and effects, and fill `eu` only for EU documents.
- **The rule**: The class element is the first present of `PrimaryMetadata`, `SecondaryMetadata`, `EUMetadata`, in that order. `parse_eu` independently looks for an `EUMetadata` child of `Metadata` and returns `None` if there is none. `dct:alternative` is read only inside `parse_eu`.
- **Basis**: C for the order and for tying EU-ness to the element, B for the link between EU and `EUMetadata`.
- **Premises**:
  1. A document has exactly one class element (Defined: the schema has a choice).
  2. A document is of EU origin exactly when it has `EUMetadata`, which is when its category is `euretained` (Observed: the 19 EU documents of the sample).
  3. `dct:alternative` occurs only on EU documents (Observed: all 10 occurrences are in EU documents).
- **Necessity**: **Yes.** A choice rule is necessary. Tying `eu` to the element is simpler than testing the category and needs no extra input.
- **Sufficiency**: **Qualified yes.** It holds only if premises 1 to 3 hold. With two class elements the first in the fixed order wins without a report, and `parse_eu` may still find an `EUMetadata`. The result is then classified from one element and carries the `eu` block of another. A non-EU document with `dct:alternative` loses it silently, because `dublin_core` leaves that element out (M-46).
- **Evidence**: A synthetic `SecondaryMetadata` followed by `PrimaryMetadata` reads as primary. A synthetic `PrimaryMetadata` with a stray `EUMetadata` gives a filled `eu`.
- **Rating**: Conditional (premises 1 to 3).
- **Status**: **Open.** A second class element is not reported, and `eu` is found independently of the chosen element.

#### M-14 The vocabulary check

- **Where**: `metadata:MetadataParser.check_vocabulary`, `metadata:_METADATA_KNOWN`, `metadata:_CLASS_KNOWN`, `metadata:MetadataParser.parse_associated`.
- **Purpose**: Drift detection. A `ukm:` element that the converter has no opinion about must be visible.
- **The rule**: Each `ukm:` child of `Metadata` and of the class element whose name is not in the known set is drift. The known set holds names that are read and names that are skipped with a stated reason (M-15, M-17). The children of `Notes` other than `Note`, `Alternatives` and `CorrectionSlips` are reported when the associated documents are read. The attributes of a `Note`, a `Supersedes`, a `Correction` and each associated document are checked as well. Dublin Core elements are not checked, because every one that is not read is kept (M-46). Atom links of any other relation are ignored without a report. The names of the children inside a list container such as `Alternatives` are not checked.
- **Basis**: C.
- **Premises**:
  1. The elements that matter are children of `Metadata` or of the class element (Defined by the schema).
  2. An Atom link that is not a `replaces` or `isReplacedBy` carries nothing the model needs (Unverified. A scope decision gives the reasons: one version is kept per item, and formats and navigation follow from the identity).
- **Necessity**: **Yes.** Without the check, unknown elements vanish and the drift policy is empty. The rule is diagnostic only and does not change the output.
- **Sufficiency**: **Qualified no.** It covers the children of `Metadata` and of the class element and nothing inside a list container. A `ukm:` element inside a list container is accepted as a document whatever its name, so `Alternatives/Foo` with a `URI` passes silently. An unexpected Atom relation is invisible.
- **Evidence**: A synthetic `Notes` with an extra child and an unknown `ukm:Foo` in `Metadata` are reported. A synthetic `Alternatives/Foo URI="a"` is read as a document and gives no drift.
- **Rating**: Weak.
- **Status**: **Open.** The element names inside list containers and the Atom relations are not checked.

#### M-15 `ConfersPower` and `BlanketAmendment` are kept as lists of provisions, and `Statistics` is skipped

- **Where**: `metadata:MetadataParser.parse_provision_links`, `metadata:_METADATA_KNOWN`, `legislation:ProvisionLink`, `LegislationMetadata.confers_power` and `blanket_amendments`.
- **Purpose**: Fidelity. `ConfersPower` and `BlanketAmendment` list the provisions of the item that confer power to make secondary legislation and that make a blanket amendment, by `IdURI` with an optional `title`. The lists are carried in the metadata-only resource of an item and are absent from its full `data.xml`, so a body-less parse is the one place that has them. `Statistics` holds counts that the site derives on each page load.
- **The rule**: Each `ukm:ConfersPower` and `ukm:BlanketAmendment` child of `Metadata` becomes a `ProvisionLink` with its `IdURI` (normalised) as `uri` and its `title`. An entry with no `IdURI` is reported and skipped, and any other attribute or child is reported. The lists are read by `parse` and by `parse_metadata`. `Statistics` is accepted by the vocabulary check and never read. A provision carries the matching flag on itself (`confers_power`, `blanket_amendment`), and a flag on an element stands for the provisions below it, so a consumer that wants the provisions that confer power from the body must apply the same ancestor rule. A flag on a `P1group`, `P2group` or `P3group` is the flag of the provision it wraps (P-15), and the group's own node carries it too.
- **Basis**: A for the lists, and for `Statistics` (the schema says the site generates it).
- **Premises**:
  1. The lists occur in the metadata-only resource and not in the full document. Observed: no stored document has either list, and for `ukpga/2020/17` the resources document lists 77 `ConfersPower` provisions, of which the full document flags 36 on the provision itself and 41 through a flagged ancestor.
  2. `Statistics` can be derived from the text (Defined by the schema).
- **Necessity**: **Yes.** The lists are the only record of which provisions confer power when the body is absent, and the flags on the provisions do not give the same set (premise 1).
- **Sufficiency**: **Yes.** Every list entry that the schema allows is kept with its `title`. The lists are not checked against the flags of the body, so a list that disagrees with the body is kept as written.
- **Evidence**: A hand-built `ConfersPower` with `IdURI` and `title` and a `BlanketAmendment` with an `IdURI` read into two `ProvisionLink` records with no drift line. No stored document has either list, because the stored documents are the full ones.
- **Rating**: Conditional (premise 1).
- **Status**: **Closed.** Keep. The rating is Conditional because premise 1 is Observed in the one item compared and in the data. The read path has been exercised on hand-built input.

#### M-16 `DocumentCurrentStatus` is read into a record on the metadata

- **Where**: `metadata:MetadataParser.parse_current_status`, `legislation:CurrentStatus`.
- **Purpose**: Fidelity. The element records whether UK legislation has amended an EU item and whether the item is in force or repealed, which neither the effects nor any other field give.
- **The rule**: If the class element has a `DocumentCurrentStatus`, `UKAmended/@Value` is read as an optional boolean and `InForce/@Value` as one of `true`, `UKRepealed`, `EURepealed` and `UKEURepealed`. A value outside the enumeration is reported and read as `None`. Other children are reported. Without the element `current_status` is `None`. An absent `UKAmended` is `None`, so a stated `false` stays distinct from "not stated".
- **Basis**: A for what is read. C for holding it in a record on the metadata. The schema allows the element in the primary, secondary and EU class elements, while `EUMetadata` is read only from `Metadata/EUMetadata`, so fields there would lose it elsewhere.
- **Premises**:
  1. `UKAmended` is `xsd:boolean` and a `false` must be explicit and not inferred (Defined).
  2. `InForce` takes the four values above (Defined).
  3. The element is not derivable from the unapplied effects (Defined: `UKAmended` false is not inferable, and repeal by EU legislation appears in no UK effect).
- **Necessity**: **Yes.** It is necessary to keep the fact, because it cannot be derived.
- **Sufficiency**: **Yes.** For every input the schema allows, the record holds what the source states. A malformed `UKAmended` is outside the schema and is reported (see M-50).
- **Evidence**: 15 sample documents carry the element, all with `UKAmended`. None has an `InForce` child, so that path is tested on synthetic input only: `UKAmended false` with `InForce UKRepealed` reads as stated, and `InForce Value="gone"` reads as `None` with one drift line.
- **Rating**: Sound.
- **Status**: **Closed.** Keep as is.

#### M-17 `DepartmentCode`, `Citations` and the extraction timestamps

- **Where**: `metadata:MetadataParser.parse_cited_by`, `metadata:_CLASS_KNOWN`, `parser:Parser._parse_metadata_block`, `legislation:CitingItem`.
- **Purpose**: Keep what the document says about the item, and leave out what is provenance of the site's processing.
- **The rule**: `DepartmentCode/@Value`, stripped, is read into `department_code`. `EURLexExtracted`, `XMLGenerated` and `XMLImported` are accepted and never read. `Citations` in the class element is read into `LegislationMetadata.cited_by`. Each `Citation` becomes a `CitingItem` with its `URI` (normalised) and `Title`, and the commentaries it holds as `Commentary` records, with the `Ref` as the `id` (T-20). A `Citation` with no `URI`, and a child of `Citations` or of `Citation` that is not expected, are reported.
- **Basis**: A for `DepartmentCode` and `Citations`. C for leaving out the timestamps.
- **Premises**:
  1. `DepartmentCode` is the department's domestic serial number, printed on the first page of the print version (Defined by the guide).
  2. The three timestamps record when the site downloaded, converted and imported an EU document, and they change whenever it is imported again (Defined: the guide calls them extraction and conversion metadata).
  3. `Citations` describes links from other documents that cite this one, which are used by the site's "Found References" page and are normally absent from published CLML (Defined by the schema). No sample document has one (Observed).
- **Necessity**: **Yes.** `DepartmentCode` is necessary for secondary-legislation fidelity, since it is a visible value, and `Citations` is data about the item when it occurs. Skipping the timestamps is justified because they say nothing about the item.
- **Sufficiency**: **Yes.** Every `DepartmentCode` is read. Every `Citation` the schema allows is kept with its commentaries. A `ukm:Citation` is not the `ukm:Citation` of an effect or the `Citation` of the text, and the model keeps the three apart.
- **Evidence**: No sample document has `DepartmentCode` or `Citations`. A synthetic `DepartmentCode Value="ODPM 3032"` reads as `'ODPM 3032'`. A hand-built `ukm:Citations` with one `Citation` and one `Commentary` reads into one `CitingItem` and one `Commentary` with no drift line.
- **Rating**: Conditional (premise 3).
- **Status**: **Closed.** Keep. The rating is Conditional because premise 3 is Observed: the `Citations` path and the `DepartmentCode` path have been exercised on hand-built input only.

#### M-18 Descriptive fields: title, description, subjects, modified and the Atom links

*Also covers D-35.*

- **Where**: `metadata:MetadataParser.parse_title`, `metadata:MetadataParser.parse_description`, `prelims:long_title`, `parser:Parser._parse_metadata_block`, `metadata:english_text`, `metadata:_link_label`.
- **Purpose**: Fidelity of the descriptive metadata, within the scope of one version per item.
- **The rule**: `title` is the first `dc:title` that is not tagged `xml:lang="cy"` and has text (M-38). If there is none, the title is `""` and one drift line is written. `description` is the text of the `LongTitle` in the prelims of the text (`PrimaryPrelims`), with the text of the inline elements inside it, which the site shows as the long title. If the prelims have none, it is the first `dc:description` chosen as the title is. Text that is only dots (the mark of repealed text) is no long title and no description, so an item whose long title has been repealed has none from the prelims and takes its `dc:description` if that is text. `subjects` holds the text of every non-blank `dc:subject`, in order, with no language filter and no `scheme`. `dc:modified` is read as a date and any time is cut off (M-41). The Atom links read are `replaces` and `isReplacedBy` (M-26). Other Atom links are not read.
- **Basis**: C.
- **Premises**:
  1. A document has a `dc:title` (Observed: every converted sample document has one. The schema makes every Dublin Core element optional, so absence is allowed and reported). A `dc:description` is the long title when there is one (Contradicted: for some items it is the title (`Treason Act 1695`), an ISBN, or the Bill's description; the `LongTitle` is preferred for that reason).
  2. Only the first English element of a repeated one matters (Unverified: the schema allows repeats).
  3. An empty title is an acceptable placeholder (Unverified, and reported).
  4. A `dc:subject` is fully described by its text (Contradicted: every Dublin Core element has an optional `scheme`, and 67 of the 134 `dc:subject` elements in the sample carry `scheme="SIheading"`. The schema also allows `xml:lang` on each).
  5. The Atom links that are not read carry nothing the model needs (Unverified, see M-14).
- **Necessity**: **Yes.** Reading the title is necessary. Skipping `hasVersion` and navigation links follows from the scope decision to keep one version per item.
- **Sufficiency**: **Qualified no.** The title and description rules are right, and the subject rule is not. A missing title gives `""` with a drift line, so an untitled document is visible. The `scheme` of a subject is lost with no report, so a statutory-instrument heading cannot be told from a free keyword. A subject tagged `cy` is kept as English text.
- **Evidence**: A synthetic document with no `dc:title` gives `title=''` and one drift line. A synthetic Welsh title and description placed first give the English ones. A synthetic `dc:subject xml:lang="cy"` is read as `'W'`. In a stratified sample of 1,784 stored items of 40 types and year bands, 1,363 had a `dc:description` and 1,571 have a description: 306 gained one, from the `LongTitle` (7 of 35 UK Acts of 2021, and the older local Acts and Acts of the English Parliament whose `dc:description` is absent or only the title; of all 301 stored `ukpga`, `asp`, `asc`, `ukcm` and `ukla` items of 2022 and later, 296 have a long title now, where none had a `dc:description`, and the other 5 are repealed with an empty `LongTitle`), 98 secondary instruments lost a description that was only dots, and 68 changed, mostly Northern Ireland Acts whose `dc:description` is the Bill's description without `An Act` (`Make provision about ...`) and which now read as the long title (`An Act to make provision about ...`). All 18 items checked against the site's `data.xml` read the same.
- **Rating**: Weak.
- **Status**: **Open.** `subjects` is a list of strings with no `scheme` and no Welsh filter. Where blank and Welsh-tagged subjects should go is undecided (see M-46).

#### M-19 Language default and Welsh documents

*Also covers D-35.*

- **Where**: `parser:Parser._parse_metadata_block`.
- **Purpose**: Record the language of the document, in a project that keeps English only.
- **The rule**: `language` is the text of the first `dc:language`, or `"en"` if there is none or it is blank. No check enforces the English-only scope.
- **Basis**: C.
- **Premises**:
  1. A document with no `dc:language` is English (Observed: 37 sample documents have none, none of them marks itself Welsh with a root `xml:lang`, and the three Welsh documents all carry `dc:language`).
  2. Welsh documents are filtered out before the parser (a scope decision, Unverified: nothing in the parser checks it).
  3. A Welsh document is told by `dc:language="cy"` (Observed: the three Welsh sample documents also have `xml:lang="cy"` on the root).
- **Necessity**: **Qualified yes.** The default is necessary because the field has a value. Enforcement of the scope could live in the caller instead.
- **Sufficiency**: **Qualified yes.** It holds only if premise 2 holds. A document with `xml:lang="cy"` and no `dc:language` reads as English, because the root attribute is skipped (M-04). A Welsh document converts normally with `language="cy"`. Its label can equal the English one (M-22), so the pair of work id and label is not unique across languages.
- **Evidence**: The Welsh as-enacted resource document of `anaw/2016/3` has language `cy` and label `enacted`, the same as the English as-enacted label. A synthetic root with `xml:lang="cy"` and no `dc:language` gives `en`.
- **Rating**: Conditional (premise 2).
- **Status**: **Open.** The root `xml:lang` is not a second source of the language, the English-only rule is not stated in the model or the docs, and a non-English document is neither rejected nor flagged.

#### M-20 Classification: enums, raw main type and the registry check

*Also covers D-05.*

- **Where**: `metadata:MetadataParser.parse_classification`, `metadata:ukm_value`, `registry:type_for_clml`.
- **Purpose**: Fidelity of the classification, with a diagnostic when `main_type` names a type that the registry does not hold.
- **The rule**: `DocumentCategory`, `DocumentMinorType` and `DocumentStatus` are stripped and read as the model's enums. A value outside the enum is reported and read as `None`. `DocumentMainType` is stripped and kept as written whether or not the registry knows it. If `type_for_clml` does not know it, one drift line is written. Blank values are `None`. The CLML category is the one carried, and the registry's own category is not consulted.
- **Registry rows**: The registry holds a type only when the site's type facets or its table of legislation types list the code. `gbppa` and `wdsi` are held because the table lists them and their feeds answer. `nidsi` is in the table but its feed answers 404, so it is not held.
- **Basis**: A for the enums. B for the registry, which follows the site's listings. C for carrying the CLML category.
- **Premises**:
  1. The enums equal the schema's (Defined: `CategoryType`, `DocumentStatus` and `UKMinorType` are enumerations, and the model copies them).
  2. Every registered code is on the site's type listing (Observed: the 36 rows come from the facets and the table).
  3. The schema's `DocumentMainType` has twelve values that the registry lacks: `UnitedKingdomPrivateAct`, `NorthernIrelandDraftOrderInCouncil`, `EuropeanUnionCorrigendum`, `EuropeanUnionOfficialJournal`, `EuropeanUnionOther`, `EuropeanUnion`, `EuropeanCommission`, `EuropeanEconomicCommunity`, `NorthernIrelandStatutoryRuleLocal`, `ScottishStatutoryInstrumentLocal`, `UnitedKingdomStatutoryInstrumentLocal` and `WelshStatutoryInstrumentLocal` (Defined, checked against the schema). Their codes are not confirmed by any listing.
  4. The registry's category of a type equals the `DocumentCategory` of every document of that type that has one (Observed: every sample document of a registered type, including the six `nisi` documents, which are secondary in both).
- **Necessity**: **Yes.** Keeping the schema's own value is necessary for fidelity. A diagnostic for an unregistered type is useful because the registry must grow with the site.
- **Sufficiency**: **Qualified yes.** It holds only if premise 2 holds, and a category that disagrees with the registry is not seen (premise 4). No value that the schema allows is lost. An unregistered main type is kept and reported once per occurrence. A category, minor type or status outside the schema is reported and lost. A disagreement between the CLML category and the registry's is not reported, and premise 4 says that none occurs in the sample.
- **Evidence**: Synthetic `UnitedKingdomPrivateAct` and `Nonsense` are kept with one drift line each. Synthetic `" UnitedKingdomStatutoryInstrument "` reads without drift. `GreatBritainPrivateOrPersonalAct`, `WelshDraftStatutoryInstrument` and the `EuropeanEconomicCommunity` regulation, directive and decision map to registered codes.
- **Rating**: Conditional (premise 2).
- **Status**: **Closed.** Decided: the registry holds only the types that the site lists, and any other main type is kept as written and reported. `nidsi` is registered as a draft type (secondary, UK Parliament, `is_legislation` false) if it appears, and `docs/feeds.md` records why it is absent. See D-11. The rating is Conditional because premise 2 is Observed and not defined: it describes the listing as read.

#### M-21 Which versions are original

- **Where**: `metadata:MetadataParser._version_label`, `metadata:_URI_ORIGINAL_LABELS`, `legislation:LegislationMetadata.revised`.
- **Purpose**: Decide which versions carry a name (`enacted`, `made`, `adopted`) and which carry a date. The code does not state what a label is for, so M-21 to M-23 take it to be the canonical name of a version within an item.
- **The rule**: A version is original if its `DocumentStatus` is `final`. If the status is absent or unreadable, it is original when the last segment of the root `DocumentURI` is `enacted`, `made`, `created` or `adopted`. A version with any other status is not original. The model's `revised` says the same in one value: false for `final`, true for `revised`, None for any other status. It says that no change made after the item was made has been applied to the text; the changes that the site lists as not yet applied are in `unapplied_effects`, which an original version can also have (249 of the 1,328 `final` items in a sample of 1,500 stored items).
- **Basis**: B. The guide defines `final` as "as made, enacted or adopted" (Defined). The suffix words come from observed URLs.
- **Premises**:
  1. `final` marks the original version (Defined).
  2. The suffix of `DocumentURI` names the original version, and the site serves the words interchangeably for any kind of item (Observed: `uksi/2023/100` answers both `/enacted` and `/made`).
  3. The four suffix words are the complete set (Unverified).
  4. A document that is not `final` is not the original version (Defined by the guide's `revised`, `draft` and `proposed`).
- **Necessity**: **Yes.** The request address varies for the same version, so the label cannot be read from it. The status is the one signal that does not depend on the request. The suffix is needed only when the status is unreadable.
- **Sufficiency**: **Qualified yes.** It holds only if premise 3 holds. For a document with a readable status the test depends on the content alone. For one without, a suffix outside the four words makes the version non-original, and it falls to a date or to `latest`.
- **Evidence**: In the sample every converted document has a readable status, so the suffix test never decides. Seven documents have the suffix `created` (three `ukci`, four `ukmo`), and all are `final`.
- **Rating**: Conditional (premise 3).
- **Status**: **Closed.** Keep as is. The rating is Conditional because premise 3 is Unverified: the list of four suffix words may be incomplete.

#### M-22 Original-version labels by category

- **Where**: `metadata:MetadataParser._version_label`, `metadata:_ORIGINAL_LABELS`, `metadata:_URI_ORIGINAL_LABELS`.
- **Purpose**: Give the original version of an item one canonical label that does not depend on the address that was fetched.
- **The rule**: The label of an original version is `enacted` for the CLML category `primary`, `made` for `secondary` and `adopted` for `euretained`. If the category is absent or unreadable, the `DocumentURI` suffix gives it (`enacted`, `made`, `adopted`, and `created` as `made`). If neither is readable, a drift line names `DocumentCategory` and the version is labelled as in M-23. The label is a canonical word for the item and is not the site's key. Ministerial orders and church instruments, whose key is `created`, are `made`. NI Orders in Council (`nisi`) are secondary in CLML and are `made`.
- **Basis**: B for the words, which follow the category on the site. C for reading the category from the document and not from the registry, and for a canonical label that differs from `created`.
- **Premises**:
  1. The site's word for an original version follows the CLML category (Observed: `enacted` for Acts, `made` for instruments, `adopted` for EU items).
  2. The category is readable on an original version (Unverified, handled by the suffix and the drift line).
  3. The site uses `created` for ministerial orders and church instruments (Observed: seven sample documents), so the label for them is a choice.
- **Necessity**: **Yes.** The original version needs one label, and the status says that it is original (M-21). Taking the word from the category removes the dependence on the request address.
- **Sufficiency**: **Qualified yes.** It holds only if premise 2 holds. For a readable category, the label is one of three words and is the same whatever address was fetched. For an unreadable category with a recognised suffix, the suffix decides. Otherwise the version is labelled as a revised one, with a drift line, and the label is not guessed. A label can be the same for a Welsh and an English version (M-19).
- **Evidence**: Synthetic `final` documents give `made` (secondary), `enacted` (primary) and `adopted` (`euretained`). A `final` document with category `bogus` gives `latest`, or `made` when the suffix is `made` or `created`. The `ukci` and `ukmo` sample documents are `made`.
- **Rating**: Conditional (premise 2).
- **Status**: **Closed.** Keep as is. The rating is Conditional because premise 2 is Unverified: the category may be unreadable on an original version.

#### M-23 Other versions: the start date, else `latest`

- **Where**: `metadata:MetadataParser._version_label`.
- **Purpose**: Label a version that is not original by the date it starts, as the site's version list does.
- **The rule**: The label is the ISO form of `valid_from` (M-24). If there is none, it is `latest`. The date in `DocumentURI` is never used. A draft, which has one version, is labelled by its `dct:valid` date or `latest`, not by `made`.
- **Basis**: B for the date, C for `latest`.
- **Premises**:
  1. A version's key is its start date (Observed: the `hasVersion` titles are dates and equal `dct:valid`).
  2. The date in `DocumentURI` is the requested date and may fall inside a longer version (Observed).
  3. Every revised document has a start date (Observed: the only documents labelled `latest` are the three drafts).
- **Necessity**: **Yes.** Using the start date gives a stable label per version. Ignoring the requested date follows from premise 2.
- **Sufficiency**: **Qualified yes.** It holds only if premise 3 holds. The label is only as good as M-24. `latest` is not unique across versions, so a document with no dates cannot be told from another such document of the same item.
- **Evidence**: The resource document of `ukpga/2020/17` requested for 2022-07-30 has a `DocumentURI` ending `2022-07-30` and the label `2022-07-21`. Requested for 2030-01-01 it has the label `2026-11-26`. A synthetic revised document with no dates gives `latest`.
- **Rating**: Conditional (premise 3).
- **Status**: **Closed.** Keep as is. The meaning of `latest` is stated in the `VersionInfo` field comment and in `docs/working_notes/clml.md`. The rating is Conditional because premise 3 is Observed and not defined: a revised document with no start date would be labelled `latest`.

#### M-24 Interval start: `dct:valid` before the root start date

- **Where**: `metadata:MetadataParser.parse_version`.
- **Purpose**: Record when this version starts applying (`valid_from`).
- **The rule**: `valid_from` is `dct:valid`, else the root `RestrictStartDate`.
- **Basis**: B.
- **Premises**:
  1. `dct:valid` is the start of the version (Observed: it equals the last `hasVersion` title).
  2. The root start date is the start of the version only for recent legislation (Defined: the guide says that for older legislation revised in the Statute Law Database the root dates are not updated when a provision is amended).
  3. Where `dct:valid` is absent, the root start date is the start of the version (Unverified).
- **Necessity**: **Yes.** `dct:valid` alone would do wherever it exists. The root date is needed where it does not.
- **Sufficiency**: **Qualified yes.** It holds only if premise 3 holds. Where both exist they agree for 76 sample documents and differ for two (the contents and resources documents of `nisi/2007/288`). There the root start is 2007-03-01 and `dct:valid` is 2011-08-17. The `replaces` link of the same document names 2010-01-12, which is later than the root start, so the root start cannot be this version's start. `dct:valid` is chosen. Where only the root start exists (three `ukci` documents), it is used on trust.
- **Evidence**: The two `nisi/2007/288` documents give `valid_from=2011-08-17` and that label. The three `ukci` documents give their root start, and are labelled `made` as original versions.
- **Rating**: Conditional (premise 3).
- **Status**: **Closed.** Keep as is. The rating is Conditional because premise 3 is Unverified: the root start date may differ from the version start.

#### M-25 Interval end: the root end date, else a later `isReplacedBy` date

- **Where**: `metadata:MetadataParser.parse_version`, `metadata:_date_after`.
- **Purpose**: Record when this version stops applying (`valid_to`).
- **The rule**: `valid_to` is the root `RestrictEndDate`. If there is none, it is the date that the `isReplacedBy` title reads as, provided that it is strictly later than `valid_from`. If `valid_from` is absent or the title is not a date, it is `None`. `None` does not imply the latest version. The root end date is used as it stands and is not compared with `valid_from`.
- **Basis**: B.
- **Premises**:
  1. A replaced version has a root end date for recent legislation (Defined). For older legislation the root dates are not updated (Defined, as in M-24).
  2. The title of `isReplacedBy` is the start of the next version, which is this version's end (Observed: for `ukpga/2020/17` at 2022-07-21 both are 2022-08-01).
  3. A stale `isReplacedBy` link on the latest version names a date before its start (Observed: four sample documents).
  4. A link dated after the start is correct (Unverified).
  5. The root end date of an older version is correct (Unverified: five sample documents have one, all of recent legislation, so the guide's caveat about older legislation is not tested).
- **Necessity**: **Yes.** Reading the end date is necessary. The fallback to the link is needed where an older version has no root end date.
- **Sufficiency**: **Qualified yes.** It holds only if premises 4 and 5 hold. Premise 3 shows that a link cannot be trusted alone, and the later-than-start test excludes the stale cases seen. A stale link dated after the start would give a false end (premise 4). Three sample documents take their end from the link.
- **Evidence**: The Statute of Westminster version starting 1991-02-01 has `valid_to=1996-01-01` from the link. The current Data Protection Act document has `isReplacedBy 2025-08-19`, before its start 2026-09-30, so `valid_to` is `None`. The same holds for `ukpga/1996/56`, `ukpga/2002/30` and `ukpga/2010/15`. A synthetic `isReplacedBy` of `next` gives `None`.
- **Rating**: Conditional (premises 4 and 5).
- **Status**: **Open.** A root end date that is not after the start is used as it stands, with no report.

#### M-26 The neighbour links

- **Where**: `metadata:_link_label`, `metadata:MetadataParser.parse_version`.
- **Purpose**: Keep the label of the previous and next version.
- **The rule**: Take the first `atom:link` whose `rel` is `http://purl.org/dc/terms/replaces` (or `isReplacedBy`). Its label is the `title` attribute, else the last segment of its `href`, else `None`. A label that reads as a date is dropped when it is on the wrong side of `valid_from`: `replaces` must be before it and `isReplacedBy` after it, as a stale link on the latest version is the other way round. A label that is not a date is kept.
- **Basis**: A for the relations, D for the label extraction.
- **Premises**:
  1. A document has at most one such link in its own language (Unverified).
  2. The title is the neighbour's label, a date or a word (Observed: all 76 `replaces` and 12 `isReplacedBy` values in the sample are dates. The title can also be a keyword such as `prospective`).
  3. When the title is missing, the last segment of the address is the label (Unverified).
- **Necessity**: **Qualified yes.** The title is what the site provides and is needed. The fallback to the address is only a convenience.
- **Sufficiency**: **Qualified yes.** It holds only if premises 1 and 3 hold. Welsh addresses end in `/welsh`, so a link with no title reads as the label `welsh`. Two links, one per language, give the first whatever its language. A keyword title is stored in the same field as a date label with no marker.
- **Evidence**: A synthetic link with no title and an address ending `/2017-04-01/welsh` gives `welsh`. A synthetic pair of `replaces` links gives the first.
- **Rating**: Conditional (premises 1 and 3).
- **Status**: **Open.** Links are not matched on `hreflang`, and a `/welsh` suffix is not stripped before the last segment is taken.

#### M-27 Reading the dates

- **Where**: `metadata:MetadataParser.parse_dates`, `metadata:MetadataParser._read_moment`, `prelims:printed_dates`.
- **Purpose**: Fidelity of the dates in the class element.
- **The rule**: `Made` and `Sifted` become a date with an optional time. Each `Laid` becomes a date, an optional time and an optional `LaidBefore`. Each `ComingIntoForce/DateTime` becomes a date with an optional time. `EnactmentDate`, `Resolution` and `RoyalPresence` become plain dates. For `Made`, `Sifted`, `EnactmentDate`, `Resolution` and `RoyalPresence` only the first element is read. An element whose date is unreadable is dropped. An unreadable time is dropped alone. A missing or unknown `Class` on `Laid` gives `None`. A time is read with `datetime.time.fromisoformat`. Where the metadata gives no `Laid`, the laying is read from the `LaidDate` elements of the `SecondaryPrelims` whose label starts `Laid before` and whose `DateText` holds a whole date (day, month, year, with the time that can come before it: `at 2.30 p.m. on 26th March 2020`); each is a laying, before the body that the label names (Parliament, the Scottish Parliament, the Northern Ireland Assembly, the National Assembly for Wales, Senedd Cymru; `the Assembly` alone names none). A `LaidDate` that is for another step (`Approved by the General Synod`, `Coming into force`) is not a laying. Where the metadata gives no `ComingIntoForce` date, every whole date of the `ComingIntoForce` element of the prelims is read, in the order printed. The printed statement (label, text, date and clauses, joined with spaces) is kept in `coming_into_force_text` unless it is `Coming into force` and one date, so `Coming into force in accordance with article 1(2)` and `Article 5 13th June 1989 Remainder 14th April 1989` are kept as printed. The metadata is not overridden, whether or not it agrees with the prelims.
- **Basis**: A for which elements carry a time (the schema gives `Time` to `Made`, `Sifted`, `Laid` and `DateTime` only). C for "first only" and "drop".
- **Premises**:
  1. Each singleton occurs once (Defined for primary metadata. For secondary metadata the schema's repeated choice allows several, so Unverified).
  2. `Class` on `Laid` is required (Defined), so a missing one is a data fault.
  3. A time that XML Schema allows can be read (Contradicted: `24:00:00` is valid XML Schema and Python rejects it).
- **Necessity**: **Qualified yes.** Dropping an unreadable element instead of failing follows from the drift policy and is needed. The first-only rule is a choice.
- **Sufficiency**: **Qualified yes.** It holds only if premise 1 holds, and premise 3 fails for one valid form. A second `Made` is ignored silently. A missing `Class` on `Laid` is silent while an unknown one is reported. A `24:00:00` time is valid XML Schema and is rejected here, with the date kept and the time lost and reported. A time with a zone is read as an aware time, so aware and naive times can mix. A time of `13:35`, without seconds, is accepted although XML Schema requires seconds.
- **Evidence**: Synthetic two `Made` elements give the first with no drift. `24:00:00` gives `time=None` and one drift line. A date with a `Z` suffix reads as its date. In 995 stored instruments (`uksi`, `ssi`, `wsi`, `nisr`, `nisi`, ...; 40 per type and year band), where the metadata and the prelims both give dates, the prelims give the same days for 680 of 681 comings into force and 384 of 386 layings (the others are items whose metadata has fewer dates than the prelims print, or took a `Coming into force` line for a laying). The metadata gave a laying to 393 and a coming into force to 684; the prelims added a laying or a date to 8 items, and a statement that is not one date to 165. `uksi/2020/350` reads laid 2020-03-26 14:30 and in force 2020-03-26 13:00 from the prelims. The metadata of `uksi/1989/661` has `1998-04-14` for what the prelims print as `14th April 1989`, and is kept as it is, with the printed text beside it.
- **Rating**: Conditional (premises 1 and 3). Premise 3 is Contradicted for one valid form, and the loss is reported.
- **Status**: **Open.** A repeated singleton and a missing `Class` on `Laid` are not reported.

#### M-28 Alternative numbers

- **Where**: `metadata:MetadataParser.parse_alt_numbers`.
- **Purpose**: Keep the regnal and series numbers.
- **The rule**: An `AlternativeNumber` becomes an entry only if it has both a `Category` and a `Value`. Others are skipped without a report. Both are kept as written. The same reader serves `Supersedes`.
- **Basis**: C.
- **Premises**:
  1. Both attributes are required (Defined).
  2. The categories are the documented set `C`, `L`, `S`, `NI`, `W` or `Cy`, and `Regnal` (Defined as documentation only. The type is a free string).
- **Necessity**: **Qualified yes.** Skipping an incomplete entry is needed, because the model requires both fields. Skipping it silently is not needed. Required attributes mean the case arises only for broken data.
- **Sufficiency**: **Qualified no.** It is right for complete entries and silently loses incomplete ones. An entry with a missing attribute disappears with no drift line. Values are not stripped or normalised, and a regnal value such as `22_and_23_Geo_5` is not in a parseable form.
- **Evidence**: Synthetic entries with a missing `Value` or `Category` give `[]` and no drift.
- **Rating**: Weak.
- **Status**: **Open.** A skipped alternative number is not reported to drift.

#### M-29 Supersession links

- **Where**: `metadata:MetadataParser.parse_related`.
- **Purpose**: Link drafts to the instrument made from them, and the reverse.
- **The rule**: `Supersedes` and `SupersededBy` are read only as direct children of `Metadata`, `Supersedes` first, and both before the corrections. `Year`, `Number` and `ISBN` are kept as strings and the `URI` as written. An attribute other than `URI`, and a child outside the known list, is reported.
- **Basis**: A for what is read, C for the order and for the string types.
- **Premises**:
  1. The elements sit in `Metadata` (Defined by the schema).
  2. `URI` is required (Defined).
  3. Numbers may have leading zeros, and drafts have an ISBN instead of a number (Defined by the guide's examples).
  4. The `URI` of a `Supersedes` is in the canonical host form, so that it can serve as a join key (Unverified).
- **Necessity**: **Qualified yes.** Strings are necessary to keep leading zeros. The order is a choice, and differs from document order.
- **Sufficiency**: **Qualified yes.** It holds only if premise 4 holds. The link is sound where `URI` is the join key. The `URI` is not normalised, so an `https` or host-less spelling would not match a canonical id.
- **Evidence**: The sample has four `Supersedes` and six `SupersededBy` elements. A synthetic `Supersedes URI="https://legislation.gov.uk/id/ukdsi/2012/1"` is kept with that spelling.
- **Rating**: Conditional (premise 4).
- **Status**: **Open.** The `URI` is kept as written and is not passed through `normalise_uri`.

#### M-30 Corrections

- **Where**: `metadata:MetadataParser.parse_related`, `metadata:MetadataParser._correction_uri`.
- **Purpose**: Link an instrument to one it corrects or that corrects it, by a key that joins to the identity of the other item.
- **The rule**: `Correction` is searched in `Metadata` and in the class element. A `Type` other than `corrects` or `correctedBy` is reported and the whole link is skipped. `Class`, `Year`, `Number` and `ISBN` are read from attributes, with `Class`, `Year` and `Number` taken from the child elements when the attribute is absent. The `uri` is built as the `/id/` URI from the registry's code for `Class`, the `Year` and the `Number`, written without leading zeros (an all-zero number is `0`), or the `ISBN` as written when there is no number. If it cannot be built, the `uri` is a child `dc:identifier` when one exists. A `Class` that the registry does not know is reported and the link kept with that fallback. `year`, `number` and `isbn` stay as written.
- **Basis**: A for the attributes, C for the rest. Building the URI gives a join key of the same form as the `Supersedes` URI.
- **Premises**:
  1. Delivered data carries the attributes and not the children (Defined: the schema comment says the children are for publication editing).
  2. `Type` is required and one of two values (Defined).
  3. `Class` takes the `DocumentMainType` values (Defined).
  4. `Number` may be zero-padded (Defined by the guide's example, `Number="0995"`).
  5. Delivered corrections behave as the guide's example shows (Unverified: no sample document has a `Correction`).
- **Necessity**: **Yes.** A built URI is necessary for a join, because the child `dc:identifier` that would supply one is not present in delivered data.
- **Sufficiency**: **Qualified yes.** It holds only if premise 5 holds. For the guide's forms the URI is the item's identity. An unregistered class gives `uri=None` and a drift line. An unknown `Type` discards the class, year and number as well. The built URI is not checked against the identity grammar, so a malformed year gives a URI that names nothing.
- **Evidence**: Synthetic input in the guide's form gives `.../id/uksi/1998/995` with `number='0995'`. A synthetic `Class="Nonsense"` gives `uri=None` and one drift line.
- **Rating**: Conditional (premise 5).
- **Status**: **Open.** A real `Correction` has not been checked, because no sample document has one.

#### M-31 Which containers become which kind, and the treatment of `Notes`

- **Where**: `metadata:_ASSOCIATED_KINDS`, `metadata:MetadataParser.parse_associated`, `metadata:MetadataParser._parse_note`.
- **Purpose**: List the PDFs and other documents that go with an item, with the kind of each.
- **The rule**: Each known list name maps to one kind. Inside `Notes`, `Alternatives` become `EXPLANATORY_NOTE` documents of the item and `CorrectionSlips` become `CORRECTION_SLIP` documents attached to the explanatory note. Each `Note` becomes one `EXPLANATORY_NOTE` document whose `uri` is its `DocumentURI`, or its `IdURI` when there is none. `AssociatedDocument.has_xml` tells the two apart afterwards, from the absence of the `/id/` segment that only an `IdURI` has (N-02). A `Note` with neither is reported and skipped. Attributes of a `Note` other than those two, children of a `Note`, and children of `Notes` other than `Note`, `Alternatives` and `CorrectionSlips` are reported.
- **Basis**: A for the table, B for the treatment of `Note`, C for taking the `IdURI` when there is no `DocumentURI`.
- **Premises**:
  1. `Notes/Alternatives` are renditions of the explanatory material and `Notes/CorrectionSlips` apply to it (Defined by the guide).
  2. `Notes` has no other children (Defined: the schema allows only `Note`, `Alternatives`, `CorrectionSlips`).
  3. A `Note`'s `DocumentURI`, where present, addresses the notes resource, and its `IdURI` is the stable id of the same resource (Observed: of 69 `Note` elements in the sample, 38 have both and 31 only an `IdURI`).
- **Necessity**: **Yes.** The table is necessary. Listing the `Note` is necessary because it is the only link to the notes resource.
- **Sufficiency**: **Qualified yes.** It holds only if premise 3 holds. Every `Note` with a URI is listed once. Where only the `IdURI` exists, the URI is the stable id and not a document address, which the choice accepts because it resolves to the same resource.
- **Evidence**: Synthetic `Note` elements with an `IdURI`, with both, and with neither give the URI, the `DocumentURI`, and a drift line with the note skipped. A synthetic `Note Foo="1"` and `<Mystery/>` in `Notes` are reported.
- **Rating**: Conditional (premise 3).
- **Status**: **Closed.** Keep as is. The rating is Conditional because premise 3 is Observed and not defined: it describes the notes documents seen.

#### M-32 The heuristic for an unfamiliar list of documents

- **Where**: `metadata:MetadataParser.parse_associated`, `metadata:_is_document_list`.
- **Purpose**: Keep a new kind of associated document without a code change.
- **The rule**: A `ukm:` child of `Metadata` that is not known is read as a list of `OTHER` documents if it has children and every child has a `URI`. The vocabulary check reports the name.
- **Basis**: D.
- **Premises**:
  1. Only lists of associated documents have children that all carry `URI` (Unverified).
  2. The schema's two document types both require `Date` and `URI` (Defined).
- **Necessity**: **Qualified yes.** It is needed only if a new kind of document is to be kept without a code change. Reporting the name alone would lose the documents.
- **Sufficiency**: **Qualified no.** It is looser than the definition. A container of links to legislation is accepted as documents. The test is on `URI` alone, while the schema requires `Date` as well. A list whose entries have no `URI` is lost except for the name in drift.
- **Evidence**: A synthetic `RelatedItems/Item URI=".../id/uksi/2001/1"` becomes an `OTHER` associated document and the name is reported.
- **Rating**: Weak.
- **Status**: **Open.** `_is_document_list` tests `URI` alone and does not require `Date`.

#### M-33 The language filter on associated documents

- **Where**: `metadata:MetadataParser.parse_associated` (the inner `collect`), `metadata:MetadataParser._parse_document`.
- **Purpose**: Scope decision. Keep English documents and drop Welsh ones.
- **The rule**: A document whose `Language` is exactly `Welsh` is skipped before anything else is read. `Mixed` is kept and sets `bilingual`. An absent `Language` is read as English. Any other value is reported and the document is kept as not bilingual.
- **Basis**: D. The set of values is inferred from the data.
- **Premises**:
  1. The values are absent, `Welsh` or `Mixed` (Observed: in the sample's associated-document lists 37 elements are `Welsh`, 42 are `Mixed` and none has another value. The schema type is a free string, so Unverified in general).
  2. A Welsh document is marked by this attribute and by nothing else (Unverified: Welsh PDFs have `_we.pdf` names and may carry a `TitleWelsh`).
- **Necessity**: **Qualified yes.** A test is necessary for the scope decision. Exact matching is a choice.
- **Sufficiency**: **Qualified yes.** It holds only if premises 1 and 2 hold. A value of `welsh`, `cy` or `Cymraeg` is kept as an English document with a drift line. `English` and `en` are kept with a drift line that is not needed. A Welsh document without the attribute is kept silently. `Mixed` documents hold both languages, which is a scope choice to keep them.
- **Evidence**: A synthetic `Language="welsh"` and `Language="cy"` are kept with drift. `Language="English"` is kept with drift.
- **Rating**: Conditional (premises 1 and 2).
- **Status**: **Open.** The comparison is an exact match on `Welsh`, and `english` and `en` are reported.

#### M-34 Which attributes of an associated document are read

- **Where**: `metadata:_DOCUMENT_READ`, `metadata:MetadataParser._parse_document`.
- **Purpose**: Keep the useful fields of every kind of document.
- **The rule**: Read `URI`, `Title`, `Date`, `Revised`, `Size`, `Language`, `Print`, `Stage`, `Department`, `Year` and `Number` for every kind. `TitleWelsh` is accepted and left out. An `OtherDocument` also has a `Type`, which the schema does not define, and which is read as `type`. A missing `URI` is reported and the document skipped. `Size` is read with `int` and kept as bytes.
- **Basis**: C.
- **Premises**:
  1. `URI` is required (Defined).
  2. `Stage`, `Department`, `Year` and `Number` occur only on impact assessments (Defined, as the schema gives them to `IAalterType` only), so reading them everywhere is harmless.
  3. `Size` is in bytes (the schema says "in kb", which is Defined but wrong. Observed: `Size="60578"` for a PDF of 59,991 bytes, in `uksi/2022/633`).
  4. `Size` is an integer (Defined: `xsd:integer`, so a negative value is schema-valid).
  5. `Type` of an `OtherDocument` is a short label, and no other kind of document has one (Observed: `signlang`, a video in British Sign Language, is the only value, in three documents, among them `asc/2026/8`).
- **Necessity**: **Qualified yes.** Skipping a document with no `URI` is necessary, since there is nothing to link to. The rest is a choice.
- **Sufficiency**: **Qualified yes.** It holds only if premise 3 holds, and two edge values pass through. `int` accepts `1_000`, which XML Schema does not, and accepts `-5`, which the schema allows but a size cannot be. A missing `Date`, which the schema requires, is silent.
- **Evidence**: The explanatory memorandum PDF of `uksi/2022/633` in the data is 59,991 bytes and its `Size` is 60578. Synthetic sizes `-5` and `1_000` are read as given.
- **Rating**: Conditional (premise 3).
- **Status**: **Open.** A negative size is read as given and is not reported.

#### M-35 An effect without an `EffectId` is skipped

- **Where**: `metadata:MetadataParser.parse_unapplied_effects`.
- **Purpose**: Give every kept effect the id that identifies it, so that it can be matched with the same effect elsewhere.
- **The rule**: An effect with no `EffectId`, no `AffectedURI` or no `AffectingURI` is skipped and one drift line is written for each name that is missing. The `URI` attribute is not used as an id.
- **Basis**: C.
- **Premises**:
  1. `EffectId` is optional in the schema (Defined).
  2. The `URI` attribute is not an identifier of the effect (Defined: the schema says it stores "the previous Effect ID along with legislation base URI").
  3. `AffectedURI` and `AffectingURI` are required (Defined).
  4. Every effect carries an `EffectId` (Observed: all 3,622 sample effects).
- **Necessity**: **Yes.** An effect is matched across sources by its id, and the model requires one. A last segment of `URI` would be a different identifier from the one the effect has elsewhere.
- **Sufficiency**: **Qualified yes.** It holds only if premise 4 holds. Every effect with all three attributes is kept. A schema-valid effect with no `EffectId` is dropped with a drift line, so data the schema allows is lost visibly.
- **Evidence**: A synthetic effect with no `EffectId` and a `URI` ending `ukpga-1992-12-s7jvx1z5-12` is skipped with one drift line. A synthetic effect with no `AffectedURI` is skipped with one.
- **Rating**: Conditional (premise 4).
- **Status**: **Open.** Whether to keep effects with no `EffectId`, under an empty id, is decided only if such effects occur in data.

#### M-36 Defaults and empty values for effects and in-force items

- **Where**: `metadata:MetadataParser.parse_unapplied_effects`, `metadata:MetadataParser._parse_in_force`.
- **Purpose**: Model invariants (required strings and booleans) and compact values.
- **The rule**: `Type` defaults to `""`. `RequiresApplied`, and `Prospective` and `Applied` of an in-force item, are read by `flag` (T-30), so absent is false. `RequiresWelshApplied` and `WelshApplied` are optional (M-50). Empty `Notes`, `Comments`, `TypeNotes`, `AppendedCommentary`, `SuggestedCommentary`, `Qualification`, `OtherQualification` and `CommencingURI` become `None`. `AffectedProvisions` and `AffectingProvisions` become `""` when absent. `Date` and `Prospective` are not checked against each other.
- **Basis**: C, with a reading of absence for the flags.
- **Premises**:
  1. `RequiresApplied` is present on every effect (Observed. The schema leaves it optional with no default).
  2. An absent `Applied` means "not applied" (Unverified. The guide says the list holds unapplied effects, so it is plausible).
  3. An empty `Qualification` means no qualification (Observed: all 3,071 empty ones are on prospective entries. The schema comment says the empty string is kept for historical reasons).
- **Necessity**: **Qualified yes.** Defaults for required fields are necessary. The reading of absence is a choice.
- **Sufficiency**: **Qualified yes.** It holds only if premises 1 and 2 hold. Absence and false are not told apart for `RequiresApplied` and `Applied`, while the Welsh flags keep the difference. A document that left an attribute out would be read as "need not be applied" or "not applied". An unreadable boolean is reported and read as false.
- **Evidence**: A synthetic effect with no flags reads `required_applied=False`, `requires_welsh_applied=None` and `type=''`. `RequiresApplied="1"` reads as true and `"yes"` reads as false with a drift line.
- **Rating**: Conditional (premises 1 and 2).
- **Status**: **Open.** `Effect.required_applied` and `InForce.applied` are plain booleans, not optional ones like the Welsh flags.

#### M-37 Recognising "Same as affected"

- **Where**: `metadata:MetadataParser._read_effects_extent`.
- **Purpose**: Read the one non-extent value of an effects extent as a flag and not as a set of regions.
- **The rule**: For both `AffectedEffectsExtent` and `AffectingEffectsExtent`, if the value, lower-cased and with every non-letter removed, equals `sameasaffected`, the extent is `None` and the matching flag (`affected_effects_same_as_affected` or `affecting_effects_same_as_affected`) is true, with no drift. Any other value is read as an extent (D-01). The test runs before the extent reader, so the letter-joined form never reaches the table of known source errors (D-42) on these two attributes.
- **Basis**: A for the phrase and the two attributes, B for recognising the letter-joined form.
- **Premises**:
  1. Both attributes take the type that allows the phrase "Same as affected" besides an extent (Defined: `AffectingExtentType`).
  2. In real data the phrase occurs with its letters joined by `+`, as `S+A+M+E+A+S+A+F+F+E+C+T+E+D` (Observed: 2,412 affecting and 32 affected values among the 3,622 sample effects).
  3. No extent spells the phrase (Defined: the extent letters are `E`, `W`, `S`, `N` and `I`, and the phrase has letters outside them).
- **Necessity**: **Qualified yes.** It holds only if premise 2 holds. A test is necessary, because without it the letters would be read as regions or reported letter by letter. If the joined form did not occur, a test for the schema's phrase alone would do. Matching on letters covers both with one rule.
- **Sufficiency**: **Yes.** By premise 3 no extent is taken for the phrase. Every spelling of the phrase in letters is recognised, whatever the spacing, case or punctuation. A value that holds the phrase with other text is not recognised and is reported as an unreadable extent, which is a safe result.
- **Evidence**: A synthetic `Same as affected.` on the affected side and the joined form on the affecting side both give a flag, no extent and no drift. In the sample no effect has a drift line for these attributes.
- **Rating**: Conditional (premise 2).
- **Status**: **Closed.** Keep as is. The rating is Conditional because premise 2 is Observed and not defined: it describes the spellings seen.

#### M-38 Choosing the English text of a repeated element

- **Where**: `metadata:english_text`.
- **Purpose**: Scope decision. Keep the English text where an element is repeated for each language.
- **The rule**: Of the children with the given name, the first whose `xml:lang` is not exactly `cy` and which has text is used. It serves `dc:title`, `dc:description` and the `AffectedTitle` and `AffectingTitle` of each effect. `parse_dublin_core` uses the same test to leave out Welsh elements (M-46).
- **Basis**: D.
- **Premises**:
  1. English titles are untagged or tagged with something other than `cy` (Observed: English untagged, Welsh `cy`).
  2. Welsh text is tagged `cy` (Observed. The schema makes `xml:lang` optional).
  3. Only the first English element of a repeated one matters (Unverified).
- **Necessity**: **Qualified yes.** A language test is necessary for the scope. Matching `cy` exactly is a choice.
- **Sufficiency**: **Qualified yes.** It holds only if premises 1 to 3 hold. An untagged Welsh text that comes first would be chosen. A tag of `cy-GB` would pass as English. If there is only a Welsh text, the result is `None`.
- **Evidence**: The sample has untagged English titles in every effect and `cy` titles on some. A synthetic `AffectingTitle xml:lang="cy-GB"` is returned as the English title.
- **Rating**: Conditional (premises 1 to 3).
- **Status**: **Open.** The comparison is an exact match on `cy` and does not use the language subtag.

#### M-39 Provision references of an effect

*Also covers D-48.*

- **Where**: `effects:ProvisionRef`, `effects:RefKind`, `metadata:MetadataParser._read_provisions`, `metadata:MetadataParser._read_range`, `metadata:MetadataParser._read_section`, `metadata:MetadataParser._read_citation`.
- **Purpose**: Let an effect be joined to the provisions it affects, is made by, commences or saves, with what the source says about each reference.
- **The rule**: Seven places hold lists of `ProvisionRef`: `affected_provision_refs`, `affecting_provision_refs`, `commenced`, `commencement_authority`, `savings`, and the `commencing_provisions` and `commencing_savings` of each in-force item. Each child of the named element is read.
  - A `Section` outside a range is a `SECTION`.
  - The two `Section` children of a `SectionRange` are a `RANGE_START` and a `RANGE_END`, in order. The range's missing and found flags are folded into them (M-47).
  - A `Citation` is a `CITATION` with its `uri`, `title` and text. Its `Class`, `Year` and `Number` are parts of the `URI` and are not kept.

  A section keeps `URI`, `FoundRef`, `Missing`, `Extent`, `ExtentStatus`, `StartDate` and `StartDateStatus`. `Ref` is not kept, because it is the hyphenated tail of the `URI`. A range's own `Start`, `End`, `URI` and `UpTo` are not kept, because they repeat its sections'. A range with a count of sections other than two is reported and read as plain sections. A `Section` or `Citation` with no `URI` is reported and left out. Any other child or attribute is reported. The mixed text in the container is not read.
- **Basis**: C. A flat list of URIs would lose the missing flag, the range structure and the section attributes that the data uses, so a record is kept for each reference.
- **Premises**:
  1. A `Section` can name a provision that does not exist on the site (Defined by the schema: `Missing`, `FoundRef`).
  2. A range is fully described by its two end sections (Defined: `Section` occurs exactly twice). The provisions between the ends are not listed, and the two kinds say so.
  3. Only `Section`, `SectionRange` and `Citation` occur (Defined, others are reported).
  4. The sections' `URI` is the corrected form when it differs from the range's (Observed: two ranges in the sample).
  5. The mixed text in a container carries nothing that the references and the `affected_provisions` string lack (Contradicted: the sentence after the citation in the one `Commenced` of `aip/Geo2/13/8` is held nowhere).
- **Necessity**: **Yes.** A record per reference is necessary to keep the missing flag and the range kind, which a plain URI cannot hold.
- **Sufficiency**: **Qualified no.** Every schema-valid reference is kept with its attributes, apart from `Ref` and the range repeats, and the text around the references is not. The text of a `Section` (such as "para. 6"), the text between references, and the editorial tail in a `Commenced` are lost without a report. The fold of the range flags (M-47) also loses where a flag came from.
- **Evidence**: The sample yields 15,939 section references, 121 ranges and one citation reference. A range from `ukpga/2020/17` gives a `RANGE_START` and a `RANGE_END` that is `missing`. A synthetic `Citation URI="u4" Title="T"` with text `2015 c. 9` is kept. The one `Commenced` element (`aip/Geo2/13/8`) reads "commencement order for", then a citation, then "This amendment not applied to legislation.gov.uk. The text of the Gaming Act (Ireland) 1739 (c. 8) was not reproduced in Statutes in Force and is not held on legislation.gov.uk". The sentence after the citation is held nowhere. Forty-two `AffectedProvisions` and fifty `AffectingProvisions` begin with text such as "specified provision(s)", which is also left out.
- **Rating**: Weak. Premise 5 is contradicted and the text is lost without a report, which is the loss that this entry rates Weak.
- **Status**: **Open.** Deferred by the maintainer until worked examples from legislation.gov.uk are reviewed: whether the free text inside the containers, in particular the whole `Commenced` text, is kept, reported or left out. The omission is stated in the `_read_provisions` docstring and in docs/working_notes/clml.md. `Ref` stays unread, as it repeats the `URI`. The fold is kept (M-47).

#### M-40 Which effect attributes and children are read, skipped and reported

- **Where**: `metadata:_EFFECT_READ`, `metadata:_EFFECT_SKIPPED`, `metadata:_EFFECT_CHILDREN`, `metadata:_IN_FORCE_READ`, `metadata:_IN_FORCE_SKIPPED`.
- **Purpose**: Carry the effect data, and leave out what is derived or is a spreadsheet artefact.
- **The rule**: The read sets are carried. `URI`, `Row`, `Index` and the `...Class`, `...Year` and `...Number` attributes are skipped. `affectingLegislation`, which is not in the schema, is read as the free text of the affecting item. `SuggestedCommentary` and the `Commenced` child are read. `Affected`, `Affecting`, `AffectingRoyalAssent`, `AffectingCommencementSections`, `AffectedExtentSections` and `AffectingExtentSections` are read as M-51 says. `New` and `NewRandomSeq` are read into `Effect.new` (a boolean) and `Effect.new_random_seq` (an integer), and an unreadable value is reported. Every other attribute and child is reported. `Effect.applied` is always false for a document's unapplied effects.
- **Basis**: C. `affectingLegislation` is kept because it is data about the affecting item.
- **Premises**:
  1. The class, year and number of each item are parts of its URI (Observed: they agree in the sample).
  2. `Row` and `Index` locate a spreadsheet row and `URI` is an obsolete id (Defined: the schema says so).
  3. `affectingLegislation` is free text and not a URI (Observed: values such as `1992 c. 012` and `1997 SI0135`).
  4. Every attribute that the schema defines for an unapplied effect is read or skipped on purpose (Defined: the list is that of `schemaLegislationMetadata.xsd`, checked against the two sets).
  5. `Effect.applied` has no source in the document (Defined: the schema's effect type has no `Applied`). The field is kept because `Effect` is also the shape of the changes-feed effects.
- **Necessity**: **Qualified yes.** Skipping derived values loses nothing. Reading `affectingLegislation`, `SuggestedCommentary` and `Commenced` is necessary because they are data. The rest is a choice.
- **Sufficiency**: **Qualified yes.** It holds only if premise 1 holds, so that the skipped class, year and number lose nothing. Everything the schema defines is read or skipped, and no effect attribute is reported.
- **Evidence**: No document in the data has an effect attribute or child that is reported. `New` and `NewRandomSeq` occur in no document of the data. A hand-built effect with `New="true" NewRandomSeq="7"` reads as `new` true and `new_random_seq` 7, with no drift line. `New="maybe"` and `NewRandomSeq="q"` are each reported as unreadable, and a synthetic `Foo="1"` attribute and a `<Zed/>` child are each reported.
- **Rating**: Conditional (premises 1 and 3).
- **Status**: **Closed.** Keep. The rating is Conditional because premises 1 and 3 are Observed in the sample.

#### M-41 Timestamps

- **Where**: `metadata:MetadataParser._read_timestamp`, `parser:Parser._parse_metadata_block` (`dc:modified`), `metadata:MetadataParser.parse_eu`.
- **Purpose**: Read `xsd:dateTime` attributes (`Created`, `Modified`, `AppliedModified`, `WelshAppliedModified`, `EURLexModified`) and the `dc:modified` date.
- **The rule**: Parse with `datetime.fromisoformat` and report a value that fails. The result is aware or naive according to the input and is not normalised. `dc:modified` is read as a date, with any time cut off.
- **Basis**: D. The Python parser stands in for the XML Schema one.
- **Premises**:
  1. Every timestamp has a zone suffix (Contradicted: XML Schema does not require one, and some real values have none).
  2. The accepted forms are those of XML Schema (Contradicted: Python also takes a date-only string, a space separator and other forms, depending on its version).
- **Necessity**: **Yes.** Some parser is necessary.
- **Sufficiency**: **Qualified no.** It gives a result for every value, and the results cannot all be compared. A value without a zone gives a naive datetime that cannot be compared with the aware ones. A date-only value reads as midnight. The mix occurs in real data.
- **Evidence**: Among the sample effects `Created` is aware in 363 and naive in 2, and `Modified` is aware in 3,305 and naive in 2. A synthetic `Created="2019-07-11T00:00:00"` beside `Modified="2019-07-11T00:00:00Z"` gives one naive and one aware value.
- **Rating**: Weak.
- **Status**: **Open.** A value with no zone is read as a naive datetime, with no assumed zone.

#### M-42 EU identifiers, treaties, creators, subjects and alternative names

- **Where**: `metadata:MetadataParser.parse_eu`, `metadata:MetadataParser._read_eu_identifiers`, `metadata:MetadataParser._eu_nodes`.
- **Purpose**: Carry the EUR-Lex identifiers and the descriptive lists that the site shows, without losing the codes and schemes that make them identifiers.
- **The rule**: Each identifier (`CELEX`, `ELI`, `Cellar`, `OfficialJournal`) is the first of its kind. A repeated one and an unknown child of `EURLexIdentifiers` are reported. `treaties` holds `Treaty(title, code)`, `created_by` holds `Creator(label, uri)`, `subjects` holds `Subject(label, uri, scheme)`, and `alternative_names` holds `AlternativeName(slug, name)` from `Value` and `Name`. Unknown attributes of these elements are reported. `eurlex_modified` is read with M-41 and `alternative_title` from `dct:alternative`.
- **Basis**: C. Records keep the code, URI, label and scheme, so that the same label under two schemes is not duplicated without a way to tell them apart.
- **Premises**:
  1. The element and attribute names are those of the guide (Defined: `Title` and `Code` on `Treaty`, `Label` and `URI` on `CreatedBy`, `URI`, `Label` and `Scheme` on `Subject`).
  2. A treaty `Code` is an entry in the authority table, and not always a URI (Observed: all three sample treaties have codes such as `TFEU_2008`. The schema says URI).
  3. Each identifier occurs once (Unverified, and reported).
- **Necessity**: **Yes.** Keeping the scheme and URI is necessary, because the identifiers and authority codes are what an EU subject is.
- **Sufficiency**: **Qualified yes.** It holds only if premise 3 holds. Every attribute the guide names is kept. A repeated identifier loses its later values with a drift line.
- **Evidence**: The 19 EU sample documents hold 38 subjects (19 `EuroVoc`, 14 `DirectoryCode`, 5 `SubjectMatter`), 3 treaties and 12 creators. A synthetic `CELEX` twice keeps the first and reports the second. A synthetic subject `H` under two schemes gives two records.
- **Rating**: Conditional (premise 3).
- **Status**: **Closed.** Keep as is. The rating is Conditional because premise 3 is Unverified: an identifier that occurs twice is reported, but nothing shows that it does not.

#### M-43 The raw EUR-Lex notice is kept as an XML string

- **Where**: `metadata:MetadataParser.parse_eu`.
- **Purpose**: Keep the notice in full without modelling a foreign vocabulary.
- **The rule**: `EURLexMetadata` is serialised with `etree.tostring` and no tail into `raw_notice_xml`.
- **Basis**: C.
- **Premises**:
  1. The notice is in its own unprefixed vocabulary (Defined by the guide).
  2. The serialisation preserves that the children have no namespace (Defined by lxml).
- **Necessity**: **Yes.** It is necessary if the notice is to be kept at all, as a string is the least work.
- **Sufficiency**: **Yes.** The string carries the namespace declarations in scope, including the default namespace, and writes `xmlns=""` on the children, so it parses back to the same elements. The string is untrusted markup and must be parsed with entities off.
- **Evidence**: All 13 notices in the sample parse back with children that have no namespace, for example `WORK` and `EXPRESSION` in `eur/2013/575`.
- **Rating**: Sound.
- **Status**: **Closed.** Keep as is.

#### M-44 Treaties are identified by a name

*Also covers D-40.*

- **Where**: `identity:LegislationId` (`parse`, `year`, `number`, `path`, `id_uri`), `registry:DocumentType.slug_id`, `parser:Parser._read_year`, `metadata:MetadataParser.parse_eu`.
- **Purpose**: Give the EU treaties an identity, since the site names them and gives no year or number (`/id/eut/teu`).
- **The rule**: For a type that the registry marks `slug_id` (only `eut`), a second segment that is a name (a letter, then letters, digits and hyphens) is the identity. The identity has `year=""`, `number=<name>`, the path `eut/teu` (`path` and `id_uri` omit the year), `is_regnal` false and no calendar year. A `slug_id` type also accepts the form `type/year/number`. A segment after the name, such as `/article/288`, is ignored. A second segment that is not a name falls through to the year and number forms. The metadata `year` is `None`. The metadata `number` falls back to the name, because the treaty's `Number` is empty. A blank `Year` is not reported for an identity with no year. The EU metadata's `Name/@Value` must equal the number, or it is reported.
- **Basis**: C. A treaty has no year or number, and a name is what the site uses. A registry flag makes the exception explicit.
- **Premises**:
  1. EU treaties are identified by a name only (Observed: the five sample treaties `teu`, `teec`, `euratom`, `eea-agreement` and `withdrawal-agreement`, and the site answers 404 for `/eut/{year}/{number}`).
  2. No other type is identified by a name (Observed: all other items in the sample have a year).
  3. The treaty's `Name/@Value` is the name in its id (Observed: no drift in the five documents).
  4. A name has the shape above (Observed: the five names only).
- **Necessity**: **Yes.** Without an identity the five treaties, which have text, could not be converted.
- **Sufficiency**: **Qualified yes.** It holds only if premises 2 and 4 hold. Each treaty converts with a stable path. A type with a year and number is unaffected. An `eut` item that did have a year and number would still parse as a calendar item, so `eut/2012/1` parses as a year and number. Whether that is wanted is not defined. A treaty whose name starts with a digit fails the name pattern and is rejected unless it has two further segments. The field `number` holds a name and not a number for these items. A new name-identified type needs a registry flag.
- **Evidence**: `eut/teu`, `eut/teec` and the other three convert with `year=None` and `number` set to the name. `eut/teec/article/288` parses as `eut/teec`. A synthetic `Name Value="other"` under `eut/teu` gives one drift line.
- **Rating**: Conditional (premises 2 and 4).
- **Status**: **Closed.** Keep as is. EU treaties have slug ids, as decided. The rule is documented in `LegislationId` and in docs/working_notes/clml.md (Document structure). The rating is Conditional because premises 2 and 4 are Observed and not defined: they describe the five treaties seen.

#### M-46 Dublin Core elements that no field reads are kept by local name

*Also covers D-49.*

- **Where**: `metadata:MetadataParser.parse_dublin_core`, `metadata:_DUBLIN_CORE_READ`, `legislation:LegislationMetadata.dublin_core`.
- **Purpose**: Fidelity. Keep what the document says in the Dublin Core elements without a field for each, so that provenance such as `dc:source`, which points to the British History Online file for old Acts, is not lost.
- **The rule**: Every `dc:` or `dct:` child of `Metadata` is collected, except `dc:title`, `dc:description`, `dc:subject`, `dc:language`, `dc:identifier`, `dc:modified`, `dct:valid` and `dct:alternative`, which have their own fields. The result maps each local name to the stripped texts in document order. A blank element and one tagged `xml:lang="cy"` are left out.
- **Basis**: C. One field holds every such element, so that a new element needs no change to the model.
- **Premises**:
  1. The schema allows repeats of every Dublin Core element (Defined), so a list per name is needed.
  2. A blank element carries nothing, and a Welsh-tagged element is out of scope (Unverified for both. Undecided whether they should be kept elsewhere).
  3. No two unread elements in the `dc:` and `dct:` vocabularies share a local name (Unverified: the keys are local names, so they would merge. None do in the data).
  4. A Dublin Core element holds only text, and interior whitespace needs no normalisation (Unverified).
- **Necessity**: **Qualified yes.** It holds only if fidelity for the unread elements is wanted. No field needs them, and one dictionary field costs little.
- **Sufficiency**: **Qualified yes.** It holds only if premises 2, 3 and 4 hold. Every unread element with text survives, apart from its attributes. The `scheme` and `xml:lang` attributes are not kept. The excluded elements are covered by their own fields, with the exception that a `dct:alternative` on a non-EU document is lost, because it is read only into the EU metadata and only the first is read (M-13). All ten documents in the data that carry it are EU documents.
- **Evidence**: 201 of the 202 converted sample documents have a non-empty `dublin_core`. The keys are `publisher` (201), `type` and `format` (88 each), `contributor` (62), `source` (29) and `date` (27). A synthetic block with two `dc:publisher`, a blank `dc:creator`, a Welsh `dc:rights` and a `dct:created` gives the two publishers and the created date.
- **Rating**: Conditional (premises 2, 3 and 4).
- **Status**: **Part open.** Done: the elements are held in one dictionary field, as decided, and the field is documented in docs/working_notes/clml.md (Metadata). Keeping `dct:alternative` here when there is no EU metadata is not done (M-13). Undecided: whether blank or Welsh-tagged elements, and the `scheme` of an element, should be kept.

#### M-47 Range flags are folded into the end sections of a range

*Also covers D-48 (the fold of the range flags).*

- **Where**: `metadata:MetadataParser._read_range`, `metadata:MetadataParser._read_section`.
- **Purpose**: Record on each end of a range whether it is missing and which provision stands in for it.
- **The rule**: For the start and the end of a `SectionRange`, `missing` is true if the section has `Missing="true"`, or the range has `Missing`, or the range has `MissingStart` (for the start) or `MissingEnd` (for the end). `found_ref` is the section's `FoundRef`, else the range's `FoundStart` (for the start) or `FoundEnd` (for the end).
- **Basis**: C. The range's flags describe an end, so each end carries its own.
- **Premises**:
  1. The range's `FoundStart` and `FoundEnd` agree with the sections' `FoundRef` where both exist (Observed: no disagreement among the 121 ranges of the sample, and the range value is never the only source).
  2. The range's missing flags describe the end that they name (Defined by their names).
- **Necessity**: **Yes.** It is necessary because the sections do not always carry the flag. In the sample 61 ranges carry a missing flag and in 55 of them no end section has `Missing="true"`, so without the fold those ends would read as present.
- **Sufficiency**: **Qualified yes.** It holds only if premise 1 holds. Each end of a range carries the information that the range gives for it. A range-level `Missing` marks both ends, which is how the schema describes it. The fold loses whether the flag came from the section or from the range.
- **Evidence**: A synthetic range with `MissingEnd="true"` and `FoundEnd="f"` over two plain sections gives a `RANGE_END` with `missing=True` and `found_ref='f'`, and a `RANGE_START` with neither.
- **Rating**: Conditional (premise 1).
- **Status**: **Open.** Whether the range flags should be held in a separate field, so that their origin is kept, is undecided.

#### M-50 An unreadable optional boolean is read as false

- **Where**: `metadata:MetadataParser._read_optional_flag`.
- **Purpose**: Read a boolean attribute so that "not stated" is told from "false".
- **The rule**: A missing attribute is `None`. A present attribute is read by `flag` (T-30), so `true`, `1`, `false` and `0` are read, and any other value is reported and read as false. It serves `UKAmended`, `RequiresWelshApplied`, `WelshApplied` and `Print`.
- **Basis**: C.
- **Premises**:
  1. Each attribute holds a valid `xsd:boolean` (Defined for `UKAmended`. Observed for the others: no unreadable value in the sample).
  2. A stated false is told from "not stated" (Defined for `UKAmended`: "a value of false needs to be explicit and not inferred").
- **Necessity**: **Yes.** Keeping `None` for an absent value is necessary for premise 2.
- **Sufficiency**: **Qualified yes.** It holds only if premise 1 holds. For valid input the rule is exact. For an invalid value it produces a stated false that the source did not state, with a drift line. For `UKAmended` that contradicts the rule that a false is never inferred.
- **Evidence**: A synthetic `UKAmended Value="maybe"` gives `uk_amended=False` and one drift line. A synthetic `RequiresWelshApplied="zz"` gives `False` and one drift line.
- **Rating**: Conditional (premise 1).
- **Status**: **Open.** An unreadable optional boolean is read as false, and `_read_optional_flag` does not return `None` for it.

#### M-51 The messages and section attributes of an unapplied effect are kept as separate fields

- **Where**: `metadata:_EFFECT_READ`, `metadata:MetadataParser.parse_unapplied_effects`, `effects:Effect`.
- **Purpose**: Fidelity. The attributes belong to the effect, and none of them can be derived from the others.
- **The rule**: `Affected` and `Affecting` are read as the strings `affected_error` and `affecting_error`. They hold the message that the site gives when it cannot name an item. `AffectingRoyalAssent` is read as a date into `affecting_royal_assent`, and an unreadable date is reported. `AffectingCommencementSections`, `AffectedExtentSections` and `AffectingExtentSections` are kept as strings, the `/id/` URI as written, in `affecting_commencement_sections`, `affected_extent_sections` and `affecting_extent_sections`. They are not normalised, and not merged with `commencement_authority` or with the extent fields. A blank value is None.
- **Basis**: B for the names: the schema defines `Affected` only in its error namespace and documents write it, and `Affecting`, without a prefix. C for keeping the three section attributes apart.
- **Premises**:
  1. `Affected` and `Affecting` hold one of three messages that the site generates, and never name an item. Observed.
  2. Each of the three section attributes holds one `/id/` URI, and `AffectingRoyalAssent` holds a date. Observed.
  3. `AffectingCommencementSections` is not a copy of the `CommencementAuthority` child. Observed.
- **Necessity**: **Qualified yes.** Only for a lossless copy of the effect. A consumer of effects needs the affected and affecting items, and the messages say why one is missing.
- **Sufficiency**: **Qualified yes.** Only if premises 1 to 3 hold. Under them nothing is lost. A value that is not a URI is kept as written, a message other than the three is kept, and an unreadable date is reported and None. Because the section attributes are not folded into other fields, a reader who wants the commencement authority must look at both `commencement_authority` and `affecting_commencement_sections`.
- **Evidence**: `Affected` is on 481 effects in 139 documents (`aip/Will3/7/17`), in two texts: "Affected legislation isn't present in database" (473) and "More than one possible item of affected legislation" (8). `Affecting` is on 235 effects in 96 documents (`eudn/1958/3`), in one text. `AffectingRoyalAssent` and `AffectingCommencementSections` are on 142 effects in 43 documents (`ssi/2002/201`), `AffectedExtentSections` on 35 in four (`ssi/2005/216`) and `AffectingExtentSections` on three in three (`uksi/1967/1803`). Of the 142 effects with `AffectingCommencementSections`, 55 name a URI that is also in their `CommencementAuthority`, 22 name another and 65 have no `CommencementAuthority`. A hand-built effect with all six attributes fills the six fields.
- **Rating**: Conditional (premises 1 to 3).
- **Status**: **Closed.** Keep. The rating is Conditional because the three premises are Observed: the site may write another message or a non-URI value in unseen documents, which is then kept as written.

### Provision tree

The rules in `ProvisionParser` and its tables that are not copied from the CLML definition. Where a rule applies to numbers, headings, extents or dates of a provision it is here. Rules for the content blocks inside a provision are under Text content. The reading of an extent value (all or nothing, the table of known source errors) is under Extents (D-01). This area records how a provision uses the result.

#### P-01 The kind table collapses CLML elements into 18 kinds

*Also covers D-18.*

- **Where**: `provisions:STRUCTURAL_KINDS`, used by `provisions:parse_provision`, `provisions:_read_fields` and `blocks:BlockParser._parse_child`.
- **Purpose**: A model invariant. Consumers (rendering, indexing, API) should be able to ask "is this a part, a schedule, a provision" without knowing the three CLML vocabularies (UK generic, EU, prelims variants).
- **The rule**: Each of 38 element names maps to one `ProvisionKind`. The table assigns 18 of the 20 members. `HEADING` is made by the container rule (P-08) and `OTHER` by the fallback (P-02). Several names share a kind. `Group`, `Part` and `EUPart` map to PART. `EUTitle`, `EUSection`, `EUSubsection` and `Division` map to DIVISION. `Attachment` and `AttachmentGroup` map to ATTACHMENT. `P1` to `P7` map to PROVISION and `P1group` to `P3group` map to GROUP. `P` maps to PARAGRAPH (P-32). `Abstract` maps to ABSTRACT, the summary of the schedules in an Appropriation Act. The three prelims, the three preambles and `Body` with `EUBody` are merged in pairs or triples. The original name is kept in `Provision.tag`, and the digit of `P1` to `P7` in `level`.
- **Basis**: C. The names come from the schema and the grouping is ours. The guide names `Pblock` and `PsubBlock` as cross-headings (Headings section), which supports the CROSSHEADING and SUBHEADING labels.
- **Premises**:
  1. Dispatch is on the local name only, so a name means the same thing wherever it appears and in whatever namespace (Unverified, because `local()` discards the namespace).
  2. `tag` is kept for every provision, so merging loses no distinction (Defined by `Provision.tag`, and true by construction).
  3. Consumers that need the depth of a node use `tag`, and `level` for `P1` to `P7`, not `kind` (Unverified).
- **Necessity**: **No.** `tag` alone carries all the information. The kind is a convenience layer. A query across vocabularies needs some grouping, but the particular grouping is a choice.
- **Sufficiency**: **Qualified yes.** Only if premise 3 holds. Every name in the table gets exactly one kind, so the mapping is total and deterministic on listed names. The grouping is lossy in one respect. The guide (Headings) says `Group` ranks above `Part`, which ranks above `Chapter`. Mapping `Group` to PART makes `kind` non-monotonic with level, because a `Group` that holds `Part`s gives PART inside PART. In the EU vocabulary the guide says the nesting order is arbitrary, so DIVISION for `EUTitle`, `EUSection` and `EUSubsection` is harmless. It also hides that `Division` (a recital or an unnamed heading) and `EUTitle` (a named level) are different things. A consumer that relies on `kind` alone for depth is silently wrong.
- **Evidence**: All six `Group` elements in the sample hold `Part` children, so PART inside PART occurs. The sample has `PsubBlock`, `Appendix`, `Attachment` and `AttachmentGroup`, and has no `P6` or `P7`.
- **Rating**: Conditional (on premise 3).
- **Status**: **Part open.** The `ProvisionKind` docstring says that several elements share a kind and that `tag` keeps the element name. It does not say that depth lives in `tag` and `level`, and a separate kind for `Group` is not decided.

#### P-02 An unlisted element in a provision position is parsed as a provision of kind OTHER

- **Where**: `provisions:parse_provision`, called from `provisions:parse_class_container`, `provisions:_parse_group` and `provisions:parse_concurrent`.
- **Purpose**: Schema drift must be logged and never fail, and nothing should be lost.
- **The rule**: A child of the class container, of `Schedules` or `Attachments`, or a child of a `Version` marked `Concurrent`, whose name is not in `STRUCTURAL_KINDS`, is reported to drift as an unknown element. It is then converted exactly like a structural element with kind OTHER. Its attributes, `Number`, `Title` and content are read by the same rules. Elsewhere in the text an unlisted element is a fallback block, not a provision.
- **Basis**: C.
- **Premises**:
  1. A node in these positions must be a provision, because the callers collect provisions (Defined by the signatures).
  2. An unknown element has the same internal grammar as a structural element, which is a heading followed by content (Unverified).
  3. Loose text and tails between these children carry nothing (Unverified, because the converter drops them).
- **Necessity**: **Qualified yes.** Only the provision itself is needed in these positions. Reading its `Number` and `Title` is a choice. A content-only provision would be simpler and would claim nothing about the grammar.
- **Sufficiency**: **Qualified yes.** Only if premise 2 holds. Conversion cannot raise, because `_read_fields` and the block parser tolerate any element. If the element is structural-like the result is right. If it is purely textual the result is a provision with one paragraph, which is harmless. If it has a `Title` or `Number` child that is not a heading, that child is mistaken for the heading. It is held in `title` or `number`, so nothing is lost, but the field means something else. The same element is a fallback block inside a body and an OTHER provision at the top level, so its treatment depends on position.
- **Evidence**: A hand-built `<Foo id="x"><Title>T</Title><Text>hello</Text></Foo>` under `Primary` gives an OTHER provision with title `T` and one paragraph, and one drift line. No provision of kind OTHER occurs in the sample.
- **Rating**: Conditional (premise 2).
- **Status**: **Closed.** The `parse_provision` docstring says that an unlisted element is parsed in the same way as a structural one, with kind `OTHER`, and the comment on `STRUCTURAL_KINDS` and `docs/working_notes/clml.md` describe the position rule. The rating is Conditional because premise 2 is Unverified: an unknown element may not have the grammar of a structural one.

#### P-03 `Include` is a provision of kind `include`

- **Where**: `provisions:STRUCTURAL_KINDS`, `provisions:_ELEMENT_ATTRIBUTES`, with `provision:ProvisionKind.INCLUDE` and `Provision.fragment_ref`.
- **Purpose**: Fidelity. `Include` marks the place where another fragment is included in the text, and the position and the `FragmentRef` are what the document says.
- **The rule**: `Include` ("includes another fragment at this location", allowed in `Body`, `Part`, `Schedules`, `ScheduleBody` and the other positions where the schema allows a provision) is a provision of kind `INCLUDE` with the tag `Include`. Its `FragmentRef` is kept as `fragment_ref`. It has no content, because the fragment it names is not in the document. The attributes that every provision may carry are read as for any provision (P-12). In a block position, where no provision is expected, it is a fallback block and is reported.
- **Basis**: C.
- **Premises**:
  1. `Include` is an empty element whose only attribute is `FragmentRef` (Defined by the schema: `schemaVersion.xsd`).
  2. No published document has an `Include` (Observed).
- **Necessity**: **Qualified yes.** Only if premise 2 fails. With no occurrence the entry carries nothing today. Without it an `Include` would be an OTHER provision with a drift report, and the reference would be kept only as an attribute.
- **Sufficiency**: **Yes.** The element is empty, so the position and `FragmentRef` are everything it holds. The fragment is not resolved, because a published document does not carry it.
- **Evidence**: A hand-built `Include FragmentRef="frag-1"` in a `Body`, in a `Part` and in a `Schedules` gives a provision of kind `include` with `fragment_ref` set and no drift line. The element occurs in no document of the data.
- **Rating**: Conditional (premise 2).
- **Status**: **Closed.** Keep. The rating is Conditional because premise 2 is Observed: the handler has been exercised on hand-built input only.

#### P-04 The number is the first `Pnumber` or `Number` child

- **Where**: `provisions:_NUMBER_ELEMENTS`, `provisions:_first`, `provisions:_read_fields`.
- **Purpose**: Fidelity and a model invariant. The heading number of a provision is held once, in `number`, and is not repeated in the content.
- **The rule**: For every structural element except the prelims, the first direct child named `Pnumber` or `Number` is read as the number and left out of the content. A second such child stays in the content, as a `Tagged` block. Attributes of the number element other than `PuncBefore` and `PuncAfter` (and `Align` on a `Number`, P-34) are reported to drift.
- **Basis**: C over Defined structure. The schema puts one `Pnumber` after optional `CommentaryRef`s in `P1` to `P7` and in `P2group`, and one `Number` in `Part`, `Chapter`, `Schedule`, `Pblock`, `Division`, the `EU*` levels and so on.
- **Premises**:
  1. Where a number child exists, the first one is the provision's own number (Defined by `schemaLegislationNumberedSections.xsd` and `schemaLegislationStructure.xsd`).
  2. At most one occurs (Defined by the same sequences).
- **Necessity**: **Yes.** A rule is needed to find the number. Taking either name regardless of the element is a simplification. Selecting by element (`Pnumber` for the P levels, `Number` otherwise) would give the same result under the schema.
- **Sufficiency**: **Yes.** Under premises 1 and 2 the rule picks the right child for every input the schema allows. A second number child is possible only in malformed data and is then kept in the content, so nothing is lost. A leading `CommentaryRef` does not interfere, because `_first` filters by name.
- **Evidence**: In the sample a direct `Number` or `Pnumber` occurs on `P1` to `P5`, `Part`, `Chapter`, `Schedule`, `Pblock`, `Group`, `Division`, `Appendix`, the EU levels and the prelims. No structural element has two.
- **Rating**: Sound.
- **Status**: **Closed.** Keep as is.

#### P-05 Prelims read no number or title

- **Where**: `provisions:parse_provision` and `provisions:_read_fields` (the `prelims` flag).
- **Purpose**: Fidelity. The order of the title-page items must survive, and it differs between documents.
- **The rule**: For `PrimaryPrelims`, `SecondaryPrelims` and `EUPrelims`, `number`, `title`, `number_runs`, the punctuation fields and the note-reference fields are left empty. Direct `CommentaryRef` children are not read as references. `Number`, `Title` and any `CommentaryRef` are converted as ordinary content blocks, in source order.
- **Basis**: C over a Defined difference. In the prelims, `Number` is the document citation (`BasicStringStructure`, `schemaLegislationPrelims.xsd`) and `Title` is the document title. They are not the heading label of the prelims node. The guide describes the order as varying by class (primary `Title`, `Number`, `LongTitle`. Secondary `Number`, `SubjectInformation`, `Title`).
- **Premises**:
  1. In the prelims `Number` and `Title` have a different meaning from heading number and title (Defined by the prelims schema).
  2. The document's own title and number are available from the metadata (Defined by `LegislationMetadata.title` and `number`).
- **Necessity**: **Yes.** The order must survive, so the items must stay in the content. Reading them into the heading fields as well would give them a meaning that they do not have there, and would duplicate them. Not reading them is the simpler rule.
- **Sufficiency**: **Yes.** For the three prelims names the rule always applies, because `prelims` is decided by the kind table. Note references on the prelims number and title are recorded by the block parser as for any block, so they are not lost. A direct `CommentaryRef` of a prelims is converted to a paragraph that holds one note reference, in its source position, which is what the order rule asks for.
- **Evidence**: In primary prelims `Title` comes before `Number` and in secondary prelims `Number` comes first, matching the guide. In both they are title-page items. A hand-built prelims with a leading `CommentaryRef` gives a paragraph, then two `Tagged` blocks, and empty `commentary_refs`.
- **Rating**: Sound.
- **Status**: **Closed.** Keep as is. The `Provision` docstring documents that prelims have empty `number` and `title`.

#### P-07 Class container: flattened into top-level provisions, its attributes kept in `attrs`

*Also covers D-32.*

- **Where**: `provisions:parse_class_container`, `provisions:CLASS_CONTAINERS`, `parser:Parser.parse`, `blocks:BlockParser._parse_child`.
- **Purpose**: A model invariant. The model has no node for `Primary`, `Secondary` or `EURetained`, so their children become the top-level provisions and their attributes go to the document.
- **The rule**: Each child is converted in order, and `Schedules` and `Attachments` are lifted (P-08). The children inherit the extent passed in, which is the root `RestrictExtent` by default (P-33). The container of the document may carry `id` and the attributes that every element may carry (D-52). `Parser.parse` keeps them in `LegislationMetadata.attrs` under the name of the element, such as `Primary.id` or `Secondary.lang`. A container met inside another element, such as an `EURetained` inside an `Attachment`, is flattened into that element's content in the same way. Its attributes, which the schema allows, are reported to drift and not kept.
- **Basis**: C for the flattening and A for the inheritance.
- **Premises**:
  1. The container carries no data of its own beside `id` and the common attributes (Defined by the schema).
  2. The root `RestrictExtent` is the extent of the container's children when they have none (Defined by the guide).
  3. No class container in the data has an attribute (Observed).
- **Necessity**: **Yes.** The flattening is needed because the model has no node for the container. Premise 2 is Defined, and the extent of the children cannot otherwise be derived. Keeping the attributes costs one dictionary on the document, which the root attributes need anyway (M-04).
- **Sufficiency**: **Qualified yes.** Only if premise 3 holds for a nested container. The tree and the inherited extent are right. The container of a document keeps every attribute the schema allows. A nested container loses its boundary, which is acceptable because an `Attachment` has one child by the schema, and its attributes are reported and lost.
- **Evidence**: A hand-built `<Primary xml:lang="en" id="prim" AltVersionRefs="v2">` gives `attrs` of `Primary.lang`, `Primary.id` and `Primary.AltVersionRefs` and no drift line. No container in the sample has an attribute.
- **Rating**: Conditional (premise 3).
- **Status**: **Closed.** Keep. The rating is Conditional because premise 3 is Observed.

#### P-08 `Schedules` and `Attachments` are not provisions, and their kept fields decide whether a HEADING is made

*Also covers D-32.*

- **Where**: `provisions:_GROUPS`, `provisions:_GROUP_KEPT`, `provisions:_parse_group`.
- **Purpose**: Fidelity. The title "SCHEDULES" and any extent, dates or status on the container must not be lost, and the model has no node for the container.
- **The rule**: The children of `Schedules` or `Attachments` become top-level provisions, each converted by `parse_provision`. The element's own fields are read like those of any structural element (number, heading, extent, dates, status, flags, direct `CommentaryRef`s). The extent of the element, when it names a region, is the extent that its lifted children inherit. A HEADING provision is placed before the children if any of `number`, `title`, `extent_explicit`, `territorial_application`, `start`, `end`, `status`, `alt_dates`, `valid_dates`, `confers_power`, `blanket_amendment`, `commentary_refs`, `footnote_refs`, `notes_uri` or `attrs` has a value. An empty `AltDates` or `ValidDates` is not a value. What a `TitleBlock` holds beside its `Title` is the content of that HEADING (P-20). Text between the children is dropped.
- **Basis**: C. The list is a hand-chosen subset of the fields.
- **Premises**:
  1. The only information on these containers is a heading and the fragment attributes (Unverified. The schema also gives `Schedules` `id`, `shortId`, `IdURI`, `DocumentURI`, `NotesURI`, `AltVersionRefs` and the common sub-attributes. `NotesURI` and the common attributes other than `AltVersionRefs` are kept and make a HEADING).
  2. A `Schedules` carries no `id` or `IdURI` that identifies it (Observed. One `Schedules` in the sample has `id="p00749"`, a generated id that names nothing, and no other has an id).
  3. A heading element other than `Title` or `TitleBlock` does not occur (Defined. `Schedules` has `Title`, `Abstract`, `Schedule`, `SignedSection` and `Appendix` only).
  4. Loose text and tails between the children carry nothing (Unverified, because the converter drops them).
- **Necessity**: **Yes.** Some rule for when to materialise the container is needed, because a container with nothing to say would be noise. Testing "any kept field has a value" is the natural test.
- **Sufficiency**: **Qualified no.** The list is complete for the fields the model reads, but `id` and `uri` are model fields that it omits. A `Schedules` with an `id` and nothing else produces no HEADING, no drift and no trace of the id. An `AltVersionRefs` on `Schedules` is accepted and not followed, so variants of the container are never read. Both losses are silent. Under premises 1 to 3 as observed, no document is harmed.
- **Evidence**: Hand-built `<Schedules id="p1">` with only a `Schedule` child gives that `Schedule` alone and an empty drift summary. With a `Title` added it gives a HEADING that holds `id="p1"` and `uri=None`. A `Schedules` with `xml:lang="en"` and `NotesURI` and no heading gives a HEADING that holds both. In the sample the 69 HEADING provisions come from 67 `Schedules` and two `Attachments` elements.
- **Rating**: Weak (looser than the definition on `id`, `IdURI` and `AltVersionRefs`).
- **Status**: **Open.** `id` and `uri` are not in `_GROUP_KEPT`, and an `AltVersionRefs` on a container is neither followed nor reported.

#### P-09 `Match` is accepted and not kept

*Also covers D-23.*

- **Where**: `provisions:_UNKEPT_ATTRIBUTES`. The rationale is in the docstring of `provision:Provision`.
- **Purpose**: Scope decision. `Match` describes a response, not the legislation.
- **The rule**: The attribute is read without comment and discarded. Nothing is reported if `Match="false"` appears with an empty `Status`. The root's `Match` is left out in the same way (M-04).
- **Basis**: C over a Defined statement. The guide (Other attributes) says `Match` is added automatically "when generating a page to send to the user". The schema says it states whether "the provision should be displayed or is in force".
- **Premises**:
  1. `Match` is a function of the view and of `Status` and the dates, and of nothing else (Defined by the guide's wording, though not demonstrated).
  2. Where `Match="false"`, `Status` is non-empty or `RestrictEndDate` is set (Observed).
  3. `Match` never carries a fact that `status` and the dates lack (Unverified. `docs/working_notes/clml.md` lists this as an open question).
- **Necessity**: **Qualified no.** The rule is needed only to avoid a drift report on every `Match`. Dropping the value is lossless only if premise 3 holds. If it fails, the information would be lost.
- **Sufficiency**: **Qualified yes.** Only if premise 3 holds. Premise 2 means the dropped value is recoverable from `status` and the dates for every observed case. `Match` is not a function of `Status` alone. Four elements have `Match="true"` with a `Status`, and 557 elements have `Match="false"` with a `RestrictEndDate` and no `Status`. That supports reading `Match` as a property of the response and of the date on which it was served. A `Match="false"` with neither `Status` nor an end date would show premise 3 failing, and the converter would not report it.
- **Evidence**: In the sample 1,050 elements are `Match="false"` with a `Status`, 557 are `Match="false"` with a `RestrictEndDate` and no `Status`, and none has neither.
- **Rating**: Conditional (premise 3).
- **Status**: **Open.** The rationale is documented in `Provision` and `docs/working_notes/clml.md`, but `Match="false"` with neither `Status` nor `RestrictEndDate` is not reported to drift.

#### P-10 `AltDates` and `ValidDates` are kept as the tokens written

*Also covers D-23.*

- **Where**: `provisions:_tokens`, `provisions:_read_fields`, `provision:Provision.alt_dates` and `valid_dates`.
- **Purpose**: Fidelity. `ValidDates` lists the dates at which a provision is in force, which is commencement information the project aims to carry.
- **The rule**: Each attribute is split on whitespace into a list of strings, as written. A token is a date or the word `prospective`. None means the attribute is absent and an empty list means it is present and empty. The tokens are not parsed into dates and are not validated. A non-empty value of either attribute makes a `Schedules` or `Attachments` element produce a HEADING (P-08).
- **Basis**: C over Defined statements. The schema defines both as a list of dates or `prospective`. The guide says they are used internally, and its own `Attachment` example shows them in data served from the API.
- **Premises**:
  1. The attributes can appear in served data (Defined by the guide's example).
  2. Each token has the form of the schema's date-or-prospective list (Defined by the schema).
- **Necessity**: **Yes.** Keeping them is necessary for fidelity, because `ValidDates` is not derivable from `start`, `end` and `status`. The string form is not necessary, because a typed form would carry the same information.
- **Sufficiency**: **Yes.** The rule copies the value, so no input can be misread. A malformed token is kept as written and is not reported. A consumer that needs dates must parse the tokens.
- **Evidence**: A hand-built `AltDates="2006-01-01 2010-01-01" ValidDates="2010-01-01 prospective"` gives both lists. Empty attributes give two empty lists and absent attributes give None. Neither attribute occurs in any sample document.
- **Rating**: Sound.
- **Status**: **Open.** The tokens are kept as written, but the typed form (dates plus a flag for `prospective`) is undecided until a consumer first reads these fields.

#### P-11 Other attributes accepted and not kept: `DocumentURI`, `NumberOfProvisions`, `NumberFormat`, `FragmentId`, `Version`, `shortId`, `Concurrent`, `AltVersionRefs`

*Also covers D-23.*

- **Where**: `provisions:_UNKEPT_ATTRIBUTES`. The rationale is in the docstring of `provision:Provision`.
- **Purpose**: Scope decision, each with its own reason.
- **The rule**: Each is read without comment and discarded. `AltVersionRefs` is first used to find the variants (P-28).
- **Basis**: C, one per attribute.
- **Premises**:
  1. `DocumentURI` is the page form of `IdURI` for the version served (Defined by the schema. Observed that it equals the `IdURI` without `/id/` plus a version label such as `/enacted`, a date or an extent. The date is the document's version date, so it duplicates the document-level `version`, and the extent label duplicates `RestrictExtent`).
  2. `NumberOfProvisions` is a count that can be derived from the tree (Defined by the guide: "added automatically when publishing").
  3. `NumberFormat` is a typesetting hint (Defined by the schema, with the values `default`, `emphasis` and `strong`). Only `default` occurs in the sample, and it is the same as absent (Observed).
  4. `FragmentId` and `Version` are identifiers of an earlier system (Defined by the schema and the guide).
  5. `shortId` adds nothing to `id` and `IdURI` (Unverified. The schema says only "a unique identifier").
  6. `Concurrent` is implied by `concurrent` being non-empty (Contradicted. One `Pblock` in the sample has `Concurrent="true"` and no `AltVersionRefs`, so it has no variants and the flag is lost).
- **Necessity**: **Qualified no.** Only `Concurrent` and `NumberFormat` carry anything that the model would lose. The rest are derivable or identify nothing. `NumberFormat="strong"` would change how a number is drawn, so dropping it loses presentation in a copy of legislation.gov.uk.
- **Sufficiency**: **Qualified no.** Premise 6 holds in one direction only. A main provision with `Concurrent="true"` whose version is missing, in a language other than English, or without `Concurrent` children has an empty `concurrent`. A variant has `Concurrent="true"` in the source and an empty `concurrent` on the node, so nothing on the node says it is a variant. Premise 1 holds for the observed forms. Premise 3 fails to preserve `strong` or `emphasis` if they ever occur.
- **Evidence**: In the sample `Concurrent="true"` is on 32 `P1group` elements and one `Pblock`. Sixteen `P1group` elements have `AltVersionRefs`.
- **Rating**: Weak (premise 6 is contradicted and the flag is lost).
- **Status**: **Open.** `Concurrent` is dropped, nothing reports a `Concurrent="true"` element with no variants, and the `Provision` docstring says the flag is implied by `concurrent`.

#### P-12 One allow-list of attributes is applied to every structural element

- **Where**: `provisions:_PROVISION_ATTRIBUTES`, `provisions:_ELEMENT_ATTRIBUTES`, `provisions:_TITLE_ATTRIBUTES`, `provisions:_TITLE_BLOCK_ATTRIBUTES`, `provisions:_NUMBER_ATTRIBUTES` and the `check_attributes` calls in `provisions:_read_fields` and `provisions:_find_heading`.
- **Purpose**: Scope decision. Unfamiliar attributes are reported without a table per element.
- **The rule**: Every structural element is checked against one union of attributes: those that are not kept (P-11), those that are read (`id`, `IdURI`, `RestrictExtent`, `TerritorialApplication`, `RestrictStartDate`, `RestrictEndDate`, `AltDates`, `ValidDates`, `Status`, `ConfersPower`, `BlanketAmendment`, `FootnoteRef`), `Match`, `NotesURI` and the attributes that every element may carry (`xml:lang`, `xml:space`, `xml:base`; `AltVersionRefs` is in P-11). `NotesURI` is kept, normalised, in `notes_uri`. `lang`, `space` and `base` are kept as written in `Provision.attrs`. `Layout` is added for a `P1group`, `Type` for a `Division` and `FragmentRef` for an `Include`, and read as P-34 and P-03 say. A `Title` is checked against `{id, Align}` and the common attributes, a `TitleBlock` against `{Align}` and the common attributes, and a number element against `{PuncBefore, PuncAfter, id}` and the common attributes, with `Align` added for a `Number` but not for a `Pnumber`. The common attributes of a number, a title and a title block go to `Provision.attrs` under the name of the part, such as `Title.lang` (D-52).
- **Basis**: C.
- **Premises**:
  1. The union covers every attribute the schema allows on every structural element (Defined by the schema, and checked: for each of the 44 names in the kind table, the groups and the class containers, the attributes of every definition in the schema are in the union).
  2. An attribute allowed on one element is harmless on another, so a union is as good as a per-element list (Unverified).
- **Necessity**: **Qualified yes.** Some allow-list is needed to report unfamiliar attributes, but one union instead of a table per element is a choice that costs exactness. A per-element table would be more exact.
- **Sufficiency**: **Qualified no.** Premise 2 means that an attribute on the wrong element is accepted. `FootnoteRef` on a `Part` passes, although the schema allows it on `P1` to `P3` only. No attribute that the schema allows is reported.
- **Evidence**: No document in the data has `NotesURI`, `xml:lang`, `xml:space` or `xml:base` on a structural element, and `xml:lang` is on six `ExplanatoryNotes` provisions, which keep it in `attrs`. A hand-built `P1` with `xml:lang`, `xml:space`, `xml:base` and `NotesURI` gives `attrs` of the first three, `notes_uri` and no drift line. `Layout` is read on a `P1group` only.
- **Rating**: Weak (too loose).
- **Status**: **Part open.** The union covers every attribute the schema allows. A per-element table, which would reject an attribute on the wrong element, is not made.

#### P-13 An extent attribute that cannot be read is kept as raw text with no regions

- **Where**: `provisions:_read_extent`, `provisions:_read_fields` (`own`, `extent`, `inherited`, `extent_explicit`), `xml:parse_extent`.
- **Purpose**: A model invariant. `extent` is either None (the source said nothing) or an `Extent` that preserves what the source said, and `extent_explicit` says whether the element carried the attribute.
- **The rule**: A missing or blank `RestrictExtent` gives None. Otherwise `xml:parse_extent` reads the value all or nothing (D-01). If it cannot be read, the provision holds `Extent(regions=∅, raw=<text>)`. `extent_explicit` is true whenever the attribute is present and not blank. A value that is unreadable is reported to drift as a whole, except for a text in the table of known source errors, which is not reported. The children of the provision do not inherit an extent with no regions. They inherit from the nearest ancestor that names a region. `TerritorialApplication` is read by the same helper (P-14).
- **Basis**: C. The guide states inheritance only for a fragment that does not specify `RestrictExtent`. It does not say what an unreadable value means.
- **Premises**:
  1. A consumer reads an extent with no regions as "unreadable, see `raw`" and not as "applies nowhere" (Unverified).
  2. The nearest ancestor that names a region is the best estimate for the descendants of an unreadable value (Unverified).
  3. A text in the table of known source errors does not occur on a provision (Unverified. It occurs on effect extents).
- **Necessity**: **Yes.** Some rule for an unreadable value is needed. Treating it as absent would make the provision inherit and say "inherited", which is false. Keeping the raw text is the least lossy rule.
- **Sufficiency**: **Qualified yes.** Only if premises 1 and 2 hold. No input loses the source text, and `extent_explicit` follows attribute presence for every input. Premise 1 fails for a consumer that tests only `regions`, who would read the provision as applying nowhere. Premise 2 fails if the author meant a narrower extent than the ancestor's. If premise 3 fails, a known source error on a provision is kept in the same way, as an empty extent with `raw`, and gives no drift line, because known source errors are silent by decision.
- **Evidence**: A hand-built `Pblock RestrictExtent="Foo"` inside a `Body RestrictExtent="E+W"` gives `([], 'Foo')` with `extent_explicit` true. Its `P1group` and `P1` children give `['E','W']` and false. The value `(E+W)` is read as E and W. No provision in the sample has an unreadable extent.
- **Rating**: Conditional (premises 1 and 2).
- **Status**: **Closed.** The `Provision.extent` comment and `docs/working_notes/clml.md` document that an unreadable value is kept with no regions and its text in `raw`. Reporting a known source error on a provision is not wanted, because known source errors are silent by decision (see D-01). The rating is Conditional because premises 1 and 2 are Unverified: they concern how a consumer reads an empty extent and the choice of the inherited one.

#### P-14 `TerritorialApplication` is not inherited from ancestors

- **Where**: `provisions:_read_fields`, `provisions:_read_extent`.
- **Purpose**: Fidelity. The attribute is copied as written.
- **The rule**: `territorial_application` is the element's own `TerritorialApplication`, else that of the `P1group`, `P2group` or `P3group` it is a child of (the group's restrictions are its provisions' own, see P-15), else None. Nothing is inherited from other ancestors, in contrast with `extent`. An unreadable value is kept as for `RestrictExtent` (P-13).
- **Basis**: C. The schema (`schemaLegislationCommonAttributes.xsd`) says the attribute is "available same as RestrictExtent" and that the expectation is that both are available down to sub-provision level. It gives no inheritance rule.
- **Premises**:
  1. There is no inheritance rule for `TerritorialApplication` (Unverified. The guide is silent, and silence is not a rule of no inheritance).
  2. A value on an ancestor does not apply to its descendants (Unverified).
- **Necessity**: **Yes.** Copying as written is the only choice that does not invent data. If inheritance applied, a consumer could compute it from the ancestors.
- **Sufficiency**: **Qualified yes.** Only if premise 1 holds. If the attribute is inherited like `RestrictExtent`, a descendant with no value has an implied value and the model reports None. Whether a value ever differs between an element and its descendants is not checked.
- **Evidence**: In the sample the values are `E` (289 elements) and `W` (9).
- **Rating**: Conditional (premise 1).
- **Status**: **Open.** The `Provision` field comment does not say that the value is not inherited, and `docs/working_notes/clml.md` calls the attribute "of the same form" as `RestrictExtent` without saying so either. The semantics are unconfirmed.

#### P-15 Provision dates and status are read as written, with the group's as the fallback

- **Where**: `provisions:_read_fields`.
- **Purpose**: Fidelity.
- **The rule**: `RestrictStartDate`, `RestrictEndDate`, `Status`, `AltDates`, `ValidDates`, `ConfersPower` and `BlanketAmendment` are the element's own values. An element with no value of its own that is a child of a `P1group`, `P2group` or `P3group` takes the group's value; otherwise the field is empty. Nothing is inherited from any other ancestor, in contrast with `extent`. An unreadable value is reported to drift and read as None.
- **Basis**: C over Defined statements. The guide (Fragment dates) says dates cascade to all ancestors for recently revised legislation. For older legislation "the fragment start and end dates only change for the amended fragment, and not for any ancestor fragments".
- **Premises**:
  1. The date on a fragment is the date of that fragment's own current version (Defined by the guide).
  2. A missing date on a child does not mean "same as parent" (Defined by the guide's two cases. In old data a child's date may be later than its parent's, and a child with no date has no stated date).
- **Necessity**: **Yes.** Inheritance would be wrong for the older data, where the child's version is not the parent's, and the guide makes the two cases indistinguishable from the attributes alone. As-written is the only rule that is right for both.
- **Sufficiency**: **Yes.** For any input the rule returns what the source says about the provision. The site writes the restrictions of a section that has a heading on its `P1group` and leaves the `P1` without them (`uksi/2020/350` regulation 6 is `Status="Repealed"` with `RestrictStartDate="2020-07-04"` on its `P1group` only, `ukpga/2010/15` section 13 has its start date there, and `ukpga/1974/37` section 15 is `ConfersPower="true"` on its `P1group` only), so a group's attributes are the attributes of what it wraps and are not those of an ancestor with fragments of its own. A consumer who wants the effective start of a provision under a `Part` or `Pblock` must still compute it.
- **Rating**: Sound.
- **Status**: **Closed.** Keep as is. The `Provision` field comment says what is read.

#### P-17 `Status` tokens that are not in the enum are dropped, the rest kept

- **Where**: `provisions:_read_status`.
- **Purpose**: A model invariant. `status` is a set of `Status` values.
- **The rule**: The value is split on whitespace. Each token that equals a `Status` exactly (case-sensitive) is kept. The others are reported to drift and dropped. The result is a set, so order and repeats are lost.
- **Basis**: C over Defined. The schema (`FragmentAttributes`, `Status`) defines a whitespace-separated list of `Prospective`, `Dead`, `Discarded` and `Repealed`.
- **Premises**:
  1. The values are exactly those four, with that spelling (Defined).
  2. The order and multiplicity of tokens carry no meaning (Defined by the list's description "May have multiple whitespaced values").
- **Necessity**: **Yes.** Any representation of the list needs a rule for unknown tokens. Keeping the known ones is the least lossy option short of keeping the raw string.
- **Sufficiency**: **Yes.** For valid input the rule is exact. For input that the premises exclude it reports and drops. A lower-case `repealed` gives an empty set and a drift report, which makes a repealed provision look in force, but the report says so.
- **Evidence**: A hand-built `Status="repealed Prospective Prospective"` gives `{Prospective}` and one report.
- **Rating**: Sound.
- **Status**: **Closed.** Keep as is.

#### P-19 A provision's URI is `IdURI`, else a URI derived from a structural `id`

*Also covers D-16 and D-17.*

- **Where**: `provisions:_read_uri`, `identity:provision_uri`, `identity:_STRUCTURAL_ID` and `provisions:_QUOTATIONS`.
- **Purpose**: Fidelity and addressability. Each provision should carry the stable `/id/` URI, so that `Provision.find` can address it.
- **The rule**: If `IdURI` is present it is used, with the scheme and host normalised. Otherwise a URI is derived from `id` only if the element has an `id` and has no `BlockAmendment` or `BlockExtract` among its ancestors. The derivation is `identity:provision_uri`. It applies only to an id that begins with one of `group`, `title`, `part`, `chapter`, `section`, `article`, `regulation`, `rule`, `schedule`, `annex`, `appendix`, `crossheading`, `paragraph` or `division`, followed by a hyphen or the end. The URI is the work's id URI plus the id with hyphens turned into slashes. The slug after `crossheading-` is kept whole, and an underscore ends the slug and starts the next path part. In every other case the URI is None.
- **Basis**: B and D. The derivation is inferred from observed ids, and the prefix test is a heuristic that stands in for knowledge of which ids are paths. The schema defines `IdURI` as "the URI to the id of this part of the document" and gives no rule from `id` to URI. The `id` pattern allows the structural prefixes, the bare words `schedule`, `annex`, `appendix`, `part` and `table`, and the generated forms `[a-z][0-9]{5}` and `t[0-9]{5}`.
- **Premises**:
  1. When `IdURI` is present it is right and takes priority (Defined).
  2. An id that begins with a structural token is its URI path with `/` replaced by `-`, except that a cross-heading slug keeps its hyphens and an underscore ends the slug (Observed wherever both an id and an `IdURI` exist).
  3. Where `IdURI` is absent and the id begins with a structural token, premise 2 still holds (Unverified. No element in the sample is in that case).
  4. An id that does not begin with a structural token names no provision of this document (Defined for the generated forms. Unverified for other shapes, such as the guide's `attachment-group-attachment-1`, which gives None).
  5. A provision inside a `BlockAmendment` or `BlockExtract` belongs to another enactment (Defined by what those elements quote).
- **Necessity**: **Qualified yes.** Only for an element that has a structural id and no `IdURI`, which the sample does not show. When `IdURI` is present the rule is not needed. When it is absent a derived URI is the only way to give the provision one, and where the derivation cannot be right, no URI is better than a false one.
- **Sufficiency**: **Qualified yes.** Only if premise 3 holds. The three inputs that make a blanket derivation wrong give None. A generated id such as `p00150` gives None. A provision inside a quotation gives None unless it has its own `IdURI`, which is then the quoted enactment's real URI. An id with an unlisted prefix gives None. What remains is a structural-looking id that is not a path (premise 3).
- **Evidence**: Over every element of the sample that has both an id and an `IdURI`, the derivation equals the normalised `IdURI` in 186,466 cases and differs in none. In 121 further cases the id is generated and the derivation gives None. No element outside a quotation has an id without an `IdURI` and a derivable id. The 126 that have an id and no `IdURI` are all generated ids, and 62 more sit inside quotations.
- **Rating**: Conditional (premise 3).
- **Status**: **Open.** The rule stays. Premise 3 is unchecked, because agreement where both sources exist says nothing about the case where only one does, and it can be checked only when a document with such an element appears.

#### P-20 The heading is the first `Title`, or the first `Title` of the first `TitleBlock`

- **Where**: `provisions:_find_heading`, `provisions:_read_fields`.
- **Purpose**: A model invariant. `title` holds the heading of the element, and the heading is not repeated in the content.
- **The rule**: The first direct `Title` child is the heading. Failing that, the first `Title` inside the first direct `TitleBlock` is the heading, whatever else the block holds. A `TitleBlock` with no `Title` is not a heading. The heading element, or the whole `TitleBlock`, is left out of the content. What a `TitleBlock` holds beside its heading (a `Subtitle` or further `Title`s) is converted as blocks and placed first in the provision's content. A second direct `Title`, a second `TitleBlock` and a `TitleBlock` beside a direct `Title` stay in the content as `Tagged` blocks. Attributes on the `TitleBlock` other than `Align` and the common attributes (kept in `Provision.attrs` as `TitleBlock.<name>`, D-52), and attributes of a `Title` other than `id`, `Align` and the common attributes (kept as `Title.<name>`), are reported to drift. The alignment is read as P-34 says.
- **Basis**: C over Defined structure. The schema allows `Title` one or more times in `Part`, `Chapter`, `Pblock` and the others, and `TitleBlock` with one or more `Title` and any `Subtitle` in `Schedule`, `Appendix` and `Abstract`.
- **Premises**:
  1. When an element has several titles, the first is its heading and the rest are secondary (Contradicted. In `ukpga/1998/42` a `Part` has the titles "The Convention" and "Rights and Freedoms", which together form one heading).
  2. Only the first `TitleBlock` need be considered (Unverified. The schema allows several in a `Schedule`).
- **Necessity**: **Yes.** A rule is needed because the schema allows several titles. Keeping the rest of a `TitleBlock` in the content, rather than dropping it, is needed so that a `Subtitle` is not lost.
- **Sufficiency**: **Qualified no.** For the common shapes (one `Title`, or `TitleBlock/Title`) the rule is exact, and no text is lost for any shape. But premise 1 is contradicted, and the split between `title` and the content is arbitrary when there are several titles. For the `Part` above `title` is "The Convention", and the rest of the heading is a `Tagged` block in the content. For an `EUPart` of an EU directive the second title is "(referred to in Article 411)", a note on the first, which the rule places correctly. A consumer that shows `title` alone shows a truncated heading in the first case.
- **Evidence**: The sample has a `Part` in `ukpga/1998/42`, an `EUPart` in `eudr/2006/112` and a `Pblock` in `eut/euratom` with two direct titles. A `TitleBlock` holds `Title` and `Subtitle` in `ukpga/1992/4`, and two titles in `eut/eea-agreement`. A hand-built `TitleBlock(Title, Subtitle)` gives the title and a `Tagged` `Subtitle` first in the content.
- **Rating**: Weak (the rule can misread a heading that is split over several titles).
- **Status**: **Open.** It is not decided whether `title` should join every `Title` of the element, or keep the first and expose the rest as a separate field.

#### P-21 A `Pn` in a `Pngroup` takes the group's `Title` when it has none

*Also covers D-25.*

- **Where**: `provisions:_group_title`, `provisions:_read_fields`.
- **Purpose**: A convenience for retrieval. Each section-level provision, which is the unit with its own URI, carries its heading, so a search hit on `P1` does not need its parent.
- **The rule**: For a `P1`, `P2` or `P3` whose direct parent is the matching `P1group`, `P2group` or `P3group`, and which has no heading of its own (P-20), `title` is the group's first `Title`. The group keeps the same title. The commentary references of that title are collected on the child as well (P-22).
- **Basis**: C. The guide ("`P1group` ... heading shared by one or more P1") says the group holds the title for its `P1` children. The model copies it.
- **Premises**:
  1. The group has one `Title` (Defined. `P1group` and `P3group` have one `Title`, and `P2group` has `Pnumber, Title` or `Title`).
  2. The `Pn` is a direct child of its group (Defined by the schema content models).
  3. The children of a group have no title of their own (Observed. None of 17,615 such children in the sample has one).
  4. Duplicating the heading on each child does not harm consumers (Unverified).
- **Necessity**: **No.** The parent is reachable in the tree, and a consumer can read the heading there. The copy changes the meaning of `title` from "the heading element inside this element" to "the heading that applies".
- **Sufficiency**: **Qualified yes.** Only if premise 4 holds. For the structures the schema allows, each `Pn` gets the group's title. Where a `Pn` has its own `Title`, its own wins. A `P` in the group gets no title, because it is not a numbered provision. In a group with several children each carries the same title and the same title commentary, so the title text is indexed several times and its annotations appear to belong to every child. The copy carries no mark that the title was inherited. Only the `Provision.title` comment says so.
- **Evidence**: A hand-built group with two `P1`s gives both the group's title and its commentary reference.
- **Rating**: Conditional (premise 4).
- **Status**: **Part open.** The `Provision.title` comment and the `parse_provision` docstring say that the title is taken from the group. Whether to keep the copy or replace it with an accessor that walks to the parent is undecided until the index needs it.

#### P-22 Which note references are collected into `commentary_refs` and `footnote_refs`

- **Where**: `provisions:_read_fields`, `provisions:_note_ids`, `provisions:_unique`.
- **Purpose**: A model invariant and a convenience. The note references on a provision's number and heading, and those that apply to the whole provision, are available without walking the runs. For the number, collection also keeps the references when `number_runs` is empty (P-26).
- **The rule**: Commentary references come from the direct `CommentaryRef` children (P-23), then from the number's runs, then from the heading's runs. Footnote references come from the `FootnoteRef` attribute, which is read from any element, and from the number's runs. Footnote references in the heading are not collected. A `NoteRef` and the `CommentaryRef` attribute of an `Amendment` both count, at any depth. Duplicates are removed, keeping the first. The references of the attribute are also recorded for the dangling-reference check.
- **Basis**: C.
- **Premises**:
  1. When `number_runs` is empty, the note references of the number appear nowhere else, so collection is the only place they survive (Defined by the code path in P-26).
  2. The `title` runs keep their `NoteRef`s, so collecting commentary from the heading duplicates data (Defined by `inline:parse_inline`).
  3. The asymmetry between commentary and footnote references in the heading has no meaning (Unverified. Headings with a `FootnoteRef` occur: nine `Division` and two `P1group` titles in the sample).
  4. The `FootnoteRef` attribute is allowed on `P1` to `P3` only (Defined by `schemaLegislationNumberedSections.xsd`). The code reads it from any element.
- **Necessity**: **Qualified yes.** Only for the number (premise 1). For the heading, collection is a convenience that duplicates data in `title`. The footnote omission for headings has no stated purpose.
- **Sufficiency**: **Qualified yes.** Only if premise 3 holds and consumers know the asymmetry. For the number the collection is complete. For the heading a consumer who reads `commentary_refs` as "all commentaries of this provision's heading" is right, and one who reads `footnote_refs` the same way is wrong, because footnotes in a heading are missing. A hand-built group whose title holds a footnote reference gives an empty `footnote_refs`.
- **Evidence**: In the sample `footnote_refs` is set on three provisions. The `FootnoteRef` attribute does not occur.
- **Rating**: Conditional (premise 3, and consumers knowing the asymmetry).
- **Status**: **Part open.** The `footnote_refs` comment on `Provision` says that footnote references in headings and text are inline note references, which states the asymmetry. That comment gives the attribute's elements as `P1` to `P3`, as the schema does. The `commentary_refs` comment omits the direct `CommentaryRef` children, and correcting it remains.

#### P-23 Direct `CommentaryRef` children are the commentaries of the whole element

- **Where**: `provisions:_read_fields`.
- **Purpose**: Fidelity. A `CommentaryRef` that is a direct child of a structural element annotates the element as a whole, so it belongs in `commentary_refs`.
- **The rule**: For every structural element except the prelims, each direct `CommentaryRef` child is read by the inline parser, which also records it for the dangling-reference check. Its id goes first in `commentary_refs` and the child is left out of the content. This holds at any position among the children, and for `Schedules` and `Attachments`. The prelims read nothing here (P-05).
- **Basis**: C over Defined structure. The schema allows `CommentaryRef` zero or more times before the number or title in `P1`, `P1group`, `Part`, `Chapter`, `Pblock`, `PsubBlock`, `Group`, `P2group`, `P3group`, `Body` and `EUBody` and others.
- **Premises**:
  1. A direct `CommentaryRef` refers to the element that holds it (Defined by the schema position before the number and title).
- **Necessity**: **Yes.** Without the rule the reference becomes a stray paragraph of one `NoteRef` in the content, which conflates an annotation of the provision with text.
- **Sufficiency**: **Yes.** Every direct `CommentaryRef` of a non-prelims element is read, so no input leaves one in the content. The position of the reference among the children is not kept, which the schema makes immaterial for the leading position that it allows. A hand-built `P1group` with `CommentaryRef` children gives `commentary_refs=['c1','c2']` and an empty content.
- **Evidence**: The sample has 140 direct `CommentaryRef` children on 119 structural elements (129 on `P1group`, seven on `EUPreamble`, two on `Body`, one on a `P` and one on a `P1`). All come before the other children of their element.
- **Rating**: Sound.
- **Status**: **Closed.** Keep as is.

#### P-24 `number` is the plain text of the runs, with a retained repeal preferred to its replacing addition

- **Where**: `provisions:_plain`, `provisions:_read_fields`, `drift:Drift.alternative_texts`.
- **Purpose**: A model invariant. `number` is a searchable and comparable label such as "19", "4A" or "PART 7A".
- **The rule**: The number's inline runs are flattened in order. `Text` and `Elision` contribute their text. Marks, amendments and links contribute their children. Note references and images contribute nothing. Runs of whitespace of any kind collapse to one space and the result is stripped. Among sibling runs, a `Repeal` with `RetainText` and a `SubstitutionRef` is an alternative to the `Addition` whose `ChangeId` equals that reference. The addition contributes nothing, so `number` is the text of the retained repeal. The case is reported to drift. `number_runs` keeps every run (P-26), so the replacing text is not lost.
- **Basis**: C. The choice of the retained repeal is a decision of the project. `number` is the key by which consumers look provisions up, and the retained text is the label that still applies outside the amended extent and that the rest of the document refers to.
- **Premises**:
  1. A `Repeal` with `RetainText` and `SubstitutionRef` marks a replacement of text that still applies elsewhere (Defined by the guide on `Repeal`).
  2. The replacing addition is the one whose `ChangeId` is named by `SubstitutionRef` (Defined by the guide).
  3. The retained text is the label for the extents that the amendment does not cover (Defined by `RetainText`).
  4. The retained repeal and its replacing addition are siblings in the number (Unverified. The shape does not occur in the sample).
  5. Any other combination of alternatives is rare enough to be left as plain concatenation (Unverified).
- **Necessity**: **Qualified yes.** Only if the sibling shape of premise 4 occurs. Some flattening is needed to make a string. A rule for the conflicting alternatives is needed because concatenation gives a string such as "78", which is neither label. The choice of which alternative to keep has no definition behind it.
- **Sufficiency**: **Qualified yes.** Only if premises 4 and 5 hold. For siblings joined by the defined link the rule gives the retained text, even when the addition is split in several runs. For an `Addition` nested inside a `Repeal`, or the reverse, flattening gives the right label, as for "2A". For an addition with another `ChangeId`, a repeal with no `SubstitutionRef` or a repeal that is not retained, the rule concatenates, which can give a string that is neither alternative, and nothing is reported. The nested and distant forms are not recognised.
- **Evidence**: A hand-built `<Repeal RetainText="true" SubstitutionRef="s">7</Repeal><Addition ChangeId="s">8</Addition>` gives `number='7'`, two runs in `number_runs` and one drift line. With another `ChangeId` it gives `'78'` with no report. In the sample 430 numbers hold a retained `Repeal` and an `Addition`, all with one nested inside the other, so none triggers the rule.
- **Rating**: Conditional (premises 4 and 5).
- **Status**: **Part open.** The choice for `number` is documented in the `Provision.number` comment, in `_plain` and in `docs/working_notes/clml.md`. The same choice for body text is undecided (`docs/working_notes/clml.md`).

#### P-25 Every kind of space is folded in `number`

- **Where**: `provisions:_SPACES`, `provisions:_plain`.
- **Purpose**: A model invariant. The same label has one spelling.
- **The rule**: After the inline parser has normalised ASCII whitespace, `_plain` collapses every run of whitespace characters (`\s+`), the non-breaking space among them, to one space. The exact text stays in `number_runs`, which P-26 keeps whenever it differs from `number`.
- **Basis**: C.
- **Premises**:
  1. The exact text is kept in `number_runs` whenever it differs from `number` (Defined by the rule of P-26, and true by construction).
- **Necessity**: **Yes.** Folding is not needed for fidelity, because `number_runs` keeps the exact text. It is needed for the purpose, a single spelling, when labels are compared or searched as strings.
- **Sufficiency**: **Yes.** A label written with a non-breaking space, as in `SCHEDULE 21` of `ukpga/2018/12` or `PART 7A` of the `dmpo` documents, gets the same spelling as its siblings, so a lookup by `"SCHEDULE 21"` succeeds. The fold is lossless, because a run whose text differs from `number` is kept in `number_runs`. A character that is not whitespace but has the same appearance, such as a zero-width space, is not folded.
- **Evidence**: A hand-built `PART&#160;7A` gives `number='PART 7A'` and one kept run. The sample has numbers with a non-breaking space, written as the character or as a `Character` element, in 12 documents, among them `ukpga/2018/12`, the `dmpo` documents, `eudn/2000/820` and `eur/2013/575`.
- **Rating**: Sound.
- **Status**: **Closed.** Keep as is. The `Provision.number` comment documents the fold.

#### P-26 `number_runs` is kept whenever the runs hold more than the plain number

*Also covers D-24.*

- **Where**: `provisions:_needs_runs`, `provisions:_read_fields`.
- **Purpose**: Fidelity and economy. The markup of the number is kept when it carries information, and a second copy is avoided when the plain `number` is the whole story.
- **The rule**: `number_runs` is the full list of runs unless the runs, with note references removed, are a single `Text` equal to `number` apart from spaces at its ends. A number with no `number` and no runs other than note references also has none. Any other run kind forces the runs to be kept, whatever its depth: marks, citations, links, amendment markers and fallback inline runs. So does a `Text` whose spaces are not plain, because it then differs from the folded `number`.
- **Basis**: C.
- **Premises**:
  1. A number whose runs are one text equal to `number` is fully described by `number` and its note references (Defined by construction).
  2. The position of a note reference within a number does not matter (Unverified. The references go to `commentary_refs` and `footnote_refs`, and their place is lost when the runs are not kept).
- **Necessity**: **No.** Always keeping the runs would be lossless and simpler. The gate saves one copy per number.
- **Sufficiency**: **Qualified yes.** Only if premise 2 holds. The rule keeps the runs for a citation (so that its URI survives), a link, an unknown inline element, an amendment and a style mark. Keeping the runs for `Strong` and `Emphasis` is a safe superset, because they are presentational. The only information lost is the position of a note reference in a number such as `16 <CommentaryRef/>`, where premise 2 applies.
- **Evidence**: A hand-built `<Number><Citation URI="...">Act</Citation></Number>` gives `number='Act'` and one kept run. A number with only a trailing note reference has no `number_runs`. About 44,700 of 183,800 numbers in the sample keep runs.
- **Rating**: Conditional (premise 2).
- **Status**: **Closed.** Keep as is. The `Provision` docstring and `docs/working_notes/clml.md` document when `number_runs` is kept. Keeping the runs whenever a note reference is present is needed only if the position of references is ever wanted. The rating is Conditional because premise 2 is Unverified: a consumer may need the position of a note reference.

#### P-27 The number and heading are left out of the content, and the text after them stays

- **Where**: `provisions:_read_fields` (the `skip` list), `blocks:BlockParser._parse_children`.
- **Purpose**: A model invariant. Each piece of the source is held once.
- **The rule**: The number element, the heading element (the `Title`, or the `TitleBlock` that holds it) and the direct `CommentaryRef` children are put in `skip`, and the block parser leaves them out. Text that follows them (their tail) still joins the following content.
- **Basis**: C.
- **Premises**:
  1. All information on the skipped elements has moved to fields: the text and markup into `number`, `number_runs` and `title`, the punctuation attributes into `punc_before` and `punc_after`, the references into the reference lists, and the blocks beside a heading into the content (Unverified, because the position of note references in a number is not kept, see P-26).
  2. The skipped elements have no other attributes of interest (Defined. A `Title` may have an `id`, which is dropped by design. A number may have `id`, `AltVersionRefs` or `lang`, which are reported).
  3. A tail after a skipped element is not lost (Defined. The schema allows no text between the children of these elements, so a tail is whitespace, which the block parser ignores between blocks, and any other tail joins the following content).
- **Necessity**: **Yes.** Without it the title would appear in both `title` and the content, and each piece would not be held once.
- **Sufficiency**: **Qualified yes.** Only if premise 1 holds. Premise 1 fails only for the position of a note reference in a number whose runs are dropped. The alternatives in a number are in `number_runs`, a citation in a number is kept by P-26, and a direct `CommentaryRef` is read by P-23.
- **Rating**: Conditional (P-26 premise 2).
- **Status**: **Closed.** Keep as is. The rating is Conditional because it rests on P-26 premise 2, which is Unverified.

#### P-28 Concurrent variants are the children of the referenced `Version` that are marked `Concurrent`

- **Where**: `provisions:parse_concurrent`.
- **Purpose**: Fidelity. Provisions with different text for different extents are held together, as `Provision.concurrent`.
- **The rule**: For each id in the element's `AltVersionRefs`, the `Version` is found in the index. Each child of it that is marked `Concurrent` is converted like the main provision and added to `concurrent`. The mark is read as a boolean (`true`, `1`, `false`, `0`), and any other value is reported to drift. Children that are not marked are ignored with no report. A missing id is reported to drift and skipped. The variants are converted after the main provision's content, and each variant reads its own `AltVersionRefs` in the same way.
- **Basis**: C over Defined statements. The guide (Concurrent versions) says "The Concurrent attribute on both versions ... indicates that they are concurrent versions". The `Version` type allows any content.
- **Premises**:
  1. A `Version` that holds a concurrent variant has that variant as a direct child (Defined by the guide's example. Observed on every `Version` in the sample that holds a provision).
  2. The variant child has `Concurrent="true"` (Defined by the guide. Observed on every such child).
  3. Any other child of a referenced `Version` is not a variant (Unverified. The sample has `Version`s that hold only an `Image` or a `Figure`, but none is named by a provision).
  4. The `AltVersionRefs` of the main provision is how to find variants (Defined).
- **Necessity**: **Yes.** The `Concurrent` filter is necessary, because `Version` allows any content and a version can hold an image or a figure, which must not become a provision. Reading the mark through `flag` is needed only so that a malformed value is visible.
- **Sufficiency**: **Qualified yes.** Only if premise 3 holds. For inputs that follow premises 1 and 2 the rule gives exactly the variants. A child without the mark is dropped silently, which is right for a figure and wrong for a variant that lacks the mark. A `Version` with `Class="graphic"` or `RestrictOutput="true"` that holds a marked child is converted, though the guide says the output of such versions is restricted. A variant nested more than one level below the `Version` is not found.
- **Evidence**: In the sample 16 `Version`s hold a single `P1group` marked `Concurrent`, each with its own `RestrictExtent`. Another 261 hold only a `Figure` or an `Image`. No `Version` has a `Language`, and none of the 16 has an `AltVersionRefs` of its own. Hand-built `Concurrent="1"` gives a variant, `"yes"` gives no variant and one drift line, and a missing mark gives no variant and no line.
- **Rating**: Conditional (premise 3).
- **Status**: **Open.** The rule is documented in the `parse_concurrent` docstring, but a referenced version that yields no variant is not reported to drift.

#### P-29 Versions in a language other than English are skipped by `Language`

- **Where**: `provisions:parse_concurrent`.
- **Purpose**: A scope decision. The index holds English text only.
- **The rule**: A `Version` whose `Language` is present and is neither `English` nor `notApplicable` is skipped, with no report. An absent `Language` keeps the version, because it means the language of the document, which is English.
- **Basis**: C over Defined. The schema defines `Language` on `Version`, with `Welsh`, `French` and other languages in its enumeration, and the guide shows a Welsh alternative marked `Language="Welsh"` (Alternative formats and languages). The exclusion of every language but English is a decision of the project.
- **Premises**:
  1. An alternative in another language always carries a `Language` other than English (Unverified. The guide's Welsh example also has `xml:lang="cy"` on the content, which is not checked).
  2. A `Version` that is marked `notApplicable` holds no text in another language (Unverified. The schema does not say what it holds).
  3. A version in another language can hold children marked `Concurrent` (Unverified, and not stated by the guide).
- **Necessity**: **Qualified yes.** Only if premise 3 can be true. Under P-28 the language skip is redundant when the other-language version's children are not marked `Concurrent`, which is how the guide's Welsh example looks. It is a defensive rule.
- **Sufficiency**: **Qualified yes.** Only if premises 1 and 2 hold. A version in Welsh, French or any other listed language with `Concurrent` children is skipped, so the rule meets its purpose. A version without `Language` but with `xml:lang="cy"` content is not recognised and its marked children are converted as English variants.
- **Evidence**: No `Version` in the sample has a `Language`. Hand-built `Language="Welsh"` and `Language="French"` give no variant and no line.
- **Rating**: Conditional (premises 1 and 2).
- **Status**: **Part open.** Skipping every language but English is documented in the `parse_concurrent` docstring and `docs/working_notes/clml.md`. Reporting each skipped version remains.

#### P-30 A version already being converted is not converted again

- **Where**: `provisions:parse_concurrent`, `reader:Reader.resolving`.
- **Purpose**: A model invariant. Conversion terminates.
- **The rule**: A reference whose id is in `resolving` is skipped, with no report. The id is added before the version's children are converted and removed afterwards, also when conversion fails.
- **Basis**: C.
- **Premises**:
  1. The number of versions is finite and each conversion of a version descends a finite tree (Defined, because a document is finite).
  2. A cycle is only a chain of references from inside a version back to itself (Defined by the structure).
- **Necessity**: **Yes.** The definition does not rule out a variant, or a descendant of one, naming its own `Version` in `AltVersionRefs`, so a guard is needed for termination.
- **Sufficiency**: **Yes.** The set `resolving` grows only along one descent path, and each step adds a distinct id from a finite set. So the depth of nested variant expansion is bounded by the number of versions, and the procedure cannot loop. The cost is that the skipped reference is silent. The same version named by an ancestor and by its descendant in the main tree is not blocked, because the main content is converted before `concurrent`, so `resolving` is empty at that point. Both then get the variant, and the version is converted twice.
- **Evidence**: A hand-built variant that carries its own version's id is skipped. No variant in the sample carries `AltVersionRefs`, so the guard has not run on real data.
- **Rating**: Sound (for termination).
- **Status**: **Open.** The guard is documented in `Reader.resolving` and `parse_concurrent`, but the skip is not reported to drift, although a cycle means malformed data.

#### P-31 A variant inherits the extent of the main provision's parent unless it has its own

- **Where**: `provisions:parse_concurrent`, passing `parent_extent` to `provisions:parse_provision`.
- **Purpose**: A model invariant. Every variant has an extent, which is the extent for which it applies.
- **The rule**: Each variant is converted with the extent of the main element's parent as its inherited extent. If the variant has its own `RestrictExtent`, that wins. If it has none, it takes the parent's, which is also the main provision's inherited extent.
- **Basis**: A for the inheritance and C for using the main element's parent. The guide says each variant carries "the RestrictExtent attribute on both versions of the `<P1group>` element to indicate their respective extents".
- **Premises**:
  1. Every concurrent variant has its own `RestrictExtent` (Defined by the guide on concurrent versions. Observed on every variant in the sample).
  2. If a variant lacked one, the parent's extent would be a good stand-in (Unverified, and unlikely, because a variant exists to differ from the main provision).
- **Necessity**: **Qualified yes.** Only if a variant can lack `RestrictExtent`, which premise 1 excludes. Some rule is required for such a variant.
- **Sufficiency**: **Qualified yes.** Only if premise 1 holds. Under premise 1 the rule is exact. If premise 1 fails, the variant gets the same extent as the main provision, with `extent_explicit` false. The two nodes then claim the same extent with different text, and nothing is reported.
- **Evidence**: A hand-built variant with no `RestrictExtent` takes the root extent and has `extent_explicit` false, with no drift line.
- **Rating**: Conditional (premise 1).
- **Status**: **Open.** A variant with no `RestrictExtent` is not reported to drift.

#### P-32 Every `P` is a child provision of kind PARAGRAPH

*Also covers T-32 and D-44.*

- **Where**: `provisions:STRUCTURAL_KINDS` (the entry for `P`), `blocks:BlockParser._parse_child`, `blocks:BlockParser._handle_tagged`, `provision:Provision.walk_blocks`, `provision:ProvisionKind.PARAGRAPH`.
- **Purpose**: Fidelity. A `P` is an unnumbered paragraph that can carry its own `id`, `IdURI` and restrictions on extent, dates and status, and those restrictions scope its whole content.
- **The rule**: A `P` met where child provisions are wanted is converted by `parse_provision` like any structural element. The node has kind PARAGRAPH (the value is `unnumbered_paragraph`, so that it differs from the `Paragraph` block, which `Content` tells apart by `kind`). It has the tag `P`. It reads `id`, `uri` (P-19), `extent` (P-33), `start`, `end`, `status`, direct `CommentaryRef`s and the other fields. The reader of the number (P-04) applies to it as to every provision, but the schema gives a `P` no number child, so none is read from valid input. Its content is its text, lists, tables and child provisions in order, and the children inherit its own extent if that names a region. The `blocks` of the enclosing provision do not include the paragraphs of a `P`. `Match` is accepted and not kept. `Provision.walk_blocks` yields the blocks of a provision in document order, going down into PARAGRAPH children only and not into numbered provisions. A `P` in a walk that does not want provisions (the body of a note, a figure, a `Where`) is a fallback block with a drift report. A `P` inside a `Tagged` block such as `IntroductoryText`, a table cell, a list item or a quotation is a node inside that block.
- **Basis**: A for the attributes and the missing number, which the schema gives. C for making every `P` a node. The alternative of dissolving it into the enclosing provision loses the restrictions and the id of the `P`.
- **Premises**:
  1. A `P` carries restrictions that scope its whole content (Defined by the schema attributes on `P`. Observed on 249 `P`s with an extent, 248 with a start date, three with a status and one with an end date).
  2. The `id` and `IdURI` of a `P` identify it (Defined. Observed on 149 `P`s, each with an `IdURI`). A generated id such as `p00150` names no provision, and `provision_uri` returns None for it (Observed).
  3. A `P` occurs only where provisions are wanted (Unverified. The sample has none in a note, a figure or a `Where`).
  4. A consumer reads the text of a provision through `walk_blocks`, so the blocks inside a `Tagged` block, a cell or a quotation are reached by walking those blocks (Unverified).
- **Necessity**: **Yes.** Without a node, the attributes of a `P` are reported as unknown and lost, and the `id` can move only to the first paragraph. The restrictions scope several blocks and nested provisions. A paragraph block is too narrow a carrier, and a flag on the parent is too wide. A node only for a `P` that has attributes would make one element a node or not by its attributes. One rule for every `P` is simpler for a consumer.
- **Sufficiency**: **Qualified yes.** Only if premises 3 and 4 hold. Every `P` in a structural walk becomes a node with all its fields, and the text is reachable by `walk_blocks`. Provisions inside a `Tagged` block (94 `P`s in `IntroductoryText`), a table cell (1,099) or a quotation are not content items of the provision, so `walk`, `find` and `walk_blocks` do not reach them. They can be found only by walking the blocks. A part whose paragraphs all sit in `P` elements has an empty `blocks`, so a consumer that reads only `blocks` sees none of the text. `is_repealed` also evaluates `P` nodes (D-26). A `P3` inside a `P` that has its own extent inherits that extent. A `P` outside a structural walk is kept as a fallback block, so no text is lost.
- **Evidence**: The sample has 4,726 `P` elements. They sit in `Division` (2,289), cells (1,099), `EUPreamble` (442), `ScheduleBody` (222), `ExplanatoryNotes` (220), `P1group` (170), `IntroductoryText` (94) and a few others. The restrictions occur in 14 documents. A hand-built `P` with an `IdURI`, `RestrictExtent="E"`, a start date and `Status="Repealed"` gives one node with those fields and no drift. A hand-built `Part` with a `P` that holds text and a `P3` gives `blocks` of `[]` and `walk_blocks` of the one paragraph.
- **Rating**: Conditional (premises 3 and 4).
- **Status**: **Open.** The rule is in place and is documented in the `Provision` docstring and in docs/working_notes/clml.md (Text content). Reaching provisions held inside blocks (table cells, `IntroductoryText` blocks, quoted amendments) by `walk`, `find` and `walk_blocks` is deferred by the maintainer until worked examples from legislation.gov.uk are reviewed (D-29, T-40). Whether a `P` in a note or a figure becomes a node waits for such a case to appear in the data.

#### P-33 A provision's extent is its own `RestrictExtent`, else the enclosing provision's

- **Where**: `provisions:_read_fields` (`own`, `extent`, `inherited`), `provisions:parse_class_container`, `provisions:parse_concurrent`, `blocks:BlockParser._parse_quoted`, `blocks:BlockParser._parse_cell`, `blocks:BlockParser._parse_list_item`, `blocks:BlockParser._parse_named_block`.
- **Purpose**: A model invariant. Each provision carries the extent that applies to it, so a consumer filtering by region does not walk to the ancestors.
- **The rule**: `Provision.extent` is the effective extent. It is the element's own `RestrictExtent` if present and not blank, else the extent passed down from the enclosing provision. Top-level provisions receive the root `RestrictExtent`, or None if the root has none. `extent_explicit` records whether the element had its own. Children receive the element's own extent only if it names a region (P-13). Provisions in a `Tagged` block such as `IntroductoryText` receive the extent of the enclosing provision. A variant starts from the extent of the main element's parent (P-31). Two contexts start from no extent at all. They are the provisions inside a `BlockAmendment` or `BlockExtract`, and the provisions inside a table cell or a list item.
- **Basis**: A for the inheritance (the guide, Geographical extent: a fragment that does not specify `RestrictExtent` inherits the value of its parent). C for storing the effective value beside `extent_explicit`, and C for the two contexts that start from none.
- **Premises**:
  1. A fragment without `RestrictExtent` has the extent of its parent (Defined by the guide).
  2. The root `RestrictExtent` is the extent of the top-level provisions that have none (Defined by the guide).
  3. Quoted text belongs to another enactment, so no extent of this document applies to it (Defined by what `BlockAmendment` and `BlockExtract` hold).
  4. A provision inside a table cell or a list item has no extent from its surroundings (Contradicted. Premise 1 applies to every fragment, and a cell or an item holds part of the document).
- **Necessity**: **No.** Storing the effective value is not necessary, because a consumer can compute it from the ancestors. It is a convenience for retrieval, and `extent_explicit` keeps the original recoverable.
- **Sufficiency**: **Qualified no.** For the tree of the document and for variants the rule follows the guide. For a quotation, None is right by premise 3. For a table cell premise 4 is contradicted and the result is wrong. A provision in a cell has `extent=None` unless it has its own, although the provision that holds the table has an extent, so a filter by region misses it or treats it as unrestricted.
- **Evidence**: In the sample 1,805 provisions that sit directly in a cell have no extent while the provision holding the table has one. Another 59 carry their own. A quotation holds 2,427 provisions with no extent and four with their own.
- **Rating**: Weak (looser than the definition for cells).
- **Status**: **Open.** The `_parse_cell` docstring and `docs/working_notes/clml.md` state that cell provisions inherit no extent. The enclosing provision's extent is not passed to table cells or list items, and None stays for quotations.

#### P-34 Alignment, layout and division type are read on the elements that the schema gives them to

- **Where**: `provisions:_read_fields`, `provisions:_find_heading`, with the fields `provision:Provision.number_align`, `title_align`, `title_block_align`, `layout` and `division_type`.
- **Purpose**: Fidelity. How a heading is aligned, where the number of a section sits beside its heading, and what a `Division` is for, are shown on legislation.gov.uk and are not derivable from the text.
- **The rule**: Each is kept as the string written, and only where the document states it. `number_align` is the `Align` of the `Number` child (not of a `Pnumber`, which has none). `title_align` is the `Align` of the `Title` that the heading is read from. `title_block_align` is the `Align` of the `TitleBlock` that holds the heading. A `Title` with no `Align` has no `title_align`, even in a `TitleBlock` that has one. A `Pn` that takes the title of its `Pngroup` (P-21) has no `title_align`, because the alignment belongs to the group's `Title`, which is a child of the group. `layout` is the `Layout` of a `P1group` (`below`, `side` or `default`). `division_type` is the `Type` of a `Division`. An attribute on any other element is reported as unknown. `Align` of a `Text` is a field of the paragraph (T-33), and `Align` of a `Para`, `Where` or `Key` is kept as T-13 and T-44 say.
- **Basis**: A.
- **Premises**:
  1. The schema gives `Align` to `Number`, `Title`, `TitleBlock`, `Text`, `Para`, `Where` and `Key`, `Layout` to `P1group` and `Type` to `Division` (Defined).
  2. The values written are the schema's: `Align` is `inherit`, `left`, `centre`, `right` or `justify`, `Layout` is `default`, `side` or `below`, and `Type` is an open string (Defined).
- **Necessity**: **Yes.** The attributes are data that a copy of the site shows, and each element that carries one would otherwise be reported. Typed strings are the smallest field set. A dictionary of unmapped attributes on every provision would serve as well and would cost one on each.
- **Sufficiency**: **Yes.** The value is copied, so no input is misread, and a value is never inferred from another element. A consumer that sees `title_align` of None knows that the `Title` states none, and reads `title_block_align` for the block that holds it.
- **Evidence**: The data has 2,219 `P1group` with `Layout` in 204 documents, 89 `Division` with `Type` in nine (such as `eudn/1991/690`), and `Align` on two `Number`, two `TitleBlock` and six `Title` elements (`asp/2001/8`, `wsi/2002/157`). The `Layout` values are `below` and `side`, `Align` is `centre` on every heading that has it, and `Type` is `Preamble`, `Annotation`, `Annotations`, `EUPart`, `EUSection` or `ANNEX`. Hand-built inputs: a `Part` with a `TitleBlock Align="centre"` over a `Title` with none gives `title_block_align` `centre` and no `title_align`, a `P1` that takes its group's title has no `title_align`, and a `Pnumber` with `Align` and a `P1` with `Layout` are each still reported.
- **Rating**: Sound.
- **Status**: **Closed.** Keep. The fields are described in the `Provision` comments and in `docs/working_notes/clml.md`.

### Text content

The inline, block and annotation converters and the shared XML helpers. The converter never raises on unfamiliar content here. A broken premise therefore ends in one of three ways: a drift report, a fallback node, or a silently wrong value. Each entry says which.

The data statements in the Evidence lines refer to the 206 sample documents whose root is `Legislation`.

#### T-01 ASCII whitespace runs collapse to one space

- **Where**: `inline:_finish` (the `_WS` pattern)
- **Purpose**: Model invariant. Text in runs has single spaces between words, regardless of how the source was indented or wrapped. The need is a rendering and search convenience, not a fidelity requirement.
- **The rule**: Each `Text` run has every run of space, tab, CR, LF and form feed replaced by one space. `xml:space` is not consulted.
- **Basis**: C, resting on a premise about the data. The guide has no statement about whitespace handling.
- **Premises**:
  1. Whitespace inside mixed content is authored, and extra whitespace carries no meaning. Unverified.
  2. No element needs whitespace preserved, that is, `xml:space="preserve"` is never used. The schema puts `xml:space` on every element and says its use "should be respected", so the schema allows the opposite. Observed: no document in the data has an `xml:space` attribute.
  3. A pretty-printer never inserts whitespace between a word and an adjacent inline element. Unverified.
- **Necessity**: **Qualified yes.** Only if the model is to hold normalised text, which its design states. Fidelity alone would not need the rule: a model that stores whitespace as written, and leaves collapsing to the renderer (as HTML does), would meet every fidelity requirement. Without it, `\n\t\t` inside sentences would reach search text.
- **Sufficiency**: **Qualified yes.** Only if premises 1 to 3 hold. Collapse is correct whenever premises 1 and 2 hold. Premise 3 cannot be checked from the markup. `foo\n <SmallCaps>bar</SmallCaps>` is indistinguishable from an authored space, so a pretty-printed `B<SmallCaps>e</SmallCaps>` would gain a space.
  For `xml:space="preserve"` the code collapses anyway. On a `Text` it reports `space` to drift as an unknown attribute. On a mark it keeps `space` in `attrs` with no report. Form feed cannot occur, because it is not a legal XML character.
- **Evidence**: A synthetic `<Text xml:space="preserve">a   b</Text>` gives `a b` and one drift line. The same attribute on `Emphasis` gives `a b` and no line.
- **Rating**: Conditional (premises 1 to 3).
- **Status**: **Open.** The advice is to document that `xml:space` is ignored, or to honour `preserve`. Neither the code comments nor `docs/working_notes/clml.md` mention `xml:space`, and the collapse ignores it.

#### T-02 A paragraph is one flow: a space is dropped when the flow already ends in one, and the flow is stripped at both ends

- **Where**: `inline:_finish`, `_strip_end`, `_is_empty_mark`
- **Purpose**: Model invariant. A paragraph or heading is one flow with no double spaces and no edge spaces, even where an inline element ends in a space and the next text begins with one.
- **The rule**: The runs of one paragraph or heading are normalised together. A text run that begins with a space, after a flow that ends in a space or is empty, loses that space. This holds inside nested marks, links, citations and amendments. A note reference, an elision and an image count as non-space content, so the spaces on both sides of one are kept. Trailing spaces are removed at the end, descending into the last run. A mark with no children, no `id` and no attributes is dropped, including a mark that the trailing strip empties. Links, citations and amendments are never dropped.
- **Basis**: C.
- **Premises**:
  1. Whitespace-only text between block siblings is formatting. Defined for element-only content. See T-12.
  2. A pretty-printer never inserts whitespace between a word and an adjacent inline element. Unverified. It is the same premise as in T-01.
  3. A mark with no content, id or attribute marks no text. Defined (a mark applies to its content).
- **Necessity**: **Qualified yes.** Only if T-01 is kept and the model is meant to hold no double spaces across element boundaries. Collapsing each run alone would leave `a ` followed by ` b` as two spaces. The cross-run rule is the smallest rule that removes them.
- **Sufficiency**: **Qualified yes.** Only if premise 2 holds. Each run is read in order against one state, whether the flow so far ends in a space. A text run that follows text, a mark, or a marker is therefore decided by the same test. The spaces next to a note reference are all kept, so `a <CommentaryRef/> b` gives `a `, the reference, then ` b`. The text reads the same with the reference shown or hidden.
  An element that holds no text is not counted as content. In `a <ExternalLink URI="u"/> b` the space before the link is kept and the space after it is dropped. The same holds for an empty `Addition`, an empty `Emphasis` that has an `id`, and a `Math` run whose tokens are all blank. The visible text is the same as the source after collapse, so nothing a reader sees is lost. The only run of this kind that could draw something is a `Math` with no token text, which does not occur in the data.
  A `Marked` that holds only spaces is dropped, so `a <Emphasis> </Emphasis> b` gives `a b`. A paragraph made only of such marks gives no runs, and no paragraph.
- **Evidence**: Synthetic inputs give the results above.
- **Rating**: Conditional (premise 2).
- **Status**: **Open.** The rule is kept. Counting a `Math` run with no token text as content is a change that is not made. It is needed only if such formulae are seen.

#### T-03 Non-ASCII spaces are content

- **Where**: `inline:_finish` (module comment on whitespace)
- **Purpose**: Fidelity. No-break, thin and em spaces are authored (`Character` elements, literal characters) and must survive.
- **The rule**: Only ASCII whitespace is collapsed or stripped. Characters such as U+00A0 and U+2009 are left as written.
- **Basis**: C, supported by the schema. `NonBreakingSpace`, `ThinSpace`, `EmSpace` and `EnSpace` are defined as specific code points.
- **Premises**:
  1. Non-ASCII spaces are deliberate and never formatting noise. Observed: 805 `Text` elements hold a literal U+00A0. One begins with it and four end with it. The `Character` elements `NonBreakingSpace` (209) and `EmSpace` (138) occur as well.
  2. Downstream code treats U+00A0 and U+0020 as different where it matters, for example in search. Unverified.
- **Necessity**: **Yes.** Needed for fidelity to the `Character` elements. Folding them to a plain space would lose authored information.
- **Sufficiency**: **Qualified yes.** Only if premise 2 holds and the other helpers read whitespace the same way. The rule is sound for preservation in runs, but it is inconsistent with helpers that read other text. `xml:element_text` strips with `str.strip`, `annotations:_read_label` normalises with `str.split`, and `inline:_parse_math` strips token text with `str.strip`. All three treat U+00A0 as whitespace. `provisions:_plain` folds every kind of whitespace in a provision number. The same character is therefore content in a paragraph and whitespace in a title, a footnote label or a number. A `Text` that ends in U+00A0 keeps it as its last character.
- **Rating**: Conditional (premise 2, and the same definition of whitespace across modules).
- **Status**: **Open.** The rule is kept. `docs/working_notes/clml.md` states that a provision number folds every kind of whitespace, but `xml:element_text`, `annotations:_read_label` and `provisions:_plain` use three different definitions.

#### T-04 Elision pattern: three or more dots with optional whitespace, bounded by non-word, non-dot characters

*Also covers D-28.*

- **Where**: `inline:_text_runs` (the `_ELISION` pattern)
- **Purpose**: Fidelity and model need. Repealed text in revised legislation is shown as dots. The model keeps these as `Elision` runs so search and rendering can tell them from prose.
- **The rule**: Inside each string (a text node or a tail), a run of three or more dots, with optional whitespace between them, is an `Elision` if the character before it is not a word character or dot, and the character after it is not a word character or dot. The elision keeps its dots and whitespace as written. The rule applies wherever the inline converter runs, including table cells.
- **Basis**: D, backed by a B reading. The guide says a string of dots denotes a repeal, but only for text inside `Repeal`, and gives no length or spacing.
- **Premises**:
  1. A bounded run of three or more dots always stands for repealed text. Unverified. Observed run lengths are 3 (2,056 runs), 4 (97), 5 (35) and 6 or more (4,307, which includes the 32-dot string of a repealed provision). They stand next to a note marker, at the start of a repealed provision or as the whole content of an amendment element.
  2. Elisions are never split across a node boundary. Unverified.
  3. The only dot-like repeal marker is the ASCII dot. Unverified. No `…` character appears in the data.
- **Necessity**: **Qualified yes.** Only if the model is to carry the fact "text was repealed here" at the run level. The guide does not say how long the string is, so some threshold is a choice. Three is the shortest string that is not ordinary punctuation.
- **Sufficiency**: **No.** The rule is looser than its purpose for leaders and stricter for split runs. The rule treats other dot runs as repeals. `Name ..........` gives an `Elision`, although a leader or fill-in blank is not a repeal. It also misses split runs. `<Emphasis>. .</Emphasis>.` and `.<CommentaryRef/>. .` give text. A word followed by dots (`etc...`, `word....`) is text, which is what the rule intends.
  The elision keeps interior whitespace, so `. .\n\t.` carries the newline and tab that T-01 removes elsewhere. The `Elision` docstring says the run is repealed text, and `Provision.is_repealed` relies on that (D-26), so a paragraph made only of a leader would be reported as repealed.
- **Evidence**: No leader run has been seen in the data. This shows premise 1 has not failed and is not an argument for it.
- **Rating**: Weak (looser than the purpose for leaders, stricter for split runs, relies on premise 1).
- **Status**: **Open.** The heuristic is not documented as one. The `Elision` docstring says "Repealed text", and the whitespace inside an elision is kept as written.

#### T-05 A run of exactly four dots is an elision of three plus a full stop

- **Where**: `inline:_text_runs` (the `_THREE_DOTS` match)
- **Purpose**: Fidelity. A repealed tail of a sentence is written `. . . .` or `....` (three elision dots and the closing full stop). The full stop is real text.
- **The rule**: If the matched run has exactly four dots, the first three (with their whitespace) become the `Elision` and the remainder becomes `Text`.
- **Basis**: B. The guide's own example ends in `<CommentaryRef/>....` where a sentence ends.
- **Premises**:
  1. In a four-dot run the fourth dot is sentence punctuation. Observed for 74 of the 97 runs, which follow a note marker. Unverified for 22 that are the first text of an `Addition`, `Substitution` or `Repeal`, and for one in a contents title.
  2. A run of five or more dots is one elision and never contains punctuation. Unverified.
- **Necessity**: **Qualified yes.** Only if the model must keep the full stop separate. Treating every run as one elision would still be lossless, but the sentence-final stop would be hidden inside the elision.
- **Sufficiency**: **Qualified yes.** Only if premises 1 and 2 hold. The split is right under premise 1. For `....)` or `. . . .(` it gives `Elision`, then `.)`, which is also reasonable. If a repeal were marked with four dots as a convention, the stop would be misplaced. The text is unchanged in either case, so the failure is semantic and silent.
- **Rating**: Conditional (premises 1 and 2).
- **Status**: **Open.** The split is documented as a rule (the comment above `_ELISION`, `docs/working_notes/clml.md`) and not as an interpretation.

#### T-06 Padding characters become a space

- **Where**: `inline:_CHARACTERS`, `_parse_character`
- **Purpose**: Fidelity of word separation. `Character` stands for characters that are hard to type. The padding names fill a line and have no code point.
- **The rule**: `DotPadding`, `LinePadding` and `BoxPadding` become `" "`. A `Name` that is absent or unknown is reported and kept as a `FallbackInline` with no children.
- **Basis**: C for the three padding names. The names `EmSpace`, `EnSpace`, `ThinSpace`, `NonBreakingSpace` and `Minus` are specific code points in the schema, so they are A and not part of this entry.
- **Premises**:
  1. Padding is layout only and carries no content. The schema describes `DotPadding` as filling the line with dots, `LinePadding` as space, and `BoxPadding` as an empty box with a thin border.
  2. A separator is needed between the words either side. Defined by the use in the guide's tables (a leader between a label and a value).
  3. A box is not a blank the reader must fill in. Unverified.
- **Necessity**: **Yes.** A separator is necessary, because deleting the element would join the words either side (`x` and `y` into `xy`). A space is the smallest separator. Which character to use is a choice.
- **Sufficiency**: **Qualified yes.** Only if premise 3 holds, and a leader next to authored spaces is lost. Fine for dots and line fill. A `BoxPadding` is a visible glyph, and in a form it may stand for a place to write. `Sign <BoxPadding/>` becomes `Sign`. After T-02, a padding next to authored spaces is absorbed, so `and <DotPadding/> a child` gives `and a child` and the leader is lost. An unknown name drops the element's content (`<Character Name="Foo">zz</Character>` keeps a `FallbackInline` with no children and reports drift).
- **Evidence**: `DotPadding` occurs once (between `Dated` and a year in a `DateText`) and `LinePadding` once (after an authored space in a table cell). `BoxPadding` does not occur.
- **Rating**: Conditional (premise 3).
- **Status**: **Open.** The rule is kept. Distinct runs for `BoxPadding` and `DotPadding` are an option that is not taken.

#### T-07 Which inline elements become `Marked`

- **Where**: `inline:_MARKS`, `_parse_marked`
- **Purpose**: Representation. One run type holds every span-like element, with the element name as the mark.
- **The rule**: Eighteen element names (`Emphasis`, `Strong`, `Expanded`, `Uppercase`, `SmallCaps`, `Superior`, `Inferior`, `Underline`, `Strike`, `Term`, `Acronym`, `Abbreviation`, `InlineAmendment`, `InlineExtract`, `Definition`, `Proviso`, `Span`, `CitationListRef`) become a `Marked` run. The mark is the lower-cased name (`smallcaps`, `inlineamendment`). The `id` goes to a field and every other attribute goes into `attrs`, with no report: `TermRef` of a `Definition`, `Mark` of a `Definition` or `Proviso`, `lang` of a `Span`, `AltVersionRefs`, `Align` and the `Ref` of a `CitationListRef`, which names a list in `Legislation.citation_lists` (T-42). A `Definition` or `Proviso` that has `Mark` `Start` or `End` is empty. It keeps `Mark` in `attrs`, so it is not dropped as an empty mark (T-02).
- **Basis**: C. The element names come from the guide. Grouping quotations (`InlineAmendment`, `InlineExtract`) with typographic marks is a choice, made so that one run type serves every span.
- **Premises**:
  1. Each of these elements holds only inline content. Defined (`InlineStructure`).
  2. Attribute names of CLML elements are distinct once the namespace is dropped. Defined for CLML elements. See T-23 for input that breaks it.
  3. A `Definition` or `Proviso` may be a milestone: a pair of empty elements, with `Mark` `Start` and `End`, around content that crosses elements and levels of the document. Defined (`MilestoneAttributes` in the schema, and the guide's account of provisos).
  4. A `Span`'s `AltVersionRefs` names `Version` elements that the model does not read, so they do not resolve. Defined by the schema. See T-36.
- **Necessity**: **Yes.** Without a handler for these names each element would be a fallback with a drift report. A single run type is the smallest design, and the mark names stay distinguishable.
- **Sufficiency**: **Yes.** The name and all attributes are kept as strings, so for schema-valid input nothing is lost and the rule cannot misrepresent a mark. The mark vocabulary is an open string, so a consumer must know the list. An empty mark is dropped (T-02), which loses no text. A milestone pair does not enclose the content between them, which sits in other runs or blocks. The two empty runs and their `TermRef` or `Mark` are all that the model keeps of the span of the definition or proviso, and a consumer must pair them itself.
- **Evidence**: `Definition` occurs in 228 documents (`uksi/1951/309`), `Proviso` in 66 (`uksi/1951/1235`) and `Span` in 67 within a `Text`, and also in titles, table cells and amendments. The milestones occur in `uksi/1951/153` (`Definition`) and `uksi/1951/1401` (`Proviso`). A hand-built `Definition Mark="Start" TermRef="d1"` and its `End` give two empty `Marked` runs with the attributes, and a `CitationListRef Ref="l1"` around text and an `Emphasis` gives a `Marked` run `citationlistref` with `Ref` in `attrs` and the text and the `Emphasis` as children. `CitationListRef` occurs in no document.
- **Rating**: Sound.
- **Status**: **Closed.** Keep as is.

#### T-08 Attributes of citations, links and amendments are kept

- **Where**: `inline:_parse_citation`, `_parse_citation_sub_ref`, `_parse_internal_link`, `_parse_external_link`, `_parse_amendment`, with `xml:build_node`
- **Purpose**: Fidelity. Carry every attribute that a user could see on legislation.gov.uk, and keep the model small by typing only the attributes that consumers need.
- **The rule**: Each handler maps a chosen set of attributes to fields. Every other attribute is kept in `attrs`. An attribute outside the set that the schema defines for the element (`_CITATION`, `_CITATION_SUB_REF`, `_INTERNAL_LINK`, `_AMENDMENT`, and the common attributes) is also reported to drift. `DocumentURI` on an `InternalLink` is accepted although the schema does not define it. `Citation` and `CitationSubRef` share one node type. An `Amendment` reads `Extent`, `Correction`, `RetainText` and `Prospective` into typed fields, and records its `CommentaryRef` for the dangling-reference check (T-09).
- **Basis**: C for the typed set and the node sharing. B for `DocumentURI`.
- **Premises**:
  1. The schema defines the attributes of each element. Defined (`schemaCitations.xsd`, `schemaLinks.xsd`, `schemaChanges.xsd`).
  2. `DocumentURI` is a publisher attribute that sits beside `IdURI`. Observed: it is on every `InternalLink` that has an `IdURI` in the data.
- **Necessity**: **Qualified yes.** Only if every attribute is to be kept, as the purpose requires. The alternative is to type each attribute or drop the rest. Typing everything would give a large model, and dropping would lose data. A dictionary is the smallest way to keep everything.
- **Sufficiency**: **Yes.** Every attribute reaches the model, either in a field or in `attrs`. The loss is limited to a typed value that cannot be read. An unreadable `Extent` becomes None and is reported, with the text only in the drift line. A boolean such as `Correction` loses the difference between `1` and `true`, which carry the same value. Premise 2 decides only whether a line is reported for `DocumentURI`. The attribute is kept either way.
  The kept text of an amendment is its `children`. Which text a reader should take when a retained `Repeal` sits beside its replacing `Addition` in body text is not decided. The runs keep both branches. P-24 makes that choice for numbers.
- **Evidence**: One attribute in the data is outside every known set and is reported: `Addition@Ref`.
- **Rating**: Sound.
- **Status**: **Open.** The rule is kept. The reading of a retained `Repeal` beside an `Addition` in body text is undecided, and `docs/working_notes/clml.md` records it as such.

#### T-09 Note markers become `NoteRef` and their content is ignored

- **Where**: `inline:_parse_note_ref`, `parser:_check_references`
- **Purpose**: Representation. A reference to a commentary, footnote or margin note is a zero-width run. The note is held elsewhere.
- **The rule**: `CommentaryRef`, `FootnoteRef` and `MarginNoteRef` become `NoteRef(note, ref)`. The element's own content is not read, and an attribute other than `Ref` is reported. A marker with no `Ref` is reported and produces no run. Text after the element stays with the surrounding flow. Every reference is recorded, and when the notes have been read each reference that names no note is reported as dangling. The `NoteRef` is kept.
- **Basis**: A for the attribute. C for the choice to discard content, to drop a marker with no `Ref`, and to report and keep a dangling reference.
- **Premises**:
  1. The marker elements have no content. Defined: each has attributes only.
  2. `Ref` is always present. Defined (`use="required"`).
- **Necessity**: **Yes.** The marker must become a `NoteRef`, and dropping its content is safe only because of premise 1. A marker with no `Ref` cannot point anywhere, so a `NoteRef` with an empty ref would have no use. Keeping a dangling reference loses nothing, and the report makes the source error visible.
- **Sufficiency**: **Yes.** For input that meets the schema, nothing is lost. Outside the schema the loss is silent, and the premises exclude that input. `<CommentaryRef Ref="c">LOST</CommentaryRef>` gives only the `NoteRef`. The case with no `Ref` is reported.
- **Evidence**: 29 commentary references in the data name no commentary, which is a source error.
- **Rating**: Sound.
- **Status**: **Closed.** Keep as is.

#### T-10 Unknown inline elements become `FallbackInline`, and elements are matched by local name

- **Where**: `inline:_parse_items`, `xml:local`
- **Purpose**: Never lose text and never fail on unfamiliar markup.
- **The rule**: An element with no handler is reported and kept as a `FallbackInline`, with its attributes and its content converted as runs. Handlers are looked up by local name, so namespace is ignored.
- **Basis**: C.
- **Premises**:
  1. No foreign-namespace element shares a local name with a handled CLML element. Unverified. The foreign vocabularies in use are XHTML (lower case) and MathML. A handler is named after a foreign element only for `math` and `table`, which are meant to match.
  2. Every element that the schema allows in inline content has a handler, so the fallback meets only unfamiliar elements. Defined by the schema (the groups `InlineFull`, `InlineBasic`, `InlineBasicRestricted` and `InlineLegislationCitation`), and checked: every name in them is in the handler table.
- **Necessity**: **Yes.** The fallback is needed to meet "never lose text". The name matching is a choice made for simplicity.
- **Sufficiency**: **Qualified yes.** Only if premise 1 holds. Text is kept. The element's structure is kept as a name and attributes.
- **Rating**: Conditional (premise 1).
- **Status**: **Open.** The rule is kept. Matching on the namespace as well as the name is an option that is not taken.

#### T-11 The inline handler names decide what is inline

- **Where**: `blocks:_parse_children`, `_parse_named_block`
- **Purpose**: Model invariant. Loose text and inline elements among block children are gathered into paragraphs. A named element holds `runs` when it contains only inline content and `blocks` otherwise.
- **The rule**: An element is inline if its name is in `InlineParser.handlers`, which holds the marks (`Span` and `CitationListRef` among them), citations, links, amendments, note references, `Character`, `math` and `Image`. Consecutive inline items and text become one paragraph. A `Tagged` or `FallbackBlock` stores `runs` if all its children are inline in this sense, and `blocks` otherwise. An `Image` is the exception inside a `Figure`, where it is a block (T-37).
- **Basis**: C, resting on a closed-world premise.
- **Premises**:
  1. Every inline element the schema allows is in the handler table. Defined by the schema (`InlineFull`, `InlineBasic`, `InlineBasicRestricted` and `InlineLegislationCitation`), and checked: every name in those groups is in the table.
  2. Every element not in the table is a block. Follows from 1.
- **Necessity**: **Yes.** Some test for "inline" is necessary. A closed list is the simplest. An alternative is to treat any element as inline when it sits among text.
- **Sufficiency**: **Yes.** Under premise 1 every inline element of the schema is read as inline, so a sentence is never cut at an element. The shape of a `Tagged` still depends on its content, so one tag has either `runs` or `blocks`.
- **Evidence**: `<Para>x <CitationListRef Ref="r"/> y</Para>` gives one paragraph `x y` whose runs include the `citationlistref` mark. `CitationListRef` occurs in no document of the data.
- **Rating**: Sound.
- **Status**: **Closed.** Keep. The handler names are listed in the `InlineParser` docstring.

#### T-12 Which paragraphs are produced from text and `Text`

- **Where**: `blocks:_parse_children`, `_parse_text_block`
- **Purpose**: Model invariant. No empty paragraphs come from indentation.
- **The rule**: A group of loose text and inline children that normalises to no runs gives no paragraph. A `Text` with no runs and no `id` gives no paragraph. A `Text` with an `id` and no runs is kept.
- **Basis**: C.
- **Premises**:
  1. Whitespace-only text between block children is not content. Defined for element-only content (it is ignorable in XML) and a convention for mixed content such as `Commentary`.
- **Necessity**: **Yes.** Without it, pretty-printed documents would give a paragraph for each gap.
- **Sufficiency**: **Yes.** For every input, text that normalises to nothing has no content to lose, and an id-only `Text` keeps its anchor. Other attributes of a dropped `Text` are reported by the attribute check before the paragraph is discarded (T-33).
- **Rating**: Sound.
- **Status**: **Closed.** Keep as is.

#### T-13 Wrappers are replaced by their content, and the wrapper's `id` moves to the first paragraph

*Also covers P-06.*

- **Where**: `blocks:_handle_transparent`, `provisions:PARA_WRAPPERS`, `blocks:_WRAPPER_ATTRIBUTES`
- **Purpose**: Model invariant. The tree holds provisions and blocks only. A wrapper has no content of its own, so its converted children take its place in the enclosing provision, in document order. The wrapper's `id` should stay addressable.
- **The rule**: The wrappers are `Para`, `FootnoteText`, `P1para` to `P7para`, `ScheduleBody`, `AppendixBody` and `AbstractBody`. A `P` is not a wrapper (P-32). Each wrapper is replaced by its converted content. Its `id` is given to the first block if that is a `Paragraph` with no `id`. Otherwise the `id` is reported to drift as an unknown attribute and lost. `IdURI`, `DocumentURI` and `shortId` are accepted and not kept. A wrapper that has any other attribute (`Align`, `xml:lang`, `NotesURI`, `AltVersionRefs` and the rest) is not replaced: it is kept as a `Tagged` block under its own name, with its attributes in `attrs`, so that none is lost. A provision that such a wrapper holds is a child of that block.
- **Basis**: C, over Defined structure. The schema gives `PnPara` only `CommonAttributes`, and holds `Text`, lists and the next level inside it.
- **Premises**:
  1. A wrapper adds no information beyond its position and its `id`. Defined for `PnPara`. Unverified for `ScheduleBody` and the other bodies, which the schema gives `id`, `shortId`, `IdURI`, `DocumentURI` and `NotesURI`.
  2. The boundary between sibling wrappers of one provision is not needed. Unverified. The schema lets a `Pn` hold several `Pnpara` and block sections interleaved, and two consecutive `Para` elements cannot be told from one `Para` with two `Text` elements.
  3. A wrapper `id` is followed by a first block that is a free paragraph, and that block is the right target for the id. Observed: the nine wrappers that carry an attribute (all `Para`, all `id`, in three documents) each have such a block.
- **Necessity**: **Qualified yes.** Only given the shape of the model. A wrapper could be a provision kind or a block, but flattening is the only choice that makes `Provision.children` mean child provisions with no pass-through nodes, and makes `Text` the only paragraph unit, which fits the model's stated shape.
- **Sufficiency**: **No.** The order of text and child provisions is kept, but the `id` handling fails in three ways. A wrapper whose first child is a provision, list, table or fallback loses its `id`. A wrapper whose first `Text` has its own `id` keeps only that one (`<Para id="x1"><Text id="t1">a</Text></Para>` keeps `t1`). A wrapper whose first child is a plain paragraph gives its `id` to that paragraph, so a paragraph appears to carry the body's identity. Each loss is reported to drift, but the anchor is gone. `IdURI` and `shortId` on a body are dropped without a report. A wrapper with another attribute is kept as a block, so the shape of a `P1para` differs between a document that carries such an attribute and one that does not.
- **Evidence**: Synthetic inputs confirm the first and second failures. In the data no `id` is lost, because no wrapper other than the nine above carries an attribute. A hand-built `P1para Align="centre" xml:lang="en"` is kept as a `Tagged` block `P1para` with both attributes and no drift line, and so is a `Para Align="centre"` (the guide allows `Align` on a `Para`). No wrapper in the data has an attribute other than `id`.
- **Rating**: Weak.
- **Status**: **Open.** The flattening is kept (`blocks:_handle_transparent`). How to keep a wrapper `id` that cannot move to a paragraph is undecided.

#### T-14 The list of elements kept as `Tagged`

*Also covers D-36.*

- **Where**: `blocks:TAGGED_BLOCKS`
- **Purpose**: Representation. Front matter, signature and note elements are kept by name without a dedicated model, and are not reported as unknown.
- **The rule**: Sixty-eight element names are converted to `Tagged` blocks, with their attributes in `attrs`. Any other element in a block position that no handler takes is a `FallbackBlock` and is reported to drift. The list includes `Title`, `Number` and `TitleBlock`, so that headings the provision did not read stay visible. It includes `FragmentNumber`, `FragmentTitle` and `ListItem`, which a `BlockAmendment` may quote on their own, and `Footnote`, which a table cell may define (T-35). It includes the 22 elements of a table of contents and the headnotes `Correction` and `LaidDraft` (T-41), `DecoratedGroup`, `GroupItem` and `GroupItemRef` (T-43), `Subtable` and the `Notes` of a `Figure`, and `Pnumber`, so that a second number stays visible as a block. In a structural walk a `Tagged` also converts the provisions it holds, as `IntroductoryText` holds `P` elements (T-40).
- **Basis**: B. The list was made from the elements in the documents and the schema.
- **Premises**:
  1. The list covers the elements the data has in these places. Observed: the converter reports no unknown block element over the data.
  2. `Tagged` and `FallbackBlock` differ in the kind string, in the drift report and in whether child provisions are converted. A `Tagged` converts them when its walk is structural, and a `FallbackBlock` never does. True by construction.
  3. Unknown elements hold only text and nested markup, so a `FallbackBlock` loses nothing. Unverified.
- **Necessity**: **Qualified yes.** Only for `IntroductoryText`, whose `P` children are converted as provisions on the `Tagged` path alone. For the other names the list only quiets the drift report, and nothing is lost if they were fallbacks.
- **Sufficiency**: **Qualified yes.** Only if premises 1 and 3 hold. The list follows the schema's block elements as well as the data, and a probe that added each child that the schema allows to an element of each name found in the data reports none as unknown (D-52). An element that the list and the handlers do not cover becomes a fallback with drift. This loses no text. A fallback block that holds a provision element keeps it as a nested fallback block, not as a provision, because only a `Tagged` converts child provisions. Neither type loses text under premise 3.
- **Rating**: Conditional (premises 1 and 3).
- **Status**: **Closed.** Keep. The list and the dispatch order are documented in the comment above `TAGGED_BLOCKS` and in the `BlockParser` docstring. The two classes stay distinct because only `Tagged` converts child provisions. The rating is Conditional because premise 1 is Observed and premise 3 is Unverified: an unknown block element may hold more than text and markup.

#### T-15 Lists: labels are computed later, and the list attributes are copied

*Also covers D-38.*

- **Where**: `blocks:_parse_list`, `_parse_list_item`
- **Purpose**: Representation and fidelity. A list keeps its type, decoration, start and each item's override. Labels are not stored.
- **The rule**: `id`, `Type`, `Decoration`, `Class` and `NumberOverride` are copied as strings. `Start` is converted with `int`. The content of an item is converted like the content of a provision, so an item can hold child provisions as well as blocks (T-40). `OrderedList` sets `ordered`. A child of a list that is not a `ListItem` becomes an item holding a fallback block.
- **Basis**: A for the copying. C for not storing labels, for `int`, and for wrapping non-items.
- **Premises**:
  1. A label can be worked out from `Type`, `Start`, `Decoration` and `NumberOverride`. Defined for the enumerated values. It cannot be worked out for `Type="other"`, which is "values not complying with any other enumeration", so only `NumberOverride` can label it. The model has no label renderer.
  2. `Start` is a positive integer. Defined (`xsd:positiveInteger`). The code does not enforce it.
  3. A `NumberOverride` of `""` means the same as none. Unverified.
- **Necessity**: **Qualified yes.** Only for copying the attributes. Not storing labels is a choice. Computing is possible for the defined enumerations, and where `NumberOverride` is given there is nothing to compute.
- **Sufficiency**: **Qualified yes.** Only if premises 1 and 3 hold. `int` accepts `0`, negative numbers, `+3`, `1_0` and non-ASCII digits, so `Start="0"` gives `0` with no drift. A bad string is reported and read as absent. An empty `NumberOverride` is kept as `""`, and an empty `Start` is silently absent. A child that is not a `ListItem` is invalid by the schema, so the wrapping only handles invalid input. If the source's `Start` or `Type` has a value that a later renderer does not know, the label is wrong at render time, not at conversion.
- **Evidence**: Three ordered lists in the data carry `Start` (3, 4 and 8).
- **Rating**: Conditional (premises 1 and 3).
- **Status**: **Open.** `Start` is read with `int`, and the meaning of an empty `NumberOverride` is not documented.

#### T-16 Tables are rows and cells, with every cell converted like a provision's content

*Also covers D-38 and D-45.*

- **Where**: `blocks:_parse_tabular`, `_parse_table`, `_parse_column`, `_parse_row_group`, `_parse_row`, `_parse_cell`, `_build_part`, with the model classes `content:Table`, `RowGroup`, `Row`, `Cell` and `Column`
- **Purpose**: Fidelity and search. The cell structure (spans, borders, headers) is kept, and the text of every cell passes through the same inline rules as other text, so that elisions, note references, formulae and images in a table are modelled and checked.
- **The rule**: The XHTML `table` is read by element name into `caption`, `columns`, `header` (`thead`), `body` (each `tbody`) and `footer` (`tfoot`). Each group holds rows and each row holds cells. A cell is a `td`, or a `th` with `heading` set. The content of a cell is converted as the content of a provision is: loose text becomes a paragraph, blocks stay blocks, and numbered provisions and `Division` become child provisions that inherit no extent. A cell that spans is one `Cell` with `colspan` or `rowspan`, so a row has fewer cells than the table has columns. The attributes of each part are kept by local name in `attrs`, so `fo:border-top-style` is `border-top-style`. The structural ones (`id`, `cols`, `summary`, `heading`, `span`, `colspan`, `rowspan`) are typed. A footnote that a cell defines is a `Tagged` block in place (T-35). The restrictions of the enclosing `Tabular` are copied to its tables (T-17).
- **Basis**: A for the element names, attribute sets and content models. C for the model: a tree of parts rather than an XHTML string, `tfoot` as a field, and spans as integers.
- **Premises**:
  1. The table elements, their attribute sets and content models are defined by the table schemas (`schemaTable-XHTML.xsd`, `schemaTableAttributes-FO.xsd`, `schemaTableTypes.xsd`). Defined.
  2. The `fo:` and XHTML attribute names are disjoint, so no two attributes of a valid element share a local name. Defined.
  3. A cell holds the same content as other block containers: `P`, `P1` to `P3`, `Division`, `Figure`, lists, nested tables and `Footnote`. Defined (`TableCellLocal`).
  4. `tfoot` comes before `tbody` in the schema, and a consumer finds the footer by field, so order is not needed. Defined.
- **Necessity**: **Qualified yes.** Only because the model is to apply the inline rules to cells. For fidelity alone it is not needed. An XHTML string would keep every attribute. It would bypass the inline rules, leave the references in cells outside the dangling-reference check, keep provisions in cells unaddressable, and force a search index to parse the string. The sample has 2,960 provisions in cells, besides figures, note references and elisions. The cell model avoids all four. Typing only the structural fields is the smallest typed set that a renderer needs.
- **Sufficiency**: **Yes.** Every child that the schema allows lands in a field. A child that it does not allow, a second `thead`, `tfoot` or `caption`, or a stray element in a `tr`, becomes a fallback block in a cell of its own and is reported. Every attribute is kept. One outside the schema's set for the element is kept and reported. Two attributes that share a local name are reported, and the earlier value is lost, which only invalid input can cause. See T-34 for the span fields. A `Table.status` holds strings, and the model does not check them against `Status`. The value of `colspan` has no upper bound.
  Provisions that a cell holds are reached by walking the blocks. `Provision.walk` and `find` do not enter blocks (T-40).
- **Evidence**: The data has 568 tables. The count of `Table`, row and cell nodes equals the count of XHTML elements in each document. No table carries an attribute outside the schema's sets.
- **Rating**: Sound.
- **Status**: **Closed.** Keep as is. Attribute values stay strings.

#### T-17 `Tabular` titles are `Tagged`, its tables take its restrictions, and `Orientation` defaults to portrait

- **Where**: `blocks:_parse_tabular`, `_read_restrictions`
- **Purpose**: Representation. A table's number, title and subtitle stay attached to it in order, and the restrictions that a `Tabular` states apply to the tables it holds.
- **The rule**: `Number`, `Title`, `Subtitle`, `TableText` and `Subtable` become `Tagged` blocks with their tag and attributes. `TableText` is introductory text and holds blocks and provisions, converted as the content of a provision is. A `Subtable` holds its own `Number`, `Title` and `Subtitle`, which are `Tagged` blocks inside it. Each `table` becomes a `Table` that takes the `landscape` flag, `extent`, `territorial_application`, `start`, `end` and `status` of the `Tabular`. `extent` is the explicit value only and is not inherited. An extent with no region reads as absent, and an unknown `Status` word is reported and left out. Orientation is `portrait` if absent, and a value that is neither `portrait` nor `landscape` is reported and read as portrait. Its `id` and `IdURI` are copied to each of its tables as `tabular_id` and `tabular_uri` (the URI normalised), and its `DocumentURI`, the page form of the `IdURI`, is accepted and not kept. The attributes that remain and that the schema defines (`xml:lang`, `xml:space`, `xml:base`, `AltVersionRefs`, `NotesURI`, `AltDates`, `ValidDates`, `ConfersPower` and `BlanketAmendment`) are kept as written in `Table.tabular_attrs`. `Match`, `NumberOfProvisions`, `Concurrent`, `FragmentId`, `Version` and `shortId` are accepted and not kept, as on a provision (P-11). Any other child or attribute is reported.
- **Basis**: C.
- **Premises**:
  1. The restriction attributes of a `Tabular` scope each table inside it. Defined (the schema puts them on `Tabular`). Observed: `RestrictStartDate` is on 34 of 563 `Tabular` elements.
  2. `Orientation` is always present. Defined (`use="required"`). The default covers invalid input only.
  3. A `Tabular` that has no `id` needs no identity of its own in the model. Unverified. Its tables are the only record that it existed, and they share its restrictions.
  4. `Subtable` is rare enough to need no model of its own. Observed: it does not occur in the data.
- **Necessity**: **Yes.** The tag of each heading is kept so that a `Number` can be told from a `Title`. Copying the restrictions onto the tables is the smallest way to keep them, because a `Tabular` has no node of its own.
- **Sufficiency**: **Qualified yes.** Only if premise 3 holds. A `Tabular` with several tables gives each the same restrictions. When it has an `id` every table carries it in `tabular_id`, which says they came from one element. When it has none, nothing records that they shared a source element. Two data `Tabular` elements hold three and four tables. A `Subtable` is a `Tagged` block, and its children are converted.
- **Evidence**: A hand-built `Tabular` with `Orientation="landscape"`, `NotesURI`, `xml:lang`, `AltDates` and `ConfersPower`, a `TableText` that holds a `P`, and a `Subtable` with a `Number`, `Title` and `Subtitle`, gives no drift line. The table has `landscape` set and `tabular_attrs` of the four attributes. `TableText` is on 17 documents of the data.
- **Rating**: Conditional (premise 3).
- **Status**: **Part open.** The `id` and `IdURI` are kept (`docs/working_notes/clml.md`). Tables of a `Tabular` with no `id` have nothing in common but their restrictions, and whether that needs a record is undecided.

#### T-18 Block quotations are one `QuotedAmendment` with a `tag` and separate target and source classes

- **Where**: `blocks:_parse_quoted`
- **Purpose**: Representation. Quoted text inside an amending or quoting provision is kept as content (text and provisions in order).
- **The rule**: `BlockAmendment` and `BlockExtract` both become `QuotedAmendment`. The element name is kept in `tag`. `TargetClass` and `TargetSubClass` are read into `target_class` and `target_subclass`. `SourceClass` and `SourceSubClass` are read into `source_class` and `source_subclass`. `Format`, `Context` and `PartialRefs` are read into fields of the same names. `NumberFormat` is accepted and not kept. Any other attribute is reported. Children are converted with provisions wanted and no parent extent. The children `FragmentNumber`, `FragmentTitle` and `ListItem` become `Tagged` blocks (T-14).
- **Basis**: C for one class and for dropping `NumberFormat`. A for the two pairs of attributes.
- **Premises**:
  1. The two elements differ in meaning. Defined. A `BlockAmendment` names the legislation being amended. A `BlockExtract` names "the class of the type of legislation from which the extract derives".
  2. A consumer can tell which element it was, from `tag` and from which pair of fields is set. Defined by the model.
  3. `NumberFormat` (emphasis or strong top-level numbering) is a typesetting hint with no meaning. Unverified. The guide describes it as a formatting hint for older data.
- **Necessity**: **Qualified yes.** Only for the `tag` and the two pairs of fields. One node for both is a choice. Keeping `tag` and two pairs of fields keeps the difference that premise 1 defines.
- **Sufficiency**: **Qualified yes.** Only if premise 3 holds. An extract with `SourceClass="primary"` and an amendment with `TargetClass="primary"` give different nodes. The fragment children and a list item are kept. `NumberFormat` is dropped without a drift report, so a quotation whose top-level numbering is emphasised or strong loses that.
- **Evidence**: The data has 2,990 `BlockAmendment` and 4 `BlockExtract` elements. The extracts have `SourceClass="unknown"`.
- **Rating**: Conditional (premise 3).
- **Status**: **Closed.** Keep. Dropping `NumberFormat` is stated as deliberate in the `blocks:BlockParser._parse_quoted` docstring and in `docs/working_notes/clml.md`. The rating is Conditional because premise 3 is Unverified: `NumberFormat` may carry meaning.

#### T-19 `AppendText` attaches to the quotation before it

- **Where**: `blocks:_handle_append_text`
- **Purpose**: Fidelity. The closing text of a quotation (`.`, `;`, `, and`) runs on from it and is not a new paragraph.
- **The rule**: If the last item produced is a `QuotedAmendment` with no append text, the `AppendText` is stored as its `append_text`, as runs. Otherwise it is a fallback block with a drift report. The content is normalised as a flow, so its leading and trailing spaces are removed.
- **Basis**: A for the rule. The schema says `AppendText` can only directly follow a `BlockAmendment` or `BlockExtract`, at most once. C for the normalisation.
- **Premises**:
  1. "Directly following" in the markup equals "last item produced". True if nothing between them produces output. Observed: each of the 1,448 `AppendText` elements in the data follows a `BlockAmendment` with no text between.
  2. The text never starts or ends with a meaningful space. Contradicted: one value in the data is `" and"` (`2010/4`), and its leading space separates it from the quotation. Four others have leading indentation only.
- **Necessity**: **Yes.** Needed for the schema's meaning of "run on". Storing runs keeps note references and marks in the text. 101 of the data's `AppendText` elements hold child elements.
- **Sufficiency**: **No.** A real value loses its leading space. A second `AppendText` and an `AppendText` after any other block become fallbacks, which is correct (not allowed by the schema). An empty `AppendText` leaves the slot unused, so a later one would attach. A note marker between the quotation and the `AppendText` would produce a paragraph, and the `AppendText` would not attach. Flow normalisation removes the authored leading space of `" and"`, so a renderer that appends the runs directly would show `...textand`.
- **Rating**: Weak (a real value loses its leading space).
- **Status**: **Open.** `AppendText` is normalised as a flow, so its authored leading space is lost.

#### T-20 An unreadable commentary `Type` is kept raw

*Also covers D-20.*

- **Where**: `annotations:parse_commentaries`
- **Purpose**: Never lose a note, and never invent a classification. `Commentary.type` is an enum in the model.
- **The rule**: A `Type` that is one of the seven values (`X F I C M E P`) is read as `CommentaryType`. A `Type` that is missing or any other value is reported to drift. The commentary is kept with `type` None, and `raw_type` holds the value as written. Case is not corrected, so `f` stays raw.
- **Basis**: C for the shape: an optional type and a raw string rather than an unknown member of the enum. The reason is that the enum then holds only values the schema defines.
- **Premises**:
  1. `Type` is always one of `X F I C M E P`. Defined (required, enumerated). Observed: all seven occur in the data.
- **Necessity**: **Yes.** A commentary with no usable type must still be kept. A consumer that filters on `F` (amendments) must not see an invented `F` or `X`.
- **Sufficiency**: **Yes.** For conforming input the fallback never runs. For other input no value is invented, and the raw string survives in the model, so a consumer can apply its own reading. A consumer that treats `type is None` as an editorial note would be wrong. It must handle None explicitly.
- **Rating**: Sound.
- **Status**: **Open.** The shape is kept (`Commentary.type` with `raw_type`, described in `docs/working_notes/clml.md`). An explicit unknown member of the enum is undecided.

#### T-21 Notes and resources with no id are skipped, and the first of a repeated id is kept

*Also covers D-33 and D-50.*

- **Where**: `annotations:_find_entries`, `parse_commentaries`, `parse_footnotes`, `parse_margin_notes`, `_add_resource`, `drift:Drift.duplicate_id`
- **Purpose**: Model invariant. Notes and resources are held in a dictionary by id and referred to by id.
- **The rule**: An entry with no `id` is reported and skipped. When an `id` repeats that of an earlier entry of the same block, the first entry is kept and each later one is reported (`duplicate id`) and skipped. Children of a block with another name are reported. The content of a skipped entry is not converted. The attributes of the block and of each entry are checked, and those that the model has no field for are kept (T-45).
- **Basis**: C.
- **Premises**:
  1. Ids are unique. Defined for `Footnote` (`xsd:ID` with a pattern). Not enforced for `Commentary` (`xsd:NCName`) or `MarginNote`. Observed: no repeated id in the data, although docs/working_notes/clml.md says that published documents do not always conform to the schema and name duplicate ids as an example.
  2. An id-less note cannot be referred to. Defined.
  3. The first of two elements with one id is the one that the text refers to. Unverified.
- **Necessity**: **Qualified yes.** Only because a dictionary needs a key and a rule for a repeated key, and which entry is kept is a choice. Skipping an id-less entry is a choice. Nothing can point to it, but its text is part of the document. Keeping the first of a repeated id is the smallest rule that gives a dictionary, and the report records every loss.
- **Sufficiency**: **Qualified yes.** Only if premises 1 and 3 hold. For a repeated id the later content is lost, with a report, and the references that meant it resolve to the first. A reference cannot say which of two notes it meant, so no rule can keep both under one key. A synthetic pair of `c1` commentaries keeps the first and reports the second, and a pair of footnotes `f3` does the same. If published documents do repeat ids, the lost text is text a user could see on the site.
- **Rating**: Conditional (premises 1 and 3).
- **Status**: **Part open.** The rule is described in the `AnnotationParser` docstrings and in docs/working_notes/clml.md (Drift). What to do with the content of a skipped entry is undecided. If duplicates appear in real data, every note could be kept in a list on `Legislation`.

#### T-22 Footnote numbers

- **Where**: `annotations:parse_footnotes`, `_read_label`
- **Purpose**: Fidelity. The schema leaves numbering to the renderer. The model stores a number so consumers do not need to recompute it.
- **The rule**: The number of a footnote that has a `Number` child is the text of that child, with whitespace folded. A blank `Number` is reported and read as no override. The other footnotes are numbered from 1. First come those that the text refers to, in the order of their first reference. A reference to an unlisted footnote and a reference to a footnote with a `Number` are ignored when counting. Then come the unreferenced footnotes, in listed order. The references that are counted are the `FootnoteRef` elements anywhere in the document.
- **Basis**: C for the order. A for the override.
- **Premises**:
  1. The reference order is the order to number in. Unverified. The schema says only that numbers are generated. Observed: in the 43 documents that have a `Footnotes` block, the reference order equals the listed order.
  2. A footnote with an override does not use an automatic number. Defined: "Any footnotes following on from those with overridden numbers should continue the sequence from before the overridden value, e.g. 1, 2, 2A, 3, 4".
  3. A footnote is referred to by a `FootnoteRef` element. Unverified. The schema also gives provisions a `FootnoteRef` attribute, which this count does not read. No document in the data uses the attribute.
- **Necessity**: **Yes.** Needed for premise 2 to be respected, because the model must give a number for each footnote.
- **Sufficiency**: **Qualified yes.** Only if premises 1 and 3 hold. Footnotes `f1` to `f5`, with `Number` `2A` on `f3`, are numbered `1, 2, 2A, 3, 4`. A reference to an unlisted `f9` between `f1` and `f2` does not shift `f2`. An unreferenced footnote listed first is numbered after all referenced ones, which the schema does not address. A footnote that only a provision attribute refers to is counted as unreferenced, so its number could differ from the reader's.
- **Evidence**: No footnote in the data has a `Number` override. Neither the override path nor the unreferenced path has run on real data.
- **Rating**: Conditional (premises 1 and 3).
- **Status**: **Open.** The rule is kept. Counting the provision `FootnoteRef` attribute is a change that is not made. It is needed only if the attribute appears in data.

#### T-23 Attribute names lose their namespace

- **Where**: `xml:attrs`
- **Purpose**: Convenience. Callers look up attributes by plain name, including `xml:lang`.
- **The rule**: `attrs()` returns attributes keyed by the local name. `xml:lang` becomes `lang`, `fo:color` becomes `color`.
- **Basis**: C.
- **Premises**:
  1. No element has two attributes with the same local name in different namespaces. Observed: none in the data. Defined for CLML elements and for tables (T-16).
  2. An unqualified `lang` and `xml:lang` need not be told apart. Unverified.
- **Necessity**: **Qualified no.** Only the convenience of plain names is lost without the rule. It is a choice. Keeping the prefix for foreign namespaces would avoid the loss.
- **Sufficiency**: **Qualified yes.** Only if premise 1 holds. A collision keeps the last attribute and loses the first with no report. A synthetic element with `id="1"` and `q:id="2"` gives `{'id': '2'}`. The same applies to `Marked.attrs`, `Citation.attrs`, `Tagged.attrs` and `FallbackBlock.attrs`. Table parts report a collision, though the earlier value is still lost (T-16).
- **Rating**: Conditional (premise 1).
- **Status**: **Open.** `xml:attrs` drops the prefix, and only table parts report a collision.

#### T-24 `find_first` takes the first of several names in order

- **Where**: `xml:find_first`, with the call in `parser:_find_class_container`
- **Purpose**: Find the one class container (`Primary`, `Secondary` or `EURetained`) of a document.
- **The rule**: The names are tried in order and the first that has a child decides. The container search passes a `frozenset`. The metadata search (`metadata:class_metadata`) passes a tuple.
- **Basis**: C.
- **Premises**:
  1. At most one of the names is present. Defined (the schema gives a choice of exactly one).
  2. The names are given in a fixed order. True for the metadata search. False for the container search, because a `frozenset` of strings has no fixed order.
- **Necessity**: **Qualified no.** The order matters only for input outside premise 1. When premise 1 holds, any lookup works.
- **Sufficiency**: **No.** A document with both `Primary` and `Secondary` is outside the definition. The container found then depends on the string hash order, which changes from one process to the next. Six runs on one such document gave `Primary`, `Primary`, `Primary`, `Secondary`, `Primary` and `Secondary`. No drift is reported. The docstring promises an order that the container call does not provide.
- **Rating**: Weak.
- **Status**: **Open.** The container search passes a `frozenset`, and a second container is not reported.

#### T-25 `element_text` and `child_text` read only the leading text

- **Where**: `xml:element_text`, `child_text`
- **Purpose**: Read simple values (Dublin Core titles, descriptions, dates, subjects).
- **The rule**: The value is the text before the first child element, stripped with `str.strip`, or None if empty. `child_text` uses the first matching child only. The Dublin Core collection (`metadata:parse_dublin_core`) and the English-text helper read through it.
- **Basis**: C.
- **Premises**:
  1. The element holds only text. Unverified for `dc:title` and `dc:description`. The Dublin Core elements are simple content in the DC schema, but real titles may hold markup.
  2. Interior whitespace needs no normalisation. Unverified.
- **Necessity**: **Qualified yes.** Only because the values are to be plain text, with no nested markup. Using all descendant text would be an equally simple alternative.
- **Sufficiency**: **Qualified yes.** Only if premises 1 and 2 hold. `<dc:title> Foo <b>bar</b> baz </dc:title>` gives `Foo`. The text after the child is dropped silently. A title with an embedded newline keeps it. `strip` also removes non-ASCII whitespace (T-03).
- **Rating**: Conditional (premises 1 and 2).
- **Status**: **Open.** `element_text` reads the leading text only, and mixed content is not reported.

#### T-26 `last_segment` is the last path segment of a URI

- **Where**: `xml:last_segment`
- **Purpose**: Read a version label from a `DocumentURI` and a label from an Atom link address.
- **The rule**: Trailing slashes are removed and the text after the last `/` is returned. A missing URI gives an empty string.
- **Basis**: C.
- **Premises**:
  1. The URI has no query or fragment. Observed: none in the data.
  2. The last segment is the label (`enacted`, `made`, a date). Observed for the label values used.
- **Necessity**: **Yes.** Needed for the purpose. A URL parser would be stricter.
- **Sufficiency**: **Qualified yes.** Only if premises 1 and 2 hold. `.../2020-01-01?view=plain` gives `2020-01-01?view=plain`, and `.../data.xml` gives `data.xml`. Callers compare the result to known labels, so such values fail to match and fall through to other branches with no report.
- **Rating**: Conditional (premises 1 and 2).
- **Status**: **Open.** `last_segment` returns the raw last segment, with any query or `.xml` suffix.

#### T-27 Blank values are absent, with no report

- **Where**: `xml:parse_value`
- **Purpose**: Convenience. An attribute that is present but blank (for example `Start=""`) is not a conversion failure.
- **The rule**: `None` or whitespace-only input gives None with no drift. Otherwise `convert` is called, and a `ValueError` is reported and read as None. `parse_date`, `parse_extent` and the table span reader apply the same blank rule.
- **Basis**: C.
- **Premises**:
  1. A blank value carries no information for these attributes. Unverified. It is false for other CLML attributes. `PuncAfter=""` and `PuncBefore=""` mean "suppress", though they are not read through this helper.
  2. The caller's converter accepts exactly the defined lexical form. Not true for `int` (T-15).
- **Necessity**: **Qualified yes.** Only for attributes where a blank means absent. Without it a blank would be reported for every empty attribute. Alternatively the caller could decide.
- **Sufficiency**: **Qualified yes.** Only if premise 1 holds for the attribute. The behaviour differs between the helpers. `parse_value("")`, `parse_date("")` and `parse_extent("")` give None silently. `flag("")` is reported. A blank carries a value for `PuncAfter`, so the helper is correct only for the attributes that currently use it.
- **Rating**: Conditional (premise 1, per attribute).
- **Status**: **Open.** The `parse_value` docstring says that a blank is absent and unreported, but it does not say per attribute whether that is right.

#### T-28 Dates are read from a prefix

*Also covers P-16.*

- **Where**: `xml:_iso_date` and `parse_date`, used for `RestrictStartDate`, `RestrictEndDate` and the other date attributes.
- **Purpose**: Model invariant. The field is a `date` or None. A zone suffix is tolerated because `xsd:date` allows one, and a `xsd:dateTime` is accepted where only the date is needed.
- **The rule**: The string is stripped. The first `YYYY-MM-DD` at the start is taken as the date and anything after it is ignored. A blank value gives None with no report. A date that is out of range, or a string with no leading date, is reported and read as None.
- **Basis**: B and C. The schema type of the provision attributes is `xsd:date`, which allows an optional `Z` or `+hh:mm` zone. Date-time values occur in other attributes.
- **Premises**:
  1. Only an optional zone may follow the date in an `xsd:date`. Defined.
  2. Whatever follows the date in the other values is a time or a zone. Observed: 52 `Date` attributes in one document (`eur/2016/679`) have the form `YYYY-MM-DDThh:mm:ssZ`. All 31,910 `RestrictStartDate` and `RestrictEndDate` values are plain dates.
  3. A string that does not match the lexical form should be reported. Defined by the drift rule.
- **Necessity**: **Qualified yes.** Only for tolerating a suffix, which the zone and time forms need. The prefix match is not the only way. A pattern for the date followed by an optional time and zone would meet the purpose.
- **Sufficiency**: **No.** The rule is looser than its purpose. `2020-01-011`, `2020-01-01abc` and `2020-01-01garbage` all give 1 January 2020 with no report. `2020-01-01 2021-02-02` (a list, like `AltDates`) gives the first date, so a list is read as if it held one date. `20200101`, `2020-1-1` and an impossible date such as `2020-02-30` are reported, which is correct. A zone such as `+01:00` is dropped without adjusting the date.
- **Evidence**: Synthetic inputs confirm each of the silent cases above.
- **Rating**: Weak. It is looser than the purpose.
- **Status**: **Open.** `_iso_date` matches a prefix of the string.

#### T-30 Boolean attributes accept the four `xsd:boolean` forms

*Also covers P-18.*

- **Where**: `xml:flag`, used for `Correction`, `RetainText`, `Prospective`, `ConfersPower`, `BlanketAmendment`, `Concurrent` and the other flags of the converter.
- **Purpose**: Model invariant. Each flag is a bool.
- **The rule**: The value is trimmed and read as True for `true` and `1`, and as False for `false` and `0`. An absent attribute is False. Any other value is reported to drift and read as False. The variant test in `provisions:parse_concurrent` uses the same reader.
- **Basis**: C, over a Defined type. The schema declares these attributes as `xsd:boolean`, whose lexical space is `true`, `false`, `1` and `0`, with whitespace collapsed.
- **Premises**:
  1. These attributes are `xsd:boolean`. Defined.
  2. Absent means False. The schema once gave `ConfersPower`, `BlanketAmendment` and `Concurrent` a default of false, but the defaults are commented out of the current schema, so absence has no defined value for them. `RetainText` has no default, and the guide treats a `Repeal` without it as not retained. Reading absence as false is a convention, and no consumer is known to need "absent" told from "false". Unverified.
  3. Values are written `true` or `false`. Observed: only those appear in the data.
- **Necessity**: **Qualified yes.** Only for reading booleans. Reading absence as false is a convenience (see D-22).
- **Sufficiency**: **Qualified yes.** Only if premise 2 holds. Every valid lexical form is read correctly. `True` is invalid under `xsd:boolean`, and reading it as False with a report is acceptable. Absent and an explicit `false` become the same value. A `Concurrent` child with `1` is treated as a variant.
- **Rating**: Conditional (premise 2).
- **Status**: **Closed.** Keep. The `flag` docstring states the four forms and that absent is False, and the flags that need "absent" told from "false" are read as optional booleans (`metadata:MetadataParser._read_optional_flag`). The rating is Conditional because premise 2 is Unverified: a consumer may need "absent" told from "false".

#### T-31 `build_node` precedence, empty values and unknown attributes

- **Where**: `xml:build_node`
- **Purpose**: Build a node from attributes, with a rule for attributes that map to the same field and for those that are left over.
- **The rule**: Attributes are mapped in order. For a field with two source attributes the second is used if the first is absent or empty. Attributes named in `read` are left out. The rest are kept in `attrs` if `keep_rest` is set. When `known` is given, a leftover attribute outside it is reported, and when it is not given and `keep_rest` is set, nothing is reported. Without `keep_rest`, every leftover is reported.
- **Basis**: C.
- **Premises**:
  1. No call maps two attributes to one field. Observed in the converter's own calls. The rule exists for that case only.
  2. An empty attribute can be stored as the empty string. Unverified.
- **Necessity**: **Qualified no.** Only the two-attribute precedence is unneeded. The `read` and `known` arguments are needed by every handler, and no caller uses the precedence.
- **Sufficiency**: **Qualified yes.** Only if premise 1 holds. For a single mapped attribute the rule stores the value as written, so `Citation Title=""` keeps `""`. The two-attribute rule behaves unevenly if it is ever used. The expression `values.get(field) or rest.pop(name, None)` skips the pop when the first value is set, so a second attribute that is present stays in `rest` and is reported. A first attribute that is empty is replaced by the second, or by None if the second is absent. An empty `id` on a mark is stored as `""`, and `_is_empty_mark` tests for None, so such a mark is kept.
- **Rating**: Conditional (premise 1).
- **Status**: **Open.** `build_node` keeps the two-attribute precedence, and its docstring describes it. No caller uses it.

#### T-33 A `Text` keeps `id`, `Align` and `Hanging`, and lists keep a fixed set

- **Where**: `blocks:_parse_text_block`, `_parse_list`, `_parse_list_item`, with `content:Paragraph` and `ListBlock`.
- **Purpose**: Representation. A paragraph holds runs, an `id` and the two layout attributes of a `Text`. A list holds its `id`, type, decoration, start, class and items.
- **The rule**: A `Text` reads `id`, `Align` and `Hanging` into fields of the same names (`align` and `hanging` in lower case), keeps the attributes that every element may carry in `attrs` (D-52) and reports any other attribute. `Align` is `inherit`, `left`, `centre`, `right` or `justify`, and `Hanging` is `hanging` or `indented`. Both are kept as written. A list reads `id`, `Type`, `Decoration`, `Class` and `Start`, and an item reads `id` and `NumberOverride`. The attributes that every element may carry are kept in `attrs` (D-52). Any other attribute of a list or an item is reported and dropped.
- **Basis**: A for the names and the value sets. C for fields on `Paragraph` and not a dictionary of attributes.
- **Premises**:
  1. A consumer that draws a paragraph reads `align` and `hanging` against the schema's lists of values. Unverified.
  2. `Align` and `Hanging` are defined on `Text` as the rule says. Defined.
- **Necessity**: **Yes.** Both attributes are layout that the site shows, an indented first line and right-aligned text. A copy without them would report every occurrence. A dictionary would keep them too, at the cost of one on every paragraph. Two optional strings are the smaller design.
- **Sufficiency**: **Qualified yes.** Only if premise 1 holds. The values are copied, so none is misread or lost. A value outside the schema's list is kept without a report.
- **Evidence**: `Hanging="indented"` is on 1,810 `Text` elements in 394 documents. `Align` is on 958 in six documents, as `right` or `centre` (`nisr/1977/113`, `uksi/1987/1967`). One `OrderedList` has an `id` (`eur/2000/1825`).
- **Rating**: Conditional (premise 1).
- **Status**: **Closed.** Keep. The fields are described in `docs/working_notes/clml.md`. The rating is Conditional because premise 1 is Unverified: it concerns a consumer that does not yet exist.

#### T-34 Table parts: spans, headings and misplaced children

- **Where**: `blocks:_parse_cell`, `_parse_column`, `_misplaced`, `_positive`, `_positive_integer`
- **Purpose**: Representation. A reader of the model can place every cell in the grid and tell heading cells from data cells.
- **The rule**: `colspan`, `rowspan`, `span` and `cols` are read as ASCII positive integers. A value that is not one is reported and read as 1 (None for `cols`). A blank value is silently read as 1. A `th` sets `heading`. Children of `col` and `colgroup` other than `col` are reported and left out. A child that the schema does not allow in the element that holds it is kept as a fallback block in a cell of its own.
- **Basis**: A for the integer type and the element set. C for the default of 1 and for the placement of misplaced children.
- **Premises**:
  1. `colspan`, `rowspan` and `span` are positive integers with default 1. Defined (`xsd:positiveInteger`).
  2. `col` and `colgroup` elements have no content beyond `col`. Defined.
- **Necessity**: **Yes.** A span of 1 is the schema default, so reading an unreadable value as 1 gives the grid a consistent shape. Keeping a misplaced element in a cell keeps its text where a reader can see it.
- **Sufficiency**: **Yes.** A span that is zero, negative or not a number is reported and does not distort the grid. A blank span is read as 1 with no report, as T-27 describes. A child of `col` that the schema forbids is reported and not kept, which is acceptable because the element is empty by definition. A misplaced child of a `tr` is an extra cell of that row. A misplaced child of a row group sits in a row of its own in that group, and one of a `table` in a row of its own in a body group added at the end, so its position is approximate.
- **Rating**: Sound.
- **Status**: **Closed.** Keep as is.

#### T-35 Footnotes that a table cell defines stay in the cell

- **Where**: `blocks:TAGGED_BLOCKS` (`Footnote`), `parser:Parser.parse` (`in_text`)
- **Purpose**: Fidelity. A table may define its footnotes in place, in a cell of its `tfoot`. The `Footnotes` block does not hold them.
- **The rule**: A `Footnote` that a cell holds becomes a `Tagged` block named `Footnote`, with its `id` in `attrs` and its content as blocks. It is not in `Legislation.footnotes` and has no number. The parser counts every `Footnote` element in the text as a held footnote, so a reference to one is not reported as dangling.
- **Basis**: C.
- **Premises**:
  1. A footnote defined in a cell is referred to from the same document. Observed: 198 such footnotes in four EU documents, and every reference matches.
  2. A renderer can number these footnotes or show them without numbers. Unverified.
- **Necessity**: **Yes.** The text of the footnote must be kept. Keeping it in place is the smallest change. Moving it to `Legislation.footnotes` would need a numbering rule for it.
- **Sufficiency**: **Qualified yes.** Only if premise 2 holds. The text and the reference are both kept, and the reference resolves in the dangling-reference check. A consumer that looks only at `Legislation.footnotes` misses these footnotes. A reference in a cell to a footnote in the `Footnotes` block is also fine.
- **Rating**: Conditional (premise 2).
- **Status**: **Open.** Whether footnotes that a table cell defines are also added to `Legislation.footnotes`, with numbers, is deferred until worked examples from legislation.gov.uk are reviewed.

#### T-36 MathML is a `Math` run, and a `Formula` keeps its runs, number and legend

- **Where**: `inline:_parse_math`, `blocks:_parse_formula`, `xml:serialise`
- **Purpose**: Fidelity. A formula is MathML, which the model does not interpret. The amendment elements that wrap a formula in revised text must stay typed.
- **The rule**: A `math` element becomes a `Math` run. Its `xml` is the element serialised with the namespaces it uses declared, and its `children` is one `Text` run of the token text, separated by spaces. A `Formula` is a block with `equation_number` (runs), `runs` and `where` (blocks). The `runs` are the children other than `equationNumber` and `Where`, converted as one flow, so an `Addition`, `Substitution` or `Repeal` around the math becomes a normal `Amendment` run that holds the `Math`. `AltVersionRefs` are kept as ids and are not resolved. `Formula` reads `ID` as its id, and keeps other attributes in `attrs`. The attributes of its `Where` (`Align` and the common ones) and of its `equationNumber` are kept there too, as `Where.Align` and so on (T-44).
- **Basis**: C.
- **Premises**:
  1. A `Formula` holds an optional `equationNumber`, then `Substitution`, `Addition`, `Repeal` or `math` elements, then an optional `Where`. Defined (`schemaFormula.xsd`).
  2. The model need not interpret MathML. Defined by scope. The text of the tokens is enough for search.
  3. The versions that `AltVersionRefs` names (an image of the formula) carry nothing that the MathML lacks. Unverified. The maintainer has decided that the model does not need them.
- **Necessity**: **Yes.** The `xml` string alone would lose the amendment structure around the math. The token text is needed so that the run behaves like every other run for code that walks `children`, and so that search sees the formula.
- **Sufficiency**: **Qualified yes.** Only if premise 3 holds, which the maintainer has decided. The math, its number, its legend and the amendments around it are all kept. The alternative versions are not in the model, so a formula's image form cannot be reached from its ids. All 185 formulas in the data carry `AltVersionRefs`. Math inside a table cell is converted by the cell parser, as in other text (T-16).
- **Evidence**: The data has 185 `Formula` elements. Their children are 130 `Addition`, 4 `Substitution` and 51 `math` elements, and 162 `Where` legends.
- **Rating**: Conditional (premise 3).
- **Status**: **Closed.** The rule is kept. The alternative versions of a formula are not kept, by decision, because the MathML is the formula. The ids stay in `Formula.alt_version_refs` (`docs/working_notes/clml.md`), and premise 3 is the one that stays Unverified.

#### T-37 `Image` is a run, except as the child of a `Figure`

*Also covers D-47 (the `Image` class).*

- **Where**: `content:Image`, `inline:_parse_image`, `parse_image`, `resource_ref`, `blocks:_parse_children` (the `Image` test), `_parse_figure_image`
- **Purpose**: Representation. An image occurs inline in a line of text and as an item of a figure. Both refer to a resource by id.
- **The rule**: An `Image` is one class, `Image`. When it is a child of a `Figure` it is a block. Anywhere else it is a run in the flow. Its `ResourceRef` is recorded for the dangling-reference check, and a missing one is reported and read as an empty string. A reference that names no resource is reported once the resources are read. The sizes are kept as written, and an absent size is None, which the schema reads as `auto`. `Orientation` is kept as written. For whitespace an image counts as non-space content, like a note reference (T-02).
- **Basis**: A for the two positions. C for one class for both.
- **Premises**:
  1. `Image` is inline in `InlineBasic` and a child of `Figure` is a block. Defined (`schemaLegislationTypes.xsd`, `schemaFigure.xsd`).
  2. `ResourceRef` names a resource. Defined.
- **Necessity**: **Yes.** One class avoids two nodes for the same thing. The `Figure` test is needed because the same element has two roles.
- **Sufficiency**: **Yes.** Every image reaches the model with its resource id, description and sizes. A consumer must handle `Image` in both the inline and the block union. An `Image` directly in a cell is an inline run in a paragraph. A `Figure` child that is not an `Image` is kept as a block of its own kind. The `Image` test uses only the parent name, so an `Image` inside a `Figure` that sits inside a `Tagged` is still a block, as the schema requires.
- **Rating**: Sound.
- **Status**: **Closed.** Keep as is.

#### T-38 `Resources` are a store of resources with their versions

*Also covers M-49 and D-47 (the resource store).*

- **Where**: `legislation:Legislation.resources`, `annotations:parse_resources`, `_add_resource`, `_parse_internal_version`, `_parse_version`, with `content:Resource` and `ResourceVersion`
- **Purpose**: Fidelity. An image or included document refers to a resource by id. The resource names a file, or holds the file's content in the document.
- **The rule**: The root `Resources` block is read when the document has a class container, into `Legislation.resources`, by id. A `Resource` may sit directly in the block or in a `ResourceGroup`, whose id is kept. Each `ExternalVersion` becomes a version of kind `external` with its `URI`, `Format`, `Width` and `Height`. An `InternalVersion` becomes `binary` (the base64 text with whitespace removed) or `xml` (the serialised content). An internal version with neither is reported and skipped. The attributes that every element may carry are kept in `attrs` on the block, on a `ResourceGroup`, a `Resource` and each version, and those of a `BinaryContent` or `XMLcontent` on its version (T-45). Unknown children and attributes are reported. A resource with no id is reported and skipped, and a repeated id keeps the first (T-21). The references of images and included documents are checked against the store after conversion (M-12, T-37). `Resource.uri` is the `URI` of the first external version.
- **Basis**: A for the content models. C for the three version kinds and for `uri` as the first external version.
- **Premises**:
  1. The schema allows several versions per resource, of the external and internal kinds. Defined.
  2. A `ResourceRef` names the `id` of a `Resource`. Defined, and checked for each document.
  3. Binary and XML versions behave as the schema describes. Unverified: all 2,128 resources in the data are external.
  4. Binary and XML versions are small enough to hold in the model. Unverified, for the same reason.
- **Necessity**: **Yes.** The reference from an image to a file cannot be followed without the store, and an `Image` node holds only the reference. Keeping the three kinds follows the schema and loses no content.
- **Sufficiency**: **Qualified yes.** Only if premises 3 and 4 hold. For external resources the store gives each image's address. A binary or XML version is read by the same rules, but no document has exercised them, and nothing bounds the size of the base64 text that the model then holds. `Resource.uri` ignores later versions, which a consumer that wants a particular format must read from `versions`.
- **Evidence**: The data has 2,128 resources, all with external versions only, and no dangling reference. A hand-built block with a repeated `id` keeps the first and reports `duplicate id 'r1' on <Resource>`. A `Resource` with no `id` is reported.
- **Rating**: Conditional (premises 3 and 4).
- **Status**: **Open.** The rule is documented in docs/working_notes/clml.md (Images, forms and formulae) and in the `Image` and `Resource` docstrings. A binary or XML resource version has not been tested on a real document, because none occurs in the data, so the item waits for one to appear.

#### T-39 `Figure`, `Form`, `IncludedDocument` and `KeyList` are blocks that keep their children in order

- **Where**: `blocks:_parse_figure`, `_handle_form`, `_parse_included_document`, `_parse_key_list`, `_parse_key_list_item`
- **Purpose**: Representation. These elements hold a mix of numbers, titles, text, images and lists, and the model keeps them by their own shapes.
- **The rule**: A `Figure` holds its children as blocks, in order, and keeps `Orientation` and `ImageLayout` as written. A `Form` holds its content as blocks and provisions, in order, with provisions converted when the walk is structural. An `IncludedDocument` keeps its resource id and the runs of its explanatory text. A `KeyList` keeps its separator and its items. In a key list item the first `Key` is the key and the first `ListItem` the definition, and the attributes of the `Key` (`Align` and the common ones) are kept in the item's `attrs` as `Key.Align` and so on (T-44). The attributes that every element may carry are kept in `attrs` on each of these elements (D-52). Any other child, or a child of the list that is not an item, is kept as a fallback block in the definition.
- **Basis**: A for the content models. C for the placement of unexpected children.
- **Premises**:
  1. The content models of these elements are defined by the schema. Defined.
  2. Attribute values are kept as written, so a value outside the schema's enumeration loses nothing. Observed: `Orientation="block"` occurs on 8 figures.
- **Necessity**: **Yes.** Each element has structure that a fallback block would keep but drift would report for every occurrence. A dedicated node removes the report and gives consumers the structure.
- **Sufficiency**: **Yes.** Every child is kept, either in its slot or as a fallback block with drift. No text is lost. `Figure`'s unmodelled children (such as `Notes`) are fallback blocks.
- **Evidence**: The data has 44 `Form`, 44 `IncludedDocument` and 36 `KeyList` elements.
- **Rating**: Sound.
- **Status**: **Closed.** Keep as is.

#### T-40 A block may hold provisions, and `walk` and `find` do not enter blocks

- **Where**: `blocks:_parse_children` (the `structural` flag), `_handle_tagged`, `_handle_form`, `_parse_cell`, `_parse_list_item`, `_parse_quoted`, `provisions:ProvisionParser.parse_group`, `provision:Provision.walk`, `find`
- **Purpose**: Fidelity. The schema allows numbered provisions inside a table cell, a quotation, a form and `IntroductoryText`. Their text and identity must be kept.
- **The rule**: Provisions are converted where the walk is structural: the content of a provision, a cell, a list item and a quotation, and a `Form` or `Tagged` block that sits in a structural walk. A `Schedules` or `Attachments` in such a walk becomes the schedule or attachment provisions it holds, as it does in the text, so a quotation of a whole schedule keeps its provisions. A `Tagged` and a `Form` pass the extent of their walk on. A quotation, a cell and a list item pass no extent, and a quoted provision gets no URI derived from its `id`. Where the walk is not structural (notes, figures, formula legends) a provision element is a fallback block. A provision held in a block is a child of that block, so `Provision.walk` and `find` do not reach it.
- **Basis**: C.
- **Premises**:
  1. The schema allows these elements to hold provisions. Defined.
  2. A quoted provision belongs to another enactment, so it takes no extent from this document. Defined by the structure of CLML.
  3. A consumer can reach provisions in blocks by walking the blocks, and does not need them in `walk` and `find`. Unverified.
- **Necessity**: **Yes.** The provisions in cells, quotations and `IntroductoryText` must be converted as provisions, or their ids, extents and dates would be lost.
- **Sufficiency**: **Qualified yes.** Only if premise 3 holds. No attribute or text is lost. Reachability is the gap. A search over `walk()` misses a `P1` in a table cell, a provision in a quotation and the `P` nodes in `IntroductoryText`.
- **Evidence**: The data has 1,099 `P` elements in table cells and 94 in `IntroductoryText`. `eur/2000/2605` has `Division` and `P` elements in list items, and `uksi/1990/2360` quotes a `Schedules` in a `BlockAmendment`.
- **Rating**: Conditional (premise 3).
- **Status**: **Open.** Whether `walk`, `find` and `walk_blocks` enter provisions held in blocks is deferred until worked examples from legislation.gov.uk are reviewed.

#### T-41 A table of contents, and the headnotes of the prelims, are `Tagged` blocks, and the table is left out of the text hash

- **Where**: `blocks:_CONTENTS`, `blocks:TAGGED_BLOCKS`, `parser:_ROOT_CHILD_SKIPPED`, `fingerprint:_is_contents`, `fingerprint:_collect_text`.
- **Purpose**: Fidelity, and search text that does not repeat itself. A `Contents` that a schedule, an appendix or a quotation holds, and the `Correction` and `LaidDraft` headnotes of a secondary instrument, are text that a page of the item shows. They are kept without a dedicated model and are not reported as unknown, so that the page can be reproduced. The entries of a table of contents repeat the headings of the provisions they list, so their text is not part of the text that is hashed and searched.
- **The rule**: The 22 names `Contents`, `ContentsGroup`, `ContentsPart`, `ContentsChapter`, `ContentsPblock`, `ContentsPsubBlock`, `ContentsItem`, `ContentsSubItem`, `ContentsSchedules`, `ContentsSchedule`, `ContentsAppendix`, `ContentsAttachments`, `ContentsAttachmentGroup`, `ContentsAttachment`, `ContentsDivision`, `ContentsEUPart`, `ContentsEUTitle`, `ContentsEUChapter`, `ContentsEUSection`, `ContentsEUSubsection`, `ContentsNumber` and `ContentsTitle`, and the names `Correction` and `LaidDraft`, become `Tagged` blocks (T-14). An entry holds `runs` when it has only inline content, such as a `ContentsTitle`, and nested `Tagged` blocks otherwise, so the nesting of the table is kept. Attributes (`MatchTextEntries`, `ContentRef` and the like) are kept in `attrs`. A `Contents` that is a child of the root `Legislation` is skipped (M-05). The `Correction` of the prelims is not the `Correction` link in the metadata (M-30). The text of a provision that `fingerprint` collects leaves out every `Tagged` block whose tag begins with `Contents`, and what is inside it. The text hash does not cover that text and the data hash does, because the data hash covers the whole model of the provision. A change to a table of contents is therefore a change of data and not of text. `Correction` and `LaidDraft` are not table of contents elements, and their text counts. The indexing stage must apply the same exclusion when it builds the search text of a provision. Nothing indexes yet.
- **Basis**: B for the list of names, taken from the schema and from the data. C for keeping the text and for leaving it out of the text hash.
- **Premises**:
  1. The schema defines `Correction` in the prelims as "a headnote above the banner heading indicating the corrective status of the document", and `LaidDraft` as the text that says where a draft was laid, with its `DateText`. Defined.
  2. A `Contents` entry holds a number, a title and nested entries, and nothing else. Observed.
  3. The entries of a `Contents` repeat headings that the document holds, so a search loses nothing without them. Observed in part: of the 1,106 `ContentsTitle` texts in the 14 documents that hold a `Contents`, 761 equal a `Title` or `Subtitle` of the same document when case and punctuation are ignored. The others, such as `ARRANGEMENT OF RULES`, list parts of the document that carry no such heading.
- **Necessity**: **Yes.** A table of contents lists the headings of the document, so its text changes whenever one of them changes. In the text hash it would make a heading change re-embed the provision that holds the table. Without the names in the list the elements would be fallback blocks that keep the same text and report each occurrence, so the list's purpose is to quiet the report and to give the entries their tag.
- **Sufficiency**: **Qualified yes.** Only if premise 3 holds. No text or attribute is lost: the model keeps the whole table, and the data hash changes with it. The words of an entry that appear in no heading are not searchable. The rule tests the tag name, so a `Tagged` block with another name is not touched, and only the 22 names and `Correction` and `LaidDraft` exist.
- **Evidence**: `Contents` is in a `Schedule` in 14 documents (`ssi/2002/132`) and in a `BlockAmendment` in one. The entries are `ContentsItem` (11 documents), `ContentsPart` (10), `ContentsPblock`, `ContentsAppendix` and others. `Correction` is in the secondary prelims of 114 documents (`ssi/1999/164`) and `LaidDraft` in 45 (`uksi/1959/876`). A hand-built `Part` with a `Contents` of one `ContentsPart` gives `Tagged` blocks nested to the number and title and no drift line. In `ssi/2002/132`, changing the text of one `ContentsTitle` leaves the text hash of its schedule unchanged and gives a `data_changed` for it and no `text_changed`. The exclusion changes the text hash of the provisions of the 14 documents that hold a `Contents` and no other.
- **Rating**: Conditional (premise 3).
- **Status**: **Closed.** Keep. The rule is documented in the `fingerprint` docstring and in docs/working_notes/clml.md. The rating is Conditional because premise 3 is Observed in part.

#### T-42 `CitationLists` is a store of lists of citations

- **Where**: `legislation:Legislation.citation_lists`, `annotations:AnnotationParser.parse_citation_lists`, `parser:_ROOT_CHILD_READ`, with `inline:_MARKS` for the reference.
- **Purpose**: Fidelity. The schema lets the root hold a `CitationLists` block of `CitationList` elements, each a list of `Citation`s, and lets text point at a list with `CitationListRef`. The guide calls the block defunct. A citation that one holds must not be lost if it occurs.
- **The rule**: The root `CitationLists` block is read when the document has a class container. It becomes `Legislation.citation_lists`, a dictionary of lists by `id`, each a list of `Citation` runs converted by the rules for text (T-08). A `CitationList` with no `id` is reported and skipped, and when an `id` repeats the first list is kept and each later one is reported (T-21). A child of a list that is not a `Citation` is reported, and so is any attribute of the block (the schema gives it none) or any attribute of a list other than `id`. The reference is a `Marked` run with the mark `citationlistref` and its `Ref` in `attrs` (T-07). A `Ref` that names no list is not reported.
- **Basis**: A for the content model. C for a dictionary by id, which follows the other stores.
- **Premises**:
  1. A `CitationList` holds `Citation` elements only, and the `Ref` of a `CitationListRef` is the `id` of a list (Defined by `schemaCitations.xsd`).
  2. The guide calls `CitationLists` defunct and no longer used (Defined).
  3. No published document has a `CitationLists` block or a `CitationListRef` (Observed).
- **Necessity**: **Qualified yes.** Only if premise 3 fails. With no occurrence the store carries nothing today. Without it each occurrence would be reported and its citations lost.
- **Sufficiency**: **Qualified yes.** Only if premise 3 holds, because the read path has been exercised on hand-built input only. Every citation the schema allows in a list is kept with all its attributes. A reference to a list that the store lacks is not checked, unlike a note reference (M-12).
- **Evidence**: A hand-built `CitationLists` with one list `l1` of two `Citation` elements reads into two `Citation` runs under `l1` with no drift line, and a `CitationListRef Ref="l1"` in a `Text` reads as a `Marked` run. Neither element occurs in the data.
- **Rating**: Conditional (premise 3).
- **Status**: **Closed.** Keep. The rating is Conditional because premise 3 is Observed.

#### T-43 `DecoratedGroup`, `GroupItem` and `GroupItemRef` are `Tagged` blocks

- **Where**: `blocks:TAGGED_BLOCKS`.
- **Purpose**: Fidelity. A decorated group puts an accolade, usually a brace, round blocks of text in a table. The grouping is held structurally so that the decoration can be generated, and the `Decoration` and `Orientation` say what to draw.
- **The rule**: The three names become `Tagged` blocks (T-14), with their attributes in `attrs`. A `DecoratedGroup` holds its `GroupItem` and `GroupItemRef` children as nested blocks, in order. A `GroupItem` holds blocks, and provisions in a structural walk (T-40). A `GroupItemRef` holds no content: its `Ref` is the `id` of the table cell that holds the other half of the group, and the reference is not checked against the cells.
- **Basis**: A for the names, the attributes and the content model. C for `Tagged`, which the model uses for elements that have no model of their own.
- **Premises**:
  1. A `DecoratedGroup` holds `GroupItem` or `GroupItemRef` children, and its `Orientation` is `leftToRight`, `topToBottom`, `bottomToTop` or `rightToLeft` (Defined by the schema and the guide).
  2. A `GroupItemRef` names a table cell by its `id` (Defined by the guide).
  3. No published document in the data has a `DecoratedGroup`, `GroupItem` or `GroupItemRef` (Observed). The guide's own example is the made version of `nisr/2000/169`, which is not the revised text that the data holds.
- **Necessity**: **Qualified yes.** Only for fidelity of a copy. Without the names the three elements would be fallback blocks that keep the same text and report each occurrence.
- **Sufficiency**: **Qualified yes.** Only if premise 3 holds, because the shape has been exercised on hand-built input only. No text or attribute is lost. A consumer that draws the decoration must read `Decoration` and `Orientation` from `attrs`, and resolve a `GroupItemRef` by walking the cells for the `Cell.id` that it names.
- **Evidence**: The guide's example, a `td` with a `DecoratedGroup Decoration="}" Orientation="leftToRight"` that holds a `GroupItem` with a `P` and a `GroupItemRef Ref="t01001"`, gives a cell whose block is the `Tagged` `DecoratedGroup` with two nested `Tagged` blocks, the second with `Ref` in `attrs`, and no drift line. The `P` is a provision in the group item.
- **Rating**: Conditional (premise 3).
- **Status**: **Closed.** Keep. The rating is Conditional because premise 3 is Observed.

#### T-44 Attributes of a part that has no node of its own are kept in the `attrs` of the node that holds it

- **Where**: `xml:part_attrs`, `blocks:_parse_formula` (`Where`, `equationNumber`), `blocks:_parse_key_list_item` (`Key`), `blocks:_handle_append_text` (`AppendText`), `provisions:_read_fields` (the `Number`, `Title`, `TitleBlock` and `Pnumber` of a provision).
- **Purpose**: Fidelity. The schema gives `Align` to `Where` and `Key`, and the common attributes to `AppendText` and the heading parts. Each part is read into a field or into the node that holds it, so there is no node of its own for an attribute to sit on.
- **The rule**: An attribute of such a part is kept under `Part.name`, in the `attrs` of the node that holds the part: `Where.Align` on the `Formula`, `Key.Align` on the `KeyListItem`, `AppendText.<name>` on the `QuotedAmendment` that the text runs on from, and `Number.lang` or `Title.lang` on the `Provision`. Every attribute of the part is kept, and one that the schema does not allow on it is also reported (an attribute of an `equationNumber` is kept as `equationNumber.<name>` and reported). A quotation with several `AppendText` elements keeps the last value of a name.
- **Basis**: A for the attributes. C for the key, which keeps each attribute distinct and says where it came from.
- **Premises**:
  1. The schema gives `Where` and `Key` `Align` (`inherit`, `left`, `centre`, `right` or `justify`) and the common attributes, `AppendText` the common attributes and `id`, and `equationNumber` none (Defined).
  2. No stored `Where`, `Key` or `AppendText` has an attribute (Observed: 127 `Where`, 27 `Key` and 4,849 `AppendText` elements, none with an attribute).
- **Necessity**: **Yes.** The alternative is to report each attribute as unknown and lose it. A node of its own for each part would cost a class for each, for attributes that no document has.
- **Sufficiency**: **Qualified yes.** Only if premise 2 holds for the part that the key names. The values are copied as written. A consumer that wants `Align` of a `Where` reads it from the `Formula`, and has to know the key.
- **Evidence**: A hand-built `Formula` whose `Where Align="left"` holds a `KeyList` with a `Key Align="centre"` gives `attrs` of `Where.Align` and `Key.Align` and no drift line. An `equationNumber` with an `Align` is reported, as the schema gives it none. A `Para Align="centre"` is a `Tagged` block (T-13).
- **Rating**: Conditional (premise 2).
- **Status**: **Closed.** Keep. The rating is Conditional because premise 2 is Observed.

#### T-45 The attributes of the note and resource blocks and their entries are kept, and a footnote may hold provisions

- **Where**: `annotations:AnnotationParser` (`_find_entries`, `parse_commentary`, `parse_footnotes`, `parse_margin_notes`, `parse_resources`, `_add_resource`, `_parse_internal_version`), with `legislation:Commentary.attrs`, `Footnote.attrs`, `MarginNote.attrs`, `LegislationMetadata.attrs`, `content:Resource.attrs` and `ResourceVersion.attrs`.
- **Purpose**: Fidelity. The schema gives each of the blocks `Commentaries`, `Footnotes`, `MarginNotes`, `Resources`, `ResourceGroup` and `Versions`, and each entry, `id` and the attributes that every element may carry. The text of a footnote has the content model of a `Para`, which allows a `Division`.
- **The rule**: The attributes of a block are checked against `id` and the common attributes, and kept in `LegislationMetadata.attrs` as `Footnotes.lang` and so on. A `ResourceGroup` with an `id` keeps them as `ResourceGroup.<id>.<name>`. The common attributes of a `Commentary`, `Footnote`, `MarginNote`, `Resource` and `ExternalVersion` or `InternalVersion` are kept in its `attrs`, and those of a `BinaryContent` or `XMLcontent` in the version's `attrs` as `BinaryContent.<name>` or `XMLcontent.<name>`. Any other attribute is reported. The content of a `Footnote` is converted as the content of a provision is, so a `Division` in it is a child provision, and `Footnote.content` holds blocks and provisions. The content of a `Commentary` and of a `MarginNote`, which the schema restricts to paragraphs, stays blocks.
- **Basis**: A for the attributes and the content models. C for the keys.
- **Premises**:
  1. The schema gives these elements `id` and the common attributes, and a `FootnoteText` the content model of a `Para` (Defined).
  2. No stored note, resource, block or version has such an attribute, and no footnote holds a `Division` (Observed: the only attributes on the 6,206 `Footnote`, 4,141 `Commentary`, 429 `MarginNote` and 749 `Resource` elements are `id`, `Type`, `Source` and `URI`).
- **Necessity**: **Yes.** Without it each attribute would be reported and lost. The content of a footnote must follow the schema, or a `Division` in it would be a fallback block with a report.
- **Sufficiency**: **Qualified yes.** Only if premise 2 holds, because the paths have been exercised on hand-built input only. The values are copied as written. `ResourceGroup` attributes of a group with no `id` are reported and lost, because no key can distinguish the groups.
- **Evidence**: A hand-built document with `xml:lang` on each block and entry, a `Footnote` whose `FootnoteText` holds a `Para` and a `Division`, and a resource with a `BinaryContent xml:lang` gives no drift line. `LegislationMetadata.attrs` holds `Commentaries.id`, `Commentaries.lang`, `Footnotes.base`, `Footnotes.space`, `MarginNotes.lang`, `Resources.id`, `ResourceGroup.g1.lang` and the rest, the entries hold `lang` in their own `attrs`, and the footnote holds the paragraph and the division. The model reads back from its JSON unchanged.
- **Rating**: Conditional (premise 2).
- **Status**: **Closed.** Keep. The rating is Conditional because premise 2 is Observed.

### Model and identity

The model classes and their supporting modules: extents, the type registry, identifiers, provisions, the legislation object, effects and content nodes. Some fields and methods here have no consumer in `src`. They are the registry fields `legislature`, `category`, `citation`, `is_legislation`, `first_year` and `last_year`, `Provision.walk`, `walk_blocks`, `find` and `is_repealed`, and `Extent.slug` and `applies_to`. Their purpose is the stated intent in `legislation.md` and not a requirement that code exercises.

The entries below describe model shapes and rules that carry a design choice but have no counterpart in the metadata, provision or text areas. Where a parsing rule fills such a shape, the entry names the entry of the other area that holds the rule.

#### D-01 Extent reading: a table of spellings, and all or nothing

*Also covers M-06, T-29 and M-48.*

- **Where**: `extent:Extent.parse` (`_SPELLINGS`, `_PUNCTUATION`), `xml:parse_extent`, and the callers that read `RestrictExtent`, `TerritorialApplication` and the extents of amendments, effects and provision references (`parser:Parser._open`, `provisions:ProvisionParser._read_extent`, `blocks:BlockParser._read_restrictions`, `inline:InlineParser._parse_amendment`, `metadata:MetadataParser._read_extent`, `_read_effects_extent`).
- **Purpose**: Fidelity. Read an extent value as the set of jurisdictions it names, including the spellings that real documents use outside the allowed list. Give an absent or unreadable value as None, so that it is never read as a different set.
- **The rule**: `Extent.parse` strips the text. If the whole text is wrapped in parentheses, they are removed. The text is split on `+` and empty terms are ignored. In each other term the full stops and spaces are removed and the letters are put in capitals. The term is then looked up in a table of five spellings: `E`, `W`, `S`, `NI` and `EW`. `EW` names two regions. If every term is in the table, the result is the union of their regions, and the text as written is kept as `raw`. If any term is not in the table, the result is None, so no part of the value is read. A blank value, a value with no term and a known source error (D-42) also give None. On the two effects extents the letters of "same as affected" are read as a flag before this function is reached (M-37).

  `xml:parse_extent` wraps this. An absent or blank value gives None silently. A known source error gives None silently. Any other value that `Extent.parse` rejects gives None and one drift line that holds the whole text, so the raw text of an unreadable value survives only in the drift report. In the metadata the function reads the root `RestrictExtent` and `TerritorialApplication` and the extents and territorial applications of an effect. An unreadable root `RestrictExtent` gives `Legislation.extent=None`.
- **Basis**: A for the four codes and the `+` join. B for the spellings in the table. C for the all-or-nothing reading, which is a project decision. D for the removal of full stops and spaces inside a term.
- **Premises**:
  1. A legal value is a `+`-joined list drawn from `E`, `W`, `S`, `N.I.` (Defined: the `ExtentType` enumeration in `schemaCommon.xsd`).
  2. `E.U.` is not in the enumeration. The documentation inside `ExtentType` lists it, and the schema change log records its removal in version 2.7 (Defined, and inconsistent).
  3. Off-list values are spelling variants of the four regions, namely `S.`, `E.W.` and `(E+W)` (Observed).
  4. A full stop or a space inside a term carries no meaning (Unverified).
  5. A value with one term outside the table is unreliable as a whole (Unverified, and a project decision).
- **Necessity**: **Yes.** Some tolerance is needed, because a strict lookup would lose `S.`, `E.W.` and `(E+W)`, which occur (premise 3). A table is the least tolerance that covers them. A generic tokeniser would accept spellings that no document has shown.

  The all-or-nothing reading is needed because the source writes text that is not an extent into extent attributes. A partial reading of such text gives a set the source never stated. The letters of "SAME AS AFFECTED" joined by `+` include `E` and `S`, which a partial reader takes as England and Scotland. None is the only result that says nothing false.
- **Sufficiency**: **Qualified yes.** It holds only if premise 4 holds, and premise 5 is a project decision and not a fact. By cases on the terms. A schema-valid value is read exactly, because each term is a code in the table, and `N.I.` becomes `NI` once its full stops are removed. A variant in the table is read exactly. A value with a term outside the table gives None and a report, so a wrong set is never produced. The reading of `E W` as England and Wales depends on premise 4.

  The rule loses a valid unseen variant. `W.E.` names the same set as `E.W.` and is not in the table, so it is reported and read as None. An empty term is dropped, so `E+` reads as `E` and `E++W` as `E+W`. The result for an unreadable value differs by caller (D-43).
- **Evidence**: Synthetic values `E.U.`, `UK`, `E,W`, `England`, `E+W+X` and `W.E.` give None. `(E+W)`, `S.`, `E.W.`, `n.i.`, `N I`, `E W` and `e+w` are read. The sample holds `(E+W)` once (`ukpga/1996/56`) and holds the `S.` and `E.W.` spellings. No `E.U.` or `UK` value occurs. A synthetic root with `RestrictExtent="E+X"` and `TerritorialApplication="E.U."` gives None and one drift line each, with the whole text. A synthetic root extent of the joined letters gives None and no drift line.
- **Rating**: Conditional on premises 3, 4 and 5.
- **Status**: **Closed.** Keep as is. `E.U.` is not read as England and is reported (decision), and `Extent.parse` and docs/working_notes/clml.md (Extent) describe the table. A spelling is added to `_SPELLINGS` when an unseen variant is reported. The rating is Conditional because premise 3 is Observed and premises 4 and 5 are Unverified: an unseen variant may break the rule for full stops and spaces, and the all-or-nothing reading is a policy.

#### D-02 A closed set of four regions

- **Where**: `extent:Region`, `_ORDER`, `Extent.all_regions`.
- **Purpose**: Model invariant. An extent is a set over a fixed alphabet, so applicability can be tested and values compared. The same alphabet gives the "UK" extent.
- **The rule**: `Region` has four members: England, Wales, Scotland, Northern Ireland. England and Wales are separate members. `E.U.` and `UK` are not members. `Extent.all_regions` is the extent of all four, with `raw` set to the canonical string `E+W+S+N.I.`.
- **Basis**: A for the codes and for the meaning of `E+W+S+N.I.`. C for splitting `E+W` into two members.
- **Premises**:
  1. Only these four codes are valid (Defined: `ExtentType`). The documentation inside `ExtentType` adds `E.U.`, which contradicts the enumeration (Defined, inconsistent).
  2. A value such as `E+W` is the union of `E` and `W` (Defined: the guide, "Geographical extent").
  3. `E+W+S+N.I.` is the whole United Kingdom (Defined: the guide, "displays as UK").
  4. No document that the project indexes needs `E.U.` to be represented (Unverified. No sample carries it).
- **Necessity**: **Yes.** A fixed alphabet is the simplest model that supports `applies_to` and a canonical order. Keeping `E` and `W` separate follows the schema's own codes. Merging them into one member would be a second invention.
- **Sufficiency**: **Qualified yes.** It holds only if premise 4 holds. Every schema-valid value has a representation, by premise 1. An `E.U.` value has none, so it is read as None and survives only in the drift report (and in `raw` of a provision's empty extent, D-43). `Extent("E")` and `Extent("E+W")` are different sets, and the guide calls `E` alone a rare value. The model gives no signal when that happens.
- **Rating**: Conditional on premise 4.
- **Status**: **Closed.** Keep as is. `E.U.` is not read as a region and is reported (decision). An `EU` member is a question only if old EU data that carries `E.U.` is found. The rating is Conditional because premise 4 is Unverified: an indexed document may need `E.U.`.

#### D-03 `raw` is part of an extent's identity

- **Where**: `extent:Extent` (fields `regions` and `raw`, `__str__`).
- **Purpose**: Fidelity (keep the source text) and a canonical display form.
- **The rule**: An `Extent` holds the set and the text it was parsed from. The model is frozen, so equality and hash use both fields. `__str__` ignores `raw` and prints the regions in the fixed order England, Wales, Scotland, Northern Ireland.
- **Basis**: C.
- **Premises**:
  1. A consumer comparing extents wants to compare the sets (Unverified).
  2. The same set is never written two ways (Contradicted: `S.` and `S`, and `E.W.` and `E+W`, both occur in the sample).
- **Necessity**: **No.** Keeping `raw` as a field serves fidelity and is the only place an unrecognised spelling survives on a provision (D-43). Making it part of equality and hash is not needed for either purpose, because the guide gives one canonical form for the set.
- **Sufficiency**: **No.** Equality by `raw` is wrong for premise 1. `Extent.parse("E+W") == Extent.parse("W+E")` is false although the regions are equal, and the hashes differ. An extent built as `Extent(regions=...)` with no `raw` is unequal to a parsed one with the same regions. `Extent.all_regions()` equals the parse of `E+W+S+N.I.` only when the text was written in the canonical form. Anything that groups or de-duplicates by extent splits equal extents silently. No such comparison exists in `src` today.
- **Evidence**: Confirmed with a synthetic pair (`E+W` and `W+E`).
- **Rating**: Weak.
- **Status**: **Open.** Excluding `raw` from equality and hash, or comparing `regions` explicitly wherever extents are compared, is not done. The `Extent` docstring does not mention that `raw` takes part in equality.

#### D-04 URL slug

- **Where**: `extent:Extent.slug`, `_SLUGS`.
- **Purpose**: Address the extent-specific variant of a provision as the site does.
- **The rule**: `slug` joins the site's names `england`, `wales`, `scotland` and `ni` of the regions with `+`, in the fixed order. `Extent.parse("N.I.").slug` is `ni` and the slug of all four regions is `england+wales+scotland+ni`.
- **Basis**: C, with the names taken from the site's documentation.
- **Premises**:
  1. The site's URL qualifier names the countries `england`, `wales`, `scotland` and `ni`, and joins several with `+` (Defined: the site's developer documentation of URIs, `/developer/uris`).
  2. A list of countries without `=` selects the versions applicable to those countries, and a `=` before the list selects exactly that extent (Defined: the same page).
  3. A URL without a qualifier refers to the legislation as it extends to all countries (Defined: the same page).
  4. A qualifier that names a country which the provision does not extend to gives a 404 (Defined: the same page).
- **Necessity**: **Qualified yes.** It is needed only if variants are addressed by URL. Nothing in `src` uses `slug`.
- **Sufficiency**: **Qualified no.** It is sufficient only for a consumer that wants the versions applicable to a set of countries and holds a set that is not all four. The names agree with premise 1 for every region, so a one-region or partial slug is a form that the site documents. Two gaps remain. The rule has no `=` form, and by premise 2 a slug without `=` selects the versions applicable to the countries and not the variant of exactly that extent. A provision that extends to `E+W` is therefore addressed by `england+wales`, which also selects versions applicable to a wider set. The slug of all four regions, `england+wales+scotland+ni`, is a qualifier and not the unqualified form that premise 3 gives for "all countries". Whether the site treats the two as the same address is not checked.
- **Evidence**: The saved copy of the site's page `/developer/uris` lists the countries `england wales scotland ni` and gives `.../section/6/england+scotland` and `.../section/6/=england+wales` as examples.
- **Rating**: Weak (looser than its purpose, which is an address for one extent).
- **Status**: **Open.** The `=` form for an exact extent and the unqualified form for all four regions are not added, and `slug` is not removed. The choice of `ni` for Northern Ireland follows the site.

#### D-06 Aliases for the EEC main types

- **Where**: `registry:_MAIN_TYPE_ALIASES`, `type_for_clml`.
- **Purpose**: Map the `EuropeanEconomicCommunity*` forms of main type to the registered codes `eur`, `eudr` and `eudn`.
- **The rule**: Three explicit aliases, consulted before the exact-match lookup of `clml_main_type`.
- **Basis**: B. The schema defines the three values. The mapping to a code is inferred from the type listing.
- **Premises**:
  1. Documents with these main types are served under `eur`, `eudr` and `eudn` respectively (Unverified: no sample carries one).
  2. Nothing needs the distinction between the EEC and the EU forms (Unverified).
- **Necessity**: **Qualified yes.** It is needed only if premise 1 holds. Without the aliases these documents fall under D-41 as unregistered main types.
- **Sufficiency**: **Qualified yes.** It holds only if premise 1 holds. The rule is then sufficient for the three values. `Classification.main_type` keeps the string as written, so the distinction is not lost. The bare `EuropeanEconomicCommunity` and `EuropeanCommission` main types have no alias (D-41).
- **Rating**: Conditional on premise 1.
- **Status**: **Closed.** Keep as is. Premise 1 stays Unverified in the register until an EEC document is fetched and checked, so the rating is Conditional.

#### D-07 A registry `category` beside CLML's `DocumentCategory`

- **Where**: `registry:DocumentType.category` and every row of `_TYPES`. The document's own value is `legislation:Classification.category`.
- **Purpose**: Convenience. Say whether a type is primary, secondary or EU-retained without a document in hand. `docs/legislation.md` classes `nisi` as secondary legislation of the UK Parliament, as legislation.gov.uk does, and treats impact assessments and drafts as not legislation at all.
- **The rule**: Each registry type has a fixed `Category` (primary, secondary or EU-retained) that does not depend on the document. The model holds the document's own `DocumentCategory` separately, and the label of an original version (M-22) follows the document's value. The registry values are the CLML category of the type, with no exception.
- **Basis**: C.
- **Premises**:
  1. A type has one category for all years and documents (Unverified).
  2. The registry's category of a type equals the `DocumentCategory` of every document of that type that has one (Observed: the same premise as in M-20).
  3. For types outside legislation any category is acceptable (Unverified).
- **Necessity**: **Qualified yes.** It is useful only as a lookup by type code that spares the consumer a document, and only if premise 2 holds, because otherwise it gives a second answer. Nothing reads `DocumentType.category`, and the document's `DocumentCategory` is already read and is the one that M-22 uses.
- **Sufficiency**: **Qualified yes.** It holds only if premises 1 and 3 hold. By cases on the type. For a type whose documents carry a category, premise 2 gives one answer from both sources, and `nisi` is secondary in both. A document of a registered type with a category that differs from its type's would give two answers with no drift line (M-20). A type that changed category over time cannot be represented, and premise 1 excludes it without a check. The registry value for `ukia` is secondary, and the one impact assessment in the data has no `DocumentCategory`, so that row is an invention that the field's required type forces. The four draft types are secondary, which matches the nine draft documents in the sample.
- **Evidence**: A comparison of every sample document of a registered type found its `DocumentCategory` equal to the registry's, including the six `nisi` documents (`secondary`). The `ukia` document has no category.
- **Rating**: Conditional (premises 1 and 3).
- **Status**: **Part open.** Kept, with `nisi` as secondary as CLML says, and docs/working_notes/clml.md (Metadata) states the same. Not done: the report of a document whose `DocumentCategory` differs from its type's.

#### D-08 Curated legislature per type

- **Where**: `registry:Legislature` and `DocumentType.legislature`.
- **Purpose**: Scope and convenience. Say which body makes each type.
- **The rule**: One legislature per type code, taken from the table in `docs/legislation.md`. Rows that the table omits are assigned by analogy: `gbppa` to the Parliament of Great Britain, `wdsi` to the Welsh Parliament as `wsi`, the EU types to the EU, and `ukmd`, `ukia` and the drafts to the body of the nearest listed type.
- **Basis**: C, following the user's table.
- **Premises**:
  1. A type is always made by one legislature (Unverified).
  2. The placement by analogy is right for the rows that the table omits (Unverified).
- **Necessity**: **Qualified yes.** It is a convenience, needed only by a consumer that has a type code and no document. No code in `src` reads it.
- **Sufficiency**: **Qualified yes.** It holds only if premises 1 and 2 hold. A type-level value cannot represent a type that changes hands. The table is period-based, so this is a loss of information and not a contradiction. `nisro` is under the Parliament of Northern Ireland, and `nisr` under the Assembly, which are separate types. `nisi` is registered under the UK Parliament, as the table lists it. Eleven rows have no source in the table.
- **Rating**: Conditional on premises 1 and 2.
- **Status**: **Open.** Nothing in the registry says which rows are placed by analogy. Deriving the legislature from type and year where the table gives periods waits for a consumer.

#### D-09 Citation style enumeration

- **Where**: `registry:CitationStyle`, `DocumentType.citation`.
- **Purpose**: Convenience: record how items are cited.
- **The rule**: Six values. `REGNAL_CHAPTER` is regnal year and chapter. `CALENDAR_CHAPTER` is `c. 12`, `asp 4`, `anaw 4` and `c. 10 (N.I.)`. `ROMAN_CHAPTER` is for local acts. `SERIAL_NUMBER` is `S.I.`, `S.S.I.`, `S.R.` and the `nisi` and `wsi` forms. `MEASURE_NUMBER` is `nawm n` and `No. n`. `OTHER` stands for "to be confirmed". `ukpga` is labelled `CALENDAR_CHAPTER`. For the period before 1963 the reader is left to `LegislationId.is_regnal` (D-14).
- **Basis**: C, from the user's table.
- **Premises**:
  1. The listed forms can share a value without loss (Unverified: they differ in prefix and suffix).
  2. `is_regnal` is a reliable signal for "cited by regnal year" (D-14).
- **Necessity**: **No.** Nothing in `src` reads it, the enum cannot reproduce a citation, and the table itself says "TBC" for many types. Removing the field loses nothing that the model can use.
- **Sufficiency**: **No.** The enum cannot reproduce a citation. `wsi` (`S.I. + (W. n)`) and `nisi` (`S.I. + (N.I. n)`) are indistinguishable from `uksi`. `asp 4` and `c. 12` share a value. Nineteen of the 36 rows are `OTHER`, which carries no meaning. For `ukpga` the pairing of the registry value and `is_regnal` is stated in a comment on `_TYPES` and not on the field, and it spans two modules.
- **Rating**: Weak (lossy and mostly unspecified).
- **Status**: **Part open.** The `ukpga` pairing with `is_regnal` is stated in the comment on `_TYPES`. Whether to remove the field until a feature needs it, or to replace it with the citation prefix and suffix as data, is undecided.

#### D-10 Year ranges

- **Where**: `registry:DocumentType.first_year`, `last_year`.
- **Purpose**: Record the span of a type, for validation or for planning feed requests.
- **The rule**: Given only for `ukpga` (1801 to 2026) and `ukia` (2005 to 2027).
- **Basis**: C. The `ukpga` start follows the user's table. The upper bounds are literals.
- **Premises**:
  1. The span is a fixed property of the type (Unverified).
  2. The upper bound stays ahead of the data (Unverified, and false once the calendar passes the literal).
  3. The two spans agree with the type facets of the site's feed (Observed).
- **Necessity**: **No.** Nothing requires it. The table in `docs/legislation.md` gives spans for about a dozen more types (`asp` and `ssi` from 1999, `anaw` 2012 to 2020, `mwa` 2008 to 2011), and these are not encoded, so the choice of which types carry one is arbitrary.
- **Sufficiency**: **No.** As a validity test, `last_year` would reject a `ukpga` of 2027 and a `ukia` of 2028 silently, as soon as the calendar passes the literal. As a statement of the span it is partial.
- **Rating**: Weak.
- **Status**: **Open.** The fields are not removed and not completed from the user's table with open upper bounds as None. The comment on `_TYPES` says only that the span is given where it is known.

#### D-11 `is_legislation`

- **Where**: `registry:DocumentType.is_legislation`.
- **Purpose**: Scope decision. The project indexes legislation, not impact assessments or drafts.
- **The rule**: False for `ukia`, `ukdsi`, `sdsi`, `wdsi` and `nidsr`. True for every other row.
- **Basis**: C, following `docs/legislation.md` ("legislation is law made by the legislatures").
- **Premises**:
  1. A draft instrument is not yet law (Unverified, but true by the meaning of a draft).
  2. An impact assessment is not law (Defined by the schema, which treats it as a document type of its own).
  3. `NorthernIrelandDraftOrderInCouncil` is also a draft and has no row (D-41).
- **Necessity**: **Yes.** A requirement of the scope, which must be recorded somewhere.
- **Sufficiency**: **Qualified yes.** It is correct for the five types it names, and the gap in premise 3 is the exception. A draft type that has no row is rejected as an unregistered type (D-41) and is not classed as non-legislation. No code reads the flag. `LegislationId.parse` accepts every registered type, so a document of a draft type with a `Legislation` root still parses. An impact assessment is refused by `Parser` because its root is not `Legislation`, so the flag is not what keeps it out.
- **Rating**: Conditional on premise 3.
- **Status**: **Closed.** Keep as is. `nidsi` is not registered because its feed answers 404 (docs/feeds.md). If it appears it is registered as a draft type: secondary, UK Parliament, `is_legislation=False` (decision). Impact assessments are out of scope for `Parser` (docs/working_notes/clml.md, Document structure). The rating is Conditional because premise 3 is open: a draft type with no row is covered by D-41.

#### D-14 The form of `year`, `is_regnal` and `calendar_year`

- **Where**: `identity:LegislationId` (`year`, `is_regnal`, `calendar_year`, `_YEAR`), `parser:Parser._read_year`.
- **Purpose**: Tell calendar identifiers from regnal ones and from identifiers with no year, and keep the `/id/` path round-trippable.
- **The rule**: `year` is the path text as it appears: `2018`, or `Geo5/22-23`, or the empty string for an item identified by name (M-44). `is_regnal` is true if the year is not empty and is not four digits. `calendar_year` is the year as an integer when it is four digits, else None.
- **Basis**: C.
- **Premises**:
  1. A year of four digits is a calendar year (Observed: `aosp/1567/12` and `ukla/1996/5` fit).
  2. A non-empty year that is not four digits is a reign with a regnal-year range (follows from the grammar of M-03).
- **Necessity**: **Yes.** The year form is needed for the `/id/` round trip, and `Parser._read_year` reads `year` and `calendar_year`. The distinction also matters for the citation style (D-09).
- **Sufficiency**: **No.** A year that holds a slash cannot be used as a number, so `calendar_year` returns None and callers test it. The rule is exact for the identifiers that M-03 accepts, with one exception. `_YEAR` is `^\d{4}$`, so `\d` also matches digits of other scripts and `$` also matches before a final newline. `ukpga/2018<newline>/12` gives the year `"2018\n"` and is called a calendar year, and `ukpga/٢٠١٨/12` gives the year `٢٠١٨`, which `calendar_year` converts to 2018. The path and the `/id/` URI of such an identity then hold the newline or the foreign digits. The schema allows only ASCII digits. The number pattern of M-03 has the same gap: `ukpga/2018/12<newline>/section/3` gives the number `"12\n"`. The check of the metadata `Year` in `parser` uses `\d{4}` with a full match, which rejects the newline and still accepts non-ASCII digits.
- **Evidence**: Synthetic identifiers with a newline and with Arabic-Indic digits were parsed and gave the results above.
- **Rating**: Weak (the test is looser than the definition).
- **Status**: **Open.** Matching `[0-9]{4}` with a full match, and the same for the number, reign and range patterns, is not done.

#### D-15 URI normalisation

- **Where**: `identity:normalise_uri`, `_SITE`. It is called from `provisions:ProvisionParser._read_uri` and `parser:Parser._check_whole_item`.
- **Purpose**: Give the `IdURI` of a provision one form, so that provision URIs compare equal and `find` can match them.
- **The rule**: Rewrite an `http` or `https` URI with or without `www` to `http://www.legislation.gov.uk`. A URI with no scheme but with the host is also rewritten. Other hosts and a host with a port are left alone. The match is case-insensitive and ends at a `/`, `?`, `#` or the end of the text, so `legislation.gov.uk.example.com` is not rewritten. Nothing is done to the path. Other URI fields (`Link.uri`, `Citation.uri`, the URIs of effects) keep the text as written.
- **Basis**: C for the canonical form. B for the variants.
- **Premises**:
  1. `http://www.legislation.gov.uk` is the form of every `IdURI` (Observed: all 190,591 `IdURI` values in the data).
  2. The variants differ only in scheme and `www` (Observed: 174 `URI` values use `https://www.legislation.gov.uk`).
- **Necessity**: **Qualified yes.** It is needed only if an `IdURI` or a `dc:identifier` can take a variant form. No `IdURI` in the data needs it, so the rule guards against a variant that has not been seen.
- **Sufficiency**: **Qualified yes.** It holds only if premises 1 and 2 hold. The rule is safe for the variants it does not know, because it leaves them as written. It leaves the 174 `https` links alone, which is faithful to the source and does not give one form for links.
- **Rating**: Conditional on premises 1 and 2.
- **Status**: **Part open.** Kept. Whether link and citation URIs should be normalised too is undecided.

#### D-19 Closed enums: unknown values become None or are dropped

- **Where**: `provision:Status`, `registry:Category`, `legislation:DocumentStatus`, `MinorType`, `LaidBefore`, `CommentaryType`, `InForceStatus`, and their readers (`provisions:ProvisionParser._read_status`, `metadata:MetadataParser.parse_classification`, `parse_status`, `annotations:AnnotationParser.parse_commentaries`).
- **Purpose**: Model invariant. A field of a closed type.
- **The rule**: A value that is not in the enum is reported to drift. A status token is dropped from the set. A category, minor type, document status, laid-before body or in-force status becomes None. Two fields keep the text as written, because fidelity needs it. `Classification.main_type` keeps any value, whether or not the registry knows it. `Commentary.raw_type` keeps an unreadable `Type`, and `Commentary.type` is then None. `Table.status` holds the tokens as strings, because `content` cannot import `Status`, and drops unknown tokens as `Provision.status` does.
- **Basis**: A for the members of each enum, which come from the schema. C for the treatment of an unknown value.
- **Premises**:
  1. Documents conform to the enumerations (Defined for the schema, but published data does not strictly satisfy it).
  2. Losing an out-of-list value is acceptable if it is reported (Unverified).
- **Necessity**: **Qualified yes.** It is needed only if closed types are wanted. A string field would keep an unexpected value, which better serves fidelity. The two fields that keep the text show where the project judged fidelity to matter.
- **Sufficiency**: **Qualified yes.** It holds only if premise 1 holds. For conforming values the rule is exact. For others the text survives only in the drift log, except for `main_type` and `raw_type`. A reader of the model alone cannot tell that a status token was dropped. `Classification.category` for the schema's value `unknown` is None. The model has no member for it.
- **Rating**: Conditional on premise 1.
- **Status**: **Closed.** Keep as is. The treatment is documented in `Classification`, in the `parse_classification` docstring and in docs/working_notes/clml.md (Drift). The two fields where a loss would matter keep the raw text. The rating is Conditional because premise 1 is Defined for the schema, but published data does not always conform to it.

#### D-21 The effective extent of a provision, and what `None` means

- **Where**: `provision:Provision.extent` and `extent_explicit`, computed in `provisions:ProvisionParser._read_fields`. The root value is read in `parser:Parser._open`.
- **Purpose**: Fidelity of the extent inheritance rule, and convenience for consumers who want the extent that applies.
- **The rule**: `extent` is the element's own `RestrictExtent` when the attribute is present and non-blank. A value that cannot be read gives an extent with no regions that keeps the text in `raw` (D-43). When the attribute is absent or blank, `extent` is the extent inherited from the parent. A top-level provision inherits the document's `RestrictExtent`. A child inherits from the nearest ancestor whose own value names a region, so an unreadable value is skipped. `extent_explicit` is true when the attribute is present and non-blank, whether or not it is readable. If no ancestor states an extent, `extent` is None. A concurrent variant inherits from the parent of the main provision. A `P` node (P-32) is a provision for this rule. Start and end dates are not inherited. A table's extent is its own `Tabular` value and is not inherited (T-17).
- **Basis**: A for the inheritance (the guide says a fragment that does not specify `RestrictExtent` inherits it from its parent fragment). C for storing the result and the flag together.
- **Premises**:
  1. The nearest ancestor with a value supplies it (Defined: the guide).
  2. A concurrent variant without its own `RestrictExtent` inherits from the parent of the main provision (Unverified).
  3. An absent root extent means "not stated" and not "the whole of the UK" (Unverified. Many roots carry no extent).
- **Necessity**: **Qualified yes.** Storing the effective value is a convenience, because it can be recomputed from the ancestors. The flag is needed if the effective value is stored, because it makes the stored value reversible.
- **Sufficiency**: **Qualified yes.** It holds only if premises 2 and 3 hold. The rule is correct where premise 1 applies. A document with no root extent leaves every provision without its own extent at None, and a consumer could misread that as "all of the UK". Fifty-one of the 132 documents with text in the data have no root `RestrictExtent`, among them 8 `ukpga` and 10 `uksi`, and 49,210 of their provisions have `extent` None. `parse_concurrent` passes the extent of the main provision's parent to a variant. A variant that states no extent of its own therefore takes the parent's extent and not the main provision's own. A provision inside a table cell starts from no extent, so premise 1 does not hold for it. That case is rated under P-33.
- **Rating**: Conditional on premises 2 and 3.
- **Status**: **Part open.** Kept. The meaning of `None` as "not stated anywhere up the tree" is not stated in the `Provision.extent` comment or in docs/working_notes/clml.md.

#### D-22 Boolean flags: absent is false, except where absence carries meaning

- **Where**: `xml:flag`, `provision:Provision.confers_power` and `blanket_amendment`, `content:Amendment` (`correction`, `retain_text`, `prospective`), `effects:InForce` and `Effect`, `legislation:CurrentStatus`, `AssociatedDocument.print_version`, and `metadata:MetadataParser._read_optional_flag`.
- **Purpose**: Model simplicity, with no loss where "not stated" differs from "false".
- **The rule**: `flag` reads `true` and `1` as true, `false` and `0` as false, after trimming spaces, and an absent attribute as false. Any other value is reported to drift and read as false. A few fields use `_read_optional_flag`, which gives None for an absent attribute: `CurrentStatus.uk_amended`, `Effect.requires_welsh_applied`, `InForce.welsh_applied` and `AssociatedDocument.print_version`. For these, None means "not stated" or "not applicable" and false is a stated value.
- **Basis**: A for the lexical forms. C for the default and for the choice of the tri-state fields.
- **Premises**:
  1. The attributes are `xsd:boolean`, whose forms are `true`, `false`, `1` and `0` (Defined).
  2. An absent attribute means false for the plain fields (Unverified: the schema removed its default values).
  3. No consumer needs to tell "stated false" from "absent" for the plain fields (Unverified).
- **Necessity**: **Qualified yes.** The default is a convenience for the plain fields. The tri-state is needed where the source states false and the model must not infer it, as for `UKAmended`.
- **Sufficiency**: **Qualified yes.** It holds only if premises 2 and 3 hold. No information is lost for a flag whose absence and falsity mean the same, which is the premise. For a malformed value the flag is read as false, so a provision that was meant to confer power would drop the flag, with a report.
- **Rating**: Conditional on premises 2 and 3.
- **Status**: **Closed.** Keep as is. The rule is documented in `flag`, `_read_optional_flag` and docs/working_notes/clml.md (Text content). The rating is Conditional because premises 2 and 3 are Unverified: a consumer may need "absent" told from "false".

#### D-26 `is_repealed`: repeal inferred from the content

- **Where**: `provision:Provision.is_repealed`, `_elisions`.
- **Purpose**: Fidelity. Tell a repealed provision from a live one even when the source omits the `Status` attribute.
- **The rule**: A provision is repealed if `status` contains `Repealed`. If it has any other status, it is not repealed, whatever it holds. If its status is empty, it is repealed when all of these hold.
  - Each block of its own content is a `Paragraph`.
  - Each such paragraph holds only elisions, blank text, note references, and `Repeal` markers that do not retain text and that hold only the same.
  - There is at least one elision or one child provision.
  - Every child provision is repealed (D-27).

  Dots in a retained `Repeal`, in an `Addition` or in any other marked run are substance, so the provision is not repealed. A table, list or other block is substance.
- **Basis**: A for the first case. D for the second, because a pattern stands in for knowledge the data does not state.
- **Premises**:
  1. The `Status` attribute is not always present on repealed fragments (Defined: the guide, "Other attributes").
  2. A repealed provision's text is replaced by dots (Observed).
  3. Dots inside a `Repeal` that has no `RetainText` denote repealed text (Defined: the guide, "just dots").
  4. A bare run of dots in a paragraph denotes repealed text and nothing else (Unverified: see T-04, which treats dot leaders).
- **Necessity**: **Yes.** It is needed if premise 1 is to be honoured. Without the second case, a repealed provision with no `Status` would be live. The exclusion of other statuses is needed so that a `Prospective` provision with dots is not called repealed.
- **Sufficiency**: **Qualified yes.** It holds only if premise 4 holds. By cases on the status and the content. `Repealed` is exact. A `Prospective`, `Dead` or `Discarded` provision is never repealed by inference, so the elided text of such a provision is not repealed text. That is a decision, not a consequence of the definitions. With an empty status, the rule is exact for premises 2 to 4. Dots wrapped in a repeal marker count, because of premise 3, and dots in a retained repeal do not, because that text still applies elsewhere. The rule ignores `concurrent`, so a provision repealed for one extent and live for another is reported by whichever variant the caller holds. A provision with a title and number but no content is not repealed on its own. Premise 4 fails for a paragraph made of a leader such as `Name ........`.
- **Evidence**: In `eut/eea-agreement`, 156 `P` nodes whose text is a `Repeal` holding dots, and 4 whose text is bare dots, have an empty status and are reported repealed. `eudr/2006/112` has one with a marker. In `ukpga/2020/17`, four leaf provisions have `Prospective` status and dots-only content, and are not repealed. Synthetic `Dead` and `Discarded` provisions are not repealed.
- **Rating**: Conditional on premise 4.
- **Status**: **Part open.** Kept. The rule that other statuses are never repealed by inference is stated in the `is_repealed` docstring and in docs/working_notes/clml.md. The user's confirmation of that decision is outstanding.

#### D-27 `is_repealed`: the rule for containers

- **Where**: `provision:Provision.is_repealed` (the child clause and the `elided or bool(children)` guard).
- **Purpose**: Treat a provision whose whole content is repealed as repealed.
- **The rule**: A provision with an empty status, no own content other than elisions, and at least one child, is repealed if all its children are repealed.
- **Basis**: D.
- **Premises**:
  1. When every provision under a heading is repealed, the heading is repealed too (Unverified: a Part can keep its heading after its sections are repealed, and the site may still show it).
  2. An empty provision is not repealed (Unverified: a heading with no content is a normal shape).
  3. Concurrent variants need not be considered (Unverified).
- **Necessity**: **Qualified yes.** The clause is needed for a provision whose text sits in `P` children (P-32), because such a provision has no own blocks and would otherwise never be repealed. For a heading above repealed sections it is a convenience that spares the consumer a recursive query.
- **Sufficiency**: **Qualified no.** It is right only if premise 1 holds, and nothing shows that it does. A chapter whose sections are all repealed but whose heading is retained is reported as repealed, and a retained heading with no children is not. The clause is used heavily. Across the 132 documents with text in the data, it marks 589 heading groups, 185 cross-headings, 18 chapters, 10 parts and 9 divisions as repealed with no status in the source. Whether the site shows those headings as repealed is not checked. The rule ignores the variants.
- **Rating**: Weak (an inference about headings that the data does not state).
- **Status**: **Part open.** The `is_repealed` docstring and docs/working_notes/clml.md state the rule. They do not say that a heading kept in the source can count as repealed. Whether to say so, with the meaning "all content repealed", or to remove the container clause and rely on `Status`, is undecided.

#### D-29 `walk`: order and scope

- **Where**: `provision:Provision.walk`, `legislation:Legislation.walk`.
- **Purpose**: Enumerate the provisions of a document in document order.
- **The rule**: Yield a node, then its children, then (if asked) its concurrent variants, each with its own subtree. Only provisions in `Provision.content` are visited. A provision held inside a block is not visited. The blocks that can hold one are `QuotedAmendment.content`, `Tagged.blocks` (the `P` elements of `IntroductoryText`), `Cell.blocks` and `Form.content`.
- **Basis**: C.
- **Premises**:
  1. The variants of a node belong after its subtree (Unverified: the variant's position in the document is in `Versions`, so no document order exists for it).
  2. Quoted provisions are another enactment's text and not part of this document's tree (Defined: the guide says `BlockAmendment` quotes the text of another enactment).
  3. Every provision of this document is a child of a provision (Contradicted: provisions occur in table cells, forms and introductory text, which are blocks).
- **Necessity**: **Yes.** Some enumeration in document order is needed. The placement of variants and the scope are defined by this rule and not by CLML.
- **Sufficiency**: **No.** The exclusion of quoted provisions is right, by premise 2. The exclusion of the others is not, because they belong to this document. In `uksi/2016/362`, `walk` omits 679 provisions that sit in table cells, 520 of them with a URI, and 10 in `Tagged` blocks. A text search over `walk()` misses them, and `find` cannot return them. The placement of variants is arbitrary but stable. The recursion has no depth guard, which is acceptable for the documented depth.
- **Evidence**: The counts come from `uksi/2016/362`, by walking the blocks of each provision.
- **Rating**: Weak (it omits provisions of the document that the model holds).
- **Status**: **Open.** Deferred until worked examples from legislation.gov.uk are reviewed: whether `walk`, `find` and `walk_blocks` reach provisions held inside blocks. docs/working_notes/clml.md (Text content) records the present scope, and the `walk` docstring does not say that quoted provisions are excluded.

#### D-30 `find`: first match, no variants

- **Where**: `provision:Provision.find`, `legislation:Legislation.find`.
- **Purpose**: Look up a provision by URI.
- **The rule**: Return the first provision in `walk(variants=False)` order whose `uri` equals the argument, else None.
- **Basis**: C.
- **Premises**:
  1. A URI identifies one provision (Contradicted: see Sufficiency. The guide says duplicate ids are allowed only inside a `Version`, and variants do share the main provision's URI, which is Observed).
  2. The caller wants the main variant (Unverified).
- **Necessity**: **Qualified yes.** It is a convenience only: `walk` with a filter does the same, and an index built once serves repeated lookups better.
- **Sufficiency**: **No.** The rule gives the first of several when premise 1 fails, and says nothing about the others. Repeated URIs occur in 18 of the 132 documents with text in the data. Treaties with several parts repeat `.../introduction`, `.../body` and `.../signature`. `ssi/2012/320` has the URI `.../schedule/paragraph/1` on three `P1` provisions. `eur/2013/575` repeats `.../article/11/6//a`. The scan covers the tree for each call, so repeated lookups are quadratic. It cannot find a variant, nor a provision in a block (D-29).
- **Evidence**: A count of repeated `uri` values among main-variant provisions of every document in the data that parses and has text.
- **Rating**: Weak.
- **Status**: **Open.** Reporting a repeated URI, returning every match, and building an index for repeated lookups are not done. Reaching provisions held in blocks is deferred until worked examples from legislation.gov.uk are reviewed (D-29).

#### D-31 The block-or-provision discriminator

- **Where**: `provision:_content_tag`, `Content`, `ProvisionKind.PARAGRAPH`, and the `model_rebuild` calls at the end of `provision`.
- **Purpose**: Let one list hold blocks and provisions in document order, and still validate when loaded from stored data.
- **The rule**: An item is a provision if its `kind` is a `ProvisionKind` value, and a block otherwise. The value of `ProvisionKind.PARAGRAPH` is `unnumbered_paragraph`, so that it differs from the `kind` of the `Paragraph` block. The models that hold `Content` are rebuilt once `Provision` exists.
- **Basis**: C.
- **Premises**:
  1. No block `kind` equals a `ProvisionKind` value (Defined by the current literals: `paragraph`, `list`, `table`, `image`, `figure`, `included_document`, `form`, `key_list`, `formula`, `tagged`, `fallback_block` and `quoted_amendment`).
  2. An item with no `kind` is a block, and fails validation there (Defined by the code).
- **Necessity**: **Yes.** It is needed given the one-list design. The alternative is two lists, which loses the position of text that follows child provisions.
- **Sufficiency**: **Qualified yes.** It holds only while premise 1 holds, and nothing enforces it. The present sets are disjoint, which a script confirms. A new block `kind` of `body`, `part` or `other`, or a new provision kind of `table` or `list`, would silently route items to the wrong class. A model that holds `Content` and is missing from the rebuild list fails on first use.
- **Rating**: Conditional on premise 1.
- **Status**: **Part open.** Kept, and the `_content_tag` docstring states the rule. The import-time assertion that the two sets are disjoint is not present.

#### D-34 Metadata consolidation and the `OTHER` fallback

- **Where**: `legislation:Related`, `Relation`, `AssociatedDocument`, `AssociatedKind`, `AttachedTo`, `Dates`, `CurrentStatus`, and `metadata:MetadataParser.parse_related`, `parse_associated`, `parse_current_status`.
- **Purpose**: One shape for several CLML lists, and a place for unlisted kinds.
- **The rule**: `Supersedes`, `SupersededBy` and the two correction links are one `Related` class with a `Relation` member. The document lists (`Notes`, `CorrectionSlips`, `Alternatives`, `ImpactAssessments` and so on) are one `AssociatedDocument` class with a `kind`. `attached_to` says whether the document accompanies the item or its explanatory note. The `OTHER` kind holds `OtherDocuments` and any list under an unfamiliar name whose entries all have a `URI`. `Dates` has one field per CLML date element. `DocumentCurrentStatus` is a `CurrentStatus` record on `LegislationMetadata`, with a tri-state `uk_amended` (D-22) and an `InForceStatus`. It is not held on `EUMetadata`.
- **Basis**: C. The kind names come from the element names (A).
- **Premises**:
  1. The CLML element name determines the kind (Defined by the metadata schema).
  2. Documents attached to the explanatory note are told apart by their position under `Notes` (Observed).
  3. An unlisted kind can safely be called `OTHER` (Unverified).
  4. `DocumentCurrentStatus` is allowed in both primary and EU metadata (Defined: the schema).
- **Necessity**: **Yes.** The consolidation loses nothing as long as `kind` is set. The record on `LegislationMetadata` is needed because the schema allows the element outside EU metadata.
- **Sufficiency**: **Qualified yes.** It holds only if premise 3 holds. An element that is not listed becomes `OTHER`, and its name is kept only in the drift report. A later new kind therefore cannot be told apart from a document in `OtherDocuments` by reading the model. `Notes` is called "explanatory note", which is the guide's reading and also covers memoranda.
- **Rating**: Conditional on premise 3.
- **Status**: **Part open.** Kept. The element name of an `OTHER` document is not preserved on `AssociatedDocument`, and the placement of `CurrentStatus` on `LegislationMetadata`, chosen to cover primary and EU documents, awaits confirmation.

#### D-37 Generic marks, merged links and merged citations

- **Where**: `content:Marked`, `Link`, `Citation`, and `inline:_MARKS`, `InlineParser._parse_marked`, `_parse_citation`, `_parse_citation_sub_ref`, `_parse_internal_link`, `_parse_external_link`.
- **Purpose**: Keep the inline vocabulary small, without dropping an attribute.
- **The rule**: `Marked.mark` is the lower-cased element name, for each of fourteen names. They cover emphasis, strong, terms and acronyms, and also `InlineAmendment` and `InlineExtract`. `Link` covers both an internal link (`uri` from `IdURI`, or `ref`) and an external link (`uri` from `URI`). `Citation` covers `Citation` and `CitationSubRef`, told apart by `citation_ref`. Attributes that have no field are kept in `attrs` as written, and those the schema does not define for the element are also reported.
- **Basis**: C.
- **Premises**:
  1. The fourteen mark names are distinct once lower-cased (Defined by the list).
  2. A consumer needs no distinction between presentational and semantic marks beyond the name (Unverified).
  3. A `CitationSubRef` always has a `CitationRef` (Unverified: the guide's first example has none).
- **Necessity**: **Qualified yes.** Some generic shape is needed to keep the vocabulary small. A closed vocabulary of mark names would be stricter and would also serve.
- **Sufficiency**: **Qualified yes.** It holds only if premise 3 holds. The name is kept, so nothing is lost for marks. A sub-reference with no `CitationRef` has the same fields as a `Citation` that cites a provision (`SectionRef`). A consumer cannot tell them apart. An internal and an external link are told apart only by `ref` or by `attrs`. Quoted-text marks and plain emphasis share the type `Marked`.
- **Rating**: Conditional on premise 3.
- **Status**: **Part open.** Kept. The field that says whether a `Citation` run came from a sub-reference is not added.

#### D-39 Shape of an `Amendment` run

- **Where**: `content:Amendment`, `inline:InlineParser._parse_amendment`.
- **Purpose**: Keep applied amendments in the text, with their commentary and extent.
- **The rule**: `Addition`, `Substitution` and `Repeal` elements become one class with a three-valued `change`. The attributes `ChangeId`, `CommentaryRef`, `SubstitutionRef` and `Extent` are fields. `Correction`, `RetainText` and `Prospective` are booleans that default to false (D-22). The remaining attributes, including `Status` and `Mark`, are kept in `attrs`. An unreadable `Extent` is None (D-43). A `Repeal` that holds only dots is not a special kind.
- **Basis**: A for the elements and attributes. C for the single class and the boolean defaults.
- **Premises**:
  1. A `Repeal` with `RetainText` keeps real text (Observed).
  2. A `Repeal` without `RetainText` holds only dots (Defined: the guide, "just dots").
  3. `SubstitutionRef` names the `ChangeId` of the addition that replaces the repeal (Defined: the guide).
  4. Absent booleans mean false (D-22).
- **Necessity**: **Qualified yes.** A single class is a choice, and three classes would also meet the purpose. Some run type that keeps the change, commentary and extent is needed.
- **Sufficiency**: **Qualified yes.** It holds only if premises 1 to 3 hold. The model does not say whether the text of a `Repeal` is repealed or retained, except through `retain_text`, so a consumer who concatenates runs must read that flag. A retained repeal beside its replacing addition keeps both runs. A plain reading of the runs gives both texts. The only place that chooses one is the number of a provision, which takes the retained repeal's text (P-24). Choosing for body text is undecided.
- **Rating**: Conditional on premises 1 and 2.
- **Status**: **Part open.** docs/working_notes/clml.md (Text content) says that a plain reading of the runs gives both texts. Which text to use for body text is undecided.

#### D-41 The registry is a closed list, and an identity needs a registered type

*Also covers M-45.*

- **Where**: `registry:_TYPES`, `REGISTRY`, `_MAIN_TYPE_ALIASES`, `get_type`, `type_for_clml`, and `identity:LegislationId.parse`.
- **Purpose**: Know every type of document the site serves, and refuse paths that are not items.
- **The rule**: The registry has 36 rows. A code and long name come from the type facets of the site's `/all/data.feed`, or from the table on `/developer/uris`. Two rows, `gbppa` and `wdsi`, are in the table and have a feed route that answers with an empty feed, and no items. `nidsi` is in the table but its feed answers 404, so it has no row. `LegislationId.parse` requires the first path segment to be a registered code, so an unregistered code is rejected and `Parser` raises `ValueError`. So is a path that names a part of an item. `ukia` is registered, and `Parser` refuses an impact assessment because its root is not `Legislation` (D-11). `type_for_clml` matches the main type exactly after the three aliases (D-06). A main type that is not registered is reported to drift and kept as written in `Classification.main_type`.
- **Basis**: B for the rows, which follow the site's listing. C for closing the list, which the project kept so that a new type needs an explicit row.
- **Premises**:
  1. The site's type table lists every code that its URI scheme supports (Unverified as complete).
  2. A feed that answers 200 with zero results marks a routable code, and one that answers 404 does not (Observed, with an invented code as the control).
  3. Main types in the schema that the table lacks are not served (Unverified).
  4. A path whose first segment is not a type is not an item (Observed: `effect/key-...` and `changes/...` are ids of other resources).
- **Necessity**: **Yes.** It is needed to refuse non-item paths such as `changes/2018/12`, and to give each type its scope flags. A list that accepted any lower-case code would accept those paths.
- **Sufficiency**: **Qualified yes.** It holds only if premises 1 and 3 hold. Eleven of the 50 main types in the schema enumeration are not registered: `UnitedKingdomPrivateAct`, `NorthernIrelandDraftOrderInCouncil`, four `EuropeanUnion*` forms, `EuropeanEconomicCommunity`, `EuropeanCommission` and three `*Local` forms. A document of such a type is rejected by the identity check whenever its `IdURI` names a code that has no row. The class of failure is loud, a whole document refused, and not silent. The data holds five `eud/...` references, `eud/2002/529`, `eud/2004/279`, `eud/2006/61`, `eud/2010/681` and `eud/2012/0134`. They are cross-references and not documents, and the identity grammar refuses them. A document of that type would be rejected. The reading of `main_type` that keeps unregistered values applies only when the code is registered.
- **Evidence**: A script compared the enumeration of `DocumentMainType` in `schemaCommon.xsd` with the registry. `xxxx/2018/1` and `effect/key-019d...` raise `ValueError`, with a message that names the identifier.
- **Rating**: Conditional on premises 1 and 3.
- **Status**: **Closed.** Keep as is. `nidsi` is registered as a draft type (secondary, UK Parliament, `is_legislation=False`) if a feed or document of it appears (decision). A row for another unregistered main type is added when the site serves one. docs/working_notes/clml.md (Document structure) and docs/feeds.md describe the list. The rating is Conditional because premises 1 and 3 are Unverified: the site's table may be incomplete, and a main type that the table lacks may be served.

#### D-42 A table of known source errors in extents

*Also covers M-48 (the table of known source errors).*

- **Where**: `extent:_SOURCE_ERRORS`, `is_source_error`, `xml:parse_extent`.
- **Purpose**: Keep a text that is known to recur as a source mistake out of the drift report, since the report is meant to show new problems.
- **The rule**: A frozenset of exact texts, matched after stripping. Each is read as no extent and is not reported. The table holds one text, the letters of "SAME AS AFFECTED" joined by `+`. The reader of effects extents also recognises that sentence by its letters alone and turns it into a flag, before `parse_extent` is called (M-37).
- **Basis**: B for the text. C for an explicit list over a pattern.
- **Premises**:
  1. The listed text recurs in published data (Observed: 2,447 values in 34 files, all on `AffectedEffectsExtent` and `AffectingEffectsExtent`).
  2. The list of known errors is complete (Unverified. It grows by hand).
- **Necessity**: **Qualified yes.** It is needed only to suppress the drift line, because the all-or-nothing reading (D-01) already gives None for the text, since its letters are not regions. On the data, both attributes that carry the text are read by the effects rule first, so the table is reached by no observed value. It serves the same text on any other extent attribute.
- **Sufficiency**: **Qualified yes.** It holds only if premise 2 holds. An exact match covers one spelling. A variant in case or spacing on an extent attribute other than the two effects ones is reported as an unreadable value, which is a safe result. A known error on a provision attribute gives an empty explicit extent with no report (D-43).
- **Rating**: Conditional on premise 2.
- **Status**: **Part open.** The table is kept and documented in `extent.py` and docs/working_notes/clml.md (Extent). A manual override of source errors, keyed by the item and the text, is wanted later and is a scraper concern. It is not built, and the table would then belong to scraper configuration.

#### D-43 What an unreadable extent becomes, by field

- **Where**: `provisions:ProvisionParser._read_extent`, `blocks:BlockParser._read_restrictions`, `parser:Parser._open`, `metadata:MetadataParser._read_extent`, `inline:InlineParser._parse_amendment`.
- **Purpose**: Keep an extent that is stated but unreadable from being mistaken for an extent that is not stated.
- **The rule**: A provision's `RestrictExtent` or `TerritorialApplication` that is present, non-blank and unreadable becomes `Extent(regions=frozenset(), raw=text)`, with `extent_explicit` true. Its children inherit from the nearest ancestor that names a region (D-21). Every other field gives None for an unreadable value, and one drift line holds the whole text. The fields are the root extent and territorial application, `Amendment.extent`, the extents of effects and of provision references, and the extent and territorial application of a `Table`. A known source error (D-42) gives no report in any of them.
- **Basis**: C.
- **Premises**:
  1. An unreadable value is rare (Observed: none occurs in the 238 documents).
  2. A consumer reads `extent_explicit` or the drift report to tell an unreadable value from an absent one (Unverified).
- **Necessity**: **Qualified yes.** Some way to tell a stated but unreadable value from an absent one is needed. Keeping the text on provisions is a fidelity choice, and None everywhere would also meet the purpose, at the price of losing the text.
- **Sufficiency**: **No.** The representation differs by field. On a provision, the result has no regions, so `applies_to` is false for every region, and a consumer reads "extends nowhere" for a value the source stated. The children of that provision get another extent, so parent and child disagree. A table and an effect give None, which a consumer reads as "not stated". A known source error on a provision attribute gives the empty explicit extent with no report at all. Only the provision keeps `raw`.
- **Evidence**: A synthetic `Pblock RestrictExtent="E.U."` under `Body E+W` gives `Extent([], 'E.U.')` with `extent_explicit` true and one drift line. The same `Pblock` with the source-error text gives the same extent and no drift line.
- **Rating**: Weak.
- **Status**: **Open.** Undecided between None everywhere with the text held in a separate field, and an empty extent everywhere with `raw`. Reporting a known source error on a provision attribute is not built. docs/working_notes/clml.md (Extent) describes the present behaviour.

#### D-46 Math runs, formulae and key lists

- **Where**: `content:Math`, `Formula`, `KeyList`, `KeyListItem`, and `inline:InlineParser._parse_math`, `blocks:BlockParser._parse_formula`, `_parse_key_list`.
- **Purpose**: Hold a formula without interpreting its mathematics, and keep the amendments that wrap it.
- **The rule**: A MathML `math` element is a `Math` run. Its `xml` field holds the element serialised, with its namespace declared, and its `children` field holds the text of its tokens, joined by spaces, in one `Text` run. Nothing inside `math` is interpreted or reported. A `Formula` block holds `runs`, which are the `Math` runs and the `Addition`, `Substitution` and `Repeal` runs that wrap them. It holds `equation_number` and `where` (the legend, as blocks) and `alt_version_refs`, the ids of the versions that hold other forms of the formula. A `KeyList` holds `KeyListItem` entries of a key and a definition.
- **Basis**: A for the content models. C for keeping the MathML as text inside typed runs.
- **Premises**:
  1. The content models of `Formula`, `Where` and `KeyList` are as the schema gives (Defined).
  2. MathML needs no interpretation by the model (Defined by scope).
  3. A `Formula` occurs in block position (Observed: all 185).
  4. The token text of a `Math` run is an adequate text for search and for code that walks runs (Unverified. It reads `x y` for a fraction of `x` over `y`).
- **Necessity**: **Yes.** The data wraps the math in amendment elements (130 `Addition` and 4 `Substitution`), so a single string field would lose the commentary reference and change id. The `children` text is needed so that code that walks `children` of every run treats a `Math` run like the others.
- **Sufficiency**: **Qualified yes.** It holds only if premise 4 holds. The XML is complete, so nothing is lost. The token text drops the structure of the expression, so it is not a reading of the formula. It is derived data and nothing enforces that it agrees with `xml`. The ids in `alt_version_refs` point at `Version` elements of class `graphic` or `text`. The model does not hold those versions, so the ids do not resolve, by decision (T-36).
- **Rating**: Conditional on premise 4.
- **Status**: **Closed.** Kept, and documented in docs/working_notes/clml.md (Images, forms and formulae). The alternative versions of a formula are not kept, by decision (T-36). Premise 4 stays Unverified.

#### D-51 The drift collector

- **Where**: `drift:Drift`, and its use by every converter.
- **Purpose**: Make every case of unfamiliar content visible without stopping conversion.
- **The rule**: `Drift` has one method for each kind of report: unknown element, unknown attribute, unreadable value, alternative texts, duplicate id and dangling reference. Each builds a description, which includes the values involved. The first occurrence of a description is logged as a warning. Every occurrence is counted by description in `counts`, and `summary` returns the counts. Nothing is raised. One `Drift` can serve several documents, and then its counts accumulate over all of them.
- **Basis**: C, a project decision: schema and data drift is a logged warning and never a failure. The whole-document refusals (M-01) are the exception.
- **Premises**:
  1. The number of distinct descriptions is small (Unverified. Descriptions hold values, such as the text of an unreadable extent).
  2. A description needs no document identity (Unverified for a shared collector).
- **Necessity**: **Yes.** A single collector with deduplicated logging keeps the log readable over a run of many documents. Raising would turn a recoverable difference into a lost document.
- **Sufficiency**: **Qualified yes.** It holds only if premises 1 and 2 hold. A description that includes a value gives one counter key for each distinct value, so the counts grow with the variety of bad values in a run. A shared collector logs an identical problem in a second document only as a count. The description names no document, so a drift line cannot be attributed to its source unless a collector is used for one document at a time.
- **Rating**: Conditional on premises 1 and 2.
- **Status**: **Part open.** Kept, and the `Drift` and `Parser` docstrings say that a collector can be shared and that its counts accumulate. The guidance to use one collector for each document where attribution matters, and to merge the counts afterwards, is not stated.

#### D-52 Attributes that every element may have are kept in `attrs`

- **Where**: `xml:COMMON_ATTRIBUTES`, `xml:build_node`, and the `attrs` field of the model nodes `Paragraph`, `ListItem`, `ListBlock`, `Figure`, `IncludedDocument`, `Form`, `KeyListItem`, `Image`, `NoteRef`, `QuotedAmendment`, `Provision`, `Commentary`, `Footnote`, `MarginNote`, `Resource` and `ResourceVersion`.
- **Purpose**: Fidelity and a uniform rule. The schema gives every element `xml:lang`, `xml:space`, `xml:base` and `AltVersionRefs`, beside `id`. A handler should not need to list them, and none should be reported or lost.
- **The rule**: `COMMON_ATTRIBUTES` holds the four names by local name. When `build_node` builds a node that has an `attrs` field and does not keep every leftover attribute, it moves the common attributes, and `id` when the node has no `id` field, from the leftover attributes into `attrs` with no report. A node with no `attrs` field reports them as it reports any other. The same names are accepted on the structural elements (P-12), the wrappers (T-13), the tables (T-17), the blocks and entries of the notes (T-45) and the heading parts (T-44).
- **Basis**: A for the names. C for one dictionary of strings on a node, and not a field for each.
- **Premises**:
  1. The schema gives every element these attributes (`CommonAttributes` and `CommonSubAttributes` in `schemaLegislationCommonAttributes.xsd`) (Defined).
  2. An unqualified `lang` and `xml:lang` need not be told apart (Unverified: T-23 says that `attrs()` drops the prefix).
  3. A value kept as a string loses no meaning (Defined by scope: the model does not interpret them).
- **Necessity**: **Yes.** Without the rule every element that carries one would be reported and the value lost. A field on each node would cost one on every node for attributes that few documents have.
- **Sufficiency**: **Qualified yes.** Only if premise 2 holds. `xml:lang` and an unqualified `lang` on one element would collide in the dictionary. A node with no `attrs` field reports the attribute and loses it, which is the case for a few model nodes that no document gives one.
- **Evidence**: In the data `xml:lang` is on `Abbreviation`, `Span`, `Acronym` and six `ExplanatoryNotes`, `xml:space` on one `Substitution`, and `AltVersionRefs` on `Formula`, `Span`, `P1`, `P1group`, `Schedule`, `ExplanatoryNotes` and `Body`. A schema sweep added each attribute and child that the schema allows to an element of each name found in the data. Of 3,589 additions, 24 are reported, and each is an artefact of the sweep: an `AppendText` with no quotation before it, an `id` on a wrapper that has no paragraph to take it, a second `Key` or `ListItem` in a key list item, and elements of another namespace whose names the schema shares. A second sweep added each attribute that the schema defines, with a value, to the same elements, and looked for the value in the model or a report. The only attributes that were neither kept nor reported are those accepted and not kept on purpose (P-11, M-04, T-13), `xml:lang` on the root (M-04), `AltVersionRefs` on `Schedules` (P-08) and the attributes of a `Version` (M-12).
- **Rating**: Conditional (premise 2).
- **Status**: **Closed.** Keep. The rating is Conditional because premise 2 is Unverified.

### PDF fallback

The conversion of a PDF into the body of an item (`src/model/legislation/pdf`), used when CLML holds metadata only. The metadata always comes from CLML. Everything here infers structure from layout, so each rule is a heuristic (basis D) unless it says otherwise. The sample was 46 PDFs of PDF-only items from the larger CLML sample (15 with no text layer, 31 with one) and, for ground truth, three items that have both a CLML body and a print PDF: the P1 numbers of the CLML are the reference. Ratings are against that sample.

#### F-01 Route: text layer or vision model

- **Where**: `route:choose_route`, `route:TranscriptionPolicy`.
- **Purpose**: Decide how a PDF is read, with how readily a vision model is used set by the transcription policy.
- **The rule**: The first 3 pages are probed. Fewer than 100 characters means vision. If less than half of the non-trivial words of the CLML title are on the first two pages, vision. Under `ALL_SCANNED`, any probed page that is scanned (F-02) also means vision. Otherwise the text layer is read. `ONLY_UNUSABLE_TEXT` is the same without the scan test.
- **Basis**: C for the policy, D for the thresholds.
- **Premises**: The title of the item is printed on its first pages (Observed: the share was 0.79 to 1.00 on every PDF with a text layer, and 0.00 on the 15 with none).
- **Evidence**: Over the sample, `ONLY_UNUSABLE_TEXT` sends 15 PDFs to the model and `ALL_SCANNED` 39. The title test says nothing about recognition noise: the 1764 `apgb` PDFs score 0.79 and 0.91 with long-s errors in the body ("fhail" for "shall").
- **Rating**: Conditional (title premise).
- **Status**: **Open.** Noise is not measured, and a document whose later pages are scans is not detected.

#### F-02 A scanned page

- **Where**: `extract:_read_page`, `extract:_SCAN_COVERAGE`.
- **Purpose**: Tell a page whose text is a recognition layer over a picture, and so liable to errors, from a typeset one. It sets `Source.ocr_layer` and, under `ALL_SCANNED`, the route.
- **The rule**: A page is scanned if the areas of its images add up to at least 70% of the page.
- **Basis**: D. The images stand in for what is wanted, which is whether the text is recognised.
- **Premises**:
  1. A page that is a picture carries recognised text (Unverified).
  2. Images that tile a page add up (Observed: the 1988 and 1989 EU PDFs store each page as four strips of 17% to 28%, together 99% to 101%).
- **Evidence**: Typeset PDFs (2013 to 2023 `ukmo`, `ssi`, `wsi`, `ukmd`) have no images. Every PDF with a recognition layer has its pages covered. A typeset page with a full-page background image would be read as scanned, and overlapping images are counted twice.
- **Rating**: Conditional (premise 1).
- **Status**: **Open.** A test on the text itself (invisible text) is not investigated.

#### F-03 Which source is kept

- **Where**: `legislation:SourceKind.rank`, `legislation:SourceKind.supersedes`.
- **Purpose**: Make a change of policy upgrade results without a later change back undoing them.
- **The rule**: CLML ranks above a vision transcription, which ranks above a text layer. A body replaces one of equal or lower rank, and never a higher one.
- **Basis**: C.
- **Rating**: Sound.
- **Status**: **Closed.** The transcribe stage keeps a transcript that a later policy would not have made (`scraper.legislation.transcribe`).

#### F-04 Lines from characters

- **Where**: `extract:read_pages`, `extract:_rows`, `extract:_segments`, `extract:_right_edge`.
- **Purpose**: Lines with positions, in which margin notes, columns and table cells stay apart from running text.
- **The rule**: pdfminer's layout analysis is not used. Characters whose centres are within 0.4 em of a baseline form a row (the em is that of the row's largest character so far, so that a superscript such as the `th` of `7th`, set higher and smaller, stays in its row), kept in the PDF's drawing order. A row is cut into segments at a gap of 1.25 em or more, at a step back of more than 1 em, and at the right edge of a justified page (the commonest right edge of rows of 30 or more characters, if at least 4 rows and 20% of them end there). A gap above 0.15 em is a space. The segments of a line are then sorted by their left edge. A page whose content stream cannot be decoded is a page with no text, and a warning names it; the other pages are still read.
- **Basis**: D.
- **Premises**:
  1. Drawing order is reading order within a segment of a recognition layer (Observed: sorting a row by x moved a hanging label `(4)` into the middle of its line in `nisi/1987/2203`).
  2. Between the segments of a line, left to right is reading order (Observed in the Official Journal and table scans of a 231-item sample, where a label or running header is drawn after the text it precedes; contradicted on old Act scans, see Status).
  3. Gaps inside a line are below 0.75 em and gaps between columns above 1.5 em (Observed in eight PDFs from 1929 to 2021, except that tabular pages have many wide gaps).
- **Evidence**: In a 1931 Act a margin note starts 0.6 em from the body's right edge, so only the right-edge cut separates it. pdfminer's own analysis split the words of a 1989 EU instrument into separate lines. Its layout analysis, which runs unless the page aggregator is used directly, breaks ties between text boxes by memory address, so the same PDF read twice could give different text (2% of the sampled items). In `eur/2001/2031`, 14 of 944 pages have an LZW content stream that pdfminer cannot decode (`list index out of range`), and pdfium renders them blank; reading the item failed until those pages were read as pages with no text.
- **Rating**: Conditional.
- **Status**: **Open.** The constants are tuned on a small sample. Two-column pages (EU Official Journal before 1990) come out interleaved line by line, and a right-column `Article N` is found only if it is the first segment of its row. On old Act scans a row can hold the end of one printed line and the start of the next; sorting by left edge then swaps words (about 2.7% of lines in the sampled older UK items, for example `ukpga/Geo3/42/48`). A reader that works column by column would remove both.

#### F-05 Page furniture and footnotes

- **Where**: `layout:_strip_furniture`, `furniture:repeats`, `layout:_take_footnotes`, `transcript:_without_furniture`.
- **Purpose**: Keep running headers, footers, page numbers and footnotes out of the text of provisions.
- **The rule**: In the top 12% and bottom 10% of a page, a segment is dropped if it is a page number (up to five digits or roman letters) or if its letters match a segment in the same zone of a page within 4 pages by a ratio of 0.8, or if it is the running head or foot of a page of the Official Journal (made only of `EN`, an issue and page such as `L 225/13`, a date and the name of the Journal, which differ on every page and have too few letters to match). A segment or block of more than 600 letters is never furniture, and is not compared. A segment that opens with a paragraph label (`27. That length`) is not furniture because it repeats: the comparison ignores digits, so the first row of a table that has a numbered row at the top of every page matched the one before. On a typeset page, lines in the lower 40% set below 0.85 of the body font size, from one that starts `(a)` on, are footnotes. Footnotes are kept, as `Legislation.footnotes`. In a transcript (F-10) the first and last blocks of a page are the zones, and are tested in the same way; a block is kept whatever it matches if it is a table, a margin note, a footnote, a numbered paragraph, or a part, chapter or schedule heading (`SCHEDULE 2` has the letters of `SCHEDULE 4`).
- **Basis**: D.
- **Premises**:
  1. Furniture repeats within 4 pages (Observed: odd and even pages alternate).
  2. A footnote is set smaller than the body (Observed: 8 pt against 10.6 pt in typeset SIs). This does not hold for a scan, whose font size is constant.
  3. A running header or footer is short (Observed: the longest block dropped as furniture in a sample of 140 PDF items, ukppa, ukpga, uksi, nisro, ukla, ssi and apgb, had 396 letters).
- **Evidence**: A running header on the first page of a 1931 Act stays when recognition errors differ between pages (`1 Oo J.` for `1931.`). Footnotes at the foot of scanned pages stay in the body text. A vision model told to leave out the running header copied it onto about half the pages of `nisi/1987/2203` (`THE ADOPTION (NI) ORDER 1987`, also written `(N)` and `(N.I.)`) at every effort level; the repeat test drops 7 to 11 blocks and they are all copies of the header. Without the exemption for part, chapter and schedule headings it also dropped `SCHEDULE 2` and `SCHEDULE 4`. Without the 600-letter limit, sections in the same form on nearby pages were dropped as furniture: sections 3 and 4 of `ukppa/Will4/4-5/32` (on the Surrey and Cornwall estates, 1,937 and 2,251 letters) and 764 to 3,542 letter blocks of `ukppa/Will4/4-5/19` and `ukppa/Will4and1Vict/7/35`; and the comparison of such blocks took up to 31 s an item (309 s for the 140-item sample, 9 s with the limit).
- **Rating**: Weak for scans, Conditional for typeset PDFs.
- **Status**: **Open.**

#### F-06 Margin notes

- **Where**: `layout:_split_margins`, `layout:_column`, `layout:_note_blocks`.
- **Purpose**: Take the notes in the margin out of the text, and use them as the titles of the sections they stand beside.
- **The rule**: The body column is read from lines of one segment of 40 or more characters: its left edge is the commonest left edge (if the rows of a table start their second column there and six or more lines start further left, the commonest of those instead: a page of definitions in a second column can have as many lines there as the body has at its own edge), its right edge the 85th percentile. A segment wholly outside it by 3 points and shorter than 40 characters is a margin note. Consecutive lines are one note. It becomes a heading chunk before the first paragraph that starts within 8 points of its top, and a heading before a level-1 provision is that provision's title (F-09).
- **Basis**: D.
- **Premises**: A margin note is the heading of the section beside it (Observed: 1931 Acts, 1929 regulations).
- **Evidence**: Titles attach correctly in `ukpga/Geo5/21-22/35`. In `ukpga/1963/46` the notes sit inside the column, are interleaved into the text, and the first section's number was lost.
- **Rating**: Weak where notes lie inside the column.
- **Status**: **Open.**

#### F-07 Paragraphs and tables

- **Where**: `layout:_gather`, `layout:_table_rows`, `layout:_continues`.
- **Purpose**: Paragraph breaks, and tables that are not read as running text.
- **The rule**: A paragraph starts at a line that begins with a label (F-08), after a table, or after a line that ends 1.5 em or more short of the right edge when the next line is indented by 0.5 em or set off by 1.3 line pitches. The first paragraph of a page continues the last of the one before unless it is indented, starts with a label, or the last ends in `.`, `;` or `:`. A line of several segments is a table row if a line within 4 lines has segments at the same x positions in two columns (to within a bin of 3 points); other lines of several segments are joined as text, as is a line of two segments whose first is a bare label (`1.`) and whose second is 40 or more characters (a paragraph whose label stands apart from its text, which has the columns of a table row when the paragraphs next to it are set the same way). A table is one chunk, rows joined by newlines and cells by ` | `, and the model holds one paragraph for each row. A later line indented beyond the first column is a wrapped cell.
- **Basis**: D.
- **Evidence**: A schedule table whose first column is a number is read as numbered provisions (`ssi/2021/487`). On a scan a margin note can make two neighbouring lines look like columns.
- **Rating**: Weak for tables.
- **Status**: **Open.**

#### F-08 Numbering labels

- **Where**: `labels:read_label`, `structure:_Reader._accept`, `structure:_Reader._label`.
- **Purpose**: Find where numbered provisions start, and their depth, without a false start at a wrapped line such as `(3) of that Act`.
- **The rule**: A line that starts `1.`, `1.—(1)`, `(1)`, `(a)`, `(i)`, `(A)` or `Article 1` is a candidate at levels 1 to 5. In primary legislation, a well-formed capital roman numeral with a full stop, followed by a space or a dash and not by an initial (`C. D.`), is a level-1 candidate too, with its value in arabic numerals (`VII.` is section `7`); in an instrument a roman numeral heads a group of articles (`II. BISCUITS`) and is not read. It is accepted only if it continues the numbering of its level: at level 1 a number above the last, up to 4 above, or the same number with a letter (`3A`); at level 2 the next number; at level 3 the next letter; `(i)` is a roman numeral at level 4 unless it follows `(h)`; at level 5 the next capital. Numbering starts again in each schedule. A candidate that is not accepted continues the text before it. If at least three `Article N` headings stand on their own (one, in an EU act, whose articles can be as few as one), then once one has opened outside a schedule a plain `N.` is a paragraph, at level 2, and not a section; so `Article 2` is not preceded by the paragraphs `2.` to `5.` of `Article 1`. In an EU act the numbered recitals (`1. Whereas ...`) and lists in them come before the first article and are not read as provisions. An article number can carry one or two letters, upper or lower case (`Article 5a`).
- **Basis**: D.
- **Premises**:
  1. Numbers run in order (Observed in the sample).
  2. A recognition error loses at most a few numbers in a row (Unverified).
  3. An Act whose sections are numbered in roman numerals has fewer than 900 of them: the numeral pattern reads up to `DCCCXCIX`, so `M.` or `CM.` at the start of a line is text and not a section (Unverified).
  4. A roman sub-paragraph label runs to fewer than 40: only `i`, `v` and `x` are read as numerals, so `(xl)` is not one, and unless it continues the letters of its level it continues the text before it. Lower-case `l`, `c`, `d` and `m` are letters, as `(c)` and `(d)` are far more often than the numerals 100 and 500 (Unverified).
- **Evidence**: Against the P1 numbers in CLML: `ukla/1996/5` 4 of 4; `nisi/1987/2203`, a 56-page scan, recall 0.87 and precision 0.81, the misses being numbers garbled by recognition (`§.`, `$.`, `1,—`); `ukpga/1963/46` 8 of 9 (CLML holds only the sections still in force, so its precision means nothing). Typeset `ssi`, `ukmo` and `wsi` PDFs are correct. In an EU act the paragraph numbers `1.`, `2.` of an article are paragraphs of it (see the rule). A lost number merges that provision into the one before. In `eur/1989/4064` (an EU merger regulation, 12 pages, transcribed), before the rule the paragraphs `2.` to `5.` of Article 1 were read as sections ahead of Article 2; now the articles have their titles, the paragraphs are P2 and `(a)`, `(b)` are P3. The Convention in Schedule 1 to `ukpga/1998/42` has `Article N` headings, but its sections `1.` to `22.` come first and keep their numbers, because the rule starts only once an article has opened. Acts printed their section numbers in roman numerals until about 1870, and legislation.gov.uk gives them arabic numbers: of the 787 `ukpga` before 1900 that have CLML, 763 number their sections in arabic, 16 in roman (`section/II`) and 3 mix the two. Before roman numerals were read, 19% of the sections of transcribed `ukpga` from 1800 to 1874 had a number (220 of 45,801 from 1800 to 1824); in a sample of 300 of them, read with the rule and F-15, 98% do (4,299 of 4,405), with no id repeated. Read in instruments too, roman numerals changed 19 of 500 transcribed instruments, among them headings such as `II. BISCUITS` read as article 2; read in primary legislation only, 3 change, each by F-15.
- **Rating**: Conditional (premises 2 to 4).
- **Status**: **Open.**

#### F-09 Headings, parts, schedules and the prelims

- **Where**: `structure:_Reader`, `structure:container`, `structure:_without_arrangement`.
- **Purpose**: Titles, the container elements, and the title page.
- **The rule**: A chunk under 90 characters with no closing punctuation (a closing `etc.` is not punctuation), or a margin note, that comes before a level-1 provision is its title. After `Article N`, a part, chapter or schedule with no title, the next such chunk is the title. `PART`, `CHAPTER` and `SCHEDULE` open an element only when they are the whole of a short chunk with no run of three lower-case words, and letters spaced out by the printer (`S C H E D U L E S`) are closed up first. A contents list that follows `ARRANGEMENT OF` is dropped up to the words that open the text (`An Act`, `Be it`, `Whereas`, `At the Court`, or the preamble of an instrument, `The Department ..., in exercise of the powers`) if they come within 12 pages, and otherwise up to a text of 120 or more letters, too long for an entry, or a schedule heading that is not followed by those words (a contents list can name its schedules, each in a line that is a schedule heading in form, and can end with the last of them). It is kept if neither comes. A chunk that is only `Section` or `Clause`, on one of the first 3 pages, starts a contents list in the same way, as the heading of its column when the page that has `ARRANGEMENT OF` is missing. Chunks before the first provision are the prelims. With no provisions at all, the leading short chunks are the prelims and the rest the body. A heading is not told from a cross-heading, so there are no `Pblock` provisions. A margin note cannot be the title of a part, chapter or schedule, only of a section, and a bare heading that follows a margin note does not replace it as the title. A part, chapter or schedule heading that is the one already open is ignored, as a running header. A `CHAPTER` heading with the number of the item, before the text begins, is the citation of the Act and stays in the prelims. `ANNEX` and `APPENDIX` open a schedule, as an EU act has annexes. In a transcript only, a margin note followed by text with no number opens a section with no number: before about 1800 a clause has a margin note and no number, and a recognition error can lose one. (A layout finds notes that are citations as well as titles, so for the text layer the rule is off.)
- **Basis**: D.
- **Evidence**: Section titles are right in typeset SIs and in `nisr/1977/368`. A schedule heading garbled by recognition (`.FIRST·SCHEDULE`) is not found, so its text stays in the body. In the 574 pages of `ukpga/1996/56` (from a transcript), `PART I` and `CHAPTER I` are printed at the top of each page and opened a new part and chapter every time, and a margin note that followed `CHAPTER I` was taken as the chapter's title, so that its section had none (31 sections of 554). Neither happens now. Resolved: the Act's chapter number on its title page (`CHAPTER 56`) no longer opens a chapter; a bare cross-heading after a margin note (section 349) no longer replaces it; the 1764 `apgb/Geo3/4/91`, 26 pages with no clause numbers, gave 4 sections and now gives 51, each with its margin note as title; `eur/1971/2780` put its annex, 127 blocks in all, into Article 2, and now has 119 of them in a schedule. Still wrong: a second margin note on a section replaces the first (362: the model had tagged a cross-heading as a margin note); a title that ends in a full stop is a heading only if it is tagged as a margin note, and the model does not always tag (2 of 69 titles in one run on `nisi/1987/2203`); a margin note that runs on over two lines of a clause is a title of its own (`or put out Apprentices;`). A contents list is dropped only after `ARRANGEMENT OF`, and where no opening words come it ends at a schedule heading, so such a contents list that ends with its own `SCHEDULES` heading is cut short there, and the body opens inside a schedule (this is why the transcription prompt asks for the contents to be left out: F-10); in `ukpga/1996/56` two contents pages out of about 31 were transcribed in spite of that, and left `Chapter III`, `IV` and `V` as stray elements before Part I. A list with no opening words used to run on to the first schedule heading, however long the text before it: `uksi/1987/1971`, an extract of regulations 3, 10, 63 and 69 and Schedule 1, kept Schedule 1 only (11,056 characters, now 43,772 with the four regulations), and `uksi/1965/1105`, 72 pages whose preamble is not one of the opening words, kept 86,617 characters in no section (now 188,855 in 46). Of 2,161 items read from a transcript and 526 from the text layer, only `uksi/1965/1105` grew.
- **Rating**: Weak for headings in scans.
- **Status**: **Open.**

#### F-10 The form of a transcript

- **Where**: `transcript:TRANSCRIPTION_PROMPT`, `transcript:chunks_from_transcript`, `transcript:_split_blocks`.
- **Purpose**: A vision model's transcript that the rules above read in the same way as a typeset PDF's text.
- **The rule**: Blocks are separated by a blank line, and a whole line that is a tagged note is a block of its own. The prompt asks that the title of each section or article be written `[Margin note: …]`, wherever it is printed, and that a heading over a group of sections be a bare line. `[Margin note: …]` is a heading, `[Footnote: …]` a footnote (the prompt also asks for a marginal citation such as `1976 c. 36` to be one, without a number), a block whose every line has ` | ` a table, and any other block text with its lines joined. The prompt asks for a table of contents before the text to be left out, and for a list of sections within the text to be kept; for the notes printed after the text (an explanatory note, a note as to earlier orders) to be transcribed, although they say they are not part of the instrument; for the catchword at the foot of a page, the marginal year (`A.D. 1925.`) and the printer's imprint to be left out; and for a sentence that the page breaks off not to be completed. Page numbers and repeated headers are dropped (F-05). Page boundaries are F-12. `Provision.page` is the page of the transcript block that opens the provision.
- **Basis**: C.
- **Premises**:
  1. A model follows the form (Observed: in 13 transcripts, 1,006 pages, a block that starts with `[` and is not a note is text that is in brackets in print, such as `[illegible]`, `[30th December 1797.]` and a printed `[1.]`, or comes from the two failures below).
  2. A model leaves out what it is told to leave out (Contradicted in part: it copies a running header onto about half the pages (F-05), and 2 of the 31 contents pages of `ukpga/1996/56` were transcribed, on one of which each entry was written as a margin note with its number on the next line; two margin notes written on the line before their sections are now split into blocks).
- **Evidence**: Section titles equal to those in CLML, leaving out those that CLML shows as dots, at effort `low` of `gpt-6-luna`. `nisi/1987/2203` 63 of 69, none missing, where the text layer gets 39 of 66 (with the first prompt, on the first model, the figure was 58); `ukpga/1998/42` 22 of 22, `ukla/1996/5` 4 of 4, `ukpga/1963/46` 4 of 5, `ukpga/1996/56` 188 of 221, none missing. Where they differ, most are wording that later amendments changed (`Board` became `HSC trust`, `local education authority` became `local authority`), and the fifth title of the 1963 Act, `repeal` for `amend`. The first prompt left three titles as marginal citations (`1986 NI 3.`) because the last heading before a section is its title. The first transcripts kept the contents list; in `nisi/1987/2203` it ended at its own `SCHEDULES` heading and the whole body of the Order was read as the content of a schedule. With the instruction to leave the contents out, the body is under `Body` and sections 1 to 72 are all present as P1 (the text layer finds 66: not 1, 5, 8, 30, 31 and 49). The prompt was revised on `nisi/1987/2203`, `ukpga/1963/46` and `ukpga/1996/56`; `ukpga/1998/42` and `ukla/1996/5` were not tuned on.
  Classes that were not transcribed before, read by eye because they are PDF-only items with no CLML to score against: black-letter (`apgb/Geo3/13/80`, 8 pages; `apgb/Geo3/4/91`, 26 pages) is transcribed legibly with the long-s forms in modern letters, where the text layer was noise; tables (the annex of `eur/1971/2780`, the repeals tables of `nisi/1987/2203`) come out as ` | ` rows with the header row; two-column pages (`eur/1989/4064`, 12 pages, `eur/1971/2780`, `eudr/1960/201`) are read in order, in whole paragraphs, where the text layer was interleaved. Not tried: Welsh and other bilingual pages, rotated pages, plates and maps, handwriting.
  A prompt that asked for "the legislation on this page" left out the explanatory note in 182 of the 4,277 transcripts of the first ingest (found by the note in the scan's recognition layer): 85 of 1,040 notes in 1948 `uksi`, 42 of 672 in 1963 `uksi`, 29 of 205 in 1963 `nisro`, 26 of 712 in 1987 and 1988 `nisr`. It also dropped an operative list of sections that looked like a contents list (`ukla/Geo5/15-16/94` p33), wrote the catchword of 1801 pages as text and once completed the sentence that the page broke off. The present prompt transcribes the note in all 182, keeps the list, and leaves out the catchwords. On 41 pages of 17 transcripts from 1707 to 1988, read against the page images, it scored 30 pages with no difference, 10 with trivial slips and 1 with a dropped marginal citation (mean 4.7 of 5, against 4.2 for the first prompt). Effort `medium` costs 1.8 times the output tokens and did not remove the digit misreads (`No. 904` as `No. 804`).
- **Rating**: Conditional (premise 2).
- **Status**: **Open.** A leaked contents page leaves stray elements (F-09). A margin note is sometimes written as a footnote, or merged with the note stacked below it, in pre-1830 prints.

#### F-11 The transcription call

- **Where**: `scraper.legislation.vision:VisionTranscriber`, `scraper.legislation.vision:VisionSettings`, `scraper.legislation.vision:PageCache`.
- **Purpose**: Get the transcript (F-10) of each page of a PDF from a vision model, for a document of any length.
- **The rule**: Each page is rendered in greyscale at 200 dpi (the long side at most 2400 px) and sent with the prompt as one request to the `gpt-6-luna` deployment on Foundry, through the Responses API, at `low` reasoning effort. At most 8 requests are in flight, counted across every document on one transcriber, and a document has at most 16 pages rendered and waiting. There is no limit to the number of pages. A request is tried up to 5 times if the status is 408, 409, 429 or 5xx, or the connection fails, after 2 s doubling or the `Retry-After`, at most 60 s. Any other status, or a page out of attempts, fails the document, and the pages in flight stop at their next attempt. A response that is cut short, at 16,000 tokens or by the deployment's content filter (which reads the text that the model writes, so a word such as `slaughter` in a form can block a page of a licence), is not a failure of the page, nor is a response that describes the request in place of the page (`The user asked for an exact transcription of the page ...`, or a line `The image shows ...`; 4 of about 1.5 million pages were so), nor is a response that holds characters of an East Asian script (the model can end a page in `】【。` when it loses track of it; the ditto mark `〃` is allowed, as tables print it): the page is sent once, with the same prompt, to `claude-haiku-5-5` on the same resource through the Anthropic Messages API, and fails the document only if that response is cut short or fails as well. If a `PageCache` is given, a page is looked up by the hash of its image, the model, the effort and the prompt, and every page that comes back is kept, so that a second attempt asks only for the pages that are missing; a cache that fails is a miss, and so is a cached page that describes the request. `Source.transcriber` is the deployment, effort and a hash of the prompt, so that a change to any of them is a different source; if the second model made pages, it also lists them and names that model and the prompt hash (`gpt-6-luna/effort=low/prompt=1a2b3c4d; pages 3, 34: claude-haiku-5-5/prompt=1a2b3c4d`). The second model's pages are cached under its own identity. A page that both models refuse can be transcribed by hand, in the form of F-10, and given in `scraper/legislation/supplied_pages.toml` with the sha256 of its PDF and its number: it is used for that PDF in place of the models, and `Source.transcriber` ends with its number and `supplied` (`…; pages 5: supplied`). A new PDF of the item goes to the models again. The first is page 5 of the Slave Trade Act 1807 (`ukpga/Geo3Sess1/47/36`), which both content filters refused on every attempt.
- **Basis**: C, for the choices; D for the effort, which was measured.
- **Premises**:
  1. A higher reasoning effort does not give a better transcript (Observed on 3 documents at `low` and `high`, and on 1 of them at `medium`).
  2. A page read alone loses nothing that matters (see F-12).
- **Evidence**: The figures are for `gpt-6-luna`; I first measured `gpt-5.6-luna` by mistake, with the same result. `nisi/1987/2203`, 56 pages, at effort `none`, `low`, `medium` and `high`: 27k, 45k, 72k and 101k tokens out, and 32, 57, 80 and 123 s with 7 transcriptions running at once; the same 82 of 91 P1 numbers in CLML at each (the other nine are sections that amendments inserted after the PDF was printed), and titles equal to CLML's 63 of 69 at each. The other documents, `none`, `low`, `high`: `ukpga/1963/46` 3, 4, 4 of 5; `ukpga/1998/42` 21, 22, 22 of 22; `ukla/1996/5` 4 of 4 at `none` and `low`. The word lists of `low` and `high` differ in 129 of 21,098 words (0.6%), those of `none` and `high` in 626 (3%). `none` loses a title in two documents and is noisier, so `low` is the default. `ukpga/1996/56` (Education Act, 574 pages) at `low`: the first run was stopped at 462 pages, and the rerun asked for 112 and took 462 from the cache, in 228 s including rendering them, with no retry in either run; 1207 of the 1236 P1 found are numbers in CLML, which has 1449; titles equal 188 of 221. Rate: 56 requests in flight at once (7 processes) were not refused.
- **Rating**: Conditional (premise 1).
- **Status**: **Open.** Cost over the whole corpus is not estimated; `transcribe --dry-run` counts the pages. The page cache is a namespace (`pages`) of the raw store, a directory or a blob container (`StorePageCache`); its files are not deleted once a document's transcript is stored, so a blob lifecycle rule should expire them.

#### F-12 Pages read one at a time

- **Where**: `transcript:chunks_from_transcript`, `vision:VisionTranscriber._transcribe_page`.
- **Purpose**: Say where a model that sees one page cannot use what is on the next or the one before, and what is done about it.
- **The rule**: Each page is transcribed alone, which lets pages run in parallel, keeps a request small and a failure local. What crosses a page is done afterwards, by the rules: a page whose first block is text that starts in lower case continues the last text block before it unless that ends in `.`, `;` or `:`, with footnotes at the foot of the page before left where they are; a running header is dropped by comparison with the pages near it (F-05); a heading or margin note at the foot of a page waits in the reader for the section that follows.
- **Basis**: D.
- **Premises**: A sentence that runs over a page ends without `.`, `;` or `:` and goes on in lower case (Observed: see Evidence; not true of a sentence that goes on with a name or a figure).
- **Evidence**: Over 659 page boundaries in 4 documents (three transcribed by `gpt-6-luna`, the 574-page Act by `gpt-5.6-luna`, the first model I used by mistake): 45 joins; no word split with a hyphen at a page end; 3 continuations missed because a footnote came last on the page, which is fixed; none other found (a long block that ends with no `.`, `;`, `:`, `or`, `and` or `,`, then a next block that is not a label or lower case: none in 659). The cases where the page before would matter: (1) a sentence that goes on in capitals, which the rule cannot see and the count above did not find; (2) a table or a footnote that goes on to the next page, which becomes a new block (a table is opaque and its rows are kept; a footnote's rest is read as text); (3) a number lost by recognition, which a model could guess from the sections before it, and the reader's tolerance of a skip of up to 4 covers; (4) a running header, which the model cannot know repeats, and the repeat test finds. A model given the page before would cost a second image for each page, or make the pages wait for one another, and its transcript would depend on its neighbour's.
- **Rating**: Conditional (premise).
- **Status**: **Open.** If a sentence is found to continue in capitals, the cheap fix is to ask the model to end a block that is cut off with `[Continues]` and to begin one that continues with `[Continued]`, which it can see from its own page; nothing more is needed until then.

#### F-13 Ids and URIs

- **Where**: `ids:provision_id`, `ids:provision_word`, `structure:_Node.freeze`.
- **Purpose**: Give each numbered provision, part, chapter and schedule of a PDF the id that CLML would give it, so that fingerprint keys do not shift when a number is lost or added, and the API can find a provision by URI.
- **The rule**: A level-1 provision is `<word>-<n>`: `section` for primary legislation, `article` for EU-derived, and for secondary legislation `regulation`, `rule` or `article` as the title says `Regulations`, `Rules` or `Order` (`regulation` if it says none). `Article N` is always `article-N`. A level-1 provision in a schedule is `<schedule or part>-paragraph-<n>`. A deeper one is `<parent>-<n>` (`section-12-2-a`). A part is `part-<n>`, in a schedule `<schedule>-part-<n>`, a chapter `<part>-chapter-<n>`, and a schedule `schedule-<n>` (`schedule` if it is the only one). Roman numerals in a part, chapter or schedule are converted. `model.identity.provision_uri` gives the URI. A provision with no number has no id, and nor has anything below it.
- **Basis**: D for the word, which is a guess; C for the rest.
- **Premises**:
  1. The printed number is the number that legislation.gov.uk uses (Unverified; a recognition error that survives the numbering check gives a wrong id).
  2. A part, chapter or schedule numbered in roman numerals is numbered 100 or below: only `I`, `V`, `X`, `L` and `C` are converted, and a number that uses `D` or `M` stays as printed (Unverified).
- **Evidence**: In the transcripts of a 56-page Order and a 28-page Act (`ukpga/1998/42`), every provision with a number has an id except the `SCHEDULES` heading that precedes the schedules, and no id repeats. In the transcript of a 574-page Act, seven part and chapter ids repeat, because a contents page that was transcribed in spite of the prompt (F-09) left stray parts; the repeats get a suffix in the fingerprint key.
- **Rating**: Conditional (premises 1 and 2).
- **Status**: **Open.** The word for secondary legislation is a guess from the title: a rule in an Order, or a paragraph in a scheme, is `article`/`regulation` here.

#### F-14 The notes printed after an instrument

- **Where**: `notes:split_notes`, `notes:note_provisions`, `structure:build_provisions`.
- **Purpose**: Keep the `EXPLANATORY NOTE` and the `NOTE AS TO EARLIER COMMENCEMENT ORDERS` that an instrument prints after its text out of the provision or schedule that comes last, as top-level provisions of kind `EXPLANATORY_NOTE` and `EARLIER_ORDERS`, the way CLML holds them.
- **The rule**: Only in secondary legislation. A heading is `EXPLANATORY NOTE` (or `NOTES`) or `NOTE AS TO EARLIER (COMMENCEMENT) ORDERS`, found as a chunk of its own in any case, or in capitals at the end of a chunk (the text layer runs it on from the signature or the last row of a table) or before a parenthesis in the same chunk. It counts if the parenthesis that follows says `not part of` or `does not form part of` (`(This note is not part of the Regulations)`). With no parenthesis it counts only if it is the singular `EXPLANATORY NOTE` with text of the instrument before it and no part, chapter or schedule heading after it. A chunk that opens `(This Note is not part of ...)` after text, with no heading before it, opens a note with no title, as a transcript can leave the heading out. A heading with no text before it is left in the text. A note runs to the end of the document, or to the next heading. Where the document has the line that heads an instrument (`1948 No. 725`) with the item's own number, a heading before it is left in the text, and the first line of that kind with another number ends the notes: what follows is the next instrument's. The node has the heading as its title, its page, the uri `<item>/note` or `<item>/earlier-orders` (shared by a second note of a kind, as in CLML; `instrument_notes` makes the ids of the derived notes unique), and the chunks as paragraphs, a table as one paragraph for each row. A parenthesis that opens a note is a paragraph of its own. Numbered paragraphs in a note are text, not provisions. Footnotes stay in `Legislation.footnotes`, as for the rest of a PDF.
- **Basis**: D.
- **Premises**:
  1. The words of the heading and the parenthesis are those of the print (Observed: in 1,081 items every heading found is one of the forms above; `(This does not form part of the Order)` and a heading with no parenthesis are rare).
  2. A volume print gives a PDF that holds whole pages, which can open with the end of the instrument before and close with the start of the next (Observed in `uksi/1948`, `uksi/1963` and `nisro/1963`: the page starts with a neighbour's note, or the PDF ends with the next order and its note). The instrument's own line is the test of which text is its own.
- **Evidence**: Three random draws of PDF items (450 of either kind, 250 transcribed, 400 of either kind), 1,081 distinct items: 676 from the text layer (2010 and later) and 405 from transcripts (1925 to 2025). 378 have a note, 160 and 218. Over the three draws, 383 builds had the phrase `not part of the Order ...` inside a provision before, and 45 after: none from the text layer and all from volume prints (1948, 1963), in which it is the note of a neighbour that is not the item's own and is left where it was (the 44 distinct items were each read for this against the item's own number line). The one heading with no parenthesis (`uksi/1948/1841`) had the parenthesis transcribed as a footnote. Ten commencement orders with an earlier-orders note were checked (such as `nisr/1987/299` and `nisr/1988/380`); the explanatory note and the earlier-orders note are two nodes, the second with its table as a paragraph for each row. Of 300 items built both ways, 212 have no note and an identical body, 88 have a note and differ in exactly one top-level provision (the one that held it); metadata and footnotes are equal in all 300. Without the test on the item's own number, a neighbour's note on page 1 made a note of 242 paragraphs that held the item's whole text (`uksi/1948/1220`), and 21 of 250 transcribed items had two notes of one kind.
- **Rating**: Conditional (premise 2).
- **Status**: **Open.** The next instrument's title line, and its category heading, sit at the end of the note before its number line, one or two stray paragraphs (`uksi/1948/548`). A document with no line of its own number (`nisro/1963/80`) is not protected against a neighbour's note at the start; one that does not open a document is not told from the item's own note.

#### F-15 Sections with no printed number

- **Where**: `structure:_settle_unnumbered`, `structure:_preamble_to_prelims`, `structure:_first_section_in_prelims`.
- **Purpose**: Number the sections of an old Act that the print leaves unnumbered, as legislation.gov.uk numbers them, and keep a note printed beside the middle of a section inside that section.
- **The rule**: After the document is read, the level-1 sections outside the schedules are taken in order. A section that a margin note opened with no number (F-09) is settled by the numbers around it, if the document has any. A run of such sections between section `a` (or the start, 0) and section `b` that fills the gap exactly takes the numbers `a + 1` to `b - 1`; the one between the start and section 2 is section 1. A run between `a` and `a + 1` is part of section `a`, its margin notes kept as paragraphs before their text, if the document has two or more numbered sections. Any other run is left unnumbered. When the first section is numbered so, its text up to the enacting formula (`... by the Authority of the same,`) is the preamble, and goes to the end of the prelims; the section starts at the `That` after it. If the sections still start at 2, the first section is the end of the enacting sentence in the prelims: the prelims are cut after the last formula in them (`... by the Authority of the same,` before `That`, or `as follows:`), which can run over two paragraphs, and the rest of the prelims is section 1.
- **Basis**: D.
- **Premises**:
  1. An Act's first section has no printed number when it ends the enacting sentence (Observed: CLML numbers it `[1.]`, in brackets, as in `ukpga/Vict/1-2/64` and `ukpga/Vict/7-8/65`, and leaves the preamble out of the section).
  2. A margin note between two consecutive sections is a note beside the middle of the first (Observed in transcripts: `Proviso.`, and stacked notes such as `Clerks of the Peace ... may contract` above `Previous Notice to be given` in `ukpga/Will4and1Vict/7/24`).
- **Evidence**: In a sample of 300 transcribed `ukpga` from 1800 to 1874, 167 started at section 1 and 83 at section 2 before the first-section rules, and 228 and 22 after. Of the 22, most have no enacting formula that the rules know (a formula cut by a footnote, `in this present Parliament assembled,` with no `Authority`), or a first section that the model wrote under a footnote. In 300 transcribed `ukpga` from 1875, 22 changed, and none lost an id: each had unnumbered pieces joined to the section before, and two gained the ids of subparagraphs that had been outside any section. In 200 other transcribed primary items (local Acts, Acts of the Parliaments of England, Great Britain, Ireland and Scotland, church measures), ids rose from 6,443 to 7,552 and sections without one fell from 2,182 to 717; four local Acts of 1801 went from no ids to 31 to 59.
- **Rating**: Conditional (premise 2).
- **Status**: **Open.** A misread numeral is not repaired: `XLII.` twice for `XLI.` and `XLII.` joins section 41 to 40 (21 of the 300 have a break in their numbers, most of one section). Acts that print no numbers at all (`ukpga/Geo4/7/36`) are left unnumbered. An editorial `[I.]` in a revised print is not read.

#### F-16 Dates printed on an instrument

- **Where**: `dates:printed_dates`, `build:_assemble`.
- **Purpose**: Give a secondary item built from a PDF the dates it was made, laid and came into force, which legislation.gov.uk records in the metadata of an item that has CLML text but not in that of one that has only a PDF.
- **The rule**: Only for secondary legislation whose metadata has no date at all. In the first 3,000 characters of the prelims, with dot and dash leaders and the cell separators that a text layer makes of them taken out, each label (`Made`, `Laid before <body>`, `Coming into force` or `Coming into operation`) takes the whole date (day, month and year) that opens the text after it, with a time of day if one is given (`at 07.24 a.m. on`, `at 17.38 hours on`). A later date after a label is not taken, as it is that of something the text goes on to cite. Failing a `Made` label, `dated <date>, made by` in the heading of a Northern Ireland order before 1974 gives the made date. The body that a document is laid before is read from the words after `Laid before`. The dates are kept with `Dates.printed` set, so that they are not taken for the site's metadata. A date that the text layer has broken up (`Made 4`, with `th June 2007` on another line) or that is not a date (`with immediate effect`, `in accordance with article 1`) is left out.
- **Basis**: D.
- **Premises**: The print's date block names the dates of the item itself (Observed in the samples below; an earlier order is cited later in the text, not in the block).
- **Evidence**: Of 23,697 secondary items built from a PDF, 20,705 from 1988 on, none has a date in its metadata, though the print gives one: the metadata of `ssi/2015/308` has no `Made`, `Laid` or `ComingIntoForce` element. In 300 such items from 1988 on, 292 have a made date and 253 a date in force; none was made in another year than the item's, and none comes into force before it was made (two did while every date after a label was taken: a 2015 date that the text cites after `Coming into force` was read as a second date in force). In 300 from 1890 to 1987, 197 have dates in their metadata and 70 more from the print; 33 have none, most of them Northern Ireland orders in a volume print with no heading of their own. The site's metadata is wrong in some of those it records: `uksi/1948/2724` comes into force on 9 January 1948 by the metadata and `9th January, 1949` by the print, and `uksi/1963/1896` on 15 June 1963 against `15th June 1964`; they keep the metadata's dates.
- **Rating**: Sound.
- **Status**: **Open.** Labels with no date after them wait for the dates that follow: when the next label's text opens a row of whole dates and there is one date more than labels waiting, the dates are taken in order (`Made - - - Coming into force -` over `5 October 2009` and `12 October 2009`); two or more such labels also take the dates that end the text before them, for a print that sets the dates above the labels. A date in force by provision (`regulations 1 to 3 ... 1st April 2010`) is not read.

#### F-17 The item's own text in a run of pages

- **Where**: `bounds:item_chunks`, `build:_assemble`.
- **Purpose**: Leave out of an item the text of its neighbours in a PDF that is a run of pages cut from a bound volume, whose first page can carry the end of the item before and whose last page can carry the start of the item after.
- **The rule**: Only for primary legislation (Act) and secondary legislation whose number is a plain integer. Before the provisions are built, an Act is cut to the chunks from its own chapter number to the next one. The chapter number is a chunk of its own (`CAP. XXXII.`, `C A P. LXXXII.`, `CHAPTER 64.`, `1964 CHAPTER 25`, or the lower-case roman numerals of a local Act), with an Act's long title (`An Act ...`, `A Measure ...`) within the next three chunks. The first one with the item's number, on the first two pages, opens the item; the first with the number one more, after it, ends it. An instrument is cut to the chunks from its own line of year and number (`1949. No. 147`, `STATUTORY INSTRUMENTS 1979 No. 1710 (N.I. 17)`, with the `[C]` or `[NC]` that Northern Ireland rules carry) to the first line of the same year with another number, which counts only once its own line has been found, as a volume is in no order of number and the other line can be that of the item before. Above a number the cut takes in the heading block that goes with it, so that the item keeps its own title and the neighbour's goes: for an Act the regnal heading (`ANNO QUINTO`, `GEORGII IV. REGIS.`, `Sess. 2.`) and the short lines of its title (at the start of the item only); for an instrument the lines in capitals, the lines that give a title with a date or end in a year, short subject lines, and, above the item's own number, short closed lines. A line of signature, a date, a leader or an office is not in the block, nor is a line with a table row or a line break. A statutory instrument that prints its heading below its number has only `STATUTORY INSTRUMENTS` above the next one's. Where the item's own number is not found, an instrument is not cut, and an Act is cut at its end only. A document with no marker at all is left whole.
- **Basis**: D.
- **Premises**:
  1. The text before an item's own heading in a run of pages is that of the item before (Observed in the 291 changed items below, each read at the lines cut).
  2. The number of an item and the one after it are printed alone on a line, and the transcript or text layer keeps it so (Observed: in a volume print, `nisro` and `uksro` from 1922, `uksi` from 1948 and `nisr` print `1949. No. 147`, and Acts print `CAP. XXXII.` or `CHAPTER 64.`; an item whose print has no such line, as the Acts before 1800 and most local Acts, is not cut).
  3. A chapter number in roman numerals is a run of up to ten of the letters `I`, `V`, `X`, `L`, `C`, `D` and `M`, in either case, after `CAP`, `CHAP`, `CHAPTER` or `CH`, and is read by adding the values, taking a smaller letter before a larger one away, so a malformed one such as `IIII` reads as a number and does not fail the parse (Unverified).
- **Evidence**: Rebuilt from the stored text and compared with the stored model, in random samples that cover the 18 types (571 and 571 items) and the eight largest types (1,200: `nisro`, `uksro`, `uksi`, `ukpga`, `ukla`, `ukppa`, `apgb`, `nisr`, 150 each), 2,161 different items read by vision. 291 changed (13%): `nisro` 151 of 221, `ukpga` 74 of 221 (47 of 96 of Victoria's reign, 20 of 26 of Edward VII to George V, none of 65 before 1837), `uksi` 33 of 222 (all of them from 1925 to 1974: 33 of 137; none of 85 from 1975), `nisr` 22 of 220 (all from 1975 on; a stub such as `1975 No. 124 ... exempted from printing` ended the item before it), `uksro` 7, `ukla` 3, `ukppa` 1; `apgb`, `eur`, `eudn`, `eudr`, `gbla`, `nisi`, `ukcm`, `aip`, `aep` none. Of the 291, 242 lost more than 5% of their text or had numbered provisions fewer; each of those was read at its first and last kept lines and the lines cut (the other 49 lost one stub or a running head). All are text of the neighbours: the previous item's signature, explanatory note and last sections, a volume's index lines and running head (`13° & 14° VICTORIÆ, c.24.`), the next item's title block, number and first lines. The named cases now start at their own text: `ukpga/Will4/2-3/32` at `CAP. XXXII.` with sections 1 to 3 (it began at section 4 of another Act, with 9), `ukpga/Geo5/7-8/64` (the Representation of the People Act 1918) at `CHAPTER 64.` with sections 1 to 47 (section 3 was the `Short title` of another Act, section 1 missing), `nisro/1949/147` has its own title block and no regulation of the order before. 526 items read from the text layer (all of the 176 of types other than `uksi`, `ssi`, `wsi`, `nisr` and `ukmo`, and 70 of each of those five, of which the `uksi` are mostly from 2010 on): 2 changed, both a running head of a local Act of 1932 and 1939 that stood above its chapter number. Corrections made on the way, each found by reading the cut: own title lines in mixed case or ending in a year, a signature name with no stop (`Jowitt. C.`), the `Made by` line of a Northern Ireland title block, own tables with a leader, an explanatory note whose text is above the next item's title, a notice printed above `STATUTORY INSTRUMENTS`.
- **Rating**: Conditional (premises 2 and 3).
- **Status**: **Open.** The next item's short lines that end in a stop, and the last line of a note (`New provisions in the Schedule are printed in italics.`), are left in the item, as a line of its own that looks the same would otherwise be cut; so are the previous item's signature lines when they carry no stop or office. A page that is only an index (`See p 849`) leaves a few chunks. A text whose transcript has lost the chapter number (`ukpga/Vict/40-41/30`) is left whole. A PDF that is a run of several whole instruments keeps only the first: `uksi/1973/1467` keeps its 27 chunks of 400.

### Explanatory notes

The explanatory notes of an Act or Measure, the explanatory memoranda of statutory instruments and Orders, and the policy and executive notes of Scottish instruments (`src/model/explanatory_notes`). They are not CLML, and the rules below choose which documents are notes, fetch and read them, and join their text to the provisions of the item. A note describes the item as enacted: a provision inserted later has no note, and the note of an amending Act does not link to the provisions it amends in other Acts. Every join is best effort and is kept with how it was made. Nothing is guessed: a link that the item cannot confirm is kept with `resolved` empty. Figures are measured on samples. The XML sample is 58 notes (46 of them with a parsed item in the local corpus, and the title and inline link figures are on 26 of those), the HTML sample 9 Acts and the PDF sample 172 files. The local corpus of 39,397 items is complete for the types of the devolved legislatures and Northern Ireland, and a sample of the rest. Entries have the form of the PDF fallback.

#### N-01 Which documents of an item are its explanatory notes

- **Where**: `select:choose_explanatory_notes`.
- **Purpose**: Decide from the CLML metadata alone, with no request, which of an item's associated documents are notes.
- **The rule**: A document is a note if it is of kind `EXPLANATORY_NOTE`, attached to the item (a correction slip to a note is not), and either the notes resource (`ukm:Note`) or a `.pdf`. A document that holds Welsh text is left out: one that is listed as `Mixed`, or whose file name ends `_cy` or `_mi` (with an optional `_001`). The parser has already left out the `Welsh` ones (M-33). A repeated address is chosen once. Impact assessments, correction slips, other documents, tables of origins and destinations and transposition notes are not notes here.
- **Basis**: C for the scope, D for the file-name codes.
- **Evidence**: Over the 39,397 items, 1,924 have a chosen note (all of them list a notes resource). 100 bilingual, `_mi` or `_cy` PDFs are left out, and each has an `_en` PDF beside it.
- **Rating**: Conditional (a language code in a file name stands for the language).
- **Status**: **Open.** A bilingual PDF with no English twin is left out all the same, so its item has no note of that kind. None is in the sample.

#### N-02 Routes to a note's text

- **Where**: `select:routes`, `select:is_fallback`, `legislation:AssociatedDocument.has_xml`.
- **Purpose**: Say how to try to get each chosen document, in order.
- **The rule**: A PDF has the one route, the PDF. A notes resource has the XML route if the metadata gives it a `DocumentURI`, then the HTML route if the item is of a primary type. `has_xml` is derived from the address of the resource: a `DocumentURI` has no `/id/` segment, and an `IdURI` has. A resource that has no route is a stub that points to a PDF. A PDF is a fallback, used only if the resource gave nothing, when the item also lists a resource that has a route. It is the note itself when the resource has none, as for a statutory instrument. A route that finds nothing is not an error, and the next is tried.
- **Basis**: B for `DocumentURI`, C for the order.
- **Premises**:
  1. A `Note` with a `DocumentURI` has an XML note with text (Observed: all 58 documents fetched for such notes had `ExplanatoryNotes/Body`).
  2. A `Note` with only an `IdURI` has no XML note (Observed: all 8 negatives were a 404 (2) or a 200 `EN` with no `ExplanatoryNotes` (6)).
  3. Only primary types have HTML notes (Observed for UK Acts; other types were not exhaustively probed).
- **Evidence**: Of the 1,924 items, 744 have the XML route (644 of them also the HTML probe, 100 Northern Ireland Orders only the XML), 50 the HTML route only (44 UK Acts, 6 Northern Ireland Acts) and 1,130 no route (stubs). The chosen PDFs are 1,136 that are the note itself and 729 fallbacks of an Act's notes.
- **Rating**: Conditional (premises 1 to 3).
- **Status**: **Open.** The HTML route costs one request for a primary item that lists a resource with no `DocumentURI` and has no HTML notes. A listed notes resource says nothing of the form of the notes: a UK Act that is announced can have its notes only as a PDF.

#### N-03 The kind of a note

- **Where**: `select:explanatory_note_kind`, `xml:_kind`.
- **Purpose**: Name what the document is, for display and for the breadcrumb of its passages.
- **The rule**: For a PDF, the code that starts the file name (`uksiem` and `nisrem` memorandum, `ssien` executive note, `ssipn` and `ssirpn` policy note), else the title (`memorandum`, `policy note`, `executive note`), else the category of the item's type (a memorandum for secondary, a note for any other). An XML note is a memorandum if its own category is secondary, or with no category if its title says memorandum. An HTML note is an explanatory note.
- **Basis**: D.
- **Evidence**: Over the chosen documents, 1,385 explanatory notes, 1,482 memoranda, 676 executive notes and 246 policy notes.
- **Rating**: Conditional.
- **Status**: **Closed.** The kind is a label and does not change how a note is read.

#### N-04 What is a note on the site, and what is not

- **Where**: `explanatory_notes.fetch:_get_xml`, `explanatory_notes.fetch:_get_html`, `explanatory_notes.fetch:_find`, `xml:has_body`.
- **Purpose**: Fetch real notes, and treat the answers of the site that look like notes and are not as "no notes".
- **The rule**: The XML route is `{path}/notes/data.xml`. It is a note only if the root is `EN` and `ExplanatoryNotes/Body` exists. A 200 `EN` that has only metadata (a stub) and a 404 are misses. Any other status, or a content type that is not XML, is a failure. The HTML route starts at `{path}/notes/division/1/index.htm`. A 404, or a first page with no `article`, is a miss. The other divisions are the `../{k}/index.htm` links of the table of contents of that page that stay in the same note on the same site (at most 500), fetched in order. A division that is not 200 fails the item. A PDF that the site lists and does not serve is left out with a warning. The Welsh XML variant (`notes/welsh`) is never requested. An item whose documents all miss has no notes, which is a result.
- **Basis**: B.
- **Premises**: The status of a request does not say whether there is a note (Observed: stubs are 200 and 2.4 to 3.6 KB, a transient 500 has an HTML body, and the section route of an HTML note is also a stub).
- **Evidence**: Division discovery over the 9 HTML Acts found 8 to 29 pages for each. In the notes sample, 2 of the 8 negatives answered 404 and 6 answered with a stub.
- **Rating**: Conditional.
- **Status**: **Closed.** An Act whose HTML notes are published months after Royal Assent has no notes until then, and is found again by N-06.

#### N-05 Change detection by content

- **Where**: `explanatory_notes.fetch:fetch_explanatory_notes_item`, `html:article_hash`, `source:explanatory_notes_marker`, `source:document_marker`.
- **Purpose**: Know whether a note changed without trusting the headers of a response.
- **The rule**: The hash of a note document is the hash of the bytes of its XML or PDF. For HTML notes it is the hash of the text of the `article` of each page, with whitespace folded, so that a change to the furniture of the page or a markup change that leaves the words alone does not change it. `ETag`, `Last-Modified` and `dc:modified` are not read. A note whose hash is unchanged keeps its stored files and its parsed model. A note that the site no longer serves is dropped with its files. A PDF whose marker (address, date and size in the metadata) is unchanged is not requested again unless the fetch is forced, and is requested again always if the metadata gives it neither a date nor a size.
- **Basis**: C.
- **Evidence**: Every HTML page of every Act, 2015 to 2026, had the same `Last-Modified` (the time of the deployment of the site), so the headers cannot say that content changed. `dc:modified` of an XML note is a processing date: for `ukpga/2005/19` it is 2018-08-28 where the PDF's date is 2008-03-03. 163 of 235 `uksiem` entries, 418 of 676 `ssien`, 133 of 346 `aspen` and 57 of 196 `niaen` carry no `Size`.
- **Rating**: Conditional (the text of the article holds everything that is the note).
- **Status**: **Open.** The text of an image is not in the hash, so a replaced image alone is not seen.

#### N-06 Explanatory notes failures are their own, and what makes a fetch pending

- **Where**: `explanatory_notes.stages:ExplanatoryNoteStages.fetch_explanatory_notes`, `explanatory_notes.fetch:fetch_explanatory_notes_item`.
- **Purpose**: A fault in the notes of an item must not demote the item's legislation.
- **The rule**: The fetch, parse and index stages of notes have their own state and lease. A fetch that fails after its retries, or an answer that cannot be used, raises the item's notes failure count and leaves the notes pending. The item's own `failures` do not change. The raw files of an item are stored only once every request has succeeded. An item is pending if its metadata lists notes that have not been fetched, or lists none and some were, or its notes were marked stale. A stale item has every file requested again, a PDF included. `--older-than DAYS` also takes the items whose notes were last fetched longer ago than that, with every file requested again and the hash deciding.
- **Basis**: C.
- **Evidence**: By construction; no count.
- **Rating**: Conditional.
- **Status**: **Closed.**

#### N-07 The update poll for explanatory notes

- **Where**: `explanatory_notes.stages:ExplanatoryNoteStages._discover_explanatory_note_updates`, `publication_log:concerns_explanatory_notes`.
- **Purpose**: Find the notes that changed since the last pass without a request for each item.
- **The rule**: `discover --mode update` reads the `associated-documents` publication log from a cursor of its own, with the window of the legislation log. An entry is about notes if it is in English (or has no language) and is the XML or HTML5 of an address under `/notes` that is not `/notes/welsh`, or a PDF whose file name starts with a note code ending `em`, `en` or `pn`. The server's `format` and `republished` filters are not used: the whole stream of the content type is read, and these entries are chosen in code. The item of each such entry, whether the event is a publication or a withdrawal, is marked for a fetch, so that its metadata is fresh, and for a forced notes fetch, which finds what changed by the hash. A withdrawal is not acted on from the event: the fetch finds that the site no longer serves the note and drops it. The cursor moves only after the whole window has been read.
- **Basis**: C.
- **Evidence**: The log starts on 5 July 2023. When counted, it held 175 `xml` events (Northern Ireland and Scottish Acts only, an Act published two or three times in one day), 86 `html5` events (UK Acts, one for each Act, at `notes/division/1/index.htm`; the 20 of the first page were all new and none republished, and none was withdrawn) and 10,017 `pdf` events, which are of every kind of associated document. XML notes of UK Acts, Welsh notes and everything before July 2023 are not in it.
- **Rating**: Conditional.
- **Status**: **Open.** A note changed before July 2023, or a UK Act's XML note changed at any time, is not seen by the log. Only the `--older-than` sweep finds it, and a `republished` event on a note that was published before 2023 cannot be recovered. A note that appears months after Royal Assent (the HTML notes of the Employment Rights Act 2025 appeared on 2026-04-28) is found when its event is read, or by the sweep.

#### N-08 The explanatory notes parse stage

- **Where**: `explanatory_notes.parse:parse_explanatory_notes_item`, `explanatory_notes.parse:_convert`, `explanatory_notes.parse:EXPLANATORY_NOTES_PARSE_VERSION`.
- **Purpose**: Convert the stored files offline, and again when only the join target changes.
- **The rule**: Each note document is converted by the converter of its form with the set `known` of the URIs of the item's provisions from its parsed model (without variants). The model is stored as gzipped JSON in the raw store. A parse is of a key: the content hash of the notes (with each note's address, kind, fallback status, title and date; empty for an item with none), the hash of the item's model and `EXPLANATORY_NOTES_PARSE_VERSION`. A change to any of them is a pending parse, and nothing else is. Every item that has a parsed model is parsed, whether or not it has fetched notes, because the notes that an item prints (N-19) are read from its model when they are indexed and are not stored: the parse of an item with no note documents has nothing to convert, does not load the model, and records its key. A parse never deletes the models it replaces. A PDF with no usable text is a note with `has_text` false and is not a failure. A converter error is a failure of the item's notes.
- **Basis**: C.
- **Evidence**: By construction; no count.
- **Rating**: Conditional (the item is parsed before its notes).
- **Status**: **Closed.**

#### N-09 The tree of an XML note

- **Where**: `xml:_Reader`, `xml:parse_xml`.
- **Purpose**: Hold an `en.xsd` note with the structure of its units of commentary, reusing what converts CLML.
- **The rule**: The blocks and inline runs are those of `model.clml`. A `Division` (and its `SubDivision`s), `CommentaryGroup`, `CommentaryDivision`, `CommentarySubDivision`, `CommentaryPart`, `CommentaryChapter`, `CommentarySchedule` and `Annex` are container nodes. A `CommentaryP1` is a node of kind `PROVISION`, which is a passage (N-13). A `NumberedPara` is a `PARAGRAPH` of level 1 with its `Pnumber`. A `Para` with no number is not a node: its blocks are the content of its unit. Paragraphs before the first unit of the `Body` are in a node of kind `BODY` with no title. A node's `uri` is its `IdURI`, else its `DocumentURI` in `/id/` form. The title of the note is its `dc:title` and its date the `dc:modified` (N-05). The `ENprelims` are not read, since the title and number of the item are in the item's metadata. Footnotes and resources are read as for CLML. A document that is not an `EN` is refused, and so is one with no `ExplanatoryNotes/Body`.
- **Basis**: C.
- **Evidence**: The 58 notes of the sample hold 4,920 passages and 11,679 numbered paragraphs. `<Note>`, a footnote-style marker (`<Note><Superior>.</Superior></Note>`) inside `Text`, `td`, `th` and `Number`, is not in the schema of the inline parser. It is reported to drift once for each document, and the content survives as a fallback run. In `ukpga/2005/19` all 293 `CommentaryP1` are inside the `Division` "Territorial Extent".
- **Rating**: Conditional.
- **Status**: **Open.** The tree follows the source: commentary that the source nests under an unrelated division has that division in its breadcrumb. Paragraph numbers run across the whole note, so a numbered `uri` is stable, but a unit's own address (`.../notes/division/5/3/1/1`) is positional in the source.

#### N-10 Links from an XML note to provisions

- **Where**: `xml:_Reader._refs`, `xml:_Reader._ref`, `xml:_repaired`.
- **Purpose**: Join each passage to the provisions it is about from the citations the note itself makes.
- **The rule**: Links are the `CitationSubRef` elements. Those in the title of a unit, and in the further `Title`s of a unit that covers several provisions, come first, with role `TITLE`. Those in its text follow, without repeats, with role `INLINE`. A reference `UpTo` another is a range, kept with `end`. A link is resolved only if its URI is one of `known`. One repair is made from the structure of the note: a `paragraph/N` with no schedule takes the schedule of the enclosing `CommentarySchedule` (named by the first link of its title), and a `chapter/N` with no part takes the part of the enclosing `CommentaryPart`. The repaired URI is used only if the item has it. The words of a heading are never read for a link. A passage with no link is joined to the item as a whole. The raw links are always kept, so a better repair is a payload-only index.
- **Basis**: B for the repair, C for the rest.
- **Premises**: Every `CitationSubRef` points into the note's own Act (Observed: all 12,357 in 57 documents).
- **Evidence**: On the 26 notes with a local parent, title links are 97.8% exact, 0.2% repaired, 1.1% under a provision the item holds a URI for only above the one cited, and 0.9% unresolved. Inline links are 80.7% exact, 4.5% repaired, 9.8% above and 5.1% unresolved. The repair resolved 218 links across the 46 notes with a parsed item. What stays unresolved is of four kinds: sub-provisions that the item holds no URI for (these are joined by walking up, N-19), some 2006/46 links that lack `section/`, bare `paragraph/N` or `chapter/N` with no enclosing context, and provisions of an Act that this one amends, which the note attributes to itself.
- **Rating**: Conditional.
- **Status**: **Open.** Titles with no link are not recovered from their text. In the sample the titles of Northern Ireland Orders' memoranda are plain text (`Part II: ...`) with no link except on schedules, of which 1 of 5 resolved against the parent (it names the first schedule `schedule/n1`), and a few units have a title and no markup (11 of 828 in `ukpga/2006/46`). These were counted on the source documents, not on the output of the converter.

#### N-11 A note in Welsh is kept as a record only

- **Where**: `xml:_welsh`, `explanatory_notes.fetch:_find`, `explanatory_notes.parse:_no_english`.
- **Purpose**: Keep to the English text, and never merge two notes that share an identity.
- **The rule**: The English route never returns Welsh. The Welsh variant is at `notes/welsh/data.xml` and has the `IdURI` of the English note, so a note is never keyed by its `IdURI` alone. The route is never requested, and a note whose `xml:lang` or `dc:language` is `cy` is not read: `xml:parse_xml` raises `WelshExplanatoryNoteError`. The parse stage catches it and keeps the note as a record with form `no_english`, `has_text` false and no body, with the address and hash of the file, as a PDF with no text layer is kept (N-01). It is an outcome and not a failure. Welsh and bilingual PDFs are N-01.
- **Basis**: C.
- **Evidence**: For `anaw/2019/1` the Welsh variant is 200, `xml:lang="cy"`, with the same `IdURI` as the English. `?language=cy` is ignored.
- **Rating**: Sound.
- **Status**: **Closed.**

#### N-12 The tree of an HTML note

- **Where**: `html:_Converter`, `html:parse_html`, `html:division_urls`.
- **Purpose**: Read the static pages of the notes of a recent Act, which carry no ids and no links to provisions.
- **The rule**: Only the first `article` of a page is read. The page is parsed with a parser that loads nothing, and a link is kept as text and never followed. The `h2` of class `title` is the division (a `DIVISION` node with the address `<note>/division/<k>`). An `h2` or `h3` that names a Part, Chapter or Schedule is a container of that kind (a Chapter in its Part, a Part of a Schedule in the Schedule), and any other `h2` or `h3` is a cross-heading. An `h4`, and an `h2` or `h3` that names a section or a schedule paragraph, is a unit of commentary (a `PROVISION`, a passage). An `ol` is numbered paragraphs from its `start`, which can carry a full stop, and numbers run on from one `ol` to the next. A number typed in a `p` or in `span.number` is read too. A footnote reference is a reference to the page's `div.footnotes`. An `h5` and any heading that begins `New` name provisions inserted into another enactment: they are kept as a bold line of the commentary and never joined. An `img` that is not the site's new-window icon is an image resource.
- **Basis**: B.
- **Evidence**: 9 Acts, 435 passages, 1,995 numbered paragraphs. 41 `h5` or `New` headings never produce a link. Divisions per Act: 8 to 29.
- **Rating**: Conditional.
- **Status**: **Open.** A division that is one scanned page image (as in `ukpga/2016/4` Annex A) is kept as an image node with no text, and is reported. In-text references to provisions are plain text in the pages, and are not read. The address of a headed unit is positional, so is that of any unit with no number, and the key of a passage under them changes if headings before it are added or removed. The oldest page style (`ukpga/2015/18`) differs from the others and is read through the same rules with drift.

#### N-13 Passages and their keys

- **Where**: `passages:passages`, `passages:_passages`, `passages:_unique`.
- **Purpose**: Choose the unit that is searched and embedded as one record, and give it a key that `ExplanatoryNote.refs` uses.
- **The rule**: A node of kind `PROVISION` is a passage. A container with text of its own and no units below it is one. A container with text before or between its units has that text as a passage of its own. Numbered paragraphs are not passages, and stay in the one that holds them. A passage is a unit of commentary in XML, a group under one heading in HTML and a section in a PDF. The key is the `uri` of the node when it has one. A node with no `uri` is keyed `<key of the node above>#<n>`, n counted from 1 among its siblings. A key that repeats gets `~2`, `~3` and so on. The breadcrumb is the headings from the top of the note, each as `number: title`.
- **Basis**: C.
- **Evidence**: See N-09, N-12 and N-15 for counts by form.
- **Rating**: Conditional (a unit of commentary is what a reader looks up).
- **Status**: **Open.** A numbered key stays when the note is republished with other passages around it, and a positional key does not.

#### N-14 Joining an HTML note to provisions by heading

- **Where**: `html:heading_refs`, `html:HeadingContext`, `html:_Converter._enclosing_refs`, `html:_with_citations`, `citations:citation_refs`.
- **Purpose**: Join a passage to the provisions its heading names, and to those its text cites, though the pages carry no links.
- **The rule**: The heading, as a whole, must be a label of one of these shapes, then a colon or a spaced dash and a title, or nothing: `Section N`, `Sections N to M`, `Sections N-M`, `Sections N, M and K`, `Section N and Schedule M`, `Schedule N`, `Part N`, `Chapter N`, `Paragraph N`, `Paragraphs N to M`. A number is digits with up to three capital letters. Each group is a link of kind `HEADING`, to `section/N`, `schedule/N`, `part/N`, `part/P/chapter/N`, `schedule/S/part/N` inside a Schedule or `schedule/S/paragraph/N`. The Part and Schedule come from the headings before it, and the context is reset by each division. A Schedule is closed by a section heading whose number is above the highest section named so far (a lower one is a section that the Schedule's commentary is consequential on), by a Chapter and by a Part of the Act. With a Schedule open a `Part N` is a Part of the Schedule if it is below `h2`, if no Part of the Act has been met, if its number is not above the Part of the Act that the commentary is in, or if it has no title; otherwise it is a Part of the Act, which is not nested in the Schedule. A `Paragraph` heading with no Schedule in its context, or whose provision the item does not have, joins the item as a whole. A heading that begins with a bare number (`11: Enforcement`, `66D: Interpretation`) is the section of that number, or the paragraph of the open Schedule, if the item has it, and otherwise a provision that the Act inserts into another Act and joins the item as a whole. Any other heading (no number, a Roman numeral, `Clause`, `Article`, `Regulation`, an amended Act's name) takes the links of the nearest open Part, Chapter or Schedule heading that joined, with that heading as `raw`, and joins the item as a whole if there is none. Every passage under a heading takes its links. A link resolves only if its URI is one of `known`. The text of a passage (not an annex, and no table row) is read for citations in words: `section N`, `Schedule N`, `Part N`, `paragraph N of Schedule M`, `Part N of Schedule M`, `Chapter N of Part M`, with lists and ranges, which are links of kind `EXPLICIT` and role `INLINE`, kept only if the item has the provision. A citation that goes on to another enactment (`of the Finance Act 2014`, `to the 2003 Act`), follows `new` or an amending verb in the sentence, is itself amended (`section 12 is amended`) or names a notice (`section 8 notice`) is not the item's, and a bare `Part N` is not read under a Schedule heading.
- **Basis**: D.
- **Evidence**: Over the 9 Acts, 398 joined headings all resolved to a provision of the item. 308 of 308 section headings had a title that matched the Act's section title (difflib ratio at least 0.6). Section headings covered 189 of the 199 sections of the Acts whose commentary was fully fetched. 51 topic passages took the link of a Part or Schedule heading, and 31 stayed on the item: 18 under a division heading, 6 with no heading above, and 7 under `Paragraph 28B` to `28H`, provisions inserted into another Act.
- **Rating**: Conditional (the commentary is written in the numbering of the Act).
- **Status**: **Open.** Final provisions that sit under a topic heading are not joined by their own number. Bill clause numbers survive in the prose and in the annex of the progress of the Bill, and are not read. Schedule paragraphs named only in prose are not joined.

#### N-15 Reading the text layer of a PDF note

- **Where**: `pdf:parse_pdf`, `pdf:_decode_glyphs`, `pdf:_strip_furniture`, `pdf:_contents_pages`, `pdf:_find_headings`.
- **Purpose**: Read memoranda, executive and policy notes and the PDF of an Act's notes, whose paragraphs are numbered `4.1` or `18.` and grouped by a heading, not by provisions.
- **The rule**: The first `PROBE_PAGES` pages decide, as `route:choose_route` does under `ALL_SCANNED` (F-01): one that includes a scan is not read, whatever recognition layer the scan carries, and one with fewer than `MIN_CHARS` characters has no text layer. Either is a note of form `PDF_RAW` that holds the hash and no text. The check against the item's title is left out. A scanned page after the probe pages, and a page with no text, are left out with a warning. Segments are put in order from the left, which brings a hanging number (`4.1`) back to its text. Page numbers and running headers are removed by their repetition (F-05). Rotated cover pages and the pages of a table of contents are dropped. The `(cid:N)` references of a font with no character map are decoded for six codes that mean a space, an underscore or a bullet, and others are left as they are. Rows become paragraphs that start at a number that continues the numbering, list items, tables and footnotes. A heading is a short block that has no final stop and has a signal: it is larger or smaller than the text, in capitals, centred, numbered `1.` or in title case, and set off by space. A heading with no heading below it is a section (a passage). A numbered paragraph holds the blocks that follow it. A PDF with no heading is one section, or sections of 5 pages if it is long.
- **Basis**: D.
- **Evidence**: Of 172 sample PDFs, 167 were text and 5 raw: 4 EU correction slips and `nisrod_20260204`, all scans with a recognition layer. All 141 in-scope notes were clean. The decoding of `(cid:N)` took the `asc` notes from 0 or 1 recognised numbered paragraphs to 309, 407 and 106.
- **Rating**: Conditional (a heading is told by its style and a short title).
- **Status**: **Open.** Pages after the probe pages that are images, such as annexes of a policy note, are lost and counted in a warning. A glyph that is not in the short list stays in the text.

#### N-16 Joining a PDF note

- **Where**: `pdf:_refs`, `pdf:_heading_refs`.
- **Purpose**: Join the notes of instruments to the item, and the PDF of an Act's notes to its sections.
- **The rule**: A passage of a memorandum, executive note or policy note is joined to the item as a whole. The PDF of an Act's notes is used only when the Act has no XML or HTML note (N-02), and is joined by its headings (`join_headings`): `Section 5: Title`, `Sections 5 to 7`, `Section 5 and Schedule 2`, `Part 1 of Schedule 4`, `Part 2`, `Chapter 1` or `Schedule 3` give a link of kind `HEADING`, resolved if the item has the provision. Any other passage is joined to the item.
- **Basis**: D.
- **Evidence**: Heading links resolved for 281 of 281, 865 of 865, 231 of 231 and 49 of 49 headings on four Acts, and for 327 of 335, 172 of 198 and 377 of 398 on three. A memorandum or policy note describes the instrument as a whole: in 14 sampled memoranda and notes, explicit references that resolved to the instrument's own provisions were found in two long memoranda only.
- **Rating**: Conditional.
- **Status**: **Open.** The causes of the unresolved headings of the three Acts were not classified. The part-of-Act context is kept only for a `Chapter` heading after a `Part`. A passage of a statutory instrument's memorandum is never joined to a regulation.

#### N-17 The records of the explanatory notes index

- **Where**: `build_explanatory_notes:build_explanatory_note_records`, `build_explanatory_notes:_joins`.
- **Purpose**: Make a note record and its passage records in the terms of the provision records, so that the notes of a provision are found by a filter.
- **The rule**: A note has a `note` record (kind `note`: title, kind, form, the hashes of its parsed model and raw files, their addresses) and, if it has text, a `passage` record for each chunk of each passage (`chunking` cuts one that is over the limit). A note with no text has the note record only. A note that the item prints (N-19) is made from the item's model at index time, and its note record has no `model` and no `raw`. An item with no notes of either kind is indexed as no records, which deletes any it had. The text of a passage is the breadcrumb (item title, kind of note, headings above), its heading and its text. The `refs_title` and `refs_inline` keys are the URIs of the roots of the records that its heading names and its text cites, and `refs_container` holds the containers that its heading names. A container that its text cites is in `refs_inline`. `join` is the strongest of `explicit`, `heading` and `item` among the links that found a provision. A link to the item as a whole is not a key. A range is every record between its two ends. A cited URI the item has no provision for is in `ref_unresolved`. The keys are computed against the stored note and the item's parsed model, and are not in the text, so a change to either moves the payload and embeds nothing.
- **Basis**: C.
- **Evidence**: By construction; `../index.md` has the fields.
- **Rating**: Conditional.
- **Status**: **Closed.**

#### N-18 Rooting: provisions that no record holds

- **Where**: `rooting:Rooting`, `rooting:Rooting.locate`.
- **Purpose**: A note cites provisions that are not the root of a record (a subsection, a paragraph of a subsection). Join them to the record that holds them.
- **The rule**: A `Rooting` is made by the walk that makes the provision records. `owner` maps every provision in a record to the record's root, so `section/5/2/a` maps to the record rooted at `section/5`. `containers` holds the parts, chapters and schedules that are in the `ancestors` of records. A cited URI that the item does not hold is tried again without its last segment, until one is held or the address leaves the item, so `section/5/2/a/ii` joins to the nearest provision that has a URI.
- **Basis**: C.
- **Evidence**: See N-10: on the local sample 1.1% of title links and 9.8% of inline links are of a sub-provision whose own URI the item does not hold, and are joined by the walk.
- **Rating**: Conditional (a provision belongs to the record of its nearest ancestor that has a URI).
- **Status**: **Open.** The walk can join a link to a provision that is not the one cited, which is why the raw URI is kept in the note. A range whose end is not after its start joins only to its two ends.

#### N-19 Notes that an instrument prints

- **Where**: `instrument:instrument_notes`, `instrument:_numbered`, `instrument:_refs`, `build_explanatory_notes:build_explanatory_note_records`.
- **Purpose**: The explanatory note and the note as to earlier commencement orders that an instrument prints after its text are not law. Search them as notes of the item, and keep them out of the provision records.
- **The rule**: For each top-level provision of the item's body of kind `EXPLANATORY_NOTE` or `EARLIER_ORDERS` there is an `ExplanatoryNote` of form `instrument` and kind `explanatory_note` or `earlier_orders_note`. It is derived from the item's parsed model when it is indexed and when it is served, and is not stored, so it has no `model` and no `raw` in the index. Its `id` is the provision's `uri` (`<item>/note`, `<item>/earlier-orders` if the source gives none; `~2` for a second with the same address). A printed note that holds no text besides its heading (a revoked instrument keeps its note with elisions only) gives no note, and takes no part in the `~2` numbering. Its `title` is the printed heading, else `Explanatory Note` or `Note as to Earlier Commencement Orders`. The body's node does not keep the printed heading, so that it is printed once. Its date is the date the item was made, and its `urls` the item's page. Its body is one node of kind `PROVISION`, the printed note, so the whole note is one passage keyed by its `id`, and `chunking` splits it if it is over the limit. A numbered paragraph (`P1`, at any depth in the note) becomes a node of kind `PARAGRAPH` with level 1, so that it stays in the passage and prints as `12.`. The links are the citations in the text whose URI is a provision of the item outside the notes (`INLINE`, `EXPLICIT`), without repeats. A passage with none is linked to the item as a whole. The footnotes and resources are those that the text refers to.
- **Basis**: C.
- **Evidence**: In 1,500 local raw CLML files of instruments that print a note: 1,561 notes in 1,498 parsed items (1,501 explanatory notes and 60 notes as to earlier commencement orders), each one passage; 262 print a heading, 26 have numbered paragraphs, 126 have no text (a repealed note keeps its elements with elisions only, and gives no note), 14 have footnotes and 10 have resources. Three `nisi` items print two notes with the same address, which the `~2` separates. Of 2,547 `Citation` and 698 `CitationSubRef` elements in the note nodes of the sample, none names a provision of the item itself, so every passage of the sample is joined to the item as a whole. `uksi/2020/350` (unnumbered paragraphs) is one passage, `uksi/1988/1657` (14 numbered paragraphs) is one passage with `paragraphs` 1 to 14, and `wsi/2018/1` has one note of each kind.
- **Rating**: Conditional (a printed note is read as one unit, which is what a reader looks up).
- **Status**: **Open.** A note's words about `regulation 5` are not read for a link, so the notes of an instrument join to the item only. A footnote reference is carried and a commentary reference is not, since a note has no commentaries.
