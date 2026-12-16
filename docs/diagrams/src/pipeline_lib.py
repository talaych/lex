"""Drawing helpers for the pipeline diagram: boxes, stages, store lanes, arrows, numbered notes, legend.

Text is left-aligned and wrapped to the box width with DejaVu font metrics. A backtick pair marks
a command or name, which is set in a fixed-width font. A section sign marks a space that must not
wrap. Every function draws into module-level lists, so a generator script is one run: build the
diagram, then call finish().
"""
from xml.sax.saxutils import escape
from PIL import ImageFont

FD = '/usr/share/fonts/truetype/dejavu/'
FILES = {'r': 'DejaVuSans.ttf', 'b': 'DejaVuSans-Bold.ttf', 'm': 'DejaVuSansMono.ttf'}
MONO = 'DejaVu Sans Mono, monospace'
PAD = 10
LANE_H, SB_H = 84, 66
shapes, texts = [], []
_fonts = {}


def tw(s, size, kind='r'):
    """Width of a plain string in the given font kind (r, b or m)."""
    k = (kind, size)
    if k not in _fonts:
        _fonts[k] = ImageFont.truetype(FD + FILES[kind], int(round(size * 10)))
    return _fonts[k].getlength(s) / 10


# ---------------------------------------------------------------- text engine
def tokens(p):
    toks, carry = [], False
    for i, seg in enumerate(p.split('`')):
        mono = i % 2 == 1
        if seg == '':
            continue
        lead = seg.startswith(' ')
        words = [w.replace('\x00', ' ') for w in seg.replace('\u00a7', '\x00').split()]
        if not words:
            carry = True
            continue
        for j, w in enumerate(words):
            sb = (carry or lead) if j == 0 else True
            if not toks:
                sb = False
            toks.append((w, mono, sb))
        carry = seg.endswith(' ')
    return toks


def wrap(p, width, size, bold=False):
    kind = 'b' if bold else 'r'
    lines, cur, curw = [], [], 0.0
    for (w, mono, sb) in tokens(p):
        ww = tw(w, size - 1, 'm') if mono else tw(w, size, kind)
        if cur:
            sp = 0.0
            if sb:
                sp = tw(' ', size - 1, 'm') if (cur[-1][1] and mono) else tw(' ', size, kind)
            if curw + sp + ww > width:
                lines.append(cur)
                cur, curw = [(w, mono, False)], ww
            else:
                cur.append((w, mono, sb))
                curw += sp + ww
        else:
            cur, curw = [(w, mono, False)], ww
    if cur:
        lines.append(cur)
    return lines


def _chunks(toks):
    ch, prev = [], None
    for i, (w, mono, sb) in enumerate(toks):
        sp = ' ' if (sb and i > 0) else ''
        if prev is not None and prev and mono:
            ch[-1][1] += sp + w
        elif mono:
            if sp:
                if ch and not ch[-1][0]:
                    ch[-1][1] += sp
                else:
                    ch.append([False, sp])
            ch.append([True, w])
        else:
            if ch and not ch[-1][0]:
                ch[-1][1] += sp + w
            else:
                ch.append([False, sp + w])
        prev = mono
    return ch


def _emit(x, y, toks, size, bold=False):
    parts, has = [], False
    for mono, s in _chunks(toks):
        if mono:
            has = True
            parts.append(f'<tspan font-family="{MONO}" font-size="{size - 1:g}">{escape(s)}</tspan>')
        else:
            parts.append(escape(s))
    b = ' font-weight="bold"' if bold else ''
    sp = ' xml:space="preserve"' if has else ''
    texts.append(f'<text x="{x:g}" y="{y:g}" font-size="{size:g}"{b}{sp}>{"".join(parts)}</text>')


def text(x, y, s, size=11, bold=False):
    """One line of left-aligned text (backticks mark commands)."""
    _emit(x, y, tokens(s), size, bold)


def width_of(s, size=11, bold=False):
    """Width of one marked-up line."""
    return sum(tw(w + ' ', size - 1, 'm') if m else tw(w + ' ', size, 'b' if bold else 'r')
               for w, m, _ in tokens(s))


def layout(paras, width, size=11, step=15, gap=5, bold=False):
    """Wraps paragraphs. Returns ([(dy, toks)], last_dy): baselines relative to the first line."""
    out, dy, first = [], 0.0, True
    for p in paras:
        if not first:
            dy += gap
        for k, l in enumerate(wrap(p, width, size, bold)):
            if not (first and k == 0):
                dy += step
            out.append((dy, l))
            first = False
    return out, dy


def draw(x, y, items, size=11):
    for dy, l in items:
        _emit(x, y + dy, l, size)


# ---------------------------------------------------------------- shapes
def rect(x, y, w, h, sw=1.5):
    shapes.append(f'<rect x="{x:g}" y="{y:g}" width="{w:g}" height="{h:g}" stroke-width="{sw}"/>')


def path(d, sw=1.5, start=False, end=False):
    m = ''
    if start:
        m += ' marker-start="url(#arrow)"'
    if end:
        m += ' marker-end="url(#arrow)"'
    shapes.append(f'<path d="{d}" stroke-width="{sw}"{m}/>')


def box_need(w, title, paras, label=None, tsize=13, step=15, gap=5):
    ty = 22 if tsize >= 13 else 20
    if label:
        ty += 20
    by = ty + (21 if tsize >= 13 else 19)
    items, last = layout(paras, w - 2 * PAD, 11, step, gap)
    return by + last + 14


def box(x, y, w, title, paras, h=None, label=None, tsize=13, sw=1.5, step=15, gap=5):
    """Outlined box with a bold title and left-aligned wrapped paragraphs. Returns its height."""
    need = box_need(w, title, paras, label, tsize, step, gap)
    h = max(need, h or 0)
    rect(x, y, w, h, sw)
    ty = 22 if tsize >= 13 else 20
    if label:
        text(x + PAD, y + 20, label, 11, True)
        ty += 20
    text(x + PAD, y + ty, title, tsize, True)
    by = ty + (21 if tsize >= 13 else 19)
    items, last = layout(paras, w - 2 * PAD, 11, step, gap)
    draw(x + PAD, y + by, items)
    return h


def lane(y, title, subs, x=20, w=1725):
    """A store lane: a thin outlined band with the store's name and role at the left."""
    rect(x, y, w, LANE_H, 1)
    text(30, y + 24, title, 12, True)
    for i, s in enumerate(subs):
        assert width_of(s, 10.5) < 238, s
        text(30, y + 42 + 14 * i, s, 10.5)


def sbox(sx, ly, para, mode, w=196):
    """Small box in a lane under the stage whose left edge is sx. mode: w (write), r (read) or rw."""
    bx, by = sx + 34, ly + (LANE_H - SB_H) // 2
    rect(bx, by, w, SB_H, 1.5)
    items, last = layout([para], w - 2 * PAD, 11, 14, 0)
    assert len(items) <= 4, (len(items), para)
    draw(bx + PAD, by + (SB_H - last) / 2 + 4, items)
    ay, lx = ly + LANE_H // 2, sx + 10
    if mode == 'w':
        path(f'M{lx},{ay} H{bx}', end=True)
    elif mode == 'rw':
        path(f'M{lx},{ay} H{bx}', start=True, end=True)
    else:
        path(f'M{bx},{ay} H{lx}', end=True)


def stage_lanes(sx, sbot, lane_ys, items):
    """Drop line from a stage to its deepest lane, with a small box in each lane it uses.

    items: list of (lane index, text, mode) with an optional box width. lane_ys: the y of each lane.
    """
    deepest = max(it[0] for it in items)
    path(f'M{sx + 10},{sbot} V{lane_ys[deepest] + LANE_H // 2}')
    for it in items:
        sbox(sx, lane_ys[it[0]], it[1], it[2], *it[3:])


def label_at(x, y, s, size=10):
    """Small text centred on x."""
    text(x - width_of(s, size) / 2, y, s, size)


# ---------------------------------------------------------------- header
def notes_box(x, y, w, notes, title='Notes', min_h=0):
    """Numbered notes ("1." "2." ...) with a hanging indent. Returns the box height."""
    ind = 18 if len(notes) < 10 else 24
    laid = []
    dy = 40
    for n, note in enumerate(notes, 1):
        items, last = layout([note], w - 2 * PAD - ind, 11, 15, 0)
        laid.append((n, dy, items))
        dy += last + 15 + 4
    h = max(dy + 2, min_h)
    rect(x, y, w, h, 1)
    text(x + PAD, y + 20, title, 12, True)
    for n, ody, items in laid:
        text(x + PAD, y + ody, f'{n}.', 11)
        draw(x + PAD + ind, y + ody, items)
    return h


LEGEND_LABELS = {
    'stage': 'Automated stage',
    'external': 'External source or service (not ours)',
    'rw': 'Read and write. In a store lane one head at the store = write, one head at the stage line = read',
    'flow': 'Data flow between components',
}


def legend_box(x, y, w, kinds, min_h=0):
    """Legend with only the given line styles. Returns the box height."""
    h = max(36 + 19 * len(kinds) + 4, min_h)
    rect(x, y, w, h, 1)
    text(x + PAD, y + 20, 'Legend', 12, True)
    for i, k in enumerate(kinds):
        yy = y + 41 + 19 * i
        if k == 'stage':
            rect(x + PAD, yy - 10, 34, 12, 1.5)
        elif k == 'external':
            rect(x + PAD, yy - 10, 34, 12, 3)
        elif k == 'rw':
            path(f'M{x + PAD},{yy - 4} H{x + PAD + 34}', start=True, end=True)
        elif k == 'flow':
            path(f'M{x + PAD},{yy - 4} H{x + PAD + 34}', end=True)
        assert width_of(LEGEND_LABELS[k]) < w - 70, k
        text(x + PAD + 46, yy, LEGEND_LABELS[k])
    return h


def header(width, title, subtitle, notes, legend_kinds, legend_w=640):
    """Title, Notes box (left) and Legend (right). Returns the y below them."""
    text(30, 34, title, 18, True)
    text(30, 54, subtitle, 12)
    nw = width - 30 - 30 - legend_w - 20
    lh_min = 36 + 19 * len(legend_kinds) + 4
    nh = notes_box(30, 72, nw, notes, min_h=lh_min)
    legend_box(30 + nw + 20, 72, legend_w, legend_kinds, min_h=nh)
    return 72 + nh


# ---------------------------------------------------------------- output
def finish(out_path, width, height, title, desc):
    svg = f'''<svg xmlns="http://www.w3.org/2000/svg" width="{width}" height="{height:g}" viewBox="0 0 {width} {height:g}" font-family="DejaVu Sans, Arial, Helvetica, sans-serif" font-size="13">
  <title>{escape(title)}</title>
  <desc>{escape(desc)}</desc>
  <defs>
    <marker id="arrow" markerWidth="10" markerHeight="10" refX="8" refY="5" orient="auto-start-reverse" markerUnits="userSpaceOnUse">
      <path d="M2,1.5 L8,5 L2,8.5" fill="none" stroke="#000" stroke-width="1.4" stroke-linecap="butt"/>
    </marker>
  </defs>
  <rect x="0" y="0" width="100%" height="100%" fill="#fff"/>
  <g fill="none" stroke="#000">
{chr(10).join('    ' + s for s in shapes)}
  </g>
  <g fill="#000" stroke="none">
{chr(10).join('    ' + s for s in texts)}
  </g>
</svg>
'''
    with open(out_path, 'w') as f:
        f.write(svg)
