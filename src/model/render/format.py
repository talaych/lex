"""Formatting rules shared by the renderers.

Each function turns one stored fact into the text that a reader sees, so that every renderer
shows numbers, list labels, elisions, amendments, notes and links in the same way.
"""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass, field

from model.content import Amendment, Block, Citation, Elision, Inline, Link, ListBlock, ListItem
from model.explanatory_notes.explanatory_note import ExplanatoryNote
from model.legislation import Legislation
from model.provision import Content, Provision
from model.render.options import RenderOptions

# The roman numerals, from the largest value down, that `_roman` uses.
_ROMAN = ((1000, "m"), (900, "cm"), (500, "d"), (400, "cd"), (100, "c"), (90, "xc"), (50, "l"))
_ROMAN += ((40, "xl"), (10, "x"), (9, "ix"), (5, "v"), (4, "iv"), (1, "i"))
# The bullet for each `ListBlock.decoration` of an unordered list.
_BULLETS = {"bullet": "•", "dash": "–", "arrow": "→", "none": ""}
# The format for each `ListBlock.decoration` of an ordered list, with `{}` for the number.
_DECORATION = {
    "none": "{}",
    "parens": "({})",
    "parenRight": "{})",
    "brackets": "[{}]",
    "bracketRight": "{}]",
    "period": "{}.",
    "colon": "{}:",
}
_SITE = "http://www.legislation.gov.uk"


def number_label(provision: Provision) -> str:
    """Returns the provision's number as it is printed.

    The printed form is the bare number with its punctuation. The punctuation is taken from
    `punc_before` and `punc_after` when they are set, and an empty string suppresses it.
    Otherwise it is implied by the level: a full stop after a top-level provision and brackets
    for lower levels. A provision with no level, such as a part or a schedule, has none.

    Args:
        provision: The provision whose number is wanted.

    Returns:
        The printed number, or an empty string if the provision has none.
    """
    number = provision.number
    if not number:
        return ""
    level = provision.level
    if level is None:
        before, after = "", ""
    elif level == 1:
        before, after = "", "."
    else:
        before, after = "(", ")"
    if provision.punc_before is not None:
        before = provision.punc_before
    if provision.punc_after is not None:
        after = provision.punc_after
    return f"{before}{number}{after}"


def list_label(block: ListBlock, index: int, item: ListItem) -> str:
    """Returns the label of one item of a list.

    The label is the item's own `number_override` when the source gave one, and an empty override
    means none. An override of an ordered list that is a bare number or letter (`a`) is put inside
    the list's decoration, as the site prints it; one that has punctuation (`(a)`) is already
    printed. Otherwise the label is worked out from the list's type, start and decoration: a
    bullet for an unordered list, and for an ordered one the item's number in the list's numerals,
    inside its decoration. A list of type `other` has no label unless an override gives it.

    Args:
        block: The list that holds the item.
        index: The position of the item in the list, counting from zero.
        item: The item to label.
    """
    if (label := item.number_override) is not None:
        if block.ordered and block.decoration and label.isalnum():
            return _DECORATION.get(block.decoration, "{}.").format(label)
        return label
    if not block.ordered:
        return _BULLETS.get(block.decoration or "bullet", "•")
    if block.list_type == "other":
        return ""
    number = (block.start or 1) + index
    kind = block.list_type or "arabic"
    text = {
        "roman": lambda: _roman(number),
        "romanUpper": lambda: _roman(number).upper(),
        "alpha": lambda: _alpha(number),
        "alphaUpper": lambda: _alpha(number).upper(),
    }.get(kind, lambda: str(number))()
    return _DECORATION.get(block.decoration or "period", "{}.").format(text)


def _roman(number: int) -> str:
    """Returns a number as lower-case roman numerals."""
    out = ""
    for value, numeral in _ROMAN:
        while number >= value:
            out += numeral
            number -= value
    return out


def _alpha(number: int) -> str:
    """Returns 1 as `a`, 26 as `z`, 27 as `aa`."""
    out = ""
    while number > 0:
        number, rest = divmod(number - 1, 26)
        out = chr(97 + rest) + out
    return out


def elision_text(elision: Elision) -> str:
    """Returns repealed text as dots, in the form used by legislation.gov.uk.

    Args:
        elision: The elision to show.
    """
    return elision.text.strip() or ". . ."


def amendment_marks(runs: Sequence[Inline], index: int) -> tuple[str, str]:
    """Returns the opening and closing marks shown around an amendment.

    The marks are square brackets. When one change is split over several runs, only the first
    run carries the opening mark and only the last carries the closing mark.

    Args:
        runs: The runs that the amendment is one of.
        index: The position of the amendment in `runs`.

    Returns:
        The opening and closing marks, as a pair.
    """
    run = runs[index]
    assert isinstance(run, Amendment)
    if run.change_id is None:
        return "[", "]"

    def same(other: Inline | None) -> bool:
        return isinstance(other, Amendment) and other.change_id == run.change_id

    before = runs[index - 1] if index > 0 else None
    after = runs[index + 1] if index + 1 < len(runs) else None
    return ("" if same(before) else "[", "" if same(after) else "]")


def heading_level(provision: Provision, depth: int, options: RenderOptions) -> int:
    """Returns the heading level, from 1 to 6, for a provision.

    Args:
        provision: The provision to give a heading.
        depth: How many levels the provision is below the top of the output.
        options: The render options; `heading_base` gives the level at the top.
    """
    return max(1, min(6, options.heading_base + depth))


def shown(provision: Provision, options: RenderOptions) -> list[Provision]:
    """Returns the versions of a provision to show: itself and its variants, or fewer.

    A provision that `region` excludes, or that is repealed when repealed text is left out, is
    not shown. Of a provision with concurrent variants for other extents, `region` picks the one
    that covers it (the main one if none does), `variants="main"` the main one, and otherwise
    all are shown, the main one first.

    Args:
        provision: The provision to test.
        options: The render options; `region`, `variants` and `repealed` decide what is shown.

    Returns:
        The provisions to render, in order. It is empty if the provision is not shown.
    """
    versions = [provision, *provision.concurrent]
    if options.region is not None:
        covering = [p for p in versions if _covers(p, options)]
        versions = covering[:1] if covering else []
    elif options.variants == "main":
        versions = versions[:1]
    return [p for p in versions if not (options.repealed == "omit" and p.is_repealed)]


def visible(provision: Provision, options: RenderOptions) -> bool:
    """Returns whether the provision is shown under the region and variant options.

    Args:
        provision: The provision to test.
        options: The render options; `region` and `variants` decide what is shown.
    """
    return bool(shown(provision, options))


def _covers(provision: Provision, options: RenderOptions) -> bool:
    """Reports whether the provision's extent includes the region, or states none."""
    extent = provision.extent
    return not (extent and extent.regions and options.region not in extent.regions)


def site_url(uri: str | None, options: RenderOptions) -> str | None:
    """Returns the address on the site for a legislation URI, or None if it should not be linked.

    Args:
        uri: A URI such as `http://www.legislation.gov.uk/id/ukpga/2018/12/section/3`.
        options: The render options; `link_base` is the site's address, or None for no links.
    """
    if not uri or options.link_base is None:
        return None
    if uri.startswith(_SITE):
        return options.link_base.rstrip("/") + uri.removeprefix(_SITE).replace("/id/", "/", 1)
    return uri if uri.startswith(("http://", "https://")) else None


def citation_url(citation: Citation, options: RenderOptions) -> str | None:
    """Returns where a citation links to, from its URI, or None if it has none or links are off."""
    if citation.uri:
        return site_url(citation.uri, options)
    return None


def link_target(link: Link, options: RenderOptions) -> str | None:
    """Returns where a link goes: its external address, or `#ref` for an element of the document.

    Only `http` and `https` addresses are returned, so that a link in the source cannot run code.
    """
    if link.uri:
        mapped = site_url(link.uri, options)
        return mapped or (link.uri if link.uri.startswith(("http://", "https://")) else None)
    return f"#{link.ref}" if link.ref else None


@dataclass
class Note:
    """A note as it is shown: its label, what kind it is, and its content."""

    label: str
    kind: str  # `commentary`, `footnote` or `margin`
    id: str
    type: str | None  # a commentary's type letter
    content: Sequence[Block | Content] = field(default_factory=list)


class Annotations:
    """The notes that a rendering refers to, labelled in the order they are first cited.

    A commentary is labelled with its type and its number among those of the type (`F1`, `C2`,
    as on the site), a footnote with its own number, or its place in the order if it has none,
    and a margin note with `m` and its place. A reference to a note that the document does not
    hold has no label, so that nothing is invented.

    Args:
        document: The document that holds the notes, or None, in which case no reference is
            resolved. A note of legislation holds footnotes only.
    """

    def __init__(self, document: Legislation | ExplanatoryNote | None) -> None:
        self._document = document
        self._notes: dict[tuple[str, str], Note] = {}
        self._counts: dict[str, int] = {}

    def cite(self, kind: str, ref: str) -> str | None:
        """Returns the label of a note, adding it to the list if this is its first citation."""
        key = (kind, ref)
        if key in self._notes:
            return self._notes[key].label
        note = self._find(kind, ref)
        if note is not None:
            self._notes[key] = note
        return note.label if note else None

    def entries(self) -> list[Note]:
        """Returns the notes cited so far, in the order they were first cited."""
        return list(self._notes.values())

    def _find(self, kind: str, ref: str) -> Note | None:
        document = self._document
        if document is None:
            return None
        legislation = document if isinstance(document, Legislation) else None
        if (
            kind == "commentary"
            and legislation
            and (commentary := legislation.commentaries.get(ref))
        ):
            letter = commentary.type.value if commentary.type else (commentary.raw_type or "X")
            self._counts[letter] = n = self._counts.get(letter, 0) + 1
            return Note(f"{letter}{n}", kind, ref, letter, commentary.content)
        if kind == "footnote" and (footnote := document.footnotes.get(ref)):
            self._counts["footnote"] = n = self._counts.get("footnote", 0) + 1
            return Note(footnote.number or str(n), kind, ref, None, footnote.content)
        if kind == "margin" and legislation and (margin := legislation.margin_notes.get(ref)):
            self._counts["margin"] = n = self._counts.get("margin", 0) + 1
            return Note(f"m{n}", kind, ref, None, margin.content)
        return None
