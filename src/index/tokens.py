"""Counting tokens, so that a record fits the input of the embedding model.

A `Tokeniser` is the tokeniser of an embedding model. The embedder carries the one of its model,
and the record builder counts with it to decide where a record is split.
"""

from __future__ import annotations

from functools import lru_cache
from typing import Protocol

import tiktoken


class Tokeniser(Protocol):
    """Counts the tokens in a text."""

    name: str

    def count(self, text: str) -> int:
        """Returns the number of tokens in the text."""
        ...


class TiktokenTokeniser:
    """A tiktoken encoding, such as `cl100k_base`, which the OpenAI embedding models use.

    The encoding's vocabulary is downloaded on first use. Set `TIKTOKEN_CACHE_DIR` to keep it in
    a directory, so that a host with no route to the download has it.
    """

    def __init__(self, name: str) -> None:
        self.name = name
        self._encoding = tiktoken.get_encoding(name)

    def count(self, text: str) -> int:
        """Returns the number of tokens in the text. Special-token strings count as text."""
        return len(self._encoding.encode_ordinary(text))


@lru_cache
def tokeniser(name: str) -> Tokeniser:
    """Returns the tokeniser of the given encoding name, which is made once."""
    return TiktokenTokeniser(name)
