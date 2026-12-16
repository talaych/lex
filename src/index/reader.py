"""The reader: hybrid search over a collection of provisions or notes, and lookups.

`Searcher` queries the alias that `Index.publish` sets, and reads the spec from the collection
that the alias points to, so a query is always embedded the way the records were. It is
asynchronous, for a server. The dense query vector is made with the embedder, off the event loop,
and kept for repeated queries.

A search is a sparse query, and a dense one when the spec has a dense model, combined by rank
fusion (`dbsf` or `rrf`) inside Qdrant. The dense query rescores its candidates with the full
vectors. `lookup` reads records by their fields, in document order.

Each of the two queries gives the fusion a pool of candidates whose size is fixed, so the fused
order does not depend on how many records are asked for or skipped: a page is a slice of one
ranking, and a request for more than the pool holds is refused (`RankDepthError`).
"""

from __future__ import annotations

import asyncio
import datetime as dt
from collections import OrderedDict
from collections.abc import Collection
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict
from qdrant_client import AsyncQdrantClient, models

from index.embed import Embedder
from index.records import Kind
from index.spec import EmbeddingSpec
from index.writer import DENSE, SPARSE
from model.provision import Status

Fusion = Literal["dbsf", "rrf"]
Mode = Literal["hybrid", "sparse"]

# The Qdrant fusion for each `Fusion` name.
_FUSION = {"dbsf": models.Fusion.DBSF, "rrf": models.Fusion.RRF}

# How many records each of the two queries of a hybrid search gives to the fusion, which is the
# most records, or groups of records, that such a search can rank: `limit` plus `offset` may not
# exceed it.
POOL = 1000

# The legislatures that can legislate for each region (the codes of `extent`). A provision with no
# stated extent is taken to extend to the regions that its item's legislature can legislate for.
_LEGISLATURES = {
    "E": ("uk-parliament", "english-parliament", "gb-parliament", "church", "eu"),
    "W": ("uk-parliament", "english-parliament", "gb-parliament", "welsh-parliament", "eu"),
    "S": ("uk-parliament", "old-scottish-parliament", "gb-parliament", "scottish-parliament", "eu"),
    "N.I.": ("uk-parliament", "irish-parliament", "ni-parliament", "ni-assembly", "eu"),
}

# The dense query searches the quantised vectors, and is asked to rescore its candidates with the
# full vectors: they are kept on disk, and Qdrant does not read them unless asked.
_RESCORE = models.SearchParams(quantization=models.QuantizationSearchParams(rescore=True))


def today() -> dt.date:
    """Returns the current date in UTC, the date that "in force today" means."""
    return dt.datetime.now(dt.UTC).date()


def _day(value: dt.date | str | None) -> dt.date | None:
    """Returns the date of a date, a date-time or an ISO string, or None."""
    if value is None or value == "":
        return None
    if isinstance(value, dt.datetime):
        return value.date()
    if isinstance(value, dt.date):
        return value
    return dt.date.fromisoformat(value[:10])


def out_of_force(
    status: Collection[str],
    start: dt.date | str | None,
    end: dt.date | str | None,
    on: dt.date,
) -> bool:
    """Returns whether a record is known not to be in force on a date.

    That is so if it has a status (`Prospective`, `Repealed`, `Dead` or `Discarded`), or has an
    end date that is not after the date, or has a start date that is after it. A record with none
    of these is not known to be out of force: a record with no dates is not known to be in force
    either. This is the condition that `Filters.in_force` puts to the index.
    """
    begun, ended = _day(start), _day(end)
    return bool(status) or (ended is not None and ended <= on) or (begun is not None and begun > on)


class RankDepthError(ValueError):
    """A request asks for records beyond the ones that a hybrid search ranks."""


class Filters(BaseModel):
    """Conditions on records. Every condition that is set must hold."""

    model_config = ConfigDict(frozen=True)

    kinds: list[Kind] | None = None
    items: list[str] | None = None  # paths, such as `ukpga/2018/12`
    types: list[str] | None = None
    categories: list[str] | None = None
    legislatures: list[str] | None = None
    source_kinds: list[str] | None = None  # what the model was made from: `clml`, `pdf_text`, ...
    # Instruments made under any of these: an item path, which an instrument that names any of
    # its provisions matches, or the URI of a top-level provision, which one that names that
    # provision matches.
    made_under: list[str] | None = None
    year_from: int | None = None
    year_to: int | None = None
    # Provisions that extend to at least one of these regions (`E`, `W`, `S`, `N.I.`): those whose
    # extent includes it, and those with no stated extent whose item's legislature can legislate
    # for it.
    extent: list[str] | None = None
    exclude_status: list[str] | None = None  # leaves out provisions with any of these statuses
    # Whether a provision is in force on a date, `in_force_on` (today if absent). `True` keeps the
    # provisions that are not known to be out of force (see `out_of_force`), and so those with no
    # dates; `False` keeps the ones that are known to be. `in_force_on` alone is `in_force=True`.
    in_force: bool | None = None
    in_force_on: dt.date | None = None
    confers_power: bool | None = None
    commentary_types: list[str] | None = None  # provisions with a note of any of these types
    parts: list[str] | None = None  # `body`, `schedule`, ...
    uri: str | None = None  # the provision's own URI
    ancestor: str | None = None  # provisions below this container's URI
    # The auxiliary collection (explanatory notes). A passage is linked to the provision records
    # that the three `refs_` fields name, and `joins` matches any of the three: pass a provision's
    # `uri` and its `ancestors` to find the passages that explain it.
    notes: list[str] | None = None  # by note identity
    note_kinds: list[str] | None = None  # `explanatory_note`, `explanatory_memorandum`, ...
    forms: list[str] | None = None  # `en_xml`, `en_html`, `pdf_text`, `pdf_raw`, `no_english`
    has_text: bool | None = None  # note records: whether the note has text
    refs_title: list[str] | None = None  # passages whose heading names one of these record roots
    refs_inline: list[str] | None = None  # passages whose text cites one of these record roots
    refs_container: list[str] | None = None  # passages whose heading names one of these containers
    joins: list[str] | None = None  # passages linked to any of these by any of the three

    def to_qdrant(self) -> models.Filter | None:
        """Returns the Qdrant filter, or None if no condition is set."""
        must: list[models.Condition] = []
        must_not: list[models.Condition] = []
        for key, values in (
            ("kind", self.kinds),
            ("item", self.items),
            ("type", self.types),
            ("category", self.categories),
            ("legislature", self.legislatures),
            ("source_kind", self.source_kinds),
            ("commentary_types", self.commentary_types),
            ("part", self.parts),
            ("note", self.notes),
            ("note_kind", self.note_kinds),
            ("form", self.forms),
            ("refs_title", self.refs_title),
            ("refs_inline", self.refs_inline),
            ("refs_container", self.refs_container),
        ):
            if values:
                must.append(models.FieldCondition(key=key, match=models.MatchAny(any=values)))
        if self.made_under:
            must.append(
                models.Filter(
                    should=[
                        models.FieldCondition(key=key, match=models.MatchAny(any=self.made_under))
                        for key in ("made_under", "made_under_provisions")
                    ]
                )
            )
        if self.extent:
            legislatures = sorted(
                {b for region in self.extent for b in _LEGISLATURES.get(region, ())}
            )
            must.append(
                models.Filter(
                    should=[
                        models.FieldCondition(key="extent", match=models.MatchAny(any=self.extent)),
                        models.Filter(
                            must=[
                                models.IsEmptyCondition(is_empty=models.PayloadField(key="extent")),
                                models.FieldCondition(
                                    key="legislature", match=models.MatchAny(any=legislatures)
                                ),
                            ]
                        ),
                    ]
                )
            )
        if self.year_from is not None or self.year_to is not None:
            must.append(
                models.FieldCondition(
                    key="year", range=models.Range(gte=self.year_from, lte=self.year_to)
                )
            )
        if self.exclude_status:
            must_not.append(
                models.FieldCondition(key="status", match=models.MatchAny(any=self.exclude_status))
            )
        if self.in_force is not None or self.in_force_on is not None:
            known = self._out_of_force()
            if self.in_force is False:
                must.append(known)
            else:
                must_not.append(known)
        if self.confers_power is not None:
            must.append(
                models.FieldCondition(
                    key="confers_power", match=models.MatchValue(value=self.confers_power)
                )
            )
        if self.has_text is not None:
            must.append(
                models.FieldCondition(key="has_text", match=models.MatchValue(value=self.has_text))
            )
        if self.joins:
            must.append(
                models.Filter(
                    should=[
                        models.FieldCondition(key=key, match=models.MatchAny(any=self.joins))
                        for key in ("refs_title", "refs_inline", "refs_container")
                    ]
                )
            )
        if self.uri:
            must.append(models.FieldCondition(key="uri", match=models.MatchValue(value=self.uri)))
        if self.ancestor:
            must.append(
                models.FieldCondition(key="ancestors", match=models.MatchValue(value=self.ancestor))
            )
        return models.Filter(must=must, must_not=must_not) if must or must_not else None

    def _out_of_force(self) -> models.Filter:
        """Returns the condition that a record is known not to be in force on the date."""
        on = dt.datetime.combine(self.in_force_on or today(), dt.time(), dt.UTC)
        return models.Filter(
            should=[
                models.FieldCondition(
                    key="status", match=models.MatchAny(any=[s.value for s in Status])
                ),
                models.FieldCondition(key="end", range=models.DatetimeRange(lte=on)),
                models.FieldCondition(key="start", range=models.DatetimeRange(gt=on)),
            ]
        )


class Hit(BaseModel):
    """A record found by a search or a lookup."""

    model_config = ConfigDict(frozen=True)

    id: str
    score: float | None = None  # None for a lookup
    payload: dict[str, Any]


class Group(BaseModel):
    """The records of one value of the field that a search groups by."""

    model_config = ConfigDict(frozen=True)

    id: str
    hits: list[Hit]  # best first; the group ranks by the first


class Searcher:
    """Searches the collection that an alias points to."""

    def __init__(
        self,
        client: AsyncQdrantClient,
        name: str,
        embedder: Embedder | None = None,
        *,
        query_cache_size: int = 2048,
    ) -> None:
        """Sets up the searcher.

        Args:
            client: The Qdrant client.
            name: The alias, such as `lex_provisions` or `lex_auxiliary`.
            embedder: The embedder for dense queries. It must be the one of the collection's
                spec if that has a dense model.
            query_cache_size: How many dense query vectors to keep.
        """
        self._client = client
        self._name = name
        self._embedder = embedder
        self._spec: EmbeddingSpec | None = None
        self._cache: OrderedDict[tuple[str, str], list[float]] = OrderedDict()
        self._cache_size = query_cache_size

    async def spec(self) -> EmbeddingSpec:
        """Returns the spec of the collection, which is read once."""
        if self._spec is None:
            info = await self._client.get_collection(self._name)
            metadata = info.config.metadata or {}
            self._spec = EmbeddingSpec.model_validate(metadata["spec"])
            dense = self._spec.dense_model
            if dense is not None and (
                self._embedder is None
                or self._embedder.model != dense
                or self._embedder.dimensions != self._spec.dimensions
            ):
                raise ValueError("the collection has dense vectors and the embedder is not theirs")
        return self._spec

    async def search(
        self,
        query: str,
        filters: Filters | None = None,
        *,
        limit: int = 10,
        offset: int = 0,
        fusion: Fusion = "dbsf",
        mode: Mode = "hybrid",
        candidates: int | None = None,
    ) -> list[Hit]:
        """Finds records for a query.

        Args:
            query: The text to search for.
            filters: Conditions on the records.
            limit: The most records to return.
            offset: How many of the best records to skip.
            fusion: How the dense and sparse ranks are combined: `dbsf` or `rrf`.
            mode: `hybrid` combines the dense and sparse ranks; `sparse` uses the keyword rank only,
                which suits an exact phrase or a citation. A collection with no dense vectors is
                always sparse.
            candidates: How many records each of the two queries gives to the fusion, which is also
                the most that a hybrid search ranks. The default is `POOL`.

        Returns:
            The records, best first.

        Raises:
            ValueError: If the query is blank.
            RankDepthError: If a hybrid search is asked for more records than it ranks, that is
                `limit` plus `offset` is more than the candidates.
        """
        pool = candidates or POOL
        arguments = await self._arguments(query, filters, limit + offset, fusion, mode, pool, pool)
        response = await self._client.query_points(
            self._name, limit=limit, offset=offset, with_payload=True, **arguments
        )
        return [Hit(id=str(p.id), score=p.score, payload=p.payload or {}) for p in response.points]

    async def search_groups(
        self,
        query: str,
        filters: Filters | None = None,
        *,
        by: str = "item",
        per_group: int = 3,
        limit: int = 10,
        offset: int = 0,
        fusion: Fusion = "dbsf",
        mode: Mode = "hybrid",
        candidates: int | None = None,
    ) -> list[Group]:
        """Finds records for a query, grouped by a field, such as the item they belong to.

        The best `candidates` records are found as for `search` and then grouped, so the order of
        the groups does not depend on `limit`, `offset` or `per_group`. A group ranks by its best
        record, and holds its best records among the candidates. The groups end where the
        candidates do, so there can be fewer than `limit` of them.

        Args:
            query: The text to search for.
            filters: Conditions on the records.
            by: The field to group by.
            per_group: The most records to return in a group.
            limit: The most groups to return.
            offset: How many of the best groups to skip.
            fusion: How the dense and sparse ranks are combined: `dbsf` or `rrf`.
            mode: `hybrid` combines the dense and sparse ranks; `sparse` uses the keyword rank only,
                which suits an exact phrase or a citation. A collection with no dense vectors is
                always sparse.
            candidates: How many records to find and group, and how many records each of the two
                queries gives to the fusion. The default is `POOL`.

        Returns:
            The groups, best first, each with its records best first.

        Raises:
            ValueError: If the query is blank.
            RankDepthError: If a hybrid search is asked for more groups than the candidates,
                that is `limit` plus `offset` is more than `candidates`.
        """
        pool = candidates or POOL
        arguments = await self._arguments(query, filters, limit + offset, fusion, mode, pool, pool)
        found = await self._client.query_points(
            self._name, limit=pool, with_payload=[by], **arguments
        )
        members: dict[Any, list[models.ScoredPoint]] = {}
        for point in found.points:
            members.setdefault((point.payload or {}).get(by), []).append(point)
        page = [m[:per_group] for m in list(members.values())[offset : offset + limit]]
        records = await self._client.retrieve(
            self._name, [p.id for m in page for p in m], with_payload=True
        )
        payloads = {str(r.id): r.payload or {} for r in records}
        return [
            Group(
                id=str(points[0].payload[by]),
                hits=[
                    Hit(id=str(p.id), score=p.score, payload=payloads[str(p.id)]) for p in points
                ],
            )
            for points in page
        ]

    async def _arguments(
        self,
        query: str,
        filters: Filters | None,
        wanted: int,
        fusion: Fusion,
        mode: Mode,
        pool: int,
        most: int,
    ) -> dict[str, Any]:
        """Returns the arguments that make a query of the collection: the vectors and the filter.

        A hybrid query takes `pool` candidates from each of the two queries, and refuses to rank
        more than `most` records (or groups) when `wanted` is more.
        """
        condition = (filters or Filters()).to_qdrant()
        if not query.strip():
            raise ValueError("the query is blank; use `lookup` to read records by their fields")
        spec = await self.spec()
        sparse_query = models.Document(text=query, model=spec.sparse_model)
        if spec.dense_model is None or mode == "sparse":
            return {"query": sparse_query, "using": SPARSE, "query_filter": condition}
        if wanted > most:
            raise RankDepthError(
                f"a hybrid search ranks at most {most} results, and this asks for the first"
                f" {wanted}: lower `offset` plus `limit`, or use `mode` sparse"
            )
        prefetch = [
            models.Prefetch(
                query=await self._dense(spec, query), using=DENSE, limit=pool, params=_RESCORE
            ),
            models.Prefetch(query=sparse_query, using=SPARSE, limit=pool),
        ]
        return {
            "prefetch": prefetch,
            "query": models.FusionQuery(fusion=_FUSION[fusion]),
            "query_filter": condition,
        }

    async def lookup(self, filters: Filters, *, limit: int = 10_000) -> list[Hit]:
        """Returns the records that match the filters, in document order, with no scores.

        This reads every match up to `limit` and sorts them, so it is for the records of an item
        or of a container, not for a filter that matches much of the collection.
        """
        condition = filters.to_qdrant()
        hits: list[Hit] = []
        position = None
        while len(hits) < limit:
            points, position = await self._client.scroll(
                self._name,
                scroll_filter=condition,
                limit=min(limit - len(hits), 1000),
                offset=position,
                with_payload=True,
                with_vectors=False,
            )
            hits.extend(Hit(id=str(p.id), payload=p.payload or {}) for p in points)
            if position is None:
                break
        return sorted(hits, key=_document_order)

    async def counts(
        self, key: str, filters: Filters | None = None, *, limit: int = 1000
    ) -> dict[str | int, int]:
        """Returns how many records hold each value of an indexed field, for the records that match.

        The field must have a payload index of the keyword or integer kind. Values come back in
        the order of their counts, the most common first.
        """
        response = await self._client.facet(
            self._name,
            key=key,
            facet_filter=(filters or Filters()).to_qdrant(),
            limit=limit,
            exact=True,
        )
        return {hit.value: hit.count for hit in response.hits if isinstance(hit.value, str | int)}

    async def document(self, item: str) -> Hit | None:
        """Returns the document record of an item, or None if it is not indexed."""
        hits = await self.lookup(Filters(items=[item], kinds=["document"]), limit=1)
        return hits[0] if hits else None

    async def _dense(self, spec: EmbeddingSpec, query: str) -> list[float]:
        """Returns the dense vector of a query, from the cache if it was made before."""
        key = (spec.id, query)
        cached = self._cache.get(key)
        if cached is not None:
            self._cache.move_to_end(key)
            return cached
        assert self._embedder is not None
        vector = (await asyncio.to_thread(self._embedder.embed, [query]))[0]
        self._cache[key] = vector
        if len(self._cache) > self._cache_size:
            self._cache.popitem(last=False)
        return vector


def _document_order(hit: Hit) -> tuple[str, bool, int, int]:
    """Sorts by note, then a document or note record first, then position and chunk."""
    payload = hit.payload
    return (
        payload.get("note", ""),
        payload.get("kind") not in ("document", "note"),
        payload.get("order", 0),
        payload.get("chunk", 0),
    )
