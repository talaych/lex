"""The blocks of text that a PDF or a transcript is read into, before structure is inferred.

A `Chunk` is one paragraph, heading, table or footnote, in reading order.
`model.legislation.pdf.layout` makes them from the geometry of a PDF's pages and
`model.legislation.pdf.transcript` from a vision model's transcript, and
`model.legislation.pdf.structure` reads provisions from them.
"""

from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, ConfigDict

ChunkKind = Literal["text", "heading", "table", "footnote"]


class Chunk(BaseModel):
    """One block of text from a PDF.

    A table is the rows joined by newlines, each row's cells joined by ` | `.
    """

    model_config = ConfigDict(frozen=True)

    kind: ChunkKind
    text: str
    page: int  # 1-based page where the chunk starts
    y: float = 0.0  # vertical position of its first line on that page
    indented: bool = False  # its first line is indented relative to the body column
