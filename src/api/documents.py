"""Parsed documents: finding an item's model through its document record, and keeping it.

The document record in the index holds the hash of the item's parsed model, which is a gzipped
JSON file in the blob store. A load reads the record, then the file, off the event loop, and a
few parsed documents are kept in memory.
"""

from __future__ import annotations

import asyncio
import gzip
from collections import OrderedDict

from index.reader import Searcher
from model.legislation import Legislation
from utils.blobs import RawStore


class Documents:
    """Loads the parsed model of an item."""

    def __init__(self, searcher: Searcher, store: RawStore, cache_size: int = 16) -> None:
        self._searcher = searcher
        self._store = store
        self._size = cache_size
        self._cache: OrderedDict[str, Legislation] = OrderedDict()
        self._loading: dict[str, asyncio.Future[Legislation | None]] = {}

    async def get(self, item: str) -> Legislation | None:
        """Returns the parsed model of an item, or None if the item is not indexed.

        Concurrent calls for one item share one load.

        Raises:
            LookupError: If the index points to a model that the store does not hold.
        """
        record = await self._searcher.document(item)
        if record is None:
            return None
        digest = record.payload.get("model")
        if not digest:
            raise LookupError(f"{item} has no stored model")
        cached = self._cache.get(digest)
        if cached is not None:
            self._cache.move_to_end(digest)
            return cached
        pending = self._loading.get(digest)
        if pending is None:
            pending = self._loading[digest] = asyncio.ensure_future(self._load(digest))
            pending.add_done_callback(lambda _: self._loading.pop(digest, None))
        return await asyncio.shield(pending)

    async def _load(self, digest: str) -> Legislation:
        legislation = await asyncio.to_thread(self._read, digest)
        self._cache[digest] = legislation
        if len(self._cache) > self._size:
            self._cache.popitem(last=False)
        return legislation

    def _read(self, digest: str) -> Legislation:
        try:
            data = self._store.get(digest)
        except KeyError:
            raise LookupError(f"the stored model {digest} is missing") from None
        return Legislation.model_validate_json(gzip.decompress(data))
