// mpc_banks.h - preset banks for MPC plugins: browse, load, save, rename, new bank, delete, with an on-screen keyboard.
//
// 1.5: stepLoaded() steps to the previous or next program of the bank that is loaded, for buttons of the plugin's own
//      (AlphaBox's LCD arrows), from any page.
// 1.4: SAVE with a user bank picked and no program renames the bank.
// 1.3: the keyboard shows capitals while SHIFT is on (SHIFT lit) and lower case while it is off.
// 1.2.1: the Q-Links step once per 1/25 of their range (setScrollStep), and show the bank or program they pick.
// 1.2: Q-Links: Bank Scroll (bank 1's first knob) browses the banks, Bank Prog Scroll (its second) steps through programs.
// 1.1: DELETE BANK, and a confirm screen ("Are you sure? This can't be undone.") before anything is deleted.
//
// Use it in a plugin (see plugins/BankTest and docs/presets.md "Banks"):
//
//     #include "mpc_banks.h"
//     class MySynth : public mpc::Plugin {
//         mpc::Banks banks_;
//     public:
//         MySynth() : Plugin(makeInfo()) {
//             ...addParam() the synth's own parameters...
//             banks_.addParams(*this);      // appends the BANKS page's parameters (after the synth's own)
//             banks_.start();               // reads the banks, starts the worker thread
//         }
//         ~MySynth() override { banks_.stop(); }
//         void parameterChanged(int i, float v) override { if (banks_.parameterChanged(i, v)) return; ... }
//         bool formatValue(int i, float v, std::string& out) override { return banks_.formatValue(i, out); }
//         void saveExtraState(std::vector<uint8_t>& out) override { banks_.appendState(out); }
//         void loadExtraState(const uint8_t* d, size_t n) override { banks_.readState(d, n); }
//     };
//
// and a page {"name": "BANKS", "banks": true} in ui.json (tools/gen_ui.py draws it).
//
// Banks are text files, one program per line: "<slot 1-128>\t<name>\t<id>=<plain value> <id>=<value> ...". Values are by
// parameter id, so a bank still loads after parameters are added (a missing one gets its default; an unknown one is skipped).
//   * built-in: the plugin's addProgram() programs, as one read-only bank (addBuiltinBank); loading one sets only the
//               values its program lists, like the MPC's preset menu
//   * factory:  <plugin folder>/Content/Banks/*.txt, read-only (ship them in the project's Content/Banks/)
//   * user:     <drive>/Plugin Banks/<plugin name>/*.txt, written by SAVE / SAVE NEW / NEW BANK / DELETE. Outside the plugin
//               folder, so installing a new version of the plugin keeps them. (Off the MPC, or when the plugin folder is not in
//               a "VST2 Plugins" folder: <plugin folder>/User Banks.)
//
// Readout text is cut at 32 characters (the framework's limit for value text), so messages stay short.
//
// Threads: parameterChanged() only queues; a worker thread (10 ms) does the files, loads programs and tells the host. Nothing
// here runs in process(). The page's parameters are stateless (not in the project) and not automatable where the plugin drives
// them; the project keeps the bank and program it was on (appendState / readState).
//
// Licence: MIT, part of the MPC Plugin SDK. Written for the SDK; the ideas (a tile browser, a drawn naming keyboard, readouts
// whose value is a counter) follow Profit-08 and Mono-101 by sd88me, but no code is taken from them.

#ifndef MPC_BANKS_H
#define MPC_BANKS_H

#include "mpc_plugin.h"
#include "mpc_resources.h"

#include <algorithm>
#include <atomic>
#include <chrono>
#include <cmath>
#include <cstdio>
#include <cstdlib>
#include <cstring>
#include <filesystem>
#include <functional>
#include <mutex>
#include <string>
#include <thread>
#include <vector>

namespace mpc {

class Banks
{
public:
    static constexpr int kSlots = 128;      // programs in a bank
    static constexpr int kBankRows = 8;     // bank tiles on the page
    static constexpr int kProgRows = 16;    // program tiles on the page (two columns of 8)
    static constexpr int kNameMax = 24;
    // The keyboard: character keys in this order, then the specials. Must match BANK_KEYS in tools/gen_ui.py.
    static const char* keyChars() { return "1234567890QWERTYUIOPASDFGHJKL-ZXCVBNM._"; }
    static int numChars() { return (int)std::strlen(keyChars()); }
    enum Special { kSpace = 0, kDelete, kShift, kCancel, kOk, kNumSpecial };
    static int numKeys() { return numChars() + kNumSpecial; }

    // The page's parameters, in the order they are appended (ids are permanent).
    enum Role {
        rKbOpen, rKey, rBankRow, rProgRow,
        rBankUp, rBankDown, rProgUp, rProgDown, rPrev, rNext, rRandom, rSave, rSaveNew, rNewBank, rDelete,
        rTBank, rTProg, rTStatus, rTBankPage, rTProgPage, rTTyped, rTShift, rTMode,
        rTBank1, rTProg1 = rTBank1 + kBankRows,
        rDeleteBank = rTProg1 + kProgRows, rYes, rNo, rTConfirm, rTConfirmName,   // 1.1: DELETE BANK and the confirm screen
        rBankScroll, rProgScroll,                                                  // 1.2: the Q-Links scroll banks and programs
        rNumRoles
    };
    // What covers the page: Bank Overlay's choices (the skin shows one layer for each).
    enum Overlay { kNoOverlay, kKeyboardOverlay, kKeyboardLowerOverlay, kConfirmOverlay };   // 1.3: two keyboards

    Banks() = default;
    Banks(const Banks&) = delete;
    Banks& operator=(const Banks&) = delete;
    ~Banks() { stop(); }

    // ---- setup (constructor) ------------------------------------------------------------------------------------------------
    // Append the page's parameters. Call after the synth's own parameters; parameters added later still go in presets.
    void addParams(Plugin& p)
    {
        p_ = &p;
        auto add = [&](Param pr, bool automatable) {
            pr.automatable = automatable;
            pr.stateless = true;
            const int i = p.addParam(pr);
            if (first_ < 0) first_ = i;
            return i;
        };
        add(choiceParam("bk_kbopen", "Bank Overlay", {"None", "Keyboard", "Keyboard lower", "Confirm"}, 0), false);
        add(intParam("bk_key", "Bank Key", 0, numKeys(), 0), true);
        add(intParam("bk_bankrow", "Bank Row", 0, kBankRows, kBankRows), true);
        add(intParam("bk_progrow", "Bank Prog Row", 0, kProgRows, kProgRows), true);
        const char* buttons[][2] = {{"bk_bankup", "Bank List Up"}, {"bk_bankdown", "Bank List Down"}, {"bk_progup", "Bank Progs Up"},
                                    {"bk_progdown", "Bank Progs Down"}, {"bk_prev", "Bank Prev"}, {"bk_next", "Bank Next"},
                                    {"bk_random", "Bank Random"}, {"bk_save", "Bank Save"}, {"bk_savenew", "Bank Save New"},
                                    {"bk_newbank", "Bank New"}, {"bk_delete", "Bank Delete"}};
        for (auto& b : buttons) add(boolParam(b[0], b[1], false), true);
        const char* texts[][2] = {{"bk_tbank", "Bank Name"}, {"bk_tprog", "Bank Program"}, {"bk_tstatus", "Bank Status"},
                                  {"bk_tbankpage", "Bank Page"}, {"bk_tprogpage", "Bank Prog Page"}, {"bk_ttyped", "Bank Typed"},
                                  {"bk_tshift", "Bank Shift"}, {"bk_tmode", "Bank Mode"}};
        for (auto& t : texts) add(intParam(t[0], t[1], 0, 999, 0), false);
        for (int r = 0; r < kBankRows; ++r) {
            const std::string id = "bk_tb" + std::to_string(r + 1), name = "Bank Tile " + std::to_string(r + 1);
            add(intParam(id.c_str(), name.c_str(), 0, 999, 0), false);
        }
        for (int r = 0; r < kProgRows; ++r) {
            const std::string id = "bk_tp" + std::to_string(r + 1), name = "Bank Prog " + std::to_string(r + 1);
            add(intParam(id.c_str(), name.c_str(), 0, 999, 0), false);
        }
        add(boolParam("bk_deletebank", "Bank Delete Bank", false), true);
        add(boolParam("bk_yes", "Bank Confirm Yes", false), true);
        add(boolParam("bk_no", "Bank Confirm No", false), true);
        add(intParam("bk_tconfirm", "Bank Confirm", 0, 999, 0), false);
        add(intParam("bk_tconfirmname", "Bank Confirm Name", 0, 999, 0), false);
        add(floatParam("bk_bankscroll", "Bank Scroll", 0.0f, 1.0f, 0.5f), true);    // 1.2.1: a continuous knob (was 0-99)
        add(floatParam("bk_progscroll", "Bank Prog Scroll", 0.0f, 1.0f, 0.5f), true);
    }

    // Optional: show the plugin's addProgram() programs as a read-only bank, first in the list. Call before start().
    void addBuiltinBank(const char* name = "Built-in") { builtinName_ = name; }

    // Optional: leave a parameter out of presets (e.g. a quality switch). Call before start().
    void exclude(int index) { excluded_.push_back(index); }
    // A name the plugin had before (a rename): the first time the new user bank folder is missing, the old one
    // (<drive>/Plugin Banks/<old name>) is copied to it, so the user's banks come along. The old folder is kept.
    void addOldName(const char* name) { oldNames_.push_back(name); }

    // Optional: how far a Q-Link turns for one bank or program, as a part of the knob's range (default 0.04 = 1/25).
    // Larger is less sensitive.
    void setScrollStep(float part) { scrollStep_ = clamp(part, 0.005f, 0.5f); }

    // Read the banks and start the worker. Call at the end of the constructor, after every addParam().
    void start()
    {
        if (!p_ || running_) return;
        n_ = p_->numParams();
        for (int i = 0; i < n_; ++i) defaults_.push_back(p_->param(i).def);
        setupFolders();
        {
            std::lock_guard<std::mutex> g(mu_);
            scan();
            status_ = banks_.empty() ? "No banks yet: try SAVE NEW" : "";
            refreshTexts();
        }
        ignoreUntil_.store(nowMs() + 1000);
        running_ = true;
        worker_ = std::thread([this] { while (running_) { std::this_thread::sleep_for(std::chrono::milliseconds(10)); tick(); } });
    }

    // Stop the worker. Call in the plugin's destructor (before the plugin's own members go away).
    void stop()
    {
        if (!running_) return;
        running_ = false;
        if (worker_.joinable()) worker_.join();
    }

    // ---- forwarding (the plugin's overrides) --------------------------------------------------------------------------------
    // True when i is one of the page's parameters (the plugin then has nothing to do).
    bool parameterChanged(int i, float plain)
    {
        if (!isOurs(i)) return false;
        if (t_pushing() == i) return true;
        const int r = i - first_;
        std::lock_guard<std::mutex> g(qmu_);
        if ((r >= rBankUp && r <= rDelete) || r == rDeleteBank || r == rYes || r == rNo) { if (plain >= 0.5f) queue_.push_back(r); }
        else if (r == rKey) { const int k = (int)std::lround(plain); if (k > 0) queue_.push_back(1000 + k); }
        else if (r == rBankScroll) queue_.push_back(kBankScrollEvent + (int)std::lround(clamp(plain, 0.0f, 1.0f) * kScrollRes));
        else if (r == rProgScroll) queue_.push_back(kProgScrollEvent + (int)std::lround(clamp(plain, 0.0f, 1.0f) * kScrollRes));
        else if (r == rBankRow) { const int k = (int)std::lround(plain); if (k < kBankRows) queue_.push_back(2000 + k); }
        else if (r == rProgRow) { const int k = (int)std::lround(plain); if (k < kProgRows) queue_.push_back(3000 + k); }
        return true;
    }

    // The readouts' text. Returns false for parameters that are not the page's.
    bool formatValue(int i, std::string& out)
    {
        if (!isOurs(i)) return false;
        const int r = i - first_;
        std::lock_guard<std::mutex> g(tmu_);
        if (isText(r)) { out = text_[(size_t)r]; return true; }
        if (r == rBankScroll) { out = text_[(size_t)rTBank]; return true; }   // the Q-Link shows what it picks
        if (r == rProgScroll) { out = text_[(size_t)rTProg]; return true; }
        out = "";
        return true;
    }

    // The bank and program the project is on, as a line at the end of the plugin's extra state.
    void appendState(std::vector<uint8_t>& out)
    {
        std::string s;
        {
            std::lock_guard<std::mutex> g(mu_);
            if (loadedBank_ >= 0 && loadedBank_ < (int)banks_.size())
                s = "MPCBANKS1\t" + banks_[(size_t)loadedBank_].name + "\t" + std::to_string(loadedSlot_ + 1) + "\n";
        }
        out.insert(out.end(), s.begin(), s.end());
    }

    void readState(const uint8_t* data, size_t size)
    {
        const std::string s(reinterpret_cast<const char*>(data), size);
        const size_t at = s.rfind("MPCBANKS1\t");
        ignoreUntil_.store(nowMs() + 1000);
        { std::lock_guard<std::mutex> g(qmu_); queue_.clear(); }
        std::lock_guard<std::mutex> g(mu_);
        kbOpen_ = false;
        confirm_ = kNoConfirm;
        if (at != std::string::npos) {
            const size_t t2 = s.find('\t', at + 10), nl = s.find('\n', at);
            if (t2 != std::string::npos) {
                const std::string name = s.substr(at + 10, t2 - at - 10);
                const int slot = std::atoi(s.c_str() + t2 + 1) - 1;
                for (int b = 0; b < (int)banks_.size(); ++b)
                    if (banks_[(size_t)b].name == name && slot >= 0 && slot < kSlots) {
                        loadedBank_ = browse_ = b; loadedSlot_ = sel_ = slot;
                        bankPage_ = b / kBankRows; progPage_ = slot / kProgRows;
                    }
            }
            (void)nl;
        }
        dirty_ = true;
    }

    int firstParam() const { return first_; }

    // 1.5: step to the previous (dir < 0) or next program of the bank that is loaded, as PREV / NEXT do on the BANKS
    // page but in the loaded bank even when another one is being browsed. Any thread; only queues. resetParam: a
    // momentary button parameter of the plugin's own that the worker puts back to 0 afterwards (-1: none).
    // builtinSlot: the program to step from when no bank program is loaded (the plugin's currentProgram(), picked
    // from the MPC's own preset menu), in the built-in bank.
    void stepLoaded(int dir, int resetParam = -1, int builtinSlot = 0)
    {
        stepReset_[dir > 0 ? 1 : 0].store(resetParam);
        stepBuiltin_.store(builtinSlot);
        std::lock_guard<std::mutex> g(qmu_);
        queue_.push_back(kStepLoadedEvent + (dir > 0 ? 1 : 0));
    }

    // The program the plugin is on, for a display of its own (a screen overlay): the bank's name, the slot (1-128) and
    // the program's name. Any thread; never waits. Returns 1 with them, 0 when no program is loaded, -1 while the
    // banks are busy (try again on the next frame).
    int loadedProgram(std::string& bank, int& slot, std::string& name)
    {
        std::unique_lock<std::mutex> g(mu_, std::try_to_lock);
        if (!g.owns_lock()) return -1;
        if (loadedBank_ < 0 || loadedBank_ >= (int)banks_.size() || loadedSlot_ < 0 || loadedSlot_ >= kSlots) return 0;
        const Prog& pr = banks_[(size_t)loadedBank_].progs[(size_t)loadedSlot_];
        if (!pr.used) return 0;
        bank = banks_[(size_t)loadedBank_].name; slot = loadedSlot_ + 1; name = pr.name;
        return 1;
    }

private:
    struct Prog { bool used = false; std::string name; std::vector<float> values; };
    struct Bank { std::string name, path; bool readOnly = false; std::vector<Prog> progs; };
    enum KbMode { kbSave, kbSaveNew, kbNewBank, kbRenameBank };

    static long long nowMs()
    {
        return std::chrono::duration_cast<std::chrono::milliseconds>(std::chrono::steady_clock::now().time_since_epoch()).count();
    }
    static int& t_pushing() { static thread_local int v = -1; return v; }
    bool isOurs(int i) const { return first_ >= 0 && i >= first_ && i < first_ + rNumRoles; }
    static bool isText(int r) { return (r >= rTBank && r < rDeleteBank) || r == rTConfirm || r == rTConfirmName; }
    int idx(int role) const { return first_ + role; }
    bool inPreset(int i) const
    {
        if (isOurs(i) || !p_->param(i).automatable || p_->param(i).stateless) return false;
        return std::find(excluded_.begin(), excluded_.end(), i) == excluded_.end();
    }

    // ---- folders and files -------------------------------------------------------------------------------------------------
    void setupFolders()
    {
        namespace fs = std::filesystem;
        const std::string folder = pluginFolder();
        factoryDir_ = contentPath("Banks");
        std::string parent = folder.empty() ? std::string() : fs::path(folder).parent_path().generic_string();
        if (!parent.empty() && fs::path(parent).filename().string() == "VST2 Plugins")
        {
            const std::string root = fs::path(parent).parent_path().generic_string() + "/Plugin Banks/";
            userDir_ = root + safeName(std::string(p_->info().name));
            std::error_code ec;
            for (const std::string& old : oldNames_)
            {
                const std::string from = root + safeName(old);
                if (fs::exists(userDir_, ec) || !fs::is_directory(from, ec)) continue;
                fs::create_directories(userDir_, ec);
                fs::copy(from, userDir_, fs::copy_options::recursive | fs::copy_options::skip_existing, ec);
                break;
            }
        }
        else
            userDir_ = (folder.empty() ? std::string(".") : folder) + "/User Banks";
    }

    static std::string safeName(const std::string& in)
    {
        std::string s;
        for (char c : in) s += (std::strchr("\\/:*?\"<>|\t\r\n", c) || (unsigned char)c < 32) ? '_' : c;
        while (!s.empty() && (s[0] == '.' || s[0] == ' ')) s.erase(0, 1);
        while (!s.empty() && (s.back() == '.' || s.back() == ' ')) s.pop_back();
        return s.empty() ? std::string("Bank") : s;
    }

    static std::vector<std::string> listBanks(const std::string& dir)
    {
        namespace fs = std::filesystem;
        std::vector<std::string> out;
        std::error_code ec;
        if (!fs::is_directory(dir, ec)) return out;
        for (fs::directory_iterator it(dir, ec), end; !ec && it != end; it.increment(ec)) {
            const fs::path& f = it->path();
            std::string ext = f.extension().string();
            for (char& c : ext) c = (char)std::tolower((unsigned char)c);
            const std::string stem = f.stem().string();
            if (ext == ".txt" && !stem.empty() && stem[0] != '.' && it->is_regular_file(ec)) out.push_back(f.generic_string());
        }
        std::sort(out.begin(), out.end(), [](const std::string& a, const std::string& b) {
            std::string x = a, y = b;
            for (char& c : x) c = (char)std::tolower((unsigned char)c);
            for (char& c : y) c = (char)std::tolower((unsigned char)c);
            return x < y;
        });
        return out;
    }

    void scan() // mu_ held
    {
        banks_.clear();
        if (!builtinName_.empty() && !p_->programList().empty()) {
            Bank b; b.name = builtinName_; b.readOnly = true; b.progs.resize(kSlots);
            const auto& list = p_->programList();
            for (int s = 0; s < (int)list.size() && s < kSlots; ++s) {
                Prog& pr = b.progs[(size_t)s];
                // a built-in program sets only the values it lists (as the MPC's own preset menu does); NAN = leave as is
                pr.used = true; pr.name = list[(size_t)s].name; pr.values.assign((size_t)n_, NAN);
                for (int i = 0; i < n_ && i < (int)list[(size_t)s].plainValues.size(); ++i) pr.values[(size_t)i] = list[(size_t)s].plainValues[(size_t)i];
            }
            banks_.push_back(std::move(b));
        }
        for (const std::string& f : listBanks(factoryDir_)) banks_.push_back(readBank(f, true));
        for (const std::string& f : listBanks(userDir_)) banks_.push_back(readBank(f, false));
    }

    Bank readBank(const std::string& path, bool readOnly)
    {
        Bank b;
        b.path = path; b.readOnly = readOnly; b.progs.resize(kSlots);
        b.name = std::filesystem::path(path).stem().string();
        std::FILE* f = std::fopen(path.c_str(), "rb");
        if (!f) return b;
        std::string line;
        int c;
        auto flush = [&]() {
            if (!line.empty() && line.back() == '\r') line.pop_back();
            const size_t t1 = line.find('\t'), t2 = t1 == std::string::npos ? t1 : line.find('\t', t1 + 1);
            const int slot = std::atoi(line.c_str()) - 1;
            if (line.empty() || line[0] == '#' || t2 == std::string::npos || slot < 0 || slot >= kSlots) { line.clear(); return; }
            Prog& pr = b.progs[(size_t)slot];
            pr.used = true;
            pr.name = line.substr(t1 + 1, std::min<size_t>(t2 - t1 - 1, kNameMax));
            pr.values = defaults_;
            parseValues(line.substr(t2 + 1), pr.values);
            line.clear();
        };
        while ((c = std::fgetc(f)) != EOF) { if (c == '\n') flush(); else line += (char)c; }
        flush();
        std::fclose(f);
        return b;
    }

    void parseValues(const std::string& text, std::vector<float>& v)
    {
        size_t pos = 0;
        while (pos < text.size()) {
            size_t end = text.find(' ', pos);
            if (end == std::string::npos) end = text.size();
            const std::string tok = text.substr(pos, end - pos);
            pos = end + 1;
            const size_t eq = tok.find('=');
            if (eq == std::string::npos) continue;
            const std::string id = tok.substr(0, eq);
            for (int i = 0; i < n_; ++i)
                if (inPreset(i) && p_->param(i).id == id) {
                    const Param& pr = p_->param(i);
                    float x = (float)std::atof(tok.c_str() + eq + 1);
                    if (!std::isfinite(x)) x = pr.def;
                    v[(size_t)i] = std::min(std::max(x, std::min(pr.min, pr.max)), std::max(pr.min, pr.max));
                    break;
                }
        }
    }

    bool writeBank(const Bank& b) // mu_ held
    {
        namespace fs = std::filesystem;
        std::error_code ec;
        fs::create_directories(fs::path(b.path).parent_path(), ec);
        const std::string tmp = b.path + ".tmp";
        std::FILE* f = std::fopen(tmp.c_str(), "wb");
        if (!f) return false;
        bool ok = std::fprintf(f, "# %s bank \"%s\": <slot>\\t<name>\\t<parameter id>=<value> ...\n", p_->info().name, b.name.c_str()) > 0;
        for (int s = 0; s < kSlots; ++s) {
            const Prog& pr = b.progs[(size_t)s];
            if (!pr.used) continue;
            ok = ok && std::fprintf(f, "%03d\t%s\t", s + 1, pr.name.c_str()) > 0;
            bool firstVal = true;
            for (int i = 0; i < n_; ++i) {
                if (!inPreset(i)) continue;
                ok = ok && std::fprintf(f, "%s%s=%.6g", firstVal ? "" : " ", p_->param(i).id.c_str(), (double)pr.values[(size_t)i]) > 0;
                firstVal = false;
            }
            ok = ok && std::fputc('\n', f) != EOF;
        }
        ok = (std::fclose(f) == 0) && ok;
        if (ok) {
            fs::remove(b.path, ec);           // Windows' rename does not replace
            fs::rename(tmp, b.path, ec);
            ok = !ec;
        }
        if (!ok) fs::remove(tmp, ec);
        return ok;
    }

    // ---- the worker --------------------------------------------------------------------------------------------------------
    void tick()
    {
        std::vector<int> q;
        {
            std::lock_guard<std::mutex> g(qmu_);
            q.swap(queue_);
        }
        const long long now = nowMs();
        std::vector<int> reset;   // momentary controls the MPC left on: put back
        std::vector<int> resetOwn;   // the plugin's own momentary buttons (stepLoaded), by parameter index
        std::vector<float> apply;
        {
            std::lock_guard<std::mutex> g(mu_);
            for (int e : q) {
                if (e >= kStepLoadedEvent && e < kStepLoadedEvent + 2) {   // 1.5: the plugin's own prev / next buttons
                    const int rp = stepReset_[e - kStepLoadedEvent].load();
                    if (rp >= 0) resetOwn.push_back(rp);
                    if (now < ignoreUntil_.load()) continue;
                    if (e == lastEvent_ && now - lastEventAt_ < 250) continue;   // one tap reported as two presses
                    lastEvent_ = e; lastEventAt_ = now;
                    stepInLoaded(e == kStepLoadedEvent ? -1 : 1, apply);
                    continue;
                }
                if (e < 1000) reset.push_back(e);
                else if (e < 2000) reset.push_back(rKey);
                if (now < ignoreUntil_.load()) continue;   // just after a state load or start: the host replaying values
                if (e >= kBankScrollEvent) { scroll(e, now, apply); continue; }   // a Q-Link: every move counts
                // The MPC can report one tap on a drawn button as two presses: the same event within 250 ms counts once.
                if (e == lastEvent_ && now - lastEventAt_ < 250) continue;
                lastEvent_ = e; lastEventAt_ = now;
                if (e < 1000) action(e, now, apply);
                else if (e < 2000) key(e - 1001);
                else if (e < 3000) pickBank(e - 2000);
                else pickProg(e - 3000, apply);
            }
            if (!q.empty()) dirty_ = true;
            if (dirty_) refreshTexts();
        }
        if (!apply.empty()) {
            for (int i = 0; i < n_; ++i)
                if (inPreset(i) && std::isfinite(apply[(size_t)i])) { p_->set(i, apply[(size_t)i]); p_->notifyHostParameterChanged(i); }
            wantDisplay_ = true;
        }
        for (int r : reset) push(r, 0.0f);
        for (int i : resetOwn) if (i >= 0 && i < n_) { p_->set(i, 0.0f); p_->notifyHostParameterChanged(i); }
        if (dirty_.exchange(false)) {
            push(rKbOpen, (float)overlay());
            push(rBankRow, (float)litBankRow());
            push(rProgRow, (float)litProgRow());
            // a knob near either end of its range goes back to the middle, so it can always turn both ways
            bool reBank = false, reProg = false;
            {
                std::lock_guard<std::mutex> g(mu_);
                for (int k = 0; k < 2; ++k)
                    if (std::fabs(scrollAt_[k] - 0.5f) > 0.3f) { scrollAt_[k] = 0.5f; (k == 0 ? reBank : reProg) = true; }
            }
            if (reBank) push(rBankScroll, 0.5f);
            if (reProg) push(rProgScroll, 0.5f);
            counter_ = (counter_ + 1) % 1000;
            for (int r = rTBank; r < rNumRoles; ++r) if (isText(r)) push(r, (float)counter_);
            wantDisplay_ = true;
        }
        if (wantDisplay_ && now - lastDisplay_ >= 100) { wantDisplay_ = false; lastDisplay_ = now; p_->requestDisplayUpdate(); }
    }

    void push(int role, float plain)
    {
        const int i = idx(role);
        t_pushing() = i;
        p_->set(i, plain);
        p_->notifyHostParameterChanged(i);
        t_pushing() = -1;
    }

    int overlay() { std::lock_guard<std::mutex> g(mu_); return kbOpen_ ? (shift_ ? kKeyboardOverlay : kKeyboardLowerOverlay) : confirm_ != kNoConfirm ? kConfirmOverlay : kNoOverlay; }
    int litBankRow() { std::lock_guard<std::mutex> g(mu_); const int r = browse_ - bankPage_ * kBankRows; return (browse_ >= 0 && r >= 0 && r < kBankRows) ? r : kBankRows; }
    int litProgRow() { std::lock_guard<std::mutex> g(mu_); const int r = sel_ - progPage_ * kProgRows; return (sel_ >= 0 && r >= 0 && r < kProgRows) ? r : kProgRows; }

    Bank* cur() { return (browse_ >= 0 && browse_ < (int)banks_.size()) ? &banks_[(size_t)browse_] : nullptr; }

    // (SAVE stores every preset parameter: a program saved from a built-in one has all its values)
    std::vector<float> snapshot() const
    {
        std::vector<float> v(defaults_);
        for (int i = 0; i < n_; ++i) if (inPreset(i)) v[(size_t)i] = p_->get(i);
        return v;
    }

    void load(int b, int s, std::vector<float>& apply) // mu_ held
    {
        const Prog& pr = banks_[(size_t)b].progs[(size_t)s];
        if (!pr.used) return;
        apply = pr.values;
        loadedBank_ = b; loadedSlot_ = s;
        status_ = "";
    }

    void pickBank(int row)
    {
        const int b = bankPage_ * kBankRows + row;
        if (b < 0 || b >= (int)banks_.size()) return;
        browse_ = b;
        sel_ = (b == loadedBank_) ? loadedSlot_ : -1;
        progPage_ = sel_ >= 0 ? sel_ / kProgRows : 0;
        status_ = "";
    }

    void pickProg(int row, std::vector<float>& apply)
    {
        if (!cur()) return;
        sel_ = progPage_ * kProgRows + row;
        status_ = "";
        load(browse_, sel_, apply);
    }

    // A Q-Link turn. Bank Scroll / Bank Prog Scroll are knobs whose position means nothing: each move is added up, and every
    // scrollStep() of the knob's range is one step, so a small turn moves one bank or program and does not overshoot. A turn
    // the other way starts afresh; so does one after a pause of a second. The step goes from whatever the page shows (a tap,
    // PREV / NEXT, a load), and the worker puts a knob back in the middle near either end of its range.
    // Bank Scroll browses the banks; Bank Prog Scroll steps through the bank's programs (skipping empty slots) and loads.
    void scroll(int e, long long now, std::vector<float>& apply) // mu_ held
    {
        const int k = e >= kProgScrollEvent ? 1 : 0;
        const float v = (float)(e - (k ? kProgScrollEvent : kBankScrollEvent)) / (float)kScrollRes;
        const float delta = v - scrollAt_[k];
        scrollAt_[k] = v;
        if (kbOpen_ || confirm_ != kNoConfirm || delta == 0.0f) return;
        float& acc = scrollAcc_[k];
        if ((acc > 0.0f && delta < 0.0f) || (acc < 0.0f && delta > 0.0f) || now - scrollTime_[k] > 1000) acc = 0.0f;
        scrollTime_[k] = now;
        acc += delta;
        const int steps = (int)((acc + (acc > 0.0f ? 1e-4f : -1e-4f)) / scrollStep_);   // towards zero; a turn of exactly one step counts
        if (steps == 0) return;
        acc -= (float)steps * scrollStep_;
        if (k == 0) {
            if (banks_.empty()) return;
            const int b = std::min(std::max((browse_ < 0 ? (steps > 0 ? -1 : 0) : browse_) + steps, 0), (int)banks_.size() - 1);
            if (b == browse_) return;
            browse_ = b;
            sel_ = (b == loadedBank_) ? loadedSlot_ : -1;
            bankPage_ = b / kBankRows;
            progPage_ = sel_ >= 0 ? sel_ / kProgRows : 0;
            status_ = "";
            return;
        }
        Bank* b = cur();
        if (!b) return;
        int s = sel_ < 0 ? (steps > 0 ? -1 : kSlots) : sel_, moved = 0;
        for (int i = s + (steps > 0 ? 1 : -1); i >= 0 && i < kSlots && moved < std::abs(steps); i += steps > 0 ? 1 : -1)
            if (b->progs[(size_t)i].used) { s = i; ++moved; }
        if (moved == 0 || s == sel_) return;
        sel_ = s;
        progPage_ = s / kProgRows;
        status_ = "";
        load(browse_, s, apply);
    }

    void step(int dir, std::vector<float>& apply)
    {
        Bank* b = cur();
        if (!b) return;
        int s = sel_ < 0 ? (dir > 0 ? -1 : 0) : sel_;
        for (int k = 0; k < kSlots; ++k) {
            s = (s + dir + kSlots) % kSlots;
            if (b->progs[(size_t)s].used) { sel_ = s; progPage_ = s / kProgRows; load(browse_, s, apply); return; }
        }
        status_ = "This bank is empty";
    }

    // 1.5: the bank that is loaded becomes the one browsed, then PREV / NEXT. Nothing loaded from a bank: the built-in
    // bank (first, when there is one) from the plugin's own program.
    void stepInLoaded(int dir, std::vector<float>& apply) // mu_ held
    {
        if (kbOpen_ || confirm_ != kNoConfirm) return;   // the keyboard or the confirm screen is waiting on the BANKS page
        if (loadedBank_ >= 0 && loadedBank_ < (int)banks_.size()) { browse_ = loadedBank_; sel_ = loadedSlot_; }
        else if (!builtinName_.empty() && !banks_.empty() && banks_[0].readOnly && banks_[0].name == builtinName_) {
            browse_ = 0;
            sel_ = std::min(std::max(stepBuiltin_.load(), 0), kSlots - 1);
        }
        else return;
        bankPage_ = browse_ / kBankRows;
        step(dir, apply);
    }

    void action(int r, long long now, std::vector<float>& apply)
    {
        if (kbOpen_) return;   // the keyboard covers the page
        if (confirm_ != kNoConfirm) {   // so does the confirm screen: only its two buttons work
            if (r == rYes) confirmed();
            else if (r == rNo) { confirm_ = kNoConfirm; status_ = "Nothing deleted"; }
            return;
        }
        const int pages = std::max(1, ((int)banks_.size() + kBankRows - 1) / kBankRows);
        switch (r) {
        case rBankUp: bankPage_ = (bankPage_ + pages - 1) % pages; break;
        case rBankDown: bankPage_ = (bankPage_ + 1) % pages; break;
        case rProgUp: progPage_ = (progPage_ + kSlots / kProgRows - 1) % (kSlots / kProgRows); break;
        case rProgDown: progPage_ = (progPage_ + 1) % (kSlots / kProgRows); break;
        case rPrev: step(-1, apply); break;
        case rNext: step(+1, apply); break;
        case rRandom: {
            std::vector<std::pair<int, int>> all;
            for (int b = 0; b < (int)banks_.size(); ++b)
                for (int s = 0; s < kSlots; ++s) if (banks_[(size_t)b].progs[(size_t)s].used) all.push_back({b, s});
            if (all.empty()) { status_ = "No programs yet"; break; }
            rng_ = rng_ * 1103515245u + 12345u + (unsigned)now;
            const auto pick = all[(size_t)((rng_ >> 8) % all.size())];
            browse_ = pick.first; sel_ = pick.second;
            bankPage_ = browse_ / kBankRows; progPage_ = sel_ / kProgRows;
            load(browse_, sel_, apply);
            break;
        }
        case rSave: {
            Bank* b = cur();
            if (!b) { status_ = "Pick a bank first, or SAVE NEW"; break; }
            if (b->readOnly) { status_ = "Read-only bank: use SAVE NEW"; break; }
            if (sel_ < 0) { openKeyboard(kbRenameBank, b->name, browse_, -1); break; }   // no program picked: rename the bank
            const Prog& pr = b->progs[(size_t)sel_];
            openKeyboard(kbSave, pr.used ? pr.name : loadedName(), browse_, sel_);
            break;
        }
        case rSaveNew: {
            int b = browse_;
            if (!cur() || cur()->readOnly) b = userBankForNew();
            const int s = b >= 0 ? firstFree(b) : 0;
            if (b >= 0 && s < 0) { status_ = "This bank is full: NEW BANK"; break; }
            openKeyboard(kbSaveNew, loadedName(), b, s < 0 ? 0 : s);
            break;
        }
        case rNewBank: {
            int n = 1;
            while (bankNamed("Bank " + std::to_string(n)) >= 0) ++n;
            openKeyboard(kbNewBank, "Bank " + std::to_string(n), -1, -1);
            break;
        }
        case rDelete: {
            Bank* b = cur();
            if (!b) { status_ = "Pick a program to delete"; break; }
            if (b->readOnly) { status_ = "Read-only: nothing to delete"; break; }
            if (sel_ < 0 || !b->progs[(size_t)sel_].used) { status_ = "Pick a program to delete"; break; }
            confirm_ = kConfirmProgram; confirmBank_ = browse_; confirmSlot_ = sel_;
            break;
        }
        case rDeleteBank: {
            Bank* b = cur();
            if (!b) { status_ = "Pick a bank to delete"; break; }
            if (b->readOnly) { status_ = "Read-only: can't delete it"; break; }
            confirm_ = kConfirmBank; confirmBank_ = browse_;
            break;
        }
        default: break;
        }
    }

    // CANCEL / DELETE on the confirm screen: DELETE does what DELETE or DELETE BANK asked about.
    void confirmed()
    {
        const Confirm what = confirm_;
        confirm_ = kNoConfirm;
        if (confirmBank_ < 0 || confirmBank_ >= (int)banks_.size() || banks_[(size_t)confirmBank_].readOnly) return;
        Bank& b = banks_[(size_t)confirmBank_];
        if (what == kConfirmProgram) {
            if (confirmSlot_ < 0 || !b.progs[(size_t)confirmSlot_].used) return;
            const std::string name = b.progs[(size_t)confirmSlot_].name;
            b.progs[(size_t)confirmSlot_] = Prog();
            if (loadedBank_ == confirmBank_ && loadedSlot_ == confirmSlot_) loadedBank_ = -1;
            status_ = writeBank(b) ? "Deleted " + name : "Could not write the bank file";
            return;
        }
        std::error_code ec;
        const std::string name = b.name;
        std::filesystem::remove(b.path, ec);
        if (ec) { status_ = "Could not delete the bank file"; return; }
        if (loadedBank_ == confirmBank_) loadedBank_ = -1; else if (loadedBank_ > confirmBank_) --loadedBank_;
        banks_.erase(banks_.begin() + confirmBank_);
        lastUser_ = -1;
        browse_ = banks_.empty() ? -1 : std::min(confirmBank_, (int)banks_.size() - 1);
        sel_ = -1;
        bankPage_ = std::max(0, browse_) / kBankRows;
        progPage_ = 0;
        status_ = "Deleted bank " + name;
    }

    std::string loadedName()
    {
        if (loadedBank_ >= 0 && loadedBank_ < (int)banks_.size() && banks_[(size_t)loadedBank_].progs[(size_t)loadedSlot_].used)
            return banks_[(size_t)loadedBank_].progs[(size_t)loadedSlot_].name;
        return "New Sound";
    }

    int bankNamed(const std::string& name) const
    {
        for (int b = 0; b < (int)banks_.size(); ++b) {
            std::string x = banks_[(size_t)b].name, y = name;
            for (char& c : x) c = (char)std::tolower((unsigned char)c);
            for (char& c : y) c = (char)std::tolower((unsigned char)c);
            if (x == y) return b;
        }
        return -1;
    }

    int firstFree(int b) const
    {
        for (int s = 0; s < kSlots; ++s) if (!banks_[(size_t)b].progs[(size_t)s].used) return s;
        return -1;
    }

    // SAVE NEW from a read-only bank: the user bank last saved to, else the first user bank with room; -1 = make "My Sounds".
    int userBankForNew() const
    {
        if (lastUser_ >= 0 && lastUser_ < (int)banks_.size() && !banks_[(size_t)lastUser_].readOnly && firstFree(lastUser_) >= 0) return lastUser_;
        for (int b = 0; b < (int)banks_.size(); ++b) if (!banks_[(size_t)b].readOnly && firstFree(b) >= 0) return b;
        return -1;
    }

    // ---- the keyboard ------------------------------------------------------------------------------------------------------
    void openKeyboard(KbMode mode, const std::string& name, int bank, int slot)
    {
        kbOpen_ = true; kbMode_ = mode; kbBank_ = bank; kbSlot_ = slot;
        typed_ = name.substr(0, kNameMax);
        shift_ = true;
        sound_ = snapshot();   // SAVE keeps the sound as it was when the button was pressed
        status_ = "";
    }

    void key(int k)
    {
        if (!kbOpen_ || k < 0 || k >= numKeys()) return;
        const int nc = numChars();
        if (k < nc) {
            if ((int)typed_.size() < kNameMax) {
                char c = keyChars()[k];
                if (!shift_ && c >= 'A' && c <= 'Z') c = (char)(c - 'A' + 'a');
                typed_ += c;
            }
            return;
        }
        switch (k - nc) {
        case kSpace: if ((int)typed_.size() < kNameMax && !typed_.empty()) typed_ += ' '; break;
        case kDelete: if (!typed_.empty()) typed_.pop_back(); break;
        case kShift: shift_ = !shift_; break;
        case kCancel: kbOpen_ = false; status_ = "Cancelled"; break;
        case kOk: finishKeyboard(); break;
        default: break;
        }
    }

    void finishKeyboard()
    {
        std::string name = typed_;
        while (!name.empty() && name.back() == ' ') name.pop_back();
        if (name.empty()) { status_ = "Type a name first"; return; }
        kbOpen_ = false;
        if (kbMode_ == kbRenameBank) { renameBank(kbBank_, safeName(name)); return; }
        if (kbMode_ == kbNewBank) {
            if (bankNamed(safeName(name)) >= 0) { status_ = "That bank name is taken"; return; }
            Bank b;
            b.name = safeName(name); b.path = userDir_ + "/" + b.name + ".txt"; b.progs.resize(kSlots);
            if (!writeBank(b)) { status_ = "Could not make the bank file"; return; }
            insertUserBank(std::move(b));
            sel_ = 0; progPage_ = 0;
            status_ = "Made bank " + banks_[(size_t)browse_].name;
            return;
        }
        int b = kbBank_;
        if (b < 0) {   // SAVE NEW with no user bank: make one
            std::string bn = "My Sounds";
            for (int n = 2; bankNamed(bn) >= 0; ++n) bn = "My Sounds " + std::to_string(n);
            Bank nb; nb.name = bn; nb.path = userDir_ + "/" + bn + ".txt"; nb.progs.resize(kSlots);
            insertUserBank(std::move(nb));
            b = browse_; kbSlot_ = 0;
        }
        Bank& bank = banks_[(size_t)b];
        Prog& pr = bank.progs[(size_t)kbSlot_];
        pr.used = true; pr.name = name; pr.values = sound_;
        if (!writeBank(bank)) { status_ = "Could not write the bank file"; return; }
        browse_ = b; sel_ = kbSlot_; loadedBank_ = b; loadedSlot_ = kbSlot_; lastUser_ = b;
        bankPage_ = b / kBankRows; progPage_ = sel_ / kProgRows;
        status_ = "Saved " + name;
    }

    // SAVE with a user bank picked and no program: a new name for the bank (and its file). The bank keeps its programs.
    void renameBank(int bi, const std::string& name) // mu_ held
    {
        if (bi < 0 || bi >= (int)banks_.size() || banks_[(size_t)bi].readOnly) return;
        if (name == banks_[(size_t)bi].name) { status_ = "Name unchanged"; return; }
        const int other = bankNamed(name);
        if (other >= 0 && other != bi) { status_ = "That bank name is taken"; return; }
        namespace fs = std::filesystem;
        const std::string from = banks_[(size_t)bi].path, to = userDir_ + "/" + name + ".txt", tmp = to + ".renaming";
        std::error_code ec;
        fs::rename(from, tmp, ec);   // through a temporary name, so a change of case alone works on any drive
        if (!ec) fs::rename(tmp, to, ec);
        if (ec) { status_ = "Could not rename the bank file"; std::error_code e2; fs::rename(tmp, from, e2); return; }
        Bank b = std::move(banks_[(size_t)bi]);
        b.name = name; b.path = to;
        banks_.erase(banks_.begin() + bi);
        const bool wasLoaded = loadedBank_ == bi, wasLast = lastUser_ == bi;
        if (loadedBank_ > bi) --loadedBank_;
        if (lastUser_ > bi) --lastUser_;
        if (wasLoaded) loadedBank_ = -1;
        if (wasLast) lastUser_ = -1;
        insertUserBank(std::move(b));   // back in name order; browses it
        if (wasLoaded) loadedBank_ = browse_;
        if (wasLast) lastUser_ = browse_;
        sel_ = -1; progPage_ = 0;
        status_ = "Renamed to " + name;
    }

    void insertUserBank(Bank&& b) // keeps the user banks in name order after the read-only ones; browses the new one
    {
        auto lower = [](std::string s) { for (char& c : s) c = (char)std::tolower((unsigned char)c); return s; };
        const std::string key = lower(b.name);
        int at = (int)banks_.size();
        for (int i = 0; i < (int)banks_.size(); ++i)
            if (!banks_[(size_t)i].readOnly && lower(banks_[(size_t)i].name) > key) { at = i; break; }
        banks_.insert(banks_.begin() + at, std::move(b));
        if (loadedBank_ >= at) ++loadedBank_;
        if (lastUser_ >= at) ++lastUser_;
        browse_ = at; bankPage_ = at / kBankRows;
    }

    // ---- the readouts ------------------------------------------------------------------------------------------------------
    void refreshTexts() // mu_ held
    {
        std::vector<std::string> t((size_t)rNumRoles);
        auto T = [&](int role) -> std::string& { return t[(size_t)role]; };
        const Bank* b = (browse_ >= 0 && browse_ < (int)banks_.size()) ? &banks_[(size_t)browse_] : nullptr;
        T(rTBank) = b ? b->name + (b->readOnly ? " (locked)" : "") : "No bank";
        char num[8];
        if (b && sel_ >= 0) {
            std::snprintf(num, sizeof num, "%03d ", sel_ + 1);
            T(rTProg) = std::string(num) + (b->progs[(size_t)sel_].used ? b->progs[(size_t)sel_].name : "(empty)");
        } else T(rTProg) = "";
        T(rTStatus) = status_;
        const int pages = std::max(1, ((int)banks_.size() + kBankRows - 1) / kBankRows);
        T(rTBankPage) = std::to_string(bankPage_ + 1) + " / " + std::to_string(pages);
        T(rTProgPage) = std::to_string(progPage_ * kProgRows + 1) + "-" + std::to_string(progPage_ * kProgRows + kProgRows);
        T(rTTyped) = typed_ + "_";
        T(rTShift) = shift_ ? "ABC" : "abc";
        if (kbMode_ == kbNewBank) T(rTMode) = "NAME THE NEW BANK";
        else if (kbMode_ == kbRenameBank) T(rTMode) = "RENAME THE BANK";
        else if (kbBank_ >= 0 && kbBank_ < (int)banks_.size()) {
            std::snprintf(num, sizeof num, "%03d", kbSlot_ + 1);
            T(rTMode) = "SAVE TO " + std::string(num) + " " + banks_[(size_t)kbBank_].name;
        } else T(rTMode) = "SAVE TO A NEW BANK";
        for (int r = 0; r < kBankRows; ++r) {
            const int i = bankPage_ * kBankRows + r;
            T(rTBank1 + r) = i < (int)banks_.size() ? banks_[(size_t)i].name : "";
        }
        for (int r = 0; r < kProgRows; ++r) {
            const int s = progPage_ * kProgRows + r;
            std::snprintf(num, sizeof num, "%03d ", s + 1);
            T(rTProg1 + r) = b ? std::string(num) + (b->progs[(size_t)s].used ? b->progs[(size_t)s].name : "-") : "";
        }
        if (confirm_ != kNoConfirm && confirmBank_ >= 0 && confirmBank_ < (int)banks_.size()) {
            const Bank& cb = banks_[(size_t)confirmBank_];
            if (confirm_ == kConfirmProgram) {
                std::snprintf(num, sizeof num, "%03d", confirmSlot_ + 1);
                T(rTConfirm) = "DELETE PROGRAM " + std::string(num) + "?";
                T(rTConfirmName) = cb.progs[(size_t)confirmSlot_].name;
            } else {
                const int n = (int)std::count_if(cb.progs.begin(), cb.progs.end(), [](const Prog& p) { return p.used; });
                T(rTConfirm) = n == 0 ? std::string("DELETE THIS EMPTY BANK?")
                                      : "DELETE BANK AND " + std::to_string(n) + (n == 1 ? " PROGRAM?" : " PROGRAMS?");
                T(rTConfirmName) = cb.name;
            }
        }
        std::lock_guard<std::mutex> g(tmu_);
        text_.swap(t);
    }

    Plugin* p_ = nullptr;
    int first_ = -1, n_ = 0;
    std::vector<float> defaults_;
    std::vector<int> excluded_;
    std::vector<std::string> oldNames_;   // addOldName()
    std::string builtinName_, factoryDir_, userDir_;

    std::mutex mu_;                 // the banks and the page state (worker, state save/load)
    std::vector<Bank> banks_;
    int browse_ = -1, sel_ = -1, bankPage_ = 0, progPage_ = 0, loadedBank_ = -1, loadedSlot_ = 0, lastUser_ = -1;
    enum Confirm { kNoConfirm, kConfirmProgram, kConfirmBank };
    Confirm confirm_ = kNoConfirm;
    int confirmBank_ = -1, confirmSlot_ = -1;
    std::string status_;
    bool kbOpen_ = false, shift_ = true;
    KbMode kbMode_ = kbSave;
    int kbBank_ = -1, kbSlot_ = 0;
    std::string typed_;
    std::vector<float> sound_;
    unsigned rng_ = 0x2545F491u;

    std::mutex qmu_;                // events from parameterChanged
    std::vector<int> queue_;
    std::mutex tmu_;                // the readouts' text (formatValue)
    std::vector<std::string> text_ = std::vector<std::string>((size_t)rNumRoles);

    std::atomic<bool> dirty_{true};
    std::atomic<long long> ignoreUntil_{0};
    bool wantDisplay_ = false;
    long long lastDisplay_ = 0;
    int lastEvent_ = -1;
    static constexpr int kBankScrollEvent = 100000, kProgScrollEvent = 200000, kScrollRes = 10000;
    static constexpr int kStepLoadedEvent = 400000;   // 1.5: +0 previous, +1 next (above the scroll events' range)
    std::atomic<int> stepReset_[2] = {{-1}, {-1}}, stepBuiltin_{0};
    float scrollAt_[2] = {0.5f, 0.5f}, scrollAcc_[2] = {0.0f, 0.0f};   // [0] Bank Scroll, [1] Bank Prog Scroll
    long long scrollTime_[2] = {0, 0};
    float scrollStep_ = 0.04f;
    long long lastEventAt_ = 0;
    int counter_ = 0;
    std::atomic<bool> running_{false};
    std::thread worker_;
};

} // namespace mpc

#endif // MPC_BANKS_H
