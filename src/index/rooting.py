"""Where the provision records of a document are rooted, for joining other text to them.

The provisions collection has a record for each unit that `build.py` finds: a numbered provision
(a section, a schedule paragraph) with everything below it, and a few others (see there). A
`Rooting` is made by the same walk, without text, and answers which record holds a provision:

* `owner` maps the URI of every provision that is in a record to the URI of the record's root, so
  a sub-provision such as `section/5/2/a` maps to the record rooted at `section/5`.
* `containers` holds the URIs of the parts, chapters and schedules that are in the `ancestors` of
  records. A reference to one is to all the records below it.
* `roots` lists the URIs of the records' roots in document order, which is what a range of
  provisions (`sections 70 to 74`) covers.

`locate` finds what a cited URI is joined to. A URI that the document does not hold is walked up
to the nearest address that it does hold, so a citation of a sub-provision that has no URI of its
own (`section/5/2/a/ii`) is joined to the nearest provision that does.
"""

from __future__ import annotations

from dataclasses import dataclass, field

from index.build import CONTAINERS, NO_ANCESTOR, SKIPPED, UNITS
from model.legislation import Legislation
from model.provision import Content, Provision


@dataclass(frozen=True)
class Target:
    """What a URI is joined to: the root of a record, or a container above records."""

    uri: str  # the root's URI, or the container's
    container: bool = False  # whether `uri` is a container, which is in the `ancestors` of records


@dataclass
class Rooting:
    """Which record holds each provision of a document; see the module docstring."""

    item: str  # the `/id/` URI of the item, which is not a provision
    owner: dict[str, str] = field(default_factory=dict)
    containers: set[str] = field(default_factory=set)
    roots: list[str] = field(default_factory=list)  # distinct, in document order
    position: dict[str, int] = field(default_factory=dict)  # of each root in `roots`

    @classmethod
    def of(cls, legislation: Legislation) -> Rooting:
        """Finds the roots of a document's records, as `build_records` does."""
        rooting = cls(legislation.id.id_uri)
        for provision in legislation.body:
            rooting._visit(provision)
        return rooting

    def locate(self, uri: str) -> list[Target]:
        """Returns what a cited URI is joined to.

        A URI that is in a record is joined to the record's root; one that is a container is
        joined to the container, and also to the record rooted there if the container has text of
        its own. A URI that the document does not hold is tried again without its last segment,
        until one is held or the address is no longer inside the item.

        Args:
            uri: The URI as cited or as resolved.

        Returns:
            The targets, or none if no prefix of the URI is a provision of the document.
        """
        prefix = f"{self.item}/"
        while uri.startswith(prefix):
            found: list[Target] = []
            if uri in self.containers:
                found.append(Target(uri, container=True))
            if uri in self.owner:
                found.append(Target(self.owner[uri]))
            if found:
                return found
            uri = uri.rpartition("/")[0]
        return []

    def between(self, first: str, last: str) -> list[str]:
        """Returns the roots from one root to another, inclusive, in document order.

        Args:
            first: The root that a range starts at.
            last: The root that it ends at.

        Returns:
            The roots, or just the two if `last` is not after `first`.
        """
        start, stop = self.position.get(first), self.position.get(last)
        if start is None or stop is None or stop < start:
            return [first, last] if first != last else [first]
        return self.roots[start : stop + 1]

    def _visit(self, provision: Provision) -> None:
        for one in (provision, *provision.concurrent):
            kind = one.kind
            if kind in SKIPPED:
                continue
            if kind in UNITS or kind not in CONTAINERS:
                self._root(one, one.content)
            else:
                self._container(one)

    def _container(self, provision: Provision) -> None:
        structured = [c for c in provision.children if c.kind in CONTAINERS or c.kind in UNITS]
        if not structured:
            self._root(provision, provision.content)
            return
        lead = [
            item
            for item in provision.content
            if not isinstance(item, Provision)
            or (item.kind not in CONTAINERS and item.kind not in UNITS and item.kind not in SKIPPED)
        ]
        if lead:
            self._root(provision, lead)
        if provision.uri and provision.kind not in NO_ANCESTOR:
            self.containers.add(provision.uri)
        for child in structured:
            self._visit(child)

    def _root(self, root: Provision, items: list[Content]) -> None:
        """Records a unit rooted at `root`, with the provisions among `items` below it."""
        if not root.uri:
            return
        if root.uri not in self.position:
            self.position[root.uri] = len(self.roots)
            self.roots.append(root.uri)
        self.owner.setdefault(root.uri, root.uri)
        for item in items:
            if isinstance(item, Provision):
                for node in item.walk():
                    if node.uri:
                        self.owner.setdefault(node.uri, root.uri)
