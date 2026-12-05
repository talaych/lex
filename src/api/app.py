"""The FastAPI application: search over provisions and documents, and reads of one document.

Search is served from the index. Everything about one document that the index does not hold (its
metadata, structure, text, a provision, its defined terms) is read from the parsed model that the
index points to. A document is chosen with the `item` query parameter, a path such as
`ukpga/2018/12` or `ukpga/Geo5/22-23/4`, or any legislation.gov.uk URI of the item or of one of
its provisions; a query parameter is used because those paths have a varying number of segments.

Run it with `uvicorn api.app:create_app --factory`.
"""

from __future__ import annotations

import logging
import os
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from typing import Annotated

from fastapi import Depends, FastAPI, HTTPException, Query, Request, Response
from qdrant_client import AsyncQdrantClient

from api import outline, schemas
from api.config import Settings
from api.documents import Documents
from api.search import search_content, search_legislation, search_provisions, summary
from index.embed import OpenAIEmbedder
from index.reader import Searcher
from model.identity import LegislationId
from model.legislation import Legislation, LegislationMetadata
from utils.blobs import open_raw_store

logger = logging.getLogger(__name__)

_FORMAT = Annotated[
    outline.Format,
    Query(description="The format of the text: `text`, `markdown`, or `html` (a fragment)."),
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
        client = AsyncQdrantClient(url=settings.qdrant_url, api_key=settings.qdrant_api_key)
        embedder = OpenAIEmbedder.from_env() if "AZURE_OPENAI_API_KEY" in os.environ else None
        searcher = Searcher(client, settings.index_name, embedder)
        app.state.searcher = searcher
        app.state.documents = Documents(
            searcher, open_raw_store(settings.raw_store), settings.document_cache_size
        )
        yield
        await client.close()

    app = FastAPI(
        title="Lex",
        summary="Search and read UK legislation, as published on legislation.gov.uk.",
        lifespan=lifespan,
    )
    _routes(app)
    return app


def _searcher(request: Request) -> Searcher:
    return request.app.state.searcher


def _documents(request: Request) -> Documents:
    return request.app.state.documents


_SEARCHER = Annotated[Searcher, Depends(_searcher)]
_DOCUMENTS = Annotated[Documents, Depends(_documents)]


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


def _routes(app: FastAPI) -> None:
    @app.get("/health")
    async def health(searcher: _SEARCHER) -> dict[str, str]:
        """Checks that the index can be read, and says which embedding it holds."""
        try:
            spec = await searcher.spec()
        except Exception as error:
            logger.exception("health check failed")
            raise HTTPException(503, f"the index cannot be read: {error}") from None
        return {"status": "ok", "embedding": spec.id}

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
        a list is returned, in document order, each with the headings above it.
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
