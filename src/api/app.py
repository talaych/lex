"""The FastAPI application: search over provisions and documents, and reads of one document.

Search is served from the index. Everything about one document that the index does not hold (its
metadata, structure, text, a provision, its defined terms) is read from the parsed model that the
index points to. A document is chosen with the `item` query parameter, a path such as
`ukpga/2018/12` or `ukpga/Geo5/22-23/4`, or any legislation.gov.uk URI of the item or of one of
its provisions; a query parameter is used because those paths have a varying number of segments.

Run it with `uvicorn api.app:create_app --factory`.
"""

from __future__ import annotations

import asyncio
import logging
import os
import time
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from typing import Annotated

import httpx
from fastapi import Depends, FastAPI, HTTPException, Query, Request, Response
from fastapi.encoders import jsonable_encoder
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from qdrant_client import AsyncQdrantClient
from qdrant_client.http.exceptions import ResponseHandlingException, UnexpectedResponse

from api import outline, resolve, schemas
from api.config import Settings
from api.documents import Documents
from api.explanatory_notes import (
    ExplanatoryNotesUnavailable,
    ExplanatoryNotes,
    NoText,
    explains,
    group,
    link,
    passage_out,
    provision_explanatory_notes,
    ref,
)
from api.resolve import Ambiguous, Catalogue
from api.search import (
    search_content,
    search_explanatory_notes,
    search_legislation,
    search_provisions,
    summary,
)
from index.embed import EmbeddingError, OpenAIEmbedder
from index.reader import Filters, RankDepthError, Searcher
from model.identity import LegislationId
from model.legislation import Legislation, LegislationMetadata
from utils.blobs import open_raw_store

logger = logging.getLogger(__name__)

# What a client is told to do after a failure to reach Qdrant or the embedding service: retry in
# this many seconds.
_RETRY_AFTER = "5"
# How long the counts of the coverage are kept, in seconds.
_COVERAGE_TTL = 600

_FORMAT = Annotated[
    outline.Format,
    Query(
        description=(
            "`text` (default) has no amendment notes or footnotes; `markdown` has them: use it when"
            " amendments matter. `html` is a fragment, the largest."
        )
    ),
]
_NOTE = Annotated[
    str,
    Query(description="A note's identity, as `GET /legislation/notes` gives it.", min_length=1),
]
_ITEM = Annotated[
    str,
    Query(
        description=(
            "The item's path from `/legislation/resolve` (`ukpga/2018/12`), or a legislation.gov.uk"
            " URI of the item or a provision. A date or `/enacted` suffix is ignored."
        )
    ),
]

_DESCRIPTION = """\
UK legislation as published on legislation.gov.uk: Acts, statutory instruments and other items,
and the EU-derived items that the UK retained. Not case law, guidance, bills or Welsh-language text. Only the
latest version of each item is held: there is no text as at a past date, so answer "currently"
and point to legislation.gov.uk for earlier versions.

## Workflow

1. A citation, title or path: `GET /legislation/resolve?q=` (`2006 c. 46`, `S.I. 2015/1810`,
   `Children Act 1989`, `Regulation (EU) 2016/679`). Search does not resolve citations. Its `item` path (`ukpga/2018/12`;
   `ukpga/Geo5/22-23/4` for an Act before 1963) is the `item` of the other endpoints.
2. Search: `/legislation/search` finds items by name or subject; `/legislation/search/content`
   which items deal with a topic; `/provisions/search` provisions; `/notes/search` explanatory
   notes. `filters.made_under` finds instruments made under an Act or provision (about 90% of
   instruments). A search returns the nearest matches even when nothing answers: check that the
   item or provision does, and that it is UK law and in force. Instruments of one subject
   crowd each other out, so resolve the item first and search with `filters.items`.
3. Read: `/legislation/contents` first, then `/legislation/provisions?uri=` for the provisions
   wanted. `/legislation/text` of a whole Act is megabytes: avoid it. `/legislation/definitions`
   with `term=`. `/legislation/notes/passages` for the notes on a provision. `GET /legislation`
   for metadata, `currency` and, for an instrument, the powers it is made under.

## Reading results

- In force: a provision's `in_force` is for today; null means not known, not out of force. `start`
  is when the current text took effect, not commencement. The `in_force` filter keeps provisions
  that are not known to be out of force, null ones included. `GET /legislation` has `currency`
  for the whole item; `revised` false means text as made, with no changes applied.
- Amendments: format `text` (the default) leaves out the notes. Use `markdown`, or the
  `commentaries` of a provision, for how, when and by what it changed. Types: `F` textual
  amendment, `C` modification, `I` commencement, `M` marginal citation, `E` extent, `P`
  subordinate legislation made, `X` editorial.
- Extent: null means unknown, not UK-wide. It is where the provision extends, not where it
  applies. England and Wales are one jurisdiction.
- Source: `clml` is the site's own data. `pdf_text` and `pdf_vision` (a model's transcription)
  are limited copies: no extent, dates, status or notes, and possible errors or text of a
  neighbouring item. Check amounts, dates and numbers in `/legislation/original` at the
  provision's `page`, and say so when quoting transcribed text.
- EU items (`eur` regulations, `eudr` directives, `eudn` decisions, `eut` treaties, which have no
  year, so a year filter drops them) are the texts on legislation.gov.uk as the UK revised them:
  `eur/2016/679` is the UK GDPR, which is not the EU text and has different articles in places.
  Cite them as the EU does (`Regulation (EC) No 1907/2006`, `Directive 2000/78/EC`), in either
  order of year and number; nicknames (GDPR, REACH) are not citations. Items from before about
  2005 are mostly PDF copies, which have no `in_force`: use `source_kinds: ["clml"]` with
  `in_force` to leave them out.
- An item that has no provision text, because its latest version is repealed or revoked in full,
  says so in the `note` of its resolve candidate and in the `detail` of `/legislation/text`.
- Explanatory notes are not law and describe the item as enacted. No notes found is not evidence
  that there is no explanation.

## Errors

The body is JSON with `detail`. 404: not held, no such provision, or a path that fits several
items (the message lists them): use `/legislation/resolve` or `/legislation/coverage`. 422: the
request is wrong (a value not allowed, an unknown field, a filter outside `filters`): the message
says what to change. 503: retry after a few seconds. 409: a note with no text. 500: unexpected.
"""


def create_app(settings: Settings | None = None) -> FastAPI:
    """Makes the application.

    Args:
        settings: Where the index and the stored models are. Read from the environment if absent.
    """
    settings = settings or Settings.from_env()

    @asynccontextmanager
    async def lifespan(app: FastAPI) -> AsyncIterator[None]:
        client = AsyncQdrantClient(
            url=settings.qdrant_url,
            api_key=settings.qdrant_api_key,
            timeout=settings.qdrant_timeout,
        )
        embedder = OpenAIEmbedder.from_env() if "AZURE_OPENAI_API_KEY" in os.environ else None
        searcher = Searcher(client, settings.index_name, embedder)
        store = open_raw_store(settings.raw_store)
        catalogue = Catalogue(client, settings.index_name)
        catalogue.start()
        app.state.searcher = searcher
        app.state.catalogue = catalogue
        app.state.documents = Documents(searcher, store, settings.document_cache_size, catalogue)
        app.state.explanatory_notes = ExplanatoryNotes(
            Searcher(client, settings.auxiliary_index_name, embedder),
            client,
            settings.auxiliary_index_name,
            store,
            app.state.documents,
            settings.document_cache_size,
        )
        yield
        await catalogue.stop()
        await client.close()

    app = FastAPI(
        title="Lex",
        summary="Search and read UK legislation, as published on legislation.gov.uk.",
        description=_DESCRIPTION,
        lifespan=lifespan,
    )

    @app.exception_handler(ExplanatoryNotesUnavailable)
    async def explanatory_notes_unavailable(
        request: Request, error: ExplanatoryNotesUnavailable
    ) -> JSONResponse:
        return JSONResponse({"detail": f"{error}; notes cannot be read yet"}, status_code=503)

    @app.exception_handler(RankDepthError)
    async def rank_depth(request: Request, error: RankDepthError) -> JSONResponse:
        return JSONResponse({"detail": str(error)}, status_code=422)

    @app.exception_handler(RequestValidationError)
    async def invalid_request(request: Request, error: RequestValidationError) -> JSONResponse:
        """Answers 422 as FastAPI does, with the value that a choice of values did not allow."""
        details = jsonable_encoder(error.errors())
        for detail in details:
            if detail["type"] == "literal_error":
                detail["msg"] = f"{detail['input']!r} is not allowed. {detail['msg']}"
        return JSONResponse({"detail": details}, status_code=422)

    @app.exception_handler(ResponseHandlingException)
    @app.exception_handler(httpx.TransportError)
    @app.exception_handler(EmbeddingError)
    async def backend_unavailable(request: Request, error: Exception) -> JSONResponse:
        logger.warning("a backend request failed on %s: %r", request.url.path, error)
        return JSONResponse(
            {"detail": "the search index did not answer in time or at all; retry in a few seconds"},
            status_code=503,
            headers={"Retry-After": _RETRY_AFTER},
        )

    @app.exception_handler(UnexpectedResponse)
    async def backend_failed(request: Request, error: UnexpectedResponse) -> JSONResponse:
        if error.status_code < 500:
            return await unexpected(request, error)
        return await backend_unavailable(request, error)

    @app.exception_handler(Exception)
    async def unexpected(request: Request, error: Exception) -> JSONResponse:
        """Answers any error that no other handler takes with a JSON 500; the error is still logged."""
        return JSONResponse({"detail": "internal server error"}, status_code=500)

    @app.exception_handler(Ambiguous)
    async def ambiguous_item(request: Request, error: Ambiguous) -> JSONResponse:
        return JSONResponse({"detail": str(error)}, status_code=404)

    _routes(app)
    build_schema = app.openapi

    def openapi() -> dict:
        """Returns the OpenAPI schema without the models that no endpoint uses."""
        schema = build_schema()
        models = schema["components"]["schemas"]
        used: set[str] = set()
        pending = [schema["paths"]]
        while pending:
            node = pending.pop()
            if isinstance(node, dict):
                name = node.get("$ref", "").removeprefix("#/components/schemas/")
                if name and name not in used:
                    used.add(name)
                    pending.append(models[name])
                pending.extend(node.values())
            elif isinstance(node, list):
                pending.extend(node)
        for name in set(models) - used:
            del models[name]
        return schema

    app.openapi = openapi
    return app


def _searcher(request: Request) -> Searcher:
    return request.app.state.searcher


def _documents(request: Request) -> Documents:
    return request.app.state.documents


def _catalogue(request: Request) -> Catalogue:
    return request.app.state.catalogue


def _explanatory_notes(request: Request) -> ExplanatoryNotes:
    return request.app.state.explanatory_notes


_SEARCHER = Annotated[Searcher, Depends(_searcher)]
_DOCUMENTS = Annotated[Documents, Depends(_documents)]
_CATALOGUE = Annotated[Catalogue, Depends(_catalogue)]
_EXPLANATORY_NOTES = Annotated[ExplanatoryNotes, Depends(_explanatory_notes)]


def _path(value: str) -> str:
    """Returns the path of the item that a value names."""
    try:
        return LegislationId.parse(value).path
    except ValueError:
        raise HTTPException(422, f"not a legislation identifier: {value!r}") from None


def _address(value: str) -> outline.Address:
    """Reads an item, or a provision of one, from an address; see `outline.parse_address`."""
    try:
        return outline.parse_address(value)
    except ValueError:
        raise HTTPException(422, f"not a legislation identifier: {value!r}") from None


def _no_text(document: Legislation) -> str | None:
    """Says that an item has no text here and where to read it, or None if it has some."""
    path = document.id.path
    if not document.has_text:
        return (
            f"{path} has no text here: the source holds its metadata only. Read it at"
            f" https://www.legislation.gov.uk/{path}"
        )
    if all(p.is_repealed for p in document.walk()):
        return (
            f"{path} has no text in its latest version: every provision is repealed or revoked."
            f" Earlier versions are at https://www.legislation.gov.uk/{path}"
        )
    return None


def _not_found(
    document: Legislation, uri: str | None, regions: tuple[str, ...] = ()
) -> HTTPException:
    """Returns the 404 for a provision that the item does not have, or for why it has no text."""
    if (detail := _no_text(document)) is not None:
        return HTTPException(404, detail)
    if uri is None:
        return HTTPException(404, "no such provision")
    where = f" that extends to {'+'.join(regions)}" if regions else ""
    return HTTPException(404, f"no provision {uri}{where}")


def _named(document: Legislation, value: str, address: outline.Address) -> list[outline.Located]:
    """Returns the provisions that an address names, or raises the 404 for why there are none."""
    uri = _rebased(address.uri, value, document)
    found = outline.find(document, uri=uri, regions=address.regions)
    if not found:
        raise _not_found(document, uri, address.regions)
    return found


async def _load(documents: Documents, item: str) -> Legislation:
    """Returns an item's parsed document, or raises the HTTP error for why there is none."""
    path = _path(item)
    try:
        legislation = await documents.get(path)
    except LookupError as error:
        raise HTTPException(503, f"{error}; the item may be being updated") from None
    if legislation is None:
        raise HTTPException(404, f"{path} is not in the index")
    return legislation


async def _coverage(searcher: Searcher) -> schemas.Coverage:
    """Counts the items in the index by type and year, and by source of text."""
    documents = Filters(kinds=["document"])
    by_type, sources = await asyncio.gather(
        searcher.counts("type", documents), searcher.counts("source_kind", documents)
    )
    codes = sorted(str(code) for code in by_type)
    years = await asyncio.gather(
        *(searcher.counts("year", Filters(kinds=["document"], types=[code])) for code in codes)
    )
    return schemas.Coverage(
        items=sum(by_type.values()),
        types=[
            schemas.TypeCoverage(
                type=code,
                items=by_type[code],
                years={int(y): n for y, n in sorted(counts.items())},
            )
            for code, counts in zip(codes, years)
        ],
        source_kinds={str(kind): n for kind, n in sources.items()},
    )


def _rebased(uri: str | None, item: str, document: Legislation) -> str | None:
    """Returns a provision URI with the item that it names replaced by the one that was found.

    They differ when the path asked for was an alias of the item.
    """
    asked = _path(item)
    if uri is None or asked == document.id.path:
        return uri
    return uri.replace(f"/id/{asked}", f"/id/{document.id.path}", 1)


def _routes(app: FastAPI) -> None:
    # The coverage is counted over the whole index, which is slow, so it is kept for a while. One
    # request counts it while the others wait for the result.
    coverage_held: dict[str, tuple[float, schemas.Coverage]] = {}
    coverage_lock = asyncio.Lock()

    @app.get("/health")
    async def health(searcher: _SEARCHER, explanatory_notes: _EXPLANATORY_NOTES) -> dict[str, str]:
        """Checks that the index can be read, and says which embedding it holds.

        `notes` says whether the notes collection exists. The other endpoints do not need it.
        """
        try:
            spec = await searcher.spec()
        except Exception as error:
            logger.exception("health check failed")
            raise HTTPException(503, f"the index cannot be read: {error}") from None
        return {
            "status": "ok",
            "embedding": spec.id,
            "notes": "ok" if await explanatory_notes.available() else "unavailable",
        }

    @app.get("/legislation/coverage", tags=["legislation"])
    async def coverage(searcher: _SEARCHER) -> schemas.Coverage:
        """Says what the index holds: the number of items by type and year, and by source of text.

        Use it when an item is a 404, to see whether its type and year are held at all (the index
        may not hold all of legislation.gov.uk, and EU-derived items are still being added). The
        counts are kept for ten minutes.
        """
        async with coverage_lock:
            held = coverage_held.get("value")
            if held is None or time.monotonic() - held[0] > _COVERAGE_TTL:
                coverage_held["value"] = (time.monotonic(), await _coverage(searcher))
            return coverage_held["value"][1]

    @app.post("/provisions/search", tags=["search"])
    async def provisions_search(
        request: schemas.ProvisionSearch, searcher: _SEARCHER
    ) -> list[schemas.ProvisionHit]:
        """Finds provisions (sections, articles, rules, schedule paragraphs) by meaning and words.

        Use it for "what does the law say about X". To find an item by name use
        `/legislation/search`; for "which Acts deal with X", `/legislation/search/content`. It
        returns the nearest provisions even when none is relevant, and includes repealed and
        EU-derived items unless filtered (`in_force`, `categories`): check each against the
        question. `text` is plain text without amendment notes and cut at 2,000 characters: read the
        provision with `GET /legislation/provisions?uri=`, in `markdown` where amendments matter.
        Put filters inside `filters`. `in_force` of a hit is null when not known (an item as made,
        or from a PDF).
        """
        return await search_provisions(searcher, request)

    @app.post("/legislation/search", tags=["search"])
    async def legislation_search(
        request: schemas.LegislationSearch, searcher: _SEARCHER
    ) -> list[schemas.LegislationHit]:
        """Finds items by title, long title and subjects.

        Use it for an item you can name only in part, or to list the items on a subject; put the
        year in the query if known. It does not resolve a citation or an exact title (use
        `/legislation/resolve`) and does not look at provisions (use `/legislation/search/content`).
        It returns near matches even when no item fits: check each `document.title`, `type` and
        `year`. It includes repealed items (see `document.in_force`) and EU-derived ones unless
        filtered.
        """
        return await search_legislation(searcher, request)

    @app.post("/legislation/search/content", tags=["search"])
    async def legislation_search_content(
        request: schemas.ContentSearch, searcher: _SEARCHER
    ) -> list[schemas.LegislationHit]:
        """Finds items by what their provisions say, with their best provisions.

        Use it for "which Acts or instruments deal with X"; not to find an item by name. An item
        ranks by its best provision. It returns the nearest items even when none is relevant: read
        the provisions returned to check. The list is grouped from the best 1,000 provisions, so it
        can end before `offset` plus `limit`. It includes repealed and EU-derived items unless
        filtered.
        """
        return await search_content(searcher, request)

    @app.post("/notes/search", tags=["search"])
    async def explanatory_notes_search(
        request: schemas.ExplanatoryNoteSearch, explanatory_notes: _EXPLANATORY_NOTES
    ) -> list[schemas.ExplanatoryNoteHit]:
        """Finds passages of explanatory notes, memoranda and policy notes, by what they say.

        Use it for the intent or policy background of an Act or instrument, including the note an
        instrument prints after its text (form `instrument`). Notes are not law and describe the
        item as enacted, so check the provision itself; not every item has notes, and no hit is not
        evidence that there is no explanation. A result is a passage (`passage_url` reads it whole)
        or, for a PDF note with no text, the note found by its title. For the notes on one provision
        use `GET /legislation/notes/passages`; to search the provisions use `/provisions/search`.
        """
        return await search_explanatory_notes(explanatory_notes, request)

    @app.get("/legislation/resolve", tags=["legislation"])
    async def legislation_resolve(
        q: Annotated[
            str,
            Query(
                description=(
                    "A citation (`2006 c. 46`, `S.I. 2015/1810`, `Regulation (EU) 2016/679`), a title"
                    " (`Children Act 1989`) or a path or address, optionally with a provision (`section 3 of ...`)."
                ),
                min_length=1,
                max_length=300,
            ),
        ],
        catalogue: _CATALOGUE,
        searcher: _SEARCHER,
        documents: _DOCUMENTS,
        limit: Annotated[int, Query(ge=1, le=200, description="The most candidates to list.")] = 20,
    ) -> resolve.Resolution:
        """Finds the item that a citation, a title or a path names.

        Use it, not a search, when you have a citation or exact title and need the `item` path that
        the other endpoints take: `2006 c. 46`, `22 & 23 Geo. 5 c. 4`, `S.I. 2015/1810`, `S.S.I.
        2002/59`, `S.I. 2020/16 (W. 7)`, `S.R. 1997 No. 12`, `2018 asp 8`, `Regulation (EC) No 1907/2006`, `Directive 2000/78/EC`,
        `Children Act 1989`, or an address, optionally with a provision (`section 3 of ...`). `candidates` have that
        citation or title; `ambiguous` means that several do (a title without a year, a citation
        that fits several types): choose by `year` and `type`. If none has it, `resolved` is false,
        and candidates with `how` `search` are near matches, not what was asked for. Pre-1963 Acts
        have regnal paths (`ukpga/Geo5/22-23/4`).
        """
        return await resolve.resolve(q, catalogue, searcher, documents, limit=limit)

    @app.get("/legislation", tags=["legislation"])
    async def legislation(
        item: _ITEM,
        documents: _DOCUMENTS,
        catalogue: _CATALOGUE,
        effects: Annotated[
            bool,
            Query(
                description=(
                    "List the unapplied effects. They can make the response several hundred"
                    " kilobytes, so by default only `unapplied_effects_count` is given."
                )
            ),
        ] = False,
    ) -> schemas.ItemMetadata:
        """Returns everything about an item except its text.

        Includes `source`, `has_text` (false: no text here), dates, `extent` and `status` of the
        whole item, and `currency`: whether the item as a whole is in force, and how that is known.
        `revised` false means the text is as made, with no later changes applied. For an instrument,
        `made_under` names the Acts, instruments and provisions its enacting text says it is made
        under (about 90% of instruments; incomplete where the parent is not held or the text names
        none). `unapplied_effects` are changes the site has recorded but not yet applied to the text
        (not the same as not in force): they are counted in `unapplied_effects_count` and listed
        only with `effects=true`, as an amended Act has hundreds. Only the latest version is held.
        """
        document = await _load(documents, item)
        values = {name: getattr(document, name) for name in LegislationMetadata.model_fields}
        count = len(document.unapplied_effects)
        values["unapplied_effects"] = document.unapplied_effects if effects else None
        snapshot = await catalogue.snapshot()
        return schemas.ItemMetadata.model_construct(
            **values,
            unapplied_effects_count=count,
            currency=outline.item_currency(document),
            made_under=await asyncio.to_thread(outline.made_under, document, snapshot),
        )

    @app.get(
        "/legislation/original",
        tags=["legislation"],
        response_class=Response,
        responses={200: {"content": {"application/xml": {}, "application/pdf": {}}}},
    )
    async def original(item: _ITEM, documents: _DOCUMENTS) -> Response:
        """Returns the file the item was made from: its CLML, or its PDF if it has no CLML text.

        Use it to check a PDF-sourced item (`source` `pdf_text` or `pdf_vision`): open the PDF at
        the provision's `page`. It is the latest version, not the as-enacted one. The file is
        untrusted data, served so that it is never run or sniffed.
        """
        path = _path(item)
        try:
            found = await documents.original(path)
        except LookupError as error:
            raise HTTPException(503, f"{error}; the item may be being updated") from None
        if found is None:
            raise HTTPException(404, f"{path} is not in the index")
        return Response(
            found.data,
            media_type=found.media_type,
            headers={
                "Content-Disposition": f'inline; filename="{found.filename}"',
                "ETag": f'"{found.digest}"',
                "X-Content-Type-Options": "nosniff",
                "Content-Security-Policy": "default-src 'none'; sandbox",
            },
        )

    @app.get("/legislation/contents", tags=["legislation"])
    async def contents(
        item: _ITEM,
        documents: _DOCUMENTS,
        level: Annotated[
            int,
            Query(
                ge=0,
                le=7,
                description="The deepest level shown: 0 containers only, 1 adds sections or articles.",
            ),
        ] = 1,
    ) -> schemas.Contents:
        """Returns the structure of an item: its parts, chapters, schedules and provisions.

        Read this before the text of a large Act. Each node has its `uri` (for
        `/legislation/provisions`), `extent`, `status` and `in_force`. `level` is the deepest
        numbered provision shown (default 1: sections or articles; 0 only the containers). A large
        Act's structure is hundreds of kilobytes: give a part's or schedule's URI as `item`
        (`.../part/2`) for the structure below it only. A provision with concurrent versions for
        other extents is listed once for each, with its `extent` and `variant` suffix
        (`.../section/34/scotland`).
        """
        document = await _load(documents, item)
        address = _address(item)
        within = _named(document, item, address) if address.uri else None
        return schemas.Contents(
            document=summary(_summary_fields(document)),
            contents=outline.contents(document, level, within=within),
            detail=_no_text(document),
        )

    @app.get("/legislation/text", tags=["legislation"])
    async def text(item: _ITEM, documents: _DOCUMENTS, format: _FORMAT = "text") -> schemas.Text:
        """Returns the whole text of an item. A long Act is megabytes.

        Do not use it to answer a question about a section: find it with `/provisions/search`, list
        the structure with `/legislation/contents`, and read it with `/legislation/provisions`. If
        `item` is the URI of a provision, part or schedule, only that text is returned, as
        `/legislation/provisions?uri=` has it. A provision with concurrent versions gives all of
        them, each under its extent; a suffix (`.../section/34/scotland`) chooses one. See `format`.
        """
        document = await _load(documents, item)
        address = _address(item)
        if address.uri is None:
            return schemas.Text(
                document=summary(_summary_fields(document)),
                format=format,
                text=outline.render(document, format, legislation=document),
                detail=_no_text(document),
            )
        found = _named(document, item, address)
        return schemas.Text(
            document=summary(_summary_fields(document)),
            uri=found[0].provision.uri,
            format=format,
            text=outline.render(
                found[0].provision,
                format,
                legislation=document,
                variants=[located.provision for located in found[1:]],
            ),
        )

    @app.get("/legislation/provisions", tags=["legislation"])
    async def provisions(
        documents: _DOCUMENTS,
        item: Annotated[
            str | None,
            Query(description="The item, with `number`. A provision's URI here is read as `uri`."),
        ] = None,
        uri: Annotated[
            str | None,
            Query(
                description=(
                    "A provision's URI, such as `.../id/ukpga/2018/12/section/3`. A version,"
                    " language or format suffix (`/enacted`, `/2020-01-01`, `/welsh`,"
                    " `/data.xml`) is ignored: the latest version is returned. A suffix of"
                    " regions (`/scotland`, `/england+wales`) chooses a concurrent variant."
                )
            ),
        ] = None,
        number: Annotated[
            str | None,
            Query(
                description=(
                    "A provision number such as `3A`, or a label such as `Schedule 2` or `Part 3`."
                    " A bare number also matches the paragraph of every schedule: add `part=body`."
                )
            ),
        ] = None,
        level: Annotated[
            int | None,
            Query(
                ge=1,
                le=7,
                description="With `number`: the level (1 sections, 2 sub-sections) across the item.",
            ),
        ] = None,
        part: Annotated[
            schemas.PartName | None,
            Query(description="With `number`: only provisions in this part of the document."),
        ] = None,
        children: Annotated[
            bool, Query(description="Include the sub-provisions, with their text and notes.")
        ] = True,
        commentaries: Annotated[
            bool,
            Query(
                description=(
                    "List the notes that the text cites (amendments, commencement, modifications)."
                    " `false` makes the response much smaller."
                )
            ),
        ] = True,
        format: _FORMAT = "text",
    ) -> list[schemas.Provision]:
        """Returns provisions of an item, by URI or by number, with their text.

        Use `uri=` (`.../id/ukpga/2018/12/section/3`, `.../section/3/2`,
        `.../schedule/2/paragraph/4`) for one provision. `number=` can match several (section 3, and
        paragraph 3 of every schedule), so a list comes back in document order: `part=body` asks for
        the sections only; `level=2` returns that level of the whole item, which can be hundreds of
        kilobytes. A container is found by its label, `Schedule 2` or `Part 3`, and comes with
        everything below it: `children=false` gives its heading only. The preamble or enabling
        powers of an item are at `<item URI>/introduction`. A number does not match the paragraphs
        of a note that an instrument prints (those are notes, not provisions); a URI does.
        Provisions with concurrent versions for other extents share a URI and are all returned, each
        with its `extent` and `variant`.

        `in_force` says whether a provision is in force today. `commentaries` are the notes that its
        text cites, which say how, when and by what it was amended, commenced or modified: plain
        text shows none of them. Check `source` before relying on a PDF copy.
        """
        if uri is None and number is None and item is not None and _address(item).uri:
            uri = item
        if uri is None and number is None:
            raise HTTPException(422, "give a `uri` or a `number`")
        if item is None:
            if uri is None:
                raise HTTPException(422, "a `number` needs an `item`")
            item = uri
        elif number is not None and _address(item).uri:
            raise HTTPException(422, "`item` names a provision: give the item alone with `number`")
        address = _address(uri) if uri is not None else None
        if address is not None and address.uri is None and number is None:
            raise HTTPException(422, f"`uri` is the item {address.item}, not a provision of it")
        document = await _load(documents, item)
        found = outline.find(
            document,
            uri=_rebased(address.uri, item, document) if address else None,
            number=number,
            level=level,
            part=part,
            regions=address.regions if address else (),
        )
        if not found:
            raise _not_found(
                document, address.uri if address else None, address.regions if address else ()
            )
        about = summary(_summary_fields(document))
        return [
            outline.provision_out(
                about,
                located,
                legislation=document,
                form=format,
                children=children,
                with_commentaries=commentaries,
            )
            for located in found
        ]

    @app.get("/legislation/notes", tags=["notes"])
    async def legislation_explanatory_notes(
        item: _ITEM,
        searcher: _SEARCHER,
        explanatory_notes: _EXPLANATORY_NOTES,
        catalogue: _CATALOGUE,
    ) -> schemas.ExplanatoryNotes:
        """Lists the notes of an item: explanatory notes, memoranda, policy or executive notes.

        They are published apart from the item, or printed by an instrument after its text (form
        `instrument`). An item has none, one or several. Each says what it was read from, whether it
        has text, how many passages are linked to a provision, and where to read it. Notes are not
        law and describe the item as enacted. 404 if the item is not in the index; an empty list if
        it has no notes, which does not show that nothing explains it.
        """
        path = await catalogue.canonical(_path(item))
        records = await explanatory_notes.of_item(path)
        held = records[0] if records else await searcher.document(path)
        if held is None:
            raise HTTPException(404, f"{path} is not in the index")
        return schemas.ExplanatoryNotes(
            item=path,
            document=summary(held.payload),
            notes=[await explanatory_notes.info(record) for record in records],
        )

    @app.get("/legislation/notes/passages", tags=["notes"])
    async def legislation_explanatory_notes_passages(
        documents: _DOCUMENTS,
        searcher: _SEARCHER,
        explanatory_notes: _EXPLANATORY_NOTES,
        item: Annotated[str | None, Query(description="Needed with `number`.")] = None,
        uri: Annotated[
            str | None,
            Query(description="A provision's URI, such as `.../id/ukpga/2018/12/section/3`."),
        ] = None,
        number: Annotated[
            str | None,
            Query(description="A provision number, such as `3A`; it also matches schedules."),
        ] = None,
        level: Annotated[int | None, Query(ge=1, le=7, description="With `number`.")] = None,
        mentions: Annotated[
            bool, Query(description="Include the passages that only mention the provision.")
        ] = False,
        format: _FORMAT = "text",
    ) -> list[schemas.ProvisionExplanatoryNotes]:
        """Returns the passages of the item's notes that explain a provision.

        The provision is chosen as for `/legislation/provisions`; prefer `uri=`, as `number=` also
        matches schedule paragraphs. A passage explains it if its heading names it (`title`) or the
        part, chapter or schedule that holds it (`container`); with `mentions` the passages whose
        text cites it are included (`mention`). Notes describe the Act as enacted and are linked to
        a provision only where they name or cite it, so an empty result is not evidence that the
        provision is unexplained: `hint` says if the item has notes that are not linked to it (those
        of instruments are not linked to provisions: read them with `/legislation/notes/text`).
        `hint` also says if the provision has been repealed, omitted, inserted, substituted or
        amended since, so that the notes do not describe it as it is now; `status`, `start`, `end`
        and `changes` give the details.
        """
        if uri is None and number is None:
            raise HTTPException(422, "give a `uri` or a `number`")
        address = _address(uri) if uri is not None else None
        if item is None:
            if uri is None:
                raise HTTPException(422, "a `number` needs an `item`")
            item = uri
        document = await _load(documents, item)
        found = outline.find(
            document,
            uri=_rebased(address.uri, item, document) if address else None,
            number=number,
            level=level,
            regions=address.regions if address else (),
        )
        if not found:
            raise HTTPException(404, "no such provision")
        about = summary(_summary_fields(document))
        records = {r.payload["note"]: r for r in await explanatory_notes.of_item(document.id.path)}
        results = []
        try:
            for located in found:
                results.append(
                    await provision_explanatory_notes(
                        explanatory_notes,
                        searcher,
                        document,
                        located,
                        about=about,
                        records=records,
                        mentions=mentions,
                        form=format,
                    )
                )
        except LookupError as error:
            raise HTTPException(503, f"{error}; the item may be being updated") from None
        return results

    @app.get("/legislation/notes/passage", tags=["notes"])
    async def legislation_explanatory_notes_passage(
        note: _NOTE,
        key: Annotated[str, Query(description="The passage's `key`, from a result.", min_length=1)],
        explanatory_notes: _EXPLANATORY_NOTES,
        format: _FORMAT = "text",
    ) -> schemas.PassageRead:
        """Returns one passage of a note, whole: a search result is cut at 2,000 characters."""
        record = await explanatory_notes.record(note)
        hits = await explanatory_notes.passage(note, key) if record else []
        if record is None or not hits:
            raise HTTPException(404, f"no such passage {key!r} in {note!r}")
        [found] = group(hits)
        try:
            [text] = await explanatory_notes.texts(record, [found], format)
        except LookupError as error:
            raise HTTPException(503, f"{error}; the item may be being updated") from None
        payload = found.payload
        return schemas.PassageRead(
            **passage_out(found, text, format).model_dump(),
            document=summary(payload),
            note=ref(record.payload),
            explains=explains(payload),
        )

    @app.get("/legislation/notes/text", tags=["notes"])
    async def legislation_explanatory_notes_text(
        note: _NOTE, explanatory_notes: _EXPLANATORY_NOTES, format: _FORMAT = "text"
    ) -> schemas.ExplanatoryNoteText:
        """Returns the whole text of a note, which can be hundreds of KB: a passage is cheaper.

        A PDF that has no usable text layer has no text and gets a 409: read its file from
        `/legislation/notes/original`, or the addresses in `urls`.
        """
        record = await explanatory_notes.record(note)
        if record is None:
            raise HTTPException(404, f"no such note {note!r}")
        try:
            text = await explanatory_notes.render(record, format)
        except NoText:
            raise HTTPException(
                409,
                "this note is a PDF with no usable text layer, so it has no text: read the file"
                f" at {link('/legislation/notes/original', note=note)}, or at its `urls`",
            ) from None
        except LookupError as error:
            raise HTTPException(503, f"{error}; the item may be being updated") from None
        return schemas.ExplanatoryNoteText(
            document=summary(record.payload),
            note=ref(record.payload),
            format=format,
            text=text,
        )

    @app.get(
        "/legislation/notes/original",
        tags=["notes"],
        response_class=Response,
        responses={
            200: {
                "content": {
                    "application/xml": {},
                    "application/pdf": {},
                    "application/json": {},
                }
            }
        },
    )
    async def legislation_explanatory_notes_original(
        note: _NOTE, explanatory_notes: _EXPLANATORY_NOTES
    ) -> Response:
        """Returns the file that a note was read from, as downloaded: XML or PDF.

        For a note an instrument prints it is the item's own file. An HTML note is several pages,
        which are not served: the response is JSON listing their addresses on legislation.gov.uk.
        The file is untrusted data, served so that it is never run or sniffed.
        """
        record = await explanatory_notes.record(note)
        if record is None:
            raise HTTPException(404, f"no such note {note!r}")
        try:
            found = await explanatory_notes.original(record)
        except LookupError as error:
            raise HTTPException(503, f"{error}; the note may be being updated") from None
        if found is None:
            return JSONResponse(
                schemas.ExplanatoryNoteFiles(
                    note=ref(record.payload),
                    urls=record.payload.get("urls", []),
                    detail="this note is several files, or none is held: read them at `urls`",
                ).model_dump(),
                headers={"X-Content-Type-Options": "nosniff"},
            )
        return Response(
            found.data,
            media_type=found.media_type,
            headers={
                "Content-Disposition": f'inline; filename="{found.filename}"',
                "ETag": f'"{found.digest}"',
                "X-Content-Type-Options": "nosniff",
                "Content-Security-Policy": "default-src 'none'; sandbox",
            },
        )

    @app.get("/legislation/definitions", tags=["legislation"])
    async def definitions(
        item: _ITEM,
        documents: _DOCUMENTS,
        term: Annotated[
            str | None,
            Query(
                description=(
                    "Only the entries that define this term: the term itself, then longer terms"
                    " that contain it, compared without case or quotation marks."
                ),
                min_length=1,
            ),
        ] = None,
        limit: Annotated[
            int | None, Query(ge=1, le=1000, description="The most entries to return.")
        ] = None,
    ) -> schemas.Definitions:
        """Returns the terms that an item defines, where its markup marks them.

        Use `term=` to ask for one: whole lists are large (up to 124 KB). Only terms that the source
        marks up are listed, and how much it marks varies: Scottish Acts mark nearly all, UK Acts
        many, and many instruments few or none; a term inserted by an amendment is not listed. So a
        term that is not listed may still be defined: `interpretation` says where the item's
        interpretation provisions are, including a schedule that indexes the defined expressions.
        Each entry has the paragraph that holds the term; a definition that goes on in
        sub-paragraphs has those in the provision's text.
        """
        document = await _load(documents, item)
        found = outline.definitions(document)
        match = None
        if term is not None:
            found, match = outline.matching(found, term)
        total = len(found)
        return schemas.Definitions(
            document=summary(_summary_fields(document)),
            term=term,
            match=match,
            total=total,
            definitions=found[:limit],
            interpretation=outline.interpretation(document)
            if (term is None and not found) or (term is not None and match != "exact")
            else [],
            detail=_no_text(document),
        )


def _summary_fields(document: Legislation) -> dict:
    """Returns the payload-like fields that identify a document, from its model."""
    return {
        "item": document.id.path,
        "title": document.title,
        "type": document.id.type,
        "year": document.year if document.year is not None else document.id.calendar_year,
        "number": document.number,
        "category": document.classification.category.value
        if document.classification.category
        else None,
        "source_kind": document.source.kind.value,
    }
