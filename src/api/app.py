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
    Query(description="The format of the text: `text`, `markdown`, or `html` (a fragment)."),
]
_NOTE = Annotated[
    str,
    Query(description="A note's identity, as `GET /legislation/notes` gives it.", min_length=1),
]
_ITEM = Annotated[
    str,
    Query(
        description="The item: `ukpga/2018/12`, or a legislation.gov.uk URI of it or a provision."
    ),
]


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

        The index does not hold every item on legislation.gov.uk. An item that is not here is
        answered with `404`, and this is the way to tell whether its type and year are held at all.
        The counts are kept for ten minutes.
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
        """Finds provisions: sections, articles, rules, schedule paragraphs and the like.

        A search by meaning and by words together. Each result is a numbered provision with the
        text of what is below it, or a schedule, preamble or other unit. The filters narrow by
        document (type, year, legislature), and by what the provision is (where it extends,
        whether it is repealed, whether it confers a power).
        """
        return await search_provisions(searcher, request)

    @app.post("/legislation/search", tags=["search"])
    async def legislation_search(
        request: schemas.LegislationSearch, searcher: _SEARCHER
    ) -> list[schemas.LegislationHit]:
        """Finds an Act, statutory instrument or other item by its title, long title or subjects.

        Use this to find an item that you can name, in full or in part, or to list the items on a
        subject. It searches what the item is called and described as, not what its provisions
        say: for that use `/legislation/search/content`. Use the `sparse` mode for an exact
        phrase or a citation.
        """
        return await search_legislation(searcher, request)

    @app.post("/legislation/search/content", tags=["search"])
    async def legislation_search_content(
        request: schemas.ContentSearch, searcher: _SEARCHER
    ) -> list[schemas.LegislationHit]:
        """Finds the items whose provisions best match a question or topic.

        Use this to find which Acts and instruments deal with something. Items are ranked by their
        best matching provision, and the best provisions of each are returned. It is not the way
        to find an item by name: use `/legislation/search` for that.
        """
        return await search_content(searcher, request)

    @app.post("/notes/search", tags=["search"])
    async def explanatory_notes_search(
        request: schemas.ExplanatoryNoteSearch, explanatory_notes: _EXPLANATORY_NOTES
    ) -> list[schemas.ExplanatoryNoteHit]:
        """Finds the passages of explanatory notes, memoranda and policy notes.

        That includes the notes that a statutory instrument prints after its own text (form
        `instrument`). Use this to find what a note says about something, in the notes' own words. A result is
        either a passage (the text under one heading) or a note found by its title, such as a PDF
        that has no text. A passage comes with its note, its item and the provisions that its
        heading names. It searches the notes only: for the provisions themselves use
        `/provisions/search`. Notes describe an Act as enacted. The filters narrow by item (type,
        year, legislature), and by kind and form of note.
        """
        return await search_explanatory_notes(explanatory_notes, request)

    @app.get("/legislation/resolve", tags=["legislation"])
    async def legislation_resolve(
        q: Annotated[
            str,
            Query(
                description=(
                    "A citation (`2006 c. 46`, `S.I. 2015/1810`), a title (`Children Act 1989`) or"
                    " a path or address, optionally with a provision (`section 3 of ...`)."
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

        Use this when you have a name and need the `item` path that the other endpoints take. It
        reads citations of every kind (`2006 c. 46`, `22 & 23 Geo. 5 c. 4`, `S.I. 2015/1810`,
        `S.S.I. 2002/59`, `S.I. 2020/16 (W. 7)`, `S.R. 1997 No. 12`, `2018 asp 8`), titles, with
        or without the year, and paths and addresses of legislation.gov.uk, and a provision
        before them (`section 3 of`, `reg. 4 of`) or after. It does not search: `candidates`
        are items that have that citation or title, and `ambiguous` says that there are several
        (a title without a year, or a citation that fits several types). If none has it,
        `resolved` is false and any candidates are `search` matches from the title search, which
        are not what was asked for.
        """
        return await resolve.resolve(q, catalogue, searcher, documents, limit=limit)

    @app.get("/legislation", tags=["legislation"])
    async def legislation(item: _ITEM, documents: _DOCUMENTS) -> LegislationMetadata:
        """Returns everything about an item except its text: metadata, dates, extent, status."""
        document = await _load(documents, item)
        values = {name: getattr(document, name) for name in LegislationMetadata.model_fields}
        return LegislationMetadata.model_construct(**values)

    @app.get(
        "/legislation/original",
        tags=["legislation"],
        response_class=Response,
        responses={200: {"content": {"application/xml": {}, "application/pdf": {}}}},
    )
    async def original(item: _ITEM, documents: _DOCUMENTS) -> Response:
        """Returns the file that the item was made from, as it was downloaded.

        That is the CLML (`application/xml`) of an item that has text, and the PDF
        (`application/pdf`) of one that has none, whose text is then read from the PDF. The
        `source` of the metadata says which, and a provision's `page` is its page in the PDF.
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
            },
        )

    @app.get("/legislation/contents", tags=["legislation"])
    async def contents(
        item: _ITEM, documents: _DOCUMENTS, level: Annotated[int, Query(ge=0, le=7)] = 1
    ) -> schemas.Contents:
        """Returns the structure of an item: its parts, chapters, schedules and provisions.

        `level` is the deepest numbered provision shown: 1 gives sections or articles, 0 only the
        containers.
        """
        document = await _load(documents, item)
        return schemas.Contents(
            document=summary(_summary_fields(document)),
            contents=outline.contents(document, level),
        )

    @app.get("/legislation/text", tags=["legislation"])
    async def text(item: _ITEM, documents: _DOCUMENTS, format: _FORMAT = "text") -> schemas.Text:
        """Returns the whole text of an item. A long Act is several megabytes."""
        document = await _load(documents, item)
        return schemas.Text(
            document=summary(_summary_fields(document)),
            format=format,
            text=outline.render(document, format, legislation=document),
        )

    @app.get("/legislation/provisions", tags=["legislation"])
    async def provisions(
        documents: _DOCUMENTS,
        item: Annotated[str | None, Query(description="Needed with `number`.")] = None,
        uri: Annotated[
            str | None,
            Query(description="A provision's URI, such as `.../id/ukpga/2018/12/section/3`."),
        ] = None,
        number: Annotated[
            str | None, Query(description="A provision number, such as `3A`.")
        ] = None,
        level: Annotated[int | None, Query(ge=1, le=7, description="With `number`.")] = None,
        children: Annotated[bool, Query(description="Include the text of sub-provisions.")] = True,
        format: _FORMAT = "text",
    ) -> list[schemas.Provision]:
        """Returns provisions of an item by URI, or by number.

        A number can match more than one provision (section 3, and paragraph 3 of a schedule), so
        a list is returned, in document order, each with the headings above it. A number does not
        match the paragraphs of a note that the instrument prints (its explanatory note, or its
        note as to earlier commencement orders), which are notes and not provisions; a URI does.
        """
        if uri is None and number is None:
            raise HTTPException(422, "give a `uri` or a `number`")
        if uri is not None:
            uri = outline.canonical_uri(uri)
        if item is None:
            if uri is None:
                raise HTTPException(422, "a `number` needs an `item`")
            item = uri
        document = await _load(documents, item)
        uri = _rebased(uri, item, document)
        found = outline.find(document, uri=uri, number=number, level=level)
        if not found:
            raise HTTPException(404, "no such provision")
        about = summary(_summary_fields(document))
        return [
            outline.provision_out(
                about, located, legislation=document, form=format, children=children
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

        They are the notes published apart from the item, and the notes that an instrument prints
        after its own text (form `instrument`: its explanatory note, and a note as to earlier
        commencement orders). An item has none, one or several. Each says what it was read from, whether it has text,
        how many of its passages are linked to a provision of the item, and where to read it. An
        item that is not in the index is a `404`; one that has no notes has an empty list.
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
            str | None, Query(description="A provision number, such as `3A`.")
        ] = None,
        level: Annotated[int | None, Query(ge=1, le=7, description="With `number`.")] = None,
        mentions: Annotated[
            bool, Query(description="Include the passages that only mention the provision.")
        ] = False,
        format: _FORMAT = "text",
    ) -> list[schemas.ProvisionExplanatoryNotes]:
        """Returns the passages of the item's notes that explain a provision.

        The provision is chosen as for `/legislation/provisions`. A passage explains it if its
        heading names it (`title`), or names the part, chapter or schedule that holds it
        (`container`); with `mentions` the passages whose text cites it are included too
        (`mention`). Passages are grouped by note. Notes describe the Act as enacted, and a
        passage is linked to a provision only where the note cites or names it. An empty result
        is therefore not evidence that the provision is unexplained: the response says if the item
        has notes that are not linked to it. It also gives the provision's `status`, `start`,
        `end` and the amendments that change it as a whole (`changes`), and `hint` says if the
        provision has been repealed, omitted, inserted, substituted or amended since, in which
        case the notes do not describe it as it is now.
        """
        if uri is None and number is None:
            raise HTTPException(422, "give a `uri` or a `number`")
        if uri is not None:
            uri = outline.canonical_uri(uri)
        if item is None:
            if uri is None:
                raise HTTPException(422, "a `number` needs an `item`")
            item = uri
        document = await _load(documents, item)
        uri = _rebased(uri, item, document)
        found = outline.find(document, uri=uri, number=number, level=level)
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
        """Returns the whole text of a note, rendered from its parsed form.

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
        """Returns the file that a note was read from, as it was downloaded.

        That is the XML (`application/xml`) or the PDF (`application/pdf`). A note that the
        instrument prints was read from the item's own file, which is returned, as for
        `/legislation/original`. An HTML note is several pages, which are not served: the response is JSON that lists their addresses on
        legislation.gov.uk. The PDF is untrusted data, served so that it is never run or sniffed.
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
    async def definitions(item: _ITEM, documents: _DOCUMENTS) -> schemas.Definitions:
        """Returns the terms that an item defines, where its markup marks them.

        Only terms that the source marks up are listed, and how much it marks varies: Acts of the
        Scottish Parliament mark nearly all of their definitions, while many other items mark few
        or none. An empty list does not mean there are no definitions, so read the text of the
        interpretation provisions too. Each entry gives the paragraph that holds the term and the
        provision it is in.
        """
        document = await _load(documents, item)
        return schemas.Definitions(
            document=summary(_summary_fields(document)), definitions=outline.definitions(document)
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
