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
from typing import NamedTuple

from index.reader import Searcher
from model.legislation import Legislation, SourceKind
from utils.blobs import RawStore


class Original(NamedTuple):
    """The file that an item was made from."""

    data: bytes
    media_type: str
    filename: str
    digest: str  # its hash, which names it in the store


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
