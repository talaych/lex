"""Helpers for reading CLML elements, attributes and values.

The namespace prefixes, the functions for walking elements, and the functions that read dates,
extents and flags are shared by every converter in `model.clml`. A value that cannot be read is
reported to a `Drift` and read as absent, so that conversion carries on.
"""

from __future__ import annotations

import datetime as dt
import re
from collections.abc import Callable, Collection, Iterator, Mapping
from typing import Any, TypeVar

from lxml import etree
from lxml.etree import _Element
from pydantic import BaseModel

from model.clml.drift import Drift
from model.extent import Extent

LEGISLATION = "{http://www.legislation.gov.uk/namespaces/legislation}"
UKM = "{http://www.legislation.gov.uk/namespaces/metadata}"
DC = "{http://purl.org/dc/elements/1.1/}"
DCT = "{http://purl.org/dc/terms/}"
ATOM = "{http://www.w3.org/2005/Atom}"

_ISO_DATE = re.compile(r"\d{4}-\d{2}-\d{2}")
_T = TypeVar("_T")
_N = TypeVar("_N", bound=BaseModel)


# ---- Elements -------------------------------------------------------------------------------


def local(element: _Element) -> str:
    """Returns the name of an element without its namespace."""
    return etree.QName(element).localname


def children(element: _Element) -> Iterator[_Element]:
    """Returns the child elements of an element, without comments and processing instructions."""
    return (c for c in element if isinstance(c.tag, str))


def attrs(element: _Element) -> dict[str, str]:
    """Returns the attributes of an element by local name.

    The namespace prefix is dropped, so `xml:lang` becomes `lang` and `fo:color` becomes `color`.
    """
    return {k.rpartition("}")[2]: v for k, v in element.attrib.items()}


def find_first(parent: _Element, namespace: str, names: Collection[str]) -> _Element | None:
    """Returns the first child of `parent` that has one of `names` in `namespace`, or None.

    Args:
        parent: The element to search.
        namespace: The namespace in Clark notation, such as `LEGISLATION`.
        names: The local names to look for. They are tried in order, so the first name that has
            a child decides the result.
    """
    for name in names:
        if (found := parent.find(namespace + name)) is not None:
            return found
    return None


def element_text(element: _Element) -> str | None:
    """Returns the text directly inside an element, stripped, or None if there is none."""
    return (element.text or "").strip() or None


def child_text(parent: _Element, tag: str) -> str | None:
    """Returns the stripped text of a child element, or None if it is absent or empty.

    Args:
        parent: The element that holds the child.
        tag: The child's qualified name, such as `DC + "title"`.
    """
    child = parent.find(tag)
    return None if child is None else element_text(child)


def check_attributes(element: _Element, known: Collection[str], drift: Drift) -> None:
    """Reports to drift each attribute of an element that is not known.

    Args:
        element: The element to check.
        known: The local names of the attributes that the caller reads or deliberately leaves
            out.
        drift: The collector that receives the unknown attributes.
    """
    for name in attrs(element):
        if name not in known:
            drift.unknown_attribute(local(element), name)


def check_children(element: _Element, known: Collection[str], drift: Drift) -> None:
    """Reports to drift each child element of an element that is not known.

    Args:
        element: The element to check.
        known: The local names of the children that the caller reads or deliberately leaves out.
        drift: The collector that receives the unknown children.
    """
    for child in children(element):
        if local(child) not in known:
            drift.unknown_element(local(child), local(element))


def last_segment(uri: str | None) -> str:
    """Returns the last path segment of a URI, or an empty string if there is no URI."""
    return (uri or "").rstrip("/").rsplit("/", 1)[-1]


# ---- Values ---------------------------------------------------------------------------------


def parse_value(
    convert: Callable[[str], _T], raw: str | None, tag: str, attribute: str, drift: Drift
) -> _T | None:
    """Converts a raw attribute or text value, reporting a value that cannot be converted.

    Args:
        convert: The conversion. It signals an unreadable value by raising `ValueError`.
        raw: The text to convert.
        tag: The name of the element that held the value, for the drift report.
        attribute: The name of the attribute that held the value (`text` for element text), for
            the drift report.
        drift: The collector that receives the unreadable value.

    Returns:
        The converted value, or None if `raw` is missing or blank, or `convert` rejected it. Only
        a rejected value is reported.
    """
    if raw is None or not raw.strip():
        return None
    try:
        return convert(raw)
    except ValueError:
        drift.bad_value(tag, attribute, raw)
        return None


def _iso_date(raw: str) -> dt.date:
    """Returns the date at the start of `raw`, ignoring any XML Schema zone suffix."""
    match = _ISO_DATE.match(raw.strip())
    if match is None:
        raise ValueError(raw)
    return dt.date.fromisoformat(match.group())


def parse_date(raw: str | None, tag: str, attribute: str, drift: Drift) -> dt.date | None:
    """Reads an ISO date (`YYYY-MM-DD`), as `parse_value` does.

    A zone suffix after the date is ignored. Returns None if the value is missing or unreadable;
    an unreadable value is reported to drift.
    """
    return parse_value(_iso_date, raw, tag, attribute, drift)


def parse_extent(raw: str | None, tag: str, attribute: str, drift: Drift) -> Extent | None:
    """Reads an extent such as `E+W+S`.

    Each token that is not a region is reported to drift and left out of the result. Returns None
    if `raw` is missing or empty.
    """
    if not raw:
        return None
    return Extent.parse(raw, on_unrecognised=lambda t: drift.bad_value(tag, attribute, t))


def flag(raw: str | None, tag: str, attribute: str, drift: Drift) -> bool:
    """Reads a `true` or `false` attribute.

    Returns False if the attribute is absent. Any value other than `true` or `false` is reported
    to drift and read as False.
    """
    if raw is not None and raw not in ("true", "false"):
        drift.bad_value(tag, attribute, raw)
    return raw == "true"


# ---- Nodes ----------------------------------------------------------------------------------


def build_node(
    cls: type[_N],
    element: _Element,
    drift: Drift,
    mapping: Mapping[str, str],
    *,
    read: Collection[str] = (),
    keep_rest: bool = False,
    **fields: Any,
) -> _N:
    """Builds a model node from the attributes of an element.

    Args:
        cls: The model class to build.
        element: The element whose attributes are read.
        drift: The collector that receives attributes that are not accounted for.
        mapping: The field that takes each attribute, by attribute name. When two attributes map
            to the same field, the second is used only if the first is absent or empty.
        read: Attributes that the caller reads itself, so they are neither collected nor
            reported.
        keep_rest: If true, the attributes not in `mapping` or `read` are collected in the
            node's `attrs` field. Otherwise they are reported to drift.
        **fields: The remaining fields of the node, passed to `cls` as they are.

    Returns:
        The new node.
    """
    rest = attrs(element)
    values: dict[str, Any] = {}
    for name, field in mapping.items():
        values[field] = values.get(field) or rest.pop(name, None)
    for name in read:
        rest.pop(name, None)
    if keep_rest:
        fields["attrs"] = rest
    node = cls(**values, **fields)
    if not keep_rest:
        for name in rest:
            drift.unknown_attribute(local(element), name)
    return node
