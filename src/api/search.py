"""Search: provisions, documents by their own record, and documents by their provisions."""

from __future__ import annotations

from typing import Any

from api import schemas
from api.outline import site_url
from index.reader import Filters, Hit, Searcher

_TEXT_LIMIT = 2000


def summary(payload: dict[str, Any]) -> schemas.Summary:
    """Returns the document summary from the fields that every record carries."""
    item = payload["item"]
    return schemas.Summary(
        item=item,
        title=payload.get("title"),
        type=payload.get("type"),
        year=payload.get("year"),
        number=payload.get("number"),
        category=payload.get("category"),
        source=payload.get("source_kind"),
        url=f"https://www.legislation.gov.uk/{item}",
    )


def provision_hit(hit: Hit) -> schemas.ProvisionHit:
    """Returns a provision record as a search result."""
    payload = hit.payload
    text = payload.get("text")
    truncated = bool(text) and len(text) > _TEXT_LIMIT
    uri = payload.get("uri")
    return schemas.ProvisionHit(
        document=summary(payload),
        uri=uri,
        url=site_url(uri),
        unit=payload.get("unit"),
        number=payload.get("number_label"),
        heading=payload.get("heading"),
        page=payload.get("page"),
        breadcrumb=payload.get("breadcrumb", []),
        extent=payload.get("extent"),
        status=payload.get("status", []),
        start=payload.get("start"),
        end=payload.get("end"),
        text=text[:_TEXT_LIMIT] if text else None,
        truncated=truncated,
        score=hit.score,
    )


def index_filters(filters: schemas.Filters, **more: Any) -> Filters:
    """Returns the reader's filters for the API's, with others added."""
    return Filters(**{**filters.model_dump(exclude_none=True), **more})


async def search_provisions(
    searcher: Searcher, request: schemas.ProvisionSearch
) -> list[schemas.ProvisionHit]:
    """Finds provisions for a query."""
    filters = index_filters(request.filters, kinds=["provision"])
    hits = await searcher.search(
        request.query,
        filters,
        limit=request.limit,
        offset=request.offset,
        fusion=request.fusion,
        mode=request.mode,
    )
    return [provision_hit(hit) for hit in hits]


async def search_legislation(
    searcher: Searcher, request: schemas.LegislationSearch
) -> list[schemas.LegislationHit]:
    """Finds documents by their own record: the title, the long title and the subjects."""
    hits = await searcher.search(
        request.query,
        index_filters(request.filters, kinds=["document"]),
        limit=request.limit,
        offset=request.offset,
        fusion=request.fusion,
        mode=request.mode,
    )
    return [
        schemas.LegislationHit(
            document=summary(hit.payload),
            description=hit.payload.get("text"),
            status=hit.payload.get("doc_status"),
            score=hit.score,
        )
        for hit in hits
    ]


async def search_content(
    searcher: Searcher, request: schemas.ContentSearch
) -> list[schemas.LegislationHit]:
    """Finds documents by what their provisions say.

    Records are searched together and grouped by item, so an item ranks by its best record,
    whether that is a provision or the document record. The group holds one more record than the
    provisions wanted, so that the document record does not take the place of a provision.
    """
    groups = await searcher.search_groups(
        request.query,
        index_filters(request.filters),
        per_group=request.provisions + 1,
        limit=request.limit,
        offset=request.offset,
        fusion=request.fusion,
        mode=request.mode,
    )
    results = []
    for group in groups:
        provisions = [h for h in group.hits if h.payload["kind"] == "provision"]
        record = next((h for h in group.hits if h.payload["kind"] == "document"), None)
        payload = (record or group.hits[0]).payload
        results.append(
            schemas.LegislationHit(
                document=summary(payload),
                description=record.payload.get("text") if record else None,
                status=payload.get("doc_status"),
                score=group.hits[0].score,
                provisions=[provision_hit(h) for h in provisions[: request.provisions]],
            )
        )
    return results
