"""Content-addressed blob stores: immutable files named by the hash of their content.

The scraper keeps the downloaded XML and PDFs and the parsed models in one, and the API reads the
parsed models from it.

Naming by content makes a write idempotent and safe to repeat, and lets a reader hold a file
while a newer one is written. Only the latest file of each kind for an item is kept: the caller
deletes a superseded file once the state refers to the new one.
"""

from __future__ import annotations

import hashlib
import os
import re
import uuid
from abc import ABC, abstractmethod
from pathlib import Path
from typing import Protocol
from urllib.parse import urlparse

from azure.core.exceptions import ResourceNotFoundError
from azure.storage.blob import BlobServiceClient

_HASH = re.compile(r"[0-9a-f]{64}")
_SCHEME = re.compile(r"[A-Za-z][A-Za-z0-9+.\-]*://")
_CONNECTION_STRING_VARIABLE = "AZURE_STORAGE_CONNECTION_STRING"


def content_hash(data: bytes) -> str:
    """Returns the hash that names a file.

    Args:
        data: The content.

    Returns:
        The sha256 digest in hex.
    """
    return hashlib.sha256(data).hexdigest()


def _relative_name(digest: str) -> str:
    """Returns the path of a file under the root of a store: its first two hex digits, then it.

    Args:
        digest: The hash of the content.

    Returns:
        The name, `<2 hex>/<digest>`, which is the file path in a directory and the blob name in a
        container.

    Raises:
        ValueError: If the digest is not 64 lower-case hex digits, so no input can name a path
            outside the store.
    """
    if not _HASH.fullmatch(digest):
        raise ValueError(f"not a sha256 hex digest: {digest!r}")
    return f"{digest[:2]}/{digest}"


class RawStore(Protocol):
    """A place to keep raw files."""

    def put(self, data: bytes) -> str:
        """Stores a file, unless one with the same content is already there.

        Args:
            data: The content.

        Returns:
            The hash of the content, which names the file.
        """
        ...

    def get(self, digest: str) -> bytes:
        """Reads a file.

        Args:
            digest: The hash of its content.

        Returns:
            The content.

        Raises:
            KeyError: If there is no such file.
        """
        ...

    def exists(self, digest: str) -> bool:
        """Reports whether a file is stored.

        Args:
            digest: The hash of its content.

        Returns:
            True if it is.
        """
        ...

    def delete(self, digest: str) -> None:
        """Removes a file. Removing a file that is not there is not an error.

        Args:
            digest: The hash of its content.
        """
        ...


class _ContentAddressedStore(ABC):
    """The part of a raw store that is the same for every backend: `put`."""

    def put(self, data: bytes) -> str:
        """Stores a file; see `RawStore.put`."""
        digest = content_hash(data)
        if not self.exists(digest):
            self._write(digest, data)
        return digest

    @abstractmethod
    def exists(self, digest: str) -> bool:
        """Reports whether a file is stored; see `RawStore.exists`."""

    @abstractmethod
    def _write(self, digest: str, data: bytes) -> None:
        """Writes the file named by `digest`, replacing one that is already there."""


class LocalRawStore(_ContentAddressedStore):
    """A raw store in a directory, with files under a prefix of their hash.

    Writes go to a temporary file, named uniquely per write, in the directory of the target and
    are then renamed over it, so a reader never sees a partial file and concurrent writers of the
    same content do not disturb each other.

    Args:
        root: The directory of the store, which is created if it is missing.
    """

    def __init__(self, root: Path) -> None:
        self._root = Path(root)
        self._root.mkdir(parents=True, exist_ok=True)

    def get(self, digest: str) -> bytes:
        """Reads a file; see `RawStore.get`."""
        try:
            return (self._root / _relative_name(digest)).read_bytes()
        except FileNotFoundError:
            raise KeyError(digest) from None

    def exists(self, digest: str) -> bool:
        """Reports whether a file is stored; see `RawStore.exists`."""
        return (self._root / _relative_name(digest)).exists()

    def delete(self, digest: str) -> None:
        """Removes a file; see `RawStore.delete`."""
        (self._root / _relative_name(digest)).unlink(missing_ok=True)

    def _write(self, digest: str, data: bytes) -> None:
        path = self._root / _relative_name(digest)
        path.parent.mkdir(exist_ok=True)
        temporary = path.with_name(f".{digest}.{uuid.uuid4().hex}.tmp")
        try:
            temporary.write_bytes(data)
            os.replace(temporary, path)
        finally:
            temporary.unlink(missing_ok=True)


class AzureBlobRawStore(_ContentAddressedStore):
    """A raw store in an Azure Blob Storage container.

    Blobs are named like the files of `LocalRawStore`. If the environment variable
    `AZURE_STORAGE_CONNECTION_STRING` is set, it names the account (this is how the Azurite
    emulator is reached); otherwise the account is reached at
    `https://<account>.blob.core.windows.net` with `DefaultAzureCredential`. The container must
    exist; nothing is contacted until the first operation. The client is safe to share between
    threads.

    Args:
        account: The storage account name.
        container: The container name.
    """

    def __init__(self, account: str, container: str) -> None:
        connection_string = os.environ.get(_CONNECTION_STRING_VARIABLE)
        if connection_string:
            service = BlobServiceClient.from_connection_string(connection_string)
        else:
            from azure.identity import DefaultAzureCredential

            service = BlobServiceClient(
                f"https://{account}.blob.core.windows.net", credential=DefaultAzureCredential()
            )
        self._container = service.get_container_client(container)

    def get(self, digest: str) -> bytes:
        """Reads a file; see `RawStore.get`."""
        blob = self._container.get_blob_client(_relative_name(digest))
        try:
            return blob.download_blob().readall()
        except ResourceNotFoundError:
            raise KeyError(digest) from None

    def exists(self, digest: str) -> bool:
        """Reports whether a file is stored; see `RawStore.exists`."""
        return self._container.get_blob_client(_relative_name(digest)).exists()

    def delete(self, digest: str) -> None:
        """Removes a file; see `RawStore.delete`."""
        try:
            self._container.get_blob_client(_relative_name(digest)).delete_blob()
        except ResourceNotFoundError:
            pass

    def _write(self, digest: str, data: bytes) -> None:
        self._container.get_blob_client(_relative_name(digest)).upload_blob(data, overwrite=True)


def open_raw_store(location: str) -> RawStore:
    """Opens the raw store at a location.

    Args:
        location: A directory path, or `az://account/container`.

    Returns:
        The store.

    Raises:
        ValueError: If the location is not understood: an `az://` address without both an account
            and a container, or any other URL scheme.
    """
    if location.startswith("az://"):
        address = urlparse(location)
        container = address.path.strip("/")
        if not address.netloc or not container or "/" in container:
            raise ValueError(f"expected az://account/container, got {location!r}")
        return AzureBlobRawStore(address.netloc, container)
    if _SCHEME.match(location):
        raise ValueError(f"unsupported raw store location: {location!r}")
    return LocalRawStore(Path(location))
