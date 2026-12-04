"""Fingerprints of a document, and the differences between two.

A fingerprint is a compact summary of a `Legislation`: a hash for every provision's text, a hash
for the rest of its data, and a hash for the document's metadata. Two fingerprints say what changed
between two versions of an item, without keeping the old model. This is what decides whether an
item needs processing again, and which of its provisions.

The text hash is of the provision's own plain text, without its children's. It decides whether
the provision needs to be embedded again. The data hash covers what does not affect the embedding:
number, extent, dates, status, commentary and footnote references, and so on. The metadata hash
covers everything outside the provision tree except the fields that vary between fetches of the
same content, such as `Source.retrieved_at` and `Source.content_hash`.

A fingerprint is stored compressed. Changing what the hashes cover changes `FINGERPRINT_VERSION`,
and `diff` then treats every fingerprint of an older version as entirely changed.
"""

from __future__ import annotations

from pydantic import BaseModel, ConfigDict, Field

from model.legislation import Legislation

FINGERPRINT_VERSION = 1


class ProvisionPrint(BaseModel):
    """The hashes of one provision."""

    model_config = ConfigDict(frozen=True)

    text: str  # hash of the provision's own plain text and title
    data: str  # hash of the provision's other data, without its text or children


class Fingerprint(BaseModel):
    """The fingerprint of one document."""

    model_config = ConfigDict(frozen=True)

    version: int = FINGERPRINT_VERSION
    metadata: str
    # Keyed by provision: its URI, followed by `@` and its extent when it is a concurrent
    # variant, or its element id when it has no URI. The key is unique within a document.
    provisions: dict[str, ProvisionPrint]

    @property
    def digest(self) -> str:
        """A single hash of the whole fingerprint, for a quick equality check."""
        raise NotImplementedError

    def dumps(self) -> bytes:
        """Serialises the fingerprint, compressed, for storage.

        Returns:
            The bytes.
        """
        raise NotImplementedError

    @classmethod
    def loads(cls, data: bytes) -> Fingerprint:
        """Reads a fingerprint from the bytes of `dumps`.

        Args:
            data: The bytes.

        Returns:
            The fingerprint.

        Raises:
            ValueError: If the bytes are not a fingerprint.
        """
        raise NotImplementedError


def fingerprint(legislation: Legislation) -> Fingerprint:
    """Computes the fingerprint of a document.

    The result depends only on the model, so converting the same source again gives the same
    fingerprint, and two serialisations of the same content give equal fingerprints whatever
    order their attributes were in.

    Args:
        legislation: The document, with its provisions and concurrent variants.

    Returns:
        The fingerprint.
    """
    raise NotImplementedError


class Delta(BaseModel):
    """What differs between two fingerprints, by provision key."""

    model_config = ConfigDict(frozen=True)

    metadata_changed: bool = False
    added: list[str] = Field(default_factory=list)
    removed: list[str] = Field(default_factory=list)
    text_changed: list[str] = Field(default_factory=list)  # present in both, different text
    data_changed: list[str] = Field(default_factory=list)  # same text, different other data

    @property
    def is_empty(self) -> bool:
        """True if the two fingerprints are the same."""
        raise NotImplementedError

    @property
    def to_embed(self) -> list[str]:
        """The provisions whose embeddings are missing or stale: those added or with new text."""
        raise NotImplementedError


def diff(old: Fingerprint | None, new: Fingerprint) -> Delta:
    """Compares two fingerprints.

    Args:
        old: The earlier fingerprint, or None if there is none (everything is then added).
        new: The later fingerprint.

    Returns:
        The differences. An `old` of an earlier `FINGERPRINT_VERSION` than `new` counts as None.
    """
    raise NotImplementedError
