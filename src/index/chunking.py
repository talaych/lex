"""Splitting the text of a record into chunks that fit the input of the embedding model.

A unit of text is the content of a provision: its own blocks and its child provisions. `chunks`
cuts it at sub-provision boundaries into lines, packed in order into chunks of at most a budget
of tokens. A single block or table that is over the budget is cut at line ends, and a line that
is over it at word ends. Tokens are counted with the tokeniser that the caller passes, which is
the embedding model's own.
"""

from __future__ import annotations

from index.tokens import Tokeniser
from model.provision import Content, Provision
from model.render.text import content_lines, to_lines
from model.render.text import header as provision_header

# Tokens kept free in a record beyond the count of its lines, for the line breaks between them.
_MARGIN = 16

# The share of its token limit that a line is cut to when it is cut by characters. The characters
# per token of the line is only an estimate, so the cut leaves some room.
_CUT_SHARE = 0.9


def budget(tokeniser: Tokeniser, max_tokens: int, *prefix: str) -> int:
    """Returns the tokens that the body of a record may have, given the lines that precede it.

    Args:
        tokeniser: Counts the tokens of a text.
        max_tokens: The most tokens a record may have.
        *prefix: The lines of the record before the body, such as the breadcrumb and the header.
            Each is counted with its line break.

    Returns:
        The budget for `chunks`, at least 1.
    """
    overhead = sum(tokeniser.count(line) for line in prefix) + len(prefix)
    return max(max_tokens - overhead - _MARGIN, 1)


def chunks(items: list[Content], limit: int, tokeniser: Tokeniser) -> list[list[str]]:
    """Cuts the content of a unit into chunks of lines, each within the budget.

    Args:
        items: The blocks and child provisions of the unit, in order.
        limit: The most tokens a chunk may have.
        tokeniser: Counts the tokens of a text.

    Returns:
        The chunks in order, each a list of lines.
    """
    return pack(pieces(items, limit, tokeniser), limit, tokeniser)


def size(lines: list[str], tokeniser: Tokeniser) -> int:
    """Returns the tokens of lines, counting each line break as one."""
    return sum(tokeniser.count(line) + 1 for line in lines)


def pieces(items: list[Content], limit: int, tokeniser: Tokeniser) -> list[list[str]]:
    """Cuts the content of a unit into pieces that can be packed into chunks.

    A piece is a run of own blocks or a whole child provision, and a child that is over the
    budget is cut again into its own pieces.
    """
    found: list[list[str]] = []
    run: list[Content] = []
    for item in items:
        if isinstance(item, Provision):
            if run:
                found.append(content_lines(run))
                run = []
            found.extend(_child_pieces(item, limit, tokeniser))
        else:
            run.append(item)
    if run:
        found.append(content_lines(run))
    return [piece for piece in found if piece]


def _child_pieces(provision: Provision, limit: int, tokeniser: Tokeniser) -> list[list[str]]:
    lines = to_lines(provision)
    if size(lines, tokeniser) <= limit:
        return [lines]
    found: list[list[str]] = []
    head = provision_header(provision)
    if head:
        found.append([head])
    found.extend(pieces(provision.content, limit, tokeniser))
    for variant in provision.concurrent:
        found.extend(_child_pieces(variant, limit, tokeniser))
    return found


def pack(found: list[list[str]], limit: int, tokeniser: Tokeniser) -> list[list[str]]:
    """Packs pieces in order into chunks of at most `limit` tokens.

    A piece that is over the budget on its own is cut at line ends, and a line that is over it
    is cut at word ends.
    """
    packed: list[list[str]] = []
    current: list[str] = []
    used = 0
    for piece in found:
        for part in fit(piece, limit, tokeniser):
            tokens = size(part, tokeniser)
            if current and used + tokens > limit:
                packed.append(current)
                current, used = [], 0
            current.extend(part)
            used += tokens
    if current:
        packed.append(current)
    return packed


def fit(piece: list[str], limit: int, tokeniser: Tokeniser) -> list[list[str]]:
    """Cuts a piece into parts that are each within the budget."""
    if size(piece, tokeniser) <= limit:
        return [piece]
    parts: list[list[str]] = []
    current: list[str] = []
    used = 0
    for line in piece:
        for fragment in words(line, limit, tokeniser):
            tokens = tokeniser.count(fragment) + 1
            if current and used + tokens > limit:
                parts.append(current)
                current, used = [], 0
            current.append(fragment)
            used += tokens
    if current:
        parts.append(current)
    return parts


def words(line: str, limit: int, tokeniser: Tokeniser) -> list[str]:
    """Returns the line, or pieces of it within the budget, cut at spaces."""
    tokens = tokeniser.count(line)
    if tokens + 1 <= limit:
        return [line]
    # Cut by characters, from how many characters a token is on this line, with room to spare.
    reach = max(int(limit * len(line) / tokens * _CUT_SHARE), 1)
    fragments: list[str] = []
    current: list[str] = []
    used = 0
    for word in line.split(" "):
        while len(word) > reach:
            if current:
                fragments.append(" ".join(current))
                current, used = [], 0
            fragments.append(word[:reach])
            word = word[reach:]
        if current and used + len(word) + 1 > reach:
            fragments.append(" ".join(current))
            current, used = [], 0
        current.append(word)
        used += len(word) + 1
    if current:
        fragments.append(" ".join(current))
    return fragments
