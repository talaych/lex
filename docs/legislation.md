## Overview of Lex and legislation

Lex is the name given to a prototype service developed by i.AI, the UK Government's incubator for AI. It indexed UK legislation (from legislation.gov.uk) and case law (from the National Archives' find case law service) and embedded it for hybrid search by AI tools. Lex was never fully developed and rolled out by i.AI.

Here, we specify how a mature Lex should work for UK legislation. The main objective of Lex is to act as a copy of the legislation on legislation.gov.uk with some extra conveniences (such as embeddings) for AI-assisted search.

### UK legislation
For our purposes, legislation is law made by the legislatures of the UK, and some applicable EU law.

We follow legislation.gov.uk (the repository of legislation maintained by the National Archives) in defining legislation in three kinds:
* Primary legislation, which is substantively new law. Often these are referred to as 'statutes', and consists of things like Acts of Parliament, and some Orders in Council.
* Secondary legislation, which is made under the powers conferred in primary legislation.
* EU-derived legislation imported into UK law as part of the UK's EU exit arrangements. [See here for details.](https://www.legislation.gov.uk/eu-legislation-and-uk-law)

Over time, the legislatures of the UK and their jurisdictions have changed, as well as the types of legislation which they create. Putting aside EU-derived legislation, the following table is a useful summary.

| Period | England | Wales | Scotland | Northern Ireland |
|---|---|---|---|---|
| To May 1707 | English Parliament | English Parliament | Old Scottish Parliament | Irish Parliament |
| 1707–1800[^gbstart] | Parliament of Great Britain | Parliament of Great Britain | Parliament of Great Britain | Irish Parliament |
| 1801–1920[^uk] | UK Parliament | UK Parliament | UK Parliament | UK Parliament |
| 1921–1971 | UK Parliament | UK Parliament | UK Parliament | UK Parliament<br>Parliament of Northern Ireland[^stormont] |
| 1972–1998 | UK Parliament | UK Parliament | UK Parliament | UK Parliament (incl direct rule)<br>Northern Ireland Assembly (1974) |
| 1999- | UK Parliament | UK Parliament<br>National Assembly for Wales / Senedd Cymru[^wales] | UK Parliament<br>Scottish Parliament[^scotland] | UK Parliament (incl direct rule)<br>Northern Ireland Assembly[^ni] |

[^gbstart]: The Parliament of Great Britain came into existence on 1 May 1707 (Old Style), which is 12 May 1707 in the modern calendar.

[^uk]: The UK Parliament came into existence on 1 January 1801.

[^stormont]: The Parliament of Northern Ireland gained its powers on 3 May 1921 and was suspended on 30 March 1972.

[^wales]: The National Assembly for Wales first met on 12 May 1999 and gained its powers on 1 July 1999, so 1999 is a transition year. It could initially make secondary legislation only. It could make Measures from 3 May 2007 and Acts from 5 May 2011. It became Senedd Cymru on 6 May 2020, which was only a change of name.

[^scotland]: The Scottish Parliament first met on 12 May 1999 and gained its powers on 1 July 1999, so 1999 is a transition year.

[^ni]: The Northern Ireland Assembly first met in shadow form on 1 July 1998 and gained its devolved powers on 2 December 1999. It is treated here as continuous since 1999, although its powers have been suspended at various times since, the longest period being 2002–2007.

Legislation made by the UK Parliament may have varying extents (UK-wide, England only, Scotland-only, etc), and this can vary from provision to provision within the same piece of legislation.

Measures are a type of more limited primary legislation. Measures historically made by the Assemblies of NI and Wales generally required an Order in Council, and Church Measures (made by the Church Assembly (1920 to 1970) or General Synod (thereafter)) are approved by the UK Parliament's Ecclesiastical Committee.

The table below summarises the different types of legislation by legislature including their acronyms (used on legislation.gov.uk) and (usually) their citation style.

| Legislature | Primary legislation | Citation style | Secondary legislation | Citation style |
|---|---|---|---|---|
| English Parliament | `aep` Acts of the English Parliament (1267–1706) | Regnal year + chapter | — | — |
| Old Scottish Parliament | `aosp` Acts of the Old Scottish Parliament (1424–1707) | Year + chapter, e.g. *Lyon King of Arms Act 1669 (c. 95)* | — | — |
| Parliament of Great Britain | `apgb` Acts of the Parliament of Great Britain (1707–1800) | Regnal year + chapter | — | — |
|  | `gbla` Local Acts of the Parliament of Great Britain (1797–1800) | Regnal year + chapter, e.g. *London Coal Trade Act 1798 (38 Geo. 3 c. 56)* |  |  |
|  | `gbppa` Private and Personal Acts of the Parliament of Great Britain | TBC |  |  |
| Irish Parliament | `aip` Acts of the Old Irish Parliament (1495–1800) | Regnal year + chapter, e.g. *Tolls Act (Ireland) 1705 (4 Anne c. 8)* | — | — |
| UK Parliament | `ukpga` UK Public General Acts (1801–1962) | Regnal year + chapter, e.g. *Statute of Westminster 1931 (22 & 23 Geo. 5 c. 4)* | `uksro` UK Statutory Rules and Orders (to 1947) | TBC |
|  | `ukpga` UK Public General Acts (1963–) | Chapter, e.g. *Data Protection Act 2018 (c. 12)* | `uksi` UK Statutory Instruments (1948–) | S.I. year/number, e.g. *The Detergents Regulations 2005 (S.I. 2005/2469)* |
|  | `ukla` UK Local Acts (1801–) | Regnal year + chapter (to 1962), chapter thereafter, in Roman numerals, e.g. *London Local Authorities Act 1996 (c. ix)* | `ukmo` UK Ministerial Orders (1972–) | Year + No., e.g. *The Wyre Lune Marine Conservation Zone Designation Order 2019 (2019 No. 52)* |
|  |  |  | `ukmd` UK Ministerial Directions (2023–) | Year + No., e.g. *The Exception from the Duty to Publish (Department for Business and Trade) (No. 1) Direction 2023 (2023 No. 1)* |
|  | `ukppa` UK Private and Personal Acts (1834–1987) | Regnal year + chapter (to 1962), chapter thereafter, e.g. *The Hemsworth Estate Act 1861 (24 & 25 Vict. c. 10)* | `nisi` Northern Ireland Orders in Council (1972–)[^nisi] | S.I. + (N.I. n), e.g. *S.I. 2005/860 (N.I. 3)* |
| Parliament of Northern Ireland | `apni` Acts of the Parliament of Northern Ireland (1921–1972) | Chapter (N.I.), e.g. *Criminal Justice Act (Northern Ireland) 1945 (c. 15)* | `nisro` Northern Ireland Statutory Rules and Orders (1922–1973) | TBC |
| Scottish Parliament | `asp` Acts of the Scottish Parliament (1999–) | asp n, e.g. *Human Tissue (Scotland) Act 2006 (asp 4)* | `ssi` Scottish Statutory Instruments (1999–) | S.S.I. year/number, e.g. *The Tuberculosis (Scotland) Order 2005 (S.S.I. 2005/434)* |
| National Assembly for Wales / Senedd Cymru | `mwa` Measures of the National Assembly for Wales (2008–2011) | nawm n, e.g. *NHS (Redress) (Wales) Measure 2008 (nawm 1)* | `wsi` Welsh Statutory Instruments (1999–) | S.I. + (W. n), e.g. *S.I. 2005/1234 (W. 22)* |
|  | `anaw` Acts of the National Assembly for Wales (2012–2020) | anaw n, e.g. *Legislation (Wales) Act 2019 (anaw 4)* |  |  |
|  | `asc` Acts of Senedd Cymru (2020–) | asc n, e.g. *Health and Social Care (Quality and Engagement) (Wales) Act 2020 (asc 1)* |  |  |
| Northern Ireland Assembly | `mnia` Measures of the Northern Ireland Assembly (1974) | Chapter (N.I.), e.g. *Financial Provisions Measure (Northern Ireland) 1974 (c. 2)* | `nisr` Northern Ireland Statutory Rules (1974–) | S.R. year/number, e.g. *The Quarries Regulations (Northern Ireland) 2006 (S.R. 2006/205)* |
|  | `nia` Acts of the Northern Ireland Assembly (2000–) | c. (N.I.), e.g. *Social Security Act (Northern Ireland) 2002 (c. 10)* |  |  |
| Church Assembly (to 1970) / General Synod | `ukcm` Church Measures (1920–) | Measure No., e.g. *Clergy Discipline Measure 2003 (No. 3)* | `ukci` Church Instruments (1991–2016) | Year + No., e.g. *Amending Canon No. 34 (Appointed Day No. 1) Instrument 2016 (2016 No. 1)* |

[^nisi]: Northern Ireland Orders in Council are secondary legislation of the UK Parliament, and we classify them as legislation.gov.uk does. The UK Parliament approves them by affirmative resolution. For most purposes they are treated like primary legislation of Northern Ireland (for example, MPs cannot amend them in Westminster debates). They were made during periods of direct rule.

EU-derived legislation is not made by a UK legislature, so it has its own, shorter table. It is EU legislation as it applied to the UK on 31 December 2020, with any later changes made by the UK applied, and legislation.gov.uk holds only the items it has taken from EUR-Lex. The items keep the EU's own numbering and citation.

| Type | Items | Citation style |
|---|---|---|
| `eur` EU Regulations (1958–2020) | Regulations of the Council, the Commission, and the European Parliament and Council | EU number, e.g. *Regulation (EU) No 575/2013*; *Commission Delegated Regulation (EU) 2015/2438* |
| `eudr` EU Directives (1959–2020) | Directives | EU number, e.g. *Council Directive 2006/112/EC* |
| `eudn` EU Decisions (1953–2020) | Decisions (including those of the ECSC High Authority) | EU number, e.g. *Commission Decision 2011/130/EU* |
| `eut` EU Treaties | The treaties, consolidated (`teu`, `teec`, `euratom`) and the EEA and withdrawal agreements | Name only: a treaty has no year or number and is identified by a short name, e.g. `eut/teu` |

An EU-derived item carries the original EU text as adopted, with UK amendments to it recorded.

Legislation.gov.uk also serves some kinds of document that accompany legislation but are not themselves legislation: draft statutory instruments awaiting parliamentary procedure (`ukdsi` UK Draft Statutory Instruments, `sdsi` Scottish Draft Statutory Instruments, `nidsr` Northern Ireland Draft Statutory Rules, and the registered but empty `wdsi` Welsh Draft Statutory Instruments and `nidsi` Northern Ireland Draft Orders in Council) and UK Impact Assessments (`ukia`, 2005–). A draft is numbered by its ISBN, not by a registered number. An impact assessment is a PDF attached to the legislation it assesses and is not marked up in CLML. Lex does not treat these as legislation.

### Lex as a copy of legislation.gov.uk

Legislation.gov.uk gets legislation from the legislatures and makes their text available to the public. Over time, they add annotations, for example to explain when a provision came into force, what jurisdictions it applies to, or how it was amended by another piece of legislation. Generally, legislation.gov.uk maintains the current form of legislation ('revised form') though some legislation has a full history.

We aim to index legislation in revised form, as currently represented on legislation.gov.uk, and carry all addiitonal data a user could find on legislation.gov.uk, including annotations. Legislation.gov.uk is intended to be complete for primary legislation from 1988 and secondary legislation from 1987. Legislation.gov.uk's type pages mark Northern Ireland Orders in Council as complete from 1987, Church Measures from 1988 and UK Private and Personal Acts from 1946, and the Acts of the English and Old Scottish Parliaments as a selection throughout. For EU-derived legislation, many items from before 1972 have no marked-up text. Additionally, legislation.gov.uk states the following:
> Most pre-1988 primary legislation that is still in force is available on this site, as well as most local, private and personal Acts. In some cases we only have the original published (as enacted) version and no revised version. This occurs if the legislation was wholly repealed before 1991 and therefore was not included in the revised data set when it was extracted from Statutes in Forc

>In addition we hold a selection of secondary legislation from 1948-1986, and selected pre-1948 Statutory Rules and Orders

>An 'as enacted' version of the legislation is published on legislation.gov.uk shortly after it is enacted. Once we have entered all of the impacts on other legislation, and inserted any annotations needed at this stage about commencement or extent, we publish a 'Latest Available (Revised)' version.

>If the primary legislation on legislation.gov.uk has any unapplied effects, we flag them in the 'Changes to Legislation' banner on the website. Clicking on the banner reveals the outstanding changes.

>Once we have analysed the legislation, we tabulate the extracted information about its effects on other legislation and add it to 'Changes to Legislation'. We aim to do this as soon as possible, but it can take up to six weeks if the document is large or if there is a high volume of new legislation.

>We aim to incorporate new amendments into the text of the legislation within three months of those amendments coming into force.

Lex is, in concept, composed of the following parts:
1. A legislation feed scraper, which fetches data from legislation.gov.uk. There should be (a) a bulk scraper which operates on the [atom feeds](https://legislation.github.io/data-documentation/formats/atom.html) and (b) an update scraper which uses the [publication log](https://legislation.github.io/data-documentation/api/publication-log.html) to identify and fetch new changes.
2. A legislation model, which is principaly a thin wrapper around the [Crown legislation markup language (CLML)](https://legislation.github.io/clml-schema/userguide.html). For legislation which does not (yet) have its CLML available, but does have a pdf with machine-readable text, their should be a lightweight fallback; for legislation which has only a non-machine-readable pdf, there should be a heavier fallback. The fallbacks should aim only to create a copy of the limited copy of the legislation.
3. An indexing part, which indexes elements of legislation to facilitate search.
4. An API which wraps around the search endpoints with some additional conveniences.

