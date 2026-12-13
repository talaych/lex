"""The writer: the collection of a spec, and applying an item to it.

`Index` owns one collection, named for its spec: `<name>__<spec id>`. `publish` points the alias
`<name>` at it, which is what the reader queries, so a new spec is filled in under its own name
and the alias moves when it is complete.

`Index.apply` brings the records of one item up to date with a new version of it. It compares the
records that the builder gives with the points that the collection holds for the item, by point id
and by the three hashes that every point has. It needs no record of what was written before, and
writing the same version twice changes nothing:

1. A record that is new, or whose text hash differs, is embedded and upserted.
2. A record whose text is unchanged but whose record fields differ has those fields set. One whose
   document fields differ has them set, for all such records in one operation. No vector is made.
3. The points of the item whose token is not the new one are deleted. This is done last, after
   every current point has the new token, so a failure part-way leaves the old records in place
   and the item can be applied again.

The token names a version of the item: for a `Legislation`, the digest of its fingerprint. The
kind of collection is a `Schema` (`schema.py`). `Index` passes the source to the schema's builder
and does not look inside it.
"""

from __future__ import annotations

import logging
import threading
from collections.abc import Callable, Iterable, Sequence
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from qdrant_client import QdrantClient, models

from index.catalogue import Snapshot
from index.catalogue import read as read_catalogue
from index.embed import Embedder, EmbeddingCache, EmbeddingError
from index.records import BOOKKEEPING_FIELDS, Built, Indexed, Record
from index.schema import PROVISIONS, Schema
from index.spec import EmbeddingSpec
from index.tokens import Tokeniser, tokeniser

logger = logging.getLogger(__name__)

# The names of the dense and sparse vectors of a point. The reader queries them by these names.
DENSE = "dense"
SPARSE = "sparse"

# How many points go in one upsert, and how many are read in one page of a scroll.
_UPSERT_BATCH = 64
_SCROLL_PAGE = 1000

# The Qdrant payload index that each `Indexed` kind makes.
_INDEX_TYPES: dict[Indexed, Any] = {
    Indexed.KEYWORD: models.PayloadSchemaType.KEYWORD,
    Indexed.TENANT: models.KeywordIndexParams(type=models.KeywordIndexType.KEYWORD, is_tenant=True),
    Indexed.INTEGER: models.IntegerIndexParams(
        type=models.IntegerIndexType.INTEGER, lookup=True, range=True
    ),
    Indexed.DATETIME: models.PayloadSchemaType.DATETIME,
    Indexed.BOOL: models.PayloadSchemaType.BOOL,
}


@dataclass
class Plan:
    """What applying an item would do, from comparing its records with the collection."""

    item: str
    token: str
    built: Built  # what the schema's builder made of the source
    embed: list[Record] = field(default_factory=list)  # new, or with a changed text
    new: int = 0  # of `embed`, those with no point yet
    set_fields: list[Record] = field(default_factory=list)  # same text, other fields changed
    refresh: list[str] = field(default_factory=list)  # ids that get the document fields and token
    removed: int = 0  # points of the item that no record now matches
    unchanged: int = 0
    tokens: int = 0  # of the texts in `embed`

    @property
    def is_empty(self) -> bool:
        """True if nothing would be written."""
        return not (self.embed or self.set_fields or self.refresh or self.removed)


@dataclass(frozen=True)
class Applied:
    """What `apply` wrote."""

    records: int
    embedded: int  # records that were embedded or upserted
    tokens: int  # of the embedded texts
    fields_set: int  # records whose fields were set without embedding
    removed: int


@dataclass(frozen=True)
class _Stored:
    """What the collection holds of a point, for the comparison."""

    text_hash: str | None
    payload_hash: str | None
    doc_hash: str | None
    item_token: str | None


class Index:
    """The collection for one schema and spec, and the operations on an item's records."""

    def __init__(
        self,
        connect: Callable[[], QdrantClient],
        name: str | None = None,
        embedder: Embedder | None = None,
        cache: EmbeddingCache | None = None,
        workers: int = 4,
        schema: Schema = PROVISIONS,
    ) -> None:
        """Sets up the index.

        Args:
            connect: Makes a Qdrant client. Each thread that uses the index gets a client of its
                own, because the client's handling of texts that the server embeds is not safe to
                share between threads.
            name: The alias, such as `lex_provisions`, or None for the schema's. The collection is
                `<name>__<spec id>`.
            embedder: The dense embedder, which gives the spec its dense model and its limits on
                the size of a record. Without one the collection has sparse vectors only.
            cache: Where embedded vectors are kept by text hash, if they are.
            workers: How many items `apply_plans` writes at once.
            schema: The kind of collection: its fields, and how its records are built.
        """
        self._connect = connect
        self._local = threading.local()
        self.schema = schema
        self.name = name or schema.name
        self.spec = EmbeddingSpec.of(embedder, schema.text_version)
        self._embedder = embedder
        self._cache = cache
        self._workers = workers
        self._catalogue: Snapshot | None = None
        self._catalogue_lock = threading.Lock()
        self._tokeniser: Tokeniser = (
            embedder.tokeniser if embedder else tokeniser(self.spec.tokeniser)
        )

    @classmethod
    def connect(
        cls,
        url: str,
        name: str | None = None,
        *,
        api_key: str | None = None,
        embedder: Embedder | None = None,
        cache_dir: Path | None = None,
        workers: int = 4,
        schema: Schema = PROVISIONS,
    ) -> Index:
        """Makes an index on the Qdrant server at a URL.

        Args:
            url: The address of the server.
            name: The alias, such as `lex_provisions`, or None for the schema's.
            api_key: The server's API key, if it needs one.
            embedder: The dense embedder, or None for sparse vectors only.
            cache_dir: A directory for the embedding cache, or None for no cache.
            workers: How many items `apply_plans` writes at once.
            schema: The kind of collection.
        """
        cache = EmbeddingCache(cache_dir) if cache_dir else None
        return cls(
            lambda: QdrantClient(url=url, api_key=api_key, timeout=120),
            name,
            embedder,
            cache,
            workers,
            schema,
        )

    @property
    def client(self) -> QdrantClient:
        """The calling thread's client."""
        client = getattr(self._local, "client", None)
        if client is None:
            client = self._local.client = self._connect()
        return client

    @property
    def collection(self) -> str:
        """The name of the collection of this spec."""
        return f"{self.name}__{self.spec.id}"

    def ensure(self) -> None:
        """Creates the collection and its payload indexes if the collection does not exist.

        A collection that exists gets the payload indexes that it lacks.
        """
        if self.client.collection_exists(self.collection):
            held = self.client.get_collection(self.collection).payload_schema
            self._create_indexes(name for name in _indexed(self.schema) if name not in held)
            return
        dense = {}
        if self.spec.dense_model is not None:
            dense[DENSE] = models.VectorParams(
                size=self.spec.dimensions or 0,
                distance=models.Distance.COSINE,
                on_disk=True,
                quantization_config=models.ScalarQuantization(
                    scalar=models.ScalarQuantizationConfig(
                        type=models.ScalarType.INT8, quantile=0.99, always_ram=True
                    )
                ),
            )
        self.client.create_collection(
            self.collection,
            vectors_config=dense,
            sparse_vectors_config={SPARSE: models.SparseVectorParams(modifier=models.Modifier.IDF)},
            metadata={"spec": self.spec.model_dump(mode="json")},
        )
        self._create_indexes(_indexed(self.schema))

    def _create_indexes(self, names: Iterable[str]) -> None:
        """Creates the payload indexes of the schema's fields with these names."""
        wanted = set(names)
        for payload_field in self.schema.fields:
            if payload_field.index is not None and payload_field.name in wanted:
                self.client.create_payload_index(
                    self.collection,
                    payload_field.name,
                    _INDEX_TYPES[payload_field.index],
                    wait=True,
                )

    def catalogue(self) -> Snapshot:
        """Returns the items of the index, read when first wanted and then kept.

        They are read from the alias, which is complete while a new collection is being filled,
        or else from this collection. An index that holds nothing has an empty catalogue.
        """
        with self._catalogue_lock:
            if self._catalogue is None:
                source = next(
                    (
                        name
                        for name in (self.name, self.collection)
                        if self.client.collection_exists(name)
                    ),
                    None,
                )
                self._catalogue = read_catalogue(self.client, source) if source else Snapshot([])
            return self._catalogue

    def publish(self) -> None:
        """Points the alias at this collection, replacing where it pointed before."""
        self.client.update_collection_aliases(
            [
                models.CreateAliasOperation(
                    create_alias=models.CreateAlias(
                        collection_name=self.collection, alias_name=self.name
                    )
                )
            ]
        )

    def plan(self, source: Any, token: str | None = None, model: str | None = None) -> Plan:
        """Works out what applying a version of an item would write, and writes nothing.

        If the collection does not exist yet, every record counts as new.

        Args:
            source: The version of the item, as the schema's builder reads it: a `Legislation`
                for the provisions collection.
            token: The digest that names the version, if the caller has it, which saves computing
                it again: the digest of the item's fingerprint for the provisions collection.
            model: The hash of the stored parsed model, which the document record carries so that
                a reader can find the model.
        """
        extra = {"catalogue": self.catalogue} if self.schema.needs_catalogue else {}
        built = self.schema.build(source, self._tokeniser, self.spec.max_tokens, model, **extra)
        token = token or self.schema.token(source)
        item = self.schema.path(source)
        stored = self._stored(item) if self.client.collection_exists(self.collection) else {}
        plan = Plan(item=item, token=token, built=built)
        doc_hash = built.doc_hash
        for record in built.records:
            held = stored.pop(record.id, None)
            if held is None:
                plan.embed.append(record)
                plan.new += 1
            elif held.text_hash != record.text_hash:
                plan.embed.append(record)
            else:
                if held.payload_hash != record.payload_hash:
                    plan.set_fields.append(record)
                if held.doc_hash != doc_hash or held.item_token != token:
                    plan.refresh.append(record.id)
                if (
                    held.payload_hash == record.payload_hash
                    and held.doc_hash == doc_hash
                    and held.item_token == token
                ):
                    plan.unchanged += 1
        plan.removed = len(stored)
        plan.tokens = sum(self._tokeniser.count(record.text) for record in plan.embed)
        return plan

    def apply(self, source: Any, token: str | None = None, model: str | None = None) -> Applied:
        """Brings the item's records in the collection up to date with a version of it.

        Args:
            source: The version of the item to index; see `plan`.
            token: The digest that names the version, if the caller has it.
            model: The hash of the stored parsed model; see `plan`.

        Returns:
            What was written.

        Raises:
            index.embed.EmbeddingError: If embedding fails. Nothing is deleted then, and the item
                can be applied again.
        """
        self.ensure()
        (result,) = self.apply_plans([self.plan(source, token, model)])
        if isinstance(result, Exception):
            raise result
        return result

    def apply_plans(self, plans: Sequence[Plan]) -> list[Applied | Exception]:
        """Writes the plans of several items, embedding their texts together.

        The texts that the plans need embedded are gathered across the items, so the embedding
        requests are full whatever the size of each item. If the embedding service fails, the
        items are embedded one at a time, so that only the item whose text it fails on is lost.
        Each item is then written on its own, so one that fails does not stop the others.

        Args:
            plans: The plans, from `plan`, of different items.

        Returns:
            For each plan, what was written, or the error that stopped it. An item with an error
            is left as it was, or part-written, and can be applied again.
        """
        self.ensure()
        results: list[Applied | Exception | None] = [None] * len(plans)
        vectors: dict[str, list[float]] = {}
        try:
            vectors = self._embed([r for plan in plans for r in plan.embed])
        except EmbeddingError:
            for number, plan in enumerate(plans):
                try:
                    vectors.update(self._embed(plan.embed))
                except EmbeddingError as error:
                    results[number] = error

        def write(number: int) -> None:
            try:
                results[number] = self._write(plans[number], vectors)
            except Exception as error:
                logger.exception("writing %s failed", plans[number].item)
                results[number] = error

        todo = [n for n, result in enumerate(results) if result is None]
        with ThreadPoolExecutor(self._workers) as pool:
            list(pool.map(write, todo))
        return [r if r is not None else RuntimeError("not written") for r in results]

    def _write(self, plan: Plan, vectors: dict[str, list[float]]) -> Applied:
        """Writes one item: its upserts, its field updates, then the deletion of what is stale."""
        built, token = plan.built, plan.token
        common = {**built.fields, "doc_hash": built.doc_hash, "item_token": token}

        points = self._points(plan.embed, common, vectors)
        for start in range(0, len(points), _UPSERT_BATCH):
            self.client.upsert(self.collection, points[start : start + _UPSERT_BATCH], wait=True)

        operations: list[models.UpdateOperation] = []
        if plan.refresh:
            operations.extend(_replace(common, _names(self.schema.document_fields), plan.refresh))
        for record in plan.set_fields:
            # The display text is the same, since the text hash is, so it is not sent again.
            payload = {k: v for k, v in record.payload.items() if k != "text"}
            payload["payload_hash"] = record.payload_hash
            names = [name for name in _names(self.schema.record_fields) if name != "text"]
            operations.extend(_replace(payload, names, [record.id]))
        if operations:
            self.client.batch_update_points(self.collection, operations, wait=True)

        # Every current point has the new token now, so the points that do not are stale.
        self.client.delete(
            self.collection,
            models.FilterSelector(
                filter=models.Filter(
                    must=[_match("item", plan.item)],
                    must_not=[_match("item_token", token)],
                )
            ),
            wait=True,
        )
        return Applied(
            records=len(built.records),
            embedded=len(plan.embed),
            tokens=plan.tokens,
            fields_set=len(plan.set_fields),
            removed=plan.removed,
        )

    def delete_item(self, item: str) -> None:
        """Deletes every point of an item, for example when the item no longer exists."""
        self.client.delete(
            self.collection,
            models.FilterSelector(filter=models.Filter(must=[_match("item", item)])),
            wait=True,
        )

    def _stored(self, item: str) -> dict[str, _Stored]:
        """Reads the hashes of the points that the collection holds for an item."""
        stored: dict[str, _Stored] = {}
        offset = None
        query = models.Filter(must=[_match("item", item)])
        while True:
            points, offset = self.client.scroll(
                self.collection,
                scroll_filter=query,
                limit=_SCROLL_PAGE,
                offset=offset,
                with_payload=[f.name for f in BOOKKEEPING_FIELDS],
                with_vectors=False,
            )
            for point in points:
                payload = point.payload or {}
                stored[str(point.id)] = _Stored(
                    payload.get("text_hash"),
                    payload.get("payload_hash"),
                    payload.get("doc_hash"),
                    payload.get("item_token"),
                )
            if offset is None:
                return stored

    def _points(
        self, records: Sequence[Record], common: dict[str, Any], vectors: dict[str, list[float]]
    ) -> list[models.PointStruct]:
        """Makes the points for records: their vectors and their whole payload."""
        points = []
        for record in records:
            point_vectors: dict[str, Any] = {
                SPARSE: models.Document(text=record.text, model=self.spec.sparse_model)
            }
            if self.spec.dense_model is not None:
                point_vectors[DENSE] = vectors[record.text_hash]
            payload = {
                **common,
                **record.payload,
                "text_hash": record.text_hash,
                "payload_hash": record.payload_hash,
            }
            points.append(models.PointStruct(id=record.id, vector=point_vectors, payload=payload))
        return points

    def _embed(self, records: Sequence[Record]) -> dict[str, list[float]]:
        """Returns the dense vector of each distinct text of the records, by text hash.

        A vector comes from the cache where it is there, and the rest are embedded together.
        There are none if the spec has no dense vectors.
        """
        if self._embedder is None:
            return {}
        spec_id = self.spec.id
        vectors: dict[str, list[float]] = {}
        missing: dict[str, str] = {}  # text hash to text
        for record in records:
            if record.text_hash in vectors or record.text_hash in missing:
                continue
            cached = self._cache.get(spec_id, record.text_hash) if self._cache else None
            if cached is not None:
                vectors[record.text_hash] = cached
            else:
                missing[record.text_hash] = record.text
        if missing:
            made = self._embedder.embed(list(missing.values()))
            for text_hash, vector in zip(missing, made, strict=True):
                vectors[text_hash] = vector
                if self._cache:
                    self._cache.put(spec_id, text_hash, vector)
        return vectors


def _indexed(schema: Schema) -> list[str]:
    """Returns the names of the fields of a schema that Qdrant indexes."""
    return [f.name for f in schema.fields if f.index is not None]


def _match(key: str, value: str) -> models.FieldCondition:
    return models.FieldCondition(key=key, match=models.MatchValue(value=value))


def _names(fields: Sequence[Any]) -> list[str]:
    return [f.name for f in fields]


def _replace(
    payload: dict[str, Any], names: Sequence[str], ids: list[str]
) -> list[models.UpdateOperation]:
    """Returns the operations that set `payload` on points, and remove the `names` it lacks."""
    operations: list[models.UpdateOperation] = [
        models.SetPayloadOperation(set_payload=models.SetPayload(payload=payload, points=ids))
    ]
    gone = [name for name in names if name not in payload]
    if gone:
        operations.append(
            models.DeletePayloadOperation(
                delete_payload=models.DeletePayload(keys=gone, points=ids)
            )
        )
    return operations
