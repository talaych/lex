"""The embedding spec: the settings that fix the vectors and records of a collection.

A collection holds the records and vectors of one spec. Anything that changes the vectors of an
unchanged item changes the spec: the dense model and its size, the sparse model, the tokeniser and
token limit that set where a record is split, and the version of the text builder. A new spec is
a new collection that is filled in the background. The alias that the API queries is moved to it
when it is complete.
"""

from __future__ import annotations

import re
from typing import TYPE_CHECKING

from pydantic import BaseModel, ConfigDict

if TYPE_CHECKING:
    from index.embed import Embedder

# The version of the text builder (`build.py` and `model.render.text`) of the provisions
# collection. It changes when the text of a record changes.
TEXT_VERSION = 1

# The same for the auxiliary collection, which has its own version so that a change to the text of
# its records does not change the spec of the provisions collection.
AUX_TEXT_VERSION = 1

# The version of the provision record builder (`build.py`) as it applies to the records of an item
# that already exist. It is not part of the spec, so it neither names nor creates a collection. It
# is part of the token of an item's records (`item_token`), so the writer sees every record of an
# item as out of date, and the state sees every item as pending, when it is raised. That is how a
# change to which records an item has, or to their fields, that leaves the text of the records that
# remain as it was reaches the collection: the writer embeds only the records whose text changed,
# updates the fields of the rest, and deletes the records that are no longer made.
BUILD_VERSION = 1

# What follows a fingerprint digest in the token of an item's records.
BUILD_SUFFIX = f"+b{BUILD_VERSION}"

# The sparse model, which Qdrant runs on the text of a record, for both documents and queries.
_SPARSE_MODEL = "Qdrant/bm25"

# Where a record is split when there is no dense embedder: the tokeniser and input limit of the
# OpenAI embedding models. A collection without dense vectors then has the same records as one
# with them.
_DEFAULT_TOKENISER = "cl100k_base"
_DEFAULT_MAX_TOKENS = 8191


def item_token(digest: str) -> str:
    """Returns the token that names a version of an item's provision records.

    Args:
        digest: The digest of the item's fingerprint.

    Returns:
        The digest followed by the build version.
    """
    return digest + BUILD_SUFFIX


class EmbeddingSpec(BaseModel):
    """What a collection's vectors and records are made of.

    Sparse vectors are always present. Dense vectors are present when `dense_model` is set.
    """

    model_config = ConfigDict(frozen=True)

    dense_model: str | None = None  # None: sparse vectors only
    dimensions: int | None = None  # of the dense vectors
    sparse_model: str = _SPARSE_MODEL
    tokeniser: str = _DEFAULT_TOKENISER  # names the encoding that counts a record's tokens
    max_tokens: int = _DEFAULT_MAX_TOKENS  # a record is split to be within this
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
        sparse = "" if self.sparse_model == _SPARSE_MODEL else f"-{self.sparse_model}"
        raw = f"{dense}{sparse}-{self.tokeniser}-{self.max_tokens}-t{self.text_version}"
        return re.sub(r"[^a-z0-9]+", "-", raw.lower())
