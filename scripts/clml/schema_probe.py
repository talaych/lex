r"""Checks that the CLML converter does something with everything the schema allows.

For every element of the schema that occurs in the sample documents, the tool takes one real
instance and, one at a time, adds to it each attribute the schema defines for the element (that
the instance lacks) and each child element the schema allows, with the value `zzprobezz`. It
converts the altered document with the real `Parser` and says what became of the addition:

    kept      the value is in the model (its JSON holds it)
    reported  the converter did not keep it but reported new drift for the document
    DROPPED   the value is nowhere in the model and nothing was reported: the converter ignored
              it silently. This is the result that matters.
    error     the converter raised on the altered document

Each value of an attribute's enumeration is also tried, and is reported as `enum-drift` if the
converter reports it as unfamiliar though the schema lists it. The elements of the legislation
and metadata namespaces are covered (`--namespaces` adds `xhtml`, the table elements).

Usage:
    uv run python scripts/clml/fetch_schema.py --out /tmp/clml-schema
    uv run python scripts/clml/schema_probe.py --schema /tmp/clml-schema --types ukpga uksi
    uv run python scripts/clml/schema_probe.py --schema /tmp/clml-schema --xml-dir ./xml \\
        --elements Section Pnumber --json /tmp/probe.json

Notes:
    * Sample documents come from the raw store, through the state (`LEX_DATABASE_DSN` and
      `LEX_RAW_STORE`): items whose last parse used CLML text, at most `--limit` of each type in
      `--types` (every type if omitted), chosen by a stable hash of the path so they vary. Or they
      are the `*.xml` files under `--xml-dir`. The state is only read.
    * An element with no instance in the samples cannot be probed; their number is printed. More
      documents, of more types, find more elements.
    * An element declared in more than one place in the schema is probed with the union of its
      attributes and children, so a result for one that the schema allows only in another context
      needs a look at the schema before it is believed.
    * Some attributes are accepted and not kept on purpose (see "Drift" in `docs/working_notes/clml.md`); they
      show as DROPPED too. Judge each against the documentation.
    * A child is added as a copy of a real instance of it, with the sentinel in its first text, so
      that it has the content it needs. One that has no text (a reference) holds no sentinel, and
      counts as kept if the model changes. A child with no instance in the samples is added as an
      empty element with the sentinel as its text, so a container shows as DROPPED. A child that
      the document has already is skipped, but one that excludes what the document has (the other
      class container, secondary metadata in an Act) shows as DROPPED though it is not a finding.
    * The probe varies one thing at a time, on the first instance of the element that lacks it,
      so it shows whether the converter reads an attribute there, not in every context.
"""

from __future__ import annotations

import argparse
import copy
import json
import logging
import multiprocessing
import os
import sys
from collections import Counter, defaultdict
from pathlib import Path
from typing import NamedTuple

from lxml import etree

from model.clml import Drift
from model.legislation import Source, SourceKind
from model.legislation.clml import Parser

SENTINEL = "zzprobezz"
XSD = "{http://www.w3.org/2001/XMLSchema}"
XML_NS = "http://www.w3.org/XML/1998/namespace"
NAMESPACES = {
    "legislation": "http://www.legislation.gov.uk/namespaces/legislation",
    "metadata": "http://www.legislation.gov.uk/namespaces/metadata",
    "xhtml": "http://www.w3.org/1999/xhtml",
}
SKIPPED_CHILD_NAMESPACES = ("http://www.w3.org/1998/Math/MathML",)

Name = tuple[str | None, str]  # (namespace, local name)


def _split(node: etree._Element, value: str) -> Name:
    """Resolves a prefixed name in a schema attribute (`ref`, `base`, `type`) to its `Name`."""
    prefix, _, local = value.rpartition(":")
    return node.nsmap.get(prefix or None), local


class Schema:
    """The elements, attributes and children that a directory of XSD files defines.

    Args:
        directory: The files, as `fetch_schema.py` writes them. Every `*.xsd` below it is read.
    """

    def __init__(self, directory: Path) -> None:
        self.elements: dict[Name, list[etree._Element]] = defaultdict(list)
        self.types: dict[Name, etree._Element] = {}
        self.simple_types: dict[Name, etree._Element] = {}
        self.attribute_groups: dict[Name, etree._Element] = {}
        self.groups: dict[Name, etree._Element] = {}
        for path in sorted(directory.rglob("*.xsd")):
            root = etree.parse(str(path)).getroot()
            namespace = root.get("targetNamespace")
            for node in root.iter(XSD + "element"):
                if node.get("name"):
                    self.elements[(namespace, node.get("name"))].append(node)
            for tag, table in (
                ("complexType", self.types),
                ("simpleType", self.simple_types),
                ("attributeGroup", self.attribute_groups),
                ("group", self.groups),
            ):
                for node in root.findall(XSD + tag):
                    table[(namespace, node.get("name"))] = node

    def _declared_type(self, node: etree._Element) -> etree._Element | None:
        inline = node.find(XSD + "complexType")
        if inline is not None:
            return inline
        if node.get("type"):
            return self.types.get(_split(node, node.get("type")))
        return None

    def attributes(self, node: etree._Element, seen: frozenset[Name] = frozenset()) -> dict:
        """Returns the attributes of a type: instance name (`{ns}name` if qualified) -> values."""
        out: dict[str, list[str]] = {}
        for child in node:
            if child.tag == XSD + "attribute" and child.get("use") != "prohibited":
                if child.get("name"):
                    out[child.get("name")] = self._enumeration(child)
                elif child.get("ref"):
                    namespace, local = _split(child, child.get("ref"))
                    out[f"{{{namespace}}}{local}" if namespace else local] = []
            elif child.tag == XSD + "attributeGroup" and child.get("ref"):
                key = _split(child, child.get("ref"))
                if key not in seen and key in self.attribute_groups:
                    out |= self.attributes(self.attribute_groups[key], seen | {key})
            elif child.tag in (XSD + "extension", XSD + "restriction") and child.get("base"):
                key = _split(child, child.get("base"))
                if key not in seen and key in self.types:
                    out |= self.attributes(self.types[key], seen | {key})
                out |= self.attributes(child, seen)
            elif child.tag in (XSD + "complexContent", XSD + "simpleContent"):
                out |= self.attributes(child, seen)
        return out

    def _enumeration(self, attribute: etree._Element) -> list[str]:
        values = [e.get("value") for e in attribute.iter(XSD + "enumeration")]
        if not values and attribute.get("type"):
            named = self.simple_types.get(_split(attribute, attribute.get("type")))
            if named is not None:
                values = [e.get("value") for e in named.iter(XSD + "enumeration")]
        return values

    def children(self, node: etree._Element, seen: frozenset[Name] = frozenset()) -> set[Name]:
        """Returns the elements that a type allows as children, without those of the children."""
        out: set[Name] = set()
        for child in node:
            if child.tag == XSD + "element":
                if child.get("ref"):
                    out.add(_split(child, child.get("ref")))
                elif child.get("name"):
                    out.add(
                        (node.getroottree().getroot().get("targetNamespace"), child.get("name"))
                    )
            elif child.tag == XSD + "group" and child.get("ref"):
                key = _split(child, child.get("ref"))
                if key not in seen and key in self.groups:
                    out |= self.children(self.groups[key], seen | {key})
            elif child.tag in (XSD + "extension", XSD + "restriction") and child.get("base"):
                key = _split(child, child.get("base"))
                if key not in seen and key in self.types:
                    out |= self.children(self.types[key], seen | {key})
                out |= self.children(child, seen)
            elif child.tag in (
                XSD + "complexContent",
                XSD + "sequence",
                XSD + "choice",
                XSD + "all",
            ):
                out |= self.children(child, seen)
        return out

    def describe(self, name: Name) -> tuple[dict[str, list[str]], set[Name]]:
        """Returns the attributes (with their enumerations) and children of an element."""
        attributes: dict[str, list[str]] = {}
        children: set[Name] = set()
        for node in self.elements[name]:
            declared = self._declared_type(node)
            if declared is not None:
                attributes |= self.attributes(declared)
                children |= self.children(declared)
        return attributes, children


def load_from_state(types: list[str] | None, limit: int) -> list[tuple[str, bytes]]:
    """Reads the CLML of up to `limit` items of each type, from the state and the raw store."""
    import psycopg

    from scraper.config import Settings
    from utils.blobs import open_raw_store

    settings = Settings.from_env()
    store = open_raw_store(settings.raw_store)
    query = (
        "SELECT path, xml_hash FROM (SELECT path, xml_hash, row_number() OVER"
        " (PARTITION BY type ORDER BY md5(path)) AS n FROM item"
        " WHERE parsed_source = 'clml' AND xml_hash IS NOT NULL"
        " AND (%(types)s::text[] IS NULL OR type = ANY(%(types)s))) AS ranked WHERE n <= %(limit)s"
        " ORDER BY path"
    )
    with psycopg.connect(settings.database_dsn, autocommit=True) as conn:
        conn.read_only = True
        rows = conn.execute(query, {"types": types, "limit": limit}).fetchall()
    return [(path, store.get(digest)) for path, digest in rows]


def load_from_directory(directory: Path, limit: int | None) -> list[tuple[str, bytes]]:
    """Reads the `*.xml` files under a directory."""
    paths = sorted(directory.rglob("*.xml"))[:limit]
    return [(str(p.relative_to(directory)), p.read_bytes()) for p in paths]


class Job(NamedTuple):
    """One thing to add to an instance of an element."""

    document: int  # the index of the sample document that holds the instance
    tag: str  # the element, as `{namespace}name`
    kind: str  # `attribute` or `child`
    thing: str  # the attribute (`name`, or `{namespace}name`), or the child's tag
    value: str  # `SENTINEL`, or a value of the attribute's enumeration
    donor: int | None  # for a child, the document that holds a real instance of it


def find_instances(documents: list[tuple[str, bytes]], wanted: set[str]) -> dict[str, int]:
    """Finds, for each element tag (`{ns}name`) in a wanted namespace, the smallest document."""
    best: dict[str, int] = {}
    for index, (_, xml) in enumerate(documents):
        root = etree.fromstring(xml, etree.XMLParser(huge_tree=True))
        for tag in {e.tag for e in root.iter() if isinstance(e.tag, str)}:
            if etree.QName(tag).namespace in wanted:
                current = best.get(tag)
                if current is None or len(xml) < len(documents[current][1]):
                    best[tag] = index
    return best


_documents: list[tuple[str, bytes]] = []
_roots: dict[int, etree._Element] = {}
_baselines: dict[int, tuple[str, set[str]]] = {}


def _init_worker(documents: list[tuple[str, bytes]]) -> None:
    global _documents
    _documents = documents
    logging.disable(logging.CRITICAL)


def _root(index: int) -> etree._Element:
    """Returns the parsed sample document, which is kept for later jobs; do not alter it."""
    if index not in _roots:
        _roots[index] = etree.fromstring(_documents[index][1], etree.XMLParser(huge_tree=True))
    return _roots[index]


def _convert(root: etree._Element) -> tuple[str, set[str]]:
    drift = Drift()
    legislation = Parser(Source(kind=SourceKind.CLML, url="probe"), drift).parse(
        etree.tostring(root)
    )
    return legislation.model_dump_json(), set(drift.summary())


def _child(job: Job) -> tuple[etree._Element, bool]:
    """Makes the child to add, and says whether it holds the sentinel.

    The child is a copy of a real instance, so that it has the content it needs, with the sentinel
    as its first text. An instance with no text (a reference) gets none.
    """
    if job.donor is None:
        child = etree.Element(job.thing)
        child.text = job.value
        return child, True
    child = copy.deepcopy(next(_root(job.donor).iter(job.thing)))
    child.tail = None
    holder = next((e for e in child.iter() if e.text and e.text.strip()), None)
    if holder is None:
        return child, False
    holder.text = job.value
    return child, True


def _mentions(descriptions: set[str], job: Job) -> bool:
    """Tells whether a drift report is about the thing that was added."""
    name = etree.QName(job.thing).localname
    patterns = (SENTINEL, f"<{name}>", f"attribute {name} on", f"unreadable {name} on")
    return any(p in d for d in descriptions for p in patterns)


def probe(job: Job) -> tuple[Job, str]:
    """Adds one thing to an instance, converts, and classifies what became of it."""
    root = copy.deepcopy(_root(job.document))
    element = next(root.iter(job.tag))
    if job.document not in _baselines:
        try:
            _baselines[job.document] = _convert(root)
        except Exception as error:  # noqa: BLE001
            return job, f"error (the unaltered document: {type(error).__name__})"
    if job.kind == "attribute":
        if job.thing in element.attrib:
            return job, "present"
        element.set(job.thing, job.value)
    else:
        if element.find(job.thing) is not None:
            return job, "present"
        child, has_sentinel = _child(job)
        element.append(child)
    try:
        dump, drift = _convert(root)
    except Exception as error:  # noqa: BLE001
        return job, f"error ({type(error).__name__}: {error})"[:120]
    base_dump, base_drift = _baselines[job.document]
    reported = _mentions(drift - base_drift, job)
    if job.value == SENTINEL:
        if SENTINEL in dump or (job.kind == "child" and not has_sentinel and dump != base_dump):
            return job, "kept"
        return job, "reported" if reported else "DROPPED"
    return job, "enum-drift" if reported else "enum-ok"


def build_jobs(
    schema: Schema, instances: dict[str, int], namespaces: set[str], only: set[str] | None
) -> tuple[list[Job], list[str]]:
    """Lists the probes to run, and the tags of schema elements that have no instance."""
    jobs: list[Job] = []
    absent: list[str] = []
    for namespace, local in sorted(schema.elements, key=lambda n: (n[0] or "", n[1])):
        if namespace not in namespaces or (only and local not in only):
            continue
        tag = f"{{{namespace}}}{local}"
        if tag not in instances:
            absent.append(tag)
            continue
        attributes, children = schema.describe((namespace, local))
        for attribute, values in sorted(attributes.items()):
            for value in [SENTINEL, *values]:
                jobs.append(Job(instances[tag], tag, "attribute", attribute, value, None))
        for child_namespace, child in sorted(children, key=lambda n: (n[0] or "", n[1])):
            if child_namespace not in SKIPPED_CHILD_NAMESPACES:
                child_tag = f"{{{child_namespace}}}{child}" if child_namespace else child
                jobs.append(
                    Job(instances[tag], tag, "child", child_tag, SENTINEL, instances.get(child_tag))
                )
    return list(dict.fromkeys(jobs)), absent


def short(tag: str) -> str:
    """Writes `{namespace}name` as `name`, or `prefix:name` outside the legislation namespace."""
    if not tag.startswith("{"):
        return tag
    qualified = etree.QName(tag)
    for prefix, namespace in NAMESPACES.items():
        if qualified.namespace == namespace:
            return (
                qualified.localname
                if prefix == "legislation"
                else f"{prefix}:{qualified.localname}"
            )
    return "xml:" + qualified.localname if qualified.namespace == XML_NS else tag


def print_results(results: list[tuple[Job, str]], show_all: bool) -> None:
    """Prints the counts, then the results that need a look, grouped by element."""
    counts = Counter(r.split(" ")[0] for _, r in results)
    print("results:", ", ".join(f"{k} {v}" for k, v in sorted(counts.items())))
    shown = {"DROPPED", "error", "enum-drift"} | ({"reported", "kept"} if show_all else set())
    for status in sorted(shown):
        grouped: dict[str, list[str]] = defaultdict(list)
        for job, result in results:
            if result.split(" ")[0] != status:
                continue
            what = f"<{short(job.thing)}>" if job.kind == "child" else f"@{short(job.thing)}"
            if job.value != SENTINEL:
                what += f"={job.value}"
            grouped[short(job.tag)].append(what + (result[5:] if status == "error" else ""))
        if grouped:
            print(f"\n{status}")
            for element, things in sorted(grouped.items()):
                print(f"  {element}: {' '.join(things)}")


def main() -> int:
    """Runs the command line."""
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    parser.add_argument(
        "--schema", type=Path, required=True, help="the directory of fetch_schema.py"
    )
    parser.add_argument("--xml-dir", type=Path, help="read sample documents from this directory")
    parser.add_argument("--types", nargs="+", help="item types to sample from the state")
    parser.add_argument(
        "--limit",
        type=int,
        default=5,
        help="documents per type from the state, or in all from --xml-dir (default 5)",
    )
    parser.add_argument("--elements", nargs="+", help="probe only elements with these names")
    parser.add_argument(
        "--namespaces",
        nargs="+",
        default=["legislation", "metadata"],
        choices=sorted(NAMESPACES),
        help="the namespaces of the elements to probe",
    )
    parser.add_argument("--jobs", type=int, default=min(8, os.cpu_count() or 1))
    parser.add_argument("--json", type=Path, help="write every result to this file")
    parser.add_argument("--all", action="store_true", help="list reported and kept results too")
    args = parser.parse_args()

    schema = Schema(args.schema)
    documents = (
        load_from_directory(args.xml_dir, args.limit)
        if args.xml_dir
        else load_from_state(args.types, args.limit)
    )
    namespaces = {NAMESPACES[n] for n in args.namespaces}
    instances = find_instances(documents, namespaces)
    jobs, absent = build_jobs(schema, instances, namespaces, set(args.elements or []))
    print(
        f"{len(documents)} documents, {len(instances)} element names found, {len(jobs)} probes, "
        f"{len(absent)} schema elements with no instance",
        file=sys.stderr,
    )
    with multiprocessing.Pool(args.jobs, _init_worker, (documents,)) as pool:
        results = pool.map(probe, jobs, chunksize=8)
    print_results(results, args.all)
    if args.json:
        rows = [
            {
                "document": documents[job.document][0],
                "element": job.tag,
                "kind": job.kind,
                "thing": job.thing,
                "value": job.value,
                "result": result,
            }
            for job, result in results
        ]
        args.json.write_text(json.dumps(rows, indent=1))
    return 0


if __name__ == "__main__":
    sys.exit(main())
