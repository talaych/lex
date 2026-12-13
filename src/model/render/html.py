"""HTML rendering of a document, note or provision.

The output uses semantic elements with CSS classes, and no styles. A provision is a `section`
(or a `div` when it is a numbered sub-provision) with the classes of its kind and CLML tag, its
`id`, and `data-uri`, `data-extent`, `data-status`, `data-start` and `data-end` when it has them.
A part, schedule or other container, and a numbered provision with a title, has a heading. A
sub-provision with no title starts its first paragraph with its number. Applied amendments are in
square brackets with the commentary's label, repealed text is dots (`.elision`), and the notes
that the text cites are listed at the end.

All text and attribute values are escaped. Only `http`, `https` and site-relative addresses are
written as links or image sources. A mathematical expression is written as its text, in a
`span.math`: the MathML stays in the model.
"""

from __future__ import annotations

from collections.abc import Sequence
import re
from html import escape

from model import content
from model.content import Block, Inline
from model.explanatory_notes.explanatory_note import ExplanatoryNote
from model.legislation import Legislation
from model.provision import Content, Provision, ProvisionKind
from model.render import format as fmt
from model.render.options import RenderOptions

# The kinds of provision that never have a heading of their own, even with a number or a title.
# A heading group's title is also the title of the provisions under it, which show it.
_NO_HEADING = {
    ProvisionKind.PRELIMS,
    ProvisionKind.BODY,
    ProvisionKind.PARAGRAPH,
    ProvisionKind.GROUP,
}
_CLASS = re.compile(r"[^a-z0-9-]")  # what is left out of a name that goes in a class
# The HTML element for each `Marked.mark` that has one. Other marks are a `span` with a class.
_MARKS = {
    "emphasis": "em",
    "strong": "strong",
    "superscript": "sup",
    "subscript": "sub",
    "term": "dfn",
    "abbreviation": "abbr",
    "acronym": "abbr",
}


def to_html(
    node: Legislation | ExplanatoryNote | Provision,
    options: RenderOptions | None = None,
    *,
    fragment: bool = True,
    document: Legislation | ExplanatoryNote | None = None,
) -> str:
    """Renders a document, a note or a provision as HTML.

    The output uses semantic elements, with CSS classes for provision kinds, amendments,
    repealed text and extent. Text is escaped.

    Args:
        node: The document, note or provision to render. A note is an `article` of class `note`.
        options: The render options. The defaults are used when this is None.
        fragment: Whether to leave out the surrounding `html` and `body` elements.
        document: For a provision, the document or note that holds the notes and the files that
            it refers to. A document or note is its own.

    Returns:
        The HTML.
    """
    options = options or RenderOptions()
    holder = node if isinstance(node, Legislation | ExplanatoryNote) else document
    writer = _Writer(options, holder)
    if isinstance(node, Legislation):
        body = writer.whole(node)
    elif isinstance(node, ExplanatoryNote):
        body = writer.explanatory_note(node)
    else:
        body = writer.provision(node, 0)
    body += writer.notes()
    if fragment:
        return body
    title = escape(node.title or "") if isinstance(node, Legislation | ExplanatoryNote) else ""
    return (
        '<!DOCTYPE html>\n<html lang="en"><head><meta charset="utf-8">'
        f"<title>{title}</title></head><body>{body}</body></html>"
    )


class _Writer:
    """Writes the HTML of one rendering, and collects the notes that it cites."""

    def __init__(
        self, options: RenderOptions, document: Legislation | ExplanatoryNote | None
    ) -> None:
        self.options = options
        self.document = document
        self.annotations = fmt.Annotations(document)
        # How many concurrent variants of a provision are being written; what is inside one has
        # no `id`, as the first version of the provision has it.
        self.variants = 0

    # ---- structure --------------------------------------------------------------------------

    def whole(self, legislation: Legislation) -> str:
        """Writes a document: its title, then its provisions."""
        level = max(1, min(6, self.options.heading_base))
        parts = [f'<h{level} class="title">{escape(legislation.title)}</h{level}>']
        parts += [self.provision(p, 1) for p in legislation.body]
        return (
            f'<article class="legislation" data-item="{escape(legislation.id.path)}" lang="en">'
            + "".join(parts)
            + "</article>"
        )

    def explanatory_note(self, explanatory_note: ExplanatoryNote) -> str:
        """Writes a note: its title, if it has one, then its body."""
        level = max(1, min(6, self.options.heading_base))
        parts = (
            [f'<h{level} class="title">{escape(explanatory_note.title)}</h{level}>']
            if explanatory_note.title
            else []
        )
        parts += [self.provision(p, 1) for p in explanatory_note.body]
        return (
            f'<article class="note" data-item="{escape(explanatory_note.item.path)}"'
            f' data-kind="{escape(explanatory_note.kind.value)}" lang="en">'
            + "".join(parts)
            + "</article>"
        )

    def provision(self, provision: Provision, depth: int) -> str:
        """Writes a provision, and its variants if they are shown."""
        out = []
        for version in fmt.shown(provision, self.options):
            variant = version is not provision
            self.variants += int(variant)
            out.append(self._one(version, depth, variant=variant))
            self.variants -= int(variant)
        return "".join(out)

    def _one(self, provision: Provision, depth: int, *, variant: bool) -> str:
        label = fmt.number_label(provision)
        title = self.inlines(provision.title)
        has_heading = provision.kind not in _NO_HEADING and (
            title or (label and provision.level is None)
        )
        classes = ["provision", provision.kind.value, provision.tag.lower()]
        classes = list(dict.fromkeys(classes))
        if variant:
            classes.append("variant")
        attrs = [f'class="{" ".join(classes)}"']
        if provision.id and not self.variants:
            attrs.append(f'id="{escape(provision.id)}"')
        for name, value in (
            ("data-uri", provision.uri),
            ("data-extent", provision.extent.raw if provision.extent else None),
            ("data-status", " ".join(sorted(s.value for s in provision.status))),
            ("data-start", provision.start.isoformat() if provision.start else None),
            ("data-end", provision.end.isoformat() if provision.end else None),
        ):
            if value:
                attrs.append(f'{name}="{escape(value)}"')
        number = f'<span class="number">{escape(label or provision.number or "")}</span>'
        refs = self._refs(provision)
        inner = ""
        lead = ""
        if has_heading:
            level = fmt.heading_level(provision, depth, self.options)
            text = " ".join(
                part
                for part in (
                    number if label or provision.number else "",
                    title and f'<span class="title">{title}</span>',
                )
                if part
            )
            inner += f'<h{level} class="heading">{text}{refs}</h{level}>'
        elif label:
            lead = number + refs
        child_depth = depth + 1 if has_heading else depth
        inner += self.items(provision.content, child_depth, lead)
        tag = "section" if has_heading or provision.level is None else "div"
        return f"<{tag} {' '.join(attrs)}>{inner}</{tag}>"

    def items(self, items: Sequence[Content], depth: int, lead: str = "") -> str:
        """Writes the content of a provision; `lead` goes in front of its first paragraph."""
        out = []
        for item in items:
            if isinstance(item, Provision):
                if lead:
                    out.append(f'<p class="lead">{lead}</p>')
                    lead = ""
                out.append(self.provision(item, depth))
            elif _is_contents(item):
                continue
            elif isinstance(item, content.Paragraph):
                out.append(self.paragraph(item, lead))
                lead = ""
            else:
                if lead:
                    out.append(f'<p class="lead">{lead}</p>')
                    lead = ""
                out.append(self.block(item, depth))
        if lead:
            out.append(f'<p class="lead">{lead}</p>')
        return "".join(out)

    # ---- blocks -----------------------------------------------------------------------------

    def paragraph(self, paragraph: content.Paragraph, lead: str = "") -> str:
        """Writes a paragraph. A paragraph that holds nothing is left out."""
        text = self.inlines(paragraph.runs)
        if not text.strip() and not lead:
            return ""
        classes = []
        if paragraph.align and paragraph.align not in ("inherit", "left"):
            classes.append(f"align-{paragraph.align}")
        if paragraph.hanging:
            classes.append(paragraph.hanging)
        attr = f' class="{" ".join(classes)}"' if classes else ""
        return f"<p{attr}>{lead + ' ' if lead else ''}{text}</p>"

    def block(self, block: object, depth: int) -> str:
        """Writes one block."""
        if isinstance(block, content.Paragraph):
            return self.paragraph(block)
        if isinstance(block, content.ListBlock):
            return self.list_(block, depth)
        if isinstance(block, content.Table):
            return self.table(block, depth)
        if isinstance(block, content.Image):
            return self.image(block)
        if isinstance(block, content.Figure):
            return f"<figure>{self.blocks(block.blocks, depth)}</figure>"
        if isinstance(block, content.IncludedDocument):
            return self.included(block)
        if isinstance(block, content.Form):
            return f'<div class="form">{self.items(block.content, depth)}</div>'
        if isinstance(block, content.KeyList):
            return self.key_list(block, depth)
        if isinstance(block, content.Formula):
            return self.formula(block, depth)
        if isinstance(block, content.Tagged):
            return self.tagged(block, depth)
        if isinstance(block, content.FallbackBlock):
            body = (f"<p>{self.inlines(block.runs)}</p>" if block.runs else "") + self.blocks(
                block.blocks, depth
            )
            return f'<div class="fallback tag-{_CLASS.sub("", block.tag.lower())}">{body}</div>'
        if isinstance(block, content.QuotedAmendment):
            tail = f"<p>{self.inlines(block.append_text)}</p>" if block.append_text else ""
            inner = self.items(block.content, depth)
            return f'<blockquote class="quoted {block.tag.lower()}">{inner}{tail}</blockquote>'
        return ""

    def blocks(self, blocks: Sequence[Block | Content], depth: int) -> str:
        """Writes blocks in order."""
        return self.items(list(blocks), depth)

    def list_(self, block: content.ListBlock, depth: int) -> str:
        """Writes a list, with each item's printed label."""
        items = []
        for index, item in enumerate(block.items):
            label = fmt.list_label(block, index, item)
            mark = f'<span class="label">{escape(label)}</span> ' if label else ""
            items.append(f"<li>{mark}{self.items(item.blocks, depth)}</li>")
        name = "ol" if block.ordered else "ul"
        css = f"list {'ordered' if block.ordered else 'unordered'}"
        if block.css_class:
            css += f" {_CLASS.sub('', block.css_class.lower())}"
        return f'<{name} class="{css}">{"".join(items)}</{name}>'

    def table(self, table: content.Table, depth: int) -> str:
        """Writes a table. Borders and colours are not written."""
        parts = []
        if table.caption:
            parts.append(f"<caption>{self.inlines(table.caption.runs)}</caption>")
        if table.header:
            parts.append(f"<thead>{self._rows(table.header.rows, depth)}</thead>")
        parts += [f"<tbody>{self._rows(group.rows, depth)}</tbody>" for group in table.body]
        if table.footer:
            parts.append(f"<tfoot>{self._rows(table.footer.rows, depth)}</tfoot>")
        landscape = " landscape" if table.landscape else ""
        return f'<table class="legislation-table{landscape}">{"".join(parts)}</table>'

    def _rows(self, rows: Sequence[content.Row], depth: int) -> str:
        out = []
        for row in rows:
            cells = []
            for cell in row.cells:
                tag = "th" if cell.heading else "td"
                span = (f' colspan="{cell.colspan}"' if cell.colspan > 1 else "") + (
                    f' rowspan="{cell.rowspan}"' if cell.rowspan > 1 else ""
                )
                cells.append(f"<{tag}{span}>{self.items(cell.blocks, depth)}</{tag}>")
            out.append(f"<tr>{''.join(cells)}</tr>")
        return "".join(out)

    def key_list(self, key_list: content.KeyList, depth: int) -> str:
        """Writes a key list as a definition list."""
        out = [
            f"<dt>{self.inlines(item.key)}</dt><dd>{self.items(item.definition.blocks, depth)}</dd>"
            for item in key_list.items
        ]
        return f'<dl class="key-list">{"".join(out)}</dl>'

    def formula(self, formula: content.Formula, depth: int) -> str:
        """Writes a formula, its equation number and its legend."""
        number = (
            f'<span class="equation-number">{self.inlines(formula.equation_number)}</span>'
            if formula.equation_number
            else ""
        )
        where = self.blocks(formula.where, depth)
        return f'<div class="formula"><p>{self.inlines(formula.runs)}{number}</p>{where}</div>'

    def tagged(self, tagged: content.Tagged, depth: int) -> str:
        """Writes a block kept under its CLML name."""
        body = (f"<p>{self.inlines(tagged.runs)}</p>" if tagged.runs else "") + self.items(
            tagged.blocks, depth
        )
        if not body:
            return ""
        if tagged.tag == "BlockText":
            return f"<blockquote>{body}</blockquote>"
        return f'<div class="tagged tag-{_CLASS.sub("", tagged.tag.lower())}">{body}</div>'

    def image(self, image: content.Image) -> str:
        """Writes an image, or its description if the file's address is not one to link."""
        description = escape(image.description or "")
        source = self._resource(image.resource)
        if source is None:
            return f'<span class="image">{description}</span>' if description else ""
        return f'<img src="{escape(source)}" alt="{description}">'

    def included(self, included: content.IncludedDocument) -> str:
        """Writes an included document as a link to its file."""
        source = self._resource(included.resource)
        text = self.inlines(included.runs) or "Included document"
        if source is None:
            return f'<p class="included">{text}</p>'
        return f'<p class="included"><a href="{escape(source)}">{text}</a></p>'

    def _resource(self, ref: str) -> str | None:
        """Returns the address of a resource's file if it is one that can be linked."""
        resource = self.document.resources.get(ref) if self.document else None
        address = resource.uri if resource else None
        if address and address.startswith("/") and self.options.link_base:
            address = self.options.link_base.rstrip("/") + address
        return address if address and address.startswith(("http://", "https://")) else None

    # ---- inline runs ------------------------------------------------------------------------

    def inlines(self, runs: Sequence[Inline]) -> str:
        """Writes inline runs."""
        return "".join(self.inline(runs, i) for i in range(len(runs)))

    def inline(self, runs: Sequence[Inline], index: int) -> str:
        """Writes the run at `index` of `runs`."""
        run = runs[index]
        if isinstance(run, content.Text):
            return escape(run.text)
        if isinstance(run, content.Marked):
            return self.marked(run)
        if isinstance(run, content.Citation):
            url = fmt.citation_url(run, self.options)
            inner = self.inlines(run.children)
            return f'<a class="citation" href="{escape(url)}">{inner}</a>' if url else inner
        if isinstance(run, content.Link):
            target = fmt.link_target(run, self.options)
            inner = self.inlines(run.children)
            return f'<a href="{escape(target)}">{inner}</a>' if target else inner
        if isinstance(run, content.Amendment):
            return self.amendment(runs, index)
        if isinstance(run, content.NoteRef):
            return self._cite(run.note, run.ref)
        if isinstance(run, content.Elision):
            if self.options.repealed == "omit":
                return ""
            return f'<span class="elision">{escape(fmt.elision_text(run))}</span>'
        if isinstance(run, content.Math):
            return f'<span class="math">{self.inlines(run.children)}</span>'
        if isinstance(run, content.Image):
            return self.image(run)
        return self.inlines(run.children)  # a fallback run: its text, without its markup

    def marked(self, run: content.Marked) -> str:
        """Writes marked text. A definition or proviso that only marks a boundary is empty."""
        if run.attrs.get("Mark") in ("Start", "End") and not run.children:
            return ""
        inner = self.inlines(run.children)
        if run.mark == "smallcaps":
            return f'<span class="smallcaps">{inner}</span>'
        tag = _MARKS.get(run.mark)
        if tag == "dfn":
            ident = f' id="{escape(run.id)}"' if run.id else ""
            return f"<dfn{ident}>{inner}</dfn>"
        if tag == "abbr" and run.attrs.get("Expansion"):
            return f'<abbr title="{escape(run.attrs["Expansion"])}">{inner}</abbr>'
        if tag:
            return f"<{tag}>{inner}</{tag}>"
        return f'<span class="mark-{_CLASS.sub("", run.mark.lower())}">{inner}</span>'

    def amendment(self, runs: Sequence[Inline], index: int) -> str:
        """Writes an amended run in brackets, the opening one followed by its commentary label."""
        run = runs[index]
        assert isinstance(run, content.Amendment)
        opening, closing = fmt.amendment_marks(runs, index)
        label = (
            self._cite("commentary", run.commentary_ref) if opening and run.commentary_ref else ""
        )
        return (
            f'<span class="amendment {run.change}">{opening}{label}'
            f"{self.inlines(run.children)}{closing}</span>"
        )

    def _cite(self, kind: str, ref: str) -> str:
        label = self.annotations.cite(kind, ref)
        if label is None:
            return ""
        return f'<sup class="note-ref"><a href="#note-{escape(label)}">{escape(label)}</a></sup>'

    def _refs(self, provision: Provision) -> str:
        """Writes the notes on a provision's number: its commentaries and footnotes."""
        return "".join(
            self._cite(kind, ref)
            for kind, refs in (
                ("commentary", provision.commentary_refs),
                ("footnote", provision.footnote_refs),
            )
            for ref in refs
        )

    # ---- notes ------------------------------------------------------------------------------

    def notes(self) -> str:
        """Writes the notes that the rendering cited, which can cite others in their turn."""
        if not self.options.annotations:
            return ""
        out = []
        index = 0
        while index < len(self.annotations.entries()):
            note = self.annotations.entries()[index]
            index += 1
            body = self.items(list(note.content), 1)
            out.append(
                f'<li class="note {note.kind}" id="note-{escape(note.label)}">'
                f'<span class="label">{escape(note.label)}</span> {body}</li>'
            )
        return f'<aside class="notes"><ol>{"".join(out)}</ol></aside>' if out else ""


def _is_contents(node: object) -> bool:
    """True for a block of a table of contents, which repeats the headings of the provisions."""
    return isinstance(node, content.Tagged) and node.tag.startswith("Contents")
