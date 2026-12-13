"""Search: provisions, documents by their own record, by their provisions, and explanatory notes."""

from __future__ import annotations

from typing import Any

from api import schemas
from api.explanatory_notes import ExplanatoryNotes, explains, link, ref
from api.outline import in_force, site_url, title_ended
from index.reader import Filters, Hit, Searcher

# A search result holds at most this many characters of text, and lists at most this many of the
# URIs that a passage explains (`ExplanatoryNoteHit.explains`).
_TEXT_LIMIT = 2000
_EXPLAINS_LIMIT = 20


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
        in_force=False if title_ended(payload.get("title"))[0] else None,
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
        in_force=in_force(
            payload.get("status", []),
            payload.get("start"),
            payload.get("end"),
            tracked=payload.get("source_kind") == "clml" and payload.get("doc_status") == "revised",
        ),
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


def explanatory_note_hit(hit: Hit, titles: dict[str, str | None]) -> schemas.ExplanatoryNoteHit:
    """Returns a note or passage record of the explanatory notes collection as a search result.

    Args:
        hit: The record.
        titles: The titles of the notes, by identity, which only the note records hold.
    """
    payload = hit.payload
    note = payload["note"]
    passage = payload["kind"] == "passage"
    text = payload.get("text")
    named = explains(payload)
    return schemas.ExplanatoryNoteHit(
        document=summary(payload),
        kind=payload["kind"],
        note=ref(payload, titles.get(note)),
        key=payload.get("key"),
        heading=payload.get("heading") if passage else None,
        breadcrumb=payload.get("breadcrumb", []),
        paragraphs=payload.get("paragraphs", []),
        page=payload.get("page"),
        join=payload.get("join"),
        explains=named[:_EXPLAINS_LIMIT],
        explains_total=len(named),
        text=text[:_TEXT_LIMIT] if text else None,
        truncated=bool(text) and len(text) > _TEXT_LIMIT,
        score=hit.score,
        passage_url=link("/legislation/notes/passage", note=note, key=payload["key"])
        if passage
        else None,
        text_url=link("/legislation/notes/text", note=note)
        if payload.get("has_text", True)
        else None,
    )


async def search_explanatory_notes(
    explanatory_notes: ExplanatoryNotes, request: schemas.ExplanatoryNoteSearch
) -> list[schemas.ExplanatoryNoteHit]:
    """Finds passages of explanatory notes, and explanatory notes by their title.

    Passage records have no `has_text` field, so that filter chooses the kind of record to search:
    the passages of notes that have text, or the records of notes that have none.
    """
    filters = request.filters
    kinds, more = ["passage", "note"], {}
    if filters.has_text is True:
        kinds = ["passage"]
    elif filters.has_text is False:
        kinds, more = ["note"], {"has_text": False}
    hits = await explanatory_notes.search(
        request.query,
        index_filters(filters.model_copy(update={"has_text": None}), kinds=kinds, **more),
        limit=request.limit,
        offset=request.offset,
        fusion=request.fusion,
        mode=request.mode,
    )
    records = await explanatory_notes.records(sorted({h.payload["note"] for h in hits}))
    titles = {note: record.payload.get("heading") for note, record in records.items()}
    return [explanatory_note_hit(hit, titles) for hit in hits]
