// alpha_layout.h - written by screen_layout.py: do not edit; change screen_layout.py and run it again.
// The drawn pages' rows and controls, in page pixels. Kinds: 0 empty, 1 knob, 2 fader, 3 switch, 4 menu,
// 5 keep (a skin control left showing). rect: the knob's square, the fader's 44 px column (cap width), the
// buttons' area or the list field's box. clear: for keep, the skin control's box (shown through).
#pragma once

namespace alayout {

struct Ctl { int kind, x, y, w, h, cols; };
struct Row { int head, nameTop, bodyTop, body, valueTop, bottom; Ctl c[4]; };
struct Page { int rows, end; Row row[4]; };

constexpr int kColX0 = 18, kColW = 296, kColStep = 316;
constexpr int kLcdX = 658, kLcdY = 2, kLcdW = 546, kLcdH = 38;   // the LCD
constexpr int kArrowX[2] = {600, 1210}, kArrowW = 52;               // its arrows (y and height: the LCD's)

constexpr Page kPages[4] = {
    {4, 620, {
        {0, 50, 74, 94, 168, 194, {{2, 144, 74, 44, 94, 1}, {2, 460, 74, 44, 94, 1}, {2, 776, 74, 44, 94, 1}, {2, 1092, 74, 44, 94, 1}}},   // Mixer
        {198, 222, 246, 76, 322, 322, {{4, 34, 257, 264, 54, 1}, {4, 350, 257, 264, 54, 1}, {4, 666, 257, 264, 54, 1}, {3, 982, 262, 264, 44, 4}}},   // Waveforms
        {326, 350, 374, 72, 446, 472, {{1, 130, 374, 72, 72, 1}, {1, 446, 374, 72, 72, 1}, {3, 666, 374, 264, 72, 1}, {1, 1078, 374, 72, 72, 1}}},   // Pulse width
        {476, 500, 524, 62, 586, 612, {{1, 135, 524, 62, 62, 1}, {1, 451, 524, 62, 62, 1}, {1, 767, 524, 62, 62, 1}, {1, 1083, 524, 62, 62, 1}}},   // Pitch
    }},
    {3, 618, {
        {0, 50, 74, 116, 190, 216, {{1, 108, 74, 116, 116, 1}, {1, 424, 74, 116, 116, 1}, {1, 740, 74, 116, 116, 1}, {1, 1056, 74, 116, 116, 1}}},   // Low-pass filter
        {222, 246, 270, 116, 386, 412, {{1, 108, 270, 116, 116, 1}, {3, 350, 282, 264, 92, 2}, {3, 666, 282, 264, 92, 1}, {1, 1056, 270, 116, 116, 1}}},   // Tracking, high-pass and amp
        {418, 442, 466, 116, 582, 608, {{1, 108, 466, 116, 116, 1}, {1, 424, 466, 116, 116, 1}, {1, 740, 466, 116, 116, 1}, {1, 1056, 466, 116, 116, 1}}},   // Velocity (dynamics)
    }},
    {2, 620, {
        {0, 50, 74, 217, 291, 317, {{2, 144, 74, 44, 217, 1}, {2, 460, 74, 44, 217, 1}, {2, 776, 74, 44, 217, 1}, {2, 1092, 74, 44, 217, 1}}},   // Times
        {321, 345, 369, 217, 586, 612, {{2, 144, 369, 44, 217, 1}, {2, 460, 369, 44, 217, 1}, {2, 776, 369, 44, 217, 1}, {1, 1056, 419, 116, 116, 1}}},   // Levels
    }},
    {3, 618, {
        {0, 50, 74, 116, 190, 216, {{1, 108, 74, 116, 116, 1}, {1, 424, 74, 116, 116, 1}, {3, 666, 86, 264, 92, 2}, {1, 1056, 74, 116, 116, 1}}},   // LFO
        {222, 246, 270, 116, 386, 412, {{3, 34, 282, 264, 92, 1}, {1, 424, 270, 116, 116, 1}, {1, 740, 270, 116, 116, 1}, {1, 1056, 270, 116, 116, 1}}},   // Chorus and PWM
        {418, 442, 466, 116, 582, 608, {{1, 108, 466, 116, 116, 1}, {1, 424, 466, 116, 116, 1}, {1, 740, 466, 116, 116, 1}, {3, 982, 466, 264, 116, 1}}},   // Aftertouch and keys
    }},
};

}  // namespace alayout
