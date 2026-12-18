// alpha_screen.h - AlphaBox's pages drawn as real pixels, in the web version's style (1.3).
//
// With Screen Draw on Overlay, the skin hides its controls (clear twins take the touches; tools/gen_ui.py "drawnBy")
// and this draws each page over it through screen_overlay.h: knobs with an accent arc, faders with a grey cap,
// choice buttons that light cyan, list fields with a cyan edge, section headings with a hairline, and the green
// LCD at the top. Colours, sizes and fonts follow the web version's CSS (fonts: alpha_fonts.h, from make_fonts.py).
//
// Threads: everything here runs on the overlay's worker thread, never the audio thread. It reads parameters
// through mpc::Plugin's atomics and asks the plugin (Source) for text. The page picture is kept between frames and
// only the slots whose value changed are drawn again; each frame copies it into the overlay's canvas.
#pragma once
#include <algorithm>
#include <cmath>
#include <cstdint>
#include <cstring>
#include <string>
#include <vector>

#include "alpha_fonts.h"
#include "alpha_layout.h"
#include "screen_overlay.h"

namespace ascreen {

// The web version's palette (its CSS variables).
constexpr uint32_t kPanel = 0x1c1f23, kPanel2 = 0x262a30, kRule = 0x363b43, kInk = 0xe4e7ea, kDim = 0x8e959e,
                   kAccent = 0x19c6e0, kLcd = 0xb8c46c, kLcdInk = 0x24301a, kOnAccent = 0x062a31;
// The LCD, in the first row's heading band, right of its title, with an arrow either side (1.5): where, in
// alpha_layout.h (screen_layout.py).
using alayout::kLcdX; using alayout::kLcdY; using alayout::kLcdW; using alayout::kLcdH;
using alayout::kArrowX; using alayout::kArrowW;

enum class W { Empty, Knob, Fader, Switch, Menu, Keep };   // Keep: a skin control left showing (Screen Draw itself)
struct Ctl { W w = W::Empty; int param = -1; };
struct Row { const char* heading = ""; Ctl c[4]; };
struct Page { int rows = 0; Row row[4]; };

// What the plugin tells the drawing (all called on the worker thread).
struct Source
{
    virtual ~Source() = default;
    virtual std::string valueText(int param) = 0;              // with its unit: "75 %", "1.2 kHz", "Off"
    virtual void lcd(std::string& left, std::string& right) = 0;
    virtual int activeParam() = 0;                             // the parameter just touched, else -1
    virtual int lcdArrowLit() { return -1; }                   // 1.5: the LCD arrow just tapped (0 left, 1 right), else -1
};

// ---------------------------------------------------------------------------------------------------------------
// A picture to draw into: opaque except where cleared, premultiplied ARGB, column-major like ovl::Canvas.
struct Picture
{
    std::vector<uint32_t> px;
    int w = 0, h = 0;

    void resize(int nw, int nh) { w = nw; h = nh; px.assign((size_t)w * (size_t)h, 0xff000000u | kPanel); }
    uint32_t& at(int x, int y) { return px[(size_t)x * (size_t)h + (size_t)y]; }

    // Lays rgb over the pixel with coverage a (0..1).
    void blend(int x, int y, uint32_t rgb, float a)
    {
        if (x < 0 || y < 0 || x >= w || y >= h || a <= 0.0f) return;
        uint32_t& p = at(x, y);
        if (a >= 1.0f) { p = 0xff000000u | rgb; return; }
        const int k = (int)(a * 256.0f);
        auto mix = [k](uint32_t d, uint32_t s) { return (d * (256 - k) + s * k) >> 8; };
        const uint32_t r = mix((p >> 16) & 255, (rgb >> 16) & 255), g = mix((p >> 8) & 255, (rgb >> 8) & 255),
                       b = mix(p & 255, rgb & 255);
        p = 0xff000000u | (r << 16) | (g << 8) | b;
    }
    void fill(int x, int y, int rw, int rh, uint32_t rgb)
    {
        const int x0 = std::max(0, x), x1 = std::min(w, x + rw), y0 = std::max(0, y), y1 = std::min(h, y + rh);
        for (int i = x0; i < x1; ++i)
            for (int j = y0; j < y1; ++j) at(i, j) = 0xff000000u | rgb;
    }
    void clear(int x, int y, int rw, int rh)   // fully transparent: what is under the overlay shows
    {
        const int x0 = std::max(0, x), x1 = std::min(w, x + rw), y0 = std::max(0, y), y1 = std::min(h, y + rh);
        for (int i = x0; i < x1; ++i)
            for (int j = y0; j < y1; ++j) at(i, j) = 0;
    }

    // A rounded rectangle, anti-aliased; colourAt(y) gives the colour of each line (a gradient), alpha a.
    template <class F>
    void roundRectFn(float x, float y, float rw, float rh, float r, F colourAt, float a = 1.0f)
    {
        const int x0 = (int)std::floor(x), x1 = (int)std::ceil(x + rw), y0 = (int)std::floor(y), y1 = (int)std::ceil(y + rh);
        const float cx = x + rw * 0.5f, cy = y + rh * 0.5f, hx = rw * 0.5f - r, hy = rh * 0.5f - r;
        for (int j = y0; j < y1; ++j)
        {
            const uint32_t c = colourAt(j);
            for (int i = x0; i < x1; ++i)
            {
                const float qx = std::fabs(i + 0.5f - cx) - hx, qy = std::fabs(j + 0.5f - cy) - hy;
                const float ox = std::max(qx, 0.0f), oy = std::max(qy, 0.0f);
                const float d = std::sqrt(ox * ox + oy * oy) + std::min(std::max(qx, qy), 0.0f) - r;
                blend(i, j, c, a * std::min(1.0f, std::max(0.0f, 0.5f - d)));
            }
        }
    }
    void roundRect(float x, float y, float rw, float rh, float r, uint32_t rgb, float a = 1.0f)
    {
        roundRectFn(x, y, rw, rh, r, [rgb](int) { return rgb; }, a);
    }
    // A box with a 1 px edge.
    void box(float x, float y, float rw, float rh, float r, uint32_t fillRgb, uint32_t edgeRgb)
    {
        roundRect(x, y, rw, rh, r, edgeRgb);
        roundRect(x + 1, y + 1, rw - 2, rh - 2, std::max(0.0f, r - 1), fillRgb);
    }
    // A disc of radius rad.
    void disc(float cx, float cy, float rad, uint32_t rgb)
    {
        for (int j = (int)(cy - rad - 1); j <= (int)(cy + rad + 1); ++j)
            for (int i = (int)(cx - rad - 1); i <= (int)(cx + rad + 1); ++i)
            {
                const float d = std::hypot(i + 0.5f - cx, j + 0.5f - cy) - rad;
                blend(i, j, rgb, std::min(1.0f, std::max(0.0f, 0.5f - d)));
            }
    }
    // A line of width lw with round ends (the knob's pointer).
    void segment(float ax, float ay, float bx, float by, float lw, uint32_t rgb)
    {
        const float hw = lw * 0.5f, dx = bx - ax, dy = by - ay, len2 = std::max(1e-6f, dx * dx + dy * dy);
        for (int j = (int)(std::min(ay, by) - hw - 1); j <= (int)(std::max(ay, by) + hw + 1); ++j)
            for (int i = (int)(std::min(ax, bx) - hw - 1); i <= (int)(std::max(ax, bx) + hw + 1); ++i)
            {
                const float px_ = i + 0.5f - ax, py_ = j + 0.5f - ay;
                const float t = std::min(1.0f, std::max(0.0f, (px_ * dx + py_ * dy) / len2));
                const float d = std::hypot(px_ - t * dx, py_ - t * dy) - hw;
                blend(i, j, rgb, std::min(1.0f, std::max(0.0f, 0.5f - d)));
            }
    }
    // An arc of radius rad and width lw with round ends, from angle a0 to a1 (radians, SVG sense: 0 = right, y down).
    void arc(float cx, float cy, float rad, float lw, float a0, float a1, uint32_t rgb)
    {
        if (a1 < a0) std::swap(a0, a1);
        const float hw = lw * 0.5f, ext = rad + hw + 1;
        const float e0x = cx + rad * std::cos(a0), e0y = cy + rad * std::sin(a0);
        const float e1x = cx + rad * std::cos(a1), e1y = cy + rad * std::sin(a1);
        constexpr float kTwoPi = 6.28318531f;
        for (int j = (int)(cy - ext); j <= (int)(cy + ext); ++j)
            for (int i = (int)(cx - ext); i <= (int)(cx + ext); ++i)
            {
                const float px_ = i + 0.5f - cx, py_ = j + 0.5f - cy;
                float t = std::atan2(py_, px_);
                while (t < a0) t += kTwoPi;
                while (t >= a0 + kTwoPi) t -= kTwoPi;
                float d;
                if (t <= a1) d = std::fabs(std::hypot(px_, py_) - rad) - hw;
                else d = std::min(std::hypot(i + 0.5f - e0x, j + 0.5f - e0y), std::hypot(i + 0.5f - e1x, j + 0.5f - e1y)) - hw;
                blend(i, j, rgb, std::min(1.0f, std::max(0.0f, 0.5f - d)));
            }
    }
};

// ---------------------------------------------------------------------------------------------------------------
// Text from the glyph pictures. tracking: extra px after each character (the CSS letter-spacing).
inline const afont::Glyph* glyph(const afont::Font& f, char ch)
{
    const int c = (unsigned char)ch;
    return (c < afont::kFirst || c > afont::kLast) ? &f.glyphs['?' - afont::kFirst] : &f.glyphs[c - afont::kFirst];
}
inline float textWidth(const afont::Font& f, const std::string& s, float tracking = 0.0f)
{
    float w = 0.0f;
    for (char ch : s) w += glyph(f, ch)->adv64 / 64.0f + tracking;
    return s.empty() ? 0.0f : w - tracking;
}
// Shortens s with an ellipsis-free cut until it fits maxW.
inline std::string fit(const afont::Font& f, std::string s, float maxW, float tracking = 0.0f)
{
    while (!s.empty() && textWidth(f, s, tracking) > maxW) s.pop_back();
    return s;
}
inline void text(Picture& p, const afont::Font& f, const std::string& s, float x, int baseline, uint32_t rgb,
                 float tracking = 0.0f, int align = -1)   // align: -1 left of x, 0 centred on x, 1 right of x
{
    if (align >= 0) x -= textWidth(f, s, tracking) * (align == 0 ? 0.5f : 1.0f);
    float pen = std::round(x);
    for (char ch : s)
    {
        const afont::Glyph* g = glyph(f, ch);
        const int gx = (int)std::lround(pen) + g->x, gy = baseline + g->y;
        const uint8_t* cov = f.px + g->off;
        for (int j = 0; j < g->h; ++j)
            for (int i = 0; i < g->w; ++i)
                if (const uint8_t c = cov[j * g->w + i]) p.blend(gx + i, gy + j, rgb, c / 255.0f);
        pen += g->adv64 / 64.0f + tracking;
    }
}
inline std::string upper(std::string s)
{
    for (char& c : s) if (c >= 'a' && c <= 'z') c = (char)(c - 32);
    return s;
}

// ---------------------------------------------------------------------------------------------------------------
// The pages' geometry comes from alpha_layout.h (screen_layout.py): rows of natural height, as on the web page, so a
// row of faders is tall and a row of list fields short. The page table (Page) gives each place its parameter.
class Screen
{
public:
    Screen(mpc::Plugin& plugin, Source& source, std::vector<Page> pages)
        : plugin_(plugin), source_(source), pages_(std::move(pages)) {}

    // The overlay's draw callback: brings the picture up to date and copies it into the canvas.
    void draw(ovl::Canvas& cv, int page)
    {
        if (page < 0 || page >= (int)pages_.size() || page >= 4 || cv.w <= 0 || cv.h <= 0) { cv.fill(0); return; }
        if (pic_.w != cv.w || pic_.h != cv.h || page != page_) full(page, cv.w, cv.h);
        const Page& pg = pages_[(size_t)page];
        const alayout::Page& lp = alayout::kPages[page];
        const int active = source_.activeParam();
        for (int r = 0; r < std::min(pg.rows, lp.rows); ++r)
            for (int c = 0; c < 4; ++c)
            {
                const Ctl& ctl = pg.row[r].c[c];
                if (ctl.param < 0 || ctl.w == W::Keep || ctl.w == W::Empty) continue;
                const float v = plugin_.getNormalised(ctl.param);
                const bool on = ctl.param == active;
                if (v != key_[r][c] || on != lit_[r][c]) { key_[r][c] = v; lit_[r][c] = on; slot(lp.row[r], c, ctl, on); }
            }
        std::string left, right;
        source_.lcd(left, right);
        const int lit = source_.lcdArrowLit();
        if (left != lcdL_ || right != lcdR_ || lit != arrowLit_) { lcdL_ = left; lcdR_ = right; arrowLit_ = lit; drawLcd(); }
        std::memcpy(cv.px, pic_.px.data(), pic_.px.size() * sizeof(uint32_t));
    }

private:
    static float colX(int c) { return (float)(alayout::kColX0 + c * alayout::kColStep); }

    void full(int page, int w, int h)
    {
        page_ = page;
        pic_.resize(w, h);
        const Page& pg = pages_[(size_t)page];
        const alayout::Page& lp = alayout::kPages[page];
        const float x0 = colX(0), x1 = colX(3) + alayout::kColW;
        for (int r = 0; r < std::min(pg.rows, lp.rows); ++r)
        {
            // The section heading: a hairline, then the title in small spaced capitals (the web's .section).
            const alayout::Row& row = lp.row[r];
            // The first row's heading sits beside the LCD, centred on it.
            const float right = r == 0 ? kArrowX[0] - 14.0f : x1;
            const int dy = r == 0 ? kLcdY + kLcdH / 2 - 13 : 0;
            pic_.fill((int)x0, row.head + 3 + dy, (int)(right - x0), 1, kRule);
            text(pic_, afont::kHead, upper(pg.row[r].heading), x0, row.head + 19 + dy, kDim, 2.9f);
            for (int c = 0; c < 4; ++c)
                if (pg.row[r].c[c].w == W::Keep)
                {
                    const alayout::Ctl& k = row.c[c];
                    pic_.clear(k.x, k.y, k.w, k.h);
                }
            for (int c = 0; c < 4; ++c) { key_[r][c] = -1.0f; lit_[r][c] = false; }
        }
        lcdL_ = lcdR_ = "\x01";   // forces the LCD to be drawn
        arrowLit_ = -2;
    }

    void slot(const alayout::Row& row, int c, const Ctl& ctl, bool on)
    {
        const alayout::Ctl& g = row.c[c];
        const float x = colX(c), cx = x + alayout::kColW * 0.5f;
        pic_.fill((int)x, row.nameTop, alayout::kColW, row.bottom - row.nameTop, kPanel);
        const mpc::Param& p = plugin_.param(ctl.param);
        // The name: condensed capitals, dim, cyan while it is being changed.
        text(pic_, afont::kName, fit(afont::kName, upper(p.name), alayout::kColW - 8.0f, 1.7f), cx, row.nameTop + 18,
             on ? kAccent : kDim, 1.7f, 0);
        const float norm = plugin_.getNormalised(ctl.param);
        switch (g.kind)
        {
            case 1: knob(g, norm, p.min < 0.0f); value(ctl.param, cx, row.valueTop + 20); break;
            case 2: fader(g, norm); value(ctl.param, cx, row.valueTop + 20); break;
            case 3: buttons(g, ctl.param); break;
            case 4: menu(g, ctl.param); break;
            default: break;
        }
    }

    void value(int param, float cx, int baseline)
    {
        text(pic_, afont::kValue, fit(afont::kValue, source_.valueText(param), alayout::kColW - 8.0f), cx, baseline, kInk, 0.0f, 0);
    }

    // The web's knob, scaled to its square d: in a viewBox of 64, a track arc of radius 26 and width 5 from 135 to
    // 405 degrees, the accent arc from the start (or the top, for a +/- parameter) to the value, a face of radius
    // 18 with a dark edge, and a pointer to radius 15.
    void knob(const alayout::Ctl& g, float norm, bool bipolar)
    {
        constexpr float kA0 = 0.75f * 3.14159265f, kA1 = 2.25f * 3.14159265f;
        const float s = g.w / 64.0f, cx = g.x + g.w * 0.5f, cy = g.y + g.h * 0.5f;
        const float a = kA0 + norm * (kA1 - kA0), from = bipolar ? 1.5f * 3.14159265f : kA0;
        pic_.arc(cx, cy, 26.0f * s, 5.0f * s, kA0, kA1, kRule);
        if (std::fabs(a - from) > 0.01f) pic_.arc(cx, cy, 26.0f * s, 5.0f * s, from, a, kAccent);
        pic_.disc(cx, cy, 18.0f * s + 0.5f, 0x15171a);    // the face's dark edge (#00000066 over the panel)
        pic_.disc(cx, cy, 18.0f * s - 0.5f, kPanel2);
        pic_.segment(cx, cy, cx + 15.0f * s * std::cos(a), cy + 15.0f * s * std::sin(a), std::max(3.0f, 3.0f * s * 0.8f), kInk);
    }

    // The web's fader (30 x 112: a 4 px track inset 6 px, a 30 x 14 cap), scaled by the cap's width to g.w: the
    // track filled cyan from the bottom, and the cap with a grey gradient, a shadow below and a light line across.
    void fader(const alayout::Ctl& g, float norm)
    {
        const float s = g.w / 30.0f, cx = g.x + g.w * 0.5f;
        const float tw = 4.0f * s, capH = 14.0f * s, inset = capH * 0.5f;
        const float y0 = g.y + inset, y1 = g.y + g.h - inset;
        pic_.roundRect(cx - tw * 0.5f, y0, tw, y1 - y0, tw * 0.5f, kRule);
        const float capY = y1 - norm * (y1 - y0);
        if (y1 - capY > 0.5f) pic_.roundRect(cx - tw * 0.5f, capY, tw, y1 - capY, tw * 0.5f, kAccent);
        const float x = (float)g.x, y = capY - capH * 0.5f, cw = (float)g.w;
        pic_.roundRect(x, y + s, cw, capH, 3.0f * s, 0x000000, 0.5f);
        pic_.roundRectFn(x, y, cw, capH, 3.0f * s, [y, capH](int j) {
            const float t = std::min(1.0f, std::max(0.0f, (j + 0.5f - y) / capH));
            auto ch = [t](int a, int b) { return (uint32_t)std::lround(a + (b - a) * t); };
            return (ch(0x5a, 0x3b) << 16) | (ch(0x61, 0x40) << 8) | ch(0x6b, 0x48);
        });
        pic_.roundRect(x + 4.0f * s, y + capH * 0.5f - s, cw - 8.0f * s, 2.0f * s, s, kInk);
    }

    // The web's choice: a button per value (a bool: Off, On), the selected one cyan, in g.cols columns (stacked when
    // there is room, as on the web). The same rectangle and columns as the twin's "touch" in ui.json.
    void buttons(const alayout::Ctl& g, int param)
    {
        const mpc::Param& p = plugin_.param(param);
        std::vector<std::string> names = p.kind == mpc::Param::Kind::Bool ? std::vector<std::string>{"Off", "On"} : p.choices;
        const int n = (int)names.size();
        if (n < 1) return;
        const int sel = (int)std::lround(p.toPlain(plugin_.getNormalised(param)));
        const int cols = std::max(1, std::min(n, g.cols)), rows = (n + cols - 1) / cols;
        const float gap = 4.0f;
        const float cw = (g.w - gap * (cols - 1)) / cols, ch = (g.h - gap * (rows - 1)) / rows;
        for (int k = 0; k < n; ++k)
        {
            const float x = g.x + (k % cols) * (cw + gap), y = g.y + (k / cols) * (ch + gap);
            const bool on = k == sel;
            if (on) pic_.roundRect(x, y, cw, ch, 3.0f, kAccent); else pic_.box(x, y, cw, ch, 3.0f, kPanel2, kRule);
            const afont::Font& f = afont::kButton;
            const std::string s = fit(f, upper(names[(size_t)k]), cw - 8.0f, 1.0f);
            text(pic_, f, s, x + cw * 0.5f, (int)std::lround(y + (ch + f.cap) * 0.5f), on ? kOnAccent : kDim, 1.0f, 0);
        }
    }

    // The web's menu (a select): a box with a cyan edge, the value, and a chevron. The twin's "touch" in ui.json.
    void menu(const alayout::Ctl& g, int param)
    {
        const float x = (float)g.x, y = (float)g.y, w = (float)g.w, h = (float)g.h;
        pic_.box(x, y, w, h, 4.0f, kPanel2, kAccent);
        const afont::Font& f = afont::kValue;
        text(pic_, f, fit(f, source_.valueText(param), w - 48.0f), x + 16.0f, (int)std::lround(y + (h + f.cap) * 0.5f), kInk);
        const float vx = x + w - 24.0f, vy = y + h * 0.5f;
        pic_.segment(vx - 7.0f, vy - 3.5f, vx, vy + 3.5f, 2.2f, kInk);
        pic_.segment(vx, vy + 3.5f, vx + 7.0f, vy - 3.5f, 2.2f, kInk);
    }

    // The green LCD (the web's VT323 display): the program on the left, the bank on the right; while a control is
    // being changed, its name and value.
    void drawLcd()
    {
        for (int k = 0; k < 2; ++k) arrow(k, k == arrowLit_);
        pic_.fill(kLcdX - 1, kLcdY - 1, kLcdW + 2, kLcdH + 2, kPanel);
        pic_.roundRect((float)kLcdX, (float)kLcdY, (float)kLcdW, (float)kLcdH, 3.0f, kLcd);
        pic_.roundRect((float)kLcdX, (float)kLcdY, (float)kLcdW, 2.0f, 1.0f, 0x000000, 0.19f);   // the inset shadow
        const afont::Font& f = afont::kLcd;
        const int base = kLcdY + (kLcdH + f.cap) / 2;
        const std::string r = fit(f, lcdR_, kLcdW * 0.45f, 1.0f);
        const float rw = textWidth(f, r, 1.0f);
        text(pic_, f, fit(f, lcdL_, kLcdW - 30.0f - rw, 1.0f), kLcdX + 10.0f, base, kLcdInk, 1.0f);
        text(pic_, f, r, kLcdX + kLcdW - 12.0f, base, kLcdInk, 1.0f, 1);
    }

    // 1.5: an LCD arrow (the previous / next program of the loaded bank), like the web's buttons: dark with a rule
    // edge, cyan for a moment after a tap.
    void arrow(int k, bool lit)
    {
        const float x = (float)kArrowX[k], y = (float)kLcdY, w = (float)kArrowW, h = (float)kLcdH;
        pic_.fill(kArrowX[k] - 1, kLcdY - 1, kArrowW + 2, kLcdH + 2, kPanel);
        if (lit) pic_.roundRect(x, y, w, h, 4.0f, kAccent); else pic_.box(x, y, w, h, 4.0f, kPanel2, kRule);
        const float cx = x + w * 0.5f + (k ? 2.5f : -2.5f), cy = y + h * 0.5f, a = 7.0f, d = k ? -1.0f : 1.0f;
        const uint32_t ink = lit ? kOnAccent : kInk;
        pic_.segment(cx + d * a * 0.6f, cy - a, cx - d * a * 0.6f, cy, 3.0f, ink);
        pic_.segment(cx - d * a * 0.6f, cy, cx + d * a * 0.6f, cy + a, 3.0f, ink);
    }

    mpc::Plugin& plugin_;
    Source& source_;
    std::vector<Page> pages_;
    Picture pic_;
    int page_ = -1;
    float key_[4][4] = {};
    bool lit_[4][4] = {};
    std::string lcdL_, lcdR_;
    int arrowLit_ = -2;
};

}  // namespace ascreen
