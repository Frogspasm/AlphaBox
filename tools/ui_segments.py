"""Value displays drawn to PNG for the MPC skin: 7, 9, 14 and 16 segment characters, and 5 x 7 and 8 x 8
dot matrices.

The MPC shows text only in its own font, so a display is a picture: a film strip whose frames carry the
text for each value of a parameter. On a knob the display is drawn into the knob's own frames, at its centre;
on a fader, slider, switch or button it is a film strip of its own where the value text would be.

Display types (an element's "displayType"):
  seg16    16 segments. The shapes and character table follow the Multi-trak project's "Alphanumeric LED
           display" notes (SEG16 / CHAR16): a cell is a 40 x 70 unit grid. The notes give the letters K, N, X,
           Y, Z, A and B and the symbols; the other characters are set here in the same convention.
  seg14    the same with one top and one bottom bar.
  seg7     the seven-segment digit; letters take their usual seven-segment forms (b, d, n, r, t ... in place
           of the capitals that cannot be drawn), so some letters share a shape.
  seg9     seven segments and two diagonals (a slashed 0, a flagged 1, /, Z).
  dot5x7   a 5 x 7 dot matrix. The glyphs are the classic 5 x 7 LCD character set (the one found in HD44780
           modules and many open-source "glcdfont" tables), typed here as data. Lowercase is shown; letters
           with a tail (g j p q y) are moved up a row, as those modules do.
  dot8x8   an 8 x 8 dot matrix: the 5 x 7 glyphs with strokes two dots wide, and a row for tails.

Segment types show capitals only, and a full stop lights the decimal point of the character before it instead
of taking a cell of its own.

tools/ui_elements.js draws the same displays in the designer and the layout editor. Its tables are generated
from this file: run `python tools/ui_segments.py --js` and paste the output between the display-tables marks.
"""
import json
import math
import re
import sys

import make_ui_kit as mk

GRID_W, GRID_H = 40.0, 70.0

TYPES = ("seg7", "seg9", "seg14", "seg16", "dot5x7", "dot8x8")
DEFAULT_TYPE = "seg16"
TYPE_NAMES = {"seg7": "7-segment", "seg9": "9-segment", "seg14": "14-segment", "seg16": "16-segment",
              "dot5x7": "dot matrix 5 x 7", "dot8x8": "dot matrix 8 x 8"}

_DP = [(37, 61), (41, 61), (41, 66), (37, 66)]   # the decimal point, right of the bottom bar

#: Each segment as a polygon on the 40 x 70 grid.
SEG16 = {
    "a1": [(6, 4), (19, 4), (16, 10), (10, 10)], "a2": [(21, 4), (34, 4), (30, 10), (24, 10)],
    "b": [(36, 6), (36, 32), (31, 30), (31, 10)], "c": [(36, 38), (36, 64), (31, 60), (31, 40)],
    "d1": [(6, 66), (19, 66), (16, 60), (10, 60)], "d2": [(21, 66), (34, 66), (30, 60), (24, 60)],
    "e": [(4, 38), (4, 64), (9, 60), (9, 40)], "f": [(4, 6), (4, 32), (9, 30), (9, 10)],
    "g1": [(8, 35), (10, 32), (18, 32), (19, 35), (18, 38), (10, 38)],
    "g2": [(21, 35), (22, 32), (30, 32), (32, 35), (30, 38), (22, 38)],
    "h": [(11, 10), (17, 10), (20, 31), (17, 31)], "i": [(29, 10), (23, 10), (20, 31), (23, 31)],
    "j": [(11, 60), (17, 60), (20, 39), (17, 39)], "k": [(29, 60), (23, 60), (20, 39), (23, 39)],
    "l": [(19, 38), (21, 38), (21, 62), (19, 62)], "m": [(19, 8), (21, 8), (21, 32), (19, 32)],
    "dp": _DP,
}
_A = [(6, 4), (34, 4), (30, 10), (10, 10)]
_D = [(6, 66), (34, 66), (30, 60), (10, 60)]
_G = [(8, 35), (10, 32), (30, 32), (32, 35), (30, 38), (10, 38)]
SEG14 = {k: v for k, v in SEG16.items() if k not in ("a1", "a2", "d1", "d2")}
SEG14.update({"a": _A, "d": _D})
SEG7 = {"a": _A, "b": SEG16["b"], "c": SEG16["c"], "d": _D, "e": SEG16["e"], "f": SEG16["f"], "g": _G, "dp": _DP}
SEG9 = dict(SEG7, i=SEG16["i"], j=SEG16["j"])

#: The segment polygons of each segment type.
SHAPES = {"seg7": SEG7, "seg9": SEG9, "seg14": SEG14, "seg16": SEG16}
#: Drawing order: later segments sit on top of earlier ones.
ORDER = {
    "seg7": ["a", "b", "c", "d", "e", "f", "g", "dp"],
    "seg9": ["a", "b", "c", "d", "e", "f", "g", "i", "j", "dp"],
    "seg14": ["a", "b", "c", "d", "e", "f", "g1", "g2", "h", "i", "j", "k", "l", "m", "dp"],
    "seg16": ["a1", "a2", "b", "c", "d1", "d2", "e", "f", "g1", "g2", "h", "i", "j", "k", "l", "m", "dp"],
}

_SEG_TOKEN = re.compile(r"a[12]|d[12]|g[12]|[a-m]")

#: Which segments each character lights on a 16-segment display.
CHAR16 = {
    " ": "", "-": "g1g2", "/": "ij", "(": "fe", ")": "bc", "'": "m",
    "+": "g1g2ml", "#": "bcd1d2g1g2ml", "*": "g1g2hijklm", "_": "d1d2", "=": "g1g2d1d2", "<": "ik", ">": "hj",
    "|": "ml", "\\": "hk",
    "0": "a1a2bcd1d2efij", "1": "bcm", "2": "a1a2bg1g2ed1d2", "3": "a1a2bcd1d2g2",
    "4": "fg1g2bc", "5": "a1a2fg1g2cd1d2", "6": "a1a2fg1g2ced1d2", "7": "a1a2bc",
    "8": "a1a2bcd1d2efg1g2", "9": "a1a2bcd1d2fg1g2",
    "A": "a1a2bcefg1g2", "B": "a1a2bcd1d2mlg1g2", "C": "a1a2fed1d2", "D": "a1a2bcd1d2ml",
    "E": "a1a2fed1d2g1", "F": "a1a2feg1", "G": "a1a2fed1d2cg2", "H": "febcg1g2", "I": "a1a2d1d2ml",
    "J": "bcd1d2e", "K": "feg1hk", "L": "fed1d2", "M": "febchi", "N": "febchk", "O": "a1a2bcd1d2ef",
    "P": "a1a2bfeg1g2", "Q": "a1a2bcd1d2efk", "R": "a1a2bfeg1g2k", "S": "a1a2fg1g2cd1d2",
    "T": "a1a2ml", "U": "bcd1d2ef", "V": "efjk", "W": "efbcjkhi", "X": "hijk", "Y": "him",
    "Z": "a1a2d1d2ij",
}
#: ... on a 7-segment display (letters in their usual seven-segment forms).
CHAR7 = {
    " ": "", "-": "g", "_": "d", "=": "dg", "'": "f", "\"": "bf", "(": "adef", ")": "abcd", "/": "beg", "\\": "cfg",
    "?": "abeg",
    "0": "abcdef", "1": "bc", "2": "abdeg", "3": "abcdg", "4": "bcfg", "5": "acdfg", "6": "acdefg", "7": "abc",
    "8": "abcdefg", "9": "abcdfg",
    "A": "abcefg", "B": "cdefg", "C": "adef", "D": "bcdeg", "E": "adefg", "F": "aefg", "G": "acdef", "H": "bcefg",
    "I": "ef", "J": "bcde", "K": "acefg", "L": "def", "M": "ace", "N": "ceg", "O": "abcdef", "P": "abefg",
    "Q": "abcfg", "R": "eg", "S": "acdfg", "T": "defg", "U": "bcdef", "V": "cde", "W": "bdf", "X": "bcefg",
    "Y": "bcdfg", "Z": "abdeg",
}
#: ... on a 9-segment display: the seven-segment forms, with the diagonals where they help.
CHAR9 = dict(CHAR7, **{"0": "abcdefij", "1": "bci", "/": "ij", "Z": "adij", "%": "fijc"})


def _to14(segs):
    out = []
    for s in _SEG_TOKEN.findall(segs):
        s = {"a1": "a", "a2": "a", "d1": "d", "d2": "d"}.get(s, s)
        if s not in out:
            out.append(s)
    return out


#: The segments each character lights, per segment type: {type: {character: [segment names]}}.
CHARS = {
    "seg7": {c: list(s) for c, s in CHAR7.items()},
    "seg9": {c: list(s) for c, s in CHAR9.items()},
    "seg14": {c: _to14(s) for c, s in CHAR16.items()},
    "seg16": {c: _SEG_TOKEN.findall(s) for c, s in CHAR16.items()},
}

#: The 5 x 7 glyphs for the characters 0x20 to 0x7e: five columns each, left to right, as two hex digits per
#: column; bit 0 is the top dot. Bit 7 is a row below the seven, used by the tails of g j p q y and the comma.
_FONT5X7 = (
    "0000000000 00005F0000 0007000700 147F147F14 242A7F2A12 2313086462 3649562050 0008070300"
    " 001C224100 0041221C00 2A1C7F1C2A 08083E0808 0080703000 0808080808 0000606000 2010080402"
    " 3E5149453E 00427F4000 7249494946 2141494D33 1814127F10 2745454539 3C4A494931 4121110907"
    " 3649494936 464949291E 0000140000 0040340000 0008142241 1414141414 0041221408 0201590906"
    " 3E415D594E 7C1211127C 7F49494936 3E41414122 7F4141413E 7F49494941 7F09090901 3E41415173"
    " 7F0808087F 00417F4100 2040413F01 7F08142241 7F40404040 7F021C027F 7F0408107F 3E4141413E"
    " 7F09090906 3E4151215E 7F09192946 2649494932 03017F0103 3F4040403F 1F2040201F 3F4038403F"
    " 6314081463 0304780403 6159494D43 007F414141 0204081020 004141417F 0402010204 4040404040"
    " 0003070800 2054547840 7F28444438 3844444428 384444287F 3854545418 00087E0902 18A4A49C78"
    " 7F08040478 00447D4000 2040403D00 7F10284400 00417F4000 7C04780478 7C08040478 3844444438"
    " FC18242418 18242418FC 7C08040408 4854545424 04043F4424 3C4040207C 1C2040201C 3C4030403C"
    " 4428102844 4C9090907C 4464544C44 0008364100 0000770000 0041360800 0201020402"
).split()
FONT5X7 = {chr(0x20 + i): [int(g[k:k + 2], 16) for k in range(0, 10, 2)] for i, g in enumerate(_FONT5X7)}
assert len(FONT5X7) == 95

LIT = (255, 74, 58, 255)     # #ff4a3a, the notes' lit segment
DARK = (58, 20, 16, 255)     # #3a1410, the notes' unlit segment
SUB = 3                      # samples per pixel per side (3 x 3 supersampling)
DEFAULT_HEIGHT = 22          # the display's height in px when the element sets no valueSize (the MPC's text size)
MAX_CELLS = 32               # the most characters a display has
DEFAULT_CELLS = 3            # ... and how many when the element sets no valueChars
DOT_R = 0.42                 # a dot's radius, as a fraction of the dot pitch
VOWELS = "AEIOUaeiou"
_NUMBER = re.compile(r"^[+-]?(\d+\.?\d*|\.\d+)$")
_cover_cache = {}


# --------------------------------------------------------------------------------------------
# Characters and text
# --------------------------------------------------------------------------------------------
def is_dot(dtype):
    return dtype.startswith("dot")


def dot_grid(dtype):
    """(columns, rows) of a dot matrix type."""
    return (5, 7) if dtype == "dot5x7" else (8, 8)


def has(dtype, ch):
    """True when the display type can show the character (a full stop is the decimal point on segment types)."""
    if is_dot(dtype):
        return ch in FONT5X7
    return ch == "." or ch in CHARS[dtype]


def check_glyphs(chars, dtype=DEFAULT_TYPE):
    """Returns an error message, or None when the display type has every character."""
    bad = [c for c in chars if not has(dtype, c if is_dot(dtype) else c.upper())]
    if bad:
        return "a %s display has no character for %s" % (TYPE_NAMES[dtype], " ".join(repr(c) for c in bad))
    return None


def clean(text, dtype=DEFAULT_TYPE):
    """A value's text as the display can show it: only the characters it has (capitals on segment types)."""
    s = str(text) if is_dot(dtype) else str(text).upper()
    return " ".join("".join(c for c in s if has(dtype, c)).split())


def cells_of(text, dtype=DEFAULT_TYPE):
    """The text as display cells: [(character, decimal point lit)]. On a segment type a full stop lights the
    point of the character before it; on a dot matrix it is a character like any other."""
    if is_dot(dtype):
        return [(c, False) for c in text]
    out = []
    for c in text:
        if c == ".":
            if out and not out[-1][1]:
                out[-1] = (out[-1][0], True)
            else:
                out.append((" ", True))
        else:
            out.append((c, False))
    return out


def length(text, dtype=DEFAULT_TYPE):
    """How many cells the text takes."""
    return len(cells_of(text, dtype))


def cut(text, cells, dtype=DEFAULT_TYPE):
    """The start of the text that fits in `cells` cells."""
    if is_dot(dtype):
        return text[:cells]
    out, n = "", 0
    for c in text:
        if c == "." and out and not out.endswith("."):
            out += c            # the point of the character before it: no cell of its own
            continue
        if n >= cells:
            break
        out += c
        n += 1
    return out


def fit_text(text, cells, dtype=DEFAULT_TYPE):
    """A value's text for a display of `cells` characters: as it is when it fits; a number loses decimals
    (rounded) until it does; anything else loses its spaces and then its end."""
    s = clean(text, dtype)
    if length(s, dtype) <= cells:
        return s
    t = s.replace(" ", "")
    if _NUMBER.match(t) and "." in t:
        plus = "+" if t.startswith("+") else ""
        r = t
        for d in range(len(t.split(".")[1]) - 1, -1, -1):
            r = "%.*f" % (d, float(t))
            if plus and not r.startswith("-"):
                r = plus + r
            if length(r, dtype) <= cells:
                return r
        t = r
    return cut(t, cells, dtype)


def _short(name, cells, skeleton, dtype):
    s = name.replace(" ", "")
    if skeleton and length(s, dtype) > cells:      # keep the first letter and the consonants: SQUARE -> SQR
        s = s[:1] + "".join(c for c in s[1:] if c not in VOWELS)
    return cut(s, cells, dtype)


def abbreviate(names, cells, dtype=DEFAULT_TYPE):
    """One display text per value name, each at most `cells` characters, and different from each other where
    that can be done: the names as they are when they all fit, else their first characters; names that then
    read the same drop their vowels, and if that does not part them they end in a number."""
    cells = max(1, min(MAX_CELLS, int(cells)))
    full = [clean(n, dtype) for n in names]
    if all(length(s, dtype) <= cells for s in full) and len(set(full)) == len(full):
        return full
    out = [_short(s, cells, False, dtype) for s in full]
    dup = {s for s in out if out.count(s) > 1}
    if dup:
        alt = [_short(full[i], cells, True, dtype) if out[i] in dup else out[i] for i in range(len(out))]
        if len(set(alt)) == len(alt):
            return alt
        seen = {}
        for i, s in enumerate(out):
            if s in dup:
                seen[s] = seen.get(s, 0) + 1
                out[i] = cut(s, cells - 1, dtype) + str(seen[s] % 10)
    return out


def row_of(text, cells, dtype=DEFAULT_TYPE):
    """The text on a display of `cells` characters, as a tuple of (character, decimal point) cells: numbers
    to the right, words to the left."""
    cl = cells_of(text, dtype)[:cells]
    pad = [(" ", False)] * (cells - len(cl))
    return tuple(pad + cl if _NUMBER.match(text.replace(" ", "")) else cl + pad)


# --------------------------------------------------------------------------------------------
# Geometry
# --------------------------------------------------------------------------------------------
def cell_width(h, dtype=DEFAULT_TYPE):
    """The width of one character of height h."""
    if dtype == "dot5x7":
        return h * 5.0 / 7.0
    if dtype == "dot8x8":
        return float(h)
    return h * GRID_W / GRID_H


def cell_pitch(dtype=DEFAULT_TYPE):
    """How far apart characters sit, as a fraction of the display's height."""
    return {"dot5x7": 6.0 / 7.0, "dot8x8": 1.0}.get(dtype, GRID_W / GRID_H)


def cell_step(h, dtype=DEFAULT_TYPE):
    """How far apart the characters of a display of height h sit, in px."""
    return max(1, int(math.floor(h * cell_pitch(dtype) + 0.5)))


def box_width(h, cells, dtype=DEFAULT_TYPE):
    """The width in px of the picture of a display of `cells` characters of height h."""
    return cell_step(h, dtype) * (cells - 1) + int(math.floor(cell_width(h, dtype) + 0.5)) + 2


def fit_height(h, cells, face_r, dtype=DEFAULT_TYPE):
    """The height to draw a knob's display at: h, or less when `cells` characters of that height would not
    fit on a knob face of radius face_r."""
    lim = 2.0 * 0.92 * face_r / math.sqrt((cells * cell_pitch(dtype)) ** 2 + 1.0)
    return max(6, min(int(h), int(lim)))


def fit_box(h, cells, max_w, max_h, dtype=DEFAULT_TYPE):
    """The height to draw a display at so that it is at most max_w wide and max_h tall."""
    h = max(6, min(int(h), int(max_h)))
    while h > 6 and box_width(h, cells, dtype) > max_w:
        h -= 1
    return h


# --------------------------------------------------------------------------------------------
# Drawing
# --------------------------------------------------------------------------------------------
def _point_in_poly(x, y, pts):
    inside = False
    j = len(pts) - 1
    for i in range(len(pts)):
        xi, yi = pts[i]
        xj, yj = pts[j]
        if (yi > y) != (yj > y) and x < (xj - xi) * (y - yi) / (yj - yi) + xi:
            inside = not inside
        j = i
    return inside


def shape_names(dtype):
    """Every segment or dot of one character, in drawing order."""
    if is_dot(dtype):
        cols, rows = dot_grid(dtype)
        return ["%d,%d" % (c, r) for r in range(rows) for c in range(cols)]
    return ORDER[dtype]


def dot_columns(dtype, ch):
    """A character's dot columns (bit 0 the top row) on a dot matrix type."""
    cols = FONT5X7.get(ch, FONT5X7[" "])
    if dtype == "dot5x7":
        return [c >> 1 for c in cols] if any(c & 0x80 for c in cols) else list(cols)
    out = [0] * 8
    for i, c in enumerate(cols):   # strokes two dots wide, in columns 1 to 6
        out[i + 1] |= c
        out[i + 2] |= c
    return out


def lit_shapes(dtype, ch, dp=False):
    """The segments or dots a character lights."""
    if is_dot(dtype):
        return {"%d,%d" % (c, r) for c, bits in enumerate(dot_columns(dtype, ch)) for r in range(8) if bits >> r & 1}
    out = set(CHARS[dtype].get(ch, []))
    if dp:
        out.add("dp")
    return out


def _shape_cover(dtype, name, h):
    """Coverage of one segment or dot in a character of height h, centred in a box of the character's width
    plus a pixel each side. Returns (box width, [(x, y, fraction), ...]). Cached: every glyph reuses it."""
    key = (dtype, name, h)
    if key in _cover_cache:
        return _cover_cache[key]
    gw = cell_width(h, dtype)
    w = int(math.floor(gw + 0.5)) + 2
    x0 = (w - gw) / 2.0
    out = []
    if is_dot(dtype):
        cols, rows = dot_grid(dtype)
        c, r = (int(v) for v in name.split(","))
        p = float(h) / rows
        cx, cy, rad = x0 + (c + 0.5) * gw / cols, (r + 0.5) * p, DOT_R * p
        inside = lambda x, y: (x - cx) ** 2 + (y - cy) ** 2 <= rad * rad
        xs, ys = (cx - rad, cx + rad), (cy - rad, cy + rad)
    else:
        pts = [(x0 + x * gw / GRID_W, y * h / GRID_H) for x, y in SHAPES[dtype][name]]
        inside = lambda x, y: _point_in_poly(x, y, pts)
        xs, ys = [q[0] for q in pts], [q[1] for q in pts]
    for py in range(max(0, int(min(ys))), min(h, int(max(ys)) + 1)):
        for px in range(max(0, int(min(xs))), min(w, int(max(xs)) + 1)):
            hit = 0
            for sy in range(SUB):
                for sx in range(SUB):
                    if inside(px + (sx + 0.5) / SUB, py + (sy + 0.5) / SUB):
                        hit += 1
            if hit:
                out.append((px, py, hit / float(SUB * SUB)))
    _cover_cache[key] = (w, out)
    return w, out


def _over(dst, src, a):
    """Composite colour src over dst (RGBA floats) with coverage a."""
    sa = src[3] / 255.0 * a
    if sa <= 0:
        return dst
    da = dst[3] / 255.0
    oa = sa + da * (1 - sa)
    if oa <= 0:
        return (0.0, 0.0, 0.0, 0.0)
    return tuple((src[i] * sa + dst[i] * da * (1 - sa)) / oa for i in range(3)) + (oa * 255.0,)


def glyph_box(ch, h, lit=LIT, dark=DARK, dtype=DEFAULT_TYPE, dp=False):
    """One character of height h on a transparent box: returns (width, height, rows) with RGBA rows."""
    active = lit_shapes(dtype, ch, dp)
    names = shape_names(dtype)
    boxes = {name: _shape_cover(dtype, name, h) for name in names}
    w = boxes[names[0]][0]
    pix = [[(0.0, 0.0, 0.0, 0.0)] * w for _ in range(h)]
    for name in names:
        colour = lit if name in active else dark
        for px, py, cov in boxes[name][1]:
            pix[py][px] = _over(pix[py][px], colour, cov)
    rows = []
    for y in range(h):
        row = bytearray()
        for x in range(w):
            r, g, b, a = pix[y][x]
            row += bytes((int(round(r)), int(round(g)), int(round(b)), int(round(a))))
        rows.append(bytes(row))
    return w, h, rows


def composite(base, bw, bh, over, ow, oh, ox, oy):
    """Lays the RGBA rows `over` onto `base` (both lists of RGBA rows) with its top-left at (ox, oy).
    Returns new rows; `base` is not changed."""
    out = [bytearray(r) for r in base]
    for y in range(oh):
        by = oy + y
        if by < 0 or by >= bh:
            continue
        src_row = over[y]
        for x in range(ow):
            bx = ox + x
            if bx < 0 or bx >= bw:
                continue
            si = 4 * x
            sr, sg, sb, sa = src_row[si], src_row[si + 1], src_row[si + 2], src_row[si + 3]
            if sa == 0:
                continue
            a = sa / 255.0
            bi = 4 * bx
            dst = out[by]
            dr, dg, db, da = dst[bi], dst[bi + 1], dst[bi + 2], dst[bi + 3] / 255.0
            oa = a + da * (1 - a)
            if oa <= 0:
                continue
            dst[bi] = int(round((sr * a + dr * da * (1 - a)) / oa))
            dst[bi + 1] = int(round((sg * a + dg * da * (1 - a)) / oa))
            dst[bi + 2] = int(round((sb * a + db * da * (1 - a)) / oa))
            dst[bi + 3] = int(round(oa * 255))
    return [bytes(r) for r in out]


_glyph_cache = {}


def row_box(row, h, lit=LIT, dark=DARK, dtype=DEFAULT_TYPE):
    """A display showing `row` (cells from row_of) at height h: returns (width, height, rows) with RGBA rows."""
    step = cell_step(h, dtype)
    w = box_width(h, len(row), dtype)
    rows = [bytes(4 * w)] * h
    for i, (ch, dp) in enumerate(row):
        key = (dtype, ch, dp, h, lit, dark)
        if key not in _glyph_cache:
            _glyph_cache[key] = glyph_box(ch, h, lit, dark, dtype, dp)
        gw, gh, grows = _glyph_cache[key]
        rows = composite(rows, w, h, grows, gw, gh, i * step, 0)
    return w, h, rows


def js_tables():
    """The tables tools/ui_elements.js draws with, as JavaScript source."""
    d = lambda v: json.dumps(v, separators=(",", ":"))
    return ("  const DISPLAY_SHAPES = %s;\n  const DISPLAY_ORDER = %s;\n  const DISPLAY_CHARS = %s;\n  const FONT5X7 = %s;\n"
            % (d({t: {k: [list(p) for p in v] for k, v in s.items()} for t, s in SHAPES.items()}), d(ORDER), d(CHARS),
               d(FONT5X7)))


if __name__ == "__main__":
    if sys.argv[1:] == ["--js"]:
        sys.stdout.write(js_tables())
    else:
        print(__doc__)
