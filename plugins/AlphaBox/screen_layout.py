#!/usr/bin/env python3
"""AlphaBox's page layout (1.4), worked out once for the drawn pages and the skin.

The web version stacks each page's rows at their natural heights: a row of faders is tall, a row of list fields is
short. This does the same for the MPC's 1280 x 628 page: it reads each page's controls from ui.json (fader, knob,
switch, readout = list field), gives every row a heading band, a name line, a body and (for knobs and faders) a
value line, then shares the page's spare height out so faders and knobs grow as far as they look right.

From that one layout it
  - writes src/alpha_layout.h, the rectangles src/alpha_screen.h draws into,
  - sets ui.json's "touch" boxes (where each clear twin takes touches), each control's "dy" (the skin control moved
    into its row, for Skin mode) and each page's "qlinkBounds" (the Q-Link bank outlines round the rows),
  - and is imported by art.py, which draws the skin's headings at the same places.

Run from anywhere: python plugins/AlphaBox/screen_layout.py   (build.py does not run it; run it after a change)
"""
import json, os

HERE = os.path.dirname(os.path.abspath(__file__))
UI = os.path.join(HERE, "ui.json")
HEADER = os.path.join(HERE, "src", "alpha_layout.h")

PAGE_W, BOTTOM = 1280, 616          # the drawing stops above the page markers (y 622)
SLOT_X, SLOT_Y, SLOT_W, SLOT_H = (23, 343, 663, 983), (45, 196, 346, 497), 278, 107   # the skin's grid
COL_X0, COL_W, COL_STEP = 18, 296, 316  # the drawn columns: 18..314, 334..630, 650..946, 966..1262
HEAD, NAME, VALUE, PAD = 24, 24, 26, 4  # heading band, name line, value line, space under a row
# 1.5: the LCD (top right, in the first row's heading band) with an arrow either side: the previous / next program
# of the loaded bank. Drawn by src/alpha_screen.h; each arrow's clear button ("drawnButtons" in ui.json) is a
# little bigger than the arrow drawn.
LCD_Y, LCD_H = 2, 38
ARROW_W, ARROW_GAP = 52, 6
LCD_BLOCK = (600, 1262)                 # left arrow, LCD, right arrow, from x 600 to the columns' right edge
LCD_X = LCD_BLOCK[0] + ARROW_W + ARROW_GAP
LCD_W = LCD_BLOCK[1] - ARROW_W - ARROW_GAP - LCD_X
ARROWS = [(LCD_BLOCK[0], LCD_Y, ARROW_W, LCD_H), (LCD_BLOCK[1] - ARROW_W, LCD_Y, ARROW_W, LCD_H)]
ARROW_PARAMS = ["Prog Prev", "Prog Next"]
ARROW_TOUCH_PAD = 4                     # the clear button's extra width each side
TOUCH_ARROW_H = 48                      # the arrows' clear buttons: y 0-48, above the first row's Q-Link outline
HEAD0_EXTRA = TOUCH_ARROW_H + 2 - HEAD  # the first row's heading band holds the LCD: its names start below it
SKIN_MIN = 100                          # a row's name-to-value height is at least the skin control's (Skin mode)
TOUCH_MIN = 52                          # a twin button is at least this tall (the MPC wants 48 px)
HEADINGS = [["Mixer", "Waveforms", "Pulse width", "Pitch"],
            ["Low-pass filter", "Tracking, high-pass and amp", "Velocity (dynamics)"],
            ["Times", "Levels"],
            ["LFO", "Chorus and PWM", "Aftertouch and keys"]]
DRAWN_BY = "Screen Draw"             # its control stays a real skin control in both modes ("keep")
BTN_MIN, BTN_MAX, BTN_GAP = 34, 44, 4
KIND_CODE = {"empty": 0, "knob": 1, "fader": 2, "switch": 3, "menu": 4, "keep": 5}


def choices_of(param_name):
    """A switch's values: read from the plugin's parameter table in the last build."""
    path = os.path.join(HERE, "build", "params.json")
    with open(path) as f:
        params = json.load(f)
    for p in params.get("params", params) if isinstance(params, dict) else params:
        if p.get("name") == param_name:
            return p.get("choices") or ["Off", "On"]
    raise SystemExit("screen_layout: no parameter %r in build/params.json (build first)" % param_name)


def kinds(ui):
    """[page][row][col] -> (kind, param name) for the four drawn pages."""
    out = []
    for p in ui["pages"][:4]:
        ctls = p["controls"]
        rows = []
        for r in range(4):
            row = []
            for c in range(4):
                spec = ctls[r * 4 + c] if r * 4 + c < len(ctls) else None
                if not isinstance(spec, dict) or "param" not in spec:
                    row.append(("empty", None))
                    continue
                name, w = spec["param"], spec.get("widget", "knob")
                kind = "keep" if name == DRAWN_BY else {"readout": "menu"}.get(w, w)
                row.append((kind, name))
            rows.append(row)
        out.append(rows)
    return out


def one_line(labels):
    """True when a switch's values are short enough to sit side by side in one line (Range: 32' 16' 8' 4')."""
    return len(labels) >= 3 and max(len(t) for t in labels) <= 4


def body_range(kind, labels):
    """(least, most) height of a widget's body; labels: a switch's values."""
    if kind == "fader":
        return 94, 240   # 1.5: from 98, for the taller LCD on the DCO page
    if kind == "knob":
        return 62, 116
    if kind == "menu":
        return 54, 54
    if kind == "switch":
        n = len(labels)
        if one_line(labels):
            return BTN_MIN, n * BTN_MAX + (n - 1) * BTN_GAP
        cols = 2 if n >= 4 else 1
        rows_min = (n + cols - 1) // cols
        return rows_min * BTN_MIN + (rows_min - 1) * BTN_GAP, n * BTN_MAX + (n - 1) * BTN_GAP
    return 0, 0


def layout():
    """Everything the header, ui.json and art.py need, as plain data."""
    with open(UI) as f:
        ui = json.load(f)
    pages = []
    for pi, rows in enumerate(kinds(ui)):
        nrows = len(HEADINGS[pi])
        specs = []
        for r in range(nrows):
            ws = [(k, n, choices_of(n) if k == "switch" else []) for k, n in rows[r]]
            ranges = [body_range(k, cnt) for k, _, cnt in ws if k not in ("empty", "keep")]
            has_value = any(k in ("knob", "fader") for k, _, _ in ws)
            lo = max(max(a for a, _ in ranges), SKIN_MIN - NAME - (VALUE if has_value else 0))
            # Faders set a row's height (a knob beside them stays its own size), and knobs beside a switch or list
            # field grow to their own size too (the switch stays its size, centred).
            big = [body_range(k, cnt)[1] for k, _, cnt in ws if k in ("fader", "knob")]
            hi = max(lo, max(big) if big else min(b for _, b in ranges))
            fixed = HEAD + (HEAD0_EXTRA if r == 0 else 0) + NAME + (VALUE if has_value else 0) + PAD
            specs.append({"ws": ws, "lo": lo, "hi": hi, "fixed": fixed, "body": lo})
        spare = BOTTOM - sum(s["fixed"] + s["lo"] for s in specs)
        if spare < 0:
            raise SystemExit("screen_layout: page %d needs %d px more than the screen has" % (pi, -spare))
        # Grow the bodies towards their most, in proportion to how far each can grow, until the spare is gone.
        while spare > 0:
            growable = [s for s in specs if s["body"] < s["hi"]]
            if not growable:
                break
            room = sum(s["hi"] - s["body"] for s in growable)
            used = 0
            for s in growable:
                add = min(s["hi"] - s["body"], max(1, spare * (s["hi"] - s["body"]) // room))
                add = min(add, spare - used)
                s["body"] += add
                used += add
            spare -= used
            if used == 0:
                break
        gap = min(24, spare // nrows)   # what is still spare: a little air between rows, the rest stays below
        y = 0
        out_rows = []
        for r, s in enumerate(specs):
            head = y
            name_top = head + HEAD + (HEAD0_EXTRA if r == 0 else 0)
            body_top = name_top + NAME
            body = s["body"]
            value_top = body_top + body
            bottom = value_top + (VALUE if any(k in ("knob", "fader") for k, _, _ in s["ws"]) else 0)
            ctls = []
            for c, (kind, name, labels) in enumerate(s["ws"]):
                n = len(labels)
                cx0 = COL_X0 + c * COL_STEP
                cxm = cx0 + COL_W / 2.0
                rect, cols = (0, 0, 0, 0), 1
                if kind == "knob":
                    d = min(body, 116, COL_W)
                    rect = (round(cxm - d / 2.0), body_top + (body - d) // 2, d, d)
                elif kind == "fader":
                    rect = (round(cxm - 22), body_top, 44, body)
                elif kind == "menu":
                    h = min(54, body)
                    rect = (cx0 + 16, body_top + (body - h) // 2, COL_W - 32, h)
                elif kind == "switch":
                    if n * BTN_MIN + (n - 1) * BTN_GAP <= body:
                        cols = 1                              # stacked, as on the web
                    elif one_line(labels):
                        cols = n                              # side by side in one line
                    else:
                        cols = 2
                    nr = (n + cols - 1) // cols
                    h = min(body, nr * BTN_MAX + (nr - 1) * BTN_GAP)
                    rect = (cx0 + 16, body_top + (body - h) // 2, COL_W - 32, h)
                ctls.append({"kind": kind, "param": name, "rect": rect, "cols": cols, "n": n})
            out_rows.append({"heading": HEADINGS[pi][r], "head": head, "name_top": name_top, "body_top": body_top,
                             "body": body, "value_top": value_top, "bottom": bottom, "ctls": ctls})
            y = bottom + PAD + gap
        pages.append({"rows": out_rows, "end": min(BOTTOM + 4, out_rows[-1]["bottom"] + 10)})
    return ui, pages


def skin_dy(row, r):
    """How far a skin control moves down from its grid slot to sit in its row (name line to value line)."""
    mid = (row["name_top"] + row["bottom"]) / 2.0
    return int(round(mid - (SLOT_Y[r] + SLOT_H / 2.0)))


def apply(ui, pages):
    for pi, page in enumerate(pages):
        spec = ui["pages"][pi]
        bounds = []
        for r, row in enumerate(page["rows"]):
            dy = skin_dy(row, r)
            for c, ctl in enumerate(row["ctls"]):
                s = spec["controls"][r * 4 + c]
                if not isinstance(s, dict) or "param" not in s:
                    continue
                if dy:
                    s["dy"] = dy
                else:
                    s.pop("dy", None)
                if ctl["kind"] == "keep":
                    s.pop("touch", None)
                    continue
                sx, sy = SLOT_X[c], SLOT_Y[r] + dy
                x0 = COL_X0 + c * COL_STEP
                if ctl["kind"] in ("knob", "fader"):   # the whole column, name to value: a drag anywhere turns it
                    box = (x0, row["name_top"], COL_W, row["bottom"] - row["name_top"])
                elif ctl["kind"] == "switch":   # taller than drawn where the buttons are short, evenly above and below
                    bx, by, bw, bh = ctl["rect"]
                    nr = (ctl["n"] + ctl["cols"] - 1) // ctl["cols"]
                    e = min(NAME, max(0, (nr * TOUCH_MIN - bh + 1) // 2))
                    box = (bx, by - e, bw, bh + 2 * e)
                else:
                    box = ctl["rect"]
                t = {"x": box[0] - sx, "y": box[1] - sy, "w": box[2], "h": box[3]}
                if ctl["kind"] == "switch":
                    t["cols"] = ctl["cols"]
                s["touch"] = t
            # Round the row as drawn and round the skin controls (moved by dy), so both modes sit inside it.
            y0 = max(0, min(row["name_top"] - (2 if r == 0 else 4), SLOT_Y[r] + dy - 2))
            if r == 0:
                y0 = max(y0, TOUCH_ARROW_H)   # clear of the LCD's arrows
            y1 = min(BOTTOM + 4, max(row["bottom"] + 2, SLOT_Y[r] + dy + SLOT_H + 2))
            bounds.append([8, y0, PAGE_W - 16, y1 - y0])
        bounds += [[0, 0, 0, 0]] * (4 - len(bounds))
        spec["qlinkBounds"] = bounds
        # The LCD's arrows: clear buttons above the row's names (y 0 to the names' top).
        spec["drawnButtons"] = [{"param": n, "x": x - ARROW_TOUCH_PAD, "y": 0, "w": w + 2 * ARROW_TOUCH_PAD, "h": TOUCH_ARROW_H}
                                for n, (x, _, w, _) in zip(ARROW_PARAMS, ARROWS)]
    with open(UI, "w", newline="\n") as f:
        json.dump(ui, f, indent=2)
        f.write("\n")


def write_header(pages):
    L = ["// alpha_layout.h - written by screen_layout.py: do not edit; change screen_layout.py and run it again.",
         "// The drawn pages' rows and controls, in page pixels. Kinds: 0 empty, 1 knob, 2 fader, 3 switch, 4 menu,",
         "// 5 keep (a skin control left showing). rect: the knob's square, the fader's 44 px column (cap width), the",
         "// buttons' area or the list field's box. clear: for keep, the skin control's box (shown through).",
         "#pragma once", "", "namespace alayout {", "",
         "struct Ctl { int kind, x, y, w, h, cols; };",
         "struct Row { int head, nameTop, bodyTop, body, valueTop, bottom; Ctl c[4]; };",
         "struct Page { int rows, end; Row row[4]; };", "",
         "constexpr int kColX0 = %d, kColW = %d, kColStep = %d;" % (COL_X0, COL_W, COL_STEP),
         "constexpr int kLcdX = %d, kLcdY = %d, kLcdW = %d, kLcdH = %d;   // the LCD" % (LCD_X, LCD_Y, LCD_W, LCD_H),
         "constexpr int kArrowX[2] = {%d, %d}, kArrowW = %d;               // its arrows (y and height: the LCD's)"
         % (ARROWS[0][0], ARROWS[1][0], ARROW_W), "",
         "constexpr Page kPages[%d] = {" % len(pages)]
    for pi, page in enumerate(pages):
        L.append("    {%d, %d, {" % (len(page["rows"]), page["end"]))
        for r, row in enumerate(page["rows"]):
            cs = []
            for c, ctl in enumerate(row["ctls"]):
                if ctl["kind"] == "keep":
                    dy = skin_dy(row, r)
                    x, y, w, h = SLOT_X[c], SLOT_Y[r] + dy - 4, SLOT_W, SLOT_H + 8
                else:
                    x, y, w, h = ctl["rect"]
                cs.append("{%d, %d, %d, %d, %d, %d}" % (KIND_CODE[ctl["kind"]], x, y, w, h, ctl["cols"]))
            L.append("        {%d, %d, %d, %d, %d, %d, {%s}},   // %s" % (row["head"], row["name_top"], row["body_top"],
                     row["body"], row["value_top"], row["bottom"], ", ".join(cs), row["heading"]))
        L.append("    }},")
    L += ["};", "", "}  // namespace alayout", ""]
    with open(HEADER, "w", newline="\n") as f:
        f.write("\n".join(L))


if __name__ == "__main__":
    ui, pages = layout()
    apply(ui, pages)
    write_header(pages)
    for pi, page in enumerate(pages):
        print("page %d:" % pi, ", ".join("%s body %d (y %d-%d)" % (r["heading"], r["body"], r["head"], r["bottom"])
                                         for r in page["rows"]))
    print("wrote", os.path.relpath(HEADER, HERE), "and ui.json")
