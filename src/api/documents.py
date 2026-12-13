"""Parsed documents: finding an item's model through its document record, and keeping it.

The document record in the index holds the hash of the item's parsed model, which is a gzipped
JSON file in the blob store. A load reads the record, then the file, off the event loop, and a
few parsed documents are kept in memory. The model's `source` holds the hash of the file the item
was made from, which is in the same store, so the original is read the same way.
"""

from __future__ import annotations

import asyncio
import gzip
from collections import OrderedDict
from typing import Generic, NamedTuple, TypeVar

from pydantic import BaseModel

from api.resolve import Catalogue
from index.reader import Searcher
from model.legislation import Legislation, SourceKind
from utils.blobs import RawStore

M = TypeVar("M", bound=BaseModel)


class Original(NamedTuple):
    """The file that an item was made from."""

    data: bytes
    media_type: str
    filename: str
    digest: str  # its hash, which names it in the store


class ModelCache(Generic[M]):
    """Loads gzipped JSON models from the blob store by their hash, and keeps a few in memory."""

    def __init__(self, store: RawStore, model: type[M], size: int = 16) -> None:
        self._store = store
        self._model = model
        self._size = size
        self._cache: OrderedDict[str, M] = OrderedDict()
        self._loading: dict[str, asyncio.Future[M]] = {}

    async def get(self, digest: str) -> M:
        """Returns the model stored under a hash. Concurrent calls for one hash share one load.

        Raises:
            LookupError: If the store does not hold it.
        """
        cached = self._cache.get(digest)
        if cached is not None:
            self._cache.move_to_end(digest)
            return cached
        pending = self._loading.get(digest)
        if pending is None:
            pending = self._loading[digest] = asyncio.ensure_future(self._load(digest))
            pending.add_done_callback(lambda _: self._loading.pop(digest, None))
        return await asyncio.shield(pending)

    async def _load(self, digest: str) -> M:
        model = await asyncio.to_thread(self._read, digest)
        self._cache[digest] = model
        if len(self._cache) > self._size:
            self._cache.popitem(last=False)
        return model

    def _read(self, digest: str) -> M:
        try:
            data = self._store.get(digest)
        except KeyError:
            raise LookupError(f"the stored model {digest} is missing") from None
        return self._model.model_validate_json(gzip.decompress(data))


class Documents:
    """Loads the parsed model of an item."""

    def __init__(
        self,
        searcher: Searcher,
        store: RawStore,
        cache_size: int = 16,
        catalogue: Catalogue | None = None,
    ) -> None:
        self._searcher = searcher
        self._store = store
        self._catalogue = catalogue
        self._models = ModelCache(store, Legislation, cache_size)

    async def get(self, item: str) -> Legislation | None:
        """Returns the parsed model of an item, or None if the item is not indexed.

        Concurrent calls for one item share one load. A path that names no item but that the site
        redirects to one (the calendar year of a regnal-era Act, or the number of an instrument
        under another of the types that share S.I. numbers) gives that item's model.

        Raises:
            LookupError: If the index points to a model that the store does not hold.
            api.resolve.Ambiguous: If the path names no item and stands for several.
        """
        record = await self._searcher.document(item)
        if record is None and self._catalogue is not None:
            real = await self._catalogue.canonical(item)
            record = await self._searcher.document(real) if real != item else None
        if record is None:
            return None
        digest = record.payload.get("model")
        if not digest:
            raise LookupError(f"{item} has no stored model")
        return await self._models.get(digest)

    async def original(self, item: str) -> Original | None:
        """Returns the file that an item was made from, or None if the item is not indexed.

        That is the CLML of an item that has text, and the PDF of one that has none.

        Raises:
            LookupError: If the model names no file, or the store does not hold it.
        """
        legislation = await self.get(item)
        if legislation is None:
            return None
        source = legislation.source
        if source.content_hash is None:
            raise LookupError(f"{item} has no stored original")
        try:
            data = await asyncio.to_thread(self._store.get, source.content_hash)
        except KeyError:
            raise LookupError(f"the stored original {source.content_hash} is missing") from None
        xml = source.kind is SourceKind.CLML
        return Original(
            data,
            "application/xml" if xml else "application/pdf",
            f"{legislation.id.path.replace('/', '-')}.{'xml' if xml else 'pdf'}",
            source.content_hash,
        )
