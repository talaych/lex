"""Reading a parsed document: its structure, provisions by URI or number, and defined terms."""

from __future__ import annotations

import datetime as dt
import re
from collections.abc import Iterable, Iterator, Sequence
from dataclasses import dataclass
from typing import Literal

from pydantic import BaseModel

from api.schemas import (
    ChildRef,
    Citation,
    Currency,
    Definition,
    InterpretationRef,
    MadeUnder,
    Node,
    PowerProvision,
)
from api.schemas import Commentary as CommentaryOut
from api.schemas import Provision as ProvisionOut
from index.catalogue import Snapshot
from index.reader import out_of_force, today
from index.records import made_under as enabling
from model import content
from model.extent import Extent
from model.identity import LegislationId
from model.legislation import Legislation
from model.legislation.legislation import DocumentStatus, SourceKind
from model.provision import Provision, ProvisionKind, Status
from model.render import format as fmt
from model.render.format import number_label
from model.render.html import to_html
from model.render.markdown import to_markdown
from model.render.text import content_lines, heading, inline_text, to_text

_SITE = "http://www.legislation.gov.uk/"

# The formats in which text is returned: plain text, Markdown, or an HTML fragment.
Format = Literal["text", "markdown", "html"]

# Kinds that group provisions and appear in the structure whatever their level.
_CONTAINERS = frozenset(
    {
        ProvisionKind.PREAMBLE,
        ProvisionKind.BODY,
        ProvisionKind.PART,
        ProvisionKind.CHAPTER,
        ProvisionKind.DIVISION,
        ProvisionKind.CROSSHEADING,
        ProvisionKind.SUBHEADING,
        ProvisionKind.SCHEDULE,
        ProvisionKind.ABSTRACT,
        ProvisionKind.APPENDIX,
        ProvisionKind.ATTACHMENT,
        ProvisionKind.EXPLANATORY_NOTE,
        ProvisionKind.EARLIER_ORDERS,
        ProvisionKind.OTHER,
    }
)
_SKIPPED = frozenset({ProvisionKind.PRELIMS, ProvisionKind.SIGNATURE})
_HEADINGS = frozenset({ProvisionKind.CROSSHEADING, ProvisionKind.SUBHEADING})
# The notes that an instrument prints after its text. They are in its structure and its text, but
# they are not law, so a number lookup does not find the paragraphs inside them.
_PRINTED_NOTES = frozenset({ProvisionKind.EXPLANATORY_NOTE, ProvisionKind.EARLIER_ORDERS})


# The words that follow the address of an item or provision on the site to choose a version, a
# language or a format. A version is read as the latest one, which is the only one held.
_VIEWS = frozenset({"enacted", "made", "created", "adopted", "prospective", "welsh", "contents"})
_VIEW = re.compile(r"^(?:\d{4}-\d{2}-\d{2}|data\.\w+)$")
# The name of a region in an address, and the address suffix that selects the versions of a
# provision for the regions it names, as `scotland` or `england+wales`.
_REGION_NAMES = {"E": "england", "W": "wales", "S": "scotland", "N.I.": "ni"}
_REGION = "(?:england|wales|scotland|ni|northern-ireland)"
_SELECTOR = re.compile(rf"^{_REGION}(?:\+{_REGION})*$")
_SELECTED = {**{name: code for code, name in _REGION_NAMES.items()}, "northern-ireland": "N.I."}


@dataclass(frozen=True)
class Address:
    """What an address on legislation.gov.uk names.

    Attributes:
        item: The path of the item.
        uri: The `/id/` URI of a provision of it, or None if the address is of the item.
        regions: The region codes that a suffix such as `scotland` selects, empty if none.
    """

    item: str
    uri: str | None
    regions: tuple[str, ...] = ()


def parse_address(value: str) -> Address:
    """Reads an address, a URI or a path of an item or of one of its provisions.

    Any host, `/id/` prefix, query string and fragment are dropped. The words after the address
    that choose a version (a date, `enacted`, `made`), a language (`welsh`), a format
    (`data.xml`) or a view (`contents`) are dropped too, as an address names the latest version
    here, and a suffix of region names (`scotland`, `england+wales`) is read as the selection of
    the versions of a provision that extend to those regions.

    Raises:
        ValueError: If no item can be read from the value.
    """
    path = value.strip().split("?")[0].split("#")[0]
    for prefix in ("https://", "http://"):
        path = path.removeprefix(prefix)
    path = path.removeprefix("www.legislation.gov.uk").strip("/")
    path = path.removeprefix("id/")
    parts = [p for p in path.split("/") if p]
    regions: list[str] = []
    while parts and (parts[-1] in _VIEWS or _VIEW.match(parts[-1]) or _SELECTOR.match(parts[-1])):
        last = parts.pop()
        if _SELECTOR.match(last):
            regions = [_SELECTED[name] for name in last.split("+")]
    item = LegislationId.parse("/".join(parts))
    uri = f"{_SITE}id/{'/'.join(parts)}"
    return Address(item.path, uri if uri != item.id_uri else None, tuple(regions))


def site_url(uri: str | None, variant: str | None = None) -> str | None:
    """Returns the address of a provision on legislation.gov.uk, of one version if `variant`."""
    if not uri:
        return None
    url = uri.replace("/id/", "/", 1)
    return f"{url}/{variant}" if variant else url


def regions(extent: Extent | None) -> list[str] | None:
    """Returns the codes of an extent's regions, in the site's order."""
    if extent is None or not extent.regions:
        return None
    return [
        code for code in ("E", "W", "S", "N.I.") if any(r.value == code for r in extent.regions)
    ]


# The words that the site adds to the title of an item that has ended, in brackets and at the end,
# and the date that may follow them, as in `(repealed 1.3.2000)`.
_TITLE_ENDED = re.compile(r"\(\s*(?:revoked|repealed|expired)\b([^()]*)\)\s*$", re.IGNORECASE)
_TITLE_DATE = re.compile(r"\s*(\d{1,2})\s*[./]\s*(\d{1,2})\s*[./]\s*(\d{4})\s*")


def title_ended(title: str | None) -> tuple[bool, dt.date | None]:
    """Reads the mark that the site puts on the title of an item that has ended.

    Returns:
        Whether the title has the mark (`(repealed 5.11.1993)`, `(revoked)`, `(expired)`), and the
        date in it if it gives just one.
    """
    found = _TITLE_ENDED.search(title or "")
    if found is None:
        return False, None
    day = _TITLE_DATE.fullmatch(found[1])
    try:
        return True, dt.date(int(day[3]), int(day[2]), int(day[1])) if day else None
    except ValueError:
        return True, None


def tracked(legislation: Legislation) -> bool:
    """Returns whether the site applies later changes to the item's text.

    That is so of a revised item that has CLML: its provisions with no status and no end date are
    in force. An item as made or as enacted, or made from a PDF, has none of its later changes.
    """
    return (
        legislation.source.kind is SourceKind.CLML
        and legislation.classification.status is DocumentStatus.REVISED
    )


def in_force(
    status: Iterable[str],
    start: dt.date | str | None,
    end: dt.date | str | None,
    *,
    tracked: bool,
) -> bool | None:
    """Returns whether a provision is in force today, or None if that is not known.

    Args:
        status: The statuses that the source gives it.
        start: The date its current text took effect.
        end: The date its text ceased to have effect.
        tracked: Whether the site applies later changes to the item that holds it.
    """
    if out_of_force(list(status), start, end, today()):
        return False
    return True if tracked else None


def _gone(provision: Provision, on: dt.date) -> bool:
    """Returns whether a provision is known not to be in force: also if it is only repealed dots."""
    return out_of_force(provision.status, provision.start, provision.end, on) or (
        provision.is_repealed
    )


def _ended(provision: Provision, on: dt.date) -> dt.date | None:
    """Returns the date from which a provision's text no longer has effect, if it is known.

    That is its `end`, or for a repealed provision the start of the repealed text.
    """
    if provision.end and provision.end <= on:
        return provision.end
    if Status.REPEALED in provision.status or (not provision.status and provision.is_repealed):
        return provision.start
    return None


def item_currency(legislation: Legislation) -> Currency:
    """Says whether an item as a whole is in force, from the best evidence that it has.

    In order: a status or an end date of the item's whole text (its root or its body); the mark
    that the site puts on the title of an item that has ended; whether every numbered provision
    (a section, an article, a paragraph of a schedule) is known not to be in force. An item that
    none of these shows to have ended is in force if it is a revised CLML item, and otherwise not
    known to be.
    """
    on = today()
    units = [
        p
        for p in legislation.walk(variants=False)
        if p.kind is ProvisionKind.PROVISION and p.level == 1
    ]
    gone = [p for p in units if _gone(p, on)]
    counts = {"provisions": len(units), "provisions_not_in_force": len(gone)}
    all_gone = bool(units) and len(gone) == len(units)
    dates = [_ended(p, on) for p in units] if all_gone else [None]
    last = None if None in dates else max(dates)
    bodies = [p for p in legislation.body if p.kind is ProvisionKind.BODY]
    if legislation.status or any(out_of_force(b.status, b.start, b.end, on) for b in bodies):
        ended = max((d for b in bodies if (d := _ended(b, on))), default=last)
        return Currency(in_force=False, ended=ended, basis="item", **counts)
    marked, date = title_ended(legislation.title)
    if marked:
        return Currency(in_force=False, ended=date or last, basis="title", **counts)
    if all_gone:
        return Currency(in_force=False, ended=last, basis="provisions", **counts)
    if units and tracked(legislation):
        return Currency(in_force=True, basis="provisions", **counts)
    return Currency(**counts)


def made_under(document: Legislation, items: Snapshot) -> list[MadeUnder]:
    """Returns the Acts and instruments that a document says it is made under.

    Args:
        document: The item. Only secondary legislation has any.
        items: The items of the index, which tell the Acts that its enacting text names.
    """
    found = []
    for power in enabling(document, items):
        entry = items.items.get(power.parent)
        found.append(
            MadeUnder(
                item=power.parent,
                title=entry.title if entry else None,
                url=f"https://www.legislation.gov.uk/{power.parent}",
                provisions=[
                    PowerProvision(
                        text=ref.text,
                        uri=ref.uri(power.parent),
                        url=site_url(ref.uri(power.parent)),
                    )
                    for ref in power.provisions
                ],
                text=power.text,
                via=power.via,
            )
        )
    return found


def selector(extent: Extent | None) -> str | None:
    """Returns the address suffix that selects the provisions with an extent, as `scotland`."""
    codes = regions(extent)
    return "+".join(_REGION_NAMES[code] for code in codes) if codes else None


def contents(
    legislation: Legislation, level: int = 1, *, within: list[Located] | None = None
) -> list[Node]:
    """Returns the structure of a document: its containers and its numbered provisions.

    Concurrent variants of a provision, which differ by extent, are each a node.

    Args:
        legislation: The document.
        level: The deepest level of numbered provision to include. 1 gives the sections or
            articles, 0 only the containers.
        within: Provisions to give the structure of, instead of the whole document. Each is the
            root of a node, and the nodes below it go down to `level` or to its own level if that
            is deeper.
    """
    nodes: list[Node] = []
    revised = tracked(legislation)
    if within is None:
        for provision in legislation.body:
            nodes.extend(_nodes(provision, level, None, None, revised))
        return nodes
    for located in within:
        provision = located.provision
        deepest = max(level, provision.level or 0)
        nodes.extend(
            _nodes(
                provision,
                deepest,
                located.group_title,
                located.variant,
                revised,
                variants=False,
            )
        )
    return nodes


def _nodes(
    provision: Provision,
    level: int,
    group_title: str | None,
    variant: str | None,
    revised: bool,
    *,
    variants: bool = True,
) -> Iterator[Node]:
    """Yields the nodes of a provision, and of its concurrent variants if `variants`."""
    if not variants or not provision.concurrent:
        yield from _node(provision, level, group_title, variant, revised)
        return
    for version in (provision, *provision.concurrent):
        yield from _node(version, level, group_title, variant or selector(version.extent), revised)


def _node(
    provision: Provision, level: int, group_title: str | None, variant: str | None, revised: bool
) -> Iterator[Node]:
    kind = provision.kind
    if kind in _SKIPPED:
        return
    if kind is ProvisionKind.GROUP:
        # A heading shared by the provisions under it: they take it as their title.
        title = inline_text(provision.title) or None
        for child in provision.children:
            yield from _nodes(child, level, title, variant, revised)
        return
    numbered = kind is ProvisionKind.PROVISION
    if not numbered and kind not in _CONTAINERS:
        for child in provision.children:
            yield from _nodes(child, level, None, variant, revised)
        return
    if numbered and (provision.level or 1) > level:
        return
    children = [
        n for child in provision.children for n in _nodes(child, level, None, variant, revised)
    ]
    title = inline_text(provision.title) or group_title
    yield Node(
        uri=provision.uri,
        kind=kind.value,
        number=_number(provision),
        heading=title,
        extent=regions(provision.extent),
        variant=variant,
        status=sorted(s.value for s in provision.status),
        in_force=_provision_in_force(provision, revised),
        children=children,
    )


def _provision_in_force(provision: Provision, revised: bool) -> bool | None:
    """Returns whether a provision is in force today, or None if that is not known.

    A provision that holds only the dots of a repeal is not, whatever its status says.
    """
    if provision.is_repealed:
        return False
    return in_force(provision.status, provision.start, provision.end, tracked=revised)


def _number(provision: Provision) -> str | None:
    return provision.number or None


@dataclass(frozen=True)
class Located:
    """A provision with where it is in the document.

    Attributes:
        provision: The provision.
        breadcrumb: The headings of the containers above it.
        printed_note: Whether it is a note that the instrument prints, or is inside one.
        group_title: The heading of the heading group that holds it, which is its title if it
            has none of its own.
        variant: For a provision with concurrent variants, or inside one, the address suffix of
            its version (`scotland`); the version is told by its extent, as the URI is shared.
        extent: The extent it states, or else that of the nearest provision above it that does.
        part: Which part of the document it is in: `body`, `schedule`, `preamble`, `appendix`
            or `other`.
    """

    provision: Provision
    breadcrumb: tuple[str, ...]
    printed_note: bool = False
    group_title: str | None = None
    variant: str | None = None
    extent: Extent | None = None
    part: str = "other"


_PARTS = {
    ProvisionKind.BODY: "body",
    ProvisionKind.PREAMBLE: "preamble",
    ProvisionKind.SCHEDULE: "schedule",
    ProvisionKind.APPENDIX: "appendix",
}


def locate(legislation: Legislation) -> Iterator[Located]:
    """Yields every provision of a document with where it is, in document order.

    A provision comes before those below it, and its concurrent variants after them.
    """
    stack: list[tuple[Provision, Located | None, tuple[str, ...], str | None, str | None]]
    stack = [(p, None, (), None, None) for p in reversed(legislation.body)]
    while stack:
        provision, above, crumbs, group_title, variant = stack.pop()
        kind = provision.kind
        if provision.concurrent and variant is None:
            variant = selector(provision.extent)
        own = provision.extent if provision.extent and provision.extent.regions else None
        here = Located(
            provision,
            crumbs,
            kind in _PRINTED_NOTES or (above is not None and above.printed_note),
            group_title,
            variant,
            own or (above.extent if above else None),
            _PARTS.get(kind, above.part if above else "other"),
        )
        yield here
        below = crumbs
        if kind in _CONTAINERS and (title := heading(provision)):
            below = (*crumbs, title)
        held = (inline_text(provision.title) or None) if kind is ProvisionKind.GROUP else None
        outer = above.variant if above else None
        for other in reversed(provision.concurrent):
            stack.append((other, above, crumbs, group_title, selector(other.extent) or outer))
        stack.extend((child, here, below, held, variant) for child in reversed(provision.children))


def find(
    legislation: Legislation,
    *,
    uri: str | None = None,
    number: str | None = None,
    level: int | None = None,
    part: str | None = None,
    regions: tuple[str, ...] = (),
) -> list[Located]:
    """Finds provisions by URI, or by number, in document order.

    Args:
        legislation: The document.
        uri: A provision's `/id/` URI. Where concurrent variants share one, all are returned.
        number: A number, as `3A` or `(2)`, compared without punctuation or case. The
            paragraphs of a note that the instrument prints (its explanatory note, or its note as
            to earlier commencement orders) are not found: they are not provisions.
        level: With a number, only provisions of this level. By default, provisions that are not
            numbered levels (a schedule or a part) and those of level 1, so that `3` finds
            section 3 and not sub-section (3) of every section.
        part: With a number, only provisions in this part of the document: `body`, `schedule`,
            `preamble`, `appendix` or `other`.
        regions: Only provisions whose extent covers every one of these region codes, or states
            none. It chooses between the concurrent variants of a provision.
    """
    wanted = _bare(number) if number else None
    found = []
    for located in locate(legislation):
        provision = located.provision
        if regions and not _covers(located.extent, regions):
            continue
        if uri is not None and provision.uri == uri:
            found.append(located)
        elif (
            wanted
            and not located.printed_note
            and provision.number
            and _bare(provision.number) == wanted
            and part in (None, located.part)
        ):
            if provision.level in (level, None) or (level is None and provision.level == 1):
                found.append(located)
    return found


def _covers(extent: Extent | None, wanted: tuple[str, ...]) -> bool:
    """Returns whether an extent includes every region wanted; no extent includes all."""
    have = regions(extent)
    return have is None or all(code in have for code in wanted)


def _bare(number: str) -> str:
    return number.strip().strip("().").lower()


def render(
    node: Legislation | Provision,
    form: Format,
    *,
    legislation: Legislation,
    children: bool = True,
    variants: Sequence[Provision] = (),
) -> str:
    """Renders a document or a provision in a format.

    Args:
        node: What to render.
        form: `text`, `markdown` or `html`. HTML is a fragment, not a page.
        legislation: The document that `node` is in, which holds the notes that it cites.
        children: Whether a provision's text includes that of the provisions below it.
        variants: For a provision, the concurrent variants to render after it, each under its
            extent. A provision is otherwise rendered alone: its variants are provisions of their
            own.
    """
    if isinstance(node, Provision):
        update = {"concurrent": list(variants)}
        if not children and form != "text":
            update["content"] = node.blocks
        node = node.model_copy(update=update)
    if form == "text":
        return to_text(node, include_children=children)
    render_ = to_markdown if form == "markdown" else to_html
    return render_(node, document=legislation)


def provision_out(
    document,
    located: Located,
    *,
    legislation: Legislation,
    form: Format = "text",
    with_text: bool = True,
    children: bool = True,
    with_commentaries: bool = True,
) -> ProvisionOut:
    """Returns a provision as the API shows it.

    Args:
        document: The `Summary` of the document.
        located: The provision, with the headings above it.
        legislation: The document itself.
        form: The format of the text.
        with_text: Whether to include its text.
        children: Whether the text includes the text of the provisions below it.
        with_commentaries: Whether to list the notes that the text cites.
    """
    provision = located.provision
    below = [
        ChildRef(uri=c.uri, number=number_label(c) or None, heading=inline_text(c.title) or None)
        for c in provision.children
    ]
    return ProvisionOut(
        document=document,
        uri=provision.uri,
        url=site_url(provision.uri, located.variant),
        kind=provision.kind.value,
        level=provision.level,
        number=number_label(provision) or None,
        heading=inline_text(provision.title) or None,
        page=provision.page,
        breadcrumb=list(located.breadcrumb),
        extent=regions(provision.extent),
        variant=located.variant,
        status=sorted(s.value for s in provision.status),
        start=provision.start,
        end=provision.end,
        in_force=_provision_in_force(provision, tracked(legislation)),
        confers_power=provision.confers_power,
        format=form,
        text=render(provision, form, legislation=legislation, children=children)
        if with_text
        else None,
        commentaries=commentaries(provision, legislation, children=children)
        if with_commentaries
        else None,
        children=below,
    )


def commentaries(
    provision: Provision, legislation: Legislation, *, children: bool = True
) -> list[CommentaryOut]:
    """Returns the notes that the text of a provision cites, as the renderings cite them.

    They are in the order of their first citation: those of the provision's number and title,
    then those in its text and in its sub-provisions' (unless `children` is false), and each is
    labelled as the Markdown and HTML renderings of the same provision label it.

    Args:
        provision: The provision.
        legislation: The document, which holds the notes.
        children: Whether the notes of the provisions below it are included.
    """
    ids: list[str] = []
    for version in (provision, *provision.concurrent):
        _cited_by_provision(version, ids, children)
    notes = fmt.Annotations(legislation)
    for ident in ids:
        notes.cite("commentary", ident)
    return [
        CommentaryOut(
            id=note.id,
            label=note.label,
            type=note.type,
            text="\n".join(content_lines(list(note.content))),
            citations=_citations(note.content),
        )
        for note in notes.entries()
        if note.kind == "commentary"
    ]


def _cited_by_provision(provision: Provision, ids: list[str], children: bool) -> None:
    """Appends the ids of the commentaries that a provision cites, in the order of a rendering."""
    _cited(provision.title, ids)
    ids.extend(provision.commentary_refs)
    for item in provision.content:
        if not isinstance(item, Provision):
            _cited(item, ids)
        elif children:
            for version in (item, *item.concurrent):
                _cited_by_provision(version, ids, True)


def _cited(node: object, ids: list[str]) -> None:
    """Appends the ids of the commentaries that content cites, in order.

    An amendment cites its commentary at its first run only, as the renderings do.
    """
    if isinstance(node, list):
        for index, item in enumerate(node):
            if (
                isinstance(item, content.Amendment)
                and item.commentary_ref
                and fmt.amendment_marks(node, index)[0]
            ):
                ids.append(item.commentary_ref)
            _cited(item, ids)
    elif isinstance(node, content.NoteRef):
        if node.note == "commentary":
            ids.append(node.ref)
    elif isinstance(node, Provision):
        for version in (node, *node.concurrent):
            _cited_by_provision(version, ids, True)
    elif isinstance(node, BaseModel):
        for name in type(node).model_fields:
            value = getattr(node, name)
            if isinstance(value, list | BaseModel):
                _cited(value, ids)


def _citations(blocks: Iterable[object]) -> list[Citation]:
    """Returns the items and provisions that the content of a note cites, in order."""
    found: list[Citation] = []
    stack = [list(blocks)]
    while stack:
        node = stack.pop()
        if isinstance(node, list):
            stack.extend(reversed(node))
        elif isinstance(node, content.Citation):
            if node.uri or (node.year and node.number):
                found.append(_citation(node))
        elif isinstance(node, BaseModel):
            for name in reversed(type(node).model_fields):
                value = getattr(node, name)
                if isinstance(value, list | BaseModel):
                    stack.append(value)
    return found


def _citation(node: content.Citation) -> Citation:
    """Returns a citation of a note, with the item that its URI names."""
    try:
        item = LegislationId.parse(node.uri).path if node.uri else None
    except ValueError:
        item = None
    return Citation(
        text=inline_text(node.children),
        uri=node.uri,
        item=item,
        operative=node.attrs.get("Operative") == "true",
    )


def definitions(legislation: Legislation) -> list[Definition]:
    """Returns the terms that the document's markup defines.

    A defined term is a `Term` element with an id. Its text is the paragraph that holds it, which
    is the definition when the source puts the term and its meaning in one paragraph; where the
    meaning goes on in sub-paragraphs, those are in the provision's text. A document's markup
    may mark few of its definitions, or none.
    """
    found: list[Definition] = []
    seen: set[tuple[str, str | None]] = set()
    stack: list[tuple[object, Provision | None]] = [(legislation.body, None)]
    while stack:
        node, owner = stack.pop()
        if isinstance(node, list):
            stack.extend((n, owner) for n in reversed(node))
        elif isinstance(node, Provision):
            stack.extend((n, node) for n in reversed(node.content))
            stack.extend((v, node) for v in reversed(node.concurrent))
        elif isinstance(node, content.QuotedAmendment):
            continue  # text that the document inserts elsewhere, whose terms it does not define
        elif isinstance(node, content.Paragraph):
            terms = [t for t in _terms(node.runs) if t.id]
            if terms and owner is not None:
                text = inline_text(node.runs)
                for term in terms:
                    name = inline_text(term.children)
                    if (name, owner.uri) in seen:
                        continue
                    seen.add((name, owner.uri))
                    found.append(
                        Definition(
                            term=name,
                            text=text,
                            uri=owner.uri,
                            number=number_label(owner) or None,
                            heading=inline_text(owner.title) or None,
                        )
                    )
        elif isinstance(node, BaseModel):
            for name in reversed(type(node).model_fields):
                value = getattr(node, name)
                if isinstance(value, list | BaseModel):
                    stack.append((value, owner))
    return found


# Quotation marks round a term, which a match ignores.
_QUOTES = dict.fromkeys(map(ord, "\"'\u2018\u2019\u201c\u201d"))
# A heading that says that a provision interprets terms or lists where they are defined.
_INTERPRETATION = re.compile(r"\b(?:interpretation|definitions?|defined expressions)\b", re.I)


def _plain(term: str) -> str:
    """Returns a term without quotation marks, case or spacing, to compare it."""
    return " ".join(term.translate(_QUOTES).casefold().split())


def matching(
    found: list[Definition], term: str
) -> tuple[list[Definition], Literal["exact", "partial"] | None]:
    """Returns the definitions of a term: those of the term itself, then those that contain it.

    The comparison ignores case, quotation marks and spacing. Each group is in document order.

    Returns:
        The matches, and `exact` if some define the term itself, `partial` if only longer terms
        that contain it were found, or None if there are none.
    """
    wanted = _plain(term)
    exact = [d for d in found if _plain(d.term) == wanted]
    partial = [d for d in found if wanted in _plain(d.term) and _plain(d.term) != wanted]
    return exact + partial, "exact" if exact else "partial" if partial else None


def _interpretation_rank(ref: InterpretationRef) -> int:
    heading = (ref.heading or "").lower()
    return 0 if "defined expressions" in heading else 1 if "general" in heading else 2


def interpretation(legislation: Legislation, limit: int = 12) -> list[InterpretationRef]:
    """Returns the provisions headed as interpretation, definitions or defined expressions.

    Only containers and first-level provisions are looked at, as the sub-provisions of a
    section do not have headings of their own. The provisions that list where terms are defined
    (`Index of defined expressions`) come first, then the general ones, then the rest in document
    order.
    """
    refs = []
    seen: set[str] = set()
    for located in locate(legislation):
        provision = located.provision
        if (
            provision.kind in _SKIPPED | _HEADINGS
            or not provision.uri
            or provision.level not in (None, 1)
            or provision.uri in seen
        ):
            continue
        seen.add(provision.uri)
        title = inline_text(provision.title) or located.group_title or ""
        if _INTERPRETATION.search(title):
            refs.append(
                InterpretationRef(
                    uri=provision.uri, number=number_label(provision) or None, heading=title
                )
            )
    refs.sort(key=_interpretation_rank)
    return refs[:limit]


def _terms(runs: list) -> Iterator[content.Marked]:
    """Yields the `Term` runs in inline content, at any depth."""
    stack = list(reversed(runs))
    while stack:
        run = stack.pop()
        if isinstance(run, content.Marked):
            if run.mark == "term":
                yield run
            stack.extend(reversed(run.children))
