"""Original raster art the theme files state in numbers, drawn at build time: small vector shapes, antialiased
over sub-rows, written as 8-bit RGBA PNGs. No Apple assets or reference pixels; every shape is drawn here."""
import functools
import math
import operator
import re
import struct
import zlib
from fontTools.pens.svgPathPen import SVGPathPen
from fontTools.pens.transformPen import TransformPen
from fontTools.ttLib import TTFont
from build import ROOT, need
from ipod import inc

SUB = 8  # sub-rows per pixel; columns are exact within a sub-row


def _arc(p0, rx, ry, phi, large, sweep, p1, steps=48):
    """SVG's endpoint arc as points after p0."""
    c, s = math.cos(math.radians(phi)), math.sin(math.radians(phi))
    dx, dy = (p0[0] - p1[0]) / 2, (p0[1] - p1[1]) / 2
    x1, y1 = c * dx + s * dy, -s * dx + c * dy
    k = x1**2 / rx**2 + y1**2 / ry**2
    if k > 1:
        rx, ry = rx * math.sqrt(k), ry * math.sqrt(k)
    num = max(0, rx**2 * ry**2 - rx**2 * y1**2 - ry**2 * x1**2)
    f = math.sqrt(num / (rx**2 * y1**2 + ry**2 * x1**2)) * (1 if large != sweep else -1)
    cx1, cy1 = f * rx * y1 / ry, -f * ry * x1 / rx
    cx, cy = c * cx1 - s * cy1 + (p0[0] + p1[0]) / 2, s * cx1 + c * cy1 + (p0[1] + p1[1]) / 2
    a0 = math.atan2((y1 - cy1) / ry, (x1 - cx1) / rx)
    a1 = math.atan2((-y1 - cy1) / ry, (-x1 - cx1) / rx)
    d = a1 - a0
    if sweep and d < 0:
        d += 2 * math.pi
    elif not sweep and d > 0:
        d -= 2 * math.pi
    out = []
    for i in range(1, steps + 1):
        a = a0 + d * i / steps
        x, y = rx * math.cos(a), ry * math.sin(a)
        out.append((c * x - s * y + cx, s * x + c * y + cy))
    return out


def path(d):
    """An SVG path's d (M L H V C Q A Z, absolute or relative, an M's further pairs lines) as closed polylines."""
    tokens = re.findall(r'[MLHVCQAZmlhvcqaz]|-?[0-9]*\.?[0-9]+', d)
    polys, pts, i, cmd = [], [], 0, None
    cur = (0.0, 0.0)

    def num():
        nonlocal i
        i += 1
        return float(tokens[i - 1])

    def at(rel):  # the next pair, from the current point in a lower-case command
        x, y = num(), num()
        return (cur[0] + x, cur[1] + y) if rel else (x, y)
    while i < len(tokens):
        if tokens[i].isalpha():
            cmd = tokens[i]
            i += 1
        cmd = need(cmd, 'SVG path data before its first command')
        rel, op = cmd.islower(), cmd.upper()
        if op == 'Z':
            polys.append(pts)
            cur, pts = pts[0], []
            continue
        if op == 'M':
            cur = at(rel)
            pts = [cur]
            cmd = 'l' if rel else 'L'
        elif op == 'L':
            cur = at(rel)
            pts.append(cur)
        elif op == 'H':
            cur = (num() + (cur[0] if rel else 0), cur[1])
            pts.append(cur)
        elif op == 'V':
            cur = (cur[0], num() + (cur[1] if rel else 0))
            pts.append(cur)
        elif op in 'CQ':
            ctrl = [cur, *(at(rel) for _ in range(3 if op == 'C' else 2))]
            n = len(ctrl) - 1
            for k in range(1, 25):
                t = k / 24
                weights = [math.comb(n, m) * (1 - t)**(n - m) * t**m for m in range(n + 1)]
                pts.append(tuple(sum(w * p[a] for w, p in zip(weights, ctrl)) for a in (0, 1)))
            cur = pts[-1]
        elif op == 'A':
            rx, ry, phi, large, sweep = num(), num(), num(), num(), num()
            end = at(rel)
            pts += _arc(cur, rx, ry, phi, large, sweep, end)
            cur = pts[-1]
    return polys + ([pts] if pts else [])


def stroke(polys, width, closed=True):
    """Polylines' stroke, round joined and capped, as polygons a union fills."""
    r, out = width / 2, []
    circle = lambda x, y: [(x + r * math.cos(a * math.pi / 8), y + r * math.sin(a * math.pi / 8)) for a in range(16)]
    for poly in polys:
        if not closed:
            out.append(circle(*poly[0]))
        for (x0, y0), (x1, y1) in zip(poly, poly[1:] + (poly[:1] if closed else [])):
            n = math.hypot(x1 - x0, y1 - y0)
            if n:
                nx, ny = (y1 - y0) / n * r, (x0 - x1) / n * r
                out.append([(x0 + nx, y0 + ny), (x1 + nx, y1 + ny), (x1 - nx, y1 - ny), (x0 - nx, y0 - ny)])
            out.append(circle(x1, y1))
    return out


def coverage(polys, box):
    """Each pixel's covered fraction of box (x, y, w, h), the polygons' union, each polygon even-odd."""
    x0, y0, w, h = box
    cov = [0.0] * (w * h)
    # each polygon's rows and edges, once: a sub-row reads only the polygons it crosses (a stroke is hundreds of small ones)
    edged = [(min(y for _, y in poly), max(y for _, y in poly), list(zip(poly, poly[1:] + poly[:1]))) for poly in polys]
    for sub in range(h * SUB):
        y = y0 + (sub + 0.5) / SUB
        spans = []
        for top, foot, edges in edged:
            if top <= y < foot:
                xs = sorted(ax + (y - ay) * (bx - ax) / (by - ay) for (ax, ay), (bx, by) in edges if (ay <= y) != (by <= y))
                spans += zip(xs[::2], xs[1::2])
        spans.sort()
        row, end = sub // SUB * w, None
        for a, b in spans:
            if end is not None and a < end:
                a = end
            if end is None or b > end:
                end = b
            a, b = max(a - x0, 0), min(b - x0, w)
            if a >= b:  # inside the union so far
                continue
            first, last = int(a), math.ceil(b) - 1  # the span's end pixels, in part; each pixel between takes 1 / SUB
            cov[row + first] += (min(b, first + 1) - a) / SUB
            if last > first:
                cov[row + last] += (b - last) / SUB
                cov[row + first + 1:row + last] = [c + 1 / SUB for c in cov[row + first + 1:row + last]]
    return cov


def laid(w, h, layers):
    """RGBA bytes: layers (coverage per pixel, paint(x, y) -> (0xRRGGBB, alpha 0 to 1)) source-over, straight alpha."""
    px = [(0.0, 0.0, 0.0, 0.0)] * (w * h)
    for cov, paint in layers:
        for i, c in enumerate(cov):
            if c:
                rgb, a = paint(i % w + 0.5, i // w + 0.5)
                a *= min(c, 1)
                if not a:
                    continue
                r, g, b, d = px[i]
                out = a + d * (1 - a)
                px[i] = (*((v * d * (1 - a) + (rgb >> s & 255) * a) / out for v, s in ((r, 16), (g, 8), (b, 0))), out)
    return b''.join(bytes((round(r), round(g), round(b), round(a * 255))) for r, g, b, a in px)


def compose(box, layers):
    """box's RGBA bytes: layers (polygons, paint(x, y) -> (0xRRGGBB, alpha 0 to 1)[, clip polygons]) source-over,
    straight alpha."""
    x0, y0, w, h = box
    def layer(polys, paint, *clip):
        cov = coverage(polys, box)
        if clip:
            cov = [a * b for a, b in zip(cov, coverage(clip[0], box))]
        return cov, lambda x, y: paint(x0 + x, y0 + y)
    return laid(w, h, [layer(*l) for l in layers])


def png(w, h, rgba):
    def chunk(tag, data):
        return struct.pack('>I', len(data)) + tag + data + struct.pack('>I', zlib.crc32(tag + data))
    rows = b''.join(b'\0' + rgba[y * 4 * w:(y + 1) * 4 * w] for y in range(h))
    return b'\x89PNG\r\n\x1a\n' + chunk(b'IHDR', struct.pack('>IIBBBBB', w, h, 8, 6, 0, 0, 0)) + chunk(b'IDAT', zlib.compress(rows, 9)) + chunk(b'IEND', b'')


PANE_ICONS = {
    'note': 'M254 82.5 317 71.5V156A16 12.5 -12 1 1 308.5 145.5V101L262 109.5V165A17 12.5 -12 1 1 254 153.5Z',
    'folder': 'M230 92q0-6 6-6h24l8 9h43q6 0 6 6v60q0 6-6 6h-75q-6 0-6-6Z',
    'stack': 'M246 94h60v60h-60ZM228 104l14-4v48l-14-4ZM324 104l-14-4v48l14-4Z',
    'game': 'M251 96h44c16 0 25 15 27 35 2 17-3 28-11 28-7 0-11-6-16-13-3-4-6-6-11-6h-22c-5 0-8 2-11 6-5 7-9 13-16 13-8 0-13-11-11-28 2-20 11-35 27-35Z'
            'M243 109v9h-9v8h9v9h8v-9h9v-8h-9v-9ZM296 108a6 6 0 1 0 .01 0ZM284 120a6 6 0 1 0 .01 0Z',
    'gear': 'M313.7 140.8L309.6 148.4L296.3 147.3L291.3 151.4L289.8 164.7L281.6 167.2L273.0 157.0L266.6 156.4L256.2 164.7L248.6 160.6L249.7 147.3'
            'L245.6 142.3L232.3 140.8L229.8 132.6L240.0 124.0L240.6 117.6L232.3 107.2L236.4 99.6L249.7 100.7L254.7 96.6L256.2 83.3L264.4 80.8L273.0 91.0'
            'L279.4 91.6L289.8 83.3L297.4 87.4L296.3 100.7L300.4 105.7L313.7 107.2L316.2 115.4L306.0 124.0L305.4 130.4ZM273 108a16 16 0 1 0 .01 0Z'}
PANE_CENTRE, PANE_FIT = (278, 124), 92
ICON_BOX = (230, 76, 96, 96)  # the icons' image in the drawing's coordinates: home.pane.icon_x, icon_y place it
def icon(d, rgb):
    """A pane icon's RGBA bytes: its subpaths even-odd, fitted to the icon's box, flat in rgb (the flat look's)."""
    polys = path(d)
    xs, ys = [p[0] for poly in polys for p in poly], [p[1] for poly in polys for p in poly]
    k = min(PANE_FIT / (max(xs) - min(xs)), PANE_FIT / (max(ys) - min(ys)))
    cx, cy = (max(xs) + min(xs)) / 2, (max(ys) + min(ys)) / 2
    placed = [[(PANE_CENTRE[0] + k * (p[0] - cx), PANE_CENTRE[1] + k * (p[1] - cy)) for p in poly] for poly in polys]
    # one even-odd polygon: each subpath joined from the first's start and back, those seams crossed twice
    whole = [q for poly in placed for q in (*poly, poly[0], placed[0][0])]
    return compose(ICON_BOX, [([whole], lambda x, y: (rgb, 1))])


NOTE_BOX = (222, 66, 100, 115)  # the drawing's viewBox


# The volume's speakers and the slider pages' suns, their boxes the image; drawn on the bar and page in these colours.
SPEAKER = 'M0 4.5h3.5L9 .5v13L3.5 9.5H0Z'
SPEAKER_ARCS = ('M12 4.5a3.5 3.5 0 0 1 0 5', 'M14.5 2.5a7 7 0 0 1 0 9', 'M17 .8a10 10 0 0 1 0 12.4')
def speaker(loud, rgb):
    """The speaker, with its three arcs when loud."""
    w = 22 if loud else 12
    arcs = [q for d in SPEAKER_ARCS for q in stroke(path(d), 1.5, closed=False)] if loud else []
    return png(w, 14, compose((0, 0, w, 14), [(path(SPEAKER) + arcs, lambda x, y: (rgb, 1))]))


@functools.cache
def numeral_font():
    """The clock face's numerals' face, Liberation Sans Bold (bold.ttf's source), opened once a build."""
    return TTFont(ROOT/'assets/fonts/LiberationSans-Bold.ttf', lazy=True)
def circle(cx, cy, r):
    return f'M{cx - r} {cy}A{r} {r} 0 1 1 {cx + r} {cy}A{r} {r} 0 1 1 {cx - r} {cy}Z'
def rounded_path(x, y, w, h, r):
    return (f'M{x + r} {y}H{x + w - r}A{r} {r} 0 0 1 {x + w} {y + r}V{y + h - r}A{r} {r} 0 0 1 {x + w - r} {y + h}'
            f'H{x + r}A{r} {r} 0 0 1 {x} {y + h - r}V{y + r}A{r} {r} 0 0 1 {x + r} {y}Z')
CLOCK_PX = 110
def faded(size, layers, opacity):
    """layers composed on a size px square, a PNG on clear, at opacity."""
    mark = bytearray(compose((0, 0, size, size), layers))
    mark[3::4] = bytes(round(a * opacity) for a in mark[3::4])
    return png(size, size, bytes(mark))


# A coverage table per radius of the round boxes the painter draws a row at a time (navigation.c paint_round_rows): their
# corners' pixels take the row's colour at this alpha, so they stay the scheme's.
CORNERS = (2, 3, 5, 6, 7, 8, 9, 10, 11, 12, 13, 14, 17, 18, 26, 27)
def corner_cover(r):
    """A radius r corner's coverage out of 255, r rows of r pixels, the outermost first."""
    n = 16
    inside = lambda x, y: sum(math.hypot(r - x - (i + .5) / n, r - y - (j + .5) / n) <= r for i in range(n) for j in range(n))
    return bytes(round(inside(x, y) * 255 / n ** 2) for y in range(r) for x in range(r))
def corner_table():
    """The tables as a C initialiser, by radius."""
    rows = (f'[{r}] = (const unsigned char[]){{ {",".join(map(str, corner_cover(r)))} }}' for r in CORNERS)
    return '{ ' + ', '.join(rows) + ' }'


# The rating panel's hearts: filled, or the outline alone, in the panel's ink; 32 x 30.
RATE_HEART = 'M16 28C6 20 2 15 2 9.6 2 2 12 0 16 7.2 20 0 30 2 30 9.6 30 15 26 20 16 28Z'
def ink(rgb, alpha):
    return lambda x, y: (rgb, alpha / 255)
def numeral(text, size, cx, cy):
    """text's outlines in numeral_font as one even-odd polygon each glyph, centred on cx, its baseline 3.3 / 9.5 of size under cy."""
    font = numeral_font()
    glyphs, cmap, s = font.getGlyphSet(), font.getBestCmap(), size / font['head'].unitsPerEm
    x = cx - sum(glyphs[cmap[ord(c)]].width for c in text) * s / 2
    out = []
    for c in text:
        glyph = glyphs[cmap[ord(c)]]
        pen = SVGPathPen(glyphs, ntos=lambda v: f'{v:.3f}')
        glyph.draw(TransformPen(pen, (s, 0, 0, -s, x, cy + size * 3.3 / 9.5)))
        contours = path(pen.getCommands())
        out.append([q for one in contours for q in (*one, one[0], contours[0][0])])  # the bridges cancel: counters stay open
        x += glyph.width * s
    return out


# The flat look's own images (navigation.c FLAT_ART), one family of solid shapes and lines with round ends, each thing
# drawn once, under FLAT_ART: they are final. A mark on what is on (flat.c flat_bar) is in FLAT_INK, white, or _l, dark
# on a bright accent.
FLAT_ART = 'flat_'
def holed(d):
    """d's subpaths as one even-odd polygon: each joined from the first's start and back, those seams crossed twice."""
    subs = path(d)
    return [q for poly in subs for q in (*poly, poly[0], subs[0][0])]
def pane_glyph(name, size):
    """One of Home's pane icons, the same drawing, its larger side size px, about 0, 0."""
    polys = path(PANE_ICONS[name])
    xs, ys = [x for poly in polys for x, _ in poly], [y for poly in polys for _, y in poly]
    cx, cy, k = (min(xs) + max(xs)) / 2, (min(ys) + max(ys)) / 2, size / max(max(xs) - min(xs), max(ys) - min(ys))
    return ''.join('M' + 'L'.join(f'{(x - cx) * k:.2f} {(y - cy) * k:.2f}' for x, y in poly) + 'Z' for poly in polys)
# A glyph about 0, 0: fill, shapes, a shape's later subpaths its holes; line, open paths stroked w wide (FLAT_WEIGHT
# without one) with round ends; dots, filled discs (x, y, r).
FLAT_WEIGHT, FLAT_BOX = 2.6, 54
NP_HEADS = ('M8.5 -10.2 13.5 -6 8.5 -1.8Z', 'M8.5 1.8 13.5 6 8.5 10.2Z')
NP_LOOP = ('M-11 -1V-2.5A3.5 3.5 0 0 1 -7.5 -6H9', 'M11 1V2.5A3.5 3.5 0 0 1 7.5 6H-9')
NP_TURNS = ('M8.5 -10.2 13.5 -6 8.5 -1.8Z', 'M-8.5 1.8 -13.5 6 -8.5 10.2Z')
FLAT_GLYPHS: dict[str, dict] = {
    # USB mode's message: the trident
    'usb': dict(fill=('M0 -13.6 -3.9 -7.6H3.9Z', rounded_path(4.3, -10.4, 4.6, 4.6, .8)),
                line=('M0 10V-8.4', 'M0 6 -6.6 1.2V-3.2', 'M0 2.4 6.6 -2.4V-6'), dots=((-6.6, -4.4, 2.5), (0, 10.4, 3)), w=2.3),
    'sun': dict(dots=((0, 0, 4.2),), w=2,
                line=tuple(f'M{7.2 * math.cos(a * math.pi / 4):.2f} {7.2 * math.sin(a * math.pi / 4):.2f}L{10 * math.cos(a * math.pi / 4):.2f} {10 * math.sin(a * math.pi / 4):.2f}' for a in range(8))),
    'note': dict(fill=(pane_glyph('note', 28),)),  # Home's note
    # Now Playing's marks (np_marks.c): More, and stock's four play modes, in order, shuffle, repeat all and repeat one
    'more': dict(dots=((-9, 0, 2.6), (0, 0, 2.6), (9, 0, 2.6))),
    'order': dict(line=('M-12 -6H9', 'M-12 6H9'), fill=NP_HEADS, w=2.3),
    'shuffle': dict(line=('M-12 -6H-7L5 6H9', 'M-12 6H-7L5 -6H9'), fill=NP_HEADS, w=2.3),
    'repeat': dict(line=NP_LOOP, fill=NP_TURNS, w=2.3),
    'repeat1': dict(line=NP_LOOP, fill=(*NP_TURNS, 'M-0.3 -3.4H1.5V3.4H-0.5V-1.3L-2 -0.7V-2.4Z'), w=2.3),
}
FLAT_INK = {'': 0xffffff, '_l': 0x1c1c1e}
WHITE = {'': 0xffffff}  # a mark that is never on a bright fill
# The brightness bar's suns (flat.c flat_bar): the small one on the fill and the large one past it, name: px, scale; the
# large one's quiet ink, on the bar's rest.
FLAT_SUNS = {'dim': (24, .62), 'bright': (30, .95)}
FLAT_QUIET = {'_qd': 0x98989d}
# The message screens' mark: a glyph at MSG_SCALE on a MSG_BOX px square, white (_d).
MSG_BOX, MSG_SCALE = 84, 2.8
MSG_INK = {'d': 0xffffff}
# Set Time's face: a flat disc in the resting grey, its numerals quiet. The hands are the payload's.
CLOCK_PX = 110
CLOCK_FACE = {'d': (0x2c2c2e, 0x98989d)}
# Now Playing's marks: a glyph on an NP_BOX px square in white (MSG_INK); More, pressed, in its quiet grey; the heart the
# rating panel's at NP_HEART of its size, stock's own, so its rating fill sits where it did, filled when on.
NP_BOX, NP_MARKS, NP_HEART = 32, ('more', 'order', 'shuffle', 'repeat', 'repeat1'), .8
NP_QUIET = {'d': 0x98989d}
def flat_glyph(glyph, ink, size=FLAT_BOX, k=1):
    """A glyph's layers for compose on a size px square, its 0, 0 the centre, k times its drawing, in ink."""
    g = FLAT_GLYPHS[glyph]
    at = lambda poly: [(size / 2 + x * k, size / 2 + y * k) for x, y in poly]
    lines = lambda ds: stroke([at(poly) for d in ds for poly in path(d)], g.get('w', FLAT_WEIGHT) * k, closed=False)
    polys = [at(holed(d)) for d in g.get('fill', ())] + lines(g.get('line', ()))
    polys += [at(poly) for x, y, r in g.get('dots', ()) for poly in path(circle(x, y, r))]
    return [(polys, lambda x, y: (ink, 1))]
@functools.lru_cache(maxsize=None)
def flat_mark(glyph, opacity, ink, size=FLAT_BOX, k=1):
    """One glyph, a PNG on clear, at opacity."""
    return faded(size, flat_glyph(glyph, ink, size, k), opacity)
def clock_face(half):
    """Set Time's face without its hands, drawn on a -50..50 box: the disc, and 1 to 12 at r 39."""
    k = CLOCK_PX / 100
    fit = lambda polys: [[(CLOCK_PX / 2 + x * k, CLOCK_PX / 2 + y * k) for x, y in poly] for poly in polys]
    a = [i * math.pi / 6 for i in range(1, 13)]
    numerals = [q for i in range(12) for q in numeral(str(i + 1), 10, 39 * math.sin(a[i]), -39 * math.cos(a[i]))]
    rest, quiet = CLOCK_FACE[half]
    return png(CLOCK_PX, CLOCK_PX, compose((0, 0, CLOCK_PX, CLOCK_PX), [
        (fit(path('M-49.5 0A49.5 49.5 0 1 1 49.5 0A49.5 49.5 0 1 1 -49.5 0Z')), ink(rest, 255)),
        (fit(numerals), ink(quiet, 255))]))
def np_heart(on, rgb):
    """Now Playing's heart: the rating panel's, NP_HEART of its size, in the middle of an NP_BOX square."""
    shape = [[(NP_BOX / 2 + (x - 16) * NP_HEART, NP_BOX / 2 + (y - 14.5) * NP_HEART) for x, y in poly] for poly in path(RATE_HEART)]
    return png(NP_BOX, NP_BOX, compose((0, 0, NP_BOX, NP_BOX), [((shape if on else []) + stroke(shape, 2.4 * NP_HEART), lambda x, y: (rgb, 1))]))
# A card pane's row icons (coverflow.c home_card, home.pane.card): line drawings on a 24 px box, stroked 1.8 with round
# ends, drawn CARD_ICON px square in the ink; each string's subpaths (one per M) stroked open, or closed with z.
CARD_ICON, CARD_STROKE, CARD_INK = 30, 1.8, {'': 0xf5f5f7}
CARD_ICONS = {
    'songs': ('M9 18V5l10-2v13', circle(6.5, 18, 2.5), circle(16.5, 16, 2.5)),
    'albums': (circle(12, 12, 8.5), circle(12, 12, 2.5), 'M12 5.5a6.5 6.5 0 0 1 6.5 6.5'),
    'artist': (circle(12, 8, 4), 'M5 20C6 16 9 14 12 14C15 14 18 16 19 20'),
    'podcasts': (rounded_path(9, 3, 6, 11, 3), 'M5.5 11a6.5 6.5 0 0 0 13 0M12 17.5V21M9 21h6'),
    'book': ('M5 18.5V5.5A1.5 1.5 0 0 1 6.5 4H19v13H6.5A1.5 1.5 0 0 0 5 18.5z', 'M5 18.5A1.5 1.5 0 0 0 6.5 20H19'),
    'playlist': ('M4 6h11M4 11h11M4 16h6M18 8v9', circle(16, 17, 2)),
    'heart': ('M12 20C12 20 5 15.6 5 10a4 4 0 0 1 7-2.6A4 4 0 0 1 19 10c0 5.6-7 10-7 10z',),
    'shuffle': ('M4 7h3c4 0 6 10 10 10h3M4 17h3c1.6 0 2.8-1.6 3.8-3.4M13.2 10.4C14.2 8.6 15.4 7 17 7h3'
                'M17.5 4.5 20 7l-2.5 2.5M17.5 14.5 20 17l-2.5 2.5',),
    'folder': ('M3.5 7V18a1.5 1.5 0 0 0 1.5 1.5h14a1.5 1.5 0 0 0 1.5-1.5V9a1.5 1.5 0 0 0-1.5-1.5h-7L10 5H5A1.5 1.5 0 0 0 3.5 6.5z',),
    'coverflow': (rounded_path(8, 5, 8, 14, 1.5), 'M5 7v10M2.5 8.5v7M19 7v10M21.5 8.5v7'),
    'gear': (circle(12, 12, 3), 'M12 3.5l1.6 2.3 2.7-.6.6 2.7 2.3 1.6-1.4 2.5 1.4 2.5-2.3 1.6-.6 2.7-2.7-.6L12 20.5l-1.6-2.3-2.7.6'
                                '-.6-2.7-2.3-1.6L6.2 12 4.8 9.5l2.3-1.6.6-2.7 2.7.6z'),
    'games': (rounded_path(3, 7, 18, 11, 5.5), 'M8 10.5v4M6 12.5h4', circle(15.5, 11.5, .4), circle(17.5, 13.5, .4)),
    'apps': tuple(rounded_path(x, y, 7, 7, 1.5) for y in (4, 13) for x in (4, 13)),
}
def line_icon(ds, size, at=0):
    """A line drawing on a 24 px box (ds, CARD_ICONS' shape) stroked at size px from at, at, as polygons."""
    k, polys = size / 24, []
    for d in ds:
        for sub in re.split(r'(?=M)', d):
            if sub.strip():
                shape = [[(at + x * k, at + y * k) for x, y in poly] for poly in path(sub)]
                polys += stroke(shape, CARD_STROKE * k, closed=sub.rstrip()[-1] in 'zZ')
    return polys
def card_icon(name, rgb):
    """One card icon, a PNG on clear."""
    return png(CARD_ICON, CARD_ICON, compose((0, 0, CARD_ICON, CARD_ICON), [(line_icon(CARD_ICONS[name], CARD_ICON), lambda x, y: (rgb, 1))]))
# Tether's Now Playing controls (np_column.c, playing.column.flat): the heart, shuffle, repeat (repeat one with its 1)
# and Up next's queue, NP_LINE px line drawings stroked as the card icons; white at NP_LINE_A, and
# on (_on) in stock's red, which the image hook turns the accent, the heart filled. What is on also shows beside the
# battery on the bar (glass.c glass_bar), NP_HINT px.
NP_LINE, NP_LINE_A, NP_HINT = 22, .62, 14
NP_REPEAT = 'M5 11V9a3 3 0 0 1 3-3h11M16 3l3 3-3 3M19 13v2a3 3 0 0 1-3 3H5M8 21l-3-3 3-3'
NP_LINES = {'heart': CARD_ICONS['heart'], 'shuffle': CARD_ICONS['shuffle'], 'repeat': (NP_REPEAT,),
            'repeat1': (NP_REPEAT, 'M10.7 10.6 12.3 9.6V14.4'), 'queue': ('M4 6h14M4 11h14M4 16h8M17 14v6M14 17h6',)}
NP_HINTS = ('heart', 'shuffle', 'repeat', 'repeat1')
def np_line(name, rgb, a, on, size=NP_LINE):
    """One Now Playing mark, size px, a PNG on clear; on, the heart filled."""
    k, ds = size / 24, NP_LINES[name]
    fill = [[(x * k, y * k) for x, y in poly] for d in ds for poly in path(d)] if on and name == 'heart' else []
    return png(size, size, compose((0, 0, size, size), [(line_icon(ds, size) + fill, lambda x, y: (rgb, a))]))
# The volume dial's speaker over the column (np_column.c DIAL_SPK): Quick Settings' volume line drawing, NP_VOL px, at
# NP_LINE_A as the marks.
NP_VOL = 20
def np_vol(rgb):
    """The dial's speaker, a PNG on clear."""
    return png(NP_VOL, NP_VOL, compose((0, 0, NP_VOL, NP_VOL), [(line_icon(LINE_DRAWINGS['vol'], NP_VOL), lambda x, y: (rgb, NP_LINE_A))]))
# The Library's rows' tiles (home.c library_look, list.library.tiles): TILE px square, TILE_R round, in a colour per row,
# a TILE_ICON px white line drawing on each; by stock's image name after local_. The design's eight rows take its colours
# and drawings (Shuffle, Artists, Albums, Songs, Podcasts, Recently Added, Playlists); the rest a colour and drawing of
# their own. The header's back mark (navigation.c list_head) is HEAD_BACK's line in t2.
TILE, TILE_R, TILE_ICON = 32, 9, 19
TILE_DRAWINGS = {
    'recent': (circle(11, 12, 7.5), 'M11 8v4l2.5 2M18 16v6M15 19h6'),
    'clock': (circle(12, 12, 8.5), 'M12 7.5V12l3 2'),
    'tag': ('M4 4h7l9 9-7 7-9-9z', circle(8, 8, 1.2)),
    'calendar': (rounded_path(4, 5.5, 16, 14.5, 2), 'M4 10h16M8.5 3.5v4M15.5 3.5v4'),
    'gain': ('M5 19v-3M10 19v-7M15 19V9M20 19V5',),
    'hires': ('M3 12h2M7 8v8M11 4.5v15M15 8v8M19 10.5v3',),
    'long': ('M4 12h16M7 9l-3 3 3 3M17 9l3 3-3 3',),
    'photo': (rounded_path(3.5, 5, 17, 14, 2), circle(9, 10, 1.8), 'M4 17l5-5 4 4 2.5-2.5L20 17'),
    'store': ('M5 8h14l-1.2 12H6.2z', 'M9 8V6.5a3 3 0 0 1 6 0V8'),
    'sync': ('M19.5 10A8 8 0 0 0 5.3 7.2L4 9M4 4.5V9h4.5M4.5 14a8 8 0 0 0 14.2 2.8L20 15M20 19.5V15h-4.5',),
    'upload': ('M12 15V4.5M7.5 9 12 4.5 16.5 9M5 19.5h14',),
}
TILES = {'shuffle': ('shuffle', 0x3d63c9), 'songer': ('artist', 0xc0455b), 'album': ('albums', 0xc9762a),
         'allmusic': ('songs', 0xbf4a85), 'allsongs': ('songs', 0xbf4a85), 'podcasts': ('podcasts', 0x8a4fc4),
         'recentadd': ('recent', 0x2e9467), 'playlist': ('playlist', 0x2f86ad), 'genre': ('tag', 0xb0503c),
         'era': ('calendar', 0x8c6d2f), 'fav': ('heart', 0xd24d6c), 'frequentplay': ('gain', 0xc38a1e),
         'recentplay': ('clock', 0x2e7f9a), 'hr': ('hires', 0x4a62c0), 'longsongs': ('long', 0x6b55c4),
         'audiobooks': ('book', 0x9a6b3f), 'photos': ('photo', 0x3a8f87), 'apps': ('apps', 0x4f6bd8),
         'games': ('games', 0xa04fb0), 'store': ('store', 0xd14b3d), 'upmusic': ('sync', 0x5d6470),
         'scrobble': ('upload', 0x5d6470)}
HEAD_BACK, HEAD_BACK_BOX, HEAD_INK = 'M7 1 1 7l6 6', (0, 0, 8, 14), 0xa1a1a6
# list.chin's pill (glass.c glass_chin): the sheet's `v` (SHEET_DOWN) in t3, either half; the crown's sync mark (glass.c
# bar_crown_paint): the sync drawing CROWN_ICON px in stock's red, which the image hook turns the accent
CHIN_INK = {'': 0x6e6e73}
CROWN_ICON = 13
# Quick Settings' tiles page (quick_settings.c, pages.quick.tiles) and the hold menu's sheet (queue_menu.c, dialog.hold.sheet):
# the design's line drawings, QS_ICON px in each QS_INK_LINE ink (t1, black on a lit button or the fill, the accent's ink, t3
# disabled), and SHEET_ICON px in t2 before each option.
LINE_DRAWINGS = {
    'wifi': ('M3 9.5a13 13 0 0 1 18 0M6 13a8.5 8.5 0 0 1 12 0M9 16.5a4 4 0 0 1 6 0', circle(12, 19.5, .8)),
    'bt': ('M7 7 17 17 12 21V3l5 4L7 17',),
    'lock': (rounded_path(6, 11, 12, 9, 1.5), 'M9 11V8a3 3 0 0 1 6 0'),
    'globe': (circle(12, 12, 8.5), 'M3.5 12h17M12 3.5c2.4 2.5 3.5 5.5 3.5 8.5c0 3-1.1 6-3.5 8.5c-2.4-2.5-3.5-5.5-3.5-8.5c0-3 1.1-6 3.5-8.5z'),
    'sun': (circle(12, 12, 3.5), 'M12 3v2M12 19v2M3 12h2M19 12h2M5.6 5.6 7 7M17 17l1.4 1.4M5.6 18.4 7 17M17 7l1.4-1.4'),
    'vol': ('M4 9.5h3.5L12 6v12l-4.5-3.5H4z', 'M15.5 9a4 4 0 0 1 0 6M18 6.5a7.5 7.5 0 0 1 0 11'),
    'play': ('M7 5v14l12-7z',),
    'next': ('M4 6h10M4 11h10M4 16h6M15 14v6l5-3z',),
    'queue': ('M4 6h14M4 11h14M4 16h8M17 14v6M14 17h6',),
    'album': (rounded_path(4, 4, 16, 16, 2), circle(12, 12, 3.5)),
    'repeat': ('M5 11V9a3 3 0 0 1 3-3h11M16 3l3 3-3 3M19 13v2a3 3 0 0 1-3 3H5M8 21l-3-3 3-3',),
    'trash': ('M5 7h14M10 7V5h4v2M7 7l1 12.5h8L17 7',),
    'undo': ('M9 14 4 9l5-5', 'M4 9h10a6 6 0 0 1 0 12h-3'),
}
QS_ICON, SHEET_ICON, SHEET_INK = 20, 18, 0xa1a1a6
# The sheet's Tether options (queue_menu.c hold_sheet_row): Remove at Next Sync's trash in the design's red, final; Keep
# After All's undo in stock's red, which the image hook turns the accent.
SHEET_RED = 0xff6b61
# Its chin (queue_menu.c sheet_chin): a SHEET_DOWN_BOX `v` stroked 2 in t3, what is below the options
SHEET_DOWN, SHEET_DOWN_BOX, SHEET_T3 = 'M1 1l3.5 3.5L8 1', (0, 0, 9, 6), 0x6e6e73
QS_INK_LINE = {'': 0xf5f5f7, '_k': 0x000000, '_a': 0x1f0e00, '_q': 0x6e6e73}
QS_ICONS = ('wifi', 'sync', 'bt', 'gain', 'globe', 'lock', 'sun', 'vol')
SHEET_ICONS = ('play', 'next', 'queue', 'shuffle', 'heart', 'playlist', 'album', 'artist', 'repeat', 'folder')
def line_png(name, size, rgb):
    """One of LINE_DRAWINGS, CARD_ICONS' or TILE_DRAWINGS' line drawings, size px square in rgb, a PNG on clear."""
    ds = {**CARD_ICONS, **TILE_DRAWINGS, **LINE_DRAWINGS}[name]
    return png(size, size, compose((0, 0, size, size), [(line_icon(ds, size), lambda x, y: (rgb, 1))]))
def lib_tile(name):
    """One Library tile, a PNG."""
    drawing, rgb = TILES[name]
    box = (0, 0, TILE, TILE)
    return png(TILE, TILE, compose(box, [(path(rounded_path(0, 0, TILE, TILE, TILE_R)), lambda x, y: (rgb, 1)),
                                         (line_icon({**CARD_ICONS, **TILE_DRAWINGS}[drawing], TILE_ICON, (TILE - TILE_ICON) / 2),
                                          lambda x, y: (0xffffff, 1))]))
def flat_images():
    """The flat look's images, {name: PNG bytes}, under FLAT_ART."""
    out = {}
    for name, (px, k) in FLAT_SUNS.items():
        out |= {f'drop_{name}{q}': flat_mark('sun', 1, rgb, px, k) for q, rgb in (FLAT_INK if name == 'dim' else FLAT_INK | FLAT_QUIET).items()}
    out |= {f'msg_{name}_{half}': flat_mark(name, 1, rgb, MSG_BOX, MSG_SCALE) for name in ('usb', 'note') for half, rgb in MSG_INK.items()}
    out |= {f'clock_face_{half}': clock_face(half) for half in CLOCK_FACE}
    out |= {f'np_{name}_{half}': flat_mark(name, 1, rgb, NP_BOX) for name in NP_MARKS for half, rgb in MSG_INK.items()}
    out |= {f'np_more_q_{half}': flat_mark('more', 1, rgb, NP_BOX) for half, rgb in NP_QUIET.items()}
    out |= {f'np_heart_{state}_{half}': np_heart(state == 'on', rgb) for state in ('on', 'off') for half, rgb in MSG_INK.items()}
    # Home's pane where no cover shows (coverflow.c home_pane_paint): the note, flat, white
    out |= {f'pane_note{k}': png(*NOTE_BOX[2:], compose(NOTE_BOX, [(path(PANE_ICONS['note']), lambda x, y, c=rgb: (c, 1))]))
            for k, rgb in WHITE.items()}
    # the speakers (flat_bar BAR_SPEAKERS), as the suns: the near one in the fill's ink, the far one quiet until reached
    out |= {f'spk_{loud}{q}': speaker(loud == 'loud', rgb) for loud in ('quiet', 'loud')
            for q, rgb in (FLAT_INK if loud == 'quiet' else FLAT_INK | FLAT_QUIET).items()}
    return {FLAT_ART + name: data for name, data in out.items()}


def images(t):
    """Theme t's generated images, {name: PNG bytes}: the flat look's, and those its values state."""
    out = flat_images()
    if t['pane_icon_x']:  # a flat pane that follows the rows: each row's icon flat, white (coverflow.c pane_art)
        out |= {f'{FLAT_ART}pane_icon_{name}{k}': png(*ICON_BOX[2:], icon(d, rgb))  # the note's is pane_note
                for name, d in PANE_ICONS.items() if name != 'note' for k, rgb in WHITE.items()}
    if t['pane_card']:
        out |= {f'{FLAT_ART}card_{name}{k}': card_icon(name, rgb) for name in CARD_ICONS for k, rgb in CARD_INK.items()}
    if t['np_column']:
        out |= {f'{FLAT_ART}np_line_{name}{k}': np_line(name, rgb, NP_LINE_A, False) for name in NP_LINES for k, rgb in WHITE.items()}
        out |= {f'np_line_{name}_on': np_line(name, inc('STOCK_RED'), 1, True) for name in NP_LINES}
        out |= {f'np_hint_{name}_on': np_line(name, inc('STOCK_RED'), 1, True, NP_HINT) for name in NP_HINTS}
        out |= {f'{FLAT_ART}np_vol{k}': np_vol(rgb) for k, rgb in WHITE.items()}
    if t['lib_tiles']:
        out |= {f'{FLAT_ART}tile_{name}': lib_tile(name) for name in TILES}
        out[f'{FLAT_ART}head_back'] = png(*HEAD_BACK_BOX[2:], compose(HEAD_BACK_BOX, [
            (stroke(path(HEAD_BACK), 2, closed=False), lambda x, y: (HEAD_INK, 1))]))
    if t['chin_top']:
        out |= {f'{FLAT_ART}chin_down{k}': png(*SHEET_DOWN_BOX[2:], compose(SHEET_DOWN_BOX, [
            (stroke(path(SHEET_DOWN), 2, closed=False), lambda x, y, c=rgb: (c, 1))])) for k, rgb in CHIN_INK.items()}
    if getattr(t['geoms'].get(t['geom_set']), 'crown_left', 0):
        out['bar_sync_on'] = line_png('sync', CROWN_ICON, inc('STOCK_RED'))
    out |= {f'{FLAT_ART}qs_{name}{k}': line_png(name, QS_ICON, rgb) for name in QS_ICONS for k, rgb in QS_INK_LINE.items()}
    if t['hold_sheet']:
        out |= {f'{FLAT_ART}sheet_{name}': line_png(name, SHEET_ICON, SHEET_INK) for name in SHEET_ICONS}
        out[f'{FLAT_ART}sheet_trash'] = line_png('trash', SHEET_ICON, SHEET_RED)
        out['sheet_undo_on'] = line_png('undo', SHEET_ICON, inc('STOCK_RED'))
        out[f'{FLAT_ART}sheet_down'] = png(*SHEET_DOWN_BOX[2:], compose(SHEET_DOWN_BOX, [
            (stroke(path(SHEET_DOWN), 2, closed=False), lambda x, y: (SHEET_T3, 1))]))
    return out
