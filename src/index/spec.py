"""The embedding spec: the settings that decide what the vectors and records of a spec are.

A collection holds the records and vectors of one spec. Anything that changes the vectors of an
unchanged item changes the spec: the dense model and its size, the sparse model, the tokeniser and
token limit that decide where a record is split, and the version of the text builder. A new spec
is a new collection that is filled in the background, and the alias that the API queries is moved
to it when it is complete.
"""

from __future__ import annotations

import re
from typing import TYPE_CHECKING

from pydantic import BaseModel, ConfigDict

if TYPE_CHECKING:
    from index.embed import Embedder

# Version of the text builder (`build.py` and `model.render.text`): the text of a record.
TEXT_VERSION = 1

# The same for the auxiliary collection. It has its own, so that a change to the text of its
# records never changes the spec of the provisions collection, and so never re-embeds it.
AUX_TEXT_VERSION = 1

# The sparse model, which Qdrant runs on the text of a record, for both documents and queries.
SPARSE_MODEL = "Qdrant/bm25"

# Where a record is split when there is no dense embedder to say: the tokeniser and input limit
# of the OpenAI embedding models, so that a collection without dense vectors has the records that
# one with them would.
DEFAULT_TOKENISER = "cl100k_base"
DEFAULT_MAX_TOKENS = 8191


class EmbeddingSpec(BaseModel):
    """What a collection's vectors and records are made of.

    Sparse vectors are always present. Dense vectors are present when `dense_model` is set.
    """

    model_config = ConfigDict(frozen=True)

    dense_model: str | None = None  # None: sparse vectors only
    dimensions: int | None = None  # of the dense vectors
    sparse_model: str = SPARSE_MODEL
    tokeniser: str = DEFAULT_TOKENISER  # names the encoding that counts a record's tokens
    max_tokens: int = DEFAULT_MAX_TOKENS  # a record is split to be within this
    text_version: int = TEXT_VERSION

    @classmethod
    def of(cls, embedder: Embedder | None, text_version: int = TEXT_VERSION) -> EmbeddingSpec:
        """Returns the spec of an embedder, or of no dense vectors if there is none.

        Args:
            embedder: The dense embedder, or None for sparse vectors only.
            text_version: The version of the text builder of the collection.
        """
        if embedder is None:
            return cls(text_version=text_version)
        return cls(
            dense_model=embedder.model,
            dimensions=embedder.dimensions,
            tokeniser=embedder.tokeniser.name,
            max_tokens=embedder.max_tokens,
            text_version=text_version,
        )

    @property
    def id(self) -> str:
        """A short name for the spec, safe in a collection name."""
        dense = "sparse" if self.dense_model is None else f"{self.dense_model}-{self.dimensions}"
        sparse = "" if self.sparse_model == SPARSE_MODEL else f"-{self.sparse_model}"
        raw = f"{dense}{sparse}-{self.tokeniser}-{self.max_tokens}-t{self.text_version}"
        return re.sub(r"[^a-z0-9]+", "-", raw.lower())
