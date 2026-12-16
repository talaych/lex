# Lex

Lex is a tool for lexical and semantic indexing and searching of a copy of UK legislation from [legislation.gov.uk](https://www.legislation.gov.uk).

### What Lex is

Legislation.gov.uk is the National Archives' repository of UK legislation. Lex contains code to scrape it, keep its scraped copy up to date, and adds some conveniences for AI-assisted search: embeddings, hybrid (keyword and semantic) search, and an API that reads legislation by item, provision, citation or date.

Lex holds the latest revised form of each item, with the data a user can see on legislation.gov.uk: extent, commencement and in-force dates, annotations, unapplied changes and explanatory notes. Legislation that is only available as a PDF is read from its text layer or transcribed by a vision model, which gives a more limited copy.

`docs/legislation.md` sets out what we mean by legislation and what Lex should do. The scope is UK legislation only: primary, secondary and EU retained, of every legislature and era that legislation.gov.uk covers.

There are four parts:
* a scraper of the [Atom feeds](docs/feeds.md) of legislation.gov.uk ([scraper.md](docs/scraper.md))
* a legislation model over [Crown legislation markup language (CLML)](https://legislation.github.io/clml-schema/userguide.html)
* a [vector store](docs/index.md) in [Qdrant](https://qdrant.tech), with a store of the raw XML or PDF as a long stop
* and an [API](docs/api.md) to access the data

### About this fork

Lex began as a prototype by [i.AI](https://github.com/i-dot-ai/lex), the UK government's incubator for AI, covering legislation and case law. This fork develops Lex for UK legislation alone, correcting various gaps in the coverage.

## Quickstart

You need Python 3.12, [uv](https://docs.astral.sh/uv/) and Docker.

### Run it locally

Start Postgres (for the scraper's state) and Qdrant (for the index), on ports 5440 and 6340:

```bash
uv sync
docker compose up -d
```

Create a `.env` file (it is not committed):

```bash
LEX_DATABASE_DSN=postgresql://lex:lex@localhost:5440/lex
LEX_RAW_STORE=/absolute/path/to/a/raw/store/directory
```

Create the state database, load a small scope, and make it searchable:

```bash
uv run --env-file .env python -m scraper migrate
uv run --env-file .env python -m scraper run --types asp --years 2020 --index --no-dense
uv run --env-file .env python -m scraper publish
uv run --env-file .env python -m scraper publish --explanatory-notes
```

Then start the API and open <http://localhost:8000/docs>:

```bash
uv run --env-file .env uvicorn api.app:create_app --factory --port 8000
```

`--no-dense` builds a keyword-only index, so no embedding service is needed. Items that are only available as a scanned PDF need a vision model; without one they stay pending in the transcribe stage.

### Point it at your own resources

Every setting is an environment variable; [scraper.md](docs/scraper.md#scope) lists them all.

| Resource | Variables |
|---|---|
| Postgres | `LEX_DATABASE_DSN` |
| Raw store: a directory, or an Azure blob container | `LEX_RAW_STORE` (`az://account/container`, reached with the default Azure credentials or `AZURE_STORAGE_CONNECTION_STRING`) |
| Qdrant | `LEX_QDRANT_URL`, `LEX_QDRANT_API_KEY` |
| Embeddings (Azure OpenAI) | `AZURE_OPENAI_ENDPOINT`, `AZURE_OPENAI_API_KEY`, optionally `AZURE_OPENAI_EMBEDDING_DEPLOYMENT` and `AZURE_OPENAI_EMBEDDING_TPM` |
| Vision model for PDFs | `LEX_VISION_*`, and `AZURE_OPENAI_PDF_ENDPOINT` and `AZURE_OPENAI_PDF_API_KEY` if it is not on the embeddings resource |

The API reads `LEX_RAW_STORE`, `LEX_QDRANT_URL` and `LEX_QDRANT_API_KEY`, and the embedding variables for semantic search. `docker build -t lex-api .` builds an image that runs the API, and the same image runs the scraper with `python -m scraper`.

### Load and update legislation

Run `migrate` first after each upgrade. A run that stops can be run again: it carries on from where it stopped.

A partial load: a scope of types, years or items:

```bash
python -m scraper run --types ukpga,uksi --years 2000-2010 --index
python -m scraper run --ids ukpga/2018/12,uksi/2016/679 --index
```

The first load into a new index needs `publish` (and `publish --explanatory-notes`) afterwards, to point the API at it; later loads into the same index do not.

A full load, of everything including EU-derived legislation. This takes days at the site's rate limit, and transcribing old PDFs has a cost. If it stops, carry on in `listing` mode, which does not fetch again what is held:

```bash
python -m scraper run --include-eu --index
python -m scraper run --mode listing --include-eu --index
python -m scraper publish
python -m scraper publish --explanatory-notes
```

The nightly update reads the publication log since the last update of the same scope:

```bash
python -m scraper migrate && python -m scraper run --mode update --include-eu --index
```

A run exits 1 if any item failed. `scripts/check_status.py` shows what is pending and what failed; [scraper.md](docs/scraper.md#common-tasks) covers other tasks, such as a parser change.

## Licence

The code is under the MIT licence (see `LICENCE`). Legislation from legislation.gov.uk is Crown copyright and available under the [Open Government Licence](https://www.nationalarchives.gov.uk/doc/open-government-licence/version/3/).
