"""Page markers for plugins that draw on the MPC screen with screen_overlay.h (Frogspasm).

A plugin's overlay shows its picture only while all markers of one of its pages are on screen. A marker is
4 square cells of `cell` px in a row, in exact colours:

    cell 0 = MARK_A, cell 1 = MARK_B                           "this is a marker"
    cell 2 = (16 + 32 * page, 24 + 48 * index, plugin_byte)    which page, which marker, which plugin
    cell 3 = cell 2 inverted                                   a check

The colours must match kMarkA / kMarkB in screen_overlay.h. Images are plain RGB PNGs (no alpha, no colour
profile), so the MPC draws them exactly; it does (checked on an MPC One, MPC OS 3.11).

Keep markers off the edges of the 4 x 4 slots: a selected Q-Link column draws its outline there and covers
them. The gaps between slot columns (x 301-343, 621-663, 941-983) are safe.

As a module:  marker_image(page, index, plugin_byte, cell) -> PIL.Image
              draw_marker(draw, x, y, page, index, plugin_byte, cell)
From the command line:
    python tools/overlay_markers.py <out_dir> --byte 0x9A --pages 0 1 --count 4 --cell 4
writes marker_p<page>_<index>.png into out_dir.
"""
import argparse
import os

from PIL import Image, ImageDraw

MARK_A = (0x13, 0xF1, 0xA7)
MARK_B = (0xA7, 0x13, 0xF1)


def marker_cells(page, index, plugin_byte):
    if not (0 <= page <= 7 and 0 <= index <= 3 and 0 <= plugin_byte <= 255):
        raise ValueError("page 0-7, index 0-3, plugin byte 0-255")
    data = (16 + 32 * page, 24 + 48 * index, plugin_byte)
    return [MARK_A, MARK_B, data, tuple(255 - v for v in data)]


def draw_marker(draw, x, y, page, index, plugin_byte, cell=4):
    for k, colour in enumerate(marker_cells(page, index, plugin_byte)):
        draw.rectangle([x + k * cell, y, x + (k + 1) * cell - 1, y + cell - 1], fill=colour)


def marker_image(page, index, plugin_byte, cell=4):
    im = Image.new("RGB", (4 * cell, cell))
    draw_marker(ImageDraw.Draw(im), 0, 0, page, index, plugin_byte, cell)
    return im


def main():
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("out_dir")
    ap.add_argument("--byte", required=True, help="the plugin's byte, e.g. 0x9A")
    ap.add_argument("--pages", type=int, nargs="+", default=[0])
    ap.add_argument("--count", type=int, default=4, help="markers per page (1-4)")
    ap.add_argument("--cell", type=int, default=4)
    a = ap.parse_args()
    os.makedirs(a.out_dir, exist_ok=True)
    byte = int(a.byte, 0)
    for page in a.pages:
        for index in range(a.count):
            path = os.path.join(a.out_dir, "marker_p%d_%d.png" % (page, index))
            marker_image(page, index, byte, a.cell).save(path)
            print("wrote", path)


if __name__ == "__main__":
    main()
