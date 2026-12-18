#!/usr/bin/env python3
"""ui_library.py - a shared library of UI elements (knobs, faders, switches, buttons, sliders, labels) for MPC plugins.

An element is a folder in ui-library/ holding element.json. The file says what the element looks like
(its colours, sizes, parts and ticks); render_element() draws the film strips and button images with the
same renderer that makes the UI kit (tools/make_ui_kit.py), so the PNGs match the kit exactly.

    element.json
    {
      "format": 1,
      "name": "amber-knob",          folder name; letters, digits, '-' and '_'
      "type": "knob",                knob | fader | switch | button | slider | label
      "base": "amber",               a kit theme for every colour not set below
      "accent": "ffffa21a",          optional: the value arc / LED colour (ARGB)
      "colours": {                   optional overrides (ARGB): body, track, pointer, thumb, outline
        "body": "ff2a2a2d"
      },
      "parts": {                     optional: switch a part off (true = drawn, the default)
        "pointer": false
      },
      "size": 90,                    knob: diameter in px (40 to 160)
      "vertical": true,              fader, slider or switch: stands upright (a fader 36 x 91, a bar 77 x 91)
      "arcStart": -135, "arcEnd": 135,     knob: the arc it turns through, in degrees clockwise from 12 o'clock
      "arcEnds": "square",           knob: ends of the track and value arc, "round" (the kit's, the default) or "square"
      "snapToTicks": true,           knob or fader with ticks: the pointer or cap jumps from tick to tick (see ui-library/README.md)
      "ticks": {                     knob, fader or slider: marks round a knob (a 270 degree ring), along a fader,
        "count": 11, "length": 6, "stroke": 2, "colour": "ff8a8a8e",          or in a slider's bar
        "radius": 52,                knob only: outer radius of the ring, from the knob's centre
        "offset": 0,                 knob only: push every tick out (+) or in (-) along its own direction, in px
        "align": "bottom",           fader or slider: bottom | centre | top (a fader: below, on or above the track)
        "dx": 0, "dy": 0,            move the marks, in px (-60 to 60); a knob's ring moves off the knob's centre
        "labels": {                  optional: numbers or symbols along the ticks, drawn as text by the MPC
          "text": "0 5 10",          the labels, divided by spaces ("_" leaves one blank); empty: numbers.
                                     A word like ~sine is a wave glyph, drawn as a picture (WAVE_GLYPHS)
          "count": 3,                how many labels, spread evenly from the first tick to the last (2 to 33)
          "start": 0, "step": 1,     the numbers, when "text" is empty
          "size": 16, "colour": "ffb8b8bc", "gap": 4,    text height, colour, and distance from the ticks in px
          "dx": 0, "dy": 0           move the labels, in px (-80 to 80)
        }
      },
      "trackShadow": 3,              fader: depth in px of the shadow inside the track's top edge (0 to 6; 0 = none)
      "length": 200,                 fader: strip length in px (120 to 248 across; 40 to 180 upright; left out = the kit's)
      "trackOutline": 1,             fader: a line round the track, in px (0 to 3; 0 = none)
      "shadowCentred": true,         knob or fader: spread the shadow evenly round the cap, not below it (needs "shadow")
      "width": 120, "height": 44,    button: size in px
      "led": true,                   button: show the LED
      "corner": 8,                   button or slider: corner roundness in px
      "highlight": 2,                button or slider: width of the lit band along the top, in px (0 = none)
      "highlightSpread": 0.4,        knob or button: how far round the edge the lit band goes (0.05 to 1; 1 = all round)
      "highlightFade": 0.5,          knob or button: fades the band's two ends (0 to 1)
      "highlightSoftness": 4,        button or switch: blurs the band's inner edge over this many px (0 to 12; 0 = hard)
      "segmentHighlight": 2,         switch: width in px of the lit band on its segment buttons (0 to 10; 0 = none);
                                     "highlightSpread", "highlightFade" and "highlightSoftness" shape it
      "shadow": 4,                   button: how far the drop shadow falls below, in px (0 = none)
      "caption": {                   button: words and wave glyphs (~saw) on its face; glyphs are drawn into the
        "text": "~saw", "size": 20,    pictures, words are MPC text over the button (size 8 to 40 px)
        "colour": "ffe8e8ea"
      },
      "showValue": false,            button: hide the MPC's On / Off text beside it (knob: the centre value)
      "align": "left",               button: right (the default), centre or left of its slot; the text goes beside it
      "offsetX": 0, "offsetY": -10,  button: move it from there, in px (kept inside the 278 x 107 slot)
      "text": {                      label: the text style of a heading or label
        "height": 26, "colour": "ffffffff", "justification": "left"
      }
    }

Display types (widgets the MPC draws itself, from data; see docs/ui-reference.md 6.13 to 6.19):

    meter      a level bar for a display-only parameter, drawn from two pictures (unlit and lit)
               "colours": track (unlit), accent (lit; else the base theme's), secondary (the lit colour at the top
               end, for a gradient), outline, hold (the peak-hold bar); "vertical" (rises upward), "segments"
               (0 = a solid bar, or 2 to 48 LED blocks), "gap" (px between blocks, 1 to 8), "corner" (0 to 30),
               "outlineWidth", "peakHold" (true: a bar that holds the peak), "holdSize" (1 to 20 px)
    plotter    a scrolling trace of a display-only parameter
               "colours": background, line, fill, history; "lineWidth" (0.5 to 8), "fill" (true: the area under
               the line), "history" (true: the trace scrolls), "historyTime" (1 to 30 s)
    envelope   an editable envelope curve, each stage bound to a parameter
               "colours": background, scale, line, fill, highlight, handle, handleFill, handleText;
               "lineWidth" (1 to 8), "handleSize" (6 to 30), "handleShape" (circle | square), "header" (true:
               a title band with the control's name), "curve" (quadratic | exponential)
    path       a vector shape: "path" (m x y, l x y, q x1 y1 x2 y2, c x1 y1 x2 y2 x3 y3, z), in px from the
               control's top-left corner; "colours": fill; "opacity" (0 to 1); "width", "height": the box the
               designer previews it in (20 to 1280 by 20 to 628)

Usage:
    ui_library.py list                          list the elements in ui-library/
    ui_library.py new <name> --type knob        write a starter element.json
    ui_library.py check <name>                  validate an element
    ui_library.py render <name>                 draw its PNGs into ui-library/<name>/ (for viewing)

tools/gen_ui.py uses elements through load_element() and render_element(); you do not need to render
them yourself before a build.

Fixed sizes: a fader is 248 x 36 (or 91 tall upright) unless "length" shortens it, and a switch always uses the kit's sizes, because the MPC
slot layout is fixed for them. Only colours, parts and ticks change for those. Standard library only; Python 3.9+.
"""

import argparse
import hashlib
import json
import math
import os
import re
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import make_ui_kit as mk  # noqa: E402
import ui_segments as us  # noqa: E402

FORMAT = 1
TYPES = ("knob", "fader", "switch", "button", "slider", "label", "meter", "plotter", "envelope", "path")
# The display types: widgets the MPC draws itself from data. Each has its own colours and keys.
DISPLAY_TYPES = ("meter", "plotter", "envelope", "path")
TYPE_COLOURS = {
    "meter": ("track", "accent", "secondary", "outline", "hold"),
    "plotter": ("background", "line", "fill", "history"),
    "envelope": ("background", "scale", "line", "fill", "highlight", "handle", "handleFill", "handleText"),
    "path": ("fill",),
}
TYPE_KEYS = {
    "meter": ("vertical", "segments", "gap", "corner", "outlineWidth", "peakHold", "holdSize"),
    "plotter": ("lineWidth", "fill", "history", "historyTime"),
    "envelope": ("lineWidth", "handleSize", "handleShape", "header", "curve"),
    "path": ("path", "opacity", "width", "height"),
}
HANDLE_SHAPES = ("circle", "square")
CURVES = ("quadratic", "exponential")
PATH_ARGS = {"m": 2, "l": 2, "q": 4, "c": 6, "z": 0}   # a path's commands and how many numbers each takes
PATH_MAX = 4000   # characters in a path
BAR_W, BAR_H = 248, 77   # a slider element's bar: the box the MPC's own slider bar has in a slot
NAME_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_-]{0,47}$")
COLOUR_KEYS = ("body", "track", "pointer", "thumb", "outline", "accent", "secondary", "highlight", "shadow")
KNOB_COLOURS = ("secondary", "highlight", "shadow")   # the knob's cap top, highlight band and drop shadow
PART_KEYS = ("body", "track", "pointer", "thumb", "outline", "value")   # value: the coloured part of the track
TICK_KEYS = ("count", "length", "stroke", "colour", "radius", "offset", "align", "dx", "dy", "labels")
# Wave glyphs for tick labels, written ~name in the labels' text. Each is a list of strokes [opacity, points] in a
# 28 x 16 box. From the wave buttons of the RobotBox vocoder (its index.html), curves flattened to points; "env"
# is drawn for this library. The same table as WAVE_GLYPHS in tools/ui_elements.js.
WAVE_GLYPHS = json.loads('''{"sine":[[1,[[2,10],[2.8,8.18],[3.6,6.72],[4.4,5.62],[5.2,4.88],[6.0,4.5],[6.8,4.48],[7.6,4.82],[8.4,5.52],[9.2,6.58],[10.0,8.0],[10.8,9.44],[11.6,10.56],[12.4,11.36],[13.2,11.84],[14.0,12.0],[14.8,11.84],[15.6,11.36],[16.4,10.56],[17.2,9.44],[18.0,8.0],[18.8,6.56],[19.6,5.44],[20.4,4.64],[21.2,4.16],[22.0,4.0],[22.8,4.16],[23.6,4.64],[24.4,5.44],[25.2,6.56],[26.0,8.0]]]],"saw":[[1,[[2,14],[14,2],[14,14],[26,2]]]],"square":[[1,[[2,14],[2,2],[14,2],[14,14],[26,14],[26,2]]]],"pulse":[[1,[[2,14],[2,2],[8,2],[8,14],[26,14]]]],"triangle":[[1,[[2,14],[14,2],[26,14]]]],"detune":[[1,[[2,14],[14,2],[14,14],[26,2]]],[0.45,[[4,14],[16,2],[16,14],[28,2]]]],"fm":[[1,[[2,8],[2.73,6.66],[3.43,6.06],[4.09,6.03],[4.74,6.44],[5.37,7.15],[6.0,8.0],[6.63,8.85],[7.26,9.56],[7.91,9.97],[8.57,9.94],[9.27,9.34],[10.0,8.0],[10.71,6.4],[11.35,5.08],[11.94,4.06],[12.48,3.33],[13.0,2.9],[13.5,2.75],[14.0,2.9],[14.52,3.33],[15.06,4.06],[15.65,5.08],[16.29,6.4],[17.0,8.0],[17.73,9.6],[18.43,10.92],[19.11,11.94],[19.78,12.67],[20.45,13.1],[21.12,13.25],[21.82,13.1],[22.56,12.67],[23.33,11.94],[24.15,10.92],[25.04,9.6],[26.0,8.0]]]],"table":[[1,[[2,12],[6,4],[10,10],[14,3],[18,11],[22,5],[26,12]]]],"drive":[[1,[[2,8],[2.8,6.36],[3.6,5.04],[4.4,4.04],[5.2,3.36],[6.0,3.0],[6.8,2.96],[7.6,3.24],[8.4,3.84],[9.2,4.76],[10.0,6.0],[18,10],[18.8,11.24],[19.6,12.16],[20.4,12.76],[21.2,13.04],[22.0,13.0],[22.8,12.64],[23.6,11.96],[24.4,10.96],[25.2,9.64],[26.0,8.0]]]],"grain":[[1,[[3,14],[3,6]]],[1,[[7,14],[7,2]]],[1,[[11,14],[11,8]]],[1,[[15,14],[15,4]]],[1,[[19,14],[19,10]]],[1,[[23,14],[23,6]]]],"env":[[1,[[2,14],[8,2],[13,7],[20,7],[26,14]]]],"noise":[[1,[[2,9],[4,4],[6,12],[8,6],[10,13],[12,2],[14,10],[16,5],[18,14],[20,7],[22,11],[24,3],[26,9]]]],"random":[[1,[[3,5],[3,11]]],[1,[[7,2],[7,7]]],[1,[[11,9],[11,14]]],[1,[[15,3],[15,13]]],[1,[[19,7],[19,10]]],[1,[[23,2],[23,14]]]]}''')
WAVE_ALIASES = {'sawtooth': 'saw', 'sin': 'sine', 'tri': 'triangle', 'sq': 'square', 'envelope': 'env', 'adsr': 'env'}
GLYPH_W, GLYPH_H = 28.0, 16.0


def wave_glyph(word):
    """The glyph a label's word names ("~sine", "~Sawtooth"), or None for ordinary text."""
    if not word.startswith("~") or len(word) < 2:
        return None
    name = word[1:].lower()
    name = WAVE_ALIASES.get(name, name)
    return name if name in WAVE_GLYPHS else None


TICK_LABEL_KEYS = ("text", "count", "start", "step", "size", "colour", "gap", "dx", "dy")
TICK_TYPES = ("knob", "fader", "slider")
VERTICAL_TYPES = ("fader", "slider", "switch")   # the types "vertical" applies to
VERT_LEN = 91   # a vertical fader's or slider bar's length in px: what fits in a slot's 107
FADER_LEN = {"across": (120, 248), "upright": (40, 180)}   # a fader's "length" range, in px
TICK_ALIGN = ("bottom", "centre", "top")   # a fader's or a slider's ticks: below / on / above the track, or in the bar
FRAMES = mk.FRAMES
DEFAULT_LIBRARY = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "ui-library")
JUSTIFY = ("left", "centre", "right")
LED_SHADOWS = ("off", "out", "in", "center")   # a button's LED shadow: outside, inside, or round the edge
BUTTON_ONLY = ("caption", "align", "offsetX", "offsetY")   # keys a button alone takes
BUTTON_ALIGN = ("right", "centre", "left")   # where a button sits in its slot
CAPTION_KEYS = ("text", "size", "colour")
SLOT_W, SLOT_H = 278, 107   # a control's slot (tools/gen_ui.py SLOT_W, SLOT_H)
VALUE_STYLES = ("plain", "segments")   # the knob's centre value: plain text, or a 16-segment display
RENDERER = 3   # raised when the pictures an element.json gives change, so cached copies are drawn again


class ElementError(ValueError):
    pass


def library_dir():
    return DEFAULT_LIBRARY


def _colour(value, where):
    """Checks an ARGB colour and returns it as 8 lowercase hex digits."""
    try:
        r, g, b, a = mk.parse_argb(value)
    except (ValueError, TypeError):
        raise ElementError('%s must be an 8-digit ARGB colour like "ffd31145", got %r' % (where, value))
    return "%02x%02x%02x%02x" % (a, r, g, b)


def _int(value, where, lo, hi):
    if not isinstance(value, int) or isinstance(value, bool) or not lo <= value <= hi:
        raise ElementError("%s must be a whole number from %d to %d, got %r" % (where, lo, hi, value))
    return value


def _number(value, where, lo, hi):
    if isinstance(value, bool) or not isinstance(value, (int, float)) or not lo <= value <= hi:
        raise ElementError("%s must be a number from %g to %g, got %r" % (where, lo, hi, value))
    return float(value)


def _depth_and_outline(el, out, typ):
    """Depth (shadow, highlight) and outline width, for the types that take them. Keys left out keep the kit's look."""
    if "shadow" in el:
        out["shadow"] = _int(el["shadow"], '"shadow"', 0, 12)
    if "highlight" in el:
        out["highlight"] = _int(el["highlight"], '"highlight"', 0, 10)
    if "outlineWidth" in el:
        out["outlineWidth"] = _number(el["outlineWidth"], '"outlineWidth"', 0.5, 4.0)
    if "shadowCentred" in el:
        if not isinstance(el["shadowCentred"], bool):
            raise ElementError('"shadowCentred" must be true or false')
        if el["shadowCentred"]:
            out["shadowCentred"] = True


def cap_len(el):
    """A fader cap's length along the track in px (its "capLength", else the kit's 22)."""
    return el.get("capLength", 22)


def fader_len(el):
    """A fader's strip length in px: its "length" when the element sets one, else the kit's (248 across, 91 upright)."""
    return el.get("length", VERT_LEN if el.get("vertical") else 248)


def _ridges(spec):
    """Ridges round the outer edge of a knob: `count` notches of `length` px into the body's rim."""
    if not isinstance(spec, dict):
        raise ElementError('"ridges" must be an object like {"count": 24, "length": 3}')
    for k in spec:
        if k not in ("count", "length"):
            raise ElementError('"ridges" key "%s" is not one of count, length' % k)
    return {"count": _int(spec.get("count", 24), '"ridges".count', 2, 96),
            "length": _int(spec.get("length", 3), '"ridges".length', 1, 8)}


def _curve_points(pts, label):
    """A custom gradient: 2 to 16 points [u, v] (u 0..1, v 0..1), sorted by u."""
    if not isinstance(pts, list) or not 2 <= len(pts) <= 16:
        raise ElementError('%s must be a list of 2 to 16 points like [[0, 0], [1, 1]]' % label)
    clean = []
    for i, p in enumerate(pts):
        if not isinstance(p, list) or len(p) != 2:
            raise ElementError('%s point %d must be [u, v]' % (label, i))
        clean.append((_number(p[0], '%s point %d u' % (label, i), 0.0, 1.0),
                      _number(p[1], '%s point %d v' % (label, i), 0.0, 1.0)))
    return sorted(clean)


def _cap(spec):
    """The flat top of a knob: size (fraction of the face radius), shade (0 flat .. 1 strong slope), invert
    (swap the lit and dark sides) and curve (optional custom gradient across the slope: points [u, v], u 0 at
    the flat top's edge .. 1 at the face's edge, v 0 dark .. 1 light; 2 to 16 points)."""
    if not isinstance(spec, dict):
        raise ElementError('"cap" must be an object like {"size": 0.7, "shade": 0.5}')
    for k in spec:
        if k not in ("size", "shade", "invert", "curve"):
            raise ElementError('"cap" key "%s" is not one of size, shade, invert, curve' % k)
    out = {"size": _number(spec.get("size", 0.7), '"cap".size', 0.3, 0.95),
           "shade": _number(spec.get("shade", 0.5), '"cap".shade', 0.0, 1.0)}
    if "invert" in spec:
        if not isinstance(spec["invert"], bool):
            raise ElementError('"cap".invert must be true or false')
        out["invert"] = spec["invert"]
    if "curve" in spec:
        out["curve"] = _curve_points(spec["curve"], '"cap".curve')
    return out


def _ticks(spec, typ):
    """The ticks block of a knob or fader element, checked and filled with defaults."""
    if not isinstance(spec, dict):
        raise ElementError('"ticks" must be an object like {"count": 11, "length": 6}')
    for k in spec:
        if k not in TICK_KEYS:
            raise ElementError('"ticks" key "%s" is not one of %s' % (k, ", ".join(TICK_KEYS)))
        if k in ("radius", "offset") and typ != "knob":
            raise ElementError('"ticks".%s only applies to a knob (ticks along a fader have no radius)' % k)
        if k == "align" and typ == "knob":
            raise ElementError('"ticks".align applies to a fader or slider (a knob\'s ticks are placed by their radius)')
    out = {"count": _int(spec.get("count", 11), '"ticks".count', 2, 33),
           "length": _int(spec.get("length", 6), '"ticks".length', 2, 60),
           "stroke": _int(spec.get("stroke", 2), '"ticks".stroke', 1, 6),
           "colour": _colour(spec.get("colour", "ff8a8a8e"), '"ticks".colour')}
    if typ == "knob":
        out["radius"] = _int(spec.get("radius", 52), '"ticks".radius', 20, 140)
        out["offset"] = _int(spec.get("offset", 0), '"ticks".offset', -60, 60)
    else:
        align = spec.get("align", "bottom")
        if align not in TICK_ALIGN:
            raise ElementError('"ticks".align must be one of %s' % ", ".join(TICK_ALIGN))
        out["align"] = align
    out["dx"] = _int(spec.get("dx", 0), '"ticks".dx', -60, 60)   # a knob's ring: off the knob's centre
    out["dy"] = _int(spec.get("dy", 0), '"ticks".dy', -60, 60)
    if "labels" in spec:
        out["labels"] = _tick_labels(spec["labels"], out)
    return out


def _tick_labels(spec, tk):
    """The labels block of a ticks block, checked and filled with defaults."""
    if not isinstance(spec, dict):
        raise ElementError('"ticks".labels must be an object like {"text": "0 5 10", "size": 16}')
    for k in spec:
        if k not in TICK_LABEL_KEYS:
            raise ElementError('"ticks".labels key "%s" is not one of %s' % (k, ", ".join(TICK_LABEL_KEYS)))
    text = spec.get("text", "")
    if not isinstance(text, str) or len(text) > 300 or any(ord(ch) < 32 for ch in text):
        raise ElementError('"ticks".labels.text must be up to 300 characters: the labels, divided by spaces')
    words = text.split()
    for word in words:
        if word.startswith("~") and len(word) > 1 and not wave_glyph(word):
            raise ElementError('"ticks".labels.text: "%s" is not a wave glyph (the glyphs are %s)'
                               % (word, ", ".join("~" + k for k in WAVE_GLYPHS)))
    default_n = min(33, len(words)) if len(words) >= 2 else tk["count"]
    return {"text": " ".join(words),
            "count": _int(spec.get("count", default_n), '"ticks".labels.count', 2, 33),
            "start": _int(spec.get("start", 0), '"ticks".labels.start', -9999, 9999),
            "step": _int(spec.get("step", 1), '"ticks".labels.step', -9999, 9999),
            "size": _int(spec.get("size", 16), '"ticks".labels.size', 8, 40),
            "colour": _colour(spec.get("colour", tk["colour"]), '"ticks".labels.colour'),
            "gap": _int(spec.get("gap", 4), '"ticks".labels.gap', 0, 40),
            "dx": _int(spec.get("dx", 0), '"ticks".labels.dx', -80, 80),
            "dy": _int(spec.get("dy", 0), '"ticks".labels.dy', -80, 80)}


def tick_label_texts(lb):
    """The text of each label: the words of "text" in order ("_" or a missing word is blank), or, with no text,
    the numbers start, start + step, ..."""
    words = lb["text"].split()
    if not words:
        return [str(lb["start"] + i * lb["step"]) for i in range(lb["count"])]
    return [("" if i >= len(words) or words[i] == "_" else words[i]) for i in range(lb["count"])]


def tick_labels(el):
    """An element's tick labels as (text, x, y): the centre of each label, in px from the knob's centre, from a
    fader strip's top-left corner (the strip is 248 x 36) or from a slider bar's top-left corner. The labels are
    spread evenly from the first tick to the last. Round a knob they stand outside the ring; along a fader they
    stand under the ticks (above them with align "top"); in a slider's bar they stand above the ticks (under them
    with align "top" or "centre"). The same sums as tickLabels() in tools/ui_elements.js. [] with no labels."""
    tk = el.get("ticks") or {}
    lb = tk.get("labels")
    if not lb:
        return []
    texts, n = tick_label_texts(lb), lb["count"]
    size, gap, L = lb["size"], lb["gap"], tk["length"]
    vert = el.get("vertical")   # labels stand beside the ticks, a text height away
    out = []
    for i, text in enumerate(texts):
        u = i / (n - 1.0)
        if el["type"] == "knob":
            d0, d1 = knob_arc(el)
            a = math.radians(d0 + (d1 - d0) * u)
            r = tick_radius(tk) + gap + size / 2.0
            x, y = math.sin(a) * r + tk.get("dx", 0), -math.cos(a) * r + tk.get("dy", 0)
        elif el["type"] == "fader" and vert:
            tx, ty = ticks_place(el)
            x = tx - gap - size if tk.get("align") == "top" else tx + L + gap + size
            y = ty + fader_len(el) - (cap_len(el) / 2.0 + (fader_len(el) - cap_len(el)) * u)
        elif vert:
            x0 = {"top": 4.0, "centre": (BAR_H - L) / 2.0}.get(tk.get("align", "bottom"), BAR_H - 4.0 - L) + tk.get("dx", 0)
            x = x0 - gap - size if tk.get("align", "bottom") == "bottom" else x0 + L + gap + size
            y = VERT_LEN - (mk.BAR_TICK_INSET + (VERT_LEN - 2.0 * mk.BAR_TICK_INSET) * u) + tk.get("dy", 0)
        elif el["type"] == "fader":
            tx, ty = fader_ticks_pos(tk)
            x = tx + cap_len(el) / 2.0 + (fader_len(el) - cap_len(el)) * u
            y = ty - gap - size / 2.0 if tk.get("align") == "top" else ty + L + gap + size / 2.0
        else:
            y0 = mk.bar_tick_marks(tk, BAR_W, BAR_H)[0][1] - 0.5
            x = mk.BAR_TICK_INSET + (BAR_W - 2.0 * mk.BAR_TICK_INSET) * u + tk.get("dx", 0)
            y = y0 - gap - size / 2.0 if tk.get("align", "bottom") == "bottom" else y0 + L + gap + size / 2.0
        if text:
            out.append((text, x + lb["dx"], y + lb["dy"]))
    return out


def tick_glyph_box(el):
    """The picture that holds an element's wave glyphs: (x, y, w, h, glyphs), x and y from the same anchor as
    tick_labels(), glyphs as (name, centre x, centre y) in the picture's own pixels. None with no glyphs."""
    found = [(wave_glyph(t), x, y) for t, x, y in tick_labels(el)]
    found = [g for g in found if g[0]]
    if not found:
        return None
    size = el["ticks"]["labels"]["size"]
    gw, gh, pad = size * GLYPH_W / GLYPH_H, float(size), 2
    x0 = int(math.floor(min(x for _, x, _ in found) - gw / 2.0)) - pad
    y0 = int(math.floor(min(y for _, _, y in found) - gh / 2.0)) - pad
    x1 = int(math.ceil(max(x for _, x, _ in found) + gw / 2.0)) + pad
    y1 = int(math.ceil(max(y for _, _, y in found) + gh / 2.0)) + pad
    return x0, y0, x1 - x0, y1 - y0, [(n, x - x0, y - y0) for n, x, y in found]


def draw_wave_glyph(c, name, cx, cy, size, colour):
    """Draws a wave glyph `size` px tall, centred on (cx, cy): round-ended strokes, size / 8 thick."""
    s, half = size / GLYPH_H, max(1.0, size / 8.0) / 2.0
    for opacity, pts in WAVE_GLYPHS[name]:
        p = [(cx + (x - GLYPH_W / 2.0) * s, cy + (y - GLYPH_H / 2.0) * s) for x, y in pts]

        def sdf(px, py, p=p):
            best = 1e9
            for (ax, ay), (bx, by) in zip(p, p[1:]):
                vx, vy = bx - ax, by - ay
                t = max(0.0, min(1.0, ((px - ax) * vx + (py - ay) * vy) / (vx * vx + vy * vy or 1.0)))
                best = min(best, math.hypot(px - (ax + vx * t), py - (ay + vy * t)))
            return best - half
        box = (min(x for x, _ in p) - half - 1, min(y for _, y in p) - half - 1,
               max(x for x, _ in p) + half + 1, max(y for _, y in p) + half + 1)
        mk.fill(c, box, sdf, mk.with_alpha(colour, int(round(colour[3] * opacity))))


def emit_tick_glyphs(el, out_dir, assets):
    """The wave glyphs among an element's tick labels, as one picture (the MPC's font has no such symbols)."""
    box = tick_glyph_box(el)
    if not box:
        return
    _, _, w, h, glyphs = box
    lb = el["ticks"]["labels"]
    c = mk.Canvas(w, h)
    for name, x, y in glyphs:
        draw_wave_glyph(c, name, x, y, lb["size"], mk.parse_argb(lb["colour"]))
    mk.write_png(os.path.join(out_dir, "tick_glyphs.png"), w, c.rows())
    assets["tick_glyphs"] = {"file": "tick_glyphs.png", "width": w, "height": h, "frames": 1}


def tick_label_box(text, size):
    """The (w, h) of the box a tick label is centred in: wide enough for its text at the MPC's font."""
    return max(2 * size, int(math.ceil(size * 0.75 * len(text))) + 6), int(math.ceil(size * 1.3))


def control_box(el):
    """(x, y, w, h) of a fader element's strip or a slider element's bar in its 278 x 107 slot. The same boxes as
    controlBox() in tools/ui_elements.js and the components of tools/gen_ui.py."""
    v = el.get("vertical")
    if el["type"] == "fader":
        return (15, 8, 36, fader_len(el)) if v else (15, 54, fader_len(el), 36)
    return (15, 8, BAR_H, VERT_LEN) if v else (15, 15, BAR_W, BAR_H)


def ticks_place(el):
    """Where a fader element's ticks picture goes, from the strip's top-left corner. Beside a vertical fader the
    ticks stand to the right of the strip (align bottom), on it (centre) or to its left (top), moved by (dx, dy)."""
    tk = el["ticks"]
    if not el.get("vertical"):
        return fader_ticks_pos(tk)
    L = tk["length"]
    x = {"top": -2 - L, "centre": 18 - L // 2}.get(tk.get("align", "bottom"), 38)
    return x + tk.get("dx", 0), tk.get("dy", 0)


def bar_ticks(el):
    """A slider element's ticks as render_bar() takes them. A vertical bar is drawn lying down and then turned,
    so its offset is turned with it: right on the screen is down in the drawing, down is left."""
    tk = el.get("ticks")
    if tk and el.get("vertical"):
        return dict(tk, dx=-tk.get("dy", 0), dy=tk.get("dx", 0))
    return tk


def tick_radius(tk):
    """The outer radius a knob's ticks are drawn at: its radius, moved out or in by its offset (never less than
    the ticks' length, so they do not cross the centre)."""
    return max(tk["length"], tk["radius"] + tk.get("offset", 0))


def knob_arc(el):
    """The arc a knob element turns through: (start, end) in degrees clockwise from 12 o'clock."""
    return float(el.get("arcStart", -135.0)), float(el.get("arcEnd", 135.0))


def fader_ticks_pos(tk):
    """Where a fader's ticks picture (248 x length) goes, relative to the fader strip's top-left corner (the strip
    is 248 x 36, its track along the middle): below the strip, centred on the track, or above the strip, moved by
    (dx, dy). The same sums as faderTicksPos() in tools/ui_elements.js."""
    L = tk["length"]
    y = {"top": -2 - L, "centre": 18 - L // 2}.get(tk.get("align", "bottom"), 38)
    return tk.get("dx", 0), y + tk.get("dy", 0)


def _display(el, out):
    """The value display's keys: "valueStyle", and with "segments" its "displayType", "valueChars" and "glyphs"."""
    if "valueStyle" in el:
        if el["valueStyle"] not in VALUE_STYLES:
            raise ElementError('"valueStyle" must be one of %s' % ", ".join(VALUE_STYLES))
        out["valueStyle"] = el["valueStyle"]
    if out.get("valueStyle") != "segments":
        for k in ("glyphs", "valueChars", "displayType"):
            if k in el:
                raise ElementError('"%s" applies only when "valueStyle" is "segments"' % k)
        return
    dtype = el.get("displayType", us.DEFAULT_TYPE)
    if dtype not in us.TYPES:
        raise ElementError('"displayType" must be one of %s' % ", ".join(us.TYPES))
    if dtype != us.DEFAULT_TYPE:
        out["displayType"] = dtype
    # "glyphs" is optional: without it the display takes its text from each parameter's values.
    glyphs = el.get("glyphs", "")
    if not isinstance(glyphs, str) or len(glyphs) > 64:
        raise ElementError('"glyphs" must be a string of up to 64 characters, one per value '
                           '(leave it out and the display shows each parameter\'s own values)')
    if not us.is_dot(dtype):
        glyphs = glyphs.upper()
    problem = us.check_glyphs(list(glyphs), dtype)
    if problem:
        raise ElementError('"glyphs": ' + problem)
    if glyphs:
        out["glyphs"] = glyphs
    if "valueChars" in el:
        out["valueChars"] = _int(el["valueChars"], '"valueChars"', 1, us.MAX_CELLS)


FADER_ONLY = ("length", "trackOutline", "capLength", "capWidth", "capLine", "capRamp", "capRampVertical", "channelWidth", "channelColour",
              "valueOffsetX", "valueOffsetY")   # keys a fader alone takes


def _band_shape(el, out):
    """A button's (or a switch's segments') lit band: how far round it goes, its faded ends, its soft inner edge."""
    if "highlightSpread" in el:
        out["highlightSpread"] = _number(el["highlightSpread"], '"highlightSpread"', 0.05, 1.0)
    if "highlightFade" in el:
        out["highlightFade"] = _number(el["highlightFade"], '"highlightFade"', 0.0, 1.0)
    if "highlightSoftness" in el:
        out["highlightSoftness"] = _number(el["highlightSoftness"], '"highlightSoftness"', 0.0, 12.0)


def validate(el, folder_name=None):
    """Checks an element dict and returns a normalised copy. Raises ElementError with a plain message."""
    if not isinstance(el, dict):
        raise ElementError("the element file must hold one JSON object")
    allowed = {"format", "name", "type", "base", "accent", "colours", "parts", "ticks", "size",
               "width", "height", "led", "corner", "highlight", "shadow", "outlineWidth", "ridges", "text",
               "cap", "pointerLength", "pointerOffset", "showValue", "valueSize", "valueColour", "highlightAngle",
               "arcStart", "arcEnd", "arcEnds", "snapToTicks", "vertical",
               "highlightFade", "highlightSpread", "valueStyle", "glyphs", "valueChars", "displayType", "trackShadow",
               "ledSize", "ledShadow", "ledBlur", "length", "trackOutline", "shadowCentred",
               "capLength", "capWidth", "capLine", "capRamp", "capRampVertical", "channelWidth", "channelColour",
               "valueOffsetX", "valueOffsetY", "segments", "gap", "peakHold", "holdSize", "lineWidth", "fill", "history", "historyTime",
               "handleSize", "handleShape", "header", "curve", "path", "opacity",
               "highlightSoftness", "segmentHighlight"} | set(BUTTON_ONLY)
    if el.get("type") in DISPLAY_TYPES:
        for k in el:
            if k not in allowed:
                raise ElementError('unknown key "%s"' % k)
        return _validate_display(el, folder_name)
    shared = ("vertical", "corner", "outlineWidth", "width", "height")   # keys older types have too
    for k in sorted({k for keys in TYPE_KEYS.values() for k in keys} - set(shared)):
        if k in el:
            raise ElementError('"%s" applies to %s elements' % (k, " and ".join(t for t in DISPLAY_TYPES if k in TYPE_KEYS[t])))
    if "trackShadow" in el and el.get("type") != "fader":
        raise ElementError('"trackShadow" applies to a fader element')
    for k in FADER_ONLY:
        if k in el and el.get("type") != "fader":
            raise ElementError('"%s" applies to a fader element' % k)
    for k in BUTTON_ONLY:
        if k in el and el.get("type") != "button":
            raise ElementError('"%s" applies to a button element' % k)
    if "highlightSoftness" in el and el.get("type") not in ("button", "switch"):
        raise ElementError('"highlightSoftness" applies to a button or switch element')
    if "segmentHighlight" in el and el.get("type") != "switch":
        raise ElementError('"segmentHighlight" applies to a switch element (the band on its segment buttons)')
    if "shadowCentred" in el and el.get("type") not in ("knob", "fader"):
        raise ElementError('"shadowCentred" applies to a knob or fader element')
    FADER_HIGHLIGHT = ("highlightAngle", "highlightFade", "highlightSpread")   # a fader's cap band takes these too
    knob_only = ("cap", "pointerLength", "pointerOffset", "showValue", "highlightAngle",
                 "highlightFade", "highlightSpread", "arcStart", "arcEnd", "arcEnds", "snapToTicks")
    for k in el:
        if k not in allowed:
            raise ElementError('unknown key "%s" (allowed: %s)' % (k, ", ".join(sorted(allowed))))
    if el.get("format", FORMAT) != FORMAT:
        raise ElementError('"format" must be %d' % FORMAT)
    name = el.get("name")
    if not isinstance(name, str) or not NAME_RE.match(name):
        raise ElementError('"name" must start with a letter or digit and use only letters, digits, "-" and "_"')
    if folder_name is not None and folder_name != name:
        raise ElementError('"name" is "%s" but the folder is "%s"; they must match' % (name, folder_name))
    typ = el.get("type")
    if typ not in TYPES:
        raise ElementError('"type" must be one of %s' % ", ".join(TYPES))
    base = el.get("base", "mpc-red")
    if base not in mk.THEMES:
        raise ElementError('"base" must be a kit theme (%s), got %r' % (", ".join(sorted(mk.THEMES)), base))
    out = {"format": FORMAT, "name": name, "type": typ, "base": base}
    if "accent" in el:
        out["accent"] = _colour(el["accent"], '"accent"')
    colours = el.get("colours", {})
    if not isinstance(colours, dict):
        raise ElementError('"colours" must be an object like {"body": "ff2a2a2d"}')
    for k, v in colours.items():
        if k not in COLOUR_KEYS:
            raise ElementError('"colours" key "%s" is not one of %s' % (k, ", ".join(COLOUR_KEYS)))
        if k in KNOB_COLOURS and typ != "knob":
            raise ElementError('"colours".%s applies to a knob element (this one is a %s)' % (k, typ))
        out.setdefault("colours", {})[k] = _colour(v, '"colours".%s' % k)
    parts = el.get("parts", {})
    if not isinstance(parts, dict):
        raise ElementError('"parts" must be an object like {"pointer": false}')
    for k, v in parts.items():
        if k not in PART_KEYS:
            raise ElementError('"parts" key "%s" is not one of %s' % (k, ", ".join(PART_KEYS)))
        if not isinstance(v, bool):
            raise ElementError('"parts".%s must be true or false' % k)
    if parts:
        out["parts"] = dict(parts)
    if "vertical" in el:
        if typ not in VERTICAL_TYPES:
            raise ElementError('"vertical" applies to fader, slider and switch elements (this one is a %s)' % typ)
        if not isinstance(el["vertical"], bool):
            raise ElementError('"vertical" must be true or false')
        if el["vertical"]:
            out["vertical"] = True
    if "ticks" in el and typ not in TICK_TYPES:
        raise ElementError('"ticks" applies to knob, fader and slider elements (this one is a %s)' % typ)
    if typ == "knob":
        out["size"] = _int(el.get("size", 90), '"size"', 40, 160)
        _depth_and_outline(el, out, typ)
        if "ridges" in el:
            out["ridges"] = _ridges(el["ridges"])
        if "ticks" in el:
            out["ticks"] = _ticks(el["ticks"], typ)
        if "cap" in el:
            out["cap"] = _cap(el["cap"])
        if "pointerLength" in el:
            out["pointerLength"] = _number(el["pointerLength"], '"pointerLength"', 0.3, 1.0)
        if "pointerOffset" in el:
            out["pointerOffset"] = _number(el["pointerOffset"], '"pointerOffset"', -20.0, 20.0)
        if "arcStart" in el or "arcEnd" in el:
            a0 = _number(el.get("arcStart", -135), '"arcStart"', -180.0, 180.0)
            a1 = _number(el.get("arcEnd", 135), '"arcEnd"', -180.0, 180.0)
            if a1 - a0 < 10:
                raise ElementError('"arcEnd" must be at least 10 degrees past "arcStart" (got %g to %g)' % (a0, a1))
            out["arcStart"], out["arcEnd"] = a0, a1
        if "arcEnds" in el:
            if el["arcEnds"] not in ("round", "square"):
                raise ElementError('"arcEnds" must be "round" (as the kit) or "square", got %s' % json.dumps(el["arcEnds"]))
            if el["arcEnds"] == "square":
                out["arcEnds"] = "square"   # round is the default: not stored
        if "snapToTicks" in el:
            if not isinstance(el["snapToTicks"], bool):
                raise ElementError('"snapToTicks" must be true or false')
            if el["snapToTicks"]:
                if "ticks" not in el:
                    raise ElementError('"snapToTicks" needs "ticks": the knob snaps to its tick marks')
                out["snapToTicks"] = True
        if "showValue" in el:
            if not isinstance(el["showValue"], bool):
                raise ElementError('"showValue" must be true or false')
            out["showValue"] = el["showValue"]
        if "valueSize" in el:
            out["valueSize"] = _int(el["valueSize"], '"valueSize"', 8, 60)
        if "valueColour" in el:
            out["valueColour"] = _colour(el["valueColour"], '"valueColour"')
        if "highlightAngle" in el:
            out["highlightAngle"] = _number(el["highlightAngle"], '"highlightAngle"', -180.0, 180.0)
        if "highlightFade" in el:
            out["highlightFade"] = _number(el["highlightFade"], '"highlightFade"', 0.0, 1.0)
        if "highlightSpread" in el:
            out["highlightSpread"] = _number(el["highlightSpread"], '"highlightSpread"', 0.05, 1.0)
        _display(el, out)
    elif typ == "fader":
        for k in ("size", "width", "height", "led", "text", "corner", "ridges") + tuple(
                k for k in knob_only if k not in FADER_HIGHLIGHT + ("snapToTicks",)):
            if k in el:
                raise ElementError('"%s" does not apply to a fader element' % k)
        if "highlightAngle" in el:
            out["highlightAngle"] = _number(el["highlightAngle"], '"highlightAngle"', -180.0, 180.0)
        if "highlightSpread" in el:
            out["highlightSpread"] = _number(el["highlightSpread"], '"highlightSpread"', 0.05, 1.0)
        if "highlightFade" in el:
            out["highlightFade"] = _number(el["highlightFade"], '"highlightFade"', 0.0, 1.0)
        _depth_and_outline(el, out, typ)
        if "length" in el:
            lo, hi = FADER_LEN["upright" if out.get("vertical") else "across"]
            out["length"] = _int(el["length"], '"length"', lo, hi)
        if "trackOutline" in el:
            out["trackOutline"] = _int(el["trackOutline"], '"trackOutline"', 0, 3)
        if "capLength" in el:
            out["capLength"] = _int(el["capLength"], '"capLength"', 12, 40)
        if "capWidth" in el:
            out["capWidth"] = _int(el["capWidth"], '"capWidth"', 12, 34)
        if "capLine" in el:
            out["capLine"] = _number(el["capLine"], '"capLine"', 0.5, 4.0)
        if "capRamp" in el:
            out["capRamp"] = _curve_points(el["capRamp"], '"capRamp"')
        if "capRampVertical" in el:
            if not isinstance(el["capRampVertical"], bool):
                raise ElementError('"capRampVertical" must be true or false')
            if el["capRampVertical"]:
                out["capRampVertical"] = True
        if "channelWidth" in el:
            out["channelWidth"] = _int(el["channelWidth"], '"channelWidth"', 0, 4)
        if "channelColour" in el:
            out["channelColour"] = _colour(el["channelColour"], '"channelColour"')
        if "trackShadow" in el:
            out["trackShadow"] = _int(el["trackShadow"], '"trackShadow"', 0, 6)
        for k in ("valueOffsetX", "valueOffsetY"):   # moves the value text or display in the slot
            if k in el and el[k] != 0:
                out[k] = _int(el[k], '"%s"' % k, -VALUE_OFFSET_MAX, VALUE_OFFSET_MAX)
        if "ticks" in el:
            out["ticks"] = _ticks(el["ticks"], typ)
        if "snapToTicks" in el:
            if not isinstance(el["snapToTicks"], bool):
                raise ElementError('"snapToTicks" must be true or false')
            if el["snapToTicks"]:
                if "ticks" not in el:
                    raise ElementError('"snapToTicks" needs "ticks": the fader snaps to its tick marks')
                out["snapToTicks"] = True
    elif typ == "button":
        out["width"] = _int(el.get("width", 120), '"width"', 40, 240)
        out["height"] = _int(el.get("height", 44), '"height"', 20, 120)
        led = el.get("led", True)
        if not isinstance(led, bool):
            raise ElementError('"led" must be true or false')
        out["led"] = led
        out["corner"] = _int(el.get("corner", 8), '"corner"', 0, 30)
        out["highlight"] = _int(el.get("highlight", 0), '"highlight"', 0, 10)
        out["shadow"] = _int(el.get("shadow", 0), '"shadow"', 0, 12)
        _band_shape(el, out)
        if "outlineWidth" in el:
            out["outlineWidth"] = _number(el["outlineWidth"], '"outlineWidth"', 0.5, 4.0)
        if "ledSize" in el:
            out["ledSize"] = _int(el["ledSize"], '"ledSize"', 50, 200)
        if "ledShadow" in el:
            if el["ledShadow"] not in LED_SHADOWS:
                raise ElementError('"ledShadow" must be one of %s' % ", ".join(LED_SHADOWS))
            out["ledShadow"] = el["ledShadow"]
        if "ledBlur" in el:
            out["ledBlur"] = _int(el["ledBlur"], '"ledBlur"', 0, 12)
        if "showValue" in el and not _bool(el, "showValue"):   # off: no "On"/"Off" text beside the button
            out["showValue"] = False
        if "align" in el:
            if el["align"] not in BUTTON_ALIGN:
                raise ElementError('"align" must be one of %s' % ", ".join(BUTTON_ALIGN))
            if el["align"] != "right":
                out["align"] = el["align"]
        for k, lim in (("offsetX", 270), ("offsetY", 100)):
            if k in el and el[k]:
                out[k] = _int(el[k], '"%s"' % k, -lim, lim)
        if "caption" in el:
            cap = _caption(el["caption"])
            if cap:
                out["caption"] = cap
    elif typ == "slider":
        for k in ("size", "width", "height", "led", "text", "shadow", "ridges") + knob_only:
            if k in el:
                raise ElementError('"%s" does not apply to a slider element' % k)
        out["corner"] = _int(el.get("corner", 8), '"corner"', 0, 30)
        out["highlight"] = _int(el.get("highlight", 0), '"highlight"', 0, 10)
        if "outlineWidth" in el:
            out["outlineWidth"] = _number(el["outlineWidth"], '"outlineWidth"', 0.5, 4.0)
        if "ticks" in el:
            out["ticks"] = _ticks(el["ticks"], typ)
    elif typ == "label":
        text = el.get("text", {})
        if not isinstance(text, dict):
            raise ElementError('"text" must be an object like {"height": 26, "colour": "ffffffff"}')
        for k in text:
            if k not in ("height", "colour", "justification"):
                raise ElementError('"text" key "%s" is not one of height, colour, justification' % k)
        just = text.get("justification", "left")
        if just not in JUSTIFY:
            raise ElementError('"text".justification must be one of %s' % ", ".join(JUSTIFY))
        out["text"] = {"height": _int(text.get("height", 26), '"text".height', 8, 60),
                       "colour": _colour(text.get("colour", "ffffffff"), '"text".colour'),
                       "justification": just}
    elif typ == "switch":
        for k in ("size", "width", "height", "led", "text", "corner", "ridges") + tuple(
                k for k in knob_only if k not in ("highlightFade", "highlightSpread")):
            if k in el:
                raise ElementError('"%s" does not apply to a switch element' % k)
        _depth_and_outline(el, out, typ)
        # The lit band on the segment buttons a switch becomes on a list of 2 to 4 values.
        if "segmentHighlight" in el:
            out["segmentHighlight"] = _int(el["segmentHighlight"], '"segmentHighlight"', 0, 10)
        _band_shape(el, out)
    if typ in ("fader", "slider", "switch", "button"):
        # A value display in place of the value text (a knob's is read above, with its other value settings).
        if "valueSize" in el:
            out["valueSize"] = _int(el["valueSize"], '"valueSize"', 8, 60)
        if "valueColour" in el:
            out["valueColour"] = _colour(el["valueColour"], '"valueColour"')
        _display(el, out)
        if out.get("valueStyle") != "segments" and ("valueSize" in out or "valueColour" in out):
            raise ElementError('"valueSize" and "valueColour" on a %s element apply to its "segments" value display' % typ)
    return out


VALUE_OFFSET_MAX = 120   # px a fader's value may move ("valueOffsetX", "valueOffsetY")
SCALE_RANGE = (25, 200)   # a placed control's "scale", in percent of the element's own size
SCALABLE_TYPES = ("knob", "button", "fader")   # the types whose pictures a layout can resize


def scaled_name(name, pct):
    """The name a resized copy of an element is drawn and cached under: "<name>-s<pct>" (within NAME_RE)."""
    return "%s-s%d" % (name[:40], pct)


def scaled_element(el, pct):
    """A validated element drawn at pct percent of its size, for one control in a layout: a knob's diameter and
    its ticks, value text and pointer offset; a button's width, height, corner, highlight, shadow, LED blur,
    caption and offsets; a fader's length. Each number stays in the range the element format allows, so a size
    can stop short of the percentage. Other types, and 100, come back unchanged. The same sums as scaleElement()
    in tools/ui_elements.js."""
    if pct == 100 or el["type"] not in SCALABLE_TYPES:
        return el
    f = pct / 100.0
    out = json.loads(json.dumps(el))

    def sc(d, key, lo, hi, default=None, minimum=None):
        if key in d or default is not None:
            v = int(round(d.get(key, default) * f))
            if minimum is not None and d.get(key, default) != 0:
                v = max(minimum, v)
            d[key] = max(lo, min(hi, v))

    if el["type"] == "knob":
        sc(out, "size", 40, 160)
        if "pointerOffset" in out:
            out["pointerOffset"] = max(-20.0, min(20.0, round(out["pointerOffset"] * f, 2)))
        sc(out, "valueSize", 8, 60, default=22)
        tk = out.get("ticks")
        if tk:
            sc(tk, "radius", 20, 140)
            sc(tk, "length", 2, 60)
            sc(tk, "stroke", 1, 6)
            for k in ("offset", "dx", "dy"):
                sc(tk, k, -60, 60)
            lb = tk.get("labels")
            if lb:
                sc(lb, "size", 8, 40)
                sc(lb, "gap", 0, 40)
                sc(lb, "dx", -80, 80)
                sc(lb, "dy", -80, 80)
    elif el["type"] == "button":
        sc(out, "width", 40, 240)
        sc(out, "height", 20, 120)
        sc(out, "corner", 0, 30)
        sc(out, "highlight", 0, 10, minimum=1)
        sc(out, "shadow", 0, 12, minimum=1)
        sc(out, "ledBlur", 0, 12)
        sc(out, "offsetX", -270, 270)
        sc(out, "offsetY", -100, 100)
        if "caption" in out:
            sc(out["caption"], "size", 8, 40)
    elif el["type"] == "fader":
        lo, hi = FADER_LEN["upright" if out.get("vertical") else "across"]
        out["length"] = max(lo, min(hi, int(round(fader_len(el) * f))))
    out["name"] = scaled_name(el["name"], pct)
    return out


def _bool(el, key):
    if not isinstance(el[key], bool):
        raise ElementError('"%s" must be true or false' % key)
    return el[key]


def _caption(cap):
    """A button's caption checked: {"text", "size", "colour"}. None when its text is empty."""
    if not isinstance(cap, dict):
        raise ElementError('"caption" must be an object like {"text": "~saw", "size": 20}')
    for k in cap:
        if k not in CAPTION_KEYS:
            raise ElementError('"caption" key "%s" is not one of %s' % (k, ", ".join(CAPTION_KEYS)))
    text = cap.get("text", "")
    if not isinstance(text, str) or len(text) > 40:
        raise ElementError('"caption".text must be text of at most 40 characters')
    words = text.split()
    if not words:
        return None
    for w in words:
        if w.startswith("~") and len(w) > 1 and not wave_glyph(w):
            raise ElementError('"caption".text: %s is not a wave glyph. The glyphs are %s'
                               % (w, ", ".join("~" + k for k in WAVE_GLYPHS)))
    return {"text": " ".join(words), "size": _int(cap.get("size", 20), '"caption".size', 8, 40),
            "colour": _colour(cap.get("colour", "ffe8e8ea"), '"caption".colour')}


def button_layout(el):
    """Where a button sits in its 278 x 107 slot, and where the name and value text go. el: a button element, or
    None for the kit's button. Returns (bx, by, w, h, tx, tw): the picture's corner and size, and the text column's
    left edge and width. "align" puts the button at the slot's right (the default), centre or left; offsetX and
    offsetY move it from there, kept inside the slot. Left of the button the text sits at 15; with the button at
    the left it sits just right of it."""
    el = el or {}
    w, h = el.get("width", 120), el.get("height", 44)
    align = el.get("align", "right")
    bx = 8 if align == "left" else (SLOT_W - w) // 2 if align == "centre" else SLOT_W - 8 - w
    by = (SLOT_H - h) // 2
    bx = max(0, min(SLOT_W - w, bx + el.get("offsetX", 0)))
    by = max(0, min(SLOT_H - h, by + el.get("offsetY", 0)))
    if align == "left":
        tx = bx + w + 12
        return bx, by, w, h, tx, max(60, SLOT_W - 8 - tx)
    return bx, by, w, h, 15, max(60, bx - 15 - 8)


COMPACT_SLOT = (150, 130)   # an 8x4 page's slot (tools/gen_ui.py SLOT8_W, SLOT8_H)
COMPACT_NAME_H = COMPACT_VALUE_H = 26   # its name band on top and value band at the bottom


def compact_layout(el, w, h, show_value=True, slot=COMPACT_SLOT):
    """A button or switch picture of w x h in a compact page's slot (150 x 130 on 8x4, 120 x 130 on 10x4): the name
    in a band on top, the value text (unless hidden) in a band at the bottom, the picture centred between them and
    moved by the element's offsetX and offsetY (kept inside the slot). Returns (bx, by, value_y) with value_y None
    when hidden, or None when the picture does not fit between the bands."""
    el = el or {}
    sw, sh = slot
    y0, y1 = COMPACT_NAME_H, sh - (COMPACT_VALUE_H if show_value else 0)
    if w > sw or h > y1 - y0:
        return None
    bx = max(0, min(sw - w, (sw - w) // 2 + el.get("offsetX", 0)))
    by = max(0, min(sh - h, y0 + (y1 - y0 - h) // 2 + el.get("offsetY", 0)))
    return bx, by, (y1 if show_value else None)


def caption_layout(el):
    """A button's caption laid out on its face: (glyphs, text) in the picture's own pixels. glyphs: [(name, centre
    x, centre y)], drawn into the button pictures (the MPC's font has no such symbols). text: (words, x, y, w, h,
    justification) for an MPC text label, or None. Glyphs come first and the words after them, centred together
    in the face right of the LED; the words' width is estimated, so a caption of words alone is centred by the MPC.
    None with no caption."""
    cap = el.get("caption")
    if not cap:
        return None
    w, h, size = el["width"], el["height"], cap["size"]
    words = cap["text"].split()
    names = [wave_glyph(t) for t in words if wave_glyph(t)]
    text = " ".join(t for t in words if not wave_glyph(t))
    x0 = int(math.ceil(14 + 6 * el.get("ledSize", 100) / 100.0)) + 4 if el.get("led", True) else 4
    x1, cy = w - 4, h / 2.0 - 1
    gw, gap = size * GLYPH_W / GLYPH_H, size * 0.3
    tw = int(math.ceil(size * 0.5 * len(text))) if text else 0
    total = len(names) * gw + max(0, len(names) - 1) * gap + ((gap if names else 0) + tw if text else 0)
    x = (x0 + x1) / 2.0 - total / 2.0
    glyphs = []
    for n in names:
        glyphs.append((n, x + gw / 2.0, cy))
        x += gw + gap
    lh = int(math.ceil(size * 1.3))
    ly = int(round(cy - lh / 2.0))
    label = None
    if text and not names:
        label = (text, x0, ly, x1 - x0, lh, "centre")
    elif text:
        lx = int(math.floor(x))
        label = (text, lx, ly, max(10, x1 - lx), lh, "left")
    return glyphs, label


def parse_path(text):
    """A Path widget's description checked: commands m, l, q, c and z, each with its numbers. Returns the list of
    (command, numbers); raises ElementError with what is wrong."""
    if not isinstance(text, str) or not text.strip():
        raise ElementError('"path" must be a string like "m 0 0 l 100 0 l 100 50 z"')
    if len(text) > PATH_MAX:
        raise ElementError('"path" is %d characters; the most is %d' % (len(text), PATH_MAX))
    tokens = re.findall(r"[A-Za-z]|[-+]?(?:\d+\.?\d*|\.\d+)(?:[eE][-+]?\d+)?|\S", text.replace(",", " "))
    out, i = [], 0
    while i < len(tokens):
        cmd = tokens[i]
        if cmd.lower() not in PATH_ARGS or not cmd.isalpha():
            raise ElementError('"path": %r is not a command; the commands are m (move), l (line), q (quadratic), '
                               'c (cubic) and z (close), each followed by its numbers' % cmd)
        n = PATH_ARGS[cmd.lower()]
        nums = tokens[i + 1:i + 1 + n]
        try:
            vals = [float(v) for v in nums]
        except ValueError:
            vals = None
        if vals is None or len(vals) != n:
            raise ElementError('"path": %s needs %d number%s after it' % (cmd, n, "" if n == 1 else "s"))
        if not out and cmd.lower() != "m":
            raise ElementError('"path" must start with m (move to the first point)')
        out.append((cmd.lower(), vals))
        i += 1 + n
    return out


def _validate_display(el, folder_name):
    """element.json of a display type (meter, plotter, envelope, path), checked and normalised."""
    typ = el["type"]
    for k in el:
        if k not in ("format", "name", "type", "base", "accent", "colours") + TYPE_KEYS[typ]:
            raise ElementError('"%s" does not apply to a %s element' % (k, typ))
    if el.get("format", FORMAT) != FORMAT:
        raise ElementError('"format" must be %d' % FORMAT)
    name = el.get("name")
    if not isinstance(name, str) or not NAME_RE.match(name):
        raise ElementError('"name" must start with a letter or digit and use only letters, digits, "-" and "_"')
    if folder_name is not None and folder_name != name:
        raise ElementError('"name" is "%s" but the folder is "%s"; they must match' % (name, folder_name))
    base = el.get("base", "mpc-red")
    if base not in mk.THEMES:
        raise ElementError('"base" must be a kit theme (%s), got %r' % (", ".join(sorted(mk.THEMES)), base))
    out = {"format": FORMAT, "name": name, "type": typ, "base": base}
    if "accent" in el:
        out["accent"] = _colour(el["accent"], '"accent"')
    colours = el.get("colours", {})
    if not isinstance(colours, dict):
        raise ElementError('"colours" must be an object like {"%s": "ff2a2a2d"}' % TYPE_COLOURS[typ][0])
    for k, v in colours.items():
        if k not in TYPE_COLOURS[typ]:
            raise ElementError('"colours" key "%s" is not one of %s (the colours of a %s element)' % (k, ", ".join(TYPE_COLOURS[typ]), typ))
        out.setdefault("colours", {})[k] = _colour(v, '"colours".%s' % k)
    if typ == "meter":
        if "vertical" in el and _bool(el, "vertical"):
            out["vertical"] = True
        out["segments"] = _int(el.get("segments", 0), '"segments"', 0, 48)
        if out["segments"] == 1:
            raise ElementError('"segments" must be 0 (a solid bar) or 2 to 48 blocks')
        out["gap"] = _int(el.get("gap", 2), '"gap"', 1, 8)
        out["corner"] = _int(el.get("corner", 3), '"corner"', 0, 30)
        if "outlineWidth" in el:
            out["outlineWidth"] = _number(el["outlineWidth"], '"outlineWidth"', 0.5, 4.0)
        if "peakHold" in el and _bool(el, "peakHold"):
            out["peakHold"] = True
        out["holdSize"] = _int(el.get("holdSize", 4), '"holdSize"', 1, 20)
    elif typ == "plotter":
        out["lineWidth"] = _number(el.get("lineWidth", 2.0), '"lineWidth"', 0.5, 8.0)
        out["fill"] = _bool(el, "fill") if "fill" in el else True
        out["history"] = _bool(el, "history") if "history" in el else True
        out["historyTime"] = _number(el.get("historyTime", 4.0), '"historyTime"', 1.0, 30.0)
    elif typ == "envelope":
        out["lineWidth"] = _int(el.get("lineWidth", 3), '"lineWidth"', 1, 8)
        out["handleSize"] = _int(el.get("handleSize", 15), '"handleSize"', 6, 30)
        shape = el.get("handleShape", "circle")
        if shape not in HANDLE_SHAPES:
            raise ElementError('"handleShape" must be one of %s' % ", ".join(HANDLE_SHAPES))
        out["handleShape"] = shape
        out["header"] = _bool(el, "header") if "header" in el else False
        curve = el.get("curve", "quadratic")
        if curve not in CURVES:
            raise ElementError('"curve" must be one of %s' % ", ".join(CURVES))
        out["curve"] = curve
    elif typ == "path":
        parse_path(el.get("path"))
        out["path"] = " ".join(el["path"].split())
        out["opacity"] = _number(el.get("opacity", 1.0), '"opacity"', 0.0, 1.0)
        out["width"] = _int(el.get("width", 278), '"width"', 20, 1280)
        out["height"] = _int(el.get("height", 107), '"height"', 20, 628)
    return out


def display_colours(el, style=None):
    """The colours a display-type element draws with, as ARGB strings: its own, else ones that follow from the
    base theme (or, with no element, from a layout's style: background, accent, text, muted)."""
    style = style or {}
    c = (el or {}).get("colours", {})
    acc = (el or {}).get("accent") or style.get("accent") or mk.THEMES[(el or {}).get("base", "mpc-red")]
    acc = acc.lower()
    bg = style.get("background", "ff1e1d1e")
    text = style.get("text", "ffffffff")
    muted = style.get("muted", "ff6a6a6c")
    typ = (el or {}).get("type")
    if typ == "meter" or typ is None:
        d = {"track": mk.GREYS["track"], "accent": acc, "secondary": c.get("accent", acc), "outline": mk.GREYS["outline"], "hold": text}
    line = c.get("line", acc)   # a plotter's or envelope's fill follows its line colour unless it has its own
    if typ == "plotter":
        d = {"background": bg, "line": line, "fill": "40" + line[2:], "history": "30" + line[2:]}
    elif typ == "envelope":
        d = {"background": bg, "scale": "ff3a3a3a", "line": line, "fill": "40" + line[2:], "highlight": text,
             "handle": text, "handleFill": bg, "handleText": text}
    elif typ == "path":
        d = {"fill": muted}
    out = dict(d)
    out.update(c)
    return out


def _meter_canvas(el, w, h, lit, colours):
    """One of a meter's two pictures (unlit or lit), w x h px: a solid bar or a row of LED blocks along its length,
    from the bottom (upright) or the left. Lit blocks shade from accent at the start to secondary at the end."""
    cv = mk.Canvas(w, h)
    vert = bool(el.get("vertical"))
    L = h if vert else w
    n, gap = el.get("segments", 0), el.get("gap", 2)
    blocks = [(0.0, float(L))] if n == 0 else [(i * (L + gap) / n, (i + 1) * (L + gap) / n - gap) for i in range(n)]
    lo, hi = mk.parse_argb(colours["accent"]), mk.parse_argb(colours["secondary"])
    track = mk.parse_argb(colours["track"])
    outline = mk.parse_argb(colours["outline"]) if (el.get("colours") or {}).get("outline") or "outlineWidth" in el else None
    ow = el.get("outlineWidth", 1.0)
    thick = w if vert else h
    for a, b in blocks:
        size = b - a
        r = min(float(el.get("corner", 3)), size / 2.0, thick / 2.0)
        if vert:
            x, y, bw, bh = 0.0, L - b, float(w), size
        else:
            x, y, bw, bh = a, 0.0, size, float(h)
        if lit:
            if n == 0:   # one bar: the gradient runs along it
                if vert:
                    colour = lambda px, py: mk.mix(hi, lo, py / float(L))
                else:
                    colour = lambda px, py: mk.mix(lo, hi, px / float(L))
            else:
                colour = mk.mix(lo, hi, ((a + b) / 2.0) / float(L))
        else:
            colour = track
        mk.rrect(cv, x, y, bw, bh, r, colour)
        if outline:
            mk.rrect_outline(cv, x, y, bw, bh, r, ow, outline)
    return cv


def meter_pictures(el, w, h, cache_dir, style=None):
    """The unlit and lit pictures of a meter w x h px, drawn into cache_dir (kept between builds).
    el: a meter element, or None for the layout's own colours (style). Returns (unlit file, lit file)."""
    el = el or {"type": "meter", "base": "mpc-red", "segments": 0, "gap": 2, "corner": 3, "holdSize": 4}
    colours = display_colours(el, style)
    tag = hashlib.sha1(json.dumps([el, colours, w, h, RENDERER], sort_keys=True).encode("utf-8")).hexdigest()[:10]
    os.makedirs(cache_dir, exist_ok=True)
    files = []
    for lit, part in ((False, "off"), (True, "on")):
        fname = "meter_%s_%dx%d_%s.png" % (part, w, h, tag)
        path = os.path.join(cache_dir, fname)
        if not os.path.isfile(path):
            mk.write_png(path, w, _meter_canvas(el, w, h, lit, colours).rows())
        files.append(fname)
    return tuple(files)


def load_element(folder):
    """Reads and validates <folder>/element.json. Returns the normalised element dict."""
    path = os.path.join(folder, "element.json")
    try:
        with open(path, "r", encoding="utf-8") as f:
            raw = json.load(f)
    except OSError:
        raise ElementError('no element.json in "%s"' % folder)
    except ValueError as e:
        raise ElementError("%s is not valid JSON: %s" % (path, e))
    return validate(raw, os.path.basename(os.path.normpath(folder)))


def find_element(name, library=None):
    """The folder of a library element called `name`, or raises ElementError."""
    lib = library or library_dir()
    folder = os.path.join(lib, name)
    if not os.path.isfile(os.path.join(folder, "element.json")):
        have = sorted(n for n in (os.listdir(lib) if os.path.isdir(lib) else [])
                      if os.path.isfile(os.path.join(lib, n, "element.json")))
        raise ElementError('no element named "%s" in %s (have: %s)' % (name, lib, ", ".join(have) or "none"))
    return folder


# --------------------------------------------------------------------------------------------
# Colours: a kit theme with the element's overrides applied, and the colours that follow from them
# --------------------------------------------------------------------------------------------
def element_style(el):
    """The depth, outline and ridge settings the renderer takes (None when the element sets none)."""
    st = {}
    if "shadow" in el and el["type"] != "button":
        st["shadow"] = el["shadow"]
    if "highlight" in el and el["type"] != "button":
        st["highlight"] = el["highlight"]
    if "outlineWidth" in el:
        st["outline_w"] = el["outlineWidth"]
    if el.get("trackShadow"):
        st["track_shadow"] = el["trackShadow"]
    if el.get("trackOutline"):
        st["track_outline"] = el["trackOutline"]
    if "capLength" in el:
        st["cap_len"] = el["capLength"]
    if "capWidth" in el:
        st["cap_w"] = el["capWidth"]
    if "capLine" in el:
        st["cap_line"] = el["capLine"]
    if "capRamp" in el:
        st["cap_ramp"] = el["capRamp"]
    if el.get("capRampVertical"):
        st["cap_ramp_v"] = True
    if el.get("channelWidth"):
        st["channel_w"] = el["channelWidth"]
        if "channelColour" in el:
            st["channel_col"] = mk.parse_argb(el["channelColour"])
    if el.get("shadowCentred"):
        st["shadow_centred"] = True
    if "ridges" in el:
        st["ridges"] = (el["ridges"]["count"], el["ridges"]["length"])
    if "cap" in el:
        st["cap"] = el["cap"]
    if "pointerLength" in el:
        st["pointer_len"] = el["pointerLength"]
    if "pointerOffset" in el:
        st["pointer_off"] = el["pointerOffset"]
    if "arcStart" in el:
        st["sweep"] = (math.radians(el["arcStart"]), math.radians(el["arcEnd"]))
    if el.get("snapToTicks"):
        st["snap"] = el["ticks"]["count"]
    if el.get("arcEnds") == "square":
        st["round_ends"] = False   # flat ends on the track and value arc (the kit's are round)
    if "highlightAngle" in el:
        st["hl_angle"] = math.radians(el["highlightAngle"])   # the renderer works in radians from 12 o'clock
    if "highlightFade" in el and el["type"] in ("knob", "fader"):   # a button's go to render_button directly
        st["hl_fade"] = el["highlightFade"]
    if "highlightSpread" in el and el["type"] in ("knob", "fader"):
        st["hl_spread"] = el["highlightSpread"]
    return st or None


def element_theme(el):
    acc = el.get("accent") or (el.get("colours") or {}).get("accent")
    th = mk.make_theme(el["base"], acc)
    white, black = (255, 255, 255, 255), (0, 0, 0, 255)
    c = el.get("colours", {})
    if "outline" in c:
        th["outline"] = mk.parse_argb(c["outline"])
    if "body" in c:
        b = mk.parse_argb(c["body"])
        th.update(body=b, bodyLight=mk.mix(b, white, 0.15), bodyDark=mk.mix(b, black, 0.35))
    if "track" in c:
        th["track"] = mk.parse_argb(c["track"])
    if "pointer" in c:
        th["pointer"] = mk.parse_argb(c["pointer"])
    if "thumb" in c:
        t = mk.parse_argb(c["thumb"])
        th.update(thumb=t, thumbLight=mk.mix(t, white, 0.4), thumbDark=mk.mix(t, black, 0.25))
    for k in KNOB_COLOURS:   # only set when the element asks; the kit's own look is kept otherwise
        if k in c:
            th[k] = mk.parse_argb(c[k])
    acc_rgba = mk.parse_argb(acc) if acc else th["accent"]
    th["accent"] = acc_rgba
    th["accentDark"] = mk.mix(acc_rgba, th["outline"], 0.35)
    th["accentGlow"] = mk.with_alpha(acc_rgba, 70)
    th["ledOff"] = mk.mix(acc_rgba, th["body"], 0.78)
    return th


# --------------------------------------------------------------------------------------------
# Ticks: part of a knob or fader element
# --------------------------------------------------------------------------------------------
def tick_geometry(tk, target, arc=(-135.0, 135.0), length=248, cap=22):
    """Where the ticks are. A knob's ring has radius R: the picture is 2R x 2R, centred on the knob.
    A fader's marks sit in a 248-wide strip, one per cap position, `length` tall.
    Returns (w, h, marks) with marks as (x0, y0, x1, y1) in picture pixels."""
    n, L = tk["count"], tk["length"]
    if target == "knob":
        R = tick_radius(tk)
        marks = []
        for i in range(n):
            a = math.radians(arc[0] + (arc[1] - arc[0]) * i / (n - 1))
            r0, r1 = R - L, R
            marks.append((R + math.sin(a) * r0, R - math.cos(a) * r0, R + math.sin(a) * r1, R - math.cos(a) * r1))
        return 2 * R, 2 * R, marks
    xs = [cap / 2.0 + (length - cap) * i / (n - 1) for i in range(n)]   # the cap centres run from cap/2 to length - cap/2
    return length, L, [(x, 0.5, x, L - 0.5) for x in xs]


def emit_ticks(el, out_dir, assets):
    tk = el["ticks"]
    vert = el.get("vertical") and el["type"] == "fader"
    w, h, marks = tick_geometry(tk, el["type"], knob_arc(el), fader_len(el) if vert or el["type"] == "fader" else 248,
                                cap=cap_len(el) if el["type"] == "fader" else 22)
    c = mk.Canvas(w, h)
    col = mk.parse_argb(tk["colour"])
    for x0, y0, x1, y1 in marks:
        mk.capsule(c, x0, y0, x1, y1, tk["stroke"], col)
    if vert:   # drawn lying down, then turned: the lowest value's tick is at the bottom
        c, w, h = mk.transpose(c), h, w
    mk.write_png(os.path.join(out_dir, "ticks.png"), w, c.rows())
    assets["ticks"] = {"file": "ticks.png", "width": w, "height": h, "frames": 1}


# --------------------------------------------------------------------------------------------
# Rendering
# --------------------------------------------------------------------------------------------
def source_hash(el):
    return hashlib.sha256(json.dumps(el, sort_keys=True).encode("utf-8")).hexdigest()


#: Where a display goes in a control's 278 x 107 slot when it stands in for the value text: the box
#: (x, y, w, h) it must fit in, and the side it is set against. The same boxes as the value labels of
#: tools/gen_ui.py fader_component(), bar_component(), toggle_component() and button_component().
DISPLAY_BOX = {"fader": (15, 8, 248, 34, "right"), "slider": (25, 50, 228, 40, "left"),
               "switch": (15, 52, 170, 42, "left"), "button": (15, 52, 170, 42, "left")}


def display_type(el):
    return el.get("displayType", us.DEFAULT_TYPE)


def value_offset(el):
    """(dx, dy) px a fader element moves its value text or display ("valueOffsetX", "valueOffsetY")."""
    if not el or el.get("type") != "fader":
        return 0, 0
    return el.get("valueOffsetX", 0), el.get("valueOffsetY", 0)


def display_box(el):
    """DISPLAY_BOX for this element; a button's is as wide as the room left of the button."""
    x, y, w, h, side = DISPLAY_BOX[el["type"]]
    if el.get("vertical") and el["type"] in ("fader", "slider"):   # beside an upright strip or bar, under the name
        x, y, w, h, side = (122, 50, 148, 36, "left") if el["type"] == "fader" else (100, 50, 163, 40, "left")
    dx, dy = value_offset(el)
    x, y = x + dx, y + dy
    if el["type"] == "button":
        _, _, _, _, x, w = button_layout(el)
    return x, y, w, h, side


def strip_frames(n, sampled):
    """How many frames a display's film strip has for n texts. A list of values gets four frames per step, so
    the right text shows whichever way the MPC rounds a value to a frame; sampled texts are one per frame."""
    if sampled:
        return n
    return max(2, 4 * (n - 1) + 1) if n <= 32 else max(FRAMES, 2 * (n - 1) + 1)


def segment_plan(el, choices, sampled=None):
    """What an element's value display shows for one parameter. choices: the parameter's value names (a list
    or on/off parameter), else None. sampled: the parameter's text at evenly spaced values across its range
    (params.json "texts"), for a parameter without a list.
    Returns {"texts": one text per frame group, or None when no display strip is drawn for this control;
    "cells": the display's characters; "frames": the strip's frame count; "own": the knob element's own
    pictures carry its characters; "note": something the user should know, or None}."""
    dtype, glyphs = display_type(el), el.get("glyphs")
    plan = {"texts": None, "cells": el.get("valueChars", us.DEFAULT_CELLS), "frames": 0, "own": False, "note": None}
    if choices:
        if glyphs and len(glyphs) == len(choices):
            plan.update(texts=list(glyphs), cells=1)
        else:
            plan["texts"] = us.abbreviate(choices, plan["cells"], dtype)
            if glyphs:
                plan["note"] = ('has %d values but element "%s" has %d characters of its own, so the display '
                                "shows the values' names instead" % (len(choices), el["name"], len(glyphs)))
        plan["frames"] = strip_frames(len(choices), False)
    elif glyphs and el["type"] == "knob":
        plan["own"] = True
    elif sampled and len(sampled) >= 2:
        plan["texts"] = [us.fit_text(t, plan["cells"], dtype) for t in sampled]
        plan["frames"] = strip_frames(len(sampled), True)
    else:
        plan["note"] = ("has no list of values in params.json, so its value is shown as ordinary text "
                        "(build the plugin again: the build then reads the text of each value)")
    return plan


def _display_colours(el):
    lit = mk.parse_argb(el["valueColour"]) if "valueColour" in el else us.LIT
    dark = mk.mix(lit, (0, 0, 0, 255), 0.85) if "valueColour" in el else us.DARK
    return lit, dark


def _text_at(texts, k, frames):
    return texts[min(len(texts) - 1, int(k / (frames - 1.0) * (len(texts) - 1) + 0.5))]


def segment_frames(el, texts, cells, bipolar, frames):
    """The rows of a knob film strip of `frames` frames with a value display at its centre: frame k
    (t = k/(frames-1)) carries text round(t*(n-1)) of the n texts."""
    th = element_theme(el)
    parts = {**mk.ALL_PARTS, **el.get("parts", {})}
    style = element_style(el)
    s, dtype = el["size"], display_type(el)
    static, geo = mk.knob_static(s, th, parts, style)
    h = us.fit_height(el.get("valueSize", us.DEFAULT_HEIGHT), cells, geo[5], dtype)
    lit, dark = _display_colours(el)
    boxes = {}
    rows = []
    for k in range(frames):
        base = mk.knob_frame(static, geo, k / (frames - 1.0), th, bipolar, parts, style).rows()
        row = us.row_of(_text_at(texts, k, frames), cells, dtype)
        if row not in boxes:
            boxes[row] = us.row_box(row, h, lit, dark, dtype)
        bw, bh, brows = boxes[row]
        rows.extend(us.composite(base, s, s, brows, bw, bh, (s - bw) // 2, (s - bh) // 2))
    return rows


def _strip_tag(el, plan, extra):
    return hashlib.sha1(json.dumps([RENDERER, source_hash(el), plan["texts"], plan["cells"], plan["frames"], extra])
                        .encode("utf-8")).hexdigest()[:10]


def value_strip(el, plan, bipolar, cache_dir):
    """A knob film strip for one control: the knob with the plan's texts on its display.
    Drawn into cache_dir unless it is there already. Returns (file name, frames, knob size)."""
    fname = "seg-%s-%s.png" % (_strip_tag(el, plan, bool(bipolar)), "bi" if bipolar else "uni")
    path = os.path.join(cache_dir, fname)
    if not os.path.isfile(path):
        os.makedirs(cache_dir, exist_ok=True)
        mk.write_png(path, el["size"], segment_frames(el, plan["texts"], plan["cells"], bipolar, plan["frames"]))
    return fname, plan["frames"], el["size"]


def display_size(el, cells):
    """(width, height) in px of a fader, slider, switch or button element's display of `cells` characters."""
    _, _, bw, bh, _ = display_box(el)
    dtype = display_type(el)
    h = us.fit_box(el.get("valueSize", us.DEFAULT_HEIGHT), cells, bw, bh, dtype)
    return us.box_width(h, cells, dtype), h


def display_place(el, w, h):
    """Where a display of w x h px goes in the control's slot: (x, y) of its top-left corner."""
    bx, by, bw, bh, side = display_box(el)
    return (bx if side == "left" else bx + bw - w), by + (bh - h) // 2


def display_strip(el, plan, cache_dir):
    """A film strip of the display alone, for a fader, slider, switch or button: it goes where the value text
    would be. Drawn into cache_dir unless it is there already. Returns (file name, frames, width, height)."""
    dtype, cells, frames = display_type(el), plan["cells"], plan["frames"]
    w, h = display_size(el, cells)
    fname = "disp-%s.png" % _strip_tag(el, plan, [w, h])
    path = os.path.join(cache_dir, fname)
    if not os.path.isfile(path):
        os.makedirs(cache_dir, exist_ok=True)
        lit, dark = _display_colours(el)
        rows = []
        for k in range(frames):
            rows.extend(us.row_box(us.row_of(_text_at(plan["texts"], k, frames), cells, dtype), h, lit, dark, dtype)[2])
        mk.write_png(path, w, rows)
    return fname, frames, w, h


def render_element(el, out_dir, quiet=True):
    """Draws the element's PNGs into out_dir and writes manifest.json there. Returns the manifest dict.

    The manifest's "assets" maps each asset key (the same keys as the kit: knob_uni, toggle_on, ticks, ...)
    to its file, frame count and size, so the generator can use an element exactly like a kit."""
    th = element_theme(el)
    parts = {**mk.ALL_PARTS, **el.get("parts", {})}
    os.makedirs(out_dir, exist_ok=True)
    assets = {}

    def emit(key, rows, w, h, frames):
        mk.write_png(os.path.join(out_dir, key + ".png"), w, rows)
        assets[key] = {"file": key + ".png", "width": w, "height": h, "frames": frames}

    typ = el["type"]
    if typ == "meter":
        # For viewing: a meter's pictures are drawn for each control at its own size (meter_pictures); these are
        # the same at a sample size.
        w, h = (24, 120) if el.get("vertical") else (248, 24)
        colours = display_colours(el)
        for lit, key in ((False, "meter_off"), (True, "meter_on")):
            emit(key, _meter_canvas(el, w, h, lit, colours).rows(), w, h, 1)
    if "ticks" in el:
        emit_tick_glyphs(el, out_dir, assets)
    if typ == "knob" and el.get("valueStyle") == "segments" and el.get("glyphs"):
        # The element's own characters, one per value, on the knob's display (segment_frames). A display
        # without them is drawn per control from its parameter's values (value_strip); these pictures are then
        # the plain knob below, for parameters that have no list of values.
        s = el["size"]
        for bi_flag, key in ((False, "knob_uni"), (True, "knob_bi")):
            emit(key, segment_frames(el, list(el["glyphs"]), 1, bi_flag, FRAMES), s, s, FRAMES)
        if "ticks" in el:
            emit_ticks(el, out_dir, assets)
    elif typ == "knob":
        s = el["size"]
        style = element_style(el)
        emit("knob_uni", mk.render_knob(s, FRAMES, th, False, parts, style), s, s, FRAMES)
        emit("knob_bi", mk.render_knob(s, FRAMES, th, True, parts, style), s, s, FRAMES)
        if "ticks" in el:
            emit_ticks(el, out_dir, assets)
    elif typ == "fader":
        style = element_style(el)
        fl = fader_len(el)
        if el.get("vertical"):   # the same keys, so a layout finds the pictures whichever way they stand
            emit("fader_h_uni", mk.render_fader(fl, 36, FRAMES, th, False, True, parts, style), 36, fl, FRAMES)
            emit("fader_h_bi", mk.render_fader(fl, 36, FRAMES, th, True, True, parts, style), 36, fl, FRAMES)
        else:
            emit("fader_h_uni", mk.render_fader(fl, 36, FRAMES, th, False, False, parts, style), fl, 36, FRAMES)
            emit("fader_h_bi", mk.render_fader(fl, 36, FRAMES, th, True, False, parts, style), fl, 36, FRAMES)
        if "ticks" in el:
            emit_ticks(el, out_dir, assets)
    elif typ == "switch":
        for state in ("on", "off"):
            rows = mk.render_toggle(th, state == "on", parts=parts, style=element_style(el))[0]
            if el.get("vertical"):   # on is up
                emit("toggle_" + state, mk.transpose_rows(rows, 64), 32, 64, 1)
            else:
                emit("toggle_" + state, rows, 64, 32, 1)
        for n, w in ((2, 122), (3, 80), (4, 58)):
            for state in ("on", "off"):
                emit("seg%d_%s" % (n, state), mk.render_button(
                    th, state == "on", w, 40, led=False, parts=parts, highlight=el.get("segmentHighlight", 0),
                    hl_spread=el.get("highlightSpread", 0.4), hl_fade=el.get("highlightFade", 0.0),
                    hl_soft=el.get("highlightSoftness", 0.0), kit_face=True)[0], w, 40, 1)
    elif typ == "slider":
        shape = dict(radius=el["corner"], highlight=el["highlight"], outline_w=el.get("outlineWidth"), ticks=bar_ticks(el))
        if el.get("vertical"):
            emit("slider_uni", mk.render_bar(VERT_LEN, BAR_H, FRAMES, th, False, parts, vertical=True, **shape), BAR_H, VERT_LEN, FRAMES)
            emit("slider_bi", mk.render_bar(VERT_LEN, BAR_H, FRAMES, th, True, parts, vertical=True, **shape), BAR_H, VERT_LEN, FRAMES)
        else:
            emit("slider_uni", mk.render_bar(BAR_W, BAR_H, FRAMES, th, False, parts, **shape), BAR_W, BAR_H, FRAMES)
            emit("slider_bi", mk.render_bar(BAR_W, BAR_H, FRAMES, th, True, parts, **shape), BAR_W, BAR_H, FRAMES)
    elif typ == "button":
        w, h, led = el["width"], el["height"], el["led"]
        shape = dict(radius=el["corner"], highlight=el["highlight"], shadow=el["shadow"],
                     outline_w=el.get("outlineWidth"), hl_spread=el.get("highlightSpread", 0.4),
                     hl_fade=el.get("highlightFade", 0.0), hl_soft=el.get("highlightSoftness", 0.0), led_size=el.get("ledSize", 100),
                     led_shadow=el.get("ledShadow", "off"), led_blur=el.get("ledBlur", 3))
        lay = caption_layout(el)
        if lay and lay[0]:   # the caption's wave glyphs, drawn on the face of both pictures
            col, size = mk.parse_argb(el["caption"]["colour"]), el["caption"]["size"]
            shape["decorate"] = lambda c: [draw_wave_glyph(c, n, x, y, size, col) for n, x, y in lay[0]]
        emit("button_on", mk.render_button(th, True, w, h, led=led, parts=parts, **shape)[0], w, h, 1)
        emit("button_off", mk.render_button(th, False, w, h, led=led, parts=parts, **shape)[0], w, h, 1)
    manifest = {"format": FORMAT, "name": el["name"], "type": typ, "base": el["base"],
                "source": source_hash(el), "renderer": RENDERER, "valueStyle": el.get("valueStyle"), "assets": assets}
    with open(os.path.join(out_dir, "manifest.json"), "w", encoding="utf-8") as f:
        json.dump(manifest, f, indent=2)
        f.write("\n")
    if not quiet:
        print("ui_library: rendered %s (%s, %d file%s)" % (el["name"], typ, len(assets), "" if len(assets) == 1 else "s"))
    return manifest


def cached_manifest(el, cache_dir):
    """Renders the element into cache_dir unless that copy is already current, and returns its manifest."""
    path = os.path.join(cache_dir, "manifest.json")
    if os.path.isfile(path):
        try:
            with open(path, "r", encoding="utf-8") as f:
                m = json.load(f)
            if m.get("source") == source_hash(el) and m.get("renderer") == RENDERER and all(os.path.isfile(os.path.join(cache_dir, a["file"]))
                                                         for a in m.get("assets", {}).values()):
                return m
        except (OSError, ValueError):
            pass
    return render_element(el, cache_dir, quiet=True)


# --------------------------------------------------------------------------------------------
# Command line
# --------------------------------------------------------------------------------------------
def starter(name, typ, base):
    el = {"format": FORMAT, "name": name, "type": typ, "base": base}
    if typ == "knob":
        el["size"] = 90
    elif typ == "button":
        el.update(width=120, height=44, led=True, corner=8, highlight=2, shadow=4)
    elif typ == "slider":
        el.update(corner=8, highlight=0)
    elif typ == "label":
        el["text"] = {"height": 26, "colour": "ffffffff", "justification": "left"}
    elif typ == "meter":
        el.update(segments=16, gap=2, corner=2)
    elif typ == "path":
        el.update(path="m 10 90 l 139 20 l 268 90 z", opacity=1.0)
    if typ in ("knob", "fader", "switch", "button", "slider"):
        el["colours"] = {}
    return el


def main(argv=None):
    ap = argparse.ArgumentParser(description="Manage the shared UI element library (ui-library/).")
    ap.add_argument("--library", default=None, help="library folder (default: ui-library/ at the repo root)")
    sub = ap.add_subparsers(dest="cmd", required=True)
    sub.add_parser("list")
    p = sub.add_parser("new")
    p.add_argument("name")
    p.add_argument("--type", required=True, choices=TYPES)
    p.add_argument("--base", default="mpc-red", choices=sorted(mk.THEMES))
    p = sub.add_parser("check")
    p.add_argument("name")
    p = sub.add_parser("render")
    p.add_argument("name")
    args = ap.parse_args(argv)
    lib = args.library or library_dir()
    try:
        if args.cmd == "list":
            names = sorted(n for n in (os.listdir(lib) if os.path.isdir(lib) else [])
                           if os.path.isfile(os.path.join(lib, n, "element.json")))
            if not names:
                print("No elements in %s yet. Make one with: ui_library.py new <name> --type knob" % lib)
            for n in names:
                try:
                    el = load_element(os.path.join(lib, n))
                    print("%-24s %-8s base %s" % (n, el["type"], el["base"]))
                except ElementError as e:
                    print("%-24s ERROR: %s" % (n, e))
        elif args.cmd == "new":
            folder = os.path.join(lib, args.name)
            if os.path.exists(folder):
                raise ElementError('"%s" already exists' % folder)
            el = validate(starter(args.name, args.type, args.base))
            os.makedirs(folder)
            with open(os.path.join(folder, "element.json"), "w", encoding="utf-8") as f:
                json.dump(el, f, indent=2)
                f.write("\n")
            print("Wrote %s" % os.path.join(folder, "element.json"))
        elif args.cmd == "check":
            el = load_element(find_element(args.name, lib))
            print("OK: %s is a valid %s element" % (args.name, el["type"]))
        elif args.cmd == "render":
            folder = find_element(args.name, lib)
            el = load_element(folder)
            render_element(el, folder, quiet=False)
    except ElementError as e:
        print("ui_library: ERROR: %s" % e, file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
