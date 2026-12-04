"""Records where a CLML document differs from what the model understands.

`Drift` is the collector that every converter in `model.clml` reports to. Unfamiliar content is
logged and counted, never raised, so conversion always carries on.
"""

from __future__ import annotations

import logging
from collections import Counter

log = logging.getLogger("model.clml.drift")


class Drift:
    """Collects the unfamiliar content met while converting CLML.

    This covers unknown elements, unknown attributes, unreadable values, repeated ids and dangling
    note references. Each distinct occurrence is logged once, as a warning. Every occurrence is
    counted, and `summary` reports the counts.

    Attributes:
        counts: The number of occurrences of each description.
    """

    def __init__(self) -> None:
        self.counts: Counter[str] = Counter()

    def _note(self, description: str) -> None:
        """Counts an occurrence, and logs it if it is the first of its description."""
        if self.counts[description] == 0:
            log.warning(description)
        self.counts[description] += 1

    def unknown_element(self, tag: str, parent: str) -> None:
        """Reports an element that the model does not know, found inside `parent`."""
        self._note(f"unknown element <{tag}> in <{parent}>")

    def unknown_attribute(self, tag: str, attribute: str) -> None:
        """Reports an attribute that the model does not know, found on the element `tag`."""
        self._note(f"unknown attribute {attribute} on <{tag}>")

    def bad_value(self, tag: str, attribute: str, value: str) -> None:
        """Reports a value that could not be read, such as an extent, date or number.

        Args:
            tag: The element that held the value.
            attribute: The attribute that held the value (`text` for element text).
            value: The unreadable value.
        """
        self._note(f"unreadable {attribute} on <{tag}>: {value!r}")

    def alternative_texts(self, tag: str) -> None:
        """Reports a retained repeal that sits beside the addition that replaces it.

        The two texts apply to different extents, so the element holds alternatives, not one text.

        Args:
            tag: The element that holds both, such as `Pnumber`.
        """
        self._note(f"retained repeal beside its replacing addition in <{tag}>")

    def duplicate_id(self, tag: str, value: str) -> None:
        """Reports an `id` that an earlier element of the same kind already has.

        Args:
            tag: The element that repeated the id.
            value: The repeated id.
        """
        self._note(f"duplicate id {value!r} on <{tag}>")

    def dangling_reference(self, note: str) -> None:
        """Reports a reference to a note that the document does not hold.

        Args:
            note: The kind of note, such as `commentary`, `footnote` or `margin note`.
        """
        self._note(f"reference to a {note} that is not in the document")

    def summary(self) -> dict[str, int]:
        """Returns the number of occurrences of each description, to report at the end of a run."""
        return dict(self.counts)
