"""The hash that names a file, in a module that imports nothing heavy."""

from __future__ import annotations

import hashlib


def content_hash(data: bytes) -> str:
    """Returns the hash that names a file.

    Args:
        data: The content.

    Returns:
        The sha256 digest in hex.
    """
    return hashlib.sha256(data).hexdigest()
