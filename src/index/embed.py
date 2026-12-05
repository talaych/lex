"""Dense embeddings: the `Embedder` interface, the OpenAI implementation, and a cache.

An embedder has what the record builder needs to size records for its model: the tokeniser
that the model uses and the most tokens that it accepts in one input.

`OpenAIEmbedder` calls the embeddings endpoint of OpenAI or of an Azure OpenAI deployment, in
batches, with retries. `EmbeddingCache` keeps vectors by the hash of the text they embed, per
spec, so that a collection that is built again never pays twice for a text.
"""

from __future__ import annotations

import array
import logging
import os
import threading
import time
from collections.abc import Mapping, Sequence
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from typing import Protocol

import httpx

from index.tokens import Tokeniser, tokeniser

logger = logging.getLogger(__name__)

# How many texts, and how many tokens, go in one request. A deployment limits the tokens a minute
# and enforces it over short windows, so a request must be well inside a window's share.
_BATCH_TEXTS = 64
_BATCH_TOKENS = 20_000

# How many times a request is tried before the embedding fails.
_RETRIES = 6

# The share of `tokens_per_minute` that requests are spaced to use, which leaves some room.
_PACE_SHARE = 0.9

# The tokeniser and input limit of the OpenAI embedding models.
_OPENAI_TOKENISER = "cl100k_base"
_OPENAI_MAX_TOKENS = 8191


class Embedder(Protocol):
    """Makes dense vectors for texts."""

    model: str
    dimensions: int
    tokeniser: Tokeniser  # the one the model counts its input in
    max_tokens: int  # the most tokens the model takes in one input

    def embed(self, texts: Sequence[str]) -> list[list[float]]:
        """Returns one vector for each text, in order."""
        ...


class EmbeddingError(RuntimeError):
    """The embeddings service did not give vectors."""


class OpenAIEmbedder:
    """Embeds with the embeddings endpoint of OpenAI, or of an Azure OpenAI deployment.

    Requests of one call are sent `concurrency` at a time. If `tokens_per_minute` is set, requests
    are spaced so that the tokens sent stay within it, since a request over the deployment's limit
    is refused and has to be sent again.

    For OpenAI, `base_url` is `https://api.openai.com/v1` and the key is sent as a bearer token.
    For Azure OpenAI, `base_url` is the resource endpoint, `model` is the deployment name, and
    `azure_api_version` is set, so the request goes to `/openai/deployments/{model}/embeddings`
    with an `api-key` header.
    """

    def __init__(
        self,
        model: str,
        dimensions: int,
        api_key: str,
        *,
        base_url: str = "https://api.openai.com/v1",
        azure_api_version: str | None = None,
        client: httpx.Client | None = None,
        concurrency: int = 4,
        tokens_per_minute: int | None = None,
    ) -> None:
        self.model = model
        self._concurrency = concurrency
        self._rate = _PACE_SHARE * tokens_per_minute / 60 if tokens_per_minute else None
        self._next = 0.0  # when the next request may start, on the monotonic clock
        self._pace_lock = threading.Lock()
        self.dimensions = dimensions
        self.tokeniser = tokeniser(_OPENAI_TOKENISER)
        self.max_tokens = _OPENAI_MAX_TOKENS
        self._client = client or httpx.Client(timeout=60)
        if azure_api_version:
            base = base_url.rstrip("/")
            self._url = f"{base}/openai/deployments/{model}/embeddings"
            self._params = {"api-version": azure_api_version}
            self._headers = {"api-key": api_key}
        else:
            self._url = f"{base_url.rstrip('/')}/embeddings"
            self._params = {}
            self._headers = {"Authorization": f"Bearer {api_key}"}

    @classmethod
    def from_env(cls, environ: Mapping[str, str] = os.environ) -> OpenAIEmbedder:
        """Makes an embedder for an Azure OpenAI deployment from environment variables.

        `AZURE_OPENAI_ENDPOINT` and `AZURE_OPENAI_API_KEY` are required.
        `AZURE_OPENAI_EMBEDDING_DEPLOYMENT` (default `text-embedding-3-large`),
        `AZURE_OPENAI_EMBEDDING_DIMENSIONS` (default 1024), `AZURE_OPENAI_API_VERSION` (default
        `2024-02-01`) and `AZURE_OPENAI_EMBEDDING_TPM` (the deployment's tokens a minute, default
        250000, the quota of the deployment in use) are optional.

        Raises:
            KeyError: If a required variable is not set.
        """
        return cls(
            environ.get("AZURE_OPENAI_EMBEDDING_DEPLOYMENT", "text-embedding-3-large"),
            int(environ.get("AZURE_OPENAI_EMBEDDING_DIMENSIONS", "1024")),
            environ["AZURE_OPENAI_API_KEY"],
            base_url=environ["AZURE_OPENAI_ENDPOINT"],
            azure_api_version=environ.get("AZURE_OPENAI_API_VERSION", "2024-02-01"),
            tokens_per_minute=int(environ.get("AZURE_OPENAI_EMBEDDING_TPM", "250000")),
        )

    def embed(self, texts: Sequence[str]) -> list[list[float]]:
        """Returns one vector for each text, in order.

        Raises:
            EmbeddingError: If a request fails after its retries.
        """
        batches = self._batches(texts)
        with ThreadPoolExecutor(self._concurrency) as pool:
            return [vector for vectors in pool.map(self._paced, batches) for vector in vectors]

    def _paced(self, batch: list[str]) -> list[list[float]]:
        """Waits for the batch's turn in the token budget, then sends it."""
        if self._rate is not None:
            tokens = sum(self.tokeniser.count(text) for text in batch)
            with self._pace_lock:
                now = time.monotonic()
                start = max(now, self._next)
                self._next = start + tokens / self._rate
            if start > now:
                time.sleep(start - now)
        return self._request(batch)

    def _batches(self, texts: Sequence[str]) -> list[list[str]]:
        """Groups texts into requests of at most `_BATCH_TEXTS` texts and `_BATCH_TOKENS` tokens."""
        batches: list[list[str]] = []
        current: list[str] = []
        tokens = 0
        for text in texts:
            size = self.tokeniser.count(text)
            if current and (len(current) >= _BATCH_TEXTS or tokens + size > _BATCH_TOKENS):
                batches.append(current)
                current, tokens = [], 0
            current.append(text)
            tokens += size
        if current:
            batches.append(current)
        return batches

    def _request(self, batch: list[str]) -> list[list[float]]:
        body = {"input": batch, "model": self.model, "dimensions": self.dimensions}
        for attempt in range(_RETRIES):
            try:
                response = self._client.post(
                    self._url, params=self._params, headers=self._headers, json=body
                )
            except httpx.TransportError as error:
                reason = str(error)
            else:
                if response.status_code == 200:
                    data = sorted(response.json()["data"], key=lambda d: d["index"])
                    return [d["embedding"] for d in data]
                if response.status_code not in (408, 429) and response.status_code < 500:
                    raise EmbeddingError(
                        f"embeddings: {response.status_code} {response.text[:200]}"
                    )
                reason = f"status {response.status_code}"
                wait = response.headers.get("retry-after")
                if wait and wait.isdigit():
                    logger.warning("embeddings request refused (%s); waiting %ss", reason, wait)
                    time.sleep(min(int(wait), 60))
                    continue
            delay = min(2**attempt, 30)
            logger.warning("embeddings request failed (%s); retrying in %ss", reason, delay)
            time.sleep(delay)
        raise EmbeddingError("embeddings request failed after retries")


class EmbeddingCache:
    """A directory of vectors, by spec and by the hash of the embedded text.

    A vector is a file of 32-bit floats, `<root>/<spec id>/<2 hex>/<hash>`. A write goes to a
    temporary file first, so a reader never sees half a vector.
    """

    def __init__(self, root: Path) -> None:
        self._root = root

    def _path(self, spec_id: str, text_hash: str) -> Path:
        return self._root / spec_id / text_hash[:2] / text_hash

    def get(self, spec_id: str, text_hash: str) -> list[float] | None:
        """Returns the vector for a text hash, or None if it is not cached."""
        try:
            data = self._path(spec_id, text_hash).read_bytes()
        except FileNotFoundError:
            return None
        values = array.array("f")
        values.frombytes(data)
        return values.tolist()

    def put(self, spec_id: str, text_hash: str, vector: Sequence[float]) -> None:
        """Stores the vector for a text hash."""
        path = self._path(spec_id, text_hash)
        path.parent.mkdir(parents=True, exist_ok=True)
        temporary = path.with_suffix(".tmp")
        temporary.write_bytes(array.array("f", vector).tobytes())
        temporary.replace(path)
