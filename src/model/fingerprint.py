"""Fingerprints of a document, and the differences between two.

A fingerprint is a compact summary of a `Legislation`: a hash for every provision's text, a hash
for the rest of its data, and a hash for the document's metadata. Two fingerprints say what changed
between two versions of an item, without keeping the old model. This is what decides whether an
item needs processing again, and which of its provisions.

What each hash covers:

* The text hash is of a provision's own plain text: its title, then the text of its own blocks,
  with a line break between blocks, list items and table cells. It leaves out the provision's child
  provisions, which have hashes of their own, and any table of contents (the `Contents` blocks and
  their entries), which repeats headings that other provisions hold. It decides whether the
  provision needs to be embedded again.
* The data hash is of the provision's whole own model, again without its children: number,
  extent, dates, status, commentary and footnote references, and the structure and formatting of
  its blocks. It includes the text, and the table of contents that the text hash leaves out, so a
  change of text changes it too; `diff` reports a provision
  whose text changed as a text change only.
* The metadata hash is of everything outside the provision tree: all of `LegislationMetadata`, and
  the commentaries, footnotes, margin notes and resources.

Hashes are sha256 of a canonical JSON form of the model: sorted keys, no whitespace, and the
unordered sets (a provision's status, an extent's regions) as sorted lists, so the result does not
depend on dict, attribute or set order. They are cut to 128 bits (32 hex digits). That keeps a
fingerprint small, since it holds one pair per provision and the largest documents have over 6,000,
and still leaves no practical chance of two different contents sharing a hash.

The metadata hash leaves out `Source.retrieved_at` and `Source.content_hash`, which describe a
fetch rather than the content: the time, and the hash of the raw bytes, which differ between
fetches whose bytes differ only in attribute order. `Source.url` is the item's address as the
caller sets it, so it is stable and stays in, as do `modified` and the EUR-Lex modified time,
which describe changes of the record and are served by the API.

Each provision is keyed by its `/id/` URI. A concurrent variant of a provision is keyed
`uri@extent`, and so are the provisions beneath it, which share the URIs of the main variant's.
A provision without a URI is keyed by its element id. One with neither, such as a heading group
(`P1group`), is keyed `anchor#tag`, where `anchor` is the URI or element id, as it is, of its
first descendant that has one, or `parent/tag` (the parent's key without suffixes) when none has,
so that an insertion before it does not change its key. A key that occurs again in the document,
as happens where a source repeats an id, gets `~2`, `~3` and so on, in document order. The keys
are therefore unique within a document and the same for the same model.

A fingerprint is stored compressed. Changing what the hashes cover changes `FINGERPRINT_VERSION`,
and `diff` then treats every fingerprint of another version as entirely changed.
"""

from __future__ import annotations

import datetime as dt
import hashlib
import json
import zlib
from collections.abc import Iterator
from typing import Any

from pydantic import BaseModel, ConfigDict, Field

from model import content
from model.extent import Extent
from model.legislation import Legislation
from model.provision import Provision

FINGERPRINT_VERSION = 1

_HASH_LENGTH = 32  # hex digits kept of each sha256: 128 bits

# Inline runs. A run joins the text around it; anything else that holds text starts a new line.
_INLINE = (
    content.Text,
    content.Marked,
    content.Citation,
    content.Link,
    content.Amendment,
    content.NoteRef,
    content.Elision,
    content.Math,
    content.Image,
    content.FallbackInline,
)


class ProvisionPrint(BaseModel):
    """The hashes of one provision."""

    model_config = ConfigDict(frozen=True)

    text: str  # hash of the provision's own plain text and title
    data: str  # hash of the provision's whole own model, without its children

    @classmethod
    def of(cls, provision: Provision) -> ProvisionPrint:
        """Computes the hashes of a provision, leaving out its children and variants.

        Args:
            provision: The provision.

        Returns:
            Its hashes.
        """
        own = provision.blocks
        parts: list[str] = []
        _collect_text(provision.title, parts)
        parts.append("\0")
        _collect_text(own, parts)
        # Without the children and variants, the copy dumps only the provision's own model.
        shallow = provision.model_copy(update={"content": own, "concurrent": []})
        return cls(
            text=_hash("".join(parts).encode()), data=_hash(_canonical(shallow.model_dump()))
        )


class Fingerprint(BaseModel):
    """The fingerprint of one document."""

    model_config = ConfigDict(frozen=True)

    version: int = FINGERPRINT_VERSION
    metadata: str
    # Keyed by provision, as the module docstring describes. The keys are unique within a
    # document and are in document order.
    provisions: dict[str, ProvisionPrint]

    @property
    def digest(self) -> str:
        """A single hash of the whole fingerprint, for a quick equality check."""
        return _hash(_canonical(self.model_dump()))

    def dumps(self) -> bytes:
        """Serialises the fingerprint, compressed, for storage.

        The same fingerprint always gives the same bytes.

        Returns:
            The bytes.
        """
        return zlib.compress(self.model_dump_json().encode(), 9)

    @classmethod
    def loads(cls, data: bytes) -> Fingerprint:
        """Reads a fingerprint from the bytes of `dumps`.

        Args:
            data: The bytes.

        Returns:
            The fingerprint.

        Raises:
            ValueError: If the bytes are not a fingerprint.
        """
        try:
            return cls.model_validate_json(zlib.decompress(data))
        except zlib.error as error:
            raise ValueError(f"not a compressed fingerprint: {error}") from error


def fingerprint(legislation: Legislation) -> Fingerprint:
    """Computes the fingerprint of a document.

    Args:
        legislation: The document, with its provisions and concurrent variants.

    Returns:
        The fingerprint.
    """
    # The volatile fields of the source, and the provision tree, are left out of the metadata.
    outside = legislation.model_dump(
        exclude={"body": True, "source": {"retrieved_at": True, "content_hash": True}}
    )
    return Fingerprint(
        metadata=_hash(_canonical(outside)),
        provisions={key: ProvisionPrint.of(p) for key, p in keyed(legislation.body)},
    )


class Delta(BaseModel):
    """What differs between two fingerprints, by provision key."""

    model_config = ConfigDict(frozen=True)

    metadata_changed: bool = False
    added: list[str] = Field(default_factory=list)
    removed: list[str] = Field(default_factory=list)
    text_changed: list[str] = Field(default_factory=list)  # present in both, different text
    data_changed: list[str] = Field(default_factory=list)  # same text, different other data

    @property
    def is_empty(self) -> bool:
        """True if the two fingerprints are the same."""
        return not (
            self.metadata_changed
            or self.added
            or self.removed
            or self.text_changed
            or self.data_changed
        )

    @property
    def to_embed(self) -> list[str]:
        """The provisions whose embeddings are missing or stale: those added or with new text."""
        return self.added + self.text_changed


def diff(old: Fingerprint | None, new: Fingerprint) -> Delta:
    """Compares two fingerprints.

    The keys in `added`, `text_changed` and `data_changed` are in the order of `new`, and those
    in `removed` in the order of `old`. A provision whose text and other data both changed is in
    `text_changed` only.

    Args:
        old: The earlier fingerprint, or None if there is none. The two are not comparable when
            `old` is of another `FINGERPRINT_VERSION`, which counts as None.
        new: The later fingerprint.

    Returns:
        The differences. When there is no comparable `old`, the metadata has changed and every
        provision is added.
    """
    if old is None or old.version != new.version:
        return Delta(metadata_changed=True, added=list(new.provisions))
    before = old.provisions
    added: list[str] = []
    text_changed: list[str] = []
    data_changed: list[str] = []
    for key, now in new.provisions.items():
        was = before.get(key)
        if was is None:
            added.append(key)
        elif was.text != now.text:
            text_changed.append(key)
        elif was.data != now.data:
            data_changed.append(key)
    return Delta(
        metadata_changed=old.metadata != new.metadata,
        added=added,
        removed=[key for key in before if key not in new.provisions],
        text_changed=text_changed,
        data_changed=data_changed,
    )


def _default(value: Any) -> Any:
    """Gives the JSON form of the values that `json` cannot write itself."""
    if isinstance(value, frozenset | set):
        return sorted(value)
    if isinstance(value, dt.date | dt.time):
        return value.isoformat()
    raise TypeError(f"cannot serialise {type(value).__name__}")


def _canonical(value: Any) -> bytes:
    """Returns the canonical JSON of a dumped model: sorted keys, no whitespace, sets sorted."""
    return json.dumps(value, sort_keys=True, separators=(",", ":"), default=_default).encode()


def _hash(data: bytes) -> str:
    """Returns the shortened sha256 of the bytes, in hex."""
    return hashlib.sha256(data).hexdigest()[:_HASH_LENGTH]


def _collect_text(node: Any, parts: list[str]) -> None:
    """Appends the plain text of a node, or of a list of nodes, to `parts`.

    The text is that of `Text`, `Elision` and `Image` runs, and the walk reads every field that
    holds nodes in the order the model declares them, which is reading order. Anything other than
    an inline run starts a new line, so the text of adjacent blocks, list items and cells does not
    run together. An extent holds no text and is skipped, and so is a table of contents: a `Tagged`
    block whose tag starts with `Contents`.
    """
    if isinstance(node, list):
        for item in node:
            _collect_text(item, parts)
    elif isinstance(node, BaseModel) and not isinstance(node, Extent) and not _is_contents(node):
        if not isinstance(node, _INLINE):
            parts.append("\n")
        elif isinstance(node, content.Text | content.Elision):
            parts.append(node.text)
        elif isinstance(node, content.Image):
            parts.append(node.description or "")
        for name in type(node).model_fields:
            value = getattr(node, name)
            if isinstance(value, list | BaseModel):
                _collect_text(value, parts)


def _is_contents(node: BaseModel) -> bool:
    """True for a `Tagged` block of a table of contents: `Contents` or one of its entries."""
    return isinstance(node, content.Tagged) and node.tag.startswith("Contents")


def _base_key(provision: Provision, parent: str) -> str:
    """Returns the key of a provision before any variant or repeat suffix is added."""
    if handle := provision.uri or provision.id:
        return handle
    for descendant in provision.walk(variants=False):
        if descendant is not provision and (handle := descendant.uri or descendant.id):
            return f"{handle}#{provision.tag}"
    return f"{parent}/{provision.tag}"


def keyed(body: list[Provision]) -> Iterator[tuple[str, Provision]]:
    """Yields every provision with its key, in document order.

    The keys are those of `Fingerprint.provisions`, which `diff` reports changes by.

    A provision comes before its children, and its concurrent variants follow the whole subtree of
    its children.

    The walk uses a stack, so that the depth of a tree is no limit.
    """
    seen: dict[str, int] = {}
    # Each entry is a provision, the base key of its parent, and the suffix of its variant.
    stack = [(p, "", "") for p in reversed(body)]
    while stack:
        provision, parent, suffix = stack.pop()
        base = _base_key(provision, parent)
        key = base + suffix
        seen[key] = count = seen.get(key, 0) + 1
        yield (key if count == 1 else f"{key}~{count}"), provision
        for variant in reversed(provision.concurrent):
            stack.append((variant, parent, f"{suffix}@{variant.extent or ''}"))
        for child in reversed(provision.children):
            stack.append((child, base, suffix))
