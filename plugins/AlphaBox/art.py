#!/usr/bin/env python3
"""Draws AlphaBox's page backgrounds into assets/: the web version's charcoal panel, with each row's section heading
and the hairline above it (the web page's .section style). Run from the SDK root: python plugins/AlphaBox/art.py"""
import os, sys
HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "..", "..", "tools"))
import skin_art as A
import overlay_markers as M
import screen_layout as L

PANEL, RULE, DIM = "ff1c1f23", "ff363b43", "ff8e959e"
PAGES = {
    "dco": ["Mixer", "Waveforms", "Pulse width", "Pitch"],
    "vcf": ["Low-pass filter", "Tracking, high-pass and amp", "Velocity (dynamics)"],
    "env": ["Times", "Levels"],
    "lfo": ["LFO", "Chorus and PWM", "Aftertouch and keys"],
}
# 1.4: the headings sit where screen_layout.py puts the rows (the drawn pages and the skin share one layout).
_, LAYOUT = L.layout()
x0, x1 = L.COL_X0, L.COL_X0 + 3 * L.COL_STEP + L.COL_W
for pi, (name, rows) in enumerate(PAGES.items()):
    c = A.Canvas(A.PAGE_W, A.PAGE_H, PANEL)
    for r, title in enumerate(rows):
        head = LAYOUT[pi]["rows"][r]["head"]
        c.line([(x0, head + 3), (x1, head + 3)], RULE, 1.0)
        c.text(title.upper(), x0, head + 5, size=17, colour=DIM, weight="SemiBold", spacing=3.0)
    c.save(os.path.join(HERE, "assets", "page_%s.png" % name))
# 1.3: the screen overlay's page markers (tools/overlay_markers.py), plugin byte 0x2B, 4 px cells: four per page, in the
# band below the last row; ui.json shows them only while Screen Draw is on Overlay (src/AlphaBox.cpp overlayPages()).
for page in range(len(PAGES)):
    for index in range(4):
        M.marker_image(page, index, 0x2B, 4).save(os.path.join(HERE, "assets", "marker_p%d_%d.png" % (page, index)))
print("AlphaBox art: wrote", len(PAGES), "backgrounds and", 4 * len(PAGES), "page markers")
