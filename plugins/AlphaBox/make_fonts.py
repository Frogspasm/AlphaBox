"""Render the web version's fonts into src/alpha_fonts.h, for the screen overlay (src/alpha_screen.h).

The overlay draws real pixels, so its text comes from glyph pictures made here: each printable ASCII character of
each font at the one size the overlay uses, as 8-bit coverage, cropped to its ink. Run it after changing a font or a
size:   python plugins/AlphaBox/make_fonts.py   (needs Pillow)

Fonts (fonts/, SIL Open Font License 1.1; the licence texts are beside them and go into the plugin folder):
  Barlow Condensed SemiBold  - names, section headings, choice buttons (the web's --font-display)
  Barlow Medium              - values (the web's --font-body)
  VT323                      - the green LCD (the web's --font-lcd)
"""
import os
import sys

from PIL import Image, ImageDraw, ImageFont

HERE = os.path.dirname(os.path.abspath(__file__))
FONTS = [   # C++ name, file, size in px (the em)
    ("Name", "BarlowCondensed-SemiBold.ttf", 21),
    ("Head", "BarlowCondensed-SemiBold.ttf", 18),
    ("Button", "BarlowCondensed-SemiBold.ttf", 20),
    ("Value", "Barlow-Medium.ttf", 21),
    ("Lcd", "VT323-Regular.ttf", 36),   # 1.5: the taller LCD (was 28)
]
FIRST, LAST = 32, 126


def render(path, size):
    font = ImageFont.truetype(path, size)
    ascent, descent = font.getmetrics()
    glyphs, data = [], bytearray()
    for code in range(FIRST, LAST + 1):
        ch = chr(code)
        adv = font.getlength(ch)
        box = font.getbbox(ch, anchor="ls")   # relative to the pen on the baseline
        x0, y0, x1, y1 = box
        w, h = max(0, x1 - x0), max(0, y1 - y0)
        off = len(data)
        if w and h:
            img = Image.new("L", (w, h), 0)
            ImageDraw.Draw(img).text((-x0, -y0), ch, font=font, fill=255, anchor="ls")
            data += img.tobytes()
        glyphs.append((int(round(adv * 64)), x0, y0, w, h, off))
    cap = -font.getbbox("H", anchor="ls")[1]
    return ascent, descent, cap, glyphs, data


def main():
    out = ["// alpha_fonts.h - glyph pictures for AlphaBox's screen overlay. Made by make_fonts.py: do not edit.",
           "// Barlow Condensed, Barlow (c) The Barlow Project Authors; VT323 (c) The VT323 Project Authors.",
           "// Both under the SIL Open Font License 1.1 (fonts/OFL-*.txt).",
           "#pragma once", "#include <cstdint>", "", "namespace afont {", "",
           "struct Glyph { int16_t adv64; int8_t x, y; uint8_t w, h; uint32_t off; };   // x, y: the picture's top-left from the pen on the baseline",
           "struct Font { int ascent, descent, cap; const Glyph* glyphs; const uint8_t* px; };", "",
           "constexpr int kFirst = %d, kLast = %d;" % (FIRST, LAST), ""]
    total = 0
    for name, file, size in FONTS:
        ascent, descent, cap, glyphs, data = render(os.path.join(HERE, "fonts", file), size)
        total += len(data)
        out.append("// %s: %s at %d px" % (name, file, size))
        out.append("static const uint8_t k%sPx[%d] = {" % (name, max(1, len(data))))
        for i in range(0, len(data), 40):
            out.append("    " + ",".join("%d" % b for b in data[i:i + 40]) + ",")
        if not data:
            out.append("    0,")
        out.append("};")
        out.append("static const Glyph k%sGlyphs[%d] = {" % (name, len(glyphs)))
        for g in glyphs:
            out.append("    {%d, %d, %d, %d, %d, %d}," % g)
        out.append("};")
        out.append("static const Font k%s = {%d, %d, %d, k%sGlyphs, k%sPx};" % (name, ascent, descent, cap, name, name))
        out.append("")
    out.append("}  // namespace afont")
    with open(os.path.join(HERE, "src", "alpha_fonts.h"), "w", encoding="utf-8", newline="\n") as f:
        f.write("\n".join(out) + "\n")
    print("src/alpha_fonts.h: %d fonts, %d KB of glyph pictures" % (len(FONTS), total // 1024))


if __name__ == "__main__":
    sys.exit(main())
