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
| English Parliament | `aep` Acts of the English Parliament | Regnal year + chapter | — | — |
| Old Scottish Parliament | `aosp` Acts of the Old Scottish Parliament | TBC | — | — |
| Parliament of Great Britain | `apgb` Acts of the Parliament of Great Britain | Regnal year + chapter | — | — |
|  | `gbla` Local Acts of the Parliament of Great Britain | TBC |  |  |
| Irish Parliament | `aip` Acts of the Old Irish Parliament | TBC | — | — |
| UK Parliament | `ukpga` UK Public General Acts (1801–1962) | Regnal year + chapter, e.g. *Statute of Westminster 1931 (22 & 23 Geo. 5 c. 4)* | `uksro` UK Statutory Rules and Orders (to 1947) | TBC |
|  | `ukpga` UK Public General Acts (1963–) | Chapter, e.g. *Data Protection Act 2018 (c. 12)* | `uksi` UK Statutory Instruments (1948–) | S.I. year/number, e.g. *The Detergents Regulations 2005 (S.I. 2005/2469)* |
|  | `ukla` UK Local Acts | Chapter in Roman numerals, e.g. *London Local Authorities Act 1996 (c. ix)* | `ukmo` UK Ministerial Orders | TBC |
|  | `ukppa` UK Private and Personal Acts | TBC | `nisi` Northern Ireland Orders in Council (1972–)[^nisi] | S.I. + (N.I. n), e.g. *S.I. 2005/860 (N.I. 3)* |
| Parliament of Northern Ireland | `apni` Acts of the Parliament of Northern Ireland (1921–1972) | TBC | `nisro` Northern Ireland Statutory Rules and Orders (1922–1973) | TBC |
| Scottish Parliament | `asp` Acts of the Scottish Parliament (1999–) | asp n, e.g. *Human Tissue (Scotland) Act 2006 (asp 4)* | `ssi` Scottish Statutory Instruments (1999–) | S.S.I. year/number, e.g. *The Tuberculosis (Scotland) Order 2005 (S.S.I. 2005/434)* |
| National Assembly for Wales / Senedd Cymru | `mwa` Measures of the National Assembly for Wales (2008–2011) | nawm n, e.g. *NHS (Redress) (Wales) Measure 2008 (nawm 1)* | `wsi` Welsh Statutory Instruments (1999–) | S.I. + (W. n), e.g. *S.I. 2005/1234 (W. 22)* |
|  | `anaw` Acts of the National Assembly for Wales (2012–2020) | anaw n, e.g. *Legislation (Wales) Act 2019 (anaw 4)* |  |  |
|  | `asc` Acts of Senedd Cymru (2020–) | asc n, e.g. *Health and Social Care (Quality and Engagement) (Wales) Act 2020 (asc 1)* |  |  |
| Northern Ireland Assembly | `mnia` Measures of the Northern Ireland Assembly (1974) | TBC | `nisr` Northern Ireland Statutory Rules (1974–) | S.R. year/number, e.g. *The Quarries Regulations (Northern Ireland) 2006 (S.R. 2006/205)* |
|  | `nia` Acts of the Northern Ireland Assembly | c. (N.I.), e.g. *Social Security Act (Northern Ireland) 2002 (c. 10)* |  |  |
| Church Assembly (to 1970) / General Synod | `ukcm` Church Measures (1920–) | Measure No., e.g. *Clergy Discipline Measure 2003 (No. 3)* | `ukci` Church Instruments | TBC |

[^nisi]: Northern Ireland Orders in Council are secondary legislation of the UK Parliament, and we classify them as legislation.gov.uk does. The UK Parliament approves them by affirmative resolution. For most purposes they are treated like primary legislation of Northern Ireland (for example, MPs cannot amend them in Westminster debates). They were made during periods of direct rule.

### Lex as a copy of legislation.gov.uk

Legislation.gov.uk gets legislation from the legislatures and makes their text available to the public. Over time, they add annotations, for example to explain when a provision came into force, what jurisdictions it applies to, or how it was amended by another piece of legislation. Generally, legislation.gov.uk maintains the current form of legislation ('revised form') though some legislation has a full history.

We aim to index legislation in revised form, as currently represented on legislation.gov.uk, and carry all addiitonal data a user could find on legislation.gov.uk, including annotations. Legislation.gov.uk is intended to be complete for primary legislation from 1988 and secondary legislation from 1987. Additionally, they state the following:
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

