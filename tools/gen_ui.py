#!/usr/bin/env python3
"""gen_ui.py - generate MPC "Plugin Skins" (TUI.json + Q-Links.json) for a plugin.

Usage:
    gen_ui.py --params build/params.json [--ui ui.json] --out "<output folder>/Plugin Skins"
              [--assets-dir skins-assets]

Inputs
    params.json   dumped by host_sim from the native build (parameter names, kinds, choices).
    ui.json       OPTIONAL layout spec. Without it, pages of 16 parameters are generated in
                  index order, named "1", "2", ...
    --kit-cache   OPTIONAL directory where the rendered film-strip kit (tools/make_ui_kit.py) is
                  cached between builds; without it the kit is rendered into the output folder.

Output
    TUI.json      the scripted UI: one tab per page, a 4 x 4 grid of controls per tab.
    Q-Links.json  maps the 16 hardware Q-Link knobs of every tab to parameter indices.
    *.png         the film-strip kit assets used by "knob", "fader" and "switch" widgets.

The JSON written here mirrors the shapes the MPC firmware expects, including the DUPLICATE
"version" keys inside the KnobOverlay / MenuOverlay widget data. Python's json module cannot
write duplicate keys, so this file carries its own tiny ordered-pairs JSON writer.

Standard library only; Python 3.9+.
"""

import argparse
import copy
import difflib
import hashlib
import json
import math
import os
import re
import shutil
import struct
import sys

# --------------------------------------------------------------------------------------------
# Layout constants (1280 x 628 tab area, 4 x 4 grid, reading order)
# --------------------------------------------------------------------------------------------
SLOT_X = [23, 343, 663, 983]
SLOT_Y = [45, 196, 346, 497]
SLOT_W, SLOT_H = 278, 107
QLINK_BOUNDS = ["38 0 248 624", "358 0 248 624", "678 0 248 624", "998 0 248 624"]   # column banks
QLINK_ROW_BOUNDS = ["8 %d 1268 137" % (y - 15) for y in [45, 196, 346, 497]]            # row banks, top row first
# How a model with 4 Q-Links (MPC One, Live) steps through a page's 16: a column at a time or a row at a time.
QLINK_BANKS = {"columns": ("Column", QLINK_BOUNDS), "rows": ("RowTopDown", QLINK_ROW_BOUNDS)}
MAX_CONTROLS_PER_PAGE = 16
# An "8x4" page shows 32 compact slots on one screen: 8 columns, 4 rows. The Q-Links reach them in four 2 x 4
# sections (top left, top right, bottom left, bottom right). Each section is a sub-tab of the page's function key
# that draws the same screen with its own Q-Link map, so the page button moves the knobs to the next section and
# the Q-Link button flips between the section's two rows. A small gap separates the halves and the row pairs.
GRIDS = ("4x4", "8x4", "10x4", "8x6", "8x7")
MAX_CONTROLS_8X4 = 32
SLOT8_W, SLOT8_H = 150, 130
SLOT8_X = [10 + c * 156 + (12 if c >= 4 else 0) for c in range(8)]
SLOT8_Y = [16 + r * 148 + (12 if r >= 2 else 0) for r in range(4)]
# A "10x4" page shows 40 compact slots: 10 columns, 4 rows. The Q-Links reach them in three sections of up to four
# columns (1-4, 5-8, 9-10), each a full 4 x 4 Q-Link map whose banks are its columns (bank 1 the section's left
# column: Q13, Q9, Q5, Q1). The page button moves to the next section and the Q-Link button steps through its
# columns; the last section has two columns, so two banks. A small gap separates the column pairs (drawing only).
SLOT86_HALF = 62
SLOT86_Y = [SLOT8_Y[0], SLOT8_Y[1], SLOT8_Y[1] + SLOT86_HALF + 6, SLOT8_Y[2], SLOT8_Y[2] + SLOT86_HALF + 6, SLOT8_Y[3]]
# "8x7": the 8x4 top and bottom rows with five half rows (56 px) spaced evenly between them.
SLOT87_HALF = 56
_g87 = (SLOT8_Y[3] - SLOT8_Y[0] - SLOT8_H - 5 * SLOT87_HALF) / 6.0
SLOT87_Y = [SLOT8_Y[0]] + [int(round(SLOT8_Y[0] + SLOT8_H + _g87 * (k + 1) + SLOT87_HALF * k)) for k in range(5)] + [SLOT8_Y[3]]
SLOT10_W, SLOT10_H = 120, 130
SLOT10_X = [10 + (c // 2) * 254 + (c % 2) * 124 for c in range(10)]
SLOT10_Y = [20 + r * 150 for r in range(4)]
WIDGETS_8X4 = ("knob", "button", "switch", "empty", "text", "plotter", "meter", "envelope", "path", "readout")   # the compact slot is too narrow for the rest
# (a switch only as an on/off toggle: a choice switch's segments are too wide)
NAME_FONT_MAX_8X4 = 20
COMPACT_MARK = "!c"   # starts the end of a compact control's definition key, "!c8" or "!c10" (see Control.definition_key, build_tui)
# The compact grids: columns, slot size, slot positions, Q-Link sections, how a section banks, the definition mark.
COMPACT_GRIDS = {
    "8x4": {"cols": 8, "slot": (SLOT8_W, SLOT8_H), "xs": SLOT8_X, "ys": SLOT8_Y, "sections": 4, "banks": "rows", "mark": "!c8",
            "shape": "2 x 4"},
    # "8x6": the 8x4 page with its two middle rows split in half (rows 2-5 are 62 px tall). The top and bottom rows keep
    # the 8x4 slot (and its component definitions); the half rows take display widgets only (a readout field, say).
    "8x6": {"cols": 8, "rows": 6, "slot": (SLOT8_W, SLOT8_H), "xs": SLOT8_X, "ys": SLOT86_Y, "half": (1, 2, 3, 4),
            "half_h": SLOT86_HALF, "sections": 4, "banks": "rows", "mark": "!c8", "slot_grid": "8x4", "shape": "8 x 6"},
    # "8x7": like "8x6" with five evenly spaced half rows (rows 2-6, 56 px tall) between the top and bottom rows.
    "8x7": {"cols": 8, "rows": 7, "slot": (SLOT8_W, SLOT8_H), "xs": SLOT8_X, "ys": SLOT87_Y, "half": (1, 2, 3, 4, 5),
            "half_h": SLOT87_HALF, "sections": 4, "banks": "rows", "mark": "!c8", "slot_grid": "8x4", "shape": "8 x 7"},
    "10x4": {"cols": 10, "slot": (SLOT10_W, SLOT10_H), "xs": SLOT10_X, "ys": SLOT10_Y, "sections": 3, "banks": "columns",
             "mark": "!c10", "shape": "4 x 4"},
}
MAX_TABS = 32   # the TUI allows 32 tabs in all, sub-tabs included
MAX_PAGES = 32
FONT_NAME = "Titillium Web"

# Optional "style" colours with no default: knobValue is the value text on a knob drawn from the kit (or the
# generic knob), for a kit whose knob face is light (acidbox-midnight's yellow) - without it, the "text" colour.
# switchOffText is the caption on an unlit segment of a 2 to 4 way switch (the lit one keeps "text").
STYLE_EXTRA_KEYS = ("knobValue", "switchOffText")

DEFAULT_STYLE = {
    "background": "ff1e1d1e",
    "accent": "ffd31145",
    "text": "ffffffff",
    "muted": "ff6a6a6c",
}

WIDGETS = ("slider", "knob", "fader", "switch", "button", "empty", "text", "plotter", "meter", "envelope", "path", "readout")
# Widgets the MPC draws itself from data. They have no hardware Q-Link, and may set their own size ("w", "h").
DISPLAY_WIDGETS = ("plotter", "meter", "envelope", "path", "readout")
# A readout: a dark panel showing a parameter's value text (a preset name, a message), in its own font and colour.
READOUT_COLOUR = "ffff2a20"      # LED red
READOUT_FILL, READOUT_EDGE = "ff0b0b0c", "ff3a3a3d"
OVERLAYS = ("knob", "menu")
POLARITIES = ("auto", "unipolar", "bipolar")
CONTROL_KEYS = ("param", "widget", "visibleWhen", "dimWhen", "labelPos", "text", "overlay", "polarity", "min", "max", "label", "element", "labelStyle", "x", "y",
                "dx", "dy", "w", "h", "envelope", "params", "path", "colour", "opacity", "scale", "steps",
                "historyTime", "skipFrames", "panelColour", "edgeColour", "touch")
MIN_BOX = 20   # smallest width or height of a display widget's box, in px
NAME_BAND = 28   # a display widget's name sits in a band this tall under it
# Envelope types and the stages each has, in the order TUI.json lists their handles (docs/ui-reference.md 6.13).
ENV_STAGE_ORDER = ("delay", "attack", "hold", "decay1", "level1", "decay", "sustain", "fade", "release", "decayFromEnd")
ENV_TYPES = {
    "AD": ("attack", "decay", "decayFromEnd"),
    "AHDS": ("attack", "hold", "decay", "sustain"),
    "ADSR": ("attack", "decay", "sustain", "release"),
    "AHDSR": ("attack", "hold", "decay", "sustain", "release"),
    "ADSFR": ("attack", "decay", "sustain", "fade", "release"),
    "DADSR": ("delay", "attack", "decay", "sustain", "release"),
    "DAHDSR": ("delay", "attack", "hold", "decay", "sustain", "release"),
    "DADDSR": ("delay", "attack", "decay1", "level1", "decay", "sustain", "release"),
}
# The MPC's fonts (docs/ui-reference.md 1.5). There is no way to ship another font; an unknown name draws as Titillium Web.
FONTS = ("Titillium Web", "Roboto", "Nexa")
FONT_STYLES = ("Thin", "ThinItalic", "Light", "LightItalic", "Book", "BookItalic", "Regular", "Italic", "Medium",
               "SemiBold", "SemiBoldItalic", "Bold", "BoldItalic", "Black")
LABEL_STYLE_KEYS = ("font", "style", "size", "align", "dx", "dy", "colour")
LABEL_STYLE_WIDGETS = ("knob", "fader", "switch", "button", "readout")   # the widgets whose name label the generator draws (a readout: its text)
# Which library element type each widget may use (ui_library.TYPES); "text" uses a "label" element.
ELEMENT_FOR_WIDGET = {"knob": "knob", "fader": "fader", "switch": "switch", "button": "button", "slider": "slider", "text": "label",
                      "meter": "meter", "plotter": "plotter", "envelope": "envelope", "path": "path"}
LABEL_JUSTIFY = {"left": "left", "right": "right", "centre": "horizontallyCentred verticallyCentred"}
LABEL_MAX = 24   # longest on-screen label a control may have
PLOTTER_HISTORY_SECONDS = 4.0
PAGE_KEYS = ("name", "controls", "background", "backgroundTile", "backgroundScale", "art", "groups", "qlinks", "qlinkBanks", "sequencer", "sequencerOptions", "layout", "qlinkBounds", "grid", "sections", "displays", "banks", "bankOptions",
             "drawnButtons")
# A page's "displays": a picture drawn by the plugin through display-only parameters, one per column (a scope, a graph).
DISPLAY_KEYS = ("type", "param", "count", "every", "x", "y", "w", "h", "title", "colour", "fill", "divisions", "lines", "marker",
                "visibleWhen", "direction", "qlink")
DISPLAY_DIRECTIONS = ("Up", "UpDown")   # Meter directions a display's columns may use
DISPLAY_LINE_KEYS = ("value", "label", "strong")
DISPLAY_TITLE_BAND = 30   # the columns sit below the title, inside the frame
DISPLAY_BOTTOM = 8
DISPLAY_MAX_COLUMNS = 1024
LAYOUTS = ("grid", "free")
TAB_W, TAB_H = 1280, 628
BANK_MARGIN = 6   # how far a free page's Q-Link bank rectangle reaches beyond the controls it encloses
GROUP_KEYS = ("x", "y", "w", "h", "label", "labelStyle")
GROUP_LABEL_MAX = 40
GROUP_RADIUS = 12   # corner radius of a group outline, in pixels
GROUP_STROKE = 2    # outline thickness, in pixels
ART_KEYS = ("image", "x", "y", "w", "h", "tile", "scale", "visibleWhen")
MAX_TILES = 400   # per picture; each tile is one Image component on the tab
UI_KEYS = ("pages", "style", "kit", "knobImage", "knobFrames", "drawnBy")
# "drawnBy": {"param": ..., "index": n} names a two-value parameter. While it is at n, the plugin draws its own pages
# (a screen overlay, plugins/AlphaBox): every control on them is hidden, and a clear twin in its place takes the
# touches (see twin_entries). Pictures without their own "visibleWhen" hide too.
DRAWN_BY = [None]   # (Param, index) or None
KIT_KEYS = ("theme", "accent")
KIT_WIDGETS = ("knob", "fader", "switch", "button")
MAX_SWITCH_CHOICES = 4
BIPOLAR_ZERO_RE = re.compile(r"^[+-]?0*(\.0+)?\s*[^0-9.]*$")

# Segment buttons for choice switches: (asset width, x positions in the slot) per choice count.
SEGMENTS = {2: (122, [15, 141]), 3: (80, [15, 99, 183]), 4: (58, [15, 77, 139, 201])}


def parse_qlinks(spec, table, where):
    """A page's Q-Link overrides: {"1": "Cutoff", "5": null, ...}. Keys are Q-Link numbers 1..16, values a parameter
    name or null (the knob does nothing on this page). Q-Links not listed drive the control in their slot."""
    if not isinstance(spec, dict):
        fail(where, 'must be an object like {"1": "Cutoff", "5": null}: Q-Link number -> parameter name, or null for none')
    out = {}
    for k, v in spec.items():
        if not (isinstance(k, str) and k.isdigit() and 1 <= int(k) <= 16):
            fail(where, 'has the key %s; keys are Q-Link numbers "1" to "16"' % json.dumps(k))
        out[int(k)] = None if v is None else table.lookup(v, '%s["%s"]' % (where, k))
    return out


def slot_qlink(row, col):
    """Hardware Q-Link number (1..16) for grid slot (row, col), both 0-based."""
    return 13 + col - 4 * row


MAX_SECTIONS = 8   # sub-tabs one function key can have (fnKeySubIndex 0..7)
SECTION_KEYS = ("name", "qlinks")
SECTION_NAME_MAX = 40


def default_section_banks(grid):
    """A compact page's Q-Link sections when ui.json gives no "sections": per section, its banks, each the slot
    indices (0-based, reading order) its four Q-Links drive in knob order. 8x4: four 2 x 4 blocks (top left, top
    right, bottom left, bottom right), whose rows are the banks. 10x4: columns 1-4, 5-8 and 9-10, whose columns are
    the banks (the last section has two)."""
    if grid == "10x4":
        return [[[r * 10 + c for r in range(4)] for c in range(4 * s, min(4 * s + 4, 10))] for s in range(3)]
    out = []
    for s in range(4):
        r0, c0 = (s // 2) * 2, (s % 2) * 4
        out.append([[r * 8 + c0 + k for k in range(4)] for r in (r0, r0 + 1)])
    return out


def parse_sections(spec, table, where):
    """A compact page's own Q-Link sections: [{"name": "Osc", "qlinks": {"13": "Coarse", ...}}, ...]. Each section is
    one press of the page button (a sub-tab drawing the same screen); its "qlinks" say what each Q-Link drives there,
    and Q-Links not listed drive nothing."""
    if not isinstance(spec, list) or not 1 <= len(spec) <= MAX_SECTIONS:
        fail(where, "must be an array of 1 to %d sections (the page button steps through them)" % MAX_SECTIONS,
             'For example [{"name": "Osc", "qlinks": {"13": "Coarse", "9": "Fine"}}].')
    out = []
    for si, s in enumerate(spec):
        w = "%s[%d]" % (where, si)
        if not isinstance(s, dict):
            fail(w, 'must be an object like {"name": "Osc", "qlinks": {"13": "Coarse"}}')
        check_keys(w, s, SECTION_KEYS)
        name = s.get("name", "")
        if not isinstance(name, str) or len(name) > SECTION_NAME_MAX:
            fail(w, '"name" must be text of at most %d characters (it is only shown in the editor)' % SECTION_NAME_MAX)
        qlinks = parse_qlinks(s.get("qlinks", {}), table, w + ' "qlinks"')
        out.append({"name": name, "qlinks": {q: p for q, p in qlinks.items() if p is not None}, "bank_slots": None})
    return out


# --------------------------------------------------------------------------------------------
# Ordered JSON with duplicate keys
# --------------------------------------------------------------------------------------------
class Obj(list):
    """A JSON object as an ordered list of (key, value) pairs. Keys may repeat."""


def obj(*pairs):
    return Obj(pairs)


def dump_json(value, indent=0):
    """Pretty-print like json.dumps(indent=4) but accepting Obj (ordered, duplicate keys)."""
    pad = " " * indent
    inner_pad = " " * (indent + 4)
    if isinstance(value, Obj):
        if not value:
            return "{}"
        parts = [inner_pad + json.dumps(str(k)) + ": " + dump_json(v, indent + 4) for k, v in value]
        return "{\n" + ",\n".join(parts) + "\n" + pad + "}"
    if isinstance(value, dict):
        return dump_json(Obj(value.items()), indent)
    if isinstance(value, (list, tuple)):
        if not value:
            return "[]"
        parts = [inner_pad + dump_json(v, indent + 4) for v in value]
        return "[\n" + ",\n".join(parts) + "\n" + pad + "]"
    if isinstance(value, bool):
        return "true" if value else "false"
    if value is None:
        return "null"
    if isinstance(value, int):
        return str(value)
    if isinstance(value, float):
        return repr(value)
    return json.dumps(value, ensure_ascii=False)


# --------------------------------------------------------------------------------------------
# Errors
# --------------------------------------------------------------------------------------------
class UiError(Exception):
    """A problem in ui.json / params.json, with a message aimed at whoever edits ui.json."""


def fail(where, msg, *hints):
    text = "ERROR in %s: %s" % (where, msg) if where else "ERROR: " + msg
    for h in hints:
        if h:
            text += "\n  " + h
    raise UiError(text)


# --------------------------------------------------------------------------------------------
# params.json
# --------------------------------------------------------------------------------------------
class Param:
    def __init__(self, index, name, kind, choices, default=None, display=""):
        self.index = index
        self.name = name
        self.kind = kind
        self.choices = choices  # list of labels for choice/bool kinds, else None
        self.default = default  # normalised default (0..1) when known
        self.display = display  # display text at the default value
        self.texts = None       # its text at evenly spaced values across the range (no list of values), or None
        self.automatable = True  # False for display-only parameters (plotters, meters)

    @property
    def looks_bipolar(self):
        """A continuous parameter whose default sits at the centre and reads as zero ("0", "0.0 dB", "+0 st")."""
        if self.is_discrete or not isinstance(self.default, (int, float)):
            return False
        return abs(self.default - 0.5) <= 0.01 and bool(BIPOLAR_ZERO_RE.match(self.display.strip()))

    @property
    def handle(self):
        return "Parameter %d" % self.index

    @property
    def is_discrete(self):
        return self.kind in ("choice", "bool")


def load_params(path):
    try:
        with open(path, "r", encoding="utf-8") as f:
            data = json.load(f)
    except OSError as e:
        fail(None, "cannot read params.json: %s" % e,
             "params.json is produced by the build (host_sim <native lib> dump). Run tools/build.py first.")
    except ValueError as e:
        fail(path, "not valid JSON (%s)" % e)
    if not isinstance(data, dict) or not isinstance(data.get("params"), list):
        fail(path, 'expected an object with a "params" array (as written by host_sim dump).')
    params = []
    for i, p in enumerate(data["params"]):
        if not isinstance(p, dict) or "name" not in p:
            fail(path, "params[%d] is not an object with a \"name\"" % i)
        index = p.get("index", i)
        if not isinstance(index, int):
            fail(path, "params[%d].index must be an integer" % i)
        kind = p.get("kind") or "float"
        choices = p.get("choices")
        if kind == "bool":
            if not (isinstance(choices, list) and len(choices) == 2):
                choices = ["Off", "On"]
        elif kind == "choice":
            if not (isinstance(choices, list) and len(choices) >= 1):
                fail(path, 'params[%d] ("%s") has kind "choice" but no "choices" list' % (i, p["name"]))
        else:
            choices = None
        default = p.get("default")
        params.append(Param(index, str(p["name"]), kind, [str(c) for c in choices] if choices else None,
                            default if isinstance(default, (int, float)) and not isinstance(default, bool) else None,
                            str(p.get("display", ""))))
        params[-1].automatable = p.get("automatable", True) is not False
        if isinstance(p.get("texts"), list) and len(p["texts"]) >= 2 and not choices:
            params[-1].texts = [str(t) for t in p["texts"]]
    if not params:
        fail(path, "the plugin reports no parameters; there is nothing to lay out.",
             "Add parameters with addParam() in the plugin source, or use --no-ui in build.py.")
    return params


class ParamTable:
    def __init__(self, params):
        self.params = params
        self.by_name = {}
        self.by_lower = {}
        for p in params:
            self.by_name.setdefault(p.name, p)
            self.by_lower.setdefault(p.name.lower(), p)

    def find(self, name):
        """The parameter with this name, or None (for parts of a page that are drawn only when the plugin has them)."""
        return self.by_name.get(name) or self.by_lower.get(name.lower())

    def lookup(self, name, where):
        if not isinstance(name, str):
            fail(where, '"param" must be a parameter name (a string), got %s' % json.dumps(name))
        p = self.by_name.get(name)
        if p is None:
            p = self.by_lower.get(name.lower())
        if p is None:
            names = [q.name for q in self.params]
            close = difflib.get_close_matches(name, names, n=3, cutoff=0.5)
            fail(where, 'unknown parameter "%s".' % name,
                 "Available parameter names (from params.json): " + ", ".join('"%s"' % n for n in names),
                 ("Did you mean " + " or ".join('"%s"' % c for c in close) + "?") if close else "")
        return p


# --------------------------------------------------------------------------------------------
# ui.json
# --------------------------------------------------------------------------------------------
class Control:
    def __init__(self, widget, param=None, text=None, visible=None, overlay="knob", polarity="auto", plot_range=None, label=None):
        self.widget = widget      # slider | knob | fader | switch | empty | text | plotter
        self.param = param        # Param or None
        self.text = text          # for widget "text"
        self.visible = visible    # None or (Param, choiceIndex)
        self.dim = None           # "dimWhen": None or (Param, choiceIndex, negated): a 50 % dark panel over the control then
                                  # (a readout is drawn at 50 % instead, so it keeps its touches)
        self.overlay = overlay    # knob | menu
        self.polarity = polarity  # auto | unipolar | bipolar (knob and fader only)
        self.plot_range = plot_range  # plotter only: (min, max) of the value it draws
        self.label = label        # on-screen name, or None to show the parameter's name
        self.label_style = None   # {font, style, size, align, dx, dy} for the name label, or None for the default
        self.element = None       # name of a ui-library element, or None for the kit
        self.scale = 100          # the element drawn at this percentage of its size (knob, button, fader)
        self.element_def = None   # its validated element.json (ui_library.load_element)
        self.element_assets = None  # its rendered assets: key -> (file, frames, (w, h))
        self.ticks_asset = None     # (file, w, h) of the ticks picture once it is copied into Plugin Skins/
        self.ticks_pos = (0, 38)    # a fader's ticks, from the strip's top-left corner (ui_library.fader_ticks_pos)
        self.knob_size = 77         # the knob's diameter in px, for placing ticks round it
        self.steps = False          # "steps": one data-wheel step per value the parameter shows (its own texts)
        self.pos = None             # (x, y) of the control's 278 x 107 box on a "free" page, or None for its grid slot
        self.offset = (0, 0)        # "dx", "dy": px the control moves from its grid slot (right and down; grid pages only)
        self.value_strip = None     # (file, frames, size): this control's own knob strip with a value display
        self.display = None         # (file, frames, x, y, w, h): a value display in place of the value text
        self.size = (SLOT_W, SLOT_H)  # the control's box; a display widget may set its own ("w", "h")
        self.compact = None         # "8x4" or "10x4" on a compact page: a smaller slot with its own definition
        self.env_type = None        # envelope: its type (ENV_TYPES)
        self.env_params = None      # envelope: stage -> Param, or None for a stage left unbound
        self.path = None            # path: its description (ui_library.parse_path), colour and opacity
        self.path_colour = None
        self.path_opacity = None
        self.meter_files = None     # meter: (unlit, lit) picture files in Plugin Skins/
        self.touch = None           # "touch" (with "drawnBy"): ((x, y, w, h), cols) of the clear twin

    @property
    def is_display(self):
        return self.widget in DISPLAY_WIDGETS

    @property
    def takes_qlink(self):
        """A control a Q-Link turns: not a display, except a readout that is also a list selector."""
        return not self.is_display or (self.widget == "readout" and getattr(self, "field", False))

    @property
    def bipolar(self):
        if self.polarity == "bipolar":
            return True
        if self.polarity == "unipolar":
            return False
        return self.param is not None and self.param.looks_bipolar

    @property
    def definition(self):
        """Name of the reusable component definition this control instantiates."""
        if self.widget in DISPLAY_WIDGETS:
            return None   # drawn directly in the tab, not from a reusable definition
        if self.widget == "switch":
            return "toggle" if self.param.kind == "bool" or len(self.param.choices) == 1 else "radio%d" % len(self.param.choices)
        if self.widget == "button":
            return "button"
        pol = "Bi" if self.bipolar else "Uni"
        # A slider with a library element is a film-strip bar; without one it is the MPC's own slider bar.
        base = {"slider": "bar" + pol if self.element else "sliderWithFocus", "knob": "knob" + pol, "fader": "fader" + pol}[self.widget]
        return base + ("Menu" if self.overlay == "menu" else "")

    @property
    def element_key(self):
        """The element's name, or the name of its resized copy when the control has a "scale"."""
        if self.scale == 100:
            return self.element
        import ui_library
        return ui_library.scaled_name(self.element, self.scale)

    @property
    def definition_key(self):
        """Component definition name. A custom label needs its own definition, because the name
        is drawn inside it. The part before '@' is the base definition (see build_tui)."""
        key = self.definition
        if self.element and self.widget != "text":
            key += "#" + self.element_key   # a library element draws its own pictures
            if self.value_strip:
                key += "$" + self.value_strip[0]   # ... and a value display is drawn for this parameter's values
            elif self.display:
                key += "$" + self.display[0]
        if self.label is not None and self.widget != "slider":
            key += "@" + self.label
        if self.label_style:
            # A styled name needs its own definition too; '~' and a short hash of the style mark it (see build_tui).
            key += "~" + hashlib.sha1(json.dumps(self.label_style, sort_keys=True).encode("utf-8")).hexdigest()[:8]
        if self.compact:
            key += COMPACT_GRIDS[self.compact]["mark"]   # a compact slot is drawn smaller, so it has its own definition
        return key

    @property
    def tui_key(self):
        """The definition's name as written to TUI.json (see tui_key)."""
        return tui_key(self.definition_key)


def tui_key(name):
    """A definition name safe for the MPC: letters and digits only. definition_key marks an element, a label and
    a label style with '#', '@' and '~' (build_tui reads them back); a skin whose definitions were named that way
    showed a blank screen on an MPC One, so those names are written as the base name plus a short hash."""
    if name.isalnum() and name.isascii():
        return name
    base = name.split(COMPACT_MARK)[0].split("@")[0]   # "!c8" / "!c10".split("~")[0].partition("#")[0].partition("$")[0]
    return base + hashlib.sha1(name.encode("utf-8")).hexdigest()[:8]


class Page:
    def __init__(self, name, controls, background=None, art=None, background_tile=False, background_scale=100, groups=None,
                 qlinks=None, qlink_banks="columns", sequencer=None, seq_opts=None):
        self.name = name
        self.seq_opts = seq_opts        # a sequencer page's look (see seq_options), or None
        self.sequencer = sequencer      # None, or {role: Param} for a step-sequencer page (see SEQ_ROLES)
        self.qlink_banks = qlink_banks  # "columns" (bank 1 = left column) or "rows" (bank 1 = top row)
        self.controls = controls  # list of Control, at most 16, in reading order
        self.qlinks = qlinks or {}  # Q-Link number (1..16) -> Param, or None for no parameter; others follow the slots
        self.background_tile = background_tile   # True: repeat the background picture as tiles
        self.background_scale = background_scale  # tile size as a percentage of the picture's own size
        self.background = background  # file name of a full-tab image, or None
        self.art = art or []          # [(file, x, y, w, h)] decorations, drawn under the controls
        self.groups = groups or []    # outlines around related controls, drawn under the controls
        self.layout = "grid"          # "grid": controls sit in the 4 x 4 slots. "free": a control may give its own x, y
        self.qlink_bounds = None      # None: automatic. "off": no bank highlight. Or four (x, y, w, h), one per bank
        self.grid = "4x4"             # "4x4" (16 slots), "8x4" (32 compact slots) or "10x4" (40): see tab_pages
        self.is_section = False       # True for one of a compact page's Q-Link sections (sub-tabs)
        self.sub = 0                  # a section's 0-based sub-tab number (and section number)
        self.sections = None          # a compact page's own sections (parse_sections), or None for the grid's default
        self.section = None           # on a section tab: {"qlinks": {q: Param}, "bank_slots": [[slot, ...], ...] or None}
        self.displays = []            # "displays": pictures drawn through display-only parameters (parse_displays)

    def section_list(self):
        """The page's Q-Link sections: its own, or the grid's default ones built from the slots."""
        if self.sections is not None:
            return self.sections
        out = []
        for banks in default_section_banks(self.grid):
            qlinks = {}
            for b, slots in enumerate(banks):
                for q, i in zip(bank_qlinks(self, b), slots):
                    ctl = self.controls[i] if i < len(self.controls) else None
                    if ctl is not None and ctl.param is not None and ctl.takes_qlink:   # display-only: no hardware knob
                        qlinks[q] = ctl.param
            out.append({"name": "", "qlinks": qlinks, "bank_slots": banks})
        return out

    def slot_pos(self, i):
        """Top-left corner of control i's box: its own place on a free page, else its grid slot moved by its offset."""
        ctl = self.controls[i] if i < len(self.controls) else None
        if ctl is not None and self.layout == "free" and ctl.pos is not None:
            return ctl.pos
        dx, dy = ctl.offset if ctl is not None else (0, 0)
        g = COMPACT_GRIDS.get(self.grid)
        if g:
            row, col = divmod(i, g["cols"])
            return g["xs"][col] + dx, g["ys"][row] + dy
        row, col = divmod(i, 4)
        return SLOT_X[col] + dx, SLOT_Y[row] + dy

    def tab_pages(self):
        """The tabs this page becomes. A 4 x 4 page is one tab. A compact page is one sub-tab of its function key
        per Q-Link section: its own "sections", or by default four on an "8x4" page (2 x 4 blocks: top left, top
        right, bottom left, bottom right) and three on a "10x4" page (columns 1-4, 5-8, 9-10). Every sub-tab draws the
        whole page; only its Q-Link map and bank highlight differ, so the screen stays the same while the knobs move."""
        if self.grid not in COMPACT_GRIDS:
            return [self]
        out = []
        for s, section in enumerate(self.section_list()):
            sec = copy.copy(self)
            sec.is_section, sec.sub, sec.section, sec.qlinks = True, s, section, {}
            out.append(sec)
        return out


def check_keys(where, d, allowed):
    for k in d:
        if k not in allowed:
            close = difflib.get_close_matches(k, allowed, n=1)
            fail(where, 'unknown key "%s".' % k,
                 "Allowed keys: " + ", ".join('"%s"' % a for a in allowed),
                 ('Did you mean "%s"?' % close[0]) if close else "")


def parse_visible_when(spec, table, where):
    if not isinstance(spec, dict):
        fail(where, '"visibleWhen" must be an object like {"param": "Mode", "choice": "Dual"} or {"param": "Mode", "index": 1}')
    check_keys(where, spec, ("param", "choice", "index"))
    if "param" not in spec:
        fail(where, '"visibleWhen" needs a "param" (the name of the choice/bool parameter it depends on)')
    p = table.lookup(spec["param"], where)
    if not p.is_discrete:
        fail(where, '"visibleWhen" parameter "%s" is kind "%s"; it must be a choice or bool parameter.' % (p.name, p.kind),
             "Only discrete parameters can drive IndexedEnabling. Choice/bool parameters: "
             + (", ".join('"%s"' % q.name for q in table.params if q.is_discrete) or "(none)"))
    if ("choice" in spec) == ("index" in spec):
        fail(where, '"visibleWhen" needs exactly one of "choice" (a label) or "index" (0-based number)')
    if "index" in spec:
        idx = spec["index"]
        if not isinstance(idx, int) or isinstance(idx, bool) or not (0 <= idx < len(p.choices)):
            fail(where, '"visibleWhen".index must be an integer in 0..%d for "%s" (choices: %s)'
                 % (len(p.choices) - 1, p.name, ", ".join('"%s"' % c for c in p.choices)))
        return (p, idx)
    label = spec["choice"]
    if not isinstance(label, str):
        fail(where, '"visibleWhen".choice must be a string label')
    if label in p.choices:
        return (p, p.choices.index(label))
    lowered = [c.lower() for c in p.choices]
    if label.lower() in lowered:
        return (p, lowered.index(label.lower()))
    fail(where, 'parameter "%s" has no choice "%s".' % (p.name, label),
         "Its choices are: " + ", ".join('"%s"' % c for c in p.choices))


def parse_control(spec, table, where):
    control = parse_control_body(spec, table, where)
    if isinstance(spec, dict) and "dimWhen" in spec:
        # Same form as visibleWhen. While the condition holds, a half-transparent black panel lies over the control's
        # slot, so it looks dimmed (e.g. a step's knob while that step is off). The panel is an Image: no touches.
        # A readout is drawn at half strength instead (panel, text and name), since a panel over a field would take
        # its touches. "not": true dims while the parameter is NOT at that choice.
        if control.widget in ("empty", "text") or (control.is_display and control.widget != "readout"):
            fail(where, '"dimWhen" applies to knob, fader, switch, button, slider and readout controls')
        dw = spec["dimWhen"]
        neg = isinstance(dw, dict) and dw.get("not", False)
        if not isinstance(neg, bool):
            fail(where + ' "dimWhen"', '"not" must be true or false')
        op = dw.get("opacity", 0.5) if isinstance(dw, dict) else 0.5
        if isinstance(dw, dict) and "opacity" in dw:
            if control.widget != "readout":
                fail(where + ' "dimWhen"', '"opacity" applies to a readout (other controls get a 50 % panel)')
            if isinstance(op, bool) or not isinstance(op, (int, float)) or not (0.05 <= op <= 0.95):
                fail(where + ' "dimWhen"', '"opacity" is how strongly a dimmed readout is drawn, 0.05 to 0.95, got %s' % json.dumps(op))
        dp, didx = parse_visible_when({k: v for k, v in dw.items() if k not in ("not", "opacity")} if isinstance(dw, dict) else dw, table, where + ' "dimWhen"')
        control.dim = (dp, didx, neg, float(op))
    if isinstance(spec, dict) and "touch" in spec:
        # With "drawnBy": where the clear twin takes touches, in px from the control's box. A switch's values share
        # that rectangle as a grid of "cols" columns, filled row by row (all in one row by default).
        t = spec["touch"]
        if not isinstance(t, dict):
            fail(where, '"touch" must be an object like {"x": 0, "y": 20, "w": 278, "h": 87, "cols": 1}')
        check_keys(where + ' "touch"', t, ("x", "y", "w", "h", "cols"))
        box = [t.get(k, d) for k, d in (("x", 0), ("y", 0), ("w", SLOT_W), ("h", SLOT_H))]
        if any(isinstance(v, bool) or not isinstance(v, int) for v in box) or box[2] < 8 or box[3] < 8:
            fail(where + ' "touch"', '"x", "y", "w" and "h" are whole px (w and h at least 8)')
        cols = t.get("cols")
        if cols is not None and (isinstance(cols, bool) or not isinstance(cols, int) or cols < 1):
            fail(where + ' "touch"', '"cols" is a whole number, at least 1')
        control.touch = (box, cols)
    if isinstance(spec, dict) and "element" in spec:
        element = spec["element"]
        if not isinstance(element, str) or not element:
            fail(where, '"element" must be the name of an element in ui-library/, got %s' % json.dumps(element))
        if control.widget not in ELEMENT_FOR_WIDGET:
            fail(where, '"element" applies to knob, fader, switch, button, slider, text, meter, plotter, envelope and path '
                 'controls (this one is "%s")' % control.widget)
        control.element = element
    if isinstance(spec, dict) and "scale" in spec:
        import ui_library
        sc = spec["scale"]
        lo, hi = ui_library.SCALE_RANGE
        if not isinstance(sc, int) or isinstance(sc, bool) or not lo <= sc <= hi:
            fail(where, '"scale" must be a whole percentage from %d to %d, got %s' % (lo, hi, json.dumps(sc)),
                 "It draws this control's element at that size: 100 is the element's own size.")
        if not control.element or control.widget not in ("knob", "button", "fader"):
            fail(where, '"scale" resizes a library element on a knob, button or fader; this control has %s.'
                 % ('no "element"' if not control.element else 'a "%s"' % control.widget),
                 "Give the control an element, or leave \"scale\" out.")
        control.scale = sc
    if isinstance(spec, dict) and "label" in spec:
        label = spec["label"]
        if not isinstance(label, str):
            fail(where, '"label" must be a string (the name shown on the MPC; "" hides the name), got %s' % json.dumps(label))
        lines = two_lines(label)
        if len(lines) > 2:
            fail(where, '"label" has %d lines; a name can have two (one line break, written \\n).' % len(lines))
        if any(len(ln) > LABEL_MAX for ln in lines):
            fail(where, '"label" has a line of %d characters; the most is %d per line.' % (max(len(ln) for ln in lines), LABEL_MAX),
                 'Shorten it, e.g. "label": "Cutoff", or break it in two with \\n.')
        label = "\n".join(lines)
        if control.widget in ("empty", "text", "path"):
            fail(where, '"label" does not apply to a "%s" control.' % control.widget)
        control.label = label.strip()   # the slider widget draws the parameter's own name, so it ignores this
    if isinstance(spec, dict) and "labelStyle" in spec:
        control.label_style = parse_label_style(spec["labelStyle"], control.widget, where)
    if isinstance(spec, dict) and ("w" in spec or "h" in spec):
        if not control.is_display:
            fail(where, '"w" and "h" apply to meter, plotter, envelope and path controls (this one is "%s"); '
                 'other controls take a %d x %d box' % (control.widget, SLOT_W, SLOT_H))
        size = []
        for k, top, dflt in (("w", TAB_W, SLOT_W), ("h", TAB_H, SLOT_H)):
            v = spec.get(k, dflt)
            if not isinstance(v, int) or isinstance(v, bool) or not MIN_BOX <= v <= top:
                fail(where, '"%s" must be a whole number of pixels from %d to %d, got %s' % (k, MIN_BOX, top, json.dumps(v)))
            size.append(v)
        control.size = tuple(size)
    if isinstance(spec, dict) and ("x" in spec or "y" in spec):
        if "x" not in spec or "y" not in spec:
            fail(where, '"x" and "y" go together: give both, or neither to keep the control in its grid slot.')
        pos = []
        w, h = control.size
        for k, top in (("x", TAB_W - w), ("y", TAB_H - h)):
            v = spec[k]
            if not isinstance(v, int) or isinstance(v, bool) or not 0 <= v <= top:
                fail(where, '"%s" must be a whole number from 0 to %d (the top-left corner of the control\'s %d x %d box, '
                     'in tab pixels), got %s' % (k, top, w, h, json.dumps(v)))
            pos.append(v)
        control.pos = tuple(pos)
    if isinstance(spec, dict) and ("dx" in spec or "dy" in spec):
        if control.widget == "empty":
            fail(where, '"dx" and "dy" do not apply to an "empty" slot.')
        off = []
        for k, top, way in (("dx", TAB_W, "right"), ("dy", TAB_H, "down")):
            v = spec.get(k, 0)
            if not isinstance(v, int) or isinstance(v, bool) or not -top <= v <= top:
                fail(where, '"%s" must be a whole number of pixels from %d to %d (how far the control moves %s from its '
                     'grid slot; negative goes the other way), got %s' % (k, -top, top, way, json.dumps(v)))
            off.append(v)
        control.offset = tuple(off)
    if isinstance(spec, dict) and "steps" in spec:
        if not isinstance(spec["steps"], bool):
            fail(where, '"steps" must be true or false, got %s' % json.dumps(spec["steps"]))
        if spec["steps"] and (control.param is None or control.widget not in ("knob", "fader", "slider")):
            fail(where, '"steps" applies to a knob, fader or slider with a parameter (this one is "%s")' % control.widget)
        control.steps = spec["steps"]
    return control


def parse_label_style(ls, widget, where, limits=None):
    """The name label's font, style, size (px), align and offset (dx, dy in px), checked. None when it sets nothing.
    The offset may be as large as the tab: a name moved past its slot's edge is drawn in the tab (restyle_name)."""
    limits = limits or (TAB_W, TAB_H)
    if widget is not None and widget not in LABEL_STYLE_WIDGETS:
        fail(where, '"labelStyle" applies to knob, fader, switch and button controls (this one is "%s").' % widget,
             "The slider bar draws the parameter's own name, and text controls take their style from a label element.")
    if not isinstance(ls, dict):
        fail(where, '"labelStyle" must be an object like {"font": "Roboto", "style": "Bold", "size": 24, "dy": 6}')
    check_keys(where, ls, LABEL_STYLE_KEYS)
    out = {}
    if "font" in ls:
        if ls["font"] not in FONTS:
            fail(where, '"labelStyle".font must be one of %s, got %s.' % (", ".join('"%s"' % f for f in FONTS), json.dumps(ls["font"])),
                 "The MPC has only these fonts; another name would silently draw as Titillium Web.")
        out["font"] = ls["font"]
    if "style" in ls:
        if ls["style"] not in FONT_STYLES:
            fail(where, '"labelStyle".style must be one of %s, got %s.' % (", ".join(FONT_STYLES), json.dumps(ls["style"])))
        out["style"] = ls["style"]
    if "size" in ls:
        v = ls["size"]
        if not isinstance(v, (int, float)) or isinstance(v, bool) or not 8 <= v <= 60:
            fail(where, '"labelStyle".size must be a number of px from 8 to 60, got %s.' % json.dumps(v))
        out["size"] = v
    if "align" in ls:
        if ls["align"] not in LABEL_JUSTIFY:
            fail(where, '"labelStyle".align must be "left", "centre" or "right", got %s.' % json.dumps(ls["align"]))
        out["align"] = ls["align"]
    if "colour" in ls:
        c = ls["colour"]
        if not (isinstance(c, str) and len(c) == 8 and all(ch in "0123456789abcdefABCDEF" for ch in c)):
            fail(where, '"labelStyle".colour must be an 8-digit ARGB hex string like "ffffffff", got %s.' % json.dumps(c))
        out["colour"] = c.lower()
    for k, lim in (("dx", limits[0]), ("dy", limits[1])):
        if k in ls:
            v = ls[k]
            if not isinstance(v, int) or isinstance(v, bool) or not -lim <= v <= lim:
                fail(where, '"labelStyle".%s must be a whole number of px from %d to %d, got %s.' % (k, -lim, lim, json.dumps(v)))
            if v:
                out[k] = v
    return out or None


def _get(o, key):
    return next(v for k, v in o if k == key)


def _set(o, key, value):
    for i, (k, _) in enumerate(o):
        if k == key:
            o[i] = (key, value)
            return
    o.append((key, value))


NAME_MIN_W = 24   # the narrowest a name's box gets when an offset pushes it against the slot's edge


def offset_name_box(x, w, dx, just, span=SLOT_W):
    """Where a name's box (x, w) goes when the name is offset by dx px: (x, w). The text moves by exactly dx
    whatever its alignment: the edge or centre it is aligned to moves, and the box is cut at the slot's sides
    instead of being stopped by them. (A box as wide as the slot could not move at all otherwise, which made
    the offset do nothing for a knob's name.) The same sums as devLabel() in tools/ui_editor.html.
    span: the width the box must stay in (the slot; the whole tab for a group's label)."""
    lo = lambda v, a, b: max(a, min(b, v))
    if just == "right":
        r = lo(x + w + dx, NAME_MIN_W, span)
        left = max(0, min(r - NAME_MIN_W, x + dx))
        return left, r - left
    if just == "centre":
        c2 = lo(2 * x + w + 2 * dx, NAME_MIN_W, 2 * span - NAME_MIN_W)   # twice the centre, to stay in whole numbers
        w2 = min(w, c2, 2 * span - c2)
        return (c2 - w2) // 2, w2
    left = lo(x + dx, 0, span - NAME_MIN_W)
    r = min(span, max(left + NAME_MIN_W, x + dx + w))
    return left, r - left


def two_lines(text):
    """A label's lines: split at line breaks, each trimmed, empty ones dropped."""
    return [ln.strip() for ln in str(text).replace("\r", "").split("\n") if ln.strip()]


def stack_lines(x, y, w, h, font_height, slot_h=SLOT_H):
    """The boxes of a two-line label that would sit in (x, y, w, h) as one line: two rows of the font's height, the
    pair centred on the one-line box and kept inside the slot's height. The same sums as devLabel() in
    tools/ui_editor.html."""
    lh = int(round(font_height))
    top = max(0, min(max(0, slot_h - 2 * lh), int(math.floor(y + h / 2.0 - lh + 0.5))))
    return (x, top, w, lh), (x, top + lh, w, lh)


def split_name_lines(comp):
    """A name label whose text has a line break becomes two labels, one under the other (the MPC's label draws one
    line). Called after restyle_name(), so the lines take the name's font, size, alignment and offset."""
    kids = _get(comp, "componentsData")
    for at, child in enumerate(kids):
        cd = _get(child, "componentData")
        if _get(cd, "name") != "name":
            continue
        data = _get(cd, "data")
        text = next((v for k, v in data if k == "text"), None)
        if not isinstance(text, str) or "\n" not in text:
            return
        lines = two_lines(text)[:2]
        if len(lines) < 2:
            _set(data, "text", lines[0] if lines else "")
            return
        b = _get(child, "bounds")
        x, y, w, h = (int(v) for v in _get(b, "bounds").split())
        height = _get(_get(_get(data, "textStyle"), "font"), "height")
        second = copy.deepcopy(child)
        for node, words, box in zip((child, second), lines, stack_lines(x, y, w, h, height)):
            _set(_get(_get(node, "componentData"), "data"), "text", words)
            _set(_get(node, "bounds"), "bounds", "%d %d %d %d" % box)
        _set(_get(second, "componentData"), "name", "name 2")
        kids.insert(at + 1, second)
        return


DETACHED_NAMES = {}   # definition key -> how its name is drawn in the tab instead (restyle_name); filled by build_tui
NAME_CHAR_W = 0.56    # an average character width on the generous side, as a fraction of the font height, for "does the name fit"


def name_text_w(texts, height):
    """About how wide the widest line of these names is drawn at this font height, in px (on the generous side)."""
    longest = max((len(ln) for t in texts for ln in (two_lines(t) or [""])), default=0)
    return int(math.ceil(longest * height * NAME_CHAR_W)) + 4


def definition_slot(key):
    """The slot size a component definition is drawn in: a compact grid's slot, or the 4 x 4 slot."""
    for g in sorted(COMPACT_GRIDS.values(), key=lambda g: -len(g["mark"])):   # "!c10" before "!c1…"-like marks
        if g["mark"] in key:
            return g["slot"]
    return SLOT_W, SLOT_H


def restyle_name(comp, ls, slot=(SLOT_W, SLOT_H), texts=()):
    """Applies a control's labelStyle to the name label inside its component definition: font, style, size and
    alignment, and an offset of (dx, dy) px. The offset moves the text from where its alignment puts it, and the
    label's box grows to fit a larger font.
    The MPC cuts off what a component draws outside its own box, so a name whose offset would push its text past the
    slot's edge (texts: the names the definition shows, to judge their width) is taken out of the definition and
    drawn in the tab instead: then the result is {"data", "x", "y", "w", "h", "dx", "dy", "just"} (the label's data,
    its box in the slot before the offset, and the offset), for tab_component. True: styled in place.
    False: the definition has no name label."""
    sw, sh = slot
    kids = _get(comp, "componentsData")
    for at, child in enumerate(kids):
        cd = _get(child, "componentData")
        if _get(cd, "name") != "name":
            continue
        ts = _get(_get(cd, "data"), "textStyle")
        font = _get(ts, "font")
        if "font" in ls:
            _set(font, "name", ls["font"])
        if "style" in ls:
            _set(font, "style", ls["style"])
        if "size" in ls:
            _set(font, "height", float(ls["size"]))
        if "align" in ls:
            _set(ts, "justification", LABEL_JUSTIFY[ls["align"]])
        if "colour" in ls:
            _set(ts, "colour", ls["colour"])
        b = _get(child, "bounds")
        x, y, w, h = (int(v) for v in _get(b, "bounds").split())
        if "size" in ls:
            h = min(sh, max(h, int(math.ceil(ls["size"] * 1.3))))
        j = str(_get(ts, "justification") or "")
        just = "right" if "right" in j.lower() else "centre" if "horizontallycentred" in j.lower() else "left"
        dx, dy = ls.get("dx", 0), ls.get("dy", 0)
        cx, cw = offset_name_box(x, w, dx, just, sw)
        ny = y + dy
        # In place only if the slot keeps the text where the offset puts it, whole: its aligned edge (or centre) where
        # it should be, the cut box still as wide as the text, and the box inside the slot's height.
        anchored = {"left": cx == x + dx, "right": cx + cw == x + w + dx}.get(just, abs((2 * cx + cw) - (2 * (x + dx) + w)) <= 1)
        wide = cw >= name_text_w(texts, float(_get(font, "height"))) if texts else cw == w
        if not (dx or dy) or (anchored and wide and 0 <= ny <= sh - h):   # an unmoved name stays as it always was
            _set(b, "bounds", "%d %d %d %d" % (cx, ny, cw, h))
            return True
        del kids[at]   # drawn in the tab instead (tab_component, detached_name_entries)
        return {"data": _get(cd, "data"), "x": x, "y": y, "w": w, "h": h, "dx": dx, "dy": dy, "just": just}
    return False


def detached_name_entries(ctl, i, sx, sy, det, invalidating):
    """The tab labels for a control whose name was moved past its slot's edge (restyle_name): the same label, at the
    same place relative to the control, cut at the tab's sides instead of the slot's. It is written as fixed text (the
    control's label, or its parameter's name), like a text control or a group's label, since the definition is shared
    by controls of other names; two lines become two labels, as in a definition (split_name_lines)."""
    ts = copy.deepcopy(_get(det["data"], "textStyle"))
    font = _get(ts, "font")
    words = ctl.label if ctl.label is not None and ctl.widget != "slider" else ctl.param.name
    bx, bw = det["x"], det["w"]
    grow = name_text_w([words], _get(font, "height")) - bw   # out of the slot, the box can be as wide as the name
    if grow > 0:
        bx -= {"left": 0, "right": grow}.get(det["just"], grow // 2)
        bw += grow
    x, w = offset_name_box(sx + bx, bw, det["dx"], det["just"], TAB_W)
    h = det["h"]
    y = max(0, min(TAB_H - h, sy + det["y"] + det["dy"]))
    lines = two_lines(words)[:2]
    boxes = stack_lines(x, y, w, h, _get(font, "height"), slot_h=TAB_H) if len(lines) == 2 else [(x, y, w, h)]
    out = []
    for n, (text, box) in enumerate(zip(lines or [""], boxes)):
        data = label_data("Text", _get(ts, "colour"), _get(font, "height"), _get(ts, "justification"), text)
        _set(data, "textStyle", copy.deepcopy(ts))   # its font, style and case as well
        out.append(entry("%s name%s" % (ctl.param.name, " %d" % (n + 1) if len(lines) == 2 else ""), "Label", data,
                         "%d %d %d %d" % box, "No", "Show", "Always", remap=[("Data", TEXT_HANDLE)], invalidating=invalidating))
    return out


def parse_control_body(spec, table, where):
    if isinstance(spec, str):
        if spec.strip().lower() == "empty" and spec not in table.by_name:
            return Control("empty")
        return Control("slider", param=table.lookup(spec, where))
    if not isinstance(spec, dict):
        fail(where, "each control must be a parameter name (string) or an object, got %s" % json.dumps(spec))
    check_keys(where, spec, CONTROL_KEYS)
    widget = spec.get("widget", "slider")
    if widget not in WIDGETS:
        fail(where, '"widget" must be one of %s, got %s' % (", ".join('"%s"' % w for w in WIDGETS), json.dumps(widget)))
    overlay = spec.get("overlay", "menu" if widget in ("switch", "button") else "knob")
    if overlay not in OVERLAYS:
        fail(where, '"overlay" must be "knob" or "menu", got %s' % json.dumps(overlay))
    polarity = spec.get("polarity", "auto")
    if polarity not in POLARITIES:
        fail(where, '"polarity" must be one of %s, got %s' % (", ".join('"%s"' % p for p in POLARITIES), json.dumps(polarity)))
    if "polarity" in spec and widget not in ("knob", "fader"):
        fail(where, '"polarity" only applies to "knob" and "fader" widgets (this control is a "%s")' % widget)
    visible = parse_visible_when(spec["visibleWhen"], table, where) if "visibleWhen" in spec else None
    if widget == "empty":
        return Control("empty", visible=visible)
    if widget != "plotter" and any(k in spec for k in ("historyTime", "skipFrames")):
        fail(where, '"historyTime" and "skipFrames" only apply to the "plotter" widget (this control is a "%s")' % widget)
    if widget != "plotter" and ("min" in spec or "max" in spec):
        fail(where, '"min" and "max" only apply to the "plotter" widget (this control is a "%s")' % widget)
    for k, owner in (("envelope", "envelope"), ("params", "envelope"), ("path", "path"), ("opacity", "path")):
        if k in spec and widget != owner:
            fail(where, '"%s" applies to a "%s" control (this one is a "%s")' % (k, owner, widget))
    if "colour" in spec and widget not in ("path", "readout"):
        fail(where, '"colour" applies to "path" and "readout" controls (this one is a "%s")' % widget)
    if widget == "text":
        text = spec.get("text")
        if not isinstance(text, str):
            fail(where, '"widget": "text" needs a "text" string (the heading to show in this slot)')
        return Control("text", text=text, visible=visible)
    if widget == "path":
        if "param" in spec:
            fail(where, 'a "path" is a drawing and binds no parameter; remove "param".')
        ctl = Control("path", visible=visible)
        if "path" in spec:
            import ui_library
            try:
                ui_library.parse_path(spec["path"])
            except ui_library.ElementError as e:
                fail(where, str(e))
            ctl.path = " ".join(spec["path"].split())
        elif "element" not in spec:
            fail(where, 'a "path" needs its shape: a "path" string like "m 0 0 l 100 0 l 100 50 z", or a path "element".')
        if "colour" in spec:
            c = spec["colour"]
            if not (isinstance(c, str) and len(c) == 8 and all(ch in "0123456789abcdefABCDEF" for ch in c)):
                fail(where, '"colour" must be an 8-digit ARGB hex string like "ff6a6a6c", got %s' % json.dumps(c))
            ctl.path_colour = c.lower()
        if "opacity" in spec:
            o = spec["opacity"]
            if not isinstance(o, (int, float)) or isinstance(o, bool) or not 0 <= o <= 1:
                fail(where, '"opacity" must be a number from 0 to 1, got %s' % json.dumps(o))
            ctl.path_opacity = float(o)
        return ctl
    if widget == "envelope":
        if "param" in spec:
            fail(where, 'an "envelope" binds one parameter per stage, in "params"; remove "param".',
                 'For example {"widget": "envelope", "envelope": "ADSR", "params": {"attack": "Attack", "decay": "Decay", '
                 '"sustain": "Sustain", "release": "Release"}}.')
        etype = spec.get("envelope", "ADSR")
        if etype not in ENV_TYPES:
            fail(where, '"envelope" must be one of %s, got %s' % (", ".join('"%s"' % t for t in ENV_TYPES), json.dumps(etype)))
        stages = ENV_TYPES[etype]
        given = spec.get("params")
        if not isinstance(given, dict) or not given:
            fail(where, '"params" must be an object naming the parameter of each stage, e.g. %s'
                 % json.dumps({s: s.capitalize() for s in stages}))
        bound = {}
        for k, v in given.items():
            if k not in stages:
                fail(where, '"params" key "%s" is not a stage of an %s envelope (its stages: %s)' % (k, etype, ", ".join(stages)))
            p = table.lookup(v, '%s "params".%s' % (where, k))
            if p.is_discrete:
                fail(where, 'the %s stage needs a continuous parameter; "%s" is kind "%s".' % (k, p.name, p.kind))
            bound[k] = p
        missing = [s for s in stages if s not in bound]
        if missing:
            print('gen_ui: NOTE: %s: the %s envelope has no parameter for %s; %s drawn unbound ("Invalid"), which is '
                  'not tested on the MPC.' % (where, etype, ", ".join(missing), "that stage is" if len(missing) == 1 else "those stages are"))
        ctl = Control("envelope", visible=visible)
        ctl.env_type = etype
        ctl.env_params = {s: bound.get(s) for s in stages}
        return ctl
    if "param" not in spec:
        fail(where, 'control needs a "param" (parameter name); use "widget": "empty" for a blank slot')
    param = table.lookup(spec["param"], where)
    if widget == "plotter":
        if param.is_discrete:
            fail(where, '"plotter" draws a continuous value; "%s" is kind "%s".' % (param.name, param.kind),
                 'Use "switch" for on/off or choice parameters.')
        lo, hi = spec.get("min", 0), spec.get("max", 1)
        if not all(isinstance(v, (int, float)) and not isinstance(v, bool) for v in (lo, hi)) or hi <= lo:
            fail(where, '"plotter" needs numeric "min" < "max" (the range of the value it draws), got min %s, max %s'
                 % (json.dumps(lo), json.dumps(hi)),
                 'Use the parameter\'s real range, e.g. {"param": "Out Level", "widget": "plotter", "min": 0, "max": 100}.')
        if param.automatable:
            print('gen_ui: NOTE: "%s" is automatable. A plotter should show a display-only parameter (automatable = false), '
                  'so the host does not treat it as a control.' % param.name)
        ht, sk = spec.get("historyTime"), spec.get("skipFrames")
        if ht is not None and (not isinstance(ht, (int, float)) or isinstance(ht, bool) or not 0.1 <= ht <= 60):
            fail(where, '"historyTime" is the seconds of trace the plotter keeps, 0.1 to 60, got %s' % json.dumps(ht))
        if sk is not None and (not isinstance(sk, int) or isinstance(sk, bool) or not 0 <= sk <= 60):
            fail(where, '"skipFrames" is how many screen frames the plotter skips between points (0 to 60, the MPC '
                 'default is 5), got %s' % json.dumps(sk))
        ctl = Control("plotter", param=param, visible=visible, plot_range=(float(lo), float(hi)))
        ctl.plot_history = (ht, sk)
        return ctl
    if widget == "readout":
        ctl = Control("readout", param=param, visible=visible)
        # "overlay" makes the readout a field: a touch focuses it (its Q-Link), a double tap opens the picker of a list
        # ("menu") or the large value editor ("knob").
        if "overlay" in spec:
            if overlay == "menu" and not param.is_discrete:
                fail(where, '"overlay": "menu" on a readout needs a list (choice) parameter; "%s" is kind "%s".' % (param.name, param.kind))
            ctl.overlay = overlay
            ctl.field = True
        if "labelPos" in spec:   # where its name goes: "bottom" (the default, a band under the box) or "top"
            if spec["labelPos"] not in ("top", "bottom"):
                fail(where, '"labelPos" is "top" or "bottom", got %s' % json.dumps(spec["labelPos"]))
            ctl.label_top = spec["labelPos"] == "top"
        if "colour" in spec:
            c = spec["colour"]
            if not (isinstance(c, str) and len(c) == 8 and all(ch in "0123456789abcdefABCDEF" for ch in c)):
                fail(where, '"colour" must be an 8-digit ARGB hex string like "ffff2a20", got %s' % json.dumps(c))
            ctl.path_colour = c.lower()
        for key in ("panelColour", "edgeColour"):   # the panel's fill and outline (default: near-black, dark grey)
            if key in spec:
                c = spec[key]
                if not (isinstance(c, str) and len(c) == 8 and all(ch in "0123456789abcdefABCDEF" for ch in c)):
                    fail(where, '"%s" must be an 8-digit ARGB hex string like "ff262a30", got %s' % (key, json.dumps(c)))
                setattr(ctl, "panel_fill" if key == "panelColour" else "panel_edge", c.lower())
        return ctl
    if widget == "meter":
        if param.is_discrete:
            fail(where, '"meter" draws a continuous value; "%s" is kind "%s".' % (param.name, param.kind))
        if param.automatable:
            print('gen_ui: NOTE: "%s" is automatable. A meter should show a display-only parameter (automatable = false) '
                  'that the plugin writes with setDisplayNormalised().' % param.name)
        return Control("meter", param=param, visible=visible)
    if widget == "button":
        # A button toggles: a bool, or a choice of exactly two values (unlit = the first, lit = the second), so a
        # button can stand in for a two-way switch.
        if param.kind != "bool" and not (param.is_discrete and len(param.choices) == 2):
            fail(where, '"button" needs a bool parameter or a choice of two values; "%s" is %s.'
                 % (param.name, "a choice of %d values" % len(param.choices) if param.is_discrete else 'kind "%s"' % param.kind),
                 'Use "switch" (2-4 values) or "slider" with "overlay": "menu" for a longer list.')
    if widget == "switch":
        if not param.is_discrete:
            fail(where, '"switch" needs a bool or choice parameter; "%s" is kind "%s".' % (param.name, param.kind),
                 'Use "knob" or "fader" for continuous parameters, or make the parameter a choiceParam()/boolParam() in the code.')
        if len(param.choices) > MAX_SWITCH_CHOICES:
            fail(where, '"switch" fits at most %d choices in a slot; "%s" has %d.' % (MAX_SWITCH_CHOICES, param.name, len(param.choices)),
                 'Use {"param": "%s", "widget": "slider", "overlay": "menu"} instead (a bar that steps through the choices with a menu on double-tap).' % param.name)
    return Control(widget, param=param, visible=visible, overlay=overlay, polarity=polarity)


def load_ui(path, table):
    try:
        with open(path, "r", encoding="utf-8") as f:
            data = json.load(f)
    except OSError as e:
        fail(None, "cannot read ui.json: %s" % e)
    except ValueError as e:
        fail(path, "not valid JSON (%s)" % e, "Check for trailing commas or comments; ui.json must be strict JSON.")
    if not isinstance(data, dict):
        fail(path, 'top level must be an object like {"pages": [...]}')
    check_keys(path, data, UI_KEYS)
    DRAWN_BY[0] = None
    if "drawnBy" in data:
        dp, didx = parse_visible_when(data["drawnBy"], table, path + ' "drawnBy"')
        if len(dp.choices) != 2:
            fail(path + ' "drawnBy"', 'the parameter needs exactly two values (the skin draws, the plugin draws); "%s" has %d'
                 % (dp.name, len(dp.choices)))
        DRAWN_BY[0] = (dp, didx)
    pages_spec = data.get("pages")
    if not isinstance(pages_spec, list) or not pages_spec:
        fail(path, '"pages" must be a non-empty array of pages ({"name": "...", "controls": [...]})')
    if len(pages_spec) > MAX_PAGES:
        fail(path, "%d pages given; the MPC supports at most %d tabs." % (len(pages_spec), MAX_PAGES))

    style = dict(DEFAULT_STYLE)
    if "style" in data:
        if not isinstance(data["style"], dict):
            fail(path + ' "style"', "must be an object of ARGB hex colours")
        check_keys(path + ' "style"', data["style"], tuple(DEFAULT_STYLE) + STYLE_EXTRA_KEYS)
        for k, v in data["style"].items():
            if not (isinstance(v, str) and len(v) == 8 and all(ch in "0123456789abcdefABCDEF" for ch in v)):
                fail(path + ' "style"', '"%s" must be an 8-digit ARGB hex string like "ff1e1d1e", got %s' % (k, json.dumps(v)))
            style[k] = v.lower()

    kit = parse_kit(data.get("kit"), path, "accent" in data.get("style", {}), style)

    knob_image = data.get("knobImage")
    if knob_image is not None and (not isinstance(knob_image, str) or not knob_image.strip()):
        fail(path, '"knobImage" must be a file name (a PNG film strip in the project\'s assets/ folder, which build.py copies into Plugin Skins/)')
    frames = data.get("knobFrames", 127)
    if not isinstance(frames, int) or isinstance(frames, bool) or frames < 2:
        fail(path, '"knobFrames" must be an integer >= 2 (number of frames in the film strip), got %s' % json.dumps(frames))

    pages = []
    for pi, pspec in enumerate(pages_spec):
        where = "%s pages[%d]" % (path, pi)
        if not isinstance(pspec, dict):
            fail(where, 'each page must be an object like {"name": "OSC", "controls": [...]}')
        check_keys(where, pspec, PAGE_KEYS)
        name = pspec.get("name", str(pi + 1))
        if not isinstance(name, str) or not name:
            fail(where, '"name" must be a non-empty string (the tab label)')
        if len(name) > 8:
            print('gen_ui: WARNING: %s name "%s" is longer than 8 characters and may be truncated on the tab.' % (where, name))
        grid = pspec.get("grid", "4x4")
        if grid not in GRIDS:
            fail(where, '"grid" must be "4x4", "8x4", "10x4", "8x6" or "8x7", got %s' % json.dumps(grid),
                 '"8x4" gives 32 slots in four 2 x 4 sections, "10x4" 40 slots in three sections of up to four columns; each section is a sub-tab of the page.')
        cg = COMPACT_GRIDS.get(grid)
        controls_spec = pspec.get("controls", [])
        if not isinstance(controls_spec, list):
            fail(where, '"controls" must be an array')
        max_controls = cg["cols"] * cg.get("rows", 4) if cg else MAX_CONTROLS_PER_PAGE
        if len(controls_spec) > max_controls:
            fail(where, "has %d controls but %s pages have at most %d slots." % (len(controls_spec), grid, max_controls),
                 "Split the controls over more pages (add another entry to \"pages\").")
        controls = [parse_control(c, table, "%s.controls[%d]" % (where, ci)) for ci, c in enumerate(controls_spec)]
        background = parse_image_name(pspec.get("background"), where + ' "background"')
        bg_tile = pspec.get("backgroundTile", False)
        if not isinstance(bg_tile, bool):
            fail(where, '"backgroundTile" must be true or false')
        bg_scale = parse_scale(pspec.get("backgroundScale", 100), where + ' "backgroundScale"')
        art = [parse_art(a, where + ".art[%d]" % ai, table) for ai, a in enumerate(pspec.get("art", []))]
        groups = [parse_group(g, where + ".groups[%d]" % gi) for gi, g in enumerate(pspec.get("groups", []))]
        qlinks = parse_qlinks(pspec.get("qlinks", {}), table, where + ' "qlinks"')
        qlink_banks = pspec.get("qlinkBanks", "columns")
        if qlink_banks not in QLINK_BANKS:
            fail(where, '"qlinkBanks" must be "columns" or "rows", got %s' % json.dumps(qlink_banks),
                 'It says how a model with 4 Q-Links (MPC One, Live) steps through the page: "rows" makes bank 1 the top row.')
        if cg:
            if pspec.get("layout", "grid") != "grid":
                fail(where, '"%s" pages use the grid, so "layout": "free" does not apply.' % grid)
            if "qlinkBanks" not in pspec:
                qlink_banks = cg["banks"]   # 8x4: a section's rows are its banks; 10x4: its columns
            if pspec.get("qlinks"):
                fail(where, '"qlinks" does not apply to "%s" pages: give each section its own "qlinks" in "sections".' % grid)
            if "qlinkBounds" in pspec or "sequencer" in pspec:
                fail(where, '"%s" pages do not take "qlinkBounds" or "sequencer" yet.' % grid)
        if "banks" in pspec:   # the BANKS page (framework/mpc_banks.h): drawn like a sequencer page, from the plugin's bank parameters
            if pspec["banks"] is not True:
                fail(where, '"banks" must be true, got %s' % json.dumps(pspec["banks"]))
            if "sequencer" in pspec or "sequencerOptions" in pspec:
                fail(where, 'a "banks" page is not a "sequencer" page: give it one or the other.')
            pspec = dict(pspec, sequencer="banks")
        elif "bankOptions" in pspec:
            fail(where, '"bankOptions" only applies to a "banks" page.')
        sequencer = None
        seq_opts = None
        if "sequencerOptions" in pspec and "sequencer" not in pspec:
            fail(where, '"sequencerOptions" only applies to a "sequencer" page.')
        if "sequencer" in pspec:
            if pspec.get("banks"):
                seq_opts = bank_options(pspec.get("bankOptions"), where + ' "bankOptions"', style)
            else:
                seq_opts = seq_options(pspec.get("sequencerOptions"), where + ' "sequencerOptions"')
            kind = pspec["sequencer"]
            if kind not in SEQ_KINDS or (kind == "banks" and not pspec.get("banks")):
                fail(where, '"sequencer" must be one of %s, got %s' % (", ".join('"%s"' % k for k in SEQ_KINDS), json.dumps(kind)))
            if controls:
                fail(where, 'a "sequencer" page draws its own controls, so its "controls" must be empty ([]).')
            roles, optional, knobs = SEQ_KINDS[kind]
            need = (' "banks": true (needs the parameter "%s": add mpc::Banks to the plugin, see framework/mpc_banks.h)'
                    if kind == "banks" else ' "sequencer": "%s" (needs the parameter "%%s")' % kind)
            sequencer = {role: table.lookup(pname, where + need % pname)
                         for role, pname in roles.items()}
            for role, pname in optional.items():   # drawn only when the plugin has the parameter
                if table.find(pname) is not None:
                    sequencer[role] = table.find(pname)
            if "qlinkBanks" not in pspec:
                qlink_banks = "rows"
            if not qlinks:
                qlinks = {q: sequencer[role] for q, role in knobs.items() if role in sequencer}
                qlinks.update({q: None for q in range(1, 17) if q not in qlinks})
        layout = pspec.get("layout", "grid")
        if layout not in LAYOUTS:
            fail(where, '"layout" must be "grid" or "free", got %s' % json.dumps(layout),
                 '"free" lets each control give its own "x" and "y"; "grid" (the default) uses the 4 x 4 slots.')
        if layout != "free":
            for ci, c in enumerate(controls):
                if c.pos is not None:
                    fail("%s.controls[%d]" % (where, ci), '"x" and "y" only apply on a page with "layout": "free".')
        else:
            for ci, c in enumerate(controls):
                if c.offset != (0, 0):
                    fail("%s.controls[%d]" % (where, ci), '"dx" and "dy" move a control from its grid slot; on a "free" page give it "x" and "y" instead.')
        if sequencer and (layout == "free" or "qlinkBounds" in pspec):
            fail(where, 'a "sequencer" page draws itself, so "layout" and "qlinkBounds" do not apply.')
        qlink_bounds = parse_qlink_bounds(pspec.get("qlinkBounds"), where + ' "qlinkBounds"')
        displays = parse_displays(pspec.get("displays", []), table, where + ' "displays"')
        if displays and sequencer:
            fail(where, '"displays" does not apply to a sequencer page (it draws itself).')
        pages.append(Page(name, controls, background, art, bg_tile, bg_scale, groups, qlinks, qlink_banks, sequencer, seq_opts))
        pages[-1].displays = displays
        pages[-1].layout = layout
        pages[-1].drawn_buttons = parse_drawn_buttons(pspec.get("drawnButtons"), table, where + ' "drawnButtons"')
        if pages[-1].drawn_buttons and (sequencer or cg):
            fail(where, '"drawnButtons" only applies to a 4 x 4 page of controls.')
        pages[-1].grid = grid
        if "sections" in pspec:
            if not cg:
                fail(where, '"sections" only applies to "8x4" and "10x4" pages.',
                     'A 4 x 4 page has one Q-Link map: use the page\'s "qlinks" to change what the knobs drive.')
            pages[-1].sections = parse_sections(pspec["sections"], table, where + ' "sections"')
        if cg and cg.get("half") and "sections" not in pspec:
            fail(where, 'an "%s" page needs its own "sections" (the Q-Links of each sub-tab).' % grid)
        if cg:   # compact slots: knobs, buttons, on/off switches, text and display widgets only
            sw, sh = cg["slot"]
            for ci, c in enumerate(controls):
                if ci // cg["cols"] in cg.get("half", ()):
                    if c.widget != "empty" and not c.is_display:
                        fail("%s.controls[%d]" % (where, ci), 'row %d of an "%s" page is a half row (%d px tall): it takes display '
                             'widgets only, such as a "readout" with "overlay".' % (ci // cg["cols"] + 1, grid, cg["half_h"]))
                    if c.is_display and c.size[1] > cg["half_h"]:
                        fail("%s.controls[%d]" % (where, ci), 'its "h" %d does not fit a half row (%d px).' % (c.size[1], cg["half_h"]))
                    continue
                if c.widget not in WIDGETS_8X4:
                    fail("%s.controls[%d]" % (where, ci), 'a "%s" does not fit the slot of the %s grid (%d x %d px).' % (c.widget, grid, sw, sh),
                         "On %s pages use knobs, buttons, on/off switches, text or display widgets, or put this control on a 4x4 page." % grid)
                if c.widget == "switch" and c.definition.startswith("radio"):
                    fail("%s.controls[%d]" % (where, ci), 'a switch for %d choices does not fit the slot of the %s grid (%d x %d px).'
                         % (len(c.param.choices), grid, sw, sh),
                         'On %s pages use a knob with "overlay": "menu" for a choice, or put it on a 4x4 page.' % grid)
                if not c.is_display:
                    c.compact = cg.get("slot_grid", grid)
                    c.size = (sw, sh)
        for ci, c in enumerate(controls):   # a display widget's own size, or an offset, must keep it on the tab
            if c.offset != (0, 0):
                x, y = pages[-1].slot_pos(ci)
                if x < 0 or y < 0 or x + c.size[0] > TAB_W or y + c.size[1] > TAB_H:
                    fail("%s.controls[%d]" % (where, ci), 'its offset ("dx" %d, "dy" %d) moves its %d x %d box to (%d, %d), off the %d x %d tab.'
                         % (c.offset[0], c.offset[1], c.size[0], c.size[1], x, y, TAB_W, TAB_H), 'Make "dx" or "dy" smaller.')
            elif c.is_display:
                x, y = pages[-1].slot_pos(ci)
                if x + c.size[0] > TAB_W or y + c.size[1] > TAB_H:
                    fail("%s.controls[%d]" % (where, ci), 'its %d x %d box at (%d, %d) runs off the %d x %d tab.'
                         % (c.size[0], c.size[1], x, y, TAB_W, TAB_H), 'Make "w" or "h" smaller, or move it ("layout": "free").')
        pages[-1].qlink_bounds = qlink_bounds
        pages[-1].seq_kind = pspec.get("sequencer")

    tab_count = sum(len(pg.tab_pages()) for pg in pages)
    if tab_count > MAX_TABS:
        fail(None, "the pages make %d tabs, sub-tabs included; the TUI allows %d." % (tab_count, MAX_TABS),
             'Each Q-Link section of a compact page is a tab (by default four on "8x4", three on "10x4"). Use fewer pages or sections, or 4 x 4 pages where the controls fit.')
    uses_kit = any(c.widget in KIT_WIDGETS for pg in pages for c in pg.controls)
    if kit is None and uses_kit:
        kit = {"theme": "mpc-red", "accent": style["accent"] if "accent" in data.get("style", {}) else None}
    elif kit is not None and not uses_kit:
        print('gen_ui: NOTE: "kit" is set but no control uses "knob", "fader" or "switch"; nothing from the kit is drawn.')
    return pages, style, knob_image, frames, kit


def parse_displays(spec, table, where):
    """A page's "displays": [{"param": "Scope 1", "count": 256, "x": .., "y": .., "w": .., "h": .., ...}, ...].

    Each draws "count" display-only parameters, starting at "param" and taking every "every"-th one after it, as
    columns side by side across the box: each column is a Meter whose height is the parameter's value (0 at the
    bottom, 1 at the top) with a bright line at the value, over a faint fill. The plugin moves the picture by writing
    the values with setDisplayNormalised() and calling notifyHostParameterChanged() for each column that changed (the
    MPC redraws only what it is told about). Under the columns: a frame with "divisions" vertical lines and
    horizontal "lines" ({"value": 0..1, "label": "1k", "strong": true}), and the "title" at the top left. "marker"
    names one more display-only parameter drawn as a vertical line across the box at its value (0 = left edge).
    "visibleWhen" ({"param": "Scope Detail", "choice": "128"}, as for a control) shows the display only while that
    choice is selected, so two displays can share a box (a fine and a coarse version of the same picture).
    "direction": "Up" (the default) or "UpDown", the Meter direction of every column."""
    if not isinstance(spec, list):
        fail(where, 'must be an array of displays, like [{"param": "Scope 1", "count": 256, "x": 23, "y": 20, "w": 1234, "h": 300}]')
    by_index = {p.index: p for p in table.params}
    out = []
    for di, d in enumerate(spec):
        w = "%s[%d]" % (where, di)
        if not isinstance(d, dict):
            fail(w, "must be an object")
        check_keys(w, d, DISPLAY_KEYS)
        if d.get("type", "columns") != "columns":
            fail(w, '"type" must be "columns" (the only kind of display so far)')
        first = table.lookup(d.get("param"), w + ' "param"')

        def whole(key, lo, hi, default=None):
            v = d.get(key, default)
            if not isinstance(v, int) or isinstance(v, bool) or not lo <= v <= hi:
                fail(w, '"%s" must be a whole number from %d to %d, got %s' % (key, lo, hi, json.dumps(v)))
            return v
        count = whole("count", 1, DISPLAY_MAX_COLUMNS)
        every = whole("every", 1, 64, 1)
        x, y = whole("x", 0, TAB_W - 1), whole("y", 0, TAB_H - 1)
        bw, bh = whole("w", 8, TAB_W - x), whole("h", DISPLAY_TITLE_BAND + DISPLAY_BOTTOM + 8, TAB_H - y)
        if bw < count * 2:
            fail(w, "%d columns do not fit in %d px: a column needs at least 2 px." % (count, bw),
                 'Make "w" wider, or show fewer columns ("count", or "every": 2 for every other one).')
        params = []
        for k in range(count):
            p = by_index.get(first.index + k * every)
            if p is None:
                fail(w, 'column %d would be parameter %d, past the last parameter (%d columns from "%s", every %d).'
                     % (k + 1, first.index + k * every, count, first.name, every))
            params.append(p)
        busy = [p.name for p in params if p.automatable]
        if busy:
            print('gen_ui: WARNING: %s draws %d parameter%s that the host can automate (first: "%s"); display columns '
                  'should be display-only (automatable = false).' % (w, len(busy), "" if len(busy) == 1 else "s", busy[0]))
        colour = d.get("colour")
        if colour is not None and not (isinstance(colour, str) and re.match(r"^[0-9a-fA-F]{8}$", colour)):
            fail(w, '"colour" must be an ARGB colour like "ffff5b40", got %s' % json.dumps(colour))
        fill = whole("fill", 0, 255, 40)
        divisions = whole("divisions", 0, 64, 0)
        lines = []
        for li, ln in enumerate(d.get("lines", [])):
            lw = '%s "lines"[%d]' % (w, li)
            if not isinstance(ln, dict):
                fail(lw, 'must be an object like {"value": 0.5, "strong": true}')
            check_keys(lw, ln, DISPLAY_LINE_KEYS)
            v = ln.get("value")
            if not isinstance(v, (int, float)) or isinstance(v, bool) or not 0 <= v <= 1:
                fail(lw, '"value" must be a number from 0 (bottom) to 1 (top), got %s' % json.dumps(v))
            label = ln.get("label", "")
            if not isinstance(label, str) or len(label) > 12:
                fail(lw, '"label" must be text of at most 12 characters')
            lines.append({"value": float(v), "label": label, "strong": bool(ln.get("strong", False))})
        title = d.get("title", "")
        if not isinstance(title, str) or len(title) > GROUP_LABEL_MAX:
            fail(w, '"title" must be text of at most %d characters' % GROUP_LABEL_MAX)
        marker = table.lookup(d["marker"], w + ' "marker"') if d.get("marker") is not None else None
        visible = parse_visible_when(d["visibleWhen"], table, w + ' "visibleWhen"') if "visibleWhen" in d else None
        direction = d.get("direction", "Up")
        if direction not in DISPLAY_DIRECTIONS:
            fail(w, '"direction" must be %s, got %s' % (" or ".join('"%s"' % x for x in DISPLAY_DIRECTIONS), json.dumps(direction)),
                 '"UpDown" asks the MPC to draw each column from the centre line both ways (less tested: try it on the device).')
        # "qlink": the parameter a Q-Link turns to change the picture (a wave's shape): the Q-Link bank highlight that
        # holds that Q-Link encloses the display too.
        qlink = table.lookup(d["qlink"], w + ' "qlink"') if d.get("qlink") is not None else None
        out.append({"params": params, "x": x, "y": y, "w": bw, "h": bh, "title": title, "colour": colour, "fill": fill,
                    "divisions": divisions, "lines": lines, "marker": marker, "visible": visible, "direction": direction,
                    "qlink": qlink})
    return out


def display_plot_box(d):
    """The part of a display the columns fill: below the title band, above a small margin."""
    return d["x"], d["y"] + DISPLAY_TITLE_BAND, d["w"], d["h"] - DISPLAY_TITLE_BAND - DISPLAY_BOTTOM


def display_columns(d):
    """(x, width) of each column: whole pixels that tile the plot box exactly."""
    x0, _, w, _ = display_plot_box(d)
    n = len(d["params"])
    edges = [int(round(c * w / float(n))) for c in range(n + 1)]
    return [(x0 + a, b - a) for a, b in zip(edges, edges[1:])]


def write_rgba_png(path, w, h, row):
    """An RGBA PNG; row(y) gives the y-th row as w * 4 bytes."""
    import zlib

    def chunk(kind, data):
        return struct.pack(">I", len(data)) + kind + data + struct.pack(">I", zlib.crc32(kind + data) & 0xFFFFFFFF)
    raw = b"".join(b"\x00" + bytes(row(y)) for y in range(h))
    with open(path, "wb") as f:
        f.write(b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", struct.pack(">IIBBBBB", w, h, 8, 6, 0, 0, 0))
                + chunk(b"IDAT", zlib.compress(raw, 9)) + chunk(b"IEND", b""))


DISPLAY_BG = (14, 14, 16, 255)
DISPLAY_EDGE = (42, 42, 47, 255)
DISPLAY_GRID = (31, 31, 36, 255)
DISPLAY_GRID_STRONG = (61, 61, 70, 255)
DISPLAY_TEXT = "ff8a8a94"
DISPLAY_MARKER = "fffff3b0"


def write_display_pngs(pages, out_dir, style):
    """The pictures every display needs: its frame and grid, a clear and a lit picture per column width, and a clear
    one for its marker. Names carry the sizes and colours, so displays that look alike share them."""
    for pi, pg in enumerate(pages):
        for di, d in enumerate(pg.displays):
            colour = (d["colour"] or style["accent"]).lower()
            d["argb"] = colour
            px, py, pw, ph = display_plot_box(d)
            d["off"], d["on"] = {}, {}
            r, g, b = (int(colour[i:i + 2], 16) for i in (2, 4, 6))
            for cw in sorted(set(w for _, w in display_columns(d))):
                off = "dispcol-%dx%d-off.png" % (cw, ph)
                on = "dispcol-%dx%d-%s-%d.png" % (cw, ph, colour[2:], d["fill"])
                if not os.path.isfile(os.path.join(out_dir, off)):
                    write_rgba_png(os.path.join(out_dir, off), cw, ph, lambda y, cw=cw: bytes(cw * 4))
                if not os.path.isfile(os.path.join(out_dir, on)):
                    lit = bytes((r, g, b, d["fill"])) * (cw - 1 if cw >= 3 else cw) + (bytes(4) if cw >= 3 else b"")
                    write_rgba_png(os.path.join(out_dir, on), cw, ph, lambda y, lit=lit: lit)
                d["off"][cw], d["on"][cw] = off, on
            if d["marker"] is not None:
                d["marker_file"] = "dispmark-%dx%d.png" % (pw, ph)
                if not os.path.isfile(os.path.join(out_dir, d["marker_file"])):
                    write_rgba_png(os.path.join(out_dir, d["marker_file"]), pw, ph, lambda y, pw=pw: bytes(pw * 4))
            # The frame: a dark panel with an edge, the vertical divisions and the horizontal lines of the plot box.
            w, h = d["w"], d["h"]
            plain = bytearray(bytes(DISPLAY_BG) * w)
            for k in range(1, d["divisions"]):
                xx = int(round(k * w / float(d["divisions"])))
                strong = d["divisions"] % 2 == 0 and k == d["divisions"] // 2
                for x in (xx - 1, xx):
                    if 0 <= x < w:
                        plain[4 * x:4 * x + 4] = bytes(DISPLAY_GRID_STRONG if strong else DISPLAY_GRID)
            for x in (0, 1, w - 2, w - 1):
                plain[4 * x:4 * x + 4] = bytes(DISPLAY_EDGE)
            hlines = {}
            for ln in d["lines"]:
                yy = DISPLAY_TITLE_BAND + int(round((1 - ln["value"]) * (ph - 1)))
                for yv in (yy - 1, yy):
                    if 0 <= yv < h:
                        hlines[yv] = DISPLAY_GRID_STRONG if ln["strong"] else hlines.get(yv, DISPLAY_GRID)
            edge_row = bytes(DISPLAY_EDGE) * w

            def bg_row(y, plain=bytes(plain), hlines=hlines, edge_row=edge_row, w=w, h=h):
                if y in (0, 1, h - 2, h - 1):
                    return edge_row
                if y in hlines:
                    row = bytearray(bytes(hlines[y]) * w)
                    for x in (0, 1, w - 2, w - 1):
                        row[4 * x:4 * x + 4] = bytes(DISPLAY_EDGE)
                    return row
                return plain
            d["bg"] = "display-%d-%d.png" % (pi + 1, di + 1)
            write_rgba_png(os.path.join(out_dir, d["bg"]), w, h, bg_row)


def page_display_entries(pg):
    """The tab entries for a page's displays: frame, columns, marker, title and line labels (under the controls).
    A display with "visibleWhen" gets the same IndexedEnabling a control uses: hidden unless its choice is selected."""
    out = []
    for di, d in enumerate(pg.displays):
        tag = "display %d" % (di + 1)
        show, inval = "Show", None
        if d["visible"]:
            vp, idx = d["visible"]
            show, inval = "Hide", ["IndexedEnabling/%d/%d/%s" % (idx, len(vp.choices), vp.handle)]

        def add(name, type_name, data, box, remap=()):
            out.append(entry(name, type_name, data, "%d %d %d %d" % box, "No", show, "Always", remap=remap, invalidating=inval))
        add(tag, "Image", obj(("version", 2), ("imageType", "Regular"), ("colour", "0"), ("image", d["bg"])),
            (d["x"], d["y"], d["w"], d["h"]))
        px, py, pw, ph = display_plot_box(d)
        for c, ((cx, cw), p) in enumerate(zip(display_columns(d), d["params"])):
            add("%s col %d" % (tag, c + 1), "Meter",
                obj(("version", 3), ("direction", d["direction"]), ("invert", False),
                    ("inactiveImage", d["off"][cw]), ("peakImage", d["on"][cw]), ("rmsImage", d["on"][cw]),
                    ("peakHandle", p.handle), ("rmsHandle", p.handle), ("peakHoldHandle", p.handle),
                    ("peakHoldSize", 3), ("peakHoldColour", d["argb"])),
                (cx, py, cw, ph))
        if d["marker"] is not None:
            m, f = d["marker"].handle, d["marker_file"]
            add(tag + " marker", "Meter",
                obj(("version", 3), ("direction", "Right"), ("invert", False),
                    ("inactiveImage", f), ("peakImage", f), ("rmsImage", f),
                    ("peakHandle", m), ("rmsHandle", m), ("peakHoldHandle", m),
                    ("peakHoldSize", 4), ("peakHoldColour", DISPLAY_MARKER)),
                (px, py, pw, ph))
        if d["title"]:
            add(tag + " title", "Label", label_data("Text", DISPLAY_TEXT, 18.0, "left", d["title"]),
                (d["x"] + 10, d["y"] + 4, max(10, d["w"] - 20), 24), remap=[("Data", TEXT_HANDLE)])
        for li, ln in enumerate(d["lines"]):
            if not ln["label"]:
                continue
            ly = py + int(round((1 - ln["value"]) * (ph - 1)))
            add("%s line %d" % (tag, li + 1), "Label", label_data("Text", DISPLAY_TEXT, 16.0, "right", ln["label"]),
                (d["x"] + d["w"] - 88, max(d["y"], ly - 21), 80, 20), remap=[("Data", TEXT_HANDLE)])
    return out


def parse_drawn_buttons(spec, table, where):
    """A page's "drawnButtons" (with "drawnBy"): [{"param", "x", "y", "w", "h"}] clear buttons, shown only while the
    plugin draws its pages, that set a two-value parameter to its second value when tapped (the plugin draws the
    button and puts the parameter back). For buttons beyond the page's 16 controls, such as AlphaBox's LCD arrows."""
    if spec is None:
        return []
    if not DRAWN_BY[0]:
        fail(where, 'needs "drawnBy" at the top of ui.json: these buttons only show while the plugin draws its pages.')
    if not isinstance(spec, list):
        fail(where, 'must be a list of {"param": ..., "x": ..., "y": ..., "w": ..., "h": ...}')
    out = []
    for bi, b in enumerate(spec):
        w = "%s[%d]" % (where, bi)
        if not isinstance(b, dict):
            fail(w, 'must be an object like {"param": "Prog Next", "x": 1200, "y": 0, "w": 60, "h": 48}')
        check_keys(w, b, ("param", "x", "y", "w", "h"))
        if not isinstance(b.get("param"), str):
            fail(w, '"param" must be a parameter name')
        prm = table.lookup(b["param"], w)
        if prm.kind != "bool" and len(prm.choices or []) != 2:
            fail(w, '"%s" needs to be a bool parameter or a choice of two values.' % prm.name)
        r = [b.get(k) for k in ("x", "y", "w", "h")]
        if not all(isinstance(v, int) and not isinstance(v, bool) for v in r) or r[0] < 0 or r[1] < 0 or r[2] <= 0 \
                or r[3] <= 0 or r[0] + r[2] > TAB_W or r[1] + r[3] > TAB_H:
            fail(w, '"x", "y", "w" and "h" must be whole pixels inside the %d x %d tab.' % (TAB_W, TAB_H))
        if r[2] < 48 or r[3] < 48:
            print("gen_ui: WARNING: %s is %d x %d px; touch targets should be at least 48 x 48." % (w, r[2], r[3]))
        out.append((prm, tuple(r)))
    return out


def parse_qlink_bounds(spec, where):
    """A page's "qlinkBounds": None (automatic), "off", or four [x, y, w, h] rectangles, one per bank."""
    if spec is None or spec == "auto":
        return None
    if spec == "off":
        return "off"
    hint = 'Use "off" for no highlight, or four rectangles like [[20, 20, 300, 250], ...], one per bank in bank order.'
    if not isinstance(spec, list) or len(spec) != 4:
        fail(where, 'must be "off" or a list of four [x, y, w, h] rectangles.', hint)
    out = []
    for bi, r in enumerate(spec):
        ok = isinstance(r, list) and len(r) == 4 and all(isinstance(v, int) and not isinstance(v, bool) for v in r)
        if not ok or r[0] < 0 or r[1] < 0 or r[2] < 0 or r[3] < 0 or r[0] + r[2] > TAB_W or r[1] + r[3] > TAB_H:
            fail(where, "bank %d must be [x, y, w, h] in whole tab pixels, inside the %d x %d area, got %s"
                 % (bi + 1, TAB_W, TAB_H, json.dumps(r)), hint)
        out.append(tuple(r))
    return out


def page_qlink_map(page):
    """Q-Link number -> parameter index (-1: none) for one page: the slots' own, then the page's "qlinks"."""
    if page.is_section:   # a compact page's section: its own map (Page.section_list)
        return {q: p.index for q, p in page.section["qlinks"].items()}
    assigned = {}
    for i, ctl in enumerate(page.controls):
        if ctl.param is not None and ctl.takes_qlink:   # display-only: no hardware knob
            row, col = divmod(i, 4)
            assigned[slot_qlink(row, col)] = ctl.param.index
    for q, p in page.qlinks.items():   # the page's own choices win over the slot order
        assigned[q] = -1 if p is None else p.index
    return assigned


def bank_qlinks(page, b):
    """The four Q-Link numbers of bank b (0..3): a column (Q13, Q9, Q5, Q1 for bank 1) or a row (Q13..Q16)."""
    if page.qlink_banks == "rows":
        return [13 - 4 * b + k for k in range(4)]
    return [n + b for n in (13, 9, 5, 1)]


def qlink_bounds_for(page):
    """The page's qlinkBoundsData: one rectangle per bank, which the MPC lights while that bank is active.
    A free page's are fitted round the controls each bank's Q-Links drive (an empty bank gets an empty rectangle)."""
    if page.sequencer or page.qlink_bounds == "off":
        return []
    if page.is_section:   # a compact page's section: each bank's rectangle encloses the slots it drives
        g = COMPACT_GRIDS[page.grid]
        sw, sh = g["slot"]
        bank_slots = page.section["bank_slots"]
        out = []
        for b in range(4):
            pics = []
            if bank_slots is not None:   # a default section: the whole block, empty slots included
                slots = bank_slots[b] if b < len(bank_slots) else []
            else:   # the section's own map: the controls showing the parameters this bank's Q-Links drive
                driven = {page.section["qlinks"][q].index for q in bank_qlinks(page, b) if q in page.section["qlinks"]}
                slots = [i for i, c in enumerate(page.controls) if c.param is not None and c.takes_qlink and c.param.index in driven]
                pics = [d for d in page.displays if d["qlink"] is not None and d["qlink"].index in driven]
            boxes = [(page.slot_pos(i)[0], page.slot_pos(i)[1]) + (page.controls[i].size if page.controls[i].is_display else (sw, sh))
                     for i in slots]   # with each control's offset
            boxes += [(d["x"], d["y"], d["w"], d["h"]) for d in pics]   # displays the bank's Q-Links change
            if not boxes:
                out.append("0 0 0 0")
                continue
            x0, y0 = max(0, min(b[0] for b in boxes) - BANK_MARGIN), max(0, min(b[1] for b in boxes) - BANK_MARGIN)
            x1 = min(TAB_W, max(b[0] + b[2] for b in boxes) + BANK_MARGIN)
            y1 = min(TAB_H, max(b[1] + b[3] for b in boxes) + BANK_MARGIN)
            out.append("%d %d %d %d" % (x0, y0, x1 - x0, y1 - y0))
        return out
    if page.qlink_bounds:
        return ["%d %d %d %d" % r for r in page.qlink_bounds]
    if page.layout != "free":
        return list(QLINK_BANKS[page.qlink_banks][1])
    qmap = page_qlink_map(page)
    out = []
    for b in range(4):
        driven = {qmap.get(q, -1) for q in bank_qlinks(page, b)} - {-1}
        boxes = [page.slot_pos(i) + (SLOT_W, SLOT_H) for i, c in enumerate(page.controls)
                 if c.param is not None and c.takes_qlink and c.param.index in driven]
        boxes += [(d["x"], d["y"], d["w"], d["h"]) for d in page.displays if d["qlink"] is not None and d["qlink"].index in driven]
        if not boxes:
            out.append("0 0 0 0")
            continue
        x0 = max(0, min(b[0] for b in boxes) - BANK_MARGIN)
        y0 = max(0, min(b[1] for b in boxes) - BANK_MARGIN)
        x1 = min(TAB_W, max(b[0] + b[2] for b in boxes) + BANK_MARGIN)
        y1 = min(TAB_H, max(b[1] + b[3] for b in boxes) + BANK_MARGIN)
        out.append("%d %d %d %d" % (x0, y0, x1 - x0, y1 - y0))
    return out


def parse_image_name(value, where):
    """A picture file name from the project's assets/ folder (copied into Plugin Skins/ by build.py)."""
    if value is None:
        return None
    if not isinstance(value, str) or not value.strip() or "/" in value or "\\" in value:
        fail(where, 'must be a file name in the project\'s assets/ folder (no folders), got %s' % json.dumps(value),
             'Put the PNG or JPEG in assets/ and write just its name, for example "bg.png".')
    if not value.lower().endswith((".png", ".jpg", ".jpeg")):
        fail(where, 'must be a PNG or JPEG, got %s' % json.dumps(value))
    return value


def parse_scale(value, where):
    """Tile scale as a whole percentage of the picture's own size (1 to 400)."""
    if not isinstance(value, int) or isinstance(value, bool) or not 1 <= value <= 400:
        fail(where, 'must be a whole percentage from 1 to 400, got %s' % json.dumps(value),
             '100 draws each tile at the picture\'s own size; 50 halves it.')
    return value


def parse_art(spec, where, table=None):
    """One picture laid over the tab: {"image": "logo.png", "x": 900, "y": 20, "w": 300, "h": 80} (tab pixels).
    Optional "tile": true repeats it inside its box at "scale" percent of its own size. Optional "visibleWhen"
    (as for a control) shows it only while that choice is selected: a light for a playing step, for example."""
    if not isinstance(spec, dict):
        fail(where, 'must be an object like {"image": "logo.png", "x": 0, "y": 0, "w": 200, "h": 100}')
    check_keys(where, spec, ART_KEYS)
    for k in ("image", "x", "y", "w", "h"):
        if k not in spec:
            fail(where, 'is missing "%s"' % k)
    image = parse_image_name(spec["image"], where + ' "image"')
    x, y, w, h = (spec[k] for k in ("x", "y", "w", "h"))
    for k, v in (("x", x), ("y", y), ("w", w), ("h", h)):
        if not isinstance(v, int) or isinstance(v, bool):
            fail(where, '"%s" must be a whole number of pixels, got %s' % (k, json.dumps(v)))
    if w < 1 or h < 1 or x < 0 or y < 0 or x + w > 1280 or y + h > 628:
        fail(where, "must lie inside the 1280 x 628 tab area (x 0-1279, y 0-627, w and h at least 1)")
    tile = spec.get("tile", False)
    if not isinstance(tile, bool):
        fail(where, '"tile" must be true or false')
    scale = parse_scale(spec.get("scale", 100), where + ' "scale"')
    visible = parse_visible_when(spec["visibleWhen"], table, where + ' "visibleWhen"') if "visibleWhen" in spec else None
    return {"image": image, "x": x, "y": y, "w": w, "h": h, "tile": tile, "scale": scale, "cells": None, "visible": visible}


def parse_group(spec, where):
    """A labelled outline around a set of controls, in tab pixels:
    {"x": 20, "y": 9, "w": 300, "h": 180, "label": "Filter"}. The label is optional."""
    if not isinstance(spec, dict):
        fail(where, 'must be an object like {"x": 20, "y": 9, "w": 300, "h": 180, "label": "Filter"}')
    check_keys(where, spec, GROUP_KEYS)
    for k in ("x", "y", "w", "h"):
        if k not in spec:
            fail(where, 'is missing "%s"' % k)
        if not isinstance(spec[k], int) or isinstance(spec[k], bool):
            fail(where, '"%s" must be a whole number of pixels, got %s' % (k, json.dumps(spec[k])))
    x, y, w, h = (spec[k] for k in ("x", "y", "w", "h"))
    if w < 1 or h < 1 or x < 0 or y < 0 or x + w > 1280 or y + h > 628:
        fail(where, "must lie inside the 1280 x 628 tab area (x 0-1279, y 0-627, w and h at least 1)")
    label = spec.get("label", "")
    if not isinstance(label, str):
        fail(where, '"label" must be a string')
    if len(label) > GROUP_LABEL_MAX:
        fail(where, '"label" is %d characters; the most is %d.' % (len(label), GROUP_LABEL_MAX))
    ls = parse_label_style(spec["labelStyle"], None, where, (1280, 628)) if "labelStyle" in spec else None
    return {"x": x, "y": y, "w": w, "h": h, "label": label.strip(), "image": None, "style": ls}


def group_label_box(g):
    """A group label's box in tab pixels: in the band under the outline's top edge, moved by its labelStyle's
    offset (cut at the tab's sides, as a name is at its slot's), taller for a larger font, and kept inside the tab. The same sums as groupLabelBox() in
    tools/ui_editor.html."""
    ls = g.get("style") or {}
    w = max(1, g["w"] - 36)
    h = max(26, int(math.ceil(ls["size"] * 1.3)) if "size" in ls else 0)
    x, w = offset_name_box(g["x"] + 18, w, ls.get("dx", 0), ls.get("align", "left"), 1280)
    y = max(0, min(max(0, 628 - h), g["y"] + 6 + ls.get("dy", 0)))
    return x, y, w, h


def group_label_data(g, colour):
    """The label's text, in the accent colour (or its labelStyle colour), with the group's labelStyle (font, style,
    size, align)."""
    ls = g.get("style") or {}
    data = label_data("Text", ls.get("colour", colour),float(ls.get("size", 20.0)), LABEL_JUSTIFY[ls.get("align", "left")], g["label"])
    font = _get(_get(data, "textStyle"), "font")
    if "font" in ls:
        _set(font, "name", ls["font"])
    if "style" in ls:
        _set(font, "style", ls["style"])
    return data


def write_group_png(path, w, h, argb, fill=None):
    """A rounded-rectangle outline as an RGBA PNG (no fill, or filled with the ARGB colour `fill`). Pure Python,
    so no image library is needed."""
    import zlib
    a0, r0, g0, b0 = (int(argb[i:i + 2], 16) for i in (0, 2, 4, 6))
    fa, fr, fg, fb = (int(fill[i:i + 2], 16) for i in (0, 2, 4, 6)) if fill else (0, 0, 0, 0)
    rad, st = float(GROUP_RADIUS), GROUP_STROKE

    def inside(px, py, x0, y0, x1, y1, r):
        # Rounded rectangle test for a pixel centre: clamp to the inner rectangle, then check the distance.
        qx = min(max(px, x0 + r), x1 - r)
        qy = min(max(py, y0 + r), y1 - r)
        return (px - qx) ** 2 + (py - qy) ** 2 <= r * r

    rows = []
    for yy in range(h):
        row = bytearray([0])   # PNG filter type 0
        py = yy + 0.5
        for xx in range(w):
            px = xx + 0.5
            outer = inside(px, py, 0, 0, w, h, rad)
            on = outer and not inside(px, py, st, st, w - st, h - st, max(0.0, rad - st))
            if on:
                row += bytes((r0, g0, b0, 255))
            elif outer and fill:
                row += bytes((fr, fg, fb, fa))
            else:
                row += b"\x00\x00\x00\x00"
        rows.append(bytes(row))

    def chunk(kind, data):
        return struct.pack(">I", len(data)) + kind + data + struct.pack(">I", zlib.crc32(kind + data) & 0xFFFFFFFF)

    png = b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", struct.pack(">IIBBBBB", w, h, 8, 6, 0, 0, 0))
    png += chunk(b"IDAT", zlib.compress(b"".join(rows), 9)) + chunk(b"IEND", b"")
    with open(path, "wb") as f:
        f.write(png)


def image_size(path):
    """(width, height) of a PNG or JPEG read from its header, or None if it cannot be read."""
    try:
        with open(path, "rb") as f:
            data = f.read()
    except OSError:
        return None
    if data[:8] == b"\x89PNG\r\n\x1a\n" and data[12:16] == b"IHDR":
        return struct.unpack(">II", data[16:24])
    if data[:2] == b"\xff\xd8":
        i = 2
        while i + 9 < len(data):
            if data[i] != 0xFF:
                i += 1
                continue
            marker = data[i + 1]
            if marker in (0xC0, 0xC1, 0xC2, 0xC3, 0xC5, 0xC6, 0xC7, 0xC9, 0xCA, 0xCB, 0xCD, 0xCE, 0xCF):
                h, w = struct.unpack(">HH", data[i + 5:i + 9])
                return (w, h)
            i += 2 + struct.unpack(">H", data[i + 2:i + 4])[0]
    return None


def tile_cells(x, y, w, h, tw, th):
    """Rectangles covering x, y, w, h with tw x th tiles. Edge tiles are shrunk to fit the box."""
    return [(x + tx, y + ty, min(tw, w - tx), min(th, h - ty))
            for ty in range(0, h, th) for tx in range(0, w, tw)]


def layout_pictures(pages, assets_dir):
    """Work out the rectangles each picture is drawn in (one per tile for tiled pictures)."""
    for pg in pages:
        if pg.background:
            cells = [(0, 0, 1280, 628)]
            if pg.background_tile:
                size = image_size(os.path.join(assets_dir, pg.background)) if assets_dir else None
                if size is None:
                    print('gen_ui: WARNING: cannot read the size of "%s" on page "%s"; it is drawn untiled.' % (pg.background, pg.name))
                else:
                    tw = max(1, round(size[0] * pg.background_scale / 100))
                    th = max(1, round(size[1] * pg.background_scale / 100))
                    cells = tile_cells(0, 0, 1280, 628, tw, th)
            pg.background_cells = cells
        for pic in pg.art:
            cells = [(pic["x"], pic["y"], pic["w"], pic["h"])]
            if pic["tile"]:
                size = image_size(os.path.join(assets_dir, pic["image"])) if assets_dir else None
                if size is None:
                    print('gen_ui: WARNING: cannot read the size of "%s" on page "%s"; it is drawn untiled.' % (pic["image"], pg.name))
                else:
                    tw = max(1, round(size[0] * pic["scale"] / 100))
                    th = max(1, round(size[1] * pic["scale"] / 100))
                    cells = tile_cells(pic["x"], pic["y"], pic["w"], pic["h"], tw, th)
            pic["cells"] = cells
        for pic in pg.art:
            if len(pic["cells"]) > MAX_TILES:
                fail(None, 'picture "%s" on page "%s" would need %d tiles; the limit is %d.'
                     % (pic["image"], pg.name, len(pic["cells"]), MAX_TILES),
                     "Use a larger scale (a smaller number of tiles) or a smaller box.")
        if len(getattr(pg, "background_cells", [])) > MAX_TILES:
            fail(None, 'the background of page "%s" would need %d tiles; the limit is %d.'
                 % (pg.name, len(pg.background_cells), MAX_TILES), "Use a larger backgroundScale.")


def parse_kit(spec, path, accent_in_style, style):
    """Returns None or {"theme": name, "accent": ARGB-or-None}. Also aligns the focus-ring accent with the kit."""
    if spec is None:
        return None
    try:
        import make_ui_kit
    except ImportError:
        fail(path, '"kit" needs tools/make_ui_kit.py next to gen_ui.py')
    where = path + ' "kit"'
    if isinstance(spec, str):
        spec = {"theme": spec}
    if not isinstance(spec, dict):
        fail(where, 'must be a theme name like "mpc-red" or an object like {"theme": "amber"} / {"accent": "ff19c6e0"}')
    check_keys(where, spec, KIT_KEYS)
    theme = spec.get("theme", "mpc-red")
    if theme not in make_ui_kit.THEMES:
        fail(where, 'unknown theme %s.' % json.dumps(theme), "Themes: " + ", ".join('"%s"' % t for t in sorted(make_ui_kit.THEMES)))
    accent = spec.get("accent")
    if accent is not None:
        if not (isinstance(accent, str) and len(accent) == 8 and all(ch in "0123456789abcdefABCDEF" for ch in accent)):
            fail(where, '"accent" must be an 8-digit ARGB hex string like "ff19c6e0", got %s' % json.dumps(accent))
        accent = accent.lower()
    elif accent_in_style:
        accent = style["accent"]
    if not accent_in_style:
        # The focus ring follows the kit colour unless style.accent was set explicitly.
        style["accent"] = accent or make_ui_kit.THEMES[theme].lower()
    return {"theme": theme, "accent": accent}


def auto_pages(params):
    pages = []
    for start in range(0, len(params), MAX_CONTROLS_PER_PAGE):
        chunk = params[start:start + MAX_CONTROLS_PER_PAGE]
        pages.append(Page(str(len(pages) + 1), [Control("slider", param=p) for p in chunk]))
    if len(pages) > MAX_PAGES:
        fail(None, "the plugin has %d parameters, which needs %d pages; the MPC supports at most %d tabs."
             % (len(params), len(pages), MAX_PAGES), "Write a ui.json that lays out only the parameters you need.")
    return pages


# --------------------------------------------------------------------------------------------
# TUI.json building blocks (shapes mirror the firmware's generic skins)
# --------------------------------------------------------------------------------------------
def action(on_action, handler, handle_name, additional=""):
    return obj(("version", 1), ("onAction", on_action), ("handler", handler),
               ("handleName", handle_name), ("additionalData", additional))


def background_data(colour):
    def side():
        return obj(("version", 1), ("colour", colour), ("image", ""))
    return obj(("version", 1), ("focussed", side()), ("unfocussed", side()))


def component_definition(actions, children, bg_colour, ignore_mouse=False):
    return obj(("version", 2), ("actions", actions), ("backgroundData", background_data(bg_colour)),
               ("ignoreMousePresses", ignore_mouse), ("disableCoarseDataWheel", False),
               ("componentsData", children))


def entry(name, type_name, data, bounds, accepts_focus, show_invalid, when_visible, remap=(), invalidating=None):
    bounds_pairs = [("version", 2 if invalidating else 1), ("acceptsHWFocus", accepts_focus),
                    ("showWhenDataModelInvalid", show_invalid), ("whenVisible", when_visible),
                    ("boundsType", "Absolute"), ("bounds", bounds)]
    if invalidating:
        bounds_pairs.append(("additionalInvalidatingHandles", list(invalidating)))
    return obj(("version", 2),
               ("componentData", obj(("version", 1), ("name", name), ("type", type_name), ("data", data))),
               ("handle remapping", obj(("version", 1), ("map", [obj(("key", k), ("value", v)) for k, v in remap]))),
               ("bounds", Obj(bounds_pairs)))


def slider_data():
    return obj(("version", 1), ("handleName", "Data"))


def knob_filmstrip_data(image, frames, drag=None):
    pairs = [("version", 3 if drag else 2), ("knobType", "FilmStrip"), ("filmStrip", image), ("numFrames", frames),
             ("invert", False)]
    if drag:
        pairs.append(("dragOrientation", drag))
    pairs.append(("handleName", "Data"))
    return Obj(pairs)


def button_data(on_image, off_image, button_id, group_size):
    return obj(("version", 2), ("onImage", on_image), ("offImage", off_image), ("buttonId", button_id),
               ("numButtonsInGroup", group_size), ("handleName", "Data"), ("gestureBehaviour", "Instant"))


def label_data(label_type, colour, height=30.0, justification="left", text=None):
    """A text label: "Name" or "Value" read the parameter, "Text" draws the fixed text. handleName is always
    written (the MPC requires it, even for "Text"), and text only goes with type "Text" (docs/ui-reference.md)."""
    if (text is not None) != (label_type == "Text"):
        fail(None, "internal error: a %s label %s fixed text" % (label_type, "with" if text is not None else "without"))
    pairs = [("version", 1),
             ("textStyle", obj(("version", 1),
                               ("font", obj(("version", 1), ("name", FONT_NAME), ("style", "Regular"), ("height", float(height)))),
                               ("colour", colour), ("justification", justification), ("case", "Original"))),
             ("type", label_type),
             ("handleName", "Data")]
    if text is not None:
        pairs.append(("text", text))
    return Obj(pairs)


def name_label(style, height, justification, name_text, colour_key="muted"):
    """The parameter-name label of a control: the parameter's name, or the user's label as fixed text. A label
    of type "Name" with a text key and no handleName made the MPC One show a blank screen for the whole skin."""
    if name_text is None:
        return label_data("Name", style[colour_key], height, justification)
    return label_data("Text", style[colour_key], height, justification, name_text)


def focus_data(accent):
    return obj(("version", 1), ("backgroundColour", "19ffffff"), ("outlineColour", accent),
               ("backgroundInset", 4.0), ("outlineThickness", 1.0))


def focus_lost_action():
    return action("Focus Lost", "Focus Lost", "Focus Lost", "")


def knob_overlay_data(bipolar=False):
    return obj(("version", 2), ("version", 1), ("actions", [focus_lost_action()]),
               ("overlayType", "Knob With Header"), ("scaleType", "Linear"),
               ("polarityType", "Bipolar" if bipolar else "Unipolar"),
               ("showMinusSign", True), ("handleName", "Data"))


# MPC OS 3.10 shows a MenuOverlay's list EMPTY for plugin parameters (tested on an MPC One with AcidBox 1.9.18:
# the reference definition from docs/ui-reference.md section 9 and three variants of it, every list empty), like
# ComboBox. So the definition named "menu overlay" is a KnobOverlay: a double tap gives the large value editor, which
# steps through the replacementStrings choices and shows the chosen name. Set True to try the real list again.
MENU_OVERLAY_LIST = False


# Our own picker in place of the empty list: a double tap on a list control opens "picker <hash>", a full-screen
# component with one radio button per choice (Button, buttonId k of N, bound to the overlay's Data handle, so a tap
# sets choice k) and the choice's name under it. Only an overlay widget can close an overlay (its Focus Lost action),
# so a MenuOverlay - which draws nothing useful - sits in the title bar to give the picker that: a tap anywhere
# outside the title bar (a choice included) or Enter closes it. Lists longer than PICKER_MAX keep the value editor.
PICKER = True
PICKER_MAX = 48
PICKER_TOP = 96            # the title bar's height; the choices fill the rest of the screen
PICKER_PNGS = {}           # (w, h) -> (on file, off file): written to Plugin Skins/ by write_picker_pngs
PICKER_BGS = set()         # y of the Close button for each full-screen background picture (picker_bg_<y>.png)


def picker_name(choices):
    return "picker " + hashlib.sha1("\n".join(choices).encode("utf-8")).hexdigest()[:10]


PICKER_CLOSE = (540, 712, 200, 68)   # the Close picture: no control under it, so a tap there closes the picker


def picker_layout(choices):
    """Font height and cells (x, y, w, h) for the choices, column by column, at most 8 rows; each column only as
    wide as the widest name."""
    n = len(choices)
    cols = max(1, min(6, (n + 7) // 8))
    rows = (n + cols - 1) // cols
    gap, y0, bottom = 12, PICKER_TOP + 8, PICKER_CLOSE[1] - 16
    ch = min(76, (bottom - y0 - (rows - 1) * gap) // rows)
    size = float(max(16, min(30, int(ch * 0.45))))
    while True:
        cw = max(160, name_text_w(choices, size) + 48)
        if cols * cw + (cols - 1) * gap <= 1240 or size <= 16:
            break
        size -= 1
    cw = min(cw, (1240 - (cols - 1) * gap) // cols)
    xs = (1280 - (cols * cw + (cols - 1) * gap)) // 2
    return size, [(xs + (k // rows) * (cw + gap), y0 + (k % rows) * (ch + gap), cw, ch) for k in range(n)]


# A 5 x 7 pixel font for the Close picture (pictures are written without a font library).
PIXEL_FONT = {"C": ["01110", "10001", "10000", "10000", "10000", "10001", "01110"],
              "L": ["10000", "10000", "10000", "10000", "10000", "10000", "11111"],
              "O": ["01110", "10001", "10001", "10001", "10001", "10001", "01110"],
              "S": ["01111", "10000", "10000", "01110", "00001", "00001", "11110"],
              "E": ["11111", "10000", "10000", "11110", "10000", "10000", "11111"]}


def write_close_png(path, w, h, fill, outline, ink, text="CLOSE", px=4):
    write_shape_png(path, w, h, fill, outline, 3, 12.0)
    import zlib
    with open(path, "rb") as fh:   # read back the plain RGBA rows just written (filter byte 0 on each)
        data = fh.read()
    raw = bytearray(zlib.decompress(data[data.index(b"IDAT") + 4:data.index(b"IEND") - 8]))
    tw = (len(text) * 6 - 1) * px
    x0, y0 = (w - tw) // 2, (h - 7 * px) // 2
    col = bytes(int(ink[i:i + 2], 16) for i in (2, 4, 6, 0))
    for ci, chr_ in enumerate(text):
        for gy, line in enumerate(PIXEL_FONT[chr_]):
            for gx, bit in enumerate(line):
                if bit == "1":
                    for yy in range(px):
                        for xx in range(px):
                            X, Y = x0 + (ci * 6 + gx) * px + xx, y0 + gy * px + yy
                            o = Y * (w * 4 + 1) + 1 + X * 4
                            raw[o:o + 4] = col
    def chunk(kind, d):
        return struct.pack(">I", len(d)) + kind + d + struct.pack(">I", zlib.crc32(kind + d) & 0xFFFFFFFF)
    png = b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", struct.pack(">IIBBBBB", w, h, 8, 6, 0, 0, 0))
    png += chunk(b"IDAT", zlib.compress(bytes(raw), 9)) + chunk(b"IEND", b"")
    with open(path, "wb") as fh:
        fh.write(png)


def picker_component(choices, style):
    n = len(choices)
    size, cells = picker_layout(choices)
    # The Close button is painted into the background picture: a tap on any component (an Image too) is taken by
    # it, while a tap on the background passes through, takes the focus from the MenuOverlay and closes the picker.
    cy = min(PICKER_CLOSE[1], max(y + h for x, y, w, h in cells) + 24)
    PICKER_BGS.add(cy)
    kids = [entry("close", "MenuOverlay", menu_overlay_data(), "0 0 1280 %d" % PICKER_TOP, "Yes", "Show", "Always"),
            entry("title", "Label", label_data("Name", style["text"], 34.0, "horizontallyCentred verticallyCentred"),
                  "0 0 1280 %d" % PICKER_TOP, "No", "Show", "Always")]
    for k, (x, y, w, h) in enumerate(cells):
        on, off = PICKER_PNGS.setdefault((w, h), ("picker_on_%dx%d.png" % (w, h), "picker_off_%dx%d.png" % (w, h)))
        kids.append(entry("choice %d" % (k + 1), "Label",
                          label_data("Text", style["text"], size, "horizontallyCentred verticallyCentred", text=choices[k]),
                          "%d %d %d %d" % (x, y, w, h), "No", "Show", "Always"))
        kids.append(entry("button %d" % (k + 1), "Button", button_data(on, off, k, n), "%d %d %d %d" % (x, y, w, h),
                          "No", "Show", "Always"))
    comp = component_definition([], kids, style["background"], ignore_mouse=True)
    for side in ("focussed", "unfocussed"):
        _set(_get(_get(comp, "backgroundData"), side), "image", "picker_bg_%d.png" % cy)
    return comp


def write_picker_pngs(out_dir, style):
    """The choice buttons sit over their names, so both pictures are see-through: lit = the accent, unlit = a
    faint panel with an outline."""
    acc = style["accent"][-6:]
    for (w, h), (on, off) in PICKER_PNGS.items():
        write_shape_png(os.path.join(out_dir, on), w, h, "60" + acc, "ff" + acc, 4, 10.0)
        write_shape_png(os.path.join(out_dir, off), w, h, "22ffffff", "40ffffff", 2, 10.0)
    if not PICKER_BGS:
        return
    import zlib
    cx, _, cw, chh = PICKER_CLOSE
    tmp = os.path.join(out_dir, "picker_close.tmp.png")
    write_close_png(tmp, cw, chh, "30ffffff", "ff" + acc, style["text"])
    with open(tmp, "rb") as fh:
        data = fh.read()
    os.remove(tmp)
    craw = zlib.decompress(data[data.index(b"IDAT") + 4:data.index(b"IEND") - 8])
    bg = tuple(int(style["background"][i:i + 2], 16) for i in (2, 4, 6))
    plain = bytes(bg + (255,)) * 1280
    for cy in PICKER_BGS:
        def row(y, cy=cy):
            if not cy <= y < cy + chh:
                return plain
            src = craw[(y - cy) * (cw * 4 + 1) + 1:(y - cy + 1) * (cw * 4 + 1)]
            mid = bytearray()
            for x in range(cw):
                r, g, b, a = src[x * 4:x * 4 + 4]
                mid += bytes(int((c * a + k * (255 - a)) / 255 + 0.5) for c, k in zip((r, g, b), bg)) + b"\xff"
            return plain[:cx * 4] + bytes(mid) + plain[(cx + cw) * 4:]
        write_rgba_png(os.path.join(out_dir, "picker_bg_%d.png" % cy), 1280, 800, row)


def picker_overlays(defs, tabs, replacements, style):
    """Point every list control that opens "menu overlay" at the picker of its own list. A definition is shared
    by controls with different lists, so it is copied per list (key + "|" + picker name)."""
    if not PICKER:
        return
    lists = {_get(r, "key"): list(_get(r, "value")) for r in replacements}
    table = dict(defs)
    memo, pickers = {}, {}

    def uses_menu(key, seen=()):
        d = table.get(key)
        if d is None or key in seen:
            return False
        if any(_get(a, "additionalData") == "menu overlay" for a in _get(d, "actions")):
            return True
        return any(not _get(_get(c, "handle remapping"), "map") and uses_menu(_get(_get(c, "componentData"), "type"), seen + (key,))
                   for c in _get(d, "componentsData"))

    def copy_for(key, choices):
        pk = picker_name(choices)
        new = key + "|" + pk
        if new in memo:
            return new
        memo[new] = True
        pickers.setdefault(pk, choices)
        d = copy.deepcopy(table[key])
        for a in _get(d, "actions"):
            if _get(a, "additionalData") == "menu overlay":
                _set(a, "additionalData", pk)
        for c in _get(d, "componentsData"):
            cd = _get(c, "componentData")
            if not _get(_get(c, "handle remapping"), "map") and uses_menu(_get(cd, "type")):
                _set(cd, "type", copy_for(_get(cd, "type"), choices))
        defs.append((new, d))
        return new

    def walk(children):
        for c in children:
            cd = _get(c, "componentData")
            remap = _get(_get(c, "handle remapping"), "map")
            handle = next((_get(m, "value") for m in remap if _get(m, "key") == "Data"), None)
            choices = lists.get(handle)
            if choices and 2 <= len(choices) <= PICKER_MAX and uses_menu(_get(cd, "type")):
                _set(cd, "type", copy_for(_get(cd, "type"), choices))
    for t in tabs:
        walk(_get(_get(t, "componentDefinition"), "componentsData"))
    for pk, choices in sorted(pickers.items()):
        defs.append((pk, picker_component(choices, style)))
    # Drop the originals no control uses any more.
    refs = set()

    def collect(children):
        for c in children:
            refs.add(_get(_get(c, "componentData"), "type"))
    for t in tabs:
        collect(_get(_get(t, "componentDefinition"), "componentsData"))
    for k, d in defs:
        collect(_get(d, "componentsData"))
    originals = {k.split("|")[0] for k in memo}
    defs[:] = [(k, d) for k, d in defs if k not in originals or k in refs]


def menu_overlay_data():
    return obj(("version", 1), ("version", 1), ("actions", [focus_lost_action()]),
               ("withNumbers", False), ("handleName", "Data"))


def control_actions(overlay_name, double_click=True):
    acts = [action("Mouse Down", "Q-Link", "Data", "")]
    if double_click:
        acts.append(action("Double Click", "Show Overlay", "Data", overlay_name))
    acts.append(action("Enter Pressed", "Show Overlay", "Data", overlay_name))
    return acts


def slot_bounds_str():
    return "0 0 %d %d" % (SLOT_W, SLOT_H)


def value_entry(display, label):
    """A control's value: its text label, or a value display (Control.display), a film strip that follows the
    parameter, in its place."""
    if not display:
        return label
    image, frames, x, y, w, h = display
    data = obj(("version", 2), ("imageType", "FilmStrip"), ("colour", "0"), ("image", image), ("numFrames", frames),
               ("handleName", "Data"))
    return entry("value", "Image", data, "%d %d %d %d" % (x, y, w, h), "No", "Show", "Always")


def focus_child(style, slot=(SLOT_W, SLOT_H)):
    return entry("focus", "Focus", focus_data(style["accent"]), "0 0 %d %d" % slot, "No", "Show", "WhenFocussed")


def slider_component(style, overlay_name):
    children = [focus_child(style),
                entry("slider", "Slider", slider_data(), "15 15 248 77", "No", "Show", "Always")]
    return component_definition(control_actions(overlay_name), children, "00000000")


TOUCH_STRIPS = set()   # (w, h) of the clear touch layers the tabs use; filled while tabs are built, written by generate()


def touch_png(w, h):
    return "touch_%dx%d.png" % (w, h)


def touch_layer(x, y, w, h, drag):
    """A clear Knob over a knob, fader or bar whose name or value text is drawn on top of it. On the MPC (One,
    OS 3.x) text drawn over a control takes the touch for its area and the control underneath gets nothing (see
    the sequencer page). This layer is the top child, bound to the same parameter, so a drag anywhere on the
    control edits it; the visible control underneath follows the value. Its picture is 2 frames of alpha 2: never
    fully clear, so the whole area counts."""
    TOUCH_STRIPS.add((w, h))
    return entry("touch", "Knob", knob_filmstrip_data(touch_png(w, h), 2, drag), "%d %d %d %d" % (x, y, w, h), "No", "Show", "Always")


def write_touch_pngs(out_dir):
    for (w, h) in sorted(TOUCH_STRIPS):
        write_shape_png(os.path.join(out_dir, touch_png(w, h)), w, 2 * h, "02000000", radius=0.0)
    for (w, h) in sorted(TOUCH_BUTTONS):
        write_shape_png(os.path.join(out_dir, "touch_btn_%dx%d.png" % (w, h)), w, h, "02000000", radius=0.0)


def knob_stacked(style, knob, size, name_text=None, show_value=True, value_size=22.0, value_colour=None,
                 slot=(SLOT_W, SLOT_H), font_max=26):
    """Knob layout: the name is centred above the knob, and the value is centred on the knob's middle
    (unless the element sets "showValue": false). The knob sits at the bottom of the slot, centred horizontally.
    slot: the slot's size (a compact 8x4 slot is SLOT8_W x SLOT8_H, with a smaller name, font_max)."""
    sw, sh = slot
    band = sh - size                         # height left above the knob for the name
    x = (sw - size) // 2
    name_font = max(14, min(font_max, round(band * 0.92)))
    parts = [entry("knob", "Knob", knob, "%d %d %d %d" % (x, band, size, size), "No", "Show", "Always"),
             entry("name", "Label", name_label(style, float(name_font), "horizontallyCentred verticallyCentred", name_text),
                   "0 0 %d %d" % (sw, band), "No", "Show", "Always")]
    if show_value:
        # The value's box is centred on the knob: 32 px tall, taller for a large valueSize so it is not cut off
        # (the editors use the same box, ui_elements.js valueBoxH).
        vh = max(32, int(math.ceil(value_size * 1.2)))
        parts.append(entry("value", "Label", label_data("Value", value_colour or style["text"], value_size, "horizontallyCentred verticallyCentred"),
                           "%d %d %d %d" % (x, band + size // 2 - vh // 2, size, vh), "No", "Show", "Always"))
    # The name label (which a labelStyle can move or grow) and the value sit over the knob: a clear knob on top
    # takes the drag (see touch_layer).
    parts.append(touch_layer(x, band, size, size, "Vertical"))
    return parts


def knob_component(style, overlay_name, knob_image, frames, bipolar=False, name_text=None, show_value=True,
                   value_size=22.0, value_colour=None, compact=False):
    """A knob slot. knob_image: (file, frames, size) for a film strip, or None for the generic knob.
    compact: None, or the compact grid ("8x4", "10x4") whose smaller slot it is drawn in."""
    if knob_image:
        image, frames, size = knob_image
        knob = knob_filmstrip_data(image, frames)
    else:
        size = 77
        knob = obj(("version", 5), ("knobType", "GenericLegacy"), ("polarity", "BiPolar" if bipolar else "UniPolar"),
                   ("dragOrientation", "Vertical"), ("handleName", "Data"))
    slot = COMPACT_GRIDS[compact]["slot"] if compact else (SLOT_W, SLOT_H)
    if compact and (size > slot[0] or size > slot[1] - 24):
        fail(None, "a knob drawn at %d px does not fit the slot of the %s grid (%d x %d px, with room for its name)." % (size, compact, slot[0], slot[1]),
             'Use a knob element of %d px or less on %s pages, or shrink this one with the control\'s "scale" '
             "(Size in the layout editor)." % (min(slot[0], slot[1] - 24), compact))
    children = [focus_child(style, slot)] + knob_stacked(style, knob, size, name_text, show_value, value_size, value_colour,
                                                         slot=slot, font_max=NAME_FONT_MAX_8X4 if compact else 26)
    return component_definition(control_actions(overlay_name), children, "00000000")


def fader_component(style, overlay_name, image, frames, name_text=None, display=None, vertical=False, length=None,
                    value_offset=(0, 0)):
    """A horizontal film-strip fader (248 x 36, or `length` wide) under a name / value header. Drawn by the Knob widget with a horizontal drag.
    vertical: an upright strip (36 x 91, or `length` tall) at the slot's left, the name and the value beside it; a vertical drag.
    value_offset: (dx, dy) px the value text moves (the element's valueOffsetX / valueOffsetY; a display is placed with it already)."""
    ox, oy = value_offset
    if vertical:
        children = [focus_child(style),
                    entry("name", "Label", name_label(style, 24.0, "left", name_text), "122 12 148 34", "No", "Show", "Always"),
                    value_entry(display, entry("value", "Label", label_data("Value", style["text"], 26.0, "left"), "%d %d 148 36" % (122 + ox, 50 + oy), "No", "Show", "Always")),
                    entry("fader", "Knob", knob_filmstrip_data(image, frames, "Vertical"), "15 8 36 %d" % (length or 91), "No", "Show", "Always")]
        return component_definition(control_actions(overlay_name), children, "00000000")
    children = [focus_child(style),
                entry("name", "Label", name_label(style, 24.0, "left", name_text), "15 8 135 34", "No", "Show", "Always"),
                value_entry(display, entry("value", "Label", label_data("Value", style["text"], 26.0, "right"), "%d %d 113 34" % (150 + ox, 8 + oy), "No", "Show", "Always")),
                entry("fader", "Knob", knob_filmstrip_data(image, frames, "Horizontal"), "15 54 %d 36" % (length or 248), "No", "Show", "Always")]
    return component_definition(control_actions(overlay_name), children, "00000000")


def bar_component(style, overlay_name, image, frames, display=None, vertical=False):
    """A slider element's bar (248 x 77, where the MPC's own slider bar sits) with the parameter's name and value
    drawn on it. The bar is a film strip, drawn by the Knob widget with a horizontal drag.
    vertical: an upright bar (77 x 91) at the slot's left, the name and the value beside it; a vertical drag."""
    if vertical:
        children = [focus_child(style),
                    entry("bar", "Knob", knob_filmstrip_data(image, frames, "Vertical"), "15 8 77 91", "No", "Show", "Always"),
                    entry("name", "Label", name_label(style, 24.0, "left", None), "100 12 163 34", "No", "Show", "Always"),
                    value_entry(display, entry("value", "Label", label_data("Value", style["text"], 28.0, "left"), "100 50 163 40", "No", "Show", "Always"))]
        return component_definition(control_actions(overlay_name), children, "00000000")
    children = [focus_child(style),
                entry("bar", "Knob", knob_filmstrip_data(image, frames, "Horizontal"), "15 15 248 77", "No", "Show", "Always"),
                entry("name", "Label", name_label(style, 24.0, "left", None), "25 17 228 34", "No", "Show", "Always"),
                value_entry(display, entry("value", "Label", label_data("Value", style["text"], 28.0, "left"), "25 50 228 40", "No", "Show", "Always")),
                touch_layer(15, 15, 248, 77, "Horizontal")]   # the name and value cover the bar
    return component_definition(control_actions(overlay_name), children, "00000000")


def toggle_component(style, overlay_name, name_text=None, on_file="toggle_on.png", off_file="toggle_off.png", display=None):
    """A bool switch: name and value text on the left, a pill toggle (Button widget) on the right."""
    children = [focus_child(style),
                entry("name", "Label", name_label(style, 26.0, "left", name_text), "15 12 170 36", "No", "Show", "Always"),
                value_entry(display, entry("value", "Label", label_data("Value", style["text"], 30.0), "15 52 170 42", "No", "Show", "Always")),
                entry("toggle", "Button", button_data(on_file, off_file, 1, 1), "186 20 84 68", "No", "Show", "Always")]
    return component_definition(control_actions(overlay_name, double_click=False), children, "00000000")


def compact_press_component(style, overlay_name, on_image, off_image, w, h, kind, name_text=None, display=None, el=None,
                            grid="8x4"):
    """A button or a switch (kind) in a compact page's slot (150 x 130 on 8x4, 120 x 130 on 10x4): the name
    centred on top, the picture centred under it (moved by the element's offsetX and offsetY), the value text
    centred at the bottom unless a button element hides it (showValue false). A button keeps its caption."""
    import ui_library
    sw, sh = COMPACT_GRIDS[grid]["slot"]
    show = kind != "button" or (el or {}).get("showValue", True)
    if display:   # no room for a value display in a compact slot: show the MPC's plain value text instead
        print("gen_ui: NOTE: a %s%s with a value display on a %s page shows plain value text instead "
              "(the display does not fit the slot; put it on a 4x4 page to keep it)."
              % (kind, ' "%s"' % name_text if name_text else "", grid))
        display = None
    lay = ui_library.compact_layout(el, w, h, show, slot=(sw, sh))
    if lay is None:
        fail(None, "a %s picture of %d x %d px does not fit the slot of the %s grid (%d x %d px, with its name%s)."
             % (kind, w, h, grid, sw, sh, " and value" if show else ""),
             "Use a smaller %s element (up to %d x %d px) on %s pages%s%s."
             % (kind, sw, sh - ui_library.COMPACT_NAME_H - (ui_library.COMPACT_VALUE_H if show else 0), grid,
                ", or hide its On / Off text" if show and kind == "button" else "",
                ', or shrink it with the control\'s "scale" (Size in the layout editor)' if kind == "button" else ""))
    bx, by, vy = lay
    nh = ui_library.COMPACT_NAME_H
    children = [focus_child(style, (sw, sh)),
                entry("name", "Label", name_label(style, float(NAME_FONT_MAX_8X4), "horizontallyCentred verticallyCentred", name_text),
                      "0 0 %d %d" % (sw, nh), "No", "Show", "Always")]
    if vy is not None:
        children.append(entry("value", "Label", label_data("Value", style["text"], 22.0, "horizontallyCentred verticallyCentred"),
                              "0 %d %d %d" % (vy, sw, sh - vy), "No", "Show", "Always"))
    children.append(entry(kind, "Button", button_data(on_image, off_image, 1, 1), "%d %d %d %d" % (bx, by, w, h), "No", "Show", "Always"))
    cap = ui_library.caption_layout(dict(el, width=w, height=h)) if kind == "button" and el else None
    if cap and cap[1]:
        words, x, y, cw, ch, just = cap[1]
        children.append(entry("caption", "Label", label_data("Text", el["caption"]["colour"], float(el["caption"]["size"]),
                                                             LABEL_JUSTIFY["centre"] if just == "centre" else "left verticallyCentred", words),
                              "%d %d %d %d" % (bx + x, by + y, cw, ch), "No", "Show", "Always"))
    return component_definition(control_actions(overlay_name, double_click=False), children, "00000000")


def button_component(style, overlay_name, on_image, off_image, w, h, name_text=None, display=None, el=None):
    """A push button (a bool parameter): name and value text on the left, the button picture on the right,
    centred vertically. The picture is drawn at its own size, so w and h are its pixel size.
    el: the library element, which may move the button (align, offsetX, offsetY; the text then goes beside it),
    hide the value text (showValue false) and put a caption on the button (its words as a label here, its wave
    glyphs already in the pictures)."""
    import ui_library
    lay = dict(el or {}, width=w, height=h)
    bx, by, _, _, tx, lw = ui_library.button_layout(lay)
    children = [focus_child(style),
                entry("name", "Label", name_label(style, 26.0, "left", name_text), "%d 12 %d 36" % (tx, lw), "No", "Show", "Always")]
    if display or (el or {}).get("showValue", True):
        children.append(value_entry(display, entry("value", "Label", label_data("Value", style["text"], 30.0),
                                                   "%d 52 %d 42" % (tx, lw), "No", "Show", "Always")))
    children.append(entry("button", "Button", button_data(on_image, off_image, 1, 1), "%d %d %d %d" % (bx, by, w, h), "No", "Show", "Always"))
    cap = ui_library.caption_layout(lay) if el else None
    if cap and cap[1]:   # drawn over the button, so the touch still reaches it through the label
        words, x, y, cw, ch, just = cap[1]
        children.append(entry("caption", "Label", label_data("Text", el["caption"]["colour"], float(el["caption"]["size"]),
                                                             LABEL_JUSTIFY["centre"] if just == "centre" else "left verticallyCentred", words),
                              "%d %d %d %d" % (bx + x, by + y, cw, ch), "No", "Show", "Always"))
    return component_definition(control_actions(overlay_name, double_click=False), children, "00000000")


def radio_component(style, overlay_name, n, name_text=None, files=None):
    """files: (on, off) picture names for each segment size n: {n: (on, off)}; the kit's names by default."""
    """An n-way choice switch: name on top, n segment buttons below (their captions are added by the tab)."""
    width, xs = SEGMENTS[n]
    children = [focus_child(style),
                entry("name", "Label", name_label(style, 24.0, "left", name_text), "15 8 248 34", "No", "Show", "Always")]
    for i, x in enumerate(xs):
        on_file, off_file = files if files else ("seg%d_on.png" % n, "seg%d_off.png" % n)
        children.append(entry("seg %d" % i, "Button", button_data(on_file, off_file, i, n),
                              "%d 54 %d 40" % (x, width), "No", "Show", "Always"))
    return component_definition(control_actions(overlay_name, double_click=False), children, "00000000")


def overlay_component(type_name, data, bg_colour):
    child = entry("overlay", type_name, data, "0 0 1280 800", "No", "Show", "Always")
    return component_definition([], [child], bg_colour, ignore_mouse=True)


# --------------------------------------------------------------------------------------------
# Assembling the two files
# --------------------------------------------------------------------------------------------
def image_entry(name, image, x, y, w, h):
    """A picture drawn at absolute tab coordinates; it takes no touches or focus."""
    return entry(name, "Image", obj(("version", 2), ("imageType", "Regular"), ("colour", "0"), ("image", image)),
                 "%d %d %d %d" % (x, y, w, h), "No", "Show", "Always")


def plotter_data(style, plot_range, el=None, history=(None, None)):
    """A scrolling trace of one display-only parameter. The 'Data' handle is remapped to the parameter.
    el: a plotter element (its colours, line width, fill and history), or None for the layout's style."""
    lo, hi = plot_range
    if el is None:
        acc = style["accent"]
        line, bg, fill, hist = acc, style["background"], "40" + acc[2:], "30" + acc[2:]
        width, fill_on, hist_on, hist_time = 2.0, True, True, PLOTTER_HISTORY_SECONDS
    else:
        import ui_library
        c = ui_library.display_colours(el, style)
        line, bg, fill, hist = c["line"], c["background"], c["fill"], c["history"]
        width, fill_on, hist_on, hist_time = el["lineWidth"], el["fill"], el["history"], el["historyTime"]
    if history[0] is not None:
        hist_time = history[0]
    skip = 5 if history[1] is None else history[1]
    fill_start = fill if fill_on else "00" + fill[2:]
    return obj(("version", 2), ("backgroundColour", bg), ("drawLine", True),
               ("lineDirection", "Up"), ("lineColourStart", line), ("lineColourEnd", line),
               ("horizLineGradient", False), ("lineWidth", float(width)),
               ("fillColourStart", fill_start), ("fillColourEnd", "00" + fill[2:]),
               ("horizFillGradient", False), ("fillZero", 0.0), ("dataHandle", "Data"),
               ("dataMin", lo), ("dataMax", hi), ("drawHistory", bool(hist_on)), ("historyDirection", "Left"),
               ("historyColour1", hist), ("historyColour2", "08" + hist[2:]),
               ("historyTime", float(hist_time)), ("historySkipFrames", int(skip)))


def meter_data(ctl, style):
    """A level meter from two pictures: the unlit one, and the lit one revealed up to the value. The parameter is
    named directly (a "Hold/" handle gives the peak hold)."""
    import ui_library
    el = ctl.element_def
    c = ui_library.display_colours(el, style)
    off, on = ctl.meter_files
    hold = bool(el and el.get("peakHold"))
    handle = ctl.param.handle
    return obj(("version", 3), ("direction", "Up" if el and el.get("vertical") else "Right"), ("invert", False),
               ("inactiveImage", off), ("peakImage", on), ("rmsImage", on),
               ("peakHandle", handle), ("rmsHandle", handle), ("peakHoldHandle", "Hold/" + handle if hold else "Invalid"),
               ("peakHoldSize", int(el["holdSize"]) if el else 4), ("peakHoldColour", c["hold"] if hold else "0"))


def envelope_data(ctl, style):
    """An editable envelope: one parameter per stage (an unbound stage is "Invalid"), drawn by the MPC."""
    import ui_library
    el = ctl.element_def
    c = ui_library.display_colours(el or {"type": "envelope"}, style)
    header = bool(el and el.get("header"))
    pairs = [("version", 1), ("envelopeType", ctl.env_type), ("envelopeStyle", "WithHeader" if header else "WithoutHeader"),
             ("envelopeName", (ctl.label or "Envelope").replace("\n", " ") if header else ""),
             ("backgroundColour", c["background"]), ("scaleColour", c["scale"]), ("lineColour", c["line"]),
             ("fillColour", c["fill"]), ("highlightColour", c["highlight"]),
             ("lineWidth", int(el["lineWidth"]) if el else 3),
             ("handleWidth", int(el["handleSize"]) if el else 15), ("handleHeight", int(round((el["handleSize"] if el else 15) * 2 / 3.0))),
             ("handleShape", "Square" if el and el.get("handleShape") == "square" else "Circle"),
             ("handleLineWidth", 2), ("handleLineColour", c["handle"]), ("handleFillColour", c["handleFill"]),
             ("handleTextColour", c["handleText"]), ("handleLineWidthOnPressed", 2), ("handleLineColourOnPressed", c["handle"]),
             ("handleFillColourOnPressed", c["line"]), ("handleTextColourOnPressed", c["handleText"]),
             ("handleArrowLineColourOnPressed", c["handle"]), ("handleArrowFillColourOnPressed", c["line"])]
    stages = ENV_TYPES[ctl.env_type]
    for s in ENV_STAGE_ORDER:
        if s in stages:
            p = ctl.env_params.get(s)
            pairs.append((s + "Handle", p.handle if p is not None else "Invalid"))
    # The curve-shape handles: the plugin has no shape parameters, so they are unbound and hidden.
    for s, shape in (("attack", "attackShapeHandle"), ("decay1", "decay1ShapeHandle"), ("decay", "decayShapeHandle"),
                     ("release", "releaseShapeHandle")):
        if s in stages:
            pairs.append((shape, "Invalid"))
    pairs += [("forceHideShapeHandles", True), ("forceCurveShape", 0.5),
              ("curveType", "Exponential" if el and el.get("curve") == "exponential" else "Quadratic")]
    return Obj(pairs)


def path_data(ctl, style):
    """A vector drawing in the control's box: its own path and colour, else its element's."""
    import ui_library
    el = ctl.element_def
    path = ctl.path or (el["path"] if el else "")
    colour = ctl.path_colour or ui_library.display_colours(el or {"type": "path"}, style)["fill"]
    opacity = ctl.path_opacity if ctl.path_opacity is not None else (el["opacity"] if el else 1.0)
    return obj(("version", 1), ("handleName", "Invalid"), ("path", path), ("drawPath", True),
               ("colour", colour), ("opacity", float(opacity)))


def display_entries(ctl, i, x, y, style, invalidating):
    """The tab entries of a display widget at (x, y): the widget in its box, and its name in a band under it
    (none for a path, an envelope with a header, or a control whose label is "")."""
    w, h = ctl.size
    name = ctl.label if ctl.label is not None else (ctl.param.name if ctl.param is not None else "")
    header = ctl.widget == "envelope" and bool(ctl.element_def and ctl.element_def.get("header"))
    show_name = ctl.widget != "path" and not header and name != ""
    bh = h - NAME_BAND if show_name and h - NAME_BAND >= MIN_BOX else h
    show_name = show_name and bh != h
    box = "%d %d %d %d" % (x, y, w, bh)
    tag = ctl.param.name if ctl.param is not None else "%s %d" % (ctl.widget, i)
    out = []
    if ctl.widget == "plotter":
        out.append(entry(tag + " plot", "Plotter", plotter_data(style, ctl.plot_range, ctl.element_def,
                                                                getattr(ctl, "plot_history", (None, None))), box,
                         "No", "Hide", "Always", remap=[("Data", ctl.param.handle)], invalidating=invalidating))
    elif ctl.widget == "meter":
        out.append(entry(tag + " meter", "Meter", meter_data(ctl, style), box, "No", "Hide", "Always", invalidating=invalidating))
    elif ctl.widget == "envelope":
        out.append(entry(tag, "Envelope", envelope_data(ctl, style), box, "No", "Show", "Always", invalidating=invalidating))
    elif ctl.widget == "path":
        out.append(entry(tag, "Path", path_data(ctl, style), box, "No", "Show", "Always", invalidating=invalidating))
    elif ctl.widget == "readout" and ctl.dim:
        # "dimWhen": drawn twice, at full strength while the condition does not hold and at 50 % while it does,
        # each shown only then. One entry set per range of choices (conditions on one entry are ANDed).
        for dimmed in (False, True):
            for k, cond in enumerate(dim_conditions(ctl.dim, dimmed)):
                inv = list(invalidating or []) + [cond]
                sub = "%s%s" % (" dim" if dimmed else "", " %d" % (k + 1) if k else "")
                out.extend(readout_entries(ctl, tag + sub, x, y, w, bh, box, inv, dimmed, show_name, name, style))
        return out
    elif ctl.widget == "readout":
        return readout_entries(ctl, tag, x, y, w, bh, box, invalidating, False, show_name, name, style)
    if show_name:
        text = ctl.label.replace("\n", " ") if ctl.label is not None else (None if ctl.param is not None else name)
        out.append(entry(tag + " name", "Label", name_label(style, 22.0, "left", text),
                         "%d %d %d 24" % (x, y + bh + 4, w), "No", "Show" if ctl.param is None else "Hide", "Always",
                         remap=[("Data", ctl.param.handle if ctl.param is not None else TEXT_HANDLE)], invalidating=invalidating))
    return out


def half_alpha(argb, opacity=0.5):
    """An ARGB colour at a fraction (default half) of its opacity."""
    return "%02x%s" % (int(round(int(argb[:2], 16) * opacity)), argb[2:])


def dim_conditions(dim, dimmed):
    """The conditions (one per entry: conditions on one entry are ANDed) under which a "dimWhen" control is drawn
    dimmed (dimmed=True) or at full strength: one IndexedEnabling / RangedEnabling per run of choices."""
    p, idx, neg = dim[:3]
    n = len(p.choices)
    hit = (lambda c: c != idx) if neg else (lambda c: c == idx)
    want = [c for c in range(n) if hit(c) == dimmed]
    runs, out = [], []
    for c in want:
        if runs and runs[-1][1] == c - 1:
            runs[-1][1] = c
        else:
            runs.append([c, c])
    for a, b in runs:
        out.append("IndexedEnabling/%d/%d/%s" % (a, n, p.handle) if a == b else "RangedEnabling/%d/%d/%d/%s" % (a, b, n, p.handle))
    return out


def readout_entries(ctl, tag, x, y, w, bh, box, invalidating, dimmed, show_name, name, style):
    """A readout's panel, value text (a field when it has an "overlay") and name band; at 50 % when dimmed. With
    conditions (invalidating) every piece hides while they do not hold."""
    out = []
    if show_name and getattr(ctl, "label_top", False):   # "labelPos": "top": the name band above, the box under it
        name_y, y = y, y + NAME_BAND
        box = "%d %d %d %d" % (x, y, w, bh)
    else:
        name_y = y + bh + 4
    op = ctl.dim[3] if dimmed else 1.0
    hide = "Hide" if invalidating else "Show"
    panel = ctl.meter_files[1] if dimmed else ctl.meter_files[0]
    out.append(entry(tag + " panel", "Image", obj(("version", 2), ("imageType", "Regular"), ("colour", "0"), ("image", panel)),
                     box, "No", hide, "Always", invalidating=invalidating))
    tx, tw, th = readout_text_box(ctl, w, bh)
    label = readout_label_data(ctl, bh)
    if dimmed:
        tcol = _get(label, "textStyle")
        _set(tcol, "colour", half_alpha(_get(tcol, "colour"), op))
    if getattr(ctl, "field", False):
        # The text in a component of its own that a touch focuses (its Q-Link) and a double tap opens the list
        # in, as the sequencer page's pattern length does. The whole panel takes the touch.
        ty = (bh - th) // 2
        ov = "menu overlay" if ctl.overlay == "menu" else ("knob overlay bipolar" if ctl.bipolar else "knob overlay")
        acts = [action("Mouse Down", "Q-Link", "Data"), action("Double Click", "Show Overlay", "Data", ov),
                action("Enter Pressed", "Show Overlay", "Data", ov)]
        key = "rdm" + hashlib.sha1((dump_json(label) + "%dx%d %d %d %d" % (w, bh, tx, ty, tw) + dump_json(acts)).encode("utf-8")).hexdigest()[:10]
        SEQ_BUTTON_DEFS[key] = component_definition(
            acts, [entry("value", "Label", label, "%d %d %d %d" % (tx, ty, tw, th), "No", "Show", "Always")], "00000000")
        out.append(entry(tag + " text", key, obj(("version", 1), ("handleName", "Data")), box, "No", "Hide", "Always",
                         remap=[("Data", ctl.param.handle)], invalidating=invalidating))
    else:
        out.append(entry(tag + " text", "Label", label, "%d %d %d %d" % (x + tx, y + (bh - th) // 2, tw, th),
                         "No", "Hide", "Always", remap=[("Data", ctl.param.handle)], invalidating=invalidating))
    if show_name:
        text = ctl.label.replace("\n", " ") if ctl.label is not None else (None if ctl.param is not None else name)
        nl = name_label(style, 22.0, "left", text)
        if dimmed:
            ts = _get(nl, "textStyle")
            _set(ts, "colour", half_alpha(_get(ts, "colour"), op))
        out.append(entry(tag + " name", "Label", nl, "%d %d %d 24" % (x, name_y, w), "No", "Hide", "Always",
                         remap=[("Data", ctl.param.handle)], invalidating=invalidating))
    return out


def readout_text_size(ctl, bh):
    ls = ctl.label_style or {}
    return float(ls["size"]) if "size" in ls else float(max(12, min(40, int(bh * 0.5))))


def readout_text_box(ctl, w, bh):
    """Where a readout's text sits in its panel: (x offset, width, height). Its labelStyle dx moves it; the
    same sums as readoutTextBox() in tools/ui_editor.html."""
    ls = ctl.label_style or {}
    pad = 14
    th = min(bh, int(math.ceil(readout_text_size(ctl, bh) * 1.3)))
    x = max(0, min(w - 1, pad + ls.get("dx", 0)))
    return x, max(1, min(w - 2 * pad, w - x)), th


def readout_label_data(ctl, bh):
    """The value text of a readout: its labelStyle (font, style, size, align, colour) or the LED-red default."""
    ls = ctl.label_style or {}
    colour = ls.get("colour", ctl.path_colour or READOUT_COLOUR)
    just = {"left": "left verticallyCentred", "right": "right verticallyCentred",
            "centre": "horizontallyCentred verticallyCentred"}[ls.get("align", "left")]
    data = label_data("Value", colour, readout_text_size(ctl, bh), just)
    font = _get(_get(data, "textStyle"), "font")
    _set(font, "name", ls.get("font", "Nexa"))
    _set(font, "style", ls.get("style", "SemiBold"))
    return data


# --------------------------------------------------------------------------------------------
# Step-sequencer page ("sequencer": "bass"), modelled on the AcidBox web version: a row of 16 step cells
# (note, accent and slide marks, the selected step, the playing step), and an editor for the selected step
# (a one-octave piano, Low / Mid / High, Accent / Slide / Rest), with the pattern, its length and
# Randomize / Clear / Shift above. Every control is a Button, Slider, Label or Image bound straight to a plugin
# parameter, so the plugin does the editing (see plugins/AcidDreamBox/src/AcidBox.cpp).
# --------------------------------------------------------------------------------------------
SEQ_ROLES = {"pattern": "Bass Pattern", "length": "Pattern Length", "edit": "Edit Step", "note": "Note", "octave": "Octave",
             "accent": "Step Accent", "slide": "Step Slide", "rest": "Step Rest", "random": "Randomize",
             "clear": "Clear", "left": "Shift Left", "right": "Shift Right", "play": "Play Step"}
for _i in range(1, 17):
    SEQ_ROLES["step%d" % _i] = "Step %d" % _i
    SEQ_ROLES["acc%d" % _i] = "Acc %d" % _i
    SEQ_ROLES["slide%d" % _i] = "Slide %d" % _i
# Default hardware knobs on a sequencer page (rows banking: bank 1 = Q13..Q16, bank 2 = Q9..Q12).
SEQ_QLINKS = {13: "edit", 14: "note", 15: "octave", 16: "length", 9: "accent", 10: "slide", 11: "rest", 12: "pattern"}
# Pattern tools on the bass page, drawn when the plugin has these parameters.
SEQ_BASS_OPTIONAL = {"copy": "Copy Pattern", "paste": "Paste Pattern", "up": "Transpose Up", "down": "Transpose Down",
                     "undo": "Undo Pattern", "pad": "Pad Note", "rec": "Live Rec",
                     "lendown": "Length Down", "lenup": "Length Up"}
for _i in range(17, 33):   # steps 17-32 (AcidBox v1.6): a second row of cells when the plugin has all of them
    SEQ_BASS_OPTIONAL["step%d" % _i] = "Step %d" % _i
    SEQ_BASS_OPTIONAL["acc%d" % _i] = "Acc %d" % _i
    SEQ_BASS_OPTIONAL["slide%d" % _i] = "Slide %d" % _i


def seq_steps(sq):
    """How many step cells a bass page draws: 32 when the plugin has steps 17-32 (Step / Acc / Slide 17..32), else 16.
    The plugin's Edit Step then runs 1..32 and Play Step 0..32 (params.json reads a 32-value Edit Step as an int,
    so its choices are not checked here)."""
    if all(("%s%d" % (k, i)) in sq for i in range(17, 33) for k in ("step", "acc", "slide")):
        return 32
    return 16


def seq_cell(i):
    """Tab rectangle of step cell i (0-based): 16 to a row."""
    return (8 + (i % 16) * (SEQ_CELL_W + SEQ_CELL_GAP), SEQ_CELL_Y + (i // 16) * SEQ_ROW_DY, SEQ_CELL_W, SEQ_CELL_H)

# "sequencer": "drums": a grid of 5 drums x 16 steps for the selected drum pattern, with A-D and the pattern tools.
SEQ_DRUM_ROWS = (("Kick", "KICK"), ("Snare", "SNARE"), ("Clap", "CLAP"), ("CH", "CL HAT"), ("OH", "OP HAT"))
SEQ_DRUM_ROLES = {"pattern": "Drum Pattern", "clear": "Drum Clear", "random": "Drum Randomize", "copy": "Drum Copy",
                  "paste": "Drum Paste", "undo": "Drum Undo", "play": "Drum Play Step"}
for _d, (_pname, _caption) in enumerate(SEQ_DRUM_ROWS):
    for _i in range(1, 17):
        SEQ_DRUM_ROLES["d%d_%d" % (_d, _i)] = "%s %d" % (_pname, _i)
# Step velocity (AcidBox 1.9.39), drawn when the plugin has it: a bar under each step that is on (its length is the
# step's velocity), an outline round the selected step, and the selected step's velocity in a field on top.
SEQ_DRUM_OPTIONAL = {"dedit": "Drum Edit Step", "dstepvel": "Drum Step Vel", "dselect": "Drum Select"}
for _d, (_pname, _caption) in enumerate(SEQ_DRUM_ROWS):
    for _i in range(1, 17):
        SEQ_DRUM_OPTIONAL["v%d_%d" % (_d, _i)] = "%s Vel %d" % (_pname, _i)
# Audition (AcidBox 1.9.49): a tap on a drum's name plays it, when the plugin has "Hear <drum>" (it springs back).
for _d, (_pname, _caption) in enumerate(SEQ_DRUM_ROWS):
    SEQ_DRUM_OPTIONAL["hear%d" % _d] = "Hear %s" % _pname
# "sequencer": "song": the chain of bars, each with its bass and its drum pattern.
SEQ_SONG_ROLES = {"song": "Song", "length": "Song Length", "pos": "Song Bar"}
for _i in range(1, 17):
    SEQ_SONG_ROLES["bass%d" % _i] = "Bar %d Bass" % _i
    SEQ_SONG_ROLES["drum%d" % _i] = "Bar %d Drums" % _i
# kind -> (parameters it needs, parameters it uses when they are there, default hardware knobs)
SEQ_KINDS = {"bass": (SEQ_ROLES, SEQ_BASS_OPTIONAL, SEQ_QLINKS),
             "drums": (SEQ_DRUM_ROLES, SEQ_DRUM_OPTIONAL, {13: "pattern", 16: "dstepvel"}),
             "song": (SEQ_SONG_ROLES, {}, {13: "length", 14: "song"})}
SEQ_DCELL_W, SEQ_DCELL_H, SEQ_DCELL_X, SEQ_DCELL_Y, SEQ_DCELL_DX, SEQ_DCELL_DY = 66, 90, 100, 118, 73, 100
# With step velocity the switch is this tall, and its velocity bar sits under it (in the rest of the 90)
SEQ_DCELL_VH, SEQ_DVEL_LEVELS, SEQ_DVEL_FIELD = 80, 8, (352, 32, 90, 57)
SEQ_SCELL_W, SEQ_SCELL_H = 72, 110

# Colours from the web version's dark theme (ARGB).
SEQ_COL = {"cell": "ff1a2347", "beat": "ff212c58", "line": "ff3a4472", "ink": "fff0cf3e", "soft": "ffa9a487",
           "white": "ff2a3666", "black": "ff0c1128", "dim": "96080808", "clear": "02000000"}
# Two rows of 16 step cells (steps 17-32 are drawn when the plugin has them), then the keyboard and the editor.
SEQ_CELL_W, SEQ_CELL_H, SEQ_CELL_GAP, SEQ_CELL_Y, SEQ_ROW_DY = 72, 96, 7, 96, 102
SEQ_KEY_X, SEQ_KEY_Y, SEQ_WHITE_W, SEQ_WHITE_H, SEQ_BLACK_W, SEQ_BLACK_H = 16, 348, 92, 165, 56, 101
# Editor columns right of the keyboard: Octave / Accent-Slide-Rest buttons (as wide as "Accent"), the pad
# switches, then the pattern tools; two button rows.
SEQ_ED_X, SEQ_ED_W, SEQ_ED_DX, SEQ_PAD_X, SEQ_PAD_W, SEQ_TOOL_X = 676, 100, 108, 1004, 92, 1108
SEQ_ROW1_Y, SEQ_ROW2_Y = 376, 488
SEQ_WHITE = [0, 2, 4, 5, 7, 9, 11]
SEQ_BLACK = [(1, 0), (3, 1), (6, 3), (8, 4), (10, 5)]   # (note, the white key it sits after)
SEQ_NAMES = ["C", "C#", "D", "D#", "E", "F", "F#", "G", "G#", "A", "A#", "B"]
# "sequencerOptions" on the page: sizes in tab pixels (min, max, default) and the colours above that can be changed.
SEQ_OPTION_SIZES = {"keyHeight": (100, 240, SEQ_WHITE_H), "buttonHeight": (48, 80, 68)}
SEQ_OPTION_COLOURS = ("cell", "beat", "line", "ink", "soft", "white", "black")


def seq_options(spec, where):
    """A sequencer page's look: {"col": colours, "white_h", "black_h", "btn_h", "tag"}. tag is "" for the standard
    look, else a short code put in its picture names, so pages with different looks do not share pictures."""
    spec = {} if spec is None else spec
    if not isinstance(spec, dict):
        fail(where, "must be an object, for example {\"keyHeight\": 140}.")
    unknown = sorted(set(spec) - set(SEQ_OPTION_SIZES) - {"colours", "buttonElement"})
    if unknown:
        fail(where, "unknown setting %s." % ", ".join(json.dumps(k) for k in unknown),
             "Known settings: %s, colours, buttonElement." % ", ".join(sorted(SEQ_OPTION_SIZES)))
    out = {"col": dict(SEQ_COL), "element": seq_button_element(spec.get("buttonElement"), where)}
    sizes = {}
    for key, (lo, hi, default) in SEQ_OPTION_SIZES.items():
        v = spec.get(key, default)
        if isinstance(v, bool) or not isinstance(v, (int, float)) or not lo <= v <= hi:
            fail(where, '"%s" must be a number from %d to %d (tab pixels), got %s.' % (key, lo, hi, json.dumps(v)))
        sizes[key] = int(round(v))
    colours = spec.get("colours", {})
    if not isinstance(colours, dict):
        fail(where, '"colours" must be an object, for example {"ink": "ffffffff"}.')
    for key, v in colours.items():
        if key not in SEQ_OPTION_COLOURS:
            fail(where, 'unknown colour "%s".' % key, "Known colours: %s." % ", ".join(SEQ_OPTION_COLOURS))
        if not isinstance(v, str) or not re.match(r"^[0-9a-fA-F]{8}$", v):
            fail(where, 'colour "%s" must be 8 hex digits (AARRGGBB), got %s.' % (key, json.dumps(v)))
        out["col"][key] = v.lower()
    out["white_h"] = sizes["keyHeight"]
    out["black_h"] = int(round(sizes["keyHeight"] * SEQ_BLACK_H / float(SEQ_WHITE_H)))
    out["btn_h"] = sizes["buttonHeight"]
    changed = {k: v for k, v in sizes.items() if v != SEQ_OPTION_SIZES[k][2]}
    changed.update({k: v for k, v in out["col"].items() if v != SEQ_COL[k]})
    if out["element"]:
        changed["element"] = element_signature(out["element"])
    out["tag"] = hashlib.sha1(dump_json(sorted(changed.items())).encode("utf-8")).hexdigest()[:6] if changed else ""
    return out


# "bankOptions" on a BANKS page: a ready-made look, then single colours on top. The names map onto the sequencer
# colours the page is drawn with (panel = cell, outline = line, name = ink, heading = soft) plus four of its own.
BANK_LOOKS = ("navy", "mpc", "kit")
BANK_COLOUR_NAMES = ("panel", "outline", "highlight", "name", "heading", "text", "warning", "background")
BANK_TO_SEQ = {"panel": "cell", "outline": "line", "name": "ink", "heading": "soft"}
# "textSizes": the heights (px) of the page's kinds of text, and their defaults.
BANK_TEXT_SIZES = {"title": 24.0, "name": 30.0, "bankTile": 24.0, "progTile": 22.0, "caption": 24.0, "page": 24.0,
                   "status": 20.0, "key": 34.0, "keySpecial": 26.0, "typed": 40.0}


def bank_look(look, style):
    """The colours of a look: {bank colour name: ARGB}. "navy" is the sequencer pages' look (the default); "mpc" is
    greys with white names; "kit" is greys with the names in the kit's accent. highlight, text, warning and
    background follow the ui.json "style" unless the look or "colours" say otherwise."""
    c = {"panel": SEQ_COL["cell"], "outline": SEQ_COL["line"], "name": SEQ_COL["ink"], "heading": SEQ_COL["soft"],
         "highlight": style["accent"], "text": style["text"], "warning": style["accent"], "background": style["background"]}
    if look == "mpc":
        c.update(panel="ff262628", outline="ff48484c", name="ffffffff", heading="ff8e8e93")
    elif look == "kit":
        c.update(panel="ff1c1c1e", outline="ff3a3a3e", name=style["accent"], heading="ffa0a0a4")
    return c


def bank_options(spec, where, style):
    """A BANKS page's look, in the form seq_options returns (so it shares the sequencer pictures), plus "acc" (lit
    buttons), "text", "warn" and "bg". With no bankOptions it is exactly the standard sequencer look."""
    spec = {} if spec is None else spec
    if not isinstance(spec, dict):
        fail(where, 'must be an object, for example {"look": "mpc"} or {"colours": {"name": "ffffffff"}}.')
    unknown = sorted(set(spec) - {"look", "colours", "corners", "buttonElement", "textStyle", "textSizes", "litRows"})
    if unknown:
        fail(where, "unknown setting %s." % ", ".join(json.dumps(k) for k in unknown),
             "Known settings: look, colours, corners, buttonElement, textStyle, textSizes, litRows.")
    corners = spec.get("corners")
    if corners is not None and (isinstance(corners, bool) or not isinstance(corners, (int, float)) or not 0 <= corners <= 200):
        fail(where, '"corners" must be a number of pixels from 0 (square) to 200, got %s.' % json.dumps(corners),
             "Leave it out for fully round buttons.")
    look = spec.get("look", "navy")
    if look not in BANK_LOOKS:
        fail(where, '"look" must be one of %s, got %s.' % (", ".join('"%s"' % k for k in BANK_LOOKS), json.dumps(look)))
    c = bank_look(look, style)
    colours = spec.get("colours", {})
    if not isinstance(colours, dict):
        fail(where, '"colours" must be an object, for example {"name": "ffffffff"}.')
    for key, v in colours.items():
        if key not in BANK_COLOUR_NAMES:
            fail(where, 'unknown colour "%s".' % key, "Known colours: %s." % ", ".join(BANK_COLOUR_NAMES))
        if not isinstance(v, str) or not re.match(r"^[0-9a-fA-F]{8}$", v):
            fail(where, 'colour "%s" must be 8 hex digits (AARRGGBB), got %s.' % (key, json.dumps(v)))
        c[key] = v.lower()
    out = seq_options(None, where)
    out["element"] = seq_button_element(spec.get("buttonElement"), where)
    for k, s in BANK_TO_SEQ.items():
        out["col"][s] = c[k]
    out["acc"], out["text"], out["warn"], out["bg"] = c["highlight"], c["text"], c["warning"], c["background"]
    out["corners"] = None if corners is None else float(corners)   # button corner radius; None: half the height
    # "textStyle": the font, style and case of every text on the page ({"font": "Titillium Web", "style": "SemiBold",
    # "case": "Upper Case"}); "textSizes": the heights of its kinds of text; "litRows": the selected bank and program
    # rows as a solid face with their name in another colour ({"face": AARRGGBB, "text": AARRGGBB}) in place of the
    # see-through lit edge.
    ts = spec.get("textStyle", {})
    if not isinstance(ts, dict) or set(ts) - {"font", "style", "case"}:
        fail(where, '"textStyle" must be an object with "font", "style" and "case", for example '
                    '{"font": "Titillium Web", "style": "SemiBold", "case": "Upper Case"}.')
    if "font" in ts and ts["font"] not in FONTS:
        fail(where, '"textStyle".font must be one of %s, got %s.' % (", ".join('"%s"' % f for f in FONTS), json.dumps(ts["font"])))
    if "case" in ts and ts["case"] not in ("Original", "Upper Case", "Lower Case"):
        fail(where, '"textStyle".case must be "Original", "Upper Case" or "Lower Case", got %s.' % json.dumps(ts["case"]))
    out["ts"] = dict(ts)
    sizes = spec.get("textSizes", {})
    if not isinstance(sizes, dict) or set(sizes) - set(BANK_TEXT_SIZES) or \
            any(isinstance(v, bool) or not isinstance(v, (int, float)) or not 10 <= v <= 80 for v in sizes.values()):
        fail(where, '"textSizes" must map %s to heights in px (10-80).' % ", ".join(BANK_TEXT_SIZES))
    out["sizes"] = dict(BANK_TEXT_SIZES, **{k: float(v) for k, v in sizes.items()})
    lit = spec.get("litRows")
    if lit is not None:
        if not isinstance(lit, dict) or set(lit) != {"face", "text"} or \
                not all(isinstance(v, str) and re.match(r"^[0-9a-fA-F]{8}$", v) for v in lit.values()):
            fail(where, '"litRows" must be {"face": AARRGGBB, "text": AARRGGBB}.')
        if out["element"]:
            fail(where, '"litRows" and "buttonElement" cannot be used together.')
        lit = {k: v.lower() for k, v in lit.items()}
    out["lit"] = lit
    std = bank_look("navy", style)
    changed = {k: v for k, v in c.items() if v != std[k]}
    # Only the pictures' colours go in the tag (text, warning and background are drawn without pictures).
    pics = {k: v for k, v in changed.items() if k in BANK_TO_SEQ or k == "highlight"}
    if corners is not None:
        pics["corners"] = "%g" % corners
    if out["element"]:
        pics["element"] = element_signature(out["element"])
    if lit:
        pics["lit"] = lit["face"]
    out["tag"] = ("bk" + hashlib.sha1(dump_json(sorted(pics.items())).encode("utf-8")).hexdigest()[:6]) if pics else ""
    return out


def seq_button_element(name, where):
    """A sequencer or BANKS page's "buttonElement": a switch or button element of the UI library whose look (the
    kit face with its gradient, and its highlight band: width, spread, fade, softness) the page's buttons take.
    Returns the element dict, or None."""
    if name is None:
        return None
    import ui_library
    if not isinstance(name, str) or not name:
        fail(where, '"buttonElement" must be the name of a switch or button element, got %s.' % json.dumps(name))
    try:
        el = ui_library.load_element(ui_library.find_element(name))
    except ui_library.ElementError as e:
        fail(where, '"buttonElement": %s' % e)
    if el["type"] not in ("switch", "button"):
        fail(where, '"buttonElement" must be a switch or button element; "%s" is a %s.' % (name, el["type"]))
    return el


def element_signature(el):
    """A short hash of an element's settings, so a changed element gives its pictures new names."""
    return hashlib.sha1(dump_json(sorted((k, v) for k, v in el.items())).encode("utf-8")).hexdigest()[:8]


def seq_png(opts, name):
    """The file name of one of a sequencer page's pictures: seq_cell_bg.png, or seq-<tag>_cell_bg.png for a changed look."""
    return ("seq-%s_%s" % (opts["tag"], name)) if opts["tag"] else "seq_" + name


SEQ_BUTTON_DEFS = {}   # definition key -> component wrapping one sequencer button or the length menu; filled while tabs are built
# Touch rule found on the MPC One: a label or picture drawn over a button takes the touch (and hands it to the page,
# not to the button), so a button must be the top layer of its area. Here each button is drawn last, with a nearly
# clear picture (just its outline, or a tint when lit); its background, caption, note and marks sit underneath and
# show through. The keys keep solid pictures and have their names below the keyboard instead.


def write_shape_png(path, w, h, fill, outline=None, stroke=0, radius=8.0, ellipse=False):
    """A filled rounded rectangle (or ellipse) with an optional outline, as an RGBA PNG. Pure Python."""
    import zlib

    def rgba(argb):
        return tuple(int(argb[i:i + 2], 16) for i in (2, 4, 6, 0))   # ARGB -> RGBA

    f, o = rgba(fill), rgba(outline) if outline else None

    def inside(px, py, x0, y0, x1, y1, r):
        if ellipse:
            cx, cy, rx, ry = (x0 + x1) / 2.0, (y0 + y1) / 2.0, (x1 - x0) / 2.0, (y1 - y0) / 2.0
            return rx > 0 and ry > 0 and ((px - cx) / rx) ** 2 + ((py - cy) / ry) ** 2 <= 1.0
        qx = min(max(px, x0 + r), x1 - r)
        qy = min(max(py, y0 + r), y1 - r)
        return (px - qx) ** 2 + (py - qy) ** 2 <= r * r

    rows = []
    for yy in range(h):
        row = bytearray([0])
        py = yy + 0.5
        for xx in range(w):
            px = xx + 0.5
            if not inside(px, py, 0, 0, w, h, radius):
                row += bytes(rgba(SEQ_COL["clear"]))   # never fully clear: a touch anywhere in the bounds counts
            elif o and stroke and not inside(px, py, stroke, stroke, w - stroke, h - stroke, max(0.0, radius - stroke)):
                row += bytes(o)
            else:
                row += bytes(f)
        rows.append(bytes(row))

    def chunk(kind, data):
        return struct.pack(">I", len(data)) + kind + data + struct.pack(">I", zlib.crc32(kind + data) & 0xFFFFFFFF)

    png = b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", struct.pack(">IIBBBBB", w, h, 8, 6, 0, 0, 0))
    png += chunk(b"IDAT", zlib.compress(b"".join(rows), 9)) + chunk(b"IEND", b"")
    with open(path, "wb") as fh:
        fh.write(png)


def seq_layout(opts, sq, kind="bass"):
    """The page's caption buttons (tab pixels): (role, (x, y, w, h), button id, group size, caption)."""
    buttons = []
    bh = opts["btn_h"]
    if kind == "drums":
        for k, name in enumerate("ABCD"):
            buttons.append(("pattern", (16 + k * 81, 32, 73, 57), k, 4, name))
        buttons.append(("random", (560, 32, 195, 57), 1, 1, "Randomize"))
        buttons.append(("clear", (767, 32, 130, 57), 1, 1, "Clear"))
        buttons.append(("copy", (909, 32, 110, 57), 1, 1, "Copy"))
        buttons.append(("paste", (1029, 32, 110, 57), 1, 1, "Paste"))
        buttons.append(("undo", (1149, 32, 115, 57), 1, 1, "Undo"))
        if "dselect" in sq:
            buttons.append(("dselect", (452, 32, 98, 57), 1, 1, "Select"))
        return buttons
    if kind == "song":
        return [("song", (16, 32, 130, 57), 1, 1, "Song")]
    if kind == "banks":   # only for the picture sizes; bank_page draws them
        return [(r, rect, 0, 1, c) for r, rect, c in bank_layout()[0]] + [("box", rect, 0, 1, "") for _r, rect in bank_layout()[1]]
    for k, name in enumerate("ABCD"):
        buttons.append(("pattern", (16 + k * 81, 32, 73, 57), k, 4, name))
    buttons.append(("random", (560, 32, 195, 57), 1, 1, "Randomize"))
    buttons.append(("clear", (767, 32, 130, 57), 1, 1, "Clear"))
    buttons.append(("left", (909, 32, 83, 57), 1, 1, "<"))
    buttons.append(("right", (1002, 32, 83, 57), 1, 1, ">"))
    # Pattern length - and + (AcidBox v1.6), either side of the number
    if "lendown" in sq:
        buttons.append(("lendown", (352, 32, 52, 57), 1, 1, "-"))
    if "lenup" in sq:
        buttons.append(("lenup", (484, 32, 52, 57), 1, 1, "+"))
    for k, name in enumerate(("Low", "Mid", "High")):
        buttons.append(("octave", (SEQ_ED_X + k * SEQ_ED_DX, SEQ_ROW1_Y, SEQ_ED_W, bh), k, 3, name))
    for k, role in enumerate(("accent", "slide", "rest")):
        buttons.append((role, (SEQ_ED_X + k * SEQ_ED_DX, SEQ_ROW2_Y, SEQ_ED_W, bh), 1, 1, role.capitalize()))
    # Pads (AcidBox v1.4 / v1.5): Pad Note writes the selected step, Live Rec records while playing.
    for role, y, caption in (("pad", SEQ_ROW1_Y, "Note"), ("rec", SEQ_ROW2_Y, "Rec")):
        if role in sq:
            buttons.append((role, (SEQ_PAD_X, y, SEQ_PAD_W, bh), 1, 1, caption))
    # Pattern tools (v1.3 of AcidBox): only when the plugin has them.
    for role, rect, caption in (("undo", (1100, 32, 165, 57), "Undo"), ("copy", (SEQ_TOOL_X, SEQ_ROW1_Y, 78, bh), "Copy"),
                                ("paste", (SEQ_TOOL_X + 84, SEQ_ROW1_Y, 78, bh), "Paste"), ("down", (SEQ_TOOL_X, SEQ_ROW2_Y, 78, bh), "-"),
                                ("up", (SEQ_TOOL_X + 84, SEQ_ROW2_Y, 78, bh), "+")):
        if role in sq:
            buttons.append((role, rect, 1, 1, caption))
    return buttons


def seq_button_sizes(opts, sq, kind="bass"):
    return sorted({rect[2:] for _r, rect, _b, _n, _c in seq_layout(opts, sq, kind)})


def kit_face_png(path, el, th, on, w, h, radius, lit_mask=False):
    """A sequencer or BANKS page button in a library element's look: the kit face (its gradient) with the
    element's highlight band; on, the accent face. lit_mask: the lit face is laid over the button's caption,
    so it is strong at the edges and fades towards the middle (SEQ_LIT_EDGE .. SEQ_LIT_CENTRE over SEQ_LIT_REACH
    px), keeping the words readable."""
    import make_ui_kit as mk
    import math
    band = el.get("segmentHighlight", 0) if el["type"] == "switch" else el.get("highlight", 0)
    rows, _ = mk.render_button(th, on, w, h, led=False, parts={**mk.ALL_PARTS, **el.get("parts", {})}, radius=radius,
                               highlight=band, hl_spread=el.get("highlightSpread", 0.4), hl_fade=el.get("highlightFade", 0.0),
                               hl_soft=el.get("highlightSoftness", 0.0), kit_face=True)
    rad = max(0.0, min(float(radius), (h - 4) / 2.0))
    out = []
    for y, row in enumerate(rows):
        row = bytearray(row)
        for x in range(w):
            i = 4 * x + 3
            if lit_mask:
                depth = -mk.sd_rrect(x + 0.5, y + 0.5, 1, 1, w - 2, h - 4, rad)
                t = min(1.0, max(0.0, depth / SEQ_LIT_REACH))
                row[i] = int(round(row[i] * (SEQ_LIT_EDGE + (SEQ_LIT_CENTRE - SEQ_LIT_EDGE) * t)))
            row[i] = max(row[i], 2)   # never fully clear: a touch anywhere in the bounds counts
        out.append(bytes(row))
    mk.write_png(path, w, out)


SEQ_LIT_EDGE, SEQ_LIT_CENTRE, SEQ_LIT_REACH = 0.95, 0.35, 14.0


def element_face_theme(el, kit, accent):
    """The colours a page's button element is drawn in: the layout's kit theme and accent (so the buttons match the
    instrument pages), with the element's own colour choices on top."""
    import ui_library
    theme = (kit or {}).get("theme") or el["base"]
    return ui_library.element_theme(dict(el, base=theme, accent=el.get("accent") or (el.get("colours") or {}).get("accent") or accent))


def write_sequencer_pngs(out_dir, style, opts, sizes, kit=None):
    """Every picture the sequencer pages of one look use. sizes: the (w, h) of their caption buttons."""
    acc = opts.get("acc") or style["accent"]   # a BANKS page's highlight (bankOptions), else the accent
    tint, col = "55" + acc[2:], opts["col"]
    W = lambda name, *a, **k: write_shape_png(os.path.join(out_dir, seq_png(opts, name)), *a, **k)
    W("cell_bg.png", SEQ_CELL_W, SEQ_CELL_H, col["cell"], col["line"], 1)
    W("beat_bg.png", SEQ_CELL_W, SEQ_CELL_H, col["beat"], col["line"], 1)
    W("cell_off.png", SEQ_CELL_W, SEQ_CELL_H, col["clear"])
    W("cell_on.png", SEQ_CELL_W, SEQ_CELL_H, "30" + acc[2:], acc, 4)
    W("rest.png", SEQ_CELL_W, SEQ_CELL_H, col["dim"])
    # a step past the pattern length: the page background at 30 %, half the rest panel's 59 %, so the step shows at 70 %
    # (AcidBox 1.9.48; 35 % in 1.9.37, 33 % in 1.9.33). rest.png (SEQ_COL "dim") is at 59 % (69 % before 1.9.48).
    W("past.png", SEQ_CELL_W, SEQ_CELL_H, "4c" + style["background"][2:])
    W("acc.png", 14, 14, acc, ellipse=True)
    W("slide.png", 44, 6, col["ink"], radius=3)
    W("play.png", 12, 12, col["ink"], ellipse=True)
    W("white_off.png", SEQ_WHITE_W - 4, opts["white_h"], col["white"], col["line"], 1, radius=6)
    W("white_on.png", SEQ_WHITE_W - 4, opts["white_h"], acc, radius=6)
    W("black_off.png", SEQ_BLACK_W, opts["black_h"], col["black"], col["line"], 1, radius=5)
    W("black_on.png", SEQ_BLACK_W, opts["black_h"], acc, radius=5)
    # drum grid cells (solid: the button is the only thing drawn there) and song chain cells
    W("dcell_off.png", SEQ_DCELL_W, SEQ_DCELL_H, col["cell"], col["line"], 1)
    W("dbeat_off.png", SEQ_DCELL_W, SEQ_DCELL_H, col["beat"], col["line"], 1)
    W("dcell_on.png", SEQ_DCELL_W, SEQ_DCELL_H, acc, radius=8)
    W("dcellv_off.png", SEQ_DCELL_W, SEQ_DCELL_VH, col["cell"], col["line"], 1)   # the same, shorter (step velocity)
    W("dbeatv_off.png", SEQ_DCELL_W, SEQ_DCELL_VH, col["beat"], col["line"], 1)
    W("dcellv_on.png", SEQ_DCELL_W, SEQ_DCELL_VH, acc, radius=8)
    # the clear buttons over the drum names (a tap plays the drum), exactly their size: the MPC does not stretch pictures
    for tag, hh in (("", SEQ_DCELL_H), ("v", SEQ_DCELL_VH)):
        W("hear%s_off.png" % tag, SEQ_DCELL_X - 10, hh, col["clear"])
        W("hear%s_on.png" % tag, SEQ_DCELL_X - 10, hh, "30" + acc[2:], acc, 4)
    W("scell_bg.png", SEQ_SCELL_W, SEQ_SCELL_H, col["cell"], col["line"], 1)
    # drum step velocity: bars (one per level), the selected step's outline and the velocity field's box
    for k in range(1, SEQ_DVEL_LEVELS + 1):
        W("dvel_%d.png" % k, int(round(SEQ_DCELL_W * k / SEQ_DVEL_LEVELS)), 6, col["ink"], radius=3)
    W("dsel.png", SEQ_DCELL_W + 6, SEQ_DCELL_VH + 6, col["clear"], col["ink"], 3, radius=10)
    W("vfield.png", SEQ_DVEL_FIELD[2], SEQ_DVEL_FIELD[3], col["cell"], col["line"], 2, radius=8)
    W("sbeat_bg.png", SEQ_SCELL_W, SEQ_SCELL_H, col["beat"], col["line"], 1)
    el = opts.get("element")
    if el:   # "buttonElement": the buttons and drum cells take the element's look
        th = element_face_theme(el, kit, (kit or {}).get("accent") or acc)
        P = lambda name: os.path.join(out_dir, seq_png(opts, name))
        r = 8.0 if opts.get("corners") is None else opts["corners"]
        for tag, dh in (("", SEQ_DCELL_H), ("v", SEQ_DCELL_VH)):
            kit_face_png(P("dcell%s_off.png" % tag), el, th, False, SEQ_DCELL_W, dh, r)
            kit_face_png(P("dbeat%s_off.png" % tag), el, dict(th, body=th["bodyLight"], bodyLight=mix_argb(th["bodyLight"], 0.12)),
                         False, SEQ_DCELL_W, dh, r)
            kit_face_png(P("dcell%s_on.png" % tag), el, th, True, SEQ_DCELL_W, dh, r)
        beat = dict(th, body=th["bodyLight"], bodyLight=mix_argb(th["bodyLight"], 0.12))
        dark = dict(th, body=th["bodyDark"], bodyLight=th["body"])
        for name, t_, cw, ch in (("cell_bg.png", th, SEQ_CELL_W, SEQ_CELL_H), ("beat_bg.png", beat, SEQ_CELL_W, SEQ_CELL_H),
                                 ("scell_bg.png", th, SEQ_SCELL_W, SEQ_SCELL_H), ("sbeat_bg.png", beat, SEQ_SCELL_W, SEQ_SCELL_H)):
            kit_face_png(P(name), el, t_, False, cw, ch, r)   # under the step's note and marks
        kit_face_png(P("white_off.png"), el, th, False, SEQ_WHITE_W - 4, opts["white_h"], min(r, 6.0))
        kit_face_png(P("white_on.png"), el, th, True, SEQ_WHITE_W - 4, opts["white_h"], min(r, 6.0))
        kit_face_png(P("black_off.png"), el, dark, False, SEQ_BLACK_W, opts["black_h"], min(r, 5.0))
        kit_face_png(P("black_on.png"), el, th, True, SEQ_BLACK_W, opts["black_h"], min(r, 5.0))
        for (w, h) in sorted(sizes):
            kit_face_png(P("btn_%dx%d_bg.png" % (w, h)), el, th, False, w, h, r)
            W("btn_%dx%d_off.png" % (w, h), w, h, col["clear"], radius=min(h / 2.0, r))
            kit_face_png(P("btn_%dx%d_on.png" % (w, h)), el, th, True, w, h, r, lit_mask=True)
        return
    for (w, h) in sorted(sizes):
        r = h / 2.0 if opts.get("corners") is None else min(h / 2.0, opts["corners"])   # bankOptions "corners"
        W("btn_%dx%d_bg.png" % (w, h), w, h, col["cell"], col["line"], 2, radius=r)
        W("btn_%dx%d_off.png" % (w, h), w, h, col["clear"], radius=r)
        W("btn_%dx%d_on.png" % (w, h), w, h, tint, acc, 3, radius=r)
        if opts.get("lit") and (w, h) in (bank_tile("bank", 0)[2:], bank_tile("prog", 0)[2:]):   # bankOptions "litRows": a row's solid face
            W("btn_%dx%d_lit.png" % (w, h), w, h, opts["lit"]["face"], radius=r)


def mix_argb(c, t):
    """c (an RGBA tuple) moved t of the way to white."""
    return tuple(int(round(c[i] + (255 - c[i]) * t)) if i < 3 else c[i] for i in range(4))


class SeqDraw:
    """The entries of one sequencer page, in drawing order (later entries are on top and take the touch)."""

    centred = "horizontallyCentred verticallyCentred"

    def __init__(self, page, style):
        self.sq = page.sequencer
        self.kind = getattr(page, "seq_kind", None) or "bass"
        self.opts = page.seq_opts or seq_options(None, "")
        self.col = self.opts["col"]
        self.style = style
        self.kids = []
        self.anchor = self.sq.get("pattern") or self.sq.get("length") or self.sq.get("tbank")   # see TEXT_HANDLE

    def png(self, name):
        return seq_png(self.opts, name)

    def wrapped(self, name, child_type, child_data, rect, prm, actions=(), invalidating=None):
        """child_type/child_data in a component of its own, bound to prm (see SEQ_BUTTON_DEFS)."""
        key = "seqb" + hashlib.sha1((dump_json(child_data) + child_type + "%dx%d" % rect[2:] + dump_json(list(actions))).encode("utf-8")).hexdigest()[:10]
        SEQ_BUTTON_DEFS[key] = component_definition(
            list(actions), [entry(child_type.lower(), child_type, child_data, "0 0 %d %d" % rect[2:], "No", "Show", "Always")], "00000000")
        self.kids.append(entry(name, key, obj(("version", 1), ("handleName", "Data")), "%d %d %d %d" % rect, "No", "Hide", "Always",
                               remap=[("Data", prm.handle)], invalidating=invalidating))

    def button(self, name, rect, prm, on, off, bid, n, invalidating=None):
        self.wrapped(name, "Button", obj(("version", 2), ("onImage", on), ("offImage", off), ("buttonId", bid),
                                         ("numButtonsInGroup", n), ("handleName", "Data"), ("gestureBehaviour", "Instant")), rect, prm,
                     invalidating=invalidating)

    def menu(self, name, rect, prm, colour, size):
        """A value that opens the MPC's list of choices when tapped."""
        self.wrapped(name, "Label", label_data("Value", colour, size, self.centred), rect, prm,
                     actions=[action("Mouse Down", "Show Overlay", "Data", "menu overlay"),
                              action("Enter Pressed", "Show Overlay", "Data", "menu overlay")])

    def value(self, name, rect, prm, colour, size, just="left", invalidating=None):
        self.kids.append(entry(name, "Label", label_data("Value", colour, size, just), "%d %d %d %d" % rect, "No", "Hide", "Always",
                               remap=[("Data", prm.handle)], invalidating=invalidating))

    def text(self, name, rect, words, colour, size, just="left", invalidating=None):
        self.kids.append(entry(name, "Label", label_data("Text", colour, size, just, words), "%d %d %d %d" % rect, "No",
                               "Hide" if invalidating else "Show", "Always", remap=[("Data", self.anchor.handle)], invalidating=invalidating))

    def image(self, name, file, rect, invalidating=None):
        self.kids.append(entry(name, "Image", obj(("version", 2), ("imageType", "Regular"), ("colour", "0"), ("image", file)),
                               "%d %d %d %d" % rect, "No", "Hide" if invalidating else "Show", "Always", invalidating=invalidating))

    @staticmethod
    def on_when(prm, idx, steps):
        return ["IndexedEnabling/%d/%d/%s" % (idx, steps, prm.handle)]

    def layout(self):
        return seq_layout(self.opts, self.sq, self.kind)

    def captions(self):
        """Bottom layer of the caption buttons: their backgrounds and words."""
        for role, rect, bid, n, caption in self.layout():
            self.image("%s %s back" % (role, caption), self.png("btn_%dx%d_bg.png" % rect[2:]), rect)
            self.text("%s %s caption" % (role, caption), rect, caption, self.style["text"], 26.0, self.centred)

    def touch_buttons(self):
        """Top layer of the caption buttons: the part that takes the touch."""
        for role, (x, y, w, h), bid, n, caption in self.layout():
            self.button("%s %s" % (role, caption), (x, y, w, h), self.sq[role],
                        self.png("btn_%dx%d_on.png" % (w, h)), self.png("btn_%dx%d_off.png" % (w, h)), bid, n)

    def done(self):
        return component_definition([], self.kids, self.opts.get("bg") or self.style["background"])


def sequencer_component(page, style):
    d = SeqDraw(page, style)
    if d.kind == "banks":
        return bank_page(d)
    if d.kind == "drums":
        return drum_sequencer(d)
    if d.kind == "song":
        return song_sequencer(d)
    sq, col, centred = d.sq, d.col, d.centred
    white_h, black_h = d.opts["white_h"], d.opts["black_h"]
    # ---- bottom layers: backgrounds, captions, values, marks ----
    d.text("pattern title", (16, 2, 320, 26), "BASS PATTERN", col["soft"], 18.0)
    d.text("length title", (352, 2, 200, 26), "PATTERN LENGTH", col["soft"], 18.0)
    d.text("shift title", (909, 2, 176, 26), "SHIFT", col["soft"], 18.0)
    d.captions()
    steps = seq_steps(sq)
    # A step past the pattern's length is hidden: step i+1 shows while Pattern Length (1..steps, one value per step
    # count) is at least i+1. Each piece of the step carries the condition, the touch button too.
    # Steps past the pattern's length are drawn at 70 % (35 % from 2026-12-11; before, hidden): a "past" panel of the
    # page background at 30 % covers step i+1 while Pattern Length is below i+1. The MPC quantises the length's
    # normalised value (k / (steps-1)) to the condition's count by rounding down, and a value a hair under its exact
    # step (the MPC's own value slider can leave one) read as the length below. At twice the resolution length k
    # reads as 2k-1 or 2k either way: step i+1 is past the length while that reads 2i-2 or less.
    past = lambda i: ["RangedEnabling/0/%d/%d/%s" % (2 * i - 2, 2 * (steps - 1) + 1, sq["length"].handle)]
    within = lambda i: []
    for i in range(steps):
        x, y, w, h = cell = seq_cell(i)
        d.image("cell %d back" % (i + 1), d.png("beat_bg.png" if i % 4 == 0 else "cell_bg.png"), cell, within(i))
        d.text("number %d" % (i + 1), (x, y + 4, w, 22), str(i + 1), col["soft"], 18.0, centred, invalidating=within(i))
        d.value("note %d" % (i + 1), (x, y + 30, w, 40), sq["step%d" % (i + 1)], col["ink"], 30.0, centred, invalidating=within(i))
        d.image("accent %d" % (i + 1), d.png("acc.png"), (x + w - 20, y + 8, 14, 14), d.on_when(sq["acc%d" % (i + 1)], 1, 2) + within(i))
        d.image("slide %d" % (i + 1), d.png("slide.png"), (x + 14, y + h - 16, 44, 6), d.on_when(sq["slide%d" % (i + 1)], 1, 2) + within(i))
        # Play Step runs 0..steps (0 = stopped)
        d.image("playing %d" % (i + 1), d.png("play.png"), (x + 8, y + 9, 12, 12), d.on_when(sq["play"], i + 1, steps + 1) + within(i))
        d.image("rest %d" % (i + 1), d.png("rest.png"), cell, d.on_when(sq["step%d" % (i + 1)], 0, 37) + within(i))
        if i > 0:
            d.image("past %d" % (i + 1), d.png("past.png"), cell, past(i))
    row_end = SEQ_CELL_Y + SEQ_ROW_DY + SEQ_CELL_H   # below the second row (empty with 16 steps)
    d.text("step title", (16, row_end + 8, 90, 40), "STEP", col["soft"], 26.0)
    d.value("step value", (96, row_end + 4, 80, 46), sq["edit"], col["ink"], 34.0)
    for wi, n in enumerate(SEQ_WHITE):   # key names under the keyboard, clear of the keys
        d.text("key %s name" % SEQ_NAMES[n], (SEQ_KEY_X + wi * SEQ_WHITE_W, SEQ_KEY_Y + white_h + 4, SEQ_WHITE_W - 4, 32),
               SEQ_NAMES[n], col["soft"], 22.0, centred)
    t1, t2 = SEQ_ROW1_Y - 30, SEQ_ROW2_Y - 30
    d.text("octave title", (SEQ_ED_X, t1, 3 * SEQ_ED_DX, 28), "OCTAVE", col["soft"], 18.0)
    d.text("step flags title", (SEQ_ED_X, t2, 3 * SEQ_ED_DX, 28), "ACCENT / SLIDE / REST", col["soft"], 18.0)
    if "pad" in sq or "rec" in sq:
        d.text("pad title", (SEQ_PAD_X, t1, SEQ_PAD_W, 28), "PADS", col["soft"], 18.0)
    if "copy" in sq or "paste" in sq:
        d.text("tools title", (SEQ_TOOL_X, t1, 164, 28), "PATTERN", col["soft"], 18.0)
    if "up" in sq or "down" in sq:
        d.text("transpose title", (SEQ_TOOL_X, t2, 164, 28), "TRANSPOSE", col["soft"], 18.0)

    # ---- top layer: everything that takes a touch ----
    # Pattern length: the number itself. Drag it up or down to change it; a double tap opens the list (the MPC's
    # menu overlay). With "Length Down" / "Length Up" the - and + buttons sit either side of it.
    d.wrapped("pattern length", "Knob", obj(("version", 4), ("knobType", "ValueSlider"),
                                            ("textStyle", _get(label_data("Value", col["ink"], 40.0, centred), "textStyle")),
                                            ("dragOrientation", "Vertical"), ("handleName", "Data")),
              (408, 32, 72, 57), sq["length"],
              actions=[action("Mouse Down", "Q-Link", "Data"), action("Double Click", "Show Overlay", "Data", "menu overlay"),
                       action("Enter Pressed", "Show Overlay", "Data", "menu overlay")])
    for i in range(steps):
        d.button("cell %d" % (i + 1), seq_cell(i), sq["edit"], d.png("cell_on.png"), d.png("cell_off.png"), i, steps, within(i))
    for wi, n in enumerate(SEQ_WHITE):
        d.button("key %s" % SEQ_NAMES[n], (SEQ_KEY_X + wi * SEQ_WHITE_W, SEQ_KEY_Y, SEQ_WHITE_W - 4, white_h), sq["note"],
                 d.png("white_on.png"), d.png("white_off.png"), n, 12)
    for n, after in SEQ_BLACK:
        x = SEQ_KEY_X + (after + 1) * SEQ_WHITE_W - 2 - SEQ_BLACK_W // 2
        d.button("key %s" % SEQ_NAMES[n], (x, SEQ_KEY_Y, SEQ_BLACK_W, black_h), sq["note"], d.png("black_on.png"), d.png("black_off.png"), n, 12)
    d.touch_buttons()
    return d.done()


def drum_sequencer(d):
    """"sequencer": "drums": pattern A-D and its tools on top, then one row of 16 switches per drum."""
    sq, col = d.sq, d.col
    d.text("pattern title", (16, 2, 320, 26), "DRUM PATTERN", col["soft"], 18.0)
    d.captions()
    for r, (_pname, caption) in enumerate(SEQ_DRUM_ROWS):
        d.text("row %d name" % r, (8, SEQ_DCELL_Y + r * SEQ_DCELL_DY, SEQ_DCELL_X - 14, SEQ_DCELL_H), caption, col["soft"], 22.0)
    for i in range(16):
        x = SEQ_DCELL_X + i * SEQ_DCELL_DX
        d.image("playing %d" % (i + 1), d.png("play.png"), (x + SEQ_DCELL_W // 2 - 6, SEQ_DCELL_Y - 16, 12, 12), d.on_when(sq["play"], i + 1, 17))
    vel = "dstepvel" in sq and "dedit" in sq and all("v%d_%d" % (r, i) in sq for r in range(5) for i in range(1, 17))
    ch, t = (SEQ_DCELL_VH, "v") if vel else (SEQ_DCELL_H, "")
    if vel:
        # Under the switches: the selected step's outline (Drum Edit Step, 80 choices, read at twice the resolution as
        # the bass page's length is: cell c reads 2c-1 or 2c), and under each step that is on a bar as long as its
        # velocity (8 levels; velocity 1..127 read at twice the resolution, 253 values).
        d.text("velocity title", (352, 2, 200, 26), "VELOCITY", col["soft"], 18.0)
        d.image("velocity box", d.png("vfield.png"), SEQ_DVEL_FIELD)
        dh = sq["dedit"].handle
        hi = [int(round(127.0 * k / SEQ_DVEL_LEVELS)) for k in range(SEQ_DVEL_LEVELS + 1)]
        for r in range(len(SEQ_DRUM_ROWS)):
            for i in range(16):
                x, y = SEQ_DCELL_X + i * SEQ_DCELL_DX, SEQ_DCELL_Y + r * SEQ_DCELL_DY
                c = r * 16 + i
                # The first cell uses IndexedEnabling/0/80: on the MPC its RangedEnabling/0/0/159 never showed (1.9.39).
                cond = ("IndexedEnabling/0/80/%s" % dh) if c == 0 else ("RangedEnabling/%d/%d/159/%s" % (2 * c - 1, 2 * c, dh))
                d.image("selected %d" % (c + 1), d.png("dsel.png"), (x - 3, y - 3, SEQ_DCELL_W + 6, ch + 6), [cond])
                on = d.on_when(sq["d%d_%d" % (r, i + 1)], 1, 2)
                vh = sq["v%d_%d" % (r, i + 1)].handle
                for k in range(1, SEQ_DVEL_LEVELS + 1):
                    lo_v, hi_v = hi[k - 1] + 1, hi[k]
                    d.image("vel %d %d" % (c + 1, k), d.png("dvel_%d.png" % k),
                            (x, y + ch + 3, int(round(SEQ_DCELL_W * k / SEQ_DVEL_LEVELS)), 6),
                            on + ["RangedEnabling/%d/%d/253/%s" % (max(0, 2 * (lo_v - 1) - 1), 2 * (hi_v - 1), vh)])
    # top layer: the switches (solid pictures, nothing drawn over them) and the caption buttons
    for r in range(len(SEQ_DRUM_ROWS)):
        for i in range(16):
            rect = (SEQ_DCELL_X + i * SEQ_DCELL_DX, SEQ_DCELL_Y + r * SEQ_DCELL_DY, SEQ_DCELL_W, ch)
            d.button("%s %d" % (SEQ_DRUM_ROWS[r][0], i + 1), rect, sq["d%d_%d" % (r, i + 1)],
                     d.png("dcell%s_on.png" % t), d.png(("dbeat%s_off.png" if i % 4 == 0 else "dcell%s_off.png") % t), 1, 1)
    if all("hear%d" % r in sq for r in range(len(SEQ_DRUM_ROWS))):
        # a tap on a drum's name plays it: a clear button over the name, lit while held
        for r in range(len(SEQ_DRUM_ROWS)):
            d.button("hear %d" % r, (4, SEQ_DCELL_Y + r * SEQ_DCELL_DY, SEQ_DCELL_X - 10, ch), sq["hear%d" % r],
                     d.png("hear%s_on.png" % t), d.png("hear%s_off.png" % t), 1, 1)
    if vel:
        # The selected step's velocity: a touch gives it the data wheel (its Q-Link), a double tap the value editor.
        d.wrapped("step velocity", "Knob", obj(("version", 4), ("knobType", "ValueSlider"),
                                               ("textStyle", _get(label_data("Value", col["ink"], 40.0, d.centred), "textStyle")),
                                               ("dragOrientation", "Vertical"), ("handleName", "Data")),
                  SEQ_DVEL_FIELD, sq["dstepvel"],
                  actions=[action("Mouse Down", "Q-Link", "Data"), action("Double Click", "Show Overlay", "Data", "knob overlay"),
                           action("Enter Pressed", "Show Overlay", "Data", "knob overlay")])
    d.touch_buttons()
    return d.done()


def song_sequencer(d):
    """"sequencer": "song": Song on/off and the chain's length on top, then 16 bars, each with a bass pattern and a
    drum pattern (tap a letter for the list A-D). A light marks the bar that is playing."""
    sq, col, centred = d.sq, d.col, d.centred
    d.text("song title", (16, 2, 140, 26), "SONG MODE", col["soft"], 18.0)
    d.text("length title", (170, 2, 200, 26), "SONG LENGTH", col["soft"], 18.0)
    d.text("bars word", (296, 32, 80, 57), "bars", col["soft"], 26.0)
    d.text("hint", (400, 32, 860, 57), "Tap a letter to pick that bar's pattern.", col["soft"], 22.0)
    d.captions()
    d.text("bass title", (8, 150, 500, 26), "BASS PATTERN", col["soft"], 18.0)
    d.text("drum title", (8, 316, 500, 26), "DRUM PATTERN", col["soft"], 18.0)
    for i in range(16):
        x = 8 + i * (SEQ_SCELL_W + 7)
        bg = d.png("sbeat_bg.png" if i % 4 == 0 else "scell_bg.png")
        d.text("bar %d" % (i + 1), (x, 112, SEQ_SCELL_W, 30), str(i + 1), col["soft"], 22.0, centred)
        d.image("playing %d" % (i + 1), d.png("play.png"), (x + SEQ_SCELL_W // 2 - 6, 98, 12, 12), d.on_when(sq["pos"], i + 1, 17))
        d.image("bass %d back" % (i + 1), bg, (x, 180, SEQ_SCELL_W, SEQ_SCELL_H))
        d.image("drum %d back" % (i + 1), bg, (x, 346, SEQ_SCELL_W, SEQ_SCELL_H))
    # top layer
    d.menu("song length", (170, 32, 120, 57), sq["length"], col["ink"], 40.0)
    for i in range(16):
        x = 8 + i * (SEQ_SCELL_W + 7)
        d.menu("bass %d" % (i + 1), (x, 180, SEQ_SCELL_W, SEQ_SCELL_H), sq["bass%d" % (i + 1)], col["ink"], 44.0)
        d.menu("drum %d" % (i + 1), (x, 346, SEQ_SCELL_W, SEQ_SCELL_H), sq["drum%d" % (i + 1)], col["ink"], 44.0)
    d.touch_buttons()
    return d.done()


# --------------------------------------------------------------------------------------------
# The BANKS page ({"name": "BANKS", "banks": true}), for plugins that use framework/mpc_banks.h: a list of banks and a
# list of programs (tap to load), PREV / NEXT / RANDOM, SAVE / SAVE NEW / NEW BANK / DELETE, and a naming keyboard that
# covers the page while the plugin's "Bank Overlay" is Keyboard, and a confirm screen while it is Confirm (before a delete). Every touch goes to a plugin parameter; the plugin writes the
# text of the readouts (its value is a counter, bumped when the text changes). Names here must match mpc_banks.h.
# --------------------------------------------------------------------------------------------
BANK_KEYS = "1234567890QWERTYUIOPASDFGHJKL-ZXCVBNM._"   # mpc::Banks::keyChars(); then SPACE, DELETE, SHIFT, CANCEL, OK
BANK_KEY_ROWS = ("1234567890", "QWERTYUIOP", "ASDFGHJKL-", "ZXCVBNM._")
BANK_SPECIALS = (("SHIFT", 2, (14, 494, 236, 88)), ("SPACE", 0, (258, 494, 370, 88)), ("DELETE", 1, (636, 494, 180, 88)),
                 ("CANCEL", 3, (824, 494, 214, 88)), ("OK", 4, (1046, 494, 220, 88)))
BANK_ROWS, BANK_PROG_ROWS = 8, 16
BANK_ROLES = {"kbopen": "Bank Overlay", "key": "Bank Key", "bankrow": "Bank Row", "progrow": "Bank Prog Row",
              "bankup": "Bank List Up", "bankdown": "Bank List Down", "progup": "Bank Progs Up", "progdown": "Bank Progs Down",
              "prev": "Bank Prev", "next": "Bank Next", "random": "Bank Random", "save": "Bank Save", "savenew": "Bank Save New",
              "newbank": "Bank New", "delete": "Bank Delete",
              "tbank": "Bank Name", "tprog": "Bank Program", "tstatus": "Bank Status", "tbankpage": "Bank Page",
              "tprogpage": "Bank Prog Page", "ttyped": "Bank Typed", "tshift": "Bank Shift", "tmode": "Bank Mode",
              "deletebank": "Bank Delete Bank", "yes": "Bank Confirm Yes", "no": "Bank Confirm No",
              "tconfirm": "Bank Confirm", "tconfirmname": "Bank Confirm Name",
              "bankscroll": "Bank Scroll", "progscroll": "Bank Prog Scroll"}
for _i in range(1, BANK_ROWS + 1):
    BANK_ROLES["tb%d" % _i] = "Bank Tile %d" % _i
for _i in range(1, BANK_PROG_ROWS + 1):
    BANK_ROLES["tp%d" % _i] = "Bank Prog %d" % _i
SEQ_KINDS["banks"] = (BANK_ROLES, {}, {13: "bankscroll", 14: "progscroll"})   # the first two knobs of Q-Link bank 1
BANK_LIST_Y, BANK_LIST_DY, BANK_TILE_H = 100, 56, 50


def bank_tile(kind, r):
    """Tab rectangle of bank tile r (0-7) or program tile r (0-15: two columns of 8)."""
    if kind == "bank":
        return (16, BANK_LIST_Y + r * BANK_LIST_DY, 416, BANK_TILE_H)
    return (448 + (r // 8) * 312, BANK_LIST_Y + (r % 8) * BANK_LIST_DY, 304, BANK_TILE_H)


def bank_key_rect(row, col):
    x0 = 14 + (63 if row == 3 else 0)
    return (x0 + col * 126, 110 + row * 96, 118, 88)


def bank_layout():
    """(buttons [(role, rect, caption)], readout boxes [(role, rect)]): the browser's and the keyboard's."""
    buttons = [("prev", (1020, 30, 118, 56), "PREV"), ("next", (1146, 30, 118, 56), "NEXT"),
               ("random", (1080, 100, 184, 60), "RANDOM"), ("save", (1080, 172, 184, 60), "SAVE"),
               ("savenew", (1080, 244, 184, 60), "SAVE NEW"), ("newbank", (1080, 316, 184, 60), "NEW BANK"),
               ("delete", (1080, 388, 184, 60), "DELETE"), ("deletebank", (1080, 460, 184, 60), "DELETE BANK"),
               ("bankup", (16, 556, 96, 56), "<"), ("bankdown", (328, 556, 104, 56), ">"),
               ("progup", (448, 556, 96, 56), "<"), ("progdown", (760, 556, 96, 56), ">")]
    for r in range(BANK_ROWS):
        buttons.append(("bankrow", bank_tile("bank", r), ""))
    for r in range(BANK_PROG_ROWS):
        buttons.append(("progrow", bank_tile("prog", r), ""))
    for row, keys in enumerate(BANK_KEY_ROWS):
        for col, ch in enumerate(keys):
            buttons.append(("key", bank_key_rect(row, col), ch))
    for caption, _s, rect in BANK_SPECIALS:
        buttons.append(("key", rect, caption))
    buttons += [("no", (330, 430, 290, 96), "CANCEL"), ("yes", (660, 430, 290, 96), "DELETE")]
    boxes = [("tbank", (16, 30, 416, 56)), ("tprog", (448, 30, 560, 56)), ("tbankpage", (120, 556, 200, 56)),
             ("tprogpage", (552, 556, 200, 56)), ("tstatus", (872, 556, 392, 56)),
             ("ttyped", (16, 30, 1100, 64)), ("tshift", (1130, 30, 134, 64)), ("confirm", (100, 110, 1080, 300))]
    return buttons, boxes


def bank_page(d):
    sq, col, style = d.sq, d.col, d.style
    ink_text = d.opts.get("text") or style["text"]     # captions and status (bankOptions "text")
    warn_col = d.opts.get("warn") or style["accent"]   # the delete warning (bankOptions "warning")
    kb = sq["kbopen"]
    browse = ["IndexedEnabling/0/4/%s" % kb.handle]   # Bank Overlay: None
    upper = ["IndexedEnabling/1/4/%s" % kb.handle]    # Keyboard (SHIFT on: capitals)
    lower = ["IndexedEnabling/2/4/%s" % kb.handle]    # Keyboard, lower case (SHIFT off)
    ask = ["IndexedEnabling/3/4/%s" % kb.handle]      # Confirm
    centred, left = d.centred, "left verticallyCentred"
    buttons, boxes = bank_layout()
    box = dict(boxes)
    nkeys = len(BANK_KEYS) + 5
    ts, sz, lit = d.opts.get("ts") or {}, d.opts.get("sizes") or BANK_TEXT_SIZES, d.opts.get("lit")

    def styled(data, case=True):
        """bankOptions "textStyle" on a label's text style (font, style, and case unless case is False)."""
        t = _get(data, "textStyle")
        if "font" in ts:
            _set(_get(t, "font"), "name", ts["font"])
        if "style" in ts:
            _set(_get(t, "font"), "style", ts["style"])
        if "case" in ts and case:
            _set(t, "case", ts["case"])
        return data

    def image(name, file, rect, vis):
        d.kids.append(entry(name, "Image", obj(("version", 2), ("imageType", "Regular"), ("colour", "0"), ("image", file)),
                            "%d %d %d %d" % rect, "No", "Hide", "Always", invalidating=vis))

    def text(name, rect, words, colour, size, just, vis, case=True):
        d.kids.append(entry(name, "Label", styled(label_data("Text", colour, size, just, words), case), "%d %d %d %d" % rect, "No", "Hide", "Always",
                            remap=[("Data", d.anchor.handle)], invalidating=vis))

    def value(name, rect, prm, colour, size, just, vis, case=True):
        d.kids.append(entry(name, "Label", styled(label_data("Value", colour, size, just), case), "%d %d %d %d" % rect, "No", "Hide", "Always",
                            remap=[("Data", prm.handle)], invalidating=vis))

    def back(name, rect, vis):
        image(name + " back", d.png("btn_%dx%d_bg.png" % rect[2:]), rect, vis)

    def press(name, rect, prm, bid, n, vis, on_png="on"):
        w, h = rect[2:]
        d.wrapped(name, "Button", obj(("version", 2), ("onImage", d.png("btn_%dx%d_%s.png" % (w, h, on_png))),
                                      ("offImage", d.png("btn_%dx%d_off.png" % (w, h))), ("buttonId", bid),
                                      ("numButtonsInGroup", n), ("handleName", "Data"), ("gestureBehaviour", "Instant")),
                  rect, prm, invalidating=vis)

    def inset(rect, dx):
        x, y, w, h = rect
        return (x + dx, y, w - 2 * dx, h)

    # ---- the browser: bottom layers ----
    text("bank title", (16, 0, 400, 30), "BANK", col["soft"], sz["title"], "left", browse)
    text("program title", (448, 0, 400, 30), "PROGRAM", col["soft"], sz["title"], "left", browse)
    for role in ("tbank", "tprog", "tbankpage", "tprogpage", "tstatus"):
        back(role, box[role], browse)
    value("bank name", inset(box["tbank"], 14), sq["tbank"], col["ink"], sz["name"], left, browse)
    value("program name", inset(box["tprog"], 14), sq["tprog"], col["ink"], sz["name"], left, browse)
    value("bank page", box["tbankpage"], sq["tbankpage"], col["soft"], sz["page"], centred, browse)
    value("program page", box["tprogpage"], sq["tprogpage"], col["soft"], sz["page"], centred, browse)
    value("status", inset(box["tstatus"], 12), sq["tstatus"], ink_text, sz["status"], left, browse)
    for role, rect, caption in buttons:
        if role in ("key", "yes", "no"):
            continue
        back("%s %s" % (role, caption), rect, browse)
        if caption:
            text("%s caption" % role, rect, caption, ink_text, sz["caption"], centred, browse)
    # The rows' names; with "litRows", the selected row also gets a solid face over its name and the name again on
    # it in the lit text colour (Bank Row / Bank Prog Row = the lit row, 0..rows, rows = none).
    for kind, nrows, role, tile, size, pad in (("bank", BANK_ROWS, "bankrow", "tb", sz["bankTile"], 18),
                                               ("prog", BANK_PROG_ROWS, "progrow", "tp", sz["progTile"], 16)):
        label = "bank tile" if kind == "bank" else "program tile"
        for r in range(nrows):
            rect = bank_tile(kind, r)
            value("%s %d" % (label, r + 1), inset(rect, pad), sq["%s%d" % (tile, r + 1)], col["ink"], size, left, browse)
            if lit:
                on = browse + ["IndexedEnabling/%d/%d/%s" % (r, nrows + 1, sq[role].handle)]
                image("%s %d lit" % (label, r + 1), d.png("btn_%dx%d_lit.png" % rect[2:]), rect, on)
                value("%s %d lit name" % (label, r + 1), inset(rect, pad), sq["%s%d" % (tile, r + 1)], lit["text"], size, left, on)
    # ---- the browser: top layer (the touches) ----
    rows = {"bankrow": 0, "progrow": 0}
    for role, rect, caption in buttons:
        if role in ("key", "yes", "no"):
            continue
        if role in rows:
            n = BANK_ROWS + 1 if role == "bankrow" else BANK_PROG_ROWS + 1
            press("%s %d" % (role, rows[role] + 1), rect, sq[role], rows[role], n, browse, "off" if lit else "on")
            rows[role] += 1
        else:
            press(role, rect, sq[role], 1, 1, browse)
    # ---- the keyboard (on top of the browser): drawn twice, with capitals while SHIFT is on (SHIFT lit) and in lower
    # case while it is off; Bank Overlay says which one shows. Both send the same keys. ----
    key_buttons = []
    for row, chars in enumerate(BANK_KEY_ROWS):
        for c, ch in enumerate(chars):
            key_buttons.append((ch, bank_key_rect(row, c), BANK_KEYS.index(ch) + 1))
    for caption, special, rect in BANK_SPECIALS:
        key_buttons.append((caption, rect, len(BANK_KEYS) + special + 1))
    for case, keys in (("upper", upper), ("lower", lower)):
        value("keyboard mode " + case, (16, 2, 1248, 26), sq["tmode"], col["soft"], 18.0, "left", keys)
        back("typed " + case, box["ttyped"], keys)
        back("shift state " + case, box["tshift"], keys)
        value("typed name " + case, inset(box["ttyped"], 16), sq["ttyped"], col["ink"], sz["typed"], left, keys, False)
        value("shift " + case, box["tshift"], sq["tshift"], col["soft"], 26.0, centred, keys)
        for caption, rect, _v in key_buttons:
            shown = caption.lower() if case == "lower" and len(caption) == 1 else caption
            if caption == "SHIFT" and case == "upper":   # lit while it is on
                image("key SHIFT on", d.png("btn_%dx%d_on.png" % rect[2:]), rect, keys)
            else:
                back("key %s %s" % (caption, case), rect, keys)
            text("key %s caption %s" % (caption, case), rect, shown, ink_text, sz["key"] if len(caption) == 1 else sz["keySpecial"], centred, keys, False)
        for caption, rect, v in key_buttons:
            press("key %s %s" % (caption, case), rect, sq["key"], v, nkeys + 1, keys)
    # ---- the confirm screen (shown while Bank Overlay is Confirm): what will go, the warning, CANCEL / DELETE ----
    back("confirm", box["confirm"], ask)
    value("confirm what", (220, 130, 840, 56), sq["tconfirm"], ink_text, 30.0, centred, ask)
    value("confirm name", (220, 196, 840, 70), sq["tconfirmname"], col["ink"], 44.0, centred, ask)
    warn = label_data("Text", warn_col, 44.0, centred, "Are you sure? This can't be undone.")   # as large as the name, bold
    _set(warn, "textStyle", obj(*[(k, (obj(("version", 1), ("name", ts.get("font", FONT_NAME)), ("style", "Bold"), ("height", 44.0))) if k == "font" else v)
                                 for k, v in _get(warn, "textStyle")]))
    d.kids.append(entry("confirm warning", "Label", warn, "%d %d %d %d" % (110, 280, 1060, 70), "No", "Hide", "Always",
                        remap=[("Data", d.anchor.handle)], invalidating=ask))
    for role, rect, caption in buttons:
        if role in ("yes", "no"):
            back("confirm %s" % caption, rect, ask)
            text("confirm %s caption" % caption, rect, caption, ink_text, 30.0, centred, ask)
    for role, rect, caption in buttons:
        if role in ("yes", "no"):
            press("confirm %s" % caption, rect, sq[role], 1, 1, ask)
    return d.done()


# A fixed-text label placed straight on a tab still needs its "Data" handle bound to something real: on the MPC
# One, Text labels left unbound were not drawn at all (labels reading a parameter were). The label shows its own
# text either way; parameter 0 always exists.
TEXT_HANDLE = "Parameter 0"


def tab_component(page, style):
    if page.sequencer:
        return sequencer_component(page, style)
    children = []
    skin = drawn_conditions(False)   # [] without "drawnBy"; else the condition "the skin draws this page"

    def picture(name, image, x, y, w, h):
        if not skin:
            return image_entry(name, image, x, y, w, h)
        return entry(name, "Image", obj(("version", 2), ("imageType", "Regular"), ("colour", "0"), ("image", image)),
                     "%d %d %d %d" % (x, y, w, h), "No", "Hide", "Always", invalidating=skin)
    # Paint order is first = bottom: background, then art, then the controls on top.
    if page.background:
        for ci, (x, y, w, h) in enumerate(page.background_cells):
            name = "background" if len(page.background_cells) == 1 else "background tile %d" % ci
            children.append(picture(name, page.background, x, y, w, h))
    for ai, pic in enumerate(page.art):
        for ci, (x, y, w, h) in enumerate(pic["cells"]):
            name = "art %d" % ai if len(pic["cells"]) == 1 else "art %d tile %d" % (ai, ci)
            if pic.get("visible"):   # the same IndexedEnabling the sequencer page's playing-step light uses
                vp, idx = pic["visible"]
                children.append(entry(name, "Image", obj(("version", 2), ("imageType", "Regular"), ("colour", "0"), ("image", pic["image"])),
                                      "%d %d %d %d" % (x, y, w, h), "No", "Show", "Always",
                                      invalidating=["IndexedEnabling/%d/%d/%s" % (idx, len(vp.choices), vp.handle)]))
            else:
                children.append(picture(name, pic["image"], x, y, w, h))
    # Groups: an outline picture with its label in the band above the outline's top edge.
    for gi, g in enumerate(page.groups):
        children.append(picture("group %d" % gi, g["image"], g["x"], g["y"], g["w"], g["h"]))
        if g["label"]:
            children.append(entry("group %d label" % gi, "Label", group_label_data(g, style["accent"]),
                                  "%d %d %d %d" % group_label_box(g), "No", "Hide" if skin else "Show", "Always",
                                  remap=[("Data", TEXT_HANDLE)], invalidating=skin or None))
    children.extend(page_display_entries(page))   # scopes and graphs drawn by the plugin, under the controls
    # Ticks sit under their control: a ring centred on the knob, or a row of marks along a fader's track.
    # (A slider element's ticks are part of its bar picture.)
    for i, ctl in enumerate(page.controls):
        if not ctl.ticks_asset:
            continue
        sx, sy = page.slot_pos(i)
        fname, w, h = ctl.ticks_asset
        if ctl.widget == "knob":
            cx = sx + ctl.size[0] / 2.0
            cy = sy + ctl.size[1] - ctl.knob_size / 2.0   # the knob sits at the slot's bottom, centred
            tk = (ctl.element_def or {}).get("ticks") or {}   # the ring may be moved off the knob's centre
            x, y = max(0, int(round(cx - w / 2.0)) + tk.get("dx", 0)), max(0, int(round(cy - h / 2.0)) + tk.get("dy", 0))
        else:   # along the fader strip (its bounds are 15, 54 in the slot): below, on or above the track
            tx, ty = ctl.ticks_pos
            x, y = max(0, sx + 15 + tx), max(0, sy + 54 + ty)
        children.append(picture("ticks %d" % i, fname, x, y, w, h))
    for i, ctl in enumerate(page.controls):
        sx, sy = page.slot_pos(i)
        cw, ch = COMPACT_GRIDS[ctl.compact]["slot"] if ctl.compact else (SLOT_W, SLOT_H)
        bounds = "%d %d %d %d" % (sx, sy, cw, ch)
        invalidating = None
        if ctl.visible:
            vp, idx = ctl.visible
            invalidating = ["IndexedEnabling/%d/%d/%s" % (idx, len(vp.choices), vp.handle)]
        if skin and not drawn_param(ctl):
            invalidating = list(invalidating or []) + skin
        if ctl.widget == "empty":
            continue
        if ctl.widget == "text":
            ts = ctl.element_def["text"] if ctl.element_def else None   # a label element sets the text style
            colour = ts["colour"] if ts else style["text"]
            height = float(ts["height"]) if ts else 30.0
            just = LABEL_JUSTIFY[ts["justification"]] if ts else "left"
            lines = two_lines(ctl.text)[:2]
            if len(lines) == 2:   # one label per line, the pair centred in the slot
                for n, (words, box) in enumerate(zip(lines, stack_lines(sx, 0, cw, ch, height, slot_h=ch))):
                    children.append(entry("text %d line %d" % (i, n + 1), "Label", label_data("Text", colour, height, just, words),
                                          "%d %d %d %d" % (box[0], sy + box[1], box[2], box[3]),
                                          "No", "Hide" if invalidating else "Show", "Always", remap=[("Data", TEXT_HANDLE)], invalidating=invalidating))
                continue
            children.append(entry("text %d" % i, "Label", label_data("Text", colour, height, just, lines[0] if lines else ctl.text),
                                  bounds, "No", "Hide" if invalidating else "Show", "Always", remap=[("Data", TEXT_HANDLE)], invalidating=invalidating))
            continue
        if ctl.is_display:
            children.extend(display_entries(ctl, i, sx, sy, style, invalidating))
            continue
        children.append(entry(ctl.param.name, ctl.tui_key, obj(("version", 1), ("handleName", "Data")), bounds,
                              "Yes", "Hide", "Always", remap=[("Data", ctl.param.handle)], invalidating=invalidating))
        if ctl.definition_key in DETACHED_NAMES:   # its name was moved past the slot's edge: drawn here, over the control
            children.extend(detached_name_entries(ctl, i, sx, sy, DETACHED_NAMES[ctl.definition_key], invalidating))
        if ctl.dim:   # "dimWhen": a half-transparent panel over the slot, shown only while the condition holds
            for k, cond in enumerate(dim_conditions(ctl.dim, True)):
                children.append(entry(ctl.param.name + " dim" + (" %d" % (k + 1) if k else ""), "Image",
                                      obj(("version", 2), ("imageType", "Regular"), ("colour", "0"), ("image", "dim-%dx%d.png" % (cw, ch))),
                                      bounds, "No", "Hide", "Always", invalidating=[cond]))
        if ctl.definition.startswith("radio"):
            # Segment captions live in the tab (the definition is shared by every n-way switch).
            width, xs = SEGMENTS[len(ctl.param.choices)]
            off_text = style.get("switchOffText")
            for ci, (choice, x) in enumerate(zip(ctl.param.choices, xs)):
                tag = "%s seg %d" % (ctl.param.name, ci)
                if off_text is None:
                    looks = [(tag, style["text"], [])]
                else:   # "switchOffText": the caption of an unlit segment in its own colour, the lit one in "text"
                    sel = (ctl.param, ci, False)
                    looks = [(tag, style["text"], dim_conditions(sel, True))]
                    looks += [("%s off%s" % (tag, " %d" % (k + 1) if k else ""), off_text, [cond])
                              for k, cond in enumerate(dim_conditions(sel, False))]
                for name, colour, conds in looks:
                    children.append(entry(name, "Label",
                                          label_data("Text", colour, 22.0, "horizontallyCentred verticallyCentred", choice),
                                          "%d %d %d 40" % (sx + x, sy + 54, width),
                                          "No", "Hide", "Always", remap=[("Data", ctl.param.handle)],
                                          invalidating=list(invalidating or []) + conds))
    # Tick labels: text along an element's ticks, drawn last so that a slider's show on its bar.
    for i, ctl in enumerate(page.controls):
        el = ctl.element_def
        if not el or not (el.get("ticks") or {}).get("labels") or ctl.widget != el["type"]:
            continue
        sx, sy = page.slot_pos(i)
        if ctl.widget == "knob":   # from the knob's centre: it sits at the slot's bottom, centred
            ax, ay = sx + ctl.size[0] / 2.0, sy + ctl.size[1] - ctl.knob_size / 2.0
        import ui_library   # loaded already: resolve_elements() gave this control its element
        if ctl.widget != "knob":   # from the strip's or the bar's corner in the slot
            bx, by = ui_library.control_box(el)[:2]
            ax, ay = sx + bx, sy + by
        lb = el["ticks"]["labels"]
        glyphs = ctl.element_assets.get("tick_glyphs")   # wave glyphs: one picture for the element
        if glyphs:
            gx, gy, gw, gh, _ = ui_library.tick_glyph_box(el)
            children.append(image_entry("tick glyphs %d" % i, glyphs[0], max(0, int(round(ax + gx))),
                                        max(0, int(round(ay + gy))), gw, gh))
        for n, (text, x, y) in enumerate(ui_library.tick_labels(el)):
            if ui_library.wave_glyph(text):
                continue
            w, h = ui_library.tick_label_box(text, lb["size"])
            bx, by = max(0, int(round(ax + x - w / 2.0))), max(0, int(round(ay + y - h / 2.0)))
            children.append(entry("tick label %d %d" % (i, n), "Label",
                                  label_data("Text", lb["colour"], float(lb["size"]), LABEL_JUSTIFY["centre"], text),
                                  "%d %d %d %d" % (bx, by, w, h), "No", "Hide" if skin else "Show", "Always",
                                  remap=[("Data", TEXT_HANDLE)], invalidating=skin or None))
    if skin:   # the plugin draws the page: a clear twin of each control takes its touches, on top of everything
        for i, ctl in enumerate(page.controls):
            children.extend(twin_entries(ctl, page.slot_pos(i)))
        for prm, r in getattr(page, "drawn_buttons", []):   # "drawnButtons": the plugin's own buttons, on top
            TOUCH_BUTTONS.add(r[2:])
            png = "touch_btn_%dx%d.png" % r[2:]
            children.append(entry(prm.name + " drawn button", "Button", button_data(png, png, 1, 2), "%d %d %d %d" % r,
                                  "No", "Hide", "Always", remap=[("Data", prm.handle)], invalidating=drawn_conditions(True)))
    return component_definition([], children, style["background"])


def drawn_param(ctl):
    """True for a control of the "drawnBy" parameter itself: it stays a real control in both modes, so the way back
    to the skin is on screen even when the plugin cannot draw."""
    return bool(DRAWN_BY[0]) and ctl.param is not None and ctl.param is DRAWN_BY[0][0]


def drawn_conditions(plugin_draws):
    """The IndexedEnabling under which the plugin draws its pages (plugin_draws) or the skin does, or [] without
    "drawnBy"."""
    if not DRAWN_BY[0]:
        return []
    p, idx = DRAWN_BY[0]
    return ["IndexedEnabling/%d/2/%s" % (idx if plugin_draws else 1 - idx, p.handle)]


TOUCH_BUTTONS = set()   # (w, h) of the clear pictures of twin buttons


def twin_entries(ctl, pos):
    """A control's clear twin, shown while the plugin draws its pages ("drawnBy"): it takes the touches and does
    what the control does, but draws (almost) nothing, so the plugin's own picture above shows. Its pictures are
    alpha 2, like touch_layer's: never fully clear, so the whole area counts as a touch."""
    if ctl.param is None or ctl.widget in ("empty", "text") or (ctl.is_display and not getattr(ctl, "field", False)) \
            or drawn_param(ctl):
        return []
    (tx, ty, tw, th), cols = getattr(ctl, "touch", None) or ((0, 0, ctl.size[0], ctl.size[1]), None)
    x, y = pos[0] + tx, pos[1] + ty
    conds = drawn_conditions(True)
    if ctl.visible:
        vp, idx = ctl.visible
        conds = ["IndexedEnabling/%d/%d/%s" % (idx, len(vp.choices), vp.handle)] + conds
    tag = ctl.param.name + " twin"
    if ctl.widget == "switch":   # one clear button per value (a bool: Off, On)
        n = 2 if ctl.param.kind == "bool" else len(ctl.param.choices)
        out = []
        nc = min(n, cols or n)
        nr = (n + nc - 1) // nc
        for k in range(n):
            row, col = divmod(k, nc)
            x0, x1 = tw * col // nc, tw * (col + 1) // nc
            y0, y1 = th * row // nr, th * (row + 1) // nr
            r = (x + x0, y + y0, x1 - x0, y1 - y0)
            TOUCH_BUTTONS.add(r[2:])
            png = "touch_btn_%dx%d.png" % r[2:]
            out.append(entry("%s %d" % (tag, k), "Button", button_data(png, png, k, n), "%d %d %d %d" % r,
                             "No", "Hide", "Always", remap=[("Data", ctl.param.handle)], invalidating=conds))
        return out
    if ctl.widget == "readout":   # a list field: a touch opens the list, like a menu
        ov = "menu overlay" if ctl.overlay == "menu" else ("knob overlay bipolar" if ctl.bipolar else "knob overlay")
        acts = [action("Mouse Down", "Show Overlay", "Data", ov), action("Enter Pressed", "Show Overlay", "Data", ov)]
        TOUCH_BUTTONS.add((tw, th))
        kid = entry("touch", "Image", obj(("version", 2), ("imageType", "Regular"), ("colour", "0"),
                                          ("image", "touch_btn_%dx%d.png" % (tw, th))), "0 0 %d %d" % (tw, th), "No", "Show", "Always")
    else:   # knob, fader, slider, button: a clear knob that a drag turns
        ov = "menu overlay" if ctl.overlay == "menu" else ("knob overlay bipolar" if ctl.bipolar else "knob overlay")
        acts = control_actions(ov)
        upright = ctl.widget == "knob" or bool((ctl.element_def or {}).get("vertical"))
        TOUCH_STRIPS.add((tw, th))
        kid = entry("touch", "Knob", knob_filmstrip_data(touch_png(tw, th), 2, "Vertical" if upright else "Horizontal"),
                    "0 0 %d %d" % (tw, th), "No", "Show", "Always")
    key = "twin" + hashlib.sha1((dump_json(kid) + dump_json(acts)).encode("utf-8")).hexdigest()[:10]
    SEQ_BUTTON_DEFS[key] = component_definition(acts, [kid], "00000000")
    return [entry(tag, key, obj(("version", 1), ("handleName", "Data")), "%d %d %d %d" % (x, y, tw, th), "No", "Hide",
                  "Always", remap=[("Data", ctl.param.handle)], invalidating=conds)]


def build_tui(pages, params, style, knob_image, frames, kit_assets):
    """kit_assets: dict asset name -> (file, frames, (w, h)) for the kit files available, or {} without a kit."""
    TOUCH_STRIPS.clear()
    TOUCH_BUTTONS.clear()
    used = []
    label_of = {}   # definition key -> the custom label it draws (only for keys with one)
    style_of = {}   # definition key -> the labelStyle its name label takes (only for keys with one)
    element_of = {}  # definition key -> the library element whose pictures it draws
    names_of = {}   # definition key -> the names its controls show (to judge whether a moved name fits its slot)
    DETACHED_NAMES.clear()
    for page in pages:
        for ctl in page.controls:
            if ctl.param is None or ctl.is_display:
                continue
            key = ctl.definition_key
            names_of.setdefault(key, set()).add(ctl.label if ctl.label is not None and ctl.widget != "slider" else ctl.param.name)
            if key not in used:
                used.append(key)
                if ctl.label is not None and ctl.widget != "slider":
                    label_of[key] = ctl.label
                if ctl.element:
                    element_of[key] = ctl
                if ctl.label_style:
                    style_of[key] = ctl.label_style
    if "sliderWithFocus" not in used:
        used.insert(0, "sliderWithFocus")  # always present, so hand edits have a template to copy

    def source(elem):
        """Picture lookup for a component: the library element's assets, or the kit's."""
        table = elem.element_assets if elem is not None else kit_assets
        where = ("library element %s" % elem.element) if elem is not None else "the UI kit"

        def get(name):
            if name not in table:
                fail(None, "%s has no picture %s%s" % (where, name,
                     "" if elem is not None else " (tools/make_ui_kit.py --list shows the kit's pictures)"))
            return table[name]
        return get

    defs = []
    for name in used:
        # "base#element@label~style": the base definition, the library element, the custom name and the name's
        # style (each optional).
        compact = next((g for g, spec in COMPACT_GRIDS.items() if name.endswith(spec["mark"])), None)   # a compact page's smaller slot
        head = (name[:-len(COMPACT_GRIDS[compact]["mark"])] if compact else name).split("@")[0].split("~")[0]
        full, _, _ = head.partition("#")
        elem = element_of.get(name)
        get = source(elem)
        disp = elem.display if elem is not None else None   # a value display in place of the value text
        vert = bool(elem is not None and elem.element_def and elem.element_def.get("vertical"))   # an upright element
        text = label_of.get(name)
        menu = full.endswith("Menu")
        overlay = "menu overlay" if menu else ("knob overlay bipolar" if "Bi" in full else "knob overlay")
        base = full[:-4] if menu else full
        if base == "sliderWithFocus":
            comp = slider_component(style, overlay)
        elif base in ("knobUni", "knobBi"):
            bi = base == "knobBi"
            if elem is not None:
                ed = elem.element_def or {}
                if elem.value_strip:   # its own strip: the 16-segment display with this parameter's values
                    f, n, size = elem.value_strip[0], elem.value_strip[1], (elem.value_strip[2],) * 2
                else:
                    f, n, size = get("knob_uni" if not bi else "knob_bi")
                # A display is the value. Without one (a "segments" element on a parameter with no list of
                # values, and no characters of its own) the MPC's text is shown as on any knob.
                display = bool(elem.value_strip) or (ed.get("valueStyle") == "segments" and bool(ed.get("glyphs")))
                comp = knob_component(style, overlay, (f, n, size[0]), n, bipolar=bi, name_text=text,
                                      show_value=ed.get("showValue", True) and not display,
                                      value_size=float(ed.get("valueSize", 22)),
                                      value_colour=ed.get("valueColour"), compact=compact)
            elif knob_image:
                comp = knob_component(style, overlay, (knob_image, frames, 77), frames, bipolar=bi, name_text=text, compact=compact, value_colour=style.get("knobValue"))
            elif kit_assets:
                f, n, size = get("knob_uni" if not bi else "knob_bi")
                comp = knob_component(style, overlay, (f, n, size[0]), n, bipolar=bi, name_text=text, compact=compact, value_colour=style.get("knobValue"))
            else:
                comp = knob_component(style, overlay, None, frames, bipolar=bi, name_text=text, compact=compact, value_colour=style.get("knobValue"))
        elif base in ("barUni", "barBi"):
            f, n, _ = get("slider_uni" if base == "barUni" else "slider_bi")
            comp = bar_component(style, overlay, f, n, display=disp, vertical=vert)
        elif base in ("faderUni", "faderBi"):
            f, n, _ = get("fader_h_uni" if base == "faderUni" else "fader_h_bi")
            import ui_library
            flen = ui_library.fader_len(elem.element_def) if elem is not None and elem.element_def else None
            comp = fader_component(style, overlay, f, n, name_text=text, display=disp, vertical=vert, length=flen,
                                   value_offset=ui_library.value_offset(elem.element_def if elem is not None else None))
        elif base == "toggle" and compact:
            on, off = get("toggle_on"), get("toggle_off")
            comp = compact_press_component(style, overlay, on[0], off[0], on[2][0], on[2][1], "switch", name_text=text, display=disp,
                                           el=elem.element_def if elem is not None else None, grid=compact)
        elif base == "button" and compact:
            on, off = get("button_on"), get("button_off")
            comp = compact_press_component(style, overlay, on[0], off[0], on[2][0], on[2][1], "button", name_text=text, display=disp,
                                           el=elem.element_def if elem is not None else None, grid=compact)
        elif base == "toggle":
            on, off = get("toggle_on"), get("toggle_off")
            comp = toggle_component(style, overlay, name_text=text, on_file=on[0], off_file=off[0], display=disp)
        elif base == "button":
            on, off = get("button_on"), get("button_off")
            comp = button_component(style, overlay, on[0], off[0], on[2][0], on[2][1], name_text=text, display=disp,
                                    el=elem.element_def if elem is not None else None)
        elif base.startswith("radio"):
            n = int(base[5:])
            on, off = get("seg%d_on" % n), get("seg%d_off" % n)
            comp = radio_component(style, overlay, n, name_text=text, files=(on[0], off[0]))
        else:
            fail(None, "internal error: no builder for component %s" % name)
        if style_of.get(name):
            done = restyle_name(comp, style_of[name], definition_slot(name), sorted(names_of.get(name, ())))
            if not done:
                fail(None, "internal error: component %s has no name label to style" % name)
            if isinstance(done, dict):
                DETACHED_NAMES[name] = done
        split_name_lines(comp)
        defs.append((tui_key(name), comp))
    if len({k for k, _ in defs}) != len(defs):
        fail(None, "internal error: two component definitions got the same TUI name")
    defs.append(("knob overlay", overlay_component("KnobOverlay", knob_overlay_data(False), style["background"])))
    defs.append(("knob overlay bipolar", overlay_component("KnobOverlay", knob_overlay_data(True), style["background"])))
    defs.append(("menu overlay", overlay_component("MenuOverlay", menu_overlay_data(), style["background"]) if MENU_OVERLAY_LIST
                 else overlay_component("KnobOverlay", knob_overlay_data(False), style["background"])))

    # replacementStrings: every discrete parameter referenced by a control or a visibleWhen.
    referenced = {}
    for page in pages:
        for ctl in page.controls:
            if ctl.param is not None:
                referenced[ctl.param.index] = ctl.param
            if ctl.visible:
                referenced[ctl.visible[0].index] = ctl.visible[0]
            if ctl.dim:
                referenced[ctl.dim[0].index] = ctl.dim[0]
        for prm in (page.sequencer or {}).values():
            referenced[prm.index] = prm
        for pic in page.art:   # a picture shown only while a choice is selected
            if pic.get("visible"):
                referenced[pic["visible"][0].index] = pic["visible"][0]
        for prm, _ in getattr(page, "drawn_buttons", []):   # "drawnButtons" select their parameter's second value
            referenced[prm.index] = prm
    if DRAWN_BY[0]:
        referenced[DRAWN_BY[0][0].index] = DRAWN_BY[0][0]
    # A knob or fader whose element snaps to its ticks: a parameter without a list of values gets one step per tick, named
    # by its own text at that value, so the data wheel and the Q-Link move from tick to tick too.
    snapped = {}
    for page in pages:
        for ctl in page.controls:
            el = ctl.element_def
            if not el or not el.get("snapToTicks") or ctl.widget not in ("knob", "fader") or ctl.param is None or ctl.param.is_discrete:
                continue
            p, n = ctl.param, el["ticks"]["count"]
            if not p.texts or len(p.texts) < 2:
                print('gen_ui: NOTE: %s "%s" (element %s) snaps to its ticks in the picture only: params.json has no '
                      'text for the parameter\'s values (build the plugin again).' % (ctl.widget, p.name, ctl.element))
            elif snapped.get(p.index, (n,))[0] != n:
                print('gen_ui: NOTE: "%s" is on controls with different tick counts; it keeps %d steps.' % (p.name, snapped[p.index][0]))
            else:
                last = len(p.texts) - 1
                snapped[p.index] = (n, [p.texts[int(math.floor(k * last / (n - 1.0) + 0.5))] for k in range(n)])
    # "steps": true: one step per text the parameter shows across its range (a whole-number parameter of up to
    # 127 values, such as a preset number), so the data wheel moves one value per click.
    for page in pages:
        for ctl in page.controls:
            if not ctl.steps or ctl.param is None or ctl.param.is_discrete:
                continue
            p = ctl.param
            texts = []
            for t in (p.texts or []):
                if not texts or texts[-1] != t:
                    texts.append(t)
            # A whole-number parameter with more values than the 127 readings in params.json (a tempo of 40 to 220,
            # say) reads with gaps (40, 41, 43, ...). Fill them in, so each click moves one value and none is skipped.
            ints = [int(t) for t in texts if re.fullmatch(r"-?\d+", t)] if texts else []
            if len(ints) == len(texts) >= 2 and ints == sorted(ints) and len(texts) < ints[-1] - ints[0] + 1 <= 1000:
                texts = [str(v) for v in range(ints[0], ints[-1] + 1)]
            if len(texts) < 2 or len(set(texts)) != len(texts):
                fail(None, '"%s" has "steps", but its value texts in params.json do not name each value once '
                     '(build the plugin again, and give each value its own text).' % p.name)
            snapped[p.index] = (len(texts), texts)
    replacements = [obj(("key", p.handle), ("value", list(p.choices) if p.is_discrete else snapped[i][1]))
                    for i, p in sorted(referenced.items()) if p.is_discrete or i in snapped]

    tabs = []
    SEQ_BUTTON_DEFS.clear()
    for pi, page in enumerate(pages):
        for tab in page.tab_pages():   # an "8x4" page is four sub-tabs of its function key
            tabs.append(obj(("version", 1), ("tabName", page.name), ("fnKeyIndex", pi), ("fnKeySubIndex", tab.sub),
                            ("componentDefinition", tab_component(tab, style)),
                            ("qlinkBoundsData", qlink_bounds_for(tab))))

    defs.extend(sorted(SEQ_BUTTON_DEFS.items()))
    picker_overlays(defs, tabs, replacements, style)
    page_data = obj(
        ("version", 1),
        ("componentDefinitions", obj(("version", 2), ("importFiles", []),
                                     ("localComponentDefinitions", [obj(("key", k), ("value", v)) for k, v in defs]))),
        ("replacementStrings", replacements),
        ("info", obj(("version", 1), ("type", "CompleteDescription"))),
        ("tabs", tabs))
    return obj(("pageData", page_data))


def build_qlinks(pages, params):
    entries = []
    for pi, page in enumerate(pages):
        for tab in page.tab_pages():
            assigned = page_qlink_map(tab)
            qmap = Obj(("Q-Link %d" % q, assigned.get(q, -1)) for q in range(1, 17))
            entries.append(obj(("Tab", pi + 1), ("SubTab", tab.sub + 1), ("Bank Direction", QLINK_BANKS[tab.qlink_banks][0]),
                               ("Q-Links", qmap)))
    by_index = {p.index: p for p in params}
    first16 = sorted(by_index)[:16]
    program = Obj(("Q-Link %d" % (q + 1), first16[q] if q < len(first16) else -1) for q in range(16))
    return obj(("version", 4),
               ("info", obj(("version", 1), ("type", "CompleteDescription"))),
               ("Screen Mode Q-Links", obj(("version", 4), ("map", entries))),
               ("Program Mode Q-Links", program))


def kit_dir_for(kit, cache_dir, out_dir):
    """Render (or reuse) the kit and return (directory holding the PNGs, assets dict from kit.json)."""
    import make_ui_kit
    tag = "ui-kit-%s%s" % (kit["theme"], ("-" + kit["accent"]) if kit["accent"] else "")
    target = os.path.join(cache_dir, tag) if cache_dir else out_dir
    manifest_path = os.path.join(target, "kit.json")
    fresh = False
    if cache_dir and os.path.isfile(manifest_path):
        try:
            with open(manifest_path, "r", encoding="utf-8") as f:
                m = json.load(f)
            want_accent = (kit["accent"] or make_ui_kit.THEMES[kit["theme"]]).lower()
            fresh = (m.get("kitVersion") == make_ui_kit.KIT_VERSION and m.get("theme") == kit["theme"]
                     and m.get("colours", {}).get("accent") == want_accent
                     and all(os.path.isfile(os.path.join(target, a["file"])) for a in m.get("assets", {}).values()))
        except (OSError, ValueError):
            fresh = False
    if not fresh:
        make_ui_kit.render_kit(target, kit["theme"], kit["accent"], quiet=True)
    with open(manifest_path, "r", encoding="utf-8") as f:
        m = json.load(f)
    assets = {name: (a["file"], a["frames"], (a["width"], a["height"])) for name, a in m["assets"].items()}
    return target, assets


def referenced_images(value, acc):
    """Collect every image file name used in the generated TUI (filmStrip / onImage / offImage / image keys)."""
    if isinstance(value, Obj):
        for k, v in value:
            if k in ("filmStrip", "onImage", "offImage", "image") and isinstance(v, str) and v:
                acc.add(v)
            referenced_images(v, acc)
    elif isinstance(value, (list, tuple)):
        for v in value:
            referenced_images(v, acc)
    return acc


def resolve_elements(pages, library, cache_root, out_dir):
    """Finds, renders (when needed) and loads every library element the layout uses. Its pictures are copied
    into out_dir as "<element>__<file>.png", so two elements never share a file name."""
    import shutil
    import ui_library
    loaded = {}
    told = set()
    for pg in pages:
        for ctl in pg.controls:
            if not ctl.element:
                continue
            if ctl.element_key not in loaded:
                try:
                    folder = ui_library.find_element(ctl.element, library)
                    el = ui_library.load_element(folder)
                except ui_library.ElementError as e:
                    fail(None, str(e))
                if el["type"] != ELEMENT_FOR_WIDGET[ctl.widget]:
                    fail(None, 'element "%s" is a %s element; a "%s" control needs a %s element'
                         % (ctl.element, el["type"], ctl.widget, ELEMENT_FOR_WIDGET[ctl.widget]))
                if ctl.scale != 100:   # this control's own copy, drawn at its size
                    el = ui_library.scaled_element(el, ctl.scale)
                    try:
                        el = ui_library.validate(el)
                    except ui_library.ElementError as e:
                        fail(None, 'element "%s" at scale %d%%: %s' % (ctl.element, ctl.scale, e))
                assets = {}
                if el["type"] != "label" and el["type"] not in ui_library.DISPLAY_TYPES:   # a label is only a text style;
                    # a display type's pictures, if any, are drawn per control (meter_pictures)
                    cache_dir = os.path.join(cache_root, "ui-library-" + el["name"])
                    manifest = ui_library.cached_manifest(el, cache_dir)
                    for key, a in manifest["assets"].items():
                        fname = "%s__%s" % (el["name"], a["file"])
                        shutil.copy2(os.path.join(cache_dir, a["file"]), os.path.join(out_dir, fname))
                        assets[key] = (fname, a["frames"], (a["width"], a["height"]))
                loaded[ctl.element_key] = (el, assets)
            ctl.element_def, ctl.element_assets = loaded[ctl.element_key]
            el = ctl.element_def
            radio = ctl.widget == "switch" and ctl.param is not None and ctl.param.kind != "bool" and len(ctl.param.choices or []) > 1
            if el.get("valueStyle") == "segments" and ctl.param is not None and not radio \
                    and ctl.widget in ("knob", "fader", "slider", "switch", "button"):
                # A value display: the text comes from this parameter's values, on a film strip of its own.
                plan = ui_library.segment_plan(el, ctl.param.choices, ctl.param.texts)
                if plan["note"] and (ctl.element, ctl.param.name) not in told:
                    told.add((ctl.element, ctl.param.name))
                    print('gen_ui: NOTE: %s "%s" (element %s): the parameter %s.' % (ctl.widget, ctl.param.name, ctl.element, plan["note"]))
                if plan["texts"]:
                    cache_dir = os.path.join(cache_root, "ui-library-" + el["name"])
                    if ctl.widget == "knob":
                        fname, n, size = ui_library.value_strip(el, plan, ctl.bipolar, cache_dir)
                        ctl.value_strip = ("%s__%s" % (el["name"], fname), n, size)
                    else:
                        fname, n, w, h = ui_library.display_strip(el, plan, cache_dir)
                        x, y = ui_library.display_place(el, w, h)
                        ctl.display = ("%s__%s" % (el["name"], fname), n, x, y, w, h)
                    shutil.copy2(os.path.join(cache_dir, fname), os.path.join(out_dir, "%s__%s" % (el["name"], fname)))
            # A knob or fader element may carry ticks: its picture is drawn under every control that uses it.
            t = ctl.element_assets.get("ticks")
            ctl.ticks_asset = (t[0], t[2][0], t[2][1]) if t else None
            if t and ctl.element_def["type"] == "fader":
                bx, by = ui_library.control_box(ctl.element_def)[:2]   # kept from the horizontal strip's corner (15, 54)
                tx, ty = ui_library.ticks_place(ctl.element_def)
                ctl.ticks_pos = (bx + tx - 15, by + ty - 54)


def knob_size_for(ctl, kit, knob_image):
    """The diameter the knob is drawn at: a library element's, the kit's, or the generic knob's."""
    if ctl.element_def is not None and ctl.element_def.get("type") == "knob":
        return ctl.element_def["size"]
    if knob_image:
        return 77
    return 90 if kit else 77


def generate(params_path, ui_path, out_dir, assets_dir=None, quiet=False, kit_cache=None, library=None):
    params = load_params(params_path)
    table = ParamTable(params)
    if ui_path:
        pages, style, knob_image, frames, kit = load_ui(ui_path, table)
    else:
        pages, style, knob_image, frames, kit = auto_pages(params), dict(DEFAULT_STYLE), None, 127, None
    if knob_image:
        knob_image = os.path.basename(knob_image)
        if assets_dir and not os.path.isfile(os.path.join(assets_dir, knob_image)):
            print('gen_ui: WARNING: knobImage "%s" not found in %s; the knob will render blank on the MPC.'
                  ' (tools/make_knob.py can generate one.)' % (knob_image, assets_dir))
    if assets_dir:
        for pg in pages:
            for image in ([pg.background] if pg.background else []) + [a["image"] for a in pg.art]:
                if not os.path.isfile(os.path.join(assets_dir, image)):
                    print('gen_ui: WARNING: picture "%s" on page "%s" not found in %s; nothing will be drawn for it.'
                          % (image, pg.name, assets_dir))
    if len(pages) > 6 and not quiet:
        print("gen_ui: NOTE: %d pages; the MPC screen has six function keys, so tabs beyond the sixth are untested." % len(pages))

    os.makedirs(out_dir, exist_ok=True)
    kit_dir, kit_assets = (kit_dir_for(kit, kit_cache, out_dir) if kit else (None, {}))
    cache_root = kit_cache or os.path.join(os.path.dirname(os.path.normpath(out_dir)), "ui-library-cache")
    resolve_elements(pages, library, cache_root, out_dir)
    import ui_library
    for pg in pages:   # a meter's two pictures, drawn at its own size
        for ctl in pg.controls:
            if ctl.widget == "meter":
                w, h = ctl.size
                label_shown = (ctl.label if ctl.label is not None else ctl.param.name) != ""
                bh = h - NAME_BAND if label_shown and h - NAME_BAND >= MIN_BOX else h
                cache_dir = os.path.join(cache_root, "ui-meters")
                files = ui_library.meter_pictures(ctl.element_def, w, bh, cache_dir, style)
                for f in files:
                    shutil.copy2(os.path.join(cache_dir, f), os.path.join(out_dir, f))
                ctl.meter_files = files
    for pg in pages:   # a readout's panel, drawn at its own size
        for ctl in pg.controls:
            if ctl.widget == "readout":
                w, h = ctl.size
                label_shown = (ctl.label if ctl.label is not None else ctl.param.name) != ""
                bh = h - NAME_BAND if label_shown and h - NAME_BAND >= MIN_BOX else h
                fill = getattr(ctl, "panel_fill", None) or READOUT_FILL
                edge = getattr(ctl, "panel_edge", None) or READOUT_EDGE
                tag = "" if (fill, edge) == (READOUT_FILL, READOUT_EDGE) else "-%s-%s" % (fill, edge)
                f = "readout-%dx%d%s.png" % (w, bh, tag)
                write_group_png(os.path.join(out_dir, f), w, bh, edge, fill=fill)
                ctl.meter_files = [f]
                if ctl.dim:   # "dimWhen": the panel at its opacity
                    op = ctl.dim[3]
                    fd = "readout-%dx%d%s-dim%d.png" % (w, bh, tag, int(round(op * 100)))
                    write_group_png(os.path.join(out_dir, fd), w, bh, half_alpha(edge, op), fill=half_alpha(fill, op))
                    ctl.meter_files = [f, fd]
    for pg in pages:
        for ctl in pg.controls:
            if ctl.widget == "knob":
                ctl.knob_size = knob_size_for(ctl, kit, knob_image)
    layout_pictures(pages, assets_dir)
    for pi, pg in enumerate(pages):
        for gi, g in enumerate(pg.groups):
            g["image"] = "group-%d-%d.png" % (pi + 1, gi + 1)
            write_group_png(os.path.join(out_dir, g["image"]), g["w"], g["h"], style["accent"])
    seq_looks = {}   # look tag -> (options, the caption-button sizes its pages use)
    for pg in pages:
        if pg.sequencer:
            pg.seq_opts = pg.seq_opts or seq_options(None, "")
            look = seq_looks.setdefault(pg.seq_opts["tag"], (pg.seq_opts, set()))
            look[1].update(seq_button_sizes(pg.seq_opts, pg.sequencer, getattr(pg, "seq_kind", None) or "bass"))
    for look, sizes in seq_looks.values():
        write_sequencer_pngs(out_dir, style, look, sizes, kit)
    write_display_pngs(pages, out_dir, style)
    for pg in pages:   # "dimWhen" panels: 50 % black, one picture per slot size
        for ctl in pg.controls:
            if ctl.dim and not ctl.is_display:
                cw, ch = COMPACT_GRIDS[ctl.compact]["slot"] if ctl.compact else (SLOT_W, SLOT_H)
                f = os.path.join(out_dir, "dim-%dx%d.png" % (cw, ch))
                if not os.path.isfile(f):
                    write_rgba_png(f, cw, ch, lambda y, cw=cw: bytes((0, 0, 0, 128)) * cw)
    PICKER_PNGS.clear()
    PICKER_BGS.clear()
    tui = build_tui(pages, params, style, knob_image, frames, kit_assets)
    write_touch_pngs(out_dir)
    write_picker_pngs(out_dir, style)
    qlinks = build_qlinks(pages, params)
    if kit_dir and os.path.abspath(kit_dir) != os.path.abspath(out_dir):
        for img in sorted(referenced_images(tui, set())):
            src = os.path.join(kit_dir, img)
            if os.path.isfile(src):
                shutil.copy2(src, os.path.join(out_dir, img))
    elif kit_dir:
        # Rendered straight into the output: drop the files no control uses.
        keep = referenced_images(tui, set())
        for name in list(kit_assets):
            f = kit_assets[name][0]
            if f not in keep and os.path.isfile(os.path.join(out_dir, f)):
                os.remove(os.path.join(out_dir, f))
        if os.path.isfile(os.path.join(out_dir, "kit.json")):
            os.remove(os.path.join(out_dir, "kit.json"))
    tui_path = os.path.join(out_dir, "TUI.json")
    q_path = os.path.join(out_dir, "Q-Links.json")
    with open(tui_path, "w", encoding="utf-8", newline="\n") as f:
        f.write(dump_json(tui) + "\n")
    with open(q_path, "w", encoding="utf-8", newline="\n") as f:
        f.write(dump_json(qlinks) + "\n")
    if not quiet:
        n_controls = sum(1 for pg in pages for c in pg.controls if c.param is not None)
        print("gen_ui: wrote %s and %s (%d page%s, %d bound control%s, %s%s)"
              % (tui_path, q_path, len(pages), "" if len(pages) == 1 else "s",
                 n_controls, "" if n_controls == 1 else "s",
                 "layout from " + ui_path if ui_path else "auto layout",
                 ", kit " + kit["theme"] + (" accent " + kit["accent"] if kit["accent"] else "") if kit else ""))
        bip = [c.param.name for pg in pages for c in pg.controls if c.widget in ("knob", "fader") and c.polarity == "auto" and c.bipolar]
        if bip:
            print('gen_ui: NOTE: drawn bipolar (centre-zero) by auto-detection: %s. Set "polarity" to override.'
                  % ", ".join('"%s"' % n for n in bip))
    return tui_path, q_path


def main(argv=None):
    ap = argparse.ArgumentParser(description="Generate MPC Plugin Skins (TUI.json + Q-Links.json) from params.json and an optional ui.json.")
    ap.add_argument("--params", required=True, help="build/params.json written by host_sim dump")
    ap.add_argument("--ui", help="ui.json layout spec (omit for an automatic layout of all parameters)")
    ap.add_argument("--out", required=True, help='output directory, normally "<plugin folder>/Plugin Skins"')
    ap.add_argument("--assets-dir", help="folder holding knobImage (only used to warn when the file is missing)")
    ap.add_argument("--kit-cache", help="directory to cache the rendered UI kit between builds (e.g. the project's build/)")
    ap.add_argument("--library", help="folder of UI elements that ui.json may name (default: ui-library/ at the repo root)")
    ap.add_argument("--quiet", action="store_true")
    args = ap.parse_args(argv)
    try:
        generate(args.params, args.ui, args.out, args.assets_dir, args.quiet, args.kit_cache, args.library)
    except UiError as e:
        print("gen_ui: " + str(e), file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
