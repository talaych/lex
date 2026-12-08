"""Reading a parsed document: its structure, provisions by URI or number, and defined terms."""

from __future__ import annotations

from collections.abc import Iterator
from dataclasses import dataclass
from typing import Literal

from pydantic import BaseModel

from api.schemas import ChildRef, Definition, Node
from api.schemas import Provision as ProvisionOut
from model import content
from model.extent import Extent
from model.legislation import Legislation
from model.provision import Provision, ProvisionKind
from model.render.format import number_label
from model.render.html import to_html
from model.render.markdown import to_markdown
from model.render.text import heading, inline_text, to_text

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
# The notes that an instrument prints after its text. They are in its structure and its text, but
# they are not law, so a number lookup does not find the paragraphs inside them.
_PRINTED_NOTES = frozenset({ProvisionKind.EXPLANATORY_NOTE, ProvisionKind.EARLIER_ORDERS})


def canonical_uri(value: str) -> str:
    """Returns a provision URI in the `/id/` form, from that or from the site's address."""
    path = value.strip().split("?")[0].split("#")[0]
    for prefix in ("https://", "http://"):
        path = path.removeprefix(prefix)
    path = path.removeprefix("www.legislation.gov.uk").strip("/")
    if not path.startswith("id/"):
        path = f"id/{path}"
    return _SITE + path


def site_url(uri: str | None) -> str | None:
    """Returns the address of a provision on legislation.gov.uk."""
    return uri.replace("/id/", "/", 1) if uri else None


def regions(extent: Extent | None) -> list[str] | None:
    """Returns the codes of an extent's regions, in the site's order."""
    if extent is None or not extent.regions:
        return None
    return [
        code for code in ("E", "W", "S", "N.I.") if any(r.value == code for r in extent.regions)
    ]


def contents(legislation: Legislation, level: int = 1) -> list[Node]:
    """Returns the structure of a document: its containers and its numbered provisions.

    Args:
        legislation: The document.
        level: The deepest level of numbered provision to include. 1 gives the sections or
            articles, 0 only the containers.
    """
    nodes: list[Node] = []
    for provision in legislation.body:
        nodes.extend(_nodes(provision, level, None))
    return nodes


def _nodes(provision: Provision, level: int, group_title: str | None) -> Iterator[Node]:
    kind = provision.kind
    if kind in _SKIPPED:
        return
    if kind is ProvisionKind.GROUP:
        # A heading shared by the provisions under it: they take it as their title.
        title = inline_text(provision.title) or None
        for child in provision.children:
            yield from _nodes(child, level, title)
        return
    numbered = kind is ProvisionKind.PROVISION
    if not numbered and kind not in _CONTAINERS:
        for child in provision.children:
            yield from _nodes(child, level, None)
        return
    if numbered and (provision.level or 1) > level:
        return
    children = [n for child in provision.children for n in _nodes(child, level, None)]
    title = inline_text(provision.title) or group_title
    yield Node(
        uri=provision.uri,
        kind=kind.value,
        number=_number(provision),
        heading=title,
        extent=regions(provision.extent),
        status=sorted(s.value for s in provision.status),
        children=children,
    )


def _number(provision: Provision) -> str | None:
    return provision.number or None


@dataclass(frozen=True)
class Located:
    """A provision with the headings above it."""

    provision: Provision
    breadcrumb: tuple[str, ...]
    # Whether it is a note that the instrument prints, or is inside one.
    printed_note: bool = False


def locate(legislation: Legislation) -> Iterator[Located]:
    """Yields every provision of a document with the headings of the containers above it."""
    stack = [(p, (), False) for p in reversed(legislation.body)]
    while stack:
        provision, crumbs, printed = stack.pop()
        printed = printed or provision.kind in _PRINTED_NOTES
        yield Located(provision, crumbs, printed)
        below = crumbs
        if provision.kind in _CONTAINERS and (title := heading(provision)):
            below = (*crumbs, title)
        for variant in reversed(provision.concurrent):
            stack.append((variant, below, printed))
        stack.extend((child, below, printed) for child in reversed(provision.children))


def find(
    legislation: Legislation,
    *,
    uri: str | None = None,
    number: str | None = None,
    level: int | None = None,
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
    """
    wanted = _bare(number) if number else None
    found = []
    for located in locate(legislation):
        provision = located.provision
        if uri is not None and provision.uri == uri:
            found.append(located)
        elif (
            wanted
            and not located.printed_note
            and provision.number
            and _bare(provision.number) == wanted
        ):
            if provision.level in (level, None) or (level is None and provision.level == 1):
                found.append(located)
    return found


def _bare(number: str) -> str:
    return number.strip().strip("().").lower()


def render(
    node: Legislation | Provision,
    form: Format,
    *,
    legislation: Legislation,
    children: bool = True,
) -> str:
    """Renders a document or a provision in a format.

    Args:
        node: What to render.
        form: `text`, `markdown` or `html`. HTML is a fragment, not a page.
        legislation: The document that `node` is in, which holds the notes that it cites.
        children: Whether a provision's text includes that of the provisions below it.
    """
    if form == "text":
        return to_text(node, include_children=children)
    if isinstance(node, Provision) and not children:
        node = node.model_copy(update={"content": node.blocks})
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
) -> ProvisionOut:
    """Returns a provision as the API shows it.

    Args:
        document: The `Summary` of the document.
        located: The provision, with the headings above it.
        legislation: The document itself.
        form: The format of the text.
        with_text: Whether to include its text.
        children: Whether the text includes the text of the provisions below it.
    """
    provision = located.provision
    below = [
        ChildRef(uri=c.uri, number=number_label(c) or None, heading=inline_text(c.title) or None)
        for c in provision.children
    ]
    return ProvisionOut(
        document=document,
        uri=provision.uri,
        url=site_url(provision.uri),
        kind=provision.kind.value,
        level=provision.level,
        number=number_label(provision) or None,
        heading=inline_text(provision.title) or None,
        page=provision.page,
        breadcrumb=list(located.breadcrumb),
        extent=regions(provision.extent),
        status=sorted(s.value for s in provision.status),
        start=provision.start,
        end=provision.end,
        confers_power=provision.confers_power,
        format=form,
        text=render(provision, form, legislation=legislation, children=children)
        if with_text
        else None,
        children=below,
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


def _terms(runs: list) -> Iterator[content.Marked]:
    """Yields the `Term` runs in inline content, at any depth."""
    stack = list(reversed(runs))
    while stack:
        run = stack.pop()
        if isinstance(run, content.Marked):
            if run.mark == "term":
                yield run
            stack.extend(reversed(run.children))
