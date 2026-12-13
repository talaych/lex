"""Settings of the API, read from environment variables."""

from __future__ import annotations

import os
from collections.abc import Mapping

from pydantic import BaseModel, ConfigDict, Field


class Settings(BaseModel):
    """Where the API finds the index and the parsed models."""

    model_config = ConfigDict(frozen=True)

    qdrant_url: str = "http://localhost:6340"
    qdrant_api_key: str | None = None
    # Seconds that a request to Qdrant may take before it is given up, and answered with a 503.
    qdrant_timeout: int = Field(default=30, ge=1)
    index_name: str = "lex_provisions"  # the alias that the searcher reads
    auxiliary_index_name: str = "lex_auxiliary"  # the alias of the notes, which may not exist yet
    raw_store: str  # a directory, or an `az://account/container` address
    # How many parsed documents are kept in memory. A large Act is about 20 MB as a model.
    document_cache_size: int = Field(default=16, ge=1)

    @classmethod
    def from_env(cls, environ: Mapping[str, str] = os.environ) -> Settings:
        """Reads the settings from environment variables.

        Every field has a variable named `LEX_` and the field's name in capitals, such as
        `LEX_QDRANT_URL`. `raw_store` is required. Dense queries need `AZURE_OPENAI_ENDPOINT` and
        `AZURE_OPENAI_API_KEY`, which `index.embed.OpenAIEmbedder.from_env` reads.

        Raises:
            KeyError: If `LEX_RAW_STORE` is not set.
        """
        values = {
            name: environ[f"LEX_{name.upper()}"]
            for name in cls.model_fields
            if f"LEX_{name.upper()}" in environ
        }
        if "raw_store" not in values:
            raise KeyError("LEX_RAW_STORE")
        return cls.model_validate(values)
