"""Options common to all renderers.

`RenderOptions` is a frozen dataclass whose defaults give a full rendering. A caller changes only
the options it cares about.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Literal

from model.extent import Region


@dataclass(frozen=True)
class RenderOptions:
    """The settings that all renderers share.

    Each field has a comment that says what it controls. The defaults show every provision and
    variant, with amendment marks, annotations and repealed text as dots.
    """

    # Show only the text that applies in this region: provisions whose extent excludes it are
    # left out, and for concurrent provisions the variant covering it is chosen.
    region: Region | None = None
    # Which variants of a concurrent provision to show when `region` is not set.
    variants: Literal["all", "main"] = "all"
    # Show applied amendments in square brackets, with a reference to their commentary.
    amendment_marks: bool = True
    # Include commentaries and footnotes after the provision or document that cites them.
    annotations: bool = True
    # How repealed text appears: as the dots shown on legislation.gov.uk, or not at all.
    repealed: Literal["dots", "omit"] = "dots"
    # Heading level (1-6) given to the top of the rendered tree.
    heading_base: int = 1
    # Prefix for links to other legislation; None leaves citations as plain text.
    link_base: str | None = "https://www.legislation.gov.uk"
