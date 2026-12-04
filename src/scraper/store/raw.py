"""The raw store: immutable files named by the hash of their content.

It holds the downloaded XML and PDFs, the cached extractions of PDFs, and the parsed models.

Naming by content makes a write idempotent and safe to repeat, and lets a reader hold a file
while a newer one is written. Only the latest file of each kind for an item is kept; the scraper
deletes the file that a new one replaces once the state refers to the new one.
"""

from __future__ import annotations

from pathlib import Path
from typing import Protocol

from pydantic import BaseModel, ConfigDict


class BlobRef(BaseModel):
    """A stored file."""

    model_config = ConfigDict(frozen=True)

    hash: str  # sha256 of the content, in hex
    size: int


def content_hash(data: bytes) -> str:
    """Returns the hash that names a file.

    Args:
        data: The content.

    Returns:
        The sha256 digest in hex.
    """
    raise NotImplementedError


class RawStore(Protocol):
    """A place to keep raw files."""

    def put(self, data: bytes) -> BlobRef:
        """Stores a file, unless one with the same content is already there.

        Args:
            data: The content.

        Returns:
            The reference to the file.
        """
        ...

    def get(self, hash: str) -> bytes:
        """Reads a file.

        Args:
            hash: The hash of its content.

        Returns:
            The content.

        Raises:
            KeyError: If there is no such file.
        """
        ...

    def exists(self, hash: str) -> bool:
        """Reports whether a file is stored.

        Args:
            hash: The hash of its content.

        Returns:
            True if it is.
        """
        ...

    def delete(self, hash: str) -> None:
        """Removes a file. Removing a file that is not there is not an error.

        Args:
            hash: The hash of its content.
        """
        ...


class LocalRawStore:
    """A raw store in a directory, with files under a prefix of their hash.

    Writes go to a temporary file that is then renamed, so a reader never sees a partial file.
    """

    def __init__(self, root: Path) -> None:
        raise NotImplementedError

    def put(self, data: bytes) -> BlobRef:
        """Stores a file; see `RawStore.put`."""
        raise NotImplementedError

    def get(self, hash: str) -> bytes:
        """Reads a file; see `RawStore.get`."""
        raise NotImplementedError

    def exists(self, hash: str) -> bool:
        """Reports whether a file is stored; see `RawStore.exists`."""
        raise NotImplementedError

    def delete(self, hash: str) -> None:
        """Removes a file; see `RawStore.delete`."""
        raise NotImplementedError


class AzureBlobRawStore:
    """A raw store in an Azure Blob Storage container."""

    def __init__(self, account: str, container: str) -> None:
        raise NotImplementedError

    def put(self, data: bytes) -> BlobRef:
        """Stores a file; see `RawStore.put`."""
        raise NotImplementedError

    def get(self, hash: str) -> bytes:
        """Reads a file; see `RawStore.get`."""
        raise NotImplementedError

    def exists(self, hash: str) -> bool:
        """Reports whether a file is stored; see `RawStore.exists`."""
        raise NotImplementedError

    def delete(self, hash: str) -> None:
        """Removes a file; see `RawStore.delete`."""
        raise NotImplementedError


def open_raw_store(location: str) -> RawStore:
    """Opens the raw store at a location.

    Args:
        location: A directory path, or `az://account/container`.

    Returns:
        The store.

    Raises:
        ValueError: If the location is not understood.
    """
    raise NotImplementedError
