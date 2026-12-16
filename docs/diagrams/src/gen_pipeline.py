# Generates pipeline.svg: the scraper's update pass, the stores it uses and the API that reads them.
# usage: uv run --no-project --with pillow python src/gen_pipeline.py pipeline.svg
import sys
from pipeline_lib import (box, box_need, finish, header, lane, label_at, path, rect, stage_lanes,
                          text, width_of, LANE_H)

OUT = sys.argv[1] if len(sys.argv) > 1 else 'pipeline.svg'
W = 2300
TITLE = 'Lex scraper: data pipeline'

DESC = (
    'Outline-only data pipeline diagram for the Lex scraper. An update pass, python -m scraper run --mode update '
    '--index, reads legislation.gov.uk (its publication log, CLML XML, PDFs and explanatory notes) in six stages: '
    'discover, fetch, transcribe, parse, notes and index. It uses four stores. A Postgres state database holds '
    'cursors and per-item state. A raw store, a directory or an Azure Blob container, holds the raw and parsed '
    'copy and is the system of record. Azure OpenAI embeds text and reads scanned PDFs. Qdrant holds the search '
    'index behind the lex_provisions and lex_auxiliary aliases. The API reads Qdrant, the parsed models in the '
    'raw store and Azure OpenAI for query embeddings, and never reads the state database. A register of known '
    'failures keeps items that fail because of their source from failing the run.')

NOTES = [
    'The update pass reads the publication log and the log of associated documents, each from a cursor of its own '
    'for the scope, less a lookback of 7 days by default (`update_lookback_days`). The cursors move forward only '
    'when discovery has finished. The scope is the UK types, and `--include-eu` adds the EU-derived types.',
    'Every stage works on whatever is pending, found by comparing stored hashes and fingerprints. A run that stops '
    'is resumed by the next one, and an item that fails stays pending.',
    'The transcribe stage reads the first 3 pages of a PDF and uses a vision model if they hold under 100 '
    'characters of text, if the text does not match the item’s title, or if any of them is a scan. Otherwise it '
    'uses the text layer.',
    'A page that neither model can read is supplied by hand in `src/scraper/legislation/supplied_pages.toml`, '
    'keyed by the SHA-256 of the PDF and the page number. The file is read from the installed package, so a '
    'deployment needs the new version, and the next run then picks up the item, which stays pending after its '
    'failed transcription. An item already transcribed is read again with `transcribe --redo`.',
    'Explanatory notes are a separate track with their own lease and failure count, so a failing notes fetch never '
    'holds back the item. A note that the site has only in Welsh is kept as a record with no text.',
    'Files are named by content hash and only the latest of each kind is kept. A replaced file is listed as '
    'retired and deleted once the index holds the item as it now is, because the API follows an index record '
    'to the parsed model.',
    'The register of known failures (`known_failures.toml`) is kept by hand and lists items that fail because of '
    'their source, such as a site error or a corrupt PDF. The job still tries them and counts a matching failure '
    'as known. It exits 1 only if another item failed.',
    'Initial loads and re-runs of a scope use `--mode full` or `--mode listing` against the same stores. '
    '`docker compose up -d` runs Postgres and Qdrant locally, on ports 5440 and 6340, and `LEX_EMBEDDING_CACHE` '
    'names an optional directory that keeps embedded vectors by text hash.',
]

y0 = header(W, TITLE,
            'An update pass from legislation.gov.uk into the state database, raw store and Qdrant, read by the API',
            NOTES, ['stage', 'external', 'rw', 'flow'])

AX0, AX1 = 1880, 2270
AW = AX1 - AX0
cx = AX0 + AW / 2
COLS = [275 + 245 * i for i in range(6)]
SW = 230

# ---------------------------------------------------------------- sources and callers
srcA = ('legislation.gov.uk: feeds', [
    'Publication log `/update/legislation/data.feed` and log of associated documents '
    '`/update/associated-documents/data.feed`, both read with `?sort=date&sortorder=descending&page=N`.',
    'A bulk load reads the listing feeds `/{type}/{year}/data.feed?results-count=1000&page=N`.'])
srcB = ('legislation.gov.uk: item files', [
    'Item `/{type}/{year}/{number}/data.xml` (CLML, or metadata only for an item with no CLML text). Its PDF is at '
    'the address that the metadata names.',
    'Explanatory notes `/{type}/{year}/{number}/notes/data.xml`, then `/{type}/{year}/{number}/notes/division/1/'
    'index.htm` and the divisions after it, or the PDF that the metadata names.'])
SRC_Y = y0 + 28
AW1, BX, BW = 475, COLS[1], COLS[5] + SW - COLS[1]
SRC_H = max(box_need(AW1, *srcA, tsize=12), box_need(BW, *srcB, tsize=12))
box(30, SRC_Y, AW1, *srcA, h=SRC_H, tsize=12, sw=3)
box(BX, SRC_Y, BW, *srcB, h=SRC_H, tsize=12, sw=3)
SRC_BOT = SRC_Y + SRC_H

callers = ('HTTP clients', ['OpenAPI schema at `/openapi.json`', 'Interactive description at `/docs`'])
CALL_H = box(AX0, SRC_Y, AW, *callers, tsize=12, gap=0)

# ---------------------------------------------------------------- the job
stages = [
    ('1  discover', ['Reads the publication log from the stored cursor, less a 7-day lookback, for the UK '
                     'types (and EU-derived ones with `--include-eu`), and marks the items it names for a fetch (note§1).']),
    ('2  fetch', ['Downloads the CLML XML and PDFs of marked items, at most 4 requests a second by default. A changed '
                  'content hash decides, then the item is parsed (note§2).']),
    ('3  transcribe', ['PDF-only items are read from the text layer or by a vision model, one request per '
                       'page, as the first 3 pages decide (note§3). A page no model can read comes from '
                       '`supplied_pages.toml` in the package (note§4).']),
    ('4  parse', ['Turns the XML (or transcript) into the Legislation model: all provisions, extent and '
                  'effects, latest version only.']),
    ('5  notes', ['Fetches the notes the log names (and withdrawn ones), parses them and links them to the '
                  'item’s provisions. A Welsh-only note is kept as a record with no text (note§5).']),
    ('6  index', ['Splits provisions and notes into records, embeds only those whose text changed, and '
                  'upserts to Qdrant.']),
]
SH = max(box_need(SW, t, p, gap=0) for t, p in stages)
SF_Y = SRC_BOT + 26
SY = SF_Y + 32
rect(240, SF_Y, 1520, 32 + SH + 22, 1.5)
name = 'Command `python -m scraper run --mode update --index`'
text(660, SF_Y + 19, name, 12, True)
text(660 + width_of(name, 12, True) + 16, SF_Y + 19, '(other modes: `--mode full` and `--mode listing`, note 8)', 11)
for sx, (t, p) in zip(COLS, stages):
    box(sx, SY, SW, t, p, h=SH, gap=0)
for i in range(5):
    path(f'M{COLS[i] + SW},{SY + SH // 2} H{COLS[i + 1]}', end=True)
for xx in (COLS[0] + 115, COLS[1] + 115, COLS[4] + 115):
    path(f'M{xx},{SRC_BOT} V{SY}', end=True)

# ---------------------------------------------------------------- store lanes
SBOT = SY + SH
LY0 = SBOT + 22 + 30
LY = [LY0 + 92 * i for i in range(4)]
lane(LY[0], 'State database: Postgres', ['`LEX_DATABASE_DSN`', 'role: state, cursors, run history'])
lane(LY[1], 'Raw store', ['`LEX_RAW_STORE`: a directory or an', 'Azure Blob container', 'role: system of record'])
lane(LY[2], 'Azure OpenAI', ['`AZURE_OPENAI_ENDPOINT`', 'optional separate endpoint for PDFs', 'role: model service'])
lane(LY[3], 'Qdrant: search index', ['`LEX_QDRANT_URL`', 'aliases lex_provisions, lex_auxiliary',
                                     'role: derived, rebuildable index'])


def lanes(col, items):
    stage_lanes(COLS[col], SBOT, LY, items)


lanes(0, [(0, 'Cursors publication-log and notes-log are read, then moved forward. Items are marked stale.', 'rw')])
lanes(1, [(0, 'Claims stale items and stores the source hash and any failures (note§7).', 'rw'),
          (1, 'Writes raw CLML XML and PDFs, named by content hash (note§6).', 'w')])
lanes(2, [(0, 'Claims PDF items and stores the route and transcript hash.', 'rw'),
          (1, 'Reads the PDF and writes the transcript and a per-page cache (note§4).', 'rw'),
          (2, 'GPT-6 Luna (fallback: Claude Haiku 5.5), low effort, by default (`LEX_VISION_*`).', 'rw')])
lanes(3, [(0, 'Claims items to parse and stores the parse hash and version.', 'rw'),
          (1, 'Reads the XML or transcript and writes the parsed model.', 'rw')])
lanes(4, [(0, 'Note rows, with their own lease and failure count (note§5).', 'rw'),
          (1, 'Reads item XML and writes raw notes and parsed notes.', 'rw')])
lanes(5, [(0, 'indexed and notes_indexed hold each item’s fingerprint. retired lists replaced files (note§6).', 'rw'),
          (1, 'Reads the parsed models and note models.', 'r'),
          (2, 'text-embedding-3-large, 1024 dimensions, set with `AZURE_OPENAI_EMBEDDING_*`. Changed records only.', 'rw'),
          (3, 'Upserts records and vectors (dense and BM25 sparse) into lex_provisions and lex_auxiliary.', 'rw')])

# ---------------------------------------------------------------- the API
LANES_END = LY[3] + LANE_H
box(AX0, LY[0], AW, 'API', [
    'Run with `uvicorn api.app:create_app --factory`.',
    'Searches Qdrant (hybrid dense and BM25 search), reads parsed models and originals from the raw store, and '
    'embeds queries with Azure OpenAI. Keeps no state of its own and never reads the state database.'],
    h=LANES_END - LY[0], label='Downstream consumer', gap=6)
path(f'M{cx:g},{SRC_Y + CALL_H} V{LY[0]}', end=True)
text(cx + 10, (SRC_Y + CALL_H + LY[0]) / 2, 'HTTP queries', 10)


def out(li, ls):
    ay = LY[li] + LANE_H // 2
    path(f'M1745,{ay} H{AX0}', end=True)
    for k, s in enumerate(ls):
        label_at(1812, ay - 8 - (len(ls) - 1 - k) * 12, s)


label_at(1812, LY[0] + 38, 'not read by')
label_at(1812, LY[0] + 50, 'the API')
out(1, ['parsed models,', 'originals'])
path(f'M1745,{LY[2] + 42} H{AX0}', start=True, end=True)
label_at(1812, LY[2] + 22, 'query')
label_at(1812, LY[2] + 34, 'embeddings')
out(3, ['hybrid search'])

# ---------------------------------------------------------------- footnotes
FN = LANES_END + 34
text(30, FN, '`python -m scraper migrate` creates or updates the state database, and `python -m scraper run --mode '
             'update --index` then runs the pass. Settings come from `LEX_*` environment variables.', 11)

finish(OUT, W, FN + 24, TITLE, DESC)
