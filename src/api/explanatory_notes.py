"""Reading the explanatory notes of an item: their passages, text and files.

The explanatory notes collection has a record for each note and for each passage of one
(`index.build_explanatory_notes`). A note record holds the hashes of the stored parsed note and of
the files it was read from. Both are in the same blob store as the parsed items.

A note of the form `instrument` is one that the item prints itself, after its text. Its record has
no stored note and no file of its own: the note is derived from the item's parsed model
(`model.explanatory_notes.instrument`), and the file it was read from is the item's own.

The list of an item's notes, and the search, are answered from the records alone. The passages
that explain a provision are found with the keys that the passage records hold for the provisions
they link to (`Keys`). The plain text of a passage is in its records. Markdown and HTML are
rendered from the stored note, and a few loaded notes are kept in memory.

If the collection does not exist yet, the code raises `ExplanatoryNotesUnavailable`. The
application answers that with a 503, and every other endpoint keeps working.
"""

from __future__ import annotations

import asyncio
import datetime as dt
import re
from collections.abc import Iterator
from contextlib import contextmanager
from dataclasses import dataclass
from urllib.parse import urlencode

from qdrant_client import AsyncQdrantClient, models
from qdrant_client.http.exceptions import UnexpectedResponse

from api import schemas
from api.documents import Documents, ModelCache, Original
from api.outline import Format, site_url
from index.reader import Filters, Hit, Searcher
from index.rooting import Rooting
from model.explanatory_notes.explanatory_note import (
    ExplanatoryNote,
    ExplanatoryNoteForm,
    JoinKind,
)
from model.explanatory_notes.instrument import instrument_notes
from model.explanatory_notes.passages import Passage, passages
from model.legislation import Legislation
from model.legislation import CommentaryType
from model.provision import Provision
from model.render.html import to_html
from model.render.format import number_label
from model.render.markdown import to_markdown
from model.render.text import content_lines, inline_text, to_text
from utils.blobs import RawStore

# The values of the `join` field of a passage record that link the passage to a provision. The
# third value, `JoinKind.ITEM`, links it to the item as a whole.
_JOINED = (JoinKind.EXPLICIT.value, JoinKind.HEADING.value)

# An amendment note that changes a provision as a whole, as legislation.gov.uk words it: the label
# of a unit (`S. 417`, `Sch. 10 para. 20A`, `Pt. 4`), what was done to it, and no subdivision.
_WHOLE = re.compile(
    r"^(?:Ss?|Sch|Pts?|Chs?|Arts?|Regs?|Rules?|Paras?)\.\s+(?P<label>[^()]+?)\s+"
    r"(?P<verb>inserted|substituted|omitted|repealed|revoked)\b"
)
# A label that names a part of a provision, not the provision.
_PART_LABEL = re.compile(r"(?<!cross-)\bheading$|\b(?:entries|table|words?)$")
# The most characters of an amendment note that the response quotes.
_CHANGE_LIMIT = 300

# The characters of a name that are replaced in the filename of a served file.
_FILENAME = re.compile(r"[^A-Za-z0-9._-]+")


class ExplanatoryNotesUnavailable(Exception):
    """The explanatory notes collection does not exist."""


class NoText(Exception):
    """The note has no text, because it is a PDF that has no usable text layer."""


@contextmanager
def _available(name: str) -> Iterator[None]:
    """Turns the error of a collection that does not exist into `ExplanatoryNotesUnavailable`."""
    try:
        yield
    except UnexpectedResponse as error:
        if error.status_code == 404:
            raise ExplanatoryNotesUnavailable(
                f"the notes collection {name!r} is not available"
            ) from None
        raise


def link(path: str, **query: str) -> str:
    """Returns an address on this API, relative to its root."""
    return f"{path}?{urlencode(query)}"


def ref(payload: dict, title: str | None = None) -> schemas.ExplanatoryNoteRef:
    """Returns what identifies a note, from a note record or a passage record."""
    return schemas.ExplanatoryNoteRef(
        note=payload["note"],
        kind=payload.get("note_kind"),
        form=payload.get("form"),
        title=title or (payload.get("heading") if payload.get("kind") == "note" else None),
    )


@dataclass(frozen=True)
class Keys:
    """The keys that link passages to a provision: its own, and those of the containers above it."""

    own: tuple[str, ...]  # the root of the record that holds the provision, or the container
    above: tuple[str, ...]  # the containers that hold it, which are the `ancestors` of its records

    @property
    def joins(self) -> list[str]:
        """Returns every key, for `Filters.joins`."""
        return [*dict.fromkeys([*self.own, *self.above])]

    def match(self, payload: dict) -> str | None:
        """Returns how a passage record is linked to the provision, or None if it is not.

        `title`: the heading of the passage names the provision. `container`: it names a part,
        chapter or schedule that holds the provision. `mention`: the text of the passage cites
        either. A heading is in `refs_title` if it names a record and in `refs_container` if it
        names a container.
        """
        title, inline = payload.get("refs_title", []), payload.get("refs_inline", [])
        container = payload.get("refs_container", [])
        if any(k in title or k in container for k in self.own):
            return "title"
        if any(k in title or k in container for k in self.above):
            return "container"
        if any(k in inline for k in self.joins):
            return "mention"
        return None


async def keys_of(provisions: Searcher, legislation: Legislation, uri: str) -> Keys:
    """Finds the keys that link passages to a provision, as the provision records have them.

    The root of the record that holds the provision, and the `ancestors` of that record, are read
    from the provisions collection. A container that is not the root of a record takes the
    ancestors that come before it in those of the first record below it.
    """
    item = legislation.id.path
    targets = Rooting.of(legislation).locate(uri)
    own = [t.uri for t in targets]
    root = next((t.uri for t in targets if not t.container), None)
    container = next((t.uri for t in targets if t.container), None)
    if root is not None:
        found = await provisions.lookup(
            Filters(items=[item], uri=root, kinds=["provision"]), limit=1
        )
        above = found[0].payload.get("ancestors", []) if found else []
    elif container is not None:
        found = await provisions.lookup(
            Filters(items=[item], ancestor=container, kinds=["provision"]), limit=1
        )
        ancestors = found[0].payload.get("ancestors", []) if found else []
        above = ancestors[: ancestors.index(container)] if container in ancestors else []
    else:
        above = []
    return Keys(tuple(own), tuple(a for a in above if a not in own))


@dataclass(frozen=True)
class Found:
    """One passage of a note, with its records: more than one if it was split into chunks."""

    note: str
    key: str
    records: list[Hit]  # in order of chunk

    @property
    def payload(self) -> dict:
        """Returns the first record's payload, which holds the fields that chunks share."""
        return self.records[0].payload

    @property
    def text(self) -> str:
        """Returns the plain text of the passage."""
        return "\n".join(r.payload.get("text", "") for r in self.records)


def group(hits: list[Hit]) -> list[Found]:
    """Groups the records of passages by passage, keeping the order of the first of each."""
    found: dict[tuple[str, str], Found] = {}
    for hit in hits:
        payload = hit.payload
        key = (payload["note"], payload["key"])
        if key not in found:
            found[key] = Found(*key, records=[])
        found[key].records.append(hit)
    return list(found.values())


def explains(payload: dict) -> list[str]:
    """Returns the provisions and containers whose headings a passage names."""
    return [*payload.get("refs_title", []), *payload.get("refs_container", [])]


class ExplanatoryNotes:
    """Reads explanatory notes: their records from the index, and their stored models and files.

    Every method that reads the collection raises `ExplanatoryNotesUnavailable` if it does not
    exist. Parsed notes are loaded from the blob store through a `ModelCache`, and the notes that
    an item prints itself are derived from its parsed model, which `Documents` loads.
    """

    def __init__(
        self,
        searcher: Searcher,
        client: AsyncQdrantClient,
        name: str,
        store: RawStore,
        documents: Documents,
        cache_size: int = 16,
    ) -> None:
        self._searcher = searcher
        self._client = client
        self._name = name
        self._store = store
        self._documents = documents
        self._models = ModelCache(store, ExplanatoryNote, cache_size)

    async def available(self) -> bool:
        """Returns whether the explanatory notes collection exists."""
        try:
            with _available(self._name):
                await self._searcher.spec()
        except ExplanatoryNotesUnavailable:
            return False
        return True

    async def search(self, query: str, filters: Filters, **options) -> list[Hit]:
        """Searches the records of the explanatory notes collection; see `Searcher.search`."""
        with _available(self._name):
            return await self._searcher.search(query, filters, **options)

    async def of_item(self, item: str) -> list[Hit]:
        """Returns the note records of an item, in the order of their identities."""
        with _available(self._name):
            return await self._searcher.lookup(Filters(items=[item], kinds=["note"]))

    async def records(self, notes: list[str]) -> dict[str, Hit]:
        """Returns the note records of some notes, by identity."""
        if not notes:
            return {}
        with _available(self._name):
            hits = await self._searcher.lookup(Filters(notes=notes, kinds=["note"]))
        return {h.payload["note"]: h for h in hits}

    async def record(self, note: str) -> Hit | None:
        """Returns the record of a note, or None if there is none."""
        return (await self.records([note])).get(note)

    async def passages(self, item: str, joins: list[str]) -> list[Hit]:
        """Returns the passage records of an item that are linked to any of these keys.

        They are in the order of their notes, and then of their positions in the notes.
        """
        if not joins:
            return []
        with _available(self._name):
            return await self._searcher.lookup(
                Filters(items=[item], kinds=["passage"], joins=joins)
            )

    async def passage(self, note: str, key: str) -> list[Hit]:
        """Returns the records of one passage, in order of chunk."""
        with _available(self._name):
            hits = await self._searcher.lookup(Filters(kinds=["passage"], notes=[note]))
        return [h for h in hits if h.payload.get("key") == key]

    async def info(self, record: Hit) -> schemas.ExplanatoryNoteInfo:
        """Returns a note of an item as the API shows it, with the counts of its passages."""
        payload = record.payload
        note = payload["note"]
        base = Filters(kinds=["passage"], notes=[note]).to_qdrant()
        assert base is not None
        first = [*base.must, models.FieldCondition(key="chunk", match=models.MatchValue(value=0))]
        joined = models.FieldCondition(key="join", match=models.MatchAny(any=list(_JOINED)))
        with _available(self._name):
            total, with_joins = await asyncio.gather(
                self._client.count(self._name, count_filter=models.Filter(must=first)),
                self._client.count(self._name, count_filter=models.Filter(must=[*first, joined])),
            )
        has_text = bool(payload.get("has_text"))
        files = 1 if _printed(payload) else len(payload.get("raw", []))
        return schemas.ExplanatoryNoteInfo(
            **ref(payload).model_dump(),
            date=_date(payload.get("note_date")),
            has_text=has_text,
            ocr_layer=payload.get("note_ocr_layer"),
            urls=payload.get("urls", []),
            files=files,
            passages=total.count,
            joined=with_joins.count,
            text_url=link("/legislation/notes/text", note=note) if has_text else None,
            original_url=link("/legislation/notes/original", note=note),
        )

    async def model(self, record: Hit) -> ExplanatoryNote:
        """Returns the parsed note that a note record is of.

        A note that the item prints is derived from the item's parsed model. Any other is the
        stored parsed note that the record points to.

        Raises:
            LookupError: If the record has no model, or the store does not hold it, or for a
                printed note the item is not indexed or no longer has the note.
        """
        if _printed(record.payload):
            return await self._printed(record)
        digest = record.payload.get("model")
        if not digest:
            raise LookupError(f"{record.payload['note']} has no stored model")
        return await self._models.get(digest)

    async def _printed(self, record: Hit) -> ExplanatoryNote:
        """Derives a note that the item prints from the item's parsed model."""
        item, note = record.payload["item"], record.payload["note"]
        legislation = await self._documents.get(item)
        if legislation is None:
            raise LookupError(f"{item} is not in the index")
        for found in await asyncio.to_thread(instrument_notes, legislation):
            if found.id == note:
                return found
        raise LookupError(f"{item} no longer has the note {note}")

    async def texts(self, record: Hit, found: list[Found], form: Format) -> list[str]:
        """Returns the text of passages of one note in a format.

        Plain text is that of the records. Markdown and HTML are rendered from the stored note,
        with the footnotes it cites.

        Raises:
            LookupError: If the stored note is missing, or does not have a passage.
        """
        if form == "text":
            return [f.text for f in found]
        explanatory_note = await self.model(record)
        by_key = {p.key: p for p in passages(explanatory_note)}
        try:
            return [_render_passage(by_key[f.key], explanatory_note, form) for f in found]
        except KeyError as error:
            raise LookupError(f"the stored note has no passage {error.args[0]}") from None

    async def render(self, record: Hit, form: Format) -> str:
        """Returns the whole text of a note in a format.

        Raises:
            NoText: If the note has no text.
            LookupError: If the stored note is missing.
        """
        if not record.payload.get("has_text"):
            raise NoText(record.payload["note"])
        explanatory_note = await self.model(record)
        render = to_text if form == "text" else to_markdown if form == "markdown" else to_html
        return render(explanatory_note)

    async def original(self, record: Hit) -> Original | None:
        """Returns the file that a note was read from, or None if there is no one file to serve.

        An HTML note is several pages, which are not served. Other notes are one XML or PDF file.
        A note that the item prints was read from the item's own file, which is the one served.

        Raises:
            LookupError: If the store does not hold the file, or for a printed note the item is
                not indexed.
        """
        payload = record.payload
        if _printed(payload):
            found = await self._documents.original(payload["item"])
            if found is None:
                raise LookupError(f"{payload['item']} is not in the index")
            return found
        raw = payload.get("raw", [])
        form = payload.get("form")
        if form == "en_html" or len(raw) != 1:
            return None
        try:
            data = await asyncio.to_thread(self._store.get, raw[0])
        except KeyError:
            raise LookupError(f"the stored file {raw[0]} is missing") from None
        xml = form == "en_xml"
        name = _FILENAME.sub("-", f"{payload['item'].replace('/', '-')}-{payload['note_kind']}")
        return Original(
            data,
            "application/xml" if xml else "application/pdf",
            f"{name}-{_FILENAME.sub('', raw[0])[:8]}.{'xml' if xml else 'pdf'}",
            raw[0],
        )


def _printed(payload: dict) -> bool:
    """Returns whether a note record is of a note that the item prints itself."""
    return payload.get("form") == ExplanatoryNoteForm.INSTRUMENT.value


def _render_passage(passage: Passage, explanatory_note: ExplanatoryNote, form: Format) -> str:
    render = to_markdown if form == "markdown" else to_html
    return render(passage.provision, document=explanatory_note)


def _date(value: str | None) -> dt.date | None:
    try:
        return dt.date.fromisoformat(value) if value else None
    except ValueError:
        return None


def hint(records: list[Hit], mentioned: int) -> str | None:
    """Says what the item has, for a provision that no passage is linked to.

    Args:
        records: The note records of the item.
        mentioned: How many passages only mention the provision.
    """
    if mentioned:
        return (
            f"{mentioned} passage{'s' if mentioned != 1 else ''} only mention this provision;"
            " `mentions=true` includes them."
        )
    if not records:
        return "The item has no notes in the index."
    with_text = sum(1 for r in records if r.payload.get("has_text"))
    return (
        f"The item has {len(records)} note{'s' if len(records) != 1 else ''}"
        f" ({with_text} with text) and none of their passages is linked to this provision."
        " Notes describe the item as enacted, and a passage is linked only to the provisions"
        " that it cites or names. `GET /legislation/notes` lists them."
    )


def amendments(legislation: Legislation, node: Provision) -> tuple[list[tuple[str, str]], int]:
    """Reads the amendment notes (type F) of a provision.

    The notes of the provision's own number and title are read, and for a numbered provision
    those of the provisions below it.

    Returns:
        The notes that change the provision as a whole (see `_WHOLE`), each as the verb and the
        text, and how many other amendment notes it has, which change a part of it.
    """
    ids = dict.fromkeys(
        ref
        for found in (node.walk(variants=False) if node.level is not None else [node])
        for ref in found.commentary_refs
    )
    whole: list[tuple[str, str]] = []
    partial = 0
    for ident in ids:
        commentary = legislation.commentaries.get(ident)
        if commentary is None or commentary.type is not CommentaryType.F:
            continue
        text = " ".join(content_lines(commentary.content))
        found = _WHOLE.match(text)
        if found and not _PART_LABEL.search(found["label"]):
            whole.append((found["verb"], text))
        else:
            partial += 1
    return whole, partial


def caution(
    node: Provision,
    whole: list[tuple[str, str]],
    partial: int,
    today: dt.date,
    *,
    shown: bool,
) -> str | None:
    """Says how the provision has changed since the notes, which describe the Act as enacted.

    Args:
        node: The provision.
        whole: Its amendment notes that change it as a whole, as `amendments` returns them.
        partial: How many amendment notes change a part of it.
        today: The date that its `end` is compared with.
        shown: Whether passages are returned for it.

    Returns:
        A sentence, or None if the provision is as enacted. The first that applies: it is
        repealed or omitted, or has ended; it was inserted; it was substituted; it was amended.
    """
    verbs = {verb for verb, _ in whole}
    if node.is_repealed or verbs & {"omitted", "repealed", "revoked"}:
        return (
            "This provision has been repealed or omitted, so the notes describe law that no"
            " longer applies."
        )
    if node.end is not None and node.end <= today:
        return (
            f"This provision ceased to have effect on {node.end}, so the notes describe law that"
            " no longer applies."
        )
    if "inserted" in verbs:
        return (
            "This provision was inserted after the Act was passed, so the notes, which describe"
            " the Act as enacted, do not cover it."
            + (" The passages are about the part or schedule that holds it." if shown else "")
        )
    if "substituted" in verbs:
        return (
            "This provision was substituted after the Act was passed; the notes describe the text"
            " that it replaced."
        )
    if partial:
        return (
            f"The text of this provision has been amended {partial} time"
            f"{'s' if partial != 1 else ''} since the Act was passed; the notes describe it as"
            " enacted."
        )
    return None


def passage_out(
    found: Found, text: str, form: Format, match: str | None = None
) -> schemas.ExplanatoryNotePassage:
    """Returns a passage as the API shows it, with its text in a format."""
    payload = found.payload
    return schemas.ExplanatoryNotePassage(
        key=found.key,
        heading=payload.get("heading"),
        breadcrumb=payload.get("breadcrumb", []),
        paragraphs=payload.get("paragraphs", []),
        page=payload.get("page"),
        join=payload.get("join"),
        match=match,
        format=form,
        text=text,
    )


async def provision_explanatory_notes(
    explanatory_notes: ExplanatoryNotes,
    provisions: Searcher,
    legislation: Legislation,
    provision,
    *,
    about: schemas.Summary,
    records: dict[str, Hit],
    mentions: bool,
    form: Format,
) -> schemas.ProvisionExplanatoryNotes:
    """Finds the passages of an item's explanatory notes that explain a provision.

    Args:
        explanatory_notes: The explanatory notes reader.
        provisions: The searcher of the provisions collection, which holds the `ancestors`.
        legislation: The item.
        provision: The provision, as `outline.Located` has it.
        about: The `Summary` of the item.
        records: The note records of the item, by identity.
        mentions: Whether to include the passages that only mention the provision.
        form: The format of the text.
    """
    node = provision.provision
    keys = await keys_of(provisions, legislation, node.uri) if node.uri else Keys((), ())
    hits = await explanatory_notes.passages(legislation.id.path, keys.joins)
    tagged = [(f, keys.match(f.payload)) for f in group(hits)]
    tagged = [(f, m) for f, m in tagged if m]
    mentioned = sum(1 for _, m in tagged if m == "mention")
    if not mentions:
        tagged = [(f, m) for f, m in tagged if m != "mention"]
    by_note: dict[str, list[tuple[Found, str]]] = {}
    for found, match in tagged:
        by_note.setdefault(found.note, []).append((found, match))
    grouped = []
    for note, pairs in by_note.items():
        record = records.get(note)
        if record is None:
            continue
        texts = await explanatory_notes.texts(record, [f for f, _ in pairs], form)
        grouped.append(
            schemas.ExplanatoryNotePassages(
                note=ref(record.payload),
                passages=[
                    passage_out(f, text, form, match) for (f, match), text in zip(pairs, texts)
                ],
            )
        )
    whole, partial = amendments(legislation, node)
    warning = caution(node, whole, partial, dt.date.today(), shown=bool(grouped))
    unlinked = None if grouped else hint(list(records.values()), 0 if mentions else mentioned)
    return schemas.ProvisionExplanatoryNotes(
        document=about,
        uri=node.uri,
        url=site_url(node.uri),
        number=number_label(node) or None,
        heading=inline_text(node.title) or None,
        status=sorted(s.value for s in node.status),
        start=node.start,
        end=node.end,
        changes=[text[:_CHANGE_LIMIT] for _, text in whole],
        notes=grouped,
        mentioned=0 if mentions else mentioned,
        hint=" ".join(part for part in (warning, unlinked) if part) or None,
    )
