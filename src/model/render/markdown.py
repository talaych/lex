"""Markdown rendering of a document, note or provision.

The output is CommonMark with GitHub tables and footnotes:

* A container (part, chapter, schedule, cross-heading) is a heading, and a document's title is
  the first. Numbered provisions are paragraphs that start with their printed number, in bold for
  a section or article (`**12.** Text`), and a titled one has its title on a line of its own.
* A list item keeps its printed label, as `- (a) text`.
* A table is a pipe table. Cells that span columns are followed by empty cells, a cell that spans
  rows is empty in the rows below, and a table with no header group takes its first row as the
  header, because Markdown has no table without one.
* An applied amendment is in square brackets, with a footnote reference to its commentary, and
  repealed text is dots. The notes that the text cites are footnotes at the end.
* A provision that has variants for other extents, and each of them, is under an italic line
  naming its extent.

Characters that Markdown reads as markup are escaped. A mathematical expression is its text.
"""

from __future__ import annotations

import re
from collections.abc import Sequence

from model import content
from model.content import Inline
from model.explanatory_notes.explanatory_note import ExplanatoryNote
from model.legislation import Legislation
from model.provision import Content, Provision, ProvisionKind
from model.render import format as fmt
from model.render.options import RenderOptions

# The kinds of provision that never have a heading of their own, even with a number or a title.
_NO_HEADING = {
    ProvisionKind.PRELIMS,
    ProvisionKind.BODY,
    ProvisionKind.PARAGRAPH,
    ProvisionKind.GROUP,
}
# A character that Markdown reads as markup, such as the `*` of `a*b`.
_SPECIAL = re.compile(r"([\\`*_\[\]<>|])")
# The start of a line that Markdown reads as a block: `# `, `- `, `+ `, `> ` or a list number such
# as `1.` or `2)`. The indentation before it is kept.
_LINE_START = re.compile(r"^(\s*)(#|[-+>]|\d+[.)])")
# What is left out of a note's label to make its footnote id, such as the brackets of `[F1]`.
_FOOTNOTE_ID = re.compile(r"[^A-Za-z0-9]")


def to_markdown(
    node: Legislation | ExplanatoryNote | Provision,
    options: RenderOptions | None = None,
    *,
    document: Legislation | ExplanatoryNote | None = None,
) -> str:
    """Renders a document, a note or a provision as Markdown.

    The output has:

    * Headings for the structural levels.
    * Numbered provisions, with their printed numbers.
    * Lists, with their labels.
    * Tables.
    * Amendments in square brackets.
    * Repealed text as dots.
    * Annotations after the text that cites them.

    Args:
        node: The document, note or provision to render. A note is rendered as its title, if it
            has one, then its body.
        options: The render options. The defaults are used when this is None.
        document: For a provision, the document or note that holds the notes and the files that
            it refers to. A document or note is its own.

    Returns:
        The Markdown.
    """
    options = options or RenderOptions()
    writer = _Writer(options, node if isinstance(node, Legislation | ExplanatoryNote) else document)
    if isinstance(node, ExplanatoryNote):
        level = max(1, min(6, options.heading_base))
        blocks = [f"{'#' * level} {_escape(node.title)}"] if node.title else []
        blocks += [b for p in node.body for b in writer.provision(p, 1)]
    elif isinstance(node, Legislation):
        level = max(1, min(6, options.heading_base))
        blocks = [f"{'#' * level} {_escape(node.title)}"]
        blocks += [b for p in node.body for b in writer.provision(p, 1)]
        # The prelims repeat the title as a paragraph.
        if _escape(node.title) in blocks[1:]:
            blocks.remove(_escape(node.title))
    else:
        blocks = writer.provision(node, 0)
    blocks += writer.notes()
    return "\n\n".join(b for b in blocks if b.strip()) + "\n"


def _escape(text: str) -> str:
    """Escapes the characters that Markdown reads as markup, and a line that starts a block."""
    text = _SPECIAL.sub(r"\\\1", text)
    return _LINE_START.sub(lambda m: m.group(1) + _escape_start(m.group(2)), text)


def _escape_start(start: str) -> str:
    """Escapes the first character of a block marker, so that the line stays a paragraph."""
    if start[0].isdigit():
        return start[:-1] + "\\" + start[-1]
    return "\\" + start


def _indent(lines: str, prefix: str) -> str:
    """Puts a prefix in front of every line of a text."""
    return "\n".join(prefix + line if line else prefix.rstrip() for line in lines.split("\n"))


class _Writer:
    """Writes the Markdown of one rendering, and collects the notes that it cites."""

    def __init__(
        self, options: RenderOptions, document: Legislation | ExplanatoryNote | None
    ) -> None:
        self.options = options
        self.document = document
        self.annotations = fmt.Annotations(document)

    # ---- structure --------------------------------------------------------------------------

    def provision(self, provision: Provision, depth: int) -> list[str]:
        """Writes a provision, and its variants if they are shown, as blocks."""
        out: list[str] = []
        for version in fmt.shown(provision, self.options):
            if provision.concurrent and version.extent and version.extent.raw:
                out.append(f"*Extent: {_escape(version.extent.raw)}*")
            out += self._one(version, depth)
        return out

    def _one(self, provision: Provision, depth: int) -> list[str]:
        label = fmt.number_label(provision)
        title = self.inlines(provision.title)
        refs = self._refs(provision, title)
        out: list[str] = []
        lead = ""
        child_depth = depth
        if provision.kind not in _NO_HEADING and provision.level is None and (title or label):
            level = fmt.heading_level(provision, depth, self.options)
            number = _escape(provision.number or "")
            text = f"{number}: {title}" if number and title else number or title
            out.append(f"{'#' * level} {text}{refs}")
            child_depth = depth + 1
        elif provision.kind not in _NO_HEADING and title:
            number = f"**{label}** " if label else ""
            out.append(f"{number}**{title}**{refs}")
        elif label:
            lead = (f"**{label}**" if provision.level == 1 else _escape(label)) + refs
        out += self.items(provision.content, child_depth, lead)
        return out

    def items(self, items: Sequence[Content], depth: int, lead: str = "") -> list[str]:
        """Writes the content of a provision; `lead` goes in front of its first paragraph."""
        out: list[str] = []
        for item in items:
            if isinstance(item, Provision):
                if lead:
                    out.append(lead)
                    lead = ""
                out += self.provision(item, depth)
            elif _is_contents(item):
                continue
            elif isinstance(item, content.Paragraph):
                text = self.inlines(item.runs)
                if text.strip() or lead:
                    out.append(f"{lead} {text}".strip() if lead else text)
                    lead = ""
            else:
                if lead:
                    out.append(lead)
                    lead = ""
                out += self.block(item, depth)
        if lead:
            out.append(lead)
        return out

    # ---- blocks -----------------------------------------------------------------------------

    def block(self, block: object, depth: int) -> list[str]:
        """Writes one block as blocks of Markdown."""
        if isinstance(block, content.Paragraph):
            return [self.inlines(block.runs)]
        if isinstance(block, content.ListBlock):
            return [self.list_(block, depth)]
        if isinstance(block, content.Table):
            return self.table(block, depth)
        if isinstance(block, content.Image):
            return [self.image(block)]
        if isinstance(block, content.Figure):
            return self.items(list(block.blocks), depth)
        if isinstance(block, content.IncludedDocument):
            return [self.included(block)]
        if isinstance(block, content.Form):
            return self.items(block.content, depth)
        if isinstance(block, content.KeyList):
            return [
                f"- {self.inlines(i.key)}: " + " ".join(self.items(i.definition.blocks, depth))
                for i in block.items
            ]
        if isinstance(block, content.Formula):
            number = f" {self.inlines(block.equation_number)}" if block.equation_number else ""
            return [self.inlines(block.runs) + number, *self.items(list(block.where), depth)]
        if isinstance(block, content.Tagged):
            return self.tagged(block, depth)
        if isinstance(block, content.FallbackBlock):
            text = [self.inlines(block.runs)] if block.runs else []
            return text + self.items(list(block.blocks), depth)
        if isinstance(block, content.QuotedAmendment):
            inner = self.items(block.content, depth)
            if block.append_text:
                inner.append(self.inlines(block.append_text))
            return [_indent("\n\n".join(inner), "> ")] if inner else []
        return []

    def tagged(self, tagged: content.Tagged, depth: int) -> list[str]:
        """Writes a block kept under its CLML name: a quote for `BlockText`, else its content."""
        inner = ([self.inlines(tagged.runs)] if tagged.runs else []) + self.items(
            tagged.blocks, depth
        )
        if tagged.tag == "BlockText" and inner:
            return [_indent("\n\n".join(inner), "> ")]
        return inner

    def list_(self, block: content.ListBlock, depth: int) -> str:
        """Writes a list: a bullet list whose items start with their printed labels."""
        out = []
        for index, item in enumerate(block.items):
            label = fmt.list_label(block, index, item) if block.ordered else ""
            inner = "\n\n".join(self.items(item.blocks, depth))
            first = f"- {_escape(label)} " if label else "- "
            out.append(first + _indent(inner, "  ").lstrip())
        return "\n".join(out)

    def table(self, table: content.Table, depth: int) -> list[str]:
        """Writes a pipe table, with its caption above it."""
        rows: list[list[str]] = []
        header_count = 0
        groups = [(table.header, True)] + [(g, False) for g in table.body] + [(table.footer, False)]
        for group, is_header in groups:
            if group is None:
                continue
            for row in group.rows:
                rows.append(self._cells(row, depth))
                header_count += is_header
        if not rows:
            return []
        width = max(len(r) for r in rows)
        rows = [r + [""] * (width - len(r)) for r in rows]
        head = rows[0]
        lines = [_row(head), _row(["---"] * width)] + [_row(r) for r in rows[1:]]
        caption = [f"**{self.inlines(table.caption.runs)}**"] if table.caption else []
        return caption + ["\n".join(lines)]

    def _cells(self, row: content.Row, depth: int) -> list[str]:
        out = []
        for cell in row.cells:
            text = "<br>".join(self.items(cell.blocks, depth)).replace("\n", " ")
            out.append(text.replace("|", "\\|"))
            out += [""] * (cell.colspan - 1)
        return out

    def image(self, image: content.Image) -> str:
        """Writes an image, or its description if the file's address is not one to link."""
        description = _escape(image.description or "")
        source = self._resource(image.resource)
        return f"![{description}]({source})" if source else description

    def included(self, included: content.IncludedDocument) -> str:
        """Writes an included document as a link to its file."""
        source = self._resource(included.resource)
        text = self.inlines(included.runs) or "Included document"
        return f"[{text}]({source})" if source else text

    def _resource(self, ref: str) -> str | None:
        resource = self.document.resources.get(ref) if self.document else None
        address = resource.uri if resource else None
        if address and address.startswith("/") and self.options.link_base:
            address = self.options.link_base.rstrip("/") + address
        return (
            address.replace(" ", "%20").replace(")", "%29")
            if address and address.startswith(("http://", "https://"))
            else None
        )

    # ---- inline runs ------------------------------------------------------------------------

    def inlines(self, runs: Sequence[Inline]) -> str:
        """Writes inline runs."""
        return "".join(self.inline(runs, i) for i in range(len(runs)))

    def inline(self, runs: Sequence[Inline], index: int) -> str:
        """Writes the run at `index` of `runs`."""
        run = runs[index]
        if isinstance(run, content.Text):
            return _escape(run.text)
        if isinstance(run, content.Marked):
            return self.marked(run)
        if isinstance(run, content.Citation):
            return self._link(self.inlines(run.children), fmt.citation_url(run, self.options))
        if isinstance(run, content.Link):
            return self._link(self.inlines(run.children), fmt.link_target(run, self.options))
        if isinstance(run, content.Amendment):
            opening, closing = fmt.amendment_marks(runs, index)
            label = (
                self._cite("commentary", run.commentary_ref)
                if opening and run.commentary_ref
                else ""
            )
            body = self.inlines(run.children)
            return f"{_escape(opening)}{label}{body}{_escape(closing)}"
        if isinstance(run, content.NoteRef):
            return self._cite(run.note, run.ref)
        if isinstance(run, content.Elision):
            return "" if self.options.repealed == "omit" else fmt.elision_text(run)
        if isinstance(run, content.Image):
            return self.image(run)
        return self.inlines(run.children)  # math and fallback runs: their text

    def marked(self, run: content.Marked) -> str:
        """Writes marked text. A definition or proviso that only marks a boundary is empty."""
        inner = self.inlines(run.children)
        if run.mark == "emphasis" and inner:
            return f"*{inner}*"
        if run.mark == "strong" and inner:
            return f"**{inner}**"
        if run.mark in ("superscript", "subscript") and inner:
            tag = "sup" if run.mark == "superscript" else "sub"
            return f"<{tag}>{inner}</{tag}>"
        return inner

    @staticmethod
    def _link(text: str, target: str | None) -> str:
        if not target:
            return text
        return f"[{text}]({target.replace(' ', '%20').replace(')', '%29')})"

    def _cite(self, kind: str, ref: str) -> str:
        label = self.annotations.cite(kind, ref)
        return f"[^{_note_id(label)}]" if label else ""

    def _refs(self, provision: Provision, written: str) -> str:
        """Writes the citations of a provision's notes, except those that `written` has."""
        return "".join(
            cite
            for kind, refs in (
                ("commentary", provision.commentary_refs),
                ("footnote", provision.footnote_refs),
            )
            for ref in refs
            if (cite := self._cite(kind, ref)) and cite not in written
        )

    # ---- notes ------------------------------------------------------------------------------

    def notes(self) -> list[str]:
        """Writes the notes that the rendering cited, which can cite others in their turn."""
        if not self.options.annotations:
            return []
        out = []
        index = 0
        while index < len(self.annotations.entries()):
            note = self.annotations.entries()[index]
            index += 1
            body = "\n\n".join(self.items(list(note.content), 1))
            out.append(f"[^{_note_id(note.label)}]: {_indent(body, '    ').lstrip()}".rstrip())
        return out


def _note_id(label: str) -> str:
    """Returns a footnote id for a label, which may have brackets in it."""
    return _FOOTNOTE_ID.sub("", label) or "n"


def _row(cells: Sequence[str]) -> str:
    """Writes a table row."""
    return "| " + " | ".join(cells) + " |"


def _is_contents(node: object) -> bool:
    """True for a block of a table of contents, which repeats the headings of the provisions."""
    return isinstance(node, content.Tagged) and node.tag.startswith("Contents")
