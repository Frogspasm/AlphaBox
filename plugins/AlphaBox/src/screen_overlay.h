// screen_overlay.h - draw live pictures above the MPC's screen, on the plugin's own pages only. By Frogspasm.
//
// SPDX-License-Identifier: MIT
//
// Shared by plugins/OverlayScope, plugins/AcidScope and plugins/ScopeTest. Keep the copies identical (cmp).
//
// How it works (measured on an MPC One Gen 2 with MPC OS 3.11; the story is in plugins/OverlayScope/README.md):
//   - The MPC app draws its whole screen in software into the primary plane of /dev/dri/card0 and holds the DRM
//     "master" handle; 7 overlay planes are unused. A plugin runs inside the app, so it can use that handle to put
//     its own buffer on the highest free overlay plane (zpos 7), above everything the app draws.
//   - The panel is 800 x 1280 portrait, turned: screen (sx, sy) on the 1280 x 800 landscape screen is panel
//     (sy, 1279 - sx). Planes cannot rotate, so a picture is drawn into a column-major canvas, px[sx * h + sy]:
//     one screen column is one buffer row, copied with one memcpy.
//   - Which page is showing: the plugin's skin carries markers, small images of exact colours (made by
//     tools/overlay_markers.py). The overlay reads the app's own screen picture (read-only, through its own DRM
//     handle) ten times a second and shows its picture only while all markers of one of the plugin's pages are
//     where that page puts them. A marker is 4 square cells in a row: kMarkA, kMarkB, a data cell
//     (R = 16 + 32 x page, G = 24 + 48 x index, B = the plugin's byte) and the data cell inverted, as a check.
//     The plugin's byte keeps one plugin's markers from showing another plugin's picture.
//   - See-through: where the app draws something other than the plain background under the picture (a Q-Link
//     outline, a pop-up), the picture is left transparent, so that shows through. Worked out again each time the
//     app redraws its screen, at most 10 times a second.
//   - Nothing happens on the audio thread. One worker thread per Overlay does it all.
//   - Safety: a file "<name>-off" in the plugin's folder stops it. The buffers belong to the app's DRM handle, so
//     the kernel frees them if the app quits. On stop the plane is cleared and the buffers freed.
//   - Each session writes "<name>-log.txt" in the plugin's folder, a line at a time (cut back when over 256 KB).
//
// Not handled: two copies of the same plugin both showing a page of it (both would draw there).

#pragma once

#include "mpc_plugin.h"

#include <algorithm>
#include <atomic>
#include <chrono>
#include <cmath>
#include <cstdint>
#include <cstdio>
#include <cstdlib>
#include <cstring>
#include <fstream>
#include <functional>
#include <mutex>
#include <sstream>
#include <string>
#include <thread>
#include <vector>

#if defined(__linux__)
#include <dirent.h>
#include <errno.h>
#include <fcntl.h>
#include <sys/ioctl.h>
#include <sys/mman.h>
#include <sys/stat.h>
#include <unistd.h>
#include <drm/drm.h>
#include <drm/drm_mode.h>
#endif

namespace ovl {

constexpr int kScreenW = 1280, kScreenH = 800;          // landscape, as the MPC draws it
constexpr uint32_t kMarkA = 0x13F1A7, kMarkB = 0xA713F1;  // 0xRRGGBB; must match tools/overlay_markers.py
constexpr int kMarkTol = 16;
constexpr int kGuessTabX = 0, kGuessTabY = 110;           // where the plugin's 1280 x 628 tab sat on an MPC One

struct Rect
{
    int x = 0, y = 0, w = 0, h = 0;
    bool operator==(const Rect& o) const { return x == o.x && y == o.y && w == o.w && h == o.h; }
    bool operator!=(const Rect& o) const { return !(*this == o); }
};

// One of the plugin's pages, in tab pixels (0, 0 = the top-left of the 1280 x 628 page area, as in ui.json).
struct PageSpec
{
    int page = 0;              // the number in the markers (0..7)
    int cell = 4;              // marker cell size in px
    int nMarkers = 0;          // 1..4; marker i carries index i
    int mx[4] = {}, my[4] = {};// top-left of each marker
    Rect area;                 // where the picture goes
};

// Read by the worker every frame (from the plugin's parameters).
struct Settings
{
    bool active = false;       // run at all
    int fps = 30;
    bool flip = false;         // two buffers and a plane update per frame (no tearing, more display traffic)
    bool pageCheck = true;     // false: draw whatever is on screen
    bool seeThrough = true;
    bool manual = false;       // draw at manualRect (screen pixels) instead of the page's area
    Rect manualRect;
    double timeLimit = 0;      // seconds, 0 = none
    int statsEvery = 10;       // seconds between stats lines in the log (0 = none)
};

inline uint32_t premul(uint32_t a, uint32_t r, uint32_t g, uint32_t b)
{
    return (a << 24) | ((r * a / 255) << 16) | ((g * a / 255) << 8) | (b * a / 255);
}
inline uint32_t premul(uint32_t a, uint32_t rgb) { return premul(a, (rgb >> 16) & 255, (rgb >> 8) & 255, rgb & 255); }

// A picture to draw into: premultiplied ARGB, column-major (px[x * h + y]), (0, 0) top-left, w x h screen pixels.
struct Canvas
{
    uint32_t* px = nullptr;
    int w = 0, h = 0;
    uint32_t* col(int x) { return px + (size_t)x * (size_t)h; }
    void fill(uint32_t c) { std::fill(px, px + (size_t)w * (size_t)h, c); }
    void fillRect(Rect r, uint32_t c)
    {
        const int x0 = std::max(0, r.x), x1 = std::min(w, r.x + r.w), y0 = std::max(0, r.y), y1 = std::min(h, r.y + r.h);
        for (int x = x0; x < x1; ++x) std::fill(col(x) + y0, col(x) + std::max(y0, y1), c);
    }
    void vline(int x, int y0, int y1, uint32_t c)
    {
        if (x < 0 || x >= w) return;
        y0 = std::max(0, y0); y1 = std::min(h - 1, y1);
        for (int y = y0; y <= y1; ++y) col(x)[y] = c;
    }
    void hline(int x0, int x1, int y, uint32_t c)
    {
        if (y < 0 || y >= h) return;
        x0 = std::max(0, x0); x1 = std::min(w - 1, x1);
        for (int x = x0; x <= x1; ++x) col(x)[y] = c;
    }
};

// A dark box with an edge and a grid: `divisions` vertical lines, plus horizontal lines at the given heights
// (0 = bottom, 1 = top); the first is drawn brighter.
inline void panel(Canvas& cv, Rect r, uint32_t bg, uint32_t gridC, uint32_t strongC, uint32_t edgeC, int divisions,
                  const std::vector<float>& lines)
{
    cv.fillRect(r, bg);
    for (int d = 1; d < divisions; ++d) cv.vline(r.x + r.w * d / divisions, r.y + 1, r.y + r.h - 2, gridC);
    for (size_t i = 0; i < lines.size(); ++i)
        cv.hline(r.x + 1, r.x + r.w - 2, r.y + (int)std::lround((1.0f - lines[i]) * (r.h - 1)), i == 0 ? strongC : gridC);
    cv.hline(r.x, r.x + r.w - 1, r.y, edgeC);
    cv.hline(r.x, r.x + r.w - 1, r.y + r.h - 1, edgeC);
    cv.vline(r.x, r.y, r.y + r.h - 1, edgeC);
    cv.vline(r.x + r.w - 1, r.y, r.y + r.h - 1, edgeC);
}

// n samples across r: value v sits at the middle minus v / range of half the height. Each column takes the
// min / max of its samples, joined to the previous column, with a soft glow either side.
inline void trace(Canvas& cv, Rect r, const float* s, int n, float range, uint32_t colour, uint32_t glow)
{
    if (n <= 0 || r.w < 3 || r.h < 5) return;
    const float mid = r.y + (r.h - 1) * 0.5f, amp = (r.h - 4) * 0.5f;
    auto toY = [&](float v) {
        const int y = (int)std::lround(mid - std::max(-1.0f, std::min(1.0f, v / range)) * amp);
        return std::max(r.y + 1, std::min(r.y + r.h - 2, y));
    };
    int prevY = toY(s[0]);
    for (int c = 1; c < r.w - 1; ++c)
    {
        const int i0 = (int)((int64_t)c * n / r.w), i1 = std::max(i0 + 1, (int)((int64_t)(c + 1) * n / r.w));
        float lo = s[std::min(i0, n - 1)], hi = lo;
        for (int i = i0 + 1; i < i1 && i < n; ++i) { lo = std::min(lo, s[i]); hi = std::max(hi, s[i]); }
        int y0 = toY(hi), y1 = toY(lo);
        const int lastY = toY(s[std::min(i1, n) - 1]);
        y0 = std::min(y0, prevY); y1 = std::max(y1, prevY);
        cv.vline(r.x + c, y0 - 1, y1 + 1, glow);
        cv.vline(r.x + c, y0, y1, colour);
        prevY = lastY;
    }
}

// One value per column (0 = bottom, 1 = top), joined, with an optional fill below (fillC 0 = none).
inline void curve(Canvas& cv, Rect r, const float* v, int n, uint32_t colour, uint32_t fillC)
{
    if (n <= 0 || r.w < 3) return;
    auto toY = [&](float f) { return r.y + 1 + (int)std::lround((1.0f - std::max(0.0f, std::min(1.0f, f))) * (r.h - 3)); };
    int prev = toY(v[0]);
    for (int c = 1; c < r.w - 1; ++c)
    {
        const int y = toY(v[std::min(n - 1, (int)((int64_t)c * n / r.w))]);
        if (fillC) cv.vline(r.x + c, y + 1, r.y + r.h - 2, fillC);
        cv.vline(r.x + c, std::min(y, prev), std::max(y, prev), colour);
        cv.vline(r.x + c, std::min(y, prev) - 1, std::min(y, prev) - 1, colour);
        prev = y;
    }
}

class Overlay
{
public:
    using DrawFn = std::function<void(Canvas&, int page)>;   // page -1: drawing at a manual place
    using SettingsFn = std::function<Settings()>;
    using EndFn = std::function<void(const std::string& reason)>;

    // name: log/kill file names. pluginByte: the B of the markers' data cell. maxW x maxH: the largest picture.
    Overlay(std::string name, uint8_t pluginByte, std::vector<PageSpec> pages, int maxW, int maxH,
            DrawFn draw, SettingsFn settings, EndFn ended = {})
        : name_(std::move(name)), byte_(pluginByte), pages_(std::move(pages)),
          maxW_(std::max(16, std::min(kScreenW, maxW))), maxH_(std::max(16, std::min(kScreenH, maxH))),
          draw_(std::move(draw)), settings_(std::move(settings)), ended_(std::move(ended))
    {
        status_ = "Off";
        info_ = "-";
    }
    ~Overlay() { stop(); }

    void start()   // call from prepare(): starts the worker once
    {
        if (!alive_.exchange(true)) worker_ = std::thread([this] { run(); });
    }
    void stop()
    {
        alive_ = false;
        if (worker_.joinable()) worker_.join();
    }
    int page() const { return page_.load(); }          // the plugin page being drawn on, -1 = none
    bool showing() const { return showing_.load(); }
    std::string status() const { std::lock_guard<std::mutex> l(textMutex_); return status_; }
    std::string info() const { std::lock_guard<std::mutex> l(textMutex_); return info_; }
    int textVersion() const { return textVersion_.load(); }   // bumps when status() or info() change

private:
    void setText(std::string& slot, std::string t)
    {
        if (t.size() > 28) t = t.substr(0, 28);
        std::lock_guard<std::mutex> l(textMutex_);
        if (slot == t) return;
        slot = t;
        ++textVersion_;
    }
    void setStatus(const std::string& t) { setText(status_, t); }
    void setInfo(const std::string& t) { setText(info_, t); }

    static std::string folder()
    {
        const std::string f = mpc::pluginFolder();
        return f.empty() ? std::string(".") : f;
    }
    void logLine(const std::string& line)
    {
        const std::string path = folder() + "/" + name_ + "-log.txt";
        std::ofstream out(path, std::ios::app);
        if (out) out << line << "\n";
    }
    void trimLog()
    {
        const std::string path = folder() + "/" + name_ + "-log.txt";
        std::ifstream in(path, std::ios::binary | std::ios::ate);
        if (!in || in.tellg() < 256 * 1024) return;
        in.close();
        std::rename(path.c_str(), (folder() + "/" + name_ + "-log-old.txt").c_str());
    }

    void run()
    {
        auto lastFail = std::chrono::steady_clock::now() - std::chrono::hours(1);
        bool wasActive = false;
        while (alive_)
        {
            const Settings s = settings_();
            const bool retryOk = std::chrono::steady_clock::now() - lastFail > std::chrono::seconds(10);
            if (s.active && (!wasActive || retryOk))
            {
#if defined(__linux__)
                if (!session()) lastFail = std::chrono::steady_clock::now();
#else
                (void)byte_;
                setStatus("Needs the MPC");
                setInfo("Simulator: nothing drawn");
                if (ended_) ended_("no display");
                lastFail = std::chrono::steady_clock::now();
#endif
            }
            wasActive = s.active;
            std::this_thread::sleep_for(std::chrono::milliseconds(50));
        }
    }

#if defined(__linux__)
    // ----- DRM -------------------------------------------------------------------------------------------------
    static std::string err() { return std::strerror(errno); }
    template <class T> static uint64_t ptr(T* p) { return (uint64_t)(uintptr_t)p; }
    static std::string link(const std::string& p)
    {
        char buf[512] = {0};
        const ssize_t n = ::readlink(p.c_str(), buf, sizeof(buf) - 1);
        return n > 0 ? std::string(buf, (size_t)n) : std::string();
    }
    static bool exists(const std::string& p) { struct stat st; return ::stat(p.c_str(), &st) == 0; }
    static bool prop(int fd, uint32_t obj, uint32_t type, const char* name, uint64_t& value)
    {
        drm_mode_obj_get_properties gp{};
        gp.obj_id = obj; gp.obj_type = type;
        if (::ioctl(fd, DRM_IOCTL_MODE_OBJ_GETPROPERTIES, &gp) != 0 || gp.count_props == 0) return false;
        std::vector<uint32_t> ids(gp.count_props);
        std::vector<uint64_t> vals(gp.count_props);
        gp.props_ptr = ptr(ids.data());
        gp.prop_values_ptr = ptr(vals.data());
        if (::ioctl(fd, DRM_IOCTL_MODE_OBJ_GETPROPERTIES, &gp) != 0) return false;
        for (uint32_t i = 0; i < gp.count_props && i < ids.size(); ++i)
        {
            drm_mode_get_property pr{};
            pr.prop_id = ids[i];
            if (::ioctl(fd, DRM_IOCTL_MODE_GETPROPERTY, &pr) != 0) continue;
            if (std::strcmp(pr.name, name) == 0) { value = vals[i]; return true; }
        }
        return false;
    }
    static bool getPlane(int fd, uint32_t id, drm_mode_get_plane& out)
    {
        std::memset(&out, 0, sizeof(out));
        out.plane_id = id;
        return ::ioctl(fd, DRM_IOCTL_MODE_GETPLANE, &out) == 0;
    }

    struct Target { uint32_t crtc = 0, plane = 0, primary = 0; uint64_t zpos = 0; std::string error; };

    // The active CRTC, its primary plane, and the highest free overlay plane (not counting `ours`).
    static Target findTarget(int fd, uint32_t ours = 0)
    {
        Target T;
        drm_mode_card_res res{};
        if (::ioctl(fd, DRM_IOCTL_MODE_GETRESOURCES, &res) != 0) { T.error = "GETRESOURCES failed"; return T; }
        std::vector<uint32_t> crtcs(res.count_crtcs);
        drm_mode_card_res res2{};
        res2.count_crtcs = res.count_crtcs;
        res2.crtc_id_ptr = ptr(crtcs.data());
        if (::ioctl(fd, DRM_IOCTL_MODE_GETRESOURCES, &res2) != 0) { T.error = "GETRESOURCES failed"; return T; }
        int crtcIndex = -1;
        for (size_t i = 0; i < crtcs.size(); ++i)
        {
            drm_mode_crtc c{};
            c.crtc_id = crtcs[i];
            if (::ioctl(fd, DRM_IOCTL_MODE_GETCRTC, &c) == 0 && c.mode_valid) { T.crtc = crtcs[i]; crtcIndex = (int)i; break; }
        }
        if (!T.crtc) { T.error = "no active CRTC"; return T; }
        drm_mode_get_plane_res pr{};
        if (::ioctl(fd, DRM_IOCTL_MODE_GETPLANERESOURCES, &pr) != 0 || !pr.count_planes) { T.error = "no planes"; return T; }
        std::vector<uint32_t> planes(pr.count_planes);
        pr.plane_id_ptr = ptr(planes.data());
        if (::ioctl(fd, DRM_IOCTL_MODE_GETPLANERESOURCES, &pr) != 0) { T.error = "no planes"; return T; }
        bool found = false;
        for (uint32_t id : planes)
        {
            drm_mode_get_plane gp;
            if (!getPlane(fd, id, gp)) continue;
            uint64_t type = 99, zpos = 0;
            prop(fd, id, DRM_MODE_OBJECT_PLANE, "type", type);
            prop(fd, id, DRM_MODE_OBJECT_PLANE, "zpos", zpos);
            if (type == 1 && gp.crtc_id == T.crtc && !T.primary) T.primary = id;
            const bool free = id == ours || (gp.crtc_id == 0 && gp.fb_id == 0);
            if (type != 0 || !free || !(gp.possible_crtcs & (1u << crtcIndex))) continue;
            if (!found || zpos > T.zpos) { T.plane = id; T.zpos = zpos; found = true; }
        }
        if (!found) T.error = "no free overlay plane";
        return T;
    }

    static std::vector<int> appHandles(const std::string& card)
    {
        std::vector<int> out;
        if (DIR* d = ::opendir("/proc/self/fd"))
        {
            while (dirent* e = ::readdir(d))
            {
                if (e->d_name[0] == '.') continue;
                if (link(std::string("/proc/self/fd/") + e->d_name) == card) out.push_back(std::atoi(e->d_name));
            }
            ::closedir(d);
        }
        return out;
    }

    struct Buffer { uint32_t handle = 0, fb = 0, pitch = 0, bw = 0, bh = 0; uint64_t size = 0; uint8_t* map = nullptr; };

    // A panel-shaped buffer: bw = the picture's screen height, bh = its screen width.
    bool makeBuffer(int fd, Buffer& b, uint32_t bw, uint32_t bh)
    {
        drm_mode_create_dumb cd{};
        cd.width = bw; cd.height = bh; cd.bpp = 32;
        if (::ioctl(fd, DRM_IOCTL_MODE_CREATE_DUMB, &cd) != 0) { logLine("CREATE_DUMB: " + err()); return false; }
        b.handle = cd.handle; b.pitch = cd.pitch; b.size = cd.size; b.bw = bw; b.bh = bh;
        drm_mode_map_dumb md{};
        md.handle = cd.handle;
        void* m = MAP_FAILED;
        if (::ioctl(fd, DRM_IOCTL_MODE_MAP_DUMB, &md) == 0)
            m = ::mmap(nullptr, (size_t)cd.size, PROT_READ | PROT_WRITE, MAP_SHARED, fd, (off_t)md.offset);
        if (m == MAP_FAILED) { logLine("map: " + err()); freeBuffer(fd, b); return false; }
        b.map = (uint8_t*)m;
        std::memset(b.map, 0, (size_t)b.size);   // fully transparent
        drm_mode_fb_cmd2 fc{};
        fc.width = bw; fc.height = bh;
        fc.pixel_format = 0x34325241u;   // 'AR24' = ARGB8888
        fc.handles[0] = cd.handle; fc.pitches[0] = cd.pitch;
        if (::ioctl(fd, DRM_IOCTL_MODE_ADDFB2, &fc) != 0) { logLine("ADDFB2: " + err()); freeBuffer(fd, b); return false; }
        b.fb = fc.fb_id;
        return true;
    }
    static void freeBuffer(int fd, Buffer& b)
    {
        if (b.fb) { uint32_t id = b.fb; ::ioctl(fd, DRM_IOCTL_MODE_RMFB, &id); b.fb = 0; }
        if (b.map) { ::munmap(b.map, (size_t)b.size); b.map = nullptr; }
        if (b.handle) { drm_mode_destroy_dumb dd{b.handle}; ::ioctl(fd, DRM_IOCTL_MODE_DESTROY_DUMB, &dd); b.handle = 0; }
    }

    // Screen rectangle -> panel rectangle (panel (0,0) = screen top-right; panel x = screen y).
    static bool setPlane(int fd, const Target& T, uint32_t fb, const Rect& g)
    {
        drm_mode_set_plane sp{};
        sp.plane_id = T.plane; sp.crtc_id = T.crtc; sp.fb_id = fb;
        sp.crtc_x = g.y; sp.crtc_y = kScreenW - g.x - g.w; sp.crtc_w = (uint32_t)g.h; sp.crtc_h = (uint32_t)g.w;
        sp.src_x = 0; sp.src_y = 0; sp.src_w = (uint32_t)g.h << 16; sp.src_h = (uint32_t)g.w << 16;
        return ::ioctl(fd, DRM_IOCTL_MODE_SETPLANE, &sp) == 0;
    }
    static bool clearPlane(int fd, uint32_t plane)
    {
        drm_mode_set_plane off{};
        off.plane_id = plane;
        return ::ioctl(fd, DRM_IOCTL_MODE_SETPLANE, &off) == 0;
    }

    // ----- reading the app's own screen picture (read-only, through our own handle) ------------------------------
    // GETFB on a handle that is not master still returns a buffer handle to root, which the plugin runs as. The
    // handle belongs to our own file, so closing it never touches the app's.
    struct Mapped { uint32_t fb = 0, handle = 0, w = 0, h = 0, pitch = 0; size_t size = 0; const uint8_t* map = nullptr; };
    struct ScreenReader
    {
        int fd = -1;
        uint32_t primary = 0;
        Mapped cache[4];
        int nextSlot = 0;
        std::string error, note;

        static void release(int fd, Mapped& m)
        {
            if (m.map) ::munmap((void*)m.map, m.size);
            if (m.handle) { drm_gem_close gc{}; gc.handle = m.handle; ::ioctl(fd, DRM_IOCTL_GEM_CLOSE, &gc); }
            m = Mapped{};
        }
        void releaseAll() { for (Mapped& m : cache) release(fd, m); }
        const Mapped* current()
        {
            drm_mode_get_plane gp;
            if (!primary) { error = "no primary plane"; return nullptr; }
            if (!getPlane(fd, primary, gp)) { error = "GETPLANE primary: " + err(); return nullptr; }
            if (!gp.fb_id) return nullptr;
            for (const Mapped& m : cache) if (m.fb == gp.fb_id && m.map) return &m;
            drm_mode_fb_cmd fc{};
            fc.fb_id = gp.fb_id;
            if (::ioctl(fd, DRM_IOCTL_MODE_GETFB, &fc) != 0) { error = "GETFB: " + err(); return nullptr; }
            if (!fc.handle) { error = "GETFB gave no handle"; return nullptr; }
            Mapped n;
            n.fb = gp.fb_id; n.handle = fc.handle; n.w = fc.width; n.h = fc.height; n.pitch = fc.pitch;
            n.size = (size_t)fc.pitch * fc.height;
            if (fc.bpp != 32 || !fc.width || !fc.height) { error = "screen is " + std::to_string(fc.bpp) + " bpp"; release(fd, n); return nullptr; }
            drm_mode_map_dumb md{};
            md.handle = fc.handle;
            if (::ioctl(fd, DRM_IOCTL_MODE_MAP_DUMB, &md) != 0) { error = "MAP_DUMB screen: " + err(); release(fd, n); return nullptr; }
            void* p = ::mmap(nullptr, n.size, PROT_READ, MAP_SHARED, fd, (off_t)md.offset);
            if (p == MAP_FAILED) { error = "mmap screen: " + err(); release(fd, n); return nullptr; }
            n.map = (const uint8_t*)p;
            Mapped& slot = cache[nextSlot];
            nextSlot = (nextSlot + 1) % 4;
            release(fd, slot);
            slot = n;
            note = "screen buffer fb " + std::to_string(n.fb) + ": " + std::to_string(n.w) + "x" + std::to_string(n.h);
            return &slot;
        }
    };

    // Screen (sx, sy) -> the app's buffer. A portrait buffer is the turned panel; a landscape one is the screen.
    static bool portrait(const Mapped& m) { return m.w < m.h; }
    static uint32_t pixel(const Mapped& m, int sx, int sy)
    {
        int px, py;
        if (!portrait(m)) { px = (int)((int64_t)sx * m.w / kScreenW); py = (int)((int64_t)sy * m.h / kScreenH); }
        else { px = (int)((int64_t)sy * m.w / kScreenH); py = (int)((int64_t)(kScreenW - 1 - sx) * m.h / kScreenW); }
        px = std::max(0, std::min((int)m.w - 1, px));
        py = std::max(0, std::min((int)m.h - 1, py));
        uint32_t v;
        std::memcpy(&v, m.map + (size_t)py * m.pitch + (size_t)px * 4, 4);
        return v & 0xFFFFFFu;
    }
    // Copies a screen rectangle into dst, column-major (dst[x * r.h + y]); one memcpy per column on the MPC.
    static void copyRect(const Mapped& m, const Rect& r, std::vector<uint32_t>& dst)
    {
        dst.resize((size_t)r.w * (size_t)r.h);
        const bool fast = portrait(m) && m.w == (uint32_t)kScreenH && m.h == (uint32_t)kScreenW;
        for (int x = 0; x < r.w; ++x)
        {
            uint32_t* d = &dst[(size_t)x * (size_t)r.h];
            if (fast) std::memcpy(d, m.map + (size_t)(kScreenW - 1 - (r.x + x)) * m.pitch + (size_t)r.y * 4, (size_t)r.h * 4);
            else for (int y = 0; y < r.h; ++y) d[y] = pixel(m, r.x + x, r.y + y);
        }
        for (uint32_t& v : dst) v &= 0xFFFFFFu;
    }

    static bool near(uint32_t a, uint32_t b, int tol)
    {
        for (int sh = 0; sh < 24; sh += 8)
            if (std::abs((int)((a >> sh) & 255) - (int)((b >> sh) & 255)) > tol) return false;
        return true;
    }

    // ----- markers ------------------------------------------------------------------------------------------------
    template <class Pix>
    bool decode(Pix&& pix, int x, int y, int cell, int& page, int& index) const
    {
        if (x < 0 || y < 0 || x + 4 * cell > kScreenW || y + cell > kScreenH) return false;
        auto at = [&](int k) { return pix(x + k * cell + cell / 2, y + cell / 2); };
        if (!near(at(0), kMarkA, kMarkTol) || !near(at(1), kMarkB, kMarkTol)) return false;
        const uint32_t c = at(2), d = at(3);
        if (!near(d, 0xFFFFFFu - c, kMarkTol)) return false;
        const int r = (int)((c >> 16) & 255), g = (int)((c >> 8) & 255), b = (int)(c & 255);
        if (std::abs(b - (int)byte_) > kMarkTol) return false;
        page = (int)std::lround((r - 16) / 32.0);
        index = (int)std::lround((g - 24) / 48.0);
        return page >= 0 && page <= 7 && index >= 0 && index <= 3 &&
               std::abs(r - (16 + 32 * page)) <= kMarkTol && std::abs(g - (24 + 48 * index)) <= kMarkTol;
    }
    template <class Pix>
    bool pageThere(Pix&& pix, const PageSpec& p, int ox, int oy) const
    {
        for (int i = 0; i < p.nMarkers; ++i)
        {
            int pg, ix;
            if (!decode(pix, p.mx[i] + ox, p.my[i] + oy, p.cell, pg, ix) || pg != p.page || ix != i) return false;
        }
        return p.nMarkers > 0;
    }
    // Looks for our markers anywhere on a full copy of the screen; on success sets ox / oy (tab -> screen).
    template <class Pix>
    bool search(Pix&& pix, int& ox, int& oy, std::string& note) const
    {
        int seen = 0;
        for (int sy = 0; sy < kScreenH; sy += 2)
            for (int sx = 0; sx < kScreenW; sx += 2)
            {
                if (!near(pix(sx, sy), kMarkA, kMarkTol)) continue;
                int x0 = sx, y0 = sy, x1 = sx;
                while (x0 > 0 && near(pix(x0 - 1, sy), kMarkA, kMarkTol)) --x0;
                while (y0 > 0 && near(pix(sx, y0 - 1), kMarkA, kMarkTol)) --y0;
                while (x1 + 1 < kScreenW && near(pix(x1 + 1, sy), kMarkA, kMarkTol)) ++x1;
                const int cell = x1 - x0 + 1;
                sx = x1;
                int pg, ix;
                if (cell < 2 || cell > 32 || !decode(pix, x0, y0, cell, pg, ix)) continue;
                ++seen;
                for (const PageSpec& p : pages_)
                {
                    if (p.page != pg || ix >= p.nMarkers) continue;
                    const int tx = x0 - p.mx[ix], ty = y0 - p.my[ix];
                    if (pageThere(pix, p, tx, ty))
                    {
                        ox = tx; oy = ty;
                        note = "found page " + std::to_string(pg) + ": tab at " + std::to_string(tx) + "," + std::to_string(ty);
                        return true;
                    }
                }
            }
        note = std::to_string(seen) + " of our markers, no complete page";
        return false;
    }

    // ----- one session: from active to inactive (or a failure) -------------------------------------------------
    // Returns false if it failed to start.
    bool session()
    {
        trimLog();
        auto t0 = std::chrono::steady_clock::now();
        auto since = [&]() { return std::chrono::duration<double>(std::chrono::steady_clock::now() - t0).count(); };
        auto stamp = [&]() { char b[24]; std::snprintf(b, sizeof(b), "%.2f s: ", since()); return std::string(b); };
        logLine("=== " + name_ + " overlay on ===");
        auto fail = [&](const std::string& why) {
            setStatus(why);
            logLine("failed: " + why);
            if (ended_) ended_(why);
            return false;
        };
        if (exists(folder() + "/" + name_ + "-off")) return fail("Disabled (kill file)");

        const std::string card = "/dev/dri/card0";
        const int watch = ::open(card.c_str(), O_RDWR | O_CLOEXEC);
        if (watch < 0) return fail("Open failed");
        ::ioctl(watch, DRM_IOCTL_DROP_MASTER, 0);
        drm_set_client_cap cap{DRM_CLIENT_CAP_UNIVERSAL_PLANES, 1};
        ::ioctl(watch, DRM_IOCTL_SET_CLIENT_CAP, &cap);
        Target T = findTarget(watch);
        if (!T.error.empty()) { ::close(watch); return fail(T.error); }

        // The app's master handle: the one that accepts a plane update (tried with a transparent picture).
        int fd = -1;
        Buffer buf[2];
        const uint32_t bw = (uint32_t)maxH_, bh = (uint32_t)maxW_;
        for (int h : appHandles(card))
        {
            if (!makeBuffer(h, buf[0], bw, bh)) continue;
            if (!setPlane(h, T, buf[0].fb, Rect{0, 0, 16, 16})) { freeBuffer(h, buf[0]); continue; }
            clearPlane(h, T.plane);
            fd = h;
            break;
        }
        if (fd < 0) { ::close(watch); return fail("Plane change refused"); }
        if (!makeBuffer(fd, buf[1], bw, bh)) logLine("second buffer failed: no Flip");
        {
            std::ostringstream o;
            o << "crtc " << T.crtc << ", plane " << T.plane << " zpos " << T.zpos << ", primary " << T.primary
              << ", app fd " << fd << ", buffers " << bw << "x" << bh;
            logLine(o.str());
        }

        ScreenReader reader;
        reader.fd = watch;
        reader.primary = T.primary;
        std::vector<uint32_t> canvasPx((size_t)maxW_ * (size_t)maxH_), under, shot;
        std::vector<uint8_t> mask;
        int front = 0, frames = 0, lost = 0, fails = 0, hides = 0, masks = 0;
        double drawMs = 0, maskMs = 0;
        bool planeOn = false, readerOk = true, offsetKnown = false, maskOn = false, maskWarned = false;
        int ox = kGuessTabX, oy = kGuessTabY, curPage = -1, lastPageIdx = -1, goodChecks = 0;
        uint32_t lastSearchFb = 0, lastMaskFb = 0, lastMaskSig = 0;
        bool maskStale = true;        // rebuild the see-through mask at the next chance (shown again, another page)
        Rect shown{}, maskRect{};
        auto lastCheck = t0 - std::chrono::seconds(1), lastSearch = t0 - std::chrono::seconds(10);
        auto lastStats = t0, lastMask = t0 - std::chrono::seconds(1);
        auto next = t0;
        std::string endReason = "turned off";
        bool markerVisible = false;   // the page check's verdict

        auto hide = [&]() {
            if (planeOn && !clearPlane(fd, T.plane)) { logLine(stamp() + "hide SETPLANE: " + err()); ++fails; }
            planeOn = false;
        };

        setStatus("Looking for the page");
        while (alive_)
        {
            const Settings s = settings_();
            if (!s.active) break;
            const double t = since();
            if (s.timeLimit > 0 && t >= s.timeLimit) { endReason = "time limit"; break; }
            if (exists(folder() + "/" + name_ + "-off")) { endReason = "kill file"; break; }
            const auto now = std::chrono::steady_clock::now();

            // Which of our pages is on screen? Ten times a second.
            const Mapped* m = nullptr;
            if (now - lastCheck >= std::chrono::milliseconds(100) && (s.pageCheck || s.seeThrough))
            {
                lastCheck = now;
                m = readerOk ? reader.current() : nullptr;
                if (!reader.note.empty()) { logLine(stamp() + reader.note); reader.note.clear(); }
                if (!m && !reader.error.empty() && readerOk)
                {
                    readerOk = false;
                    logLine(stamp() + "cannot read the screen: " + reader.error + " (page check and see-through off)");
                }
                if (m && s.pageCheck)
                {
                    auto live = [m](int x, int y) { return pixel(*m, x, y); };
                    int found = -1;
                    // The known (or, until found, the usual) place first: a few pixels per page.
                    for (size_t i = 0; i < pages_.size() && found < 0; ++i)
                        if (pageThere(live, pages_[i], ox, oy)) found = (int)i;
                    if (found >= 0 && !offsetKnown) { offsetKnown = true; logLine(stamp() + "page found at the usual place"); }
                    if (found < 0 && !offsetKnown && m->fb != lastSearchFb && now - lastSearch >= std::chrono::seconds(2))
                    {
                        const auto s0 = std::chrono::steady_clock::now();
                        copyRect(*m, Rect{0, 0, kScreenW, kScreenH}, shot);
                        auto copied = [&shot](int x, int y) { return shot[(size_t)x * kScreenH + (size_t)y]; };
                        std::string note;
                        int tx = ox, ty = oy;
                        if (search(copied, tx, ty, note)) { ox = tx; oy = ty; offsetKnown = true; }
                        const double ms = std::chrono::duration<double, std::milli>(std::chrono::steady_clock::now() - s0).count();
                        char b[48]; std::snprintf(b, sizeof(b), " (search %.0f ms)", ms);
                        logLine(stamp() + note + b);
                        lastSearch = std::chrono::steady_clock::now();
                        lastSearchFb = m->fb;
                        if (offsetKnown)
                            for (size_t i = 0; i < pages_.size() && found < 0; ++i)
                                if (pageThere(live, pages_[i], ox, oy)) found = (int)i;
                    }
                    if (found < 0)
                    {
                        goodChecks = 0;
                        if (markerVisible) { markerVisible = false; ++hides; logLine(stamp() + "hidden"); }
                    }
                    else
                    {
                        if (markerVisible && found != curPage) { maskStale = true; logLine(stamp() + "page " + std::to_string(pages_[(size_t)found].page)); }
                        if (!markerVisible && ++goodChecks >= 2)
                        {
                            markerVisible = true;
                            maskStale = true;
                            logLine(stamp() + "showing on page " + std::to_string(pages_[(size_t)found].page));
                        }
                        curPage = found;
                        lastPageIdx = found;
                    }
                }
            }
            const bool checking = s.pageCheck && readerOk;
            if (!checking && curPage < 0) curPage = lastPageIdx;
            bool visible = checking ? markerVisible : true;

            // Where the picture goes.
            Rect g;
            if (s.manual || curPage < 0) g = s.manualRect;
            else { const Rect& a = pages_[(size_t)curPage].area; g = Rect{a.x + ox, a.y + oy, a.w, a.h}; }
            g.w = std::max(16, std::min(maxW_, g.w));
            g.h = std::max(16, std::min(maxH_, g.h));
            g.x = std::max(0, std::min(kScreenW - g.w, g.x));
            g.y = std::max(0, std::min(kScreenH - g.h, g.y));
            if (!s.manual && curPage < 0 && s.manualRect.w == 0) visible = false;   // nowhere to draw yet
            page_ = visible && curPage >= 0 ? pages_[(size_t)curPage].page : -1;

            if (visible)
            {
                // The plane may have been taken by someone else while we were hidden.
                if (!planeOn)
                {
                    drm_mode_get_plane gp;
                    if (getPlane(watch, T.plane, gp) && gp.fb_id != 0 && gp.fb_id != buf[0].fb && gp.fb_id != buf[1].fb)
                    {
                        const Target N = findTarget(watch, 0);
                        if (!N.error.empty()) { setStatus("No free plane"); visible = false; }
                        else { logLine(stamp() + "plane " + std::to_string(T.plane) + " taken; using " + std::to_string(N.plane)); T.plane = N.plane; T.zpos = N.zpos; }
                    }
                }
            }

            if (visible)
            {
                // See-through: where the app's picture under ours is not its plain background, leave ours clear.
                if (s.seeThrough && readerOk)
                {
                    if (!m) m = reader.current();
                    // The app also redraws inside the buffer on screen, so a new buffer is not the only sign of a
                    // change: a coarse sample of the area (every 8th pixel each way) catches the rest. Without it a
                    // mask taken while the last page was still there (AcidScope PLAY -> OSC) stayed as dark holes.
                    uint32_t sig = 0;
                    if (m && now - lastMask >= std::chrono::milliseconds(100))
                    {
                        sig = 2166136261u;
                        for (int x = g.x; x < g.x + g.w; x += 8)
                            for (int y = g.y; y < g.y + g.h; y += 8) sig = (sig ^ pixel(*m, x, y)) * 16777619u;
                    }
                    if (m && now - lastMask >= std::chrono::milliseconds(100)
                        && (maskStale || m->fb != lastMaskFb || g != maskRect || sig != lastMaskSig))
                    {
                        const auto m0 = std::chrono::steady_clock::now();
                        copyRect(*m, g, under);
                        // The plain background: the commonest colour among a sample of the pixels.
                        std::vector<uint32_t> sample;
                        for (size_t i = 0; i < under.size(); i += 61) sample.push_back(under[i]);
                        std::sort(sample.begin(), sample.end());
                        uint32_t bg = sample.empty() ? 0 : sample[0];
                        size_t best = 0;
                        for (size_t i = 0; i < sample.size();)
                        {
                            size_t j = i;
                            while (j < sample.size() && sample[j] == sample[i]) ++j;
                            if (j - i > best) { best = j - i; bg = sample[i]; }
                            i = j;
                        }
                        mask.resize(under.size());
                        size_t foreign = 0;
                        for (size_t i = 0; i < under.size(); ++i) foreign += (mask[i] = near(under[i], bg, 10) ? 0 : 1);
                        maskOn = foreign * 2 < under.size();   // mostly not plain: something else is under us
                        if (!maskOn && !maskWarned) { maskWarned = true; logLine(stamp() + "see-through: the area under the picture is not plain; ignored"); }
                        lastMaskFb = m->fb; lastMaskSig = sig; maskRect = g; lastMask = now; ++masks; maskStale = false;
                        maskMs += std::chrono::duration<double, std::milli>(std::chrono::steady_clock::now() - m0).count();
                    }
                }
                else maskOn = false;

                const auto d0 = std::chrono::steady_clock::now();
                Canvas cv{canvasPx.data(), g.w, g.h};
                draw_(cv, curPage >= 0 && !s.manual ? pages_[(size_t)curPage].page : -1);
                if (maskOn && maskRect == g)
                    for (size_t i = 0; i < mask.size() && i < (size_t)g.w * (size_t)g.h; ++i)
                        if (mask[i]) canvasPx[i] = 0;
                const bool flip = s.flip && buf[1].fb != 0;
                const int target = flip ? 1 - front : front;
                Buffer& b = buf[target];
                for (int x = 0; x < g.w; ++x)
                    std::memcpy(b.map + (size_t)(g.w - 1 - x) * b.pitch, &canvasPx[(size_t)x * (size_t)g.h], (size_t)g.h * 4);
                drawMs += std::chrono::duration<double, std::milli>(std::chrono::steady_clock::now() - d0).count();

                drm_mode_get_plane gp;
                if (flip || g != shown || !planeOn)
                {
                    if (setPlane(fd, T, b.fb, g)) { front = target; shown = g; planeOn = true; }
                    else { ++fails; logLine(stamp() + "SETPLANE: " + err()); }
                }
                else if (getPlane(watch, T.plane, gp) && gp.fb_id != buf[front].fb)
                {
                    ++lost;
                    logLine(stamp() + "plane lost (fb now " + std::to_string(gp.fb_id) + ")");
                    if (!setPlane(fd, T, buf[front].fb, g)) ++fails;
                }
                ++frames;
            }
            else if (planeOn) hide();
            showing_ = visible;

            const double secs = std::chrono::duration<double>(now - lastStats).count();
            if (secs >= 1.0)
            {
                char line[64];
                std::snprintf(line, sizeof(line), "%s %ds", visible ? "Showing" : (s.pageCheck ? "Waiting" : "Off"), (int)t);
                setStatus(line);
                if (visible)
                {
                    std::snprintf(line, sizeof(line), "%.0ffps %.1fms%s P%d", frames / secs, drawMs / std::max(1, frames),
                                  s.flip ? " Flip" : "", page_.load());
                    setInfo(line);
                }
                if (s.statsEvery > 0 && visible && (int)t % s.statsEvery == 0)
                {
                    std::ostringstream o;
                    o << "t=" << (int)t << " " << (int)std::lround(frames / secs) << " fps, draw " << drawMs / std::max(1, frames)
                      << " ms, " << g.w << "x" << g.h << " at " << g.x << "," << g.y << ", page " << page_.load()
                      << ", see-through " << (maskOn ? "on" : "off") << " (" << masks << " updates, "
                      << (masks ? maskMs / masks : 0.0) << " ms each), lost " << lost << ", fails " << fails;
                    logLine(o.str());
                }
                frames = 0; drawMs = 0; masks = 0; maskMs = 0;
                lastStats = now;
            }

            const int fps = std::max(5, std::min(60, s.fps));
            next += std::chrono::microseconds(1000000 / fps);
            if (!visible) next = std::max(next, std::chrono::steady_clock::now() + std::chrono::milliseconds(100));
            const auto after = std::chrono::steady_clock::now();
            if (next > after) std::this_thread::sleep_until(next);
            else next = after;
        }
        if (!alive_) endReason = "plugin removed";

        page_ = -1;
        showing_ = false;
        clearPlane(fd, T.plane);
        freeBuffer(fd, buf[0]);
        freeBuffer(fd, buf[1]);
        drm_mode_get_plane gp;
        const bool clear = getPlane(watch, T.plane, gp) && gp.fb_id == 0;
        reader.releaseAll();
        ::close(watch);
        std::ostringstream o;
        o << "ended: " << endReason << ", plane cleared " << (clear ? "yes" : "NO") << ", lost " << lost << ", fails " << fails
          << ", hides " << hides;
        logLine(o.str());
        setStatus(clear ? "Off (" + endReason + ")" : "Off - plane NOT clear");
        if (alive_ && ended_) ended_(endReason);
        return true;
    }
#endif

    std::string name_;
    uint8_t byte_;
    std::vector<PageSpec> pages_;
    int maxW_, maxH_;
    DrawFn draw_;
    SettingsFn settings_;
    EndFn ended_;
    std::thread worker_;
    std::atomic<bool> alive_{false};
    std::atomic<int> page_{-1};
    std::atomic<bool> showing_{false};
    mutable std::mutex textMutex_;
    std::string status_, info_;
    std::atomic<int> textVersion_{0};
};

} // namespace ovl
