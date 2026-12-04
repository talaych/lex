"""Records where a CLML document differs from what the model understands."""

from __future__ import annotations

from collections import Counter


class Drift:
    """Collects unknown elements, unknown attributes and unreadable values met while parsing.
    Each distinct occurrence is logged as a warning once; counts are kept for `summary`."""

    def __init__(self) -> None:
        self.counts: Counter[str] = Counter()

    def unknown_element(self, tag: str, parent: str) -> None:
        raise NotImplementedError

    def unknown_attribute(self, tag: str, attribute: str) -> None:
        raise NotImplementedError

    def bad_value(self, tag: str, attribute: str, value: str) -> None:
        """A value that could not be parsed (an extent, date or number)."""
        raise NotImplementedError

    def summary(self) -> dict[str, int]:
        """Counts by description, for reporting at the end of a run."""
        raise NotImplementedError
