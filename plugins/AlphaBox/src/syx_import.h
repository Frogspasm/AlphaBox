// syx_import.h - reads Alpha Juno-1 / Alpha Juno-2 / MKS-50 tone SysEx (.syx) and turns each tone into AlphaBox values.
//
// Formats read (Roland format type 0x23, tone level 0x20):
//   APR  F0 41 35 0n 23 20 01  <36 tone values 0-127> <10 name codes> F7          one tone per message
//   BLD  F0 41 37 0n 23 20 01 00 <first tone #>  <256 bytes> F7                    four tones per message (a bank is 16)
//        Each tone is 32 bytes, sent as 64 nibbles (low nibble first). In the 32 bytes: bytes 0-2 hold two 4-bit values
//        each, bytes 3-20 hold 7-bit values with a switch bit on top, bytes 21-30 hold the name (6 bits) and, in their top
//        bits, the chorus rate. The table below says which bits are which tone value.
// Name codes 0-63: A-Z, a-z, 0-9, space, '-'.
// MKS-50 patch (0x30) and chord (0x40) dumps hold performance settings, not sounds, and are skipped.
//
// The bit layout was checked against 28 real banks (1,728 tones): every name decodes, and every value stays in its range.
// Written for AlphaBox; MIT like the rest of the plugin.
//
// The conversion to AlphaBox's parameters is approximate (this is not an Alpha Juno model): see README.md.

#ifndef ALPHABOX_SYX_IMPORT_H
#define ALPHABOX_SYX_IMPORT_H

#include <cmath>
#include <cstdint>
#include <cstdio>
#include <filesystem>
#include <string>
#include <utility>
#include <vector>

namespace syx {

// The 36 tone values, in APR order.
enum ToneParam
{
    DcoEnvMode, VcfEnvMode, VcaEnvMode, WavePulse, WaveSaw, WaveSub, Range, SubLevel, NoiseLevel, Hpf, Chorus,
    DcoLfo, DcoEnv, DcoAfter, PwDepth, PwmRate, Cutoff, Resonance, VcfLfo, VcfEnv, KeyFollow, VcfAfter,
    VcaLevel, VcaAfter, LfoRate, LfoDelay, T1, L1, T2, L2, T3, L3, T4, EnvKey, ChorusRate, BendRange, NumToneParams
};

struct Tone
{
    std::string name;
    int v[NumToneParams] = {};
};

inline char nameChar(int c)
{
    static const char* kChars = "ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz0123456789 -";
    return (c >= 0 && c < 64) ? kChars[c] : '?';
}

inline std::string trimName(std::string s)
{
    while (!s.empty() && s.back() == ' ') s.pop_back();
    if (s.empty()) s = "Untitled";
    return s;
}

// One packed 32-byte tone (from a bulk dump) to the 36 tone values on the APR scale.
inline void unpackTone(const uint8_t pk[32], Tone& t)
{
    for (int i = 0; i < NumToneParams; ++i) t.v[i] = 0;
    // bytes 0-2: two 4-bit values each; on the APR scale these are 0-127, so the 4 bits are the top of 7 (x 8)
    t.v[KeyFollow] = (pk[0] & 15) * 8;  t.v[DcoAfter] = (pk[0] >> 4) * 8;
    t.v[VcaAfter]  = (pk[1] & 15) * 8;  t.v[VcfAfter] = (pk[1] >> 4) * 8;
    t.v[BendRange] = pk[2] & 15;        t.v[EnvKey]   = (pk[2] >> 4) * 8;   // bender range is 0-12 as it is
    // bytes 3-20: 7-bit values
    static const int k7[18] = { DcoLfo, DcoEnv, PwDepth, PwmRate, Cutoff, Resonance, VcfEnv, VcfLfo, VcaLevel,
                                LfoRate, LfoDelay, T1, L1, T2, L2, T3, L3, T4 };
    for (int i = 0; i < 18; ++i) t.v[k7[i]] = pk[3 + i] & 0x7F;
    // the top bit of bytes 4-26: the switches, most significant bit first
    auto bit = [&](int b) { return (pk[b] >> 7) & 1; };
    t.v[Chorus]     = bit(4);
    t.v[DcoEnvMode] = bit(5) << 1 | bit(6);
    t.v[VcfEnvMode] = bit(7) << 1 | bit(8);
    t.v[VcaEnvMode] = bit(9) << 1 | bit(10);
    t.v[WaveSub]    = bit(11) << 2 | bit(12) << 1 | bit(13);
    t.v[WaveSaw]    = bit(14) << 2 | bit(15) << 1 | bit(16);
    t.v[WavePulse]  = bit(17) << 1 | bit(18);
    t.v[Hpf]        = bit(19) << 1 | bit(20);
    t.v[Range]      = bit(21) << 1 | bit(22);
    t.v[SubLevel]   = bit(23) << 1 | bit(24);
    t.v[NoiseLevel] = bit(25) << 1 | bit(26);
    // bytes 27-30, bits 6-7: the chorus rate, two bits at a time from the bottom
    t.v[ChorusRate] = ((pk[27] >> 6) & 3) | ((pk[28] >> 6) & 3) << 2 | ((pk[29] >> 6) & 3) << 4 | ((pk[30] >> 6) & 3) << 6;
    if (t.v[ChorusRate] > 127) t.v[ChorusRate] = 127;
    std::string n;
    for (int i = 21; i < 31; ++i) n += nameChar(pk[i] & 0x3F);
    t.name = trimName(n);
}

// Every tone in a .syx file's bytes, in order. Returns false when there are none.
inline bool parse(const std::vector<uint8_t>& d, std::vector<Tone>& out)
{
    out.clear();
    size_t i = 0;
    while (i < d.size())
    {
        if (d[i] != 0xF0) { ++i; continue; }
        size_t e = i + 1;
        while (e < d.size() && d[e] != 0xF7) ++e;              // the message is d[i..e]
        const size_t len = e - i + 1;
        const uint8_t* m = &d[i];
        const bool roland = len > 7 && m[1] == 0x41 && m[4] == 0x23 && m[5] == 0x20;
        if (roland && m[2] == 0x35 && len >= 7 + 36 + 10 + 1 && e < d.size())        // APR: one tone
        {
            Tone t;
            for (int k = 0; k < NumToneParams; ++k) t.v[k] = m[7 + k] & 0x7F;
            std::string n;
            for (int k = 0; k < 10; ++k) n += nameChar(m[7 + 36 + k] & 0x3F);
            t.name = trimName(n);
            out.push_back(t);
        }
        else if (roland && m[2] == 0x37 && len >= 9 + 256 && i + 9 + 256 <= d.size())  // BLD: four tones
        {
            for (int k = 0; k < 4; ++k)
            {
                uint8_t pk[32];
                const uint8_t* nib = m + 9 + 64 * k;
                for (int b = 0; b < 32; ++b) pk[b] = (uint8_t)((nib[2 * b] & 15) | (nib[2 * b + 1] & 15) << 4);
                Tone t;
                unpackTone(pk, t);
                out.push_back(t);
            }
        }
        i = e + 1;
    }
    return !out.empty();
}

// ---- tone -> AlphaBox parameter values (by parameter id) ----
inline float unit(int v) { return (float)v / 127.0f; }
inline float rateCurve(int v, float lo, float octaves) { return lo * std::pow(2.0f, unit(v) * octaves); }

inline std::vector<std::pair<const char*, float>> toAlphaBox(const Tone& t)
{
    std::vector<std::pair<const char*, float>> o;
    const int* v = t.v;
    auto put = [&](const char* id, float x) { o.emplace_back(id, x); };

    // DCO: the waveforms carry over one to one (AlphaBox 1.2 has the same variants, src/dco.h). Wave 0 = that wave is off.
    const int wp = v[WavePulse] & 3, ws = v[WaveSaw] > 5 ? 5 : v[WaveSaw], wsub = v[WaveSub] > 5 ? 5 : v[WaveSub];
    put("saw", ws > 0 ? 100.0f : 0.0f);
    put("pulse", wp > 0 ? 100.0f : 0.0f);
    put("sawwave", (float)(ws > 0 ? ws - 1 : 0));
    put("pulsewave", (float)(wp > 0 ? wp - 1 : 2));
    put("subwave", (float)wsub);
    put("subtype", 0.0f);
    put("sub", (float)v[SubLevel] * (100.0f / 3.0f));
    put("noise", (float)v[NoiseLevel] * 25.0f);
    // PW/PWM (only Pulse 3 and Saw 3 use it): rate 0 = a fixed width set by the depth; otherwise the LFO narrows the pulse
    // from a square down to the depth, at the rate.
    if (v[PwmRate] == 0)
    {
        put("pw", unit(v[PwDepth]) * 100.0f);
        put("pwmdepth", 0.0f);
        put("pwmrate", 0.0f);
    }
    else
    {
        put("pw", 0.0f);
        put("pwmdepth", unit(v[PwDepth]) * 100.0f);
        put("pwmrate", unit(v[PwmRate]) * 100.0f);
    }
    put("pwmsrc", 0.0f);
    // Range 0-3 = 4' 8' 16' 32'; AlphaBox's Range is 32' 16' 8' 4'
    put("range", (float)(3 - (v[Range] & 3)));
    put("lfopitch", unit(v[DcoLfo]) * 100.0f);
    const bool dcoInv = v[DcoEnvMode] == 1 || v[DcoEnvMode] == 3;
    put("envpitch", (dcoInv ? -1.0f : 1.0f) * unit(v[DcoEnv]) * 12.0f);
    put("bendrange", (float)(v[BendRange] > 12 ? 12 : v[BendRange]));
    put("porta", 0.0f);

    // VCF / HPF / VCA
    put("cutoff", unit(v[Cutoff]) * 100.0f);
    put("res", unit(v[Resonance]) * 100.0f);
    const bool vcfInv = v[VcfEnvMode] == 1 || v[VcfEnvMode] == 3;
    put("envamt", (vcfInv ? -1.0f : 1.0f) * unit(v[VcfEnv]) * 100.0f);
    put("lfovcf", unit(v[VcfLfo]) * 100.0f);
    put("keyfollow", unit(v[KeyFollow]) * 100.0f);
    put("hpf", (float)(v[Hpf] & 3));                               // 0 bass boost, 1 flat, 2 and 3 cut: as AlphaBox
    // "with dynamics" (conversion 4, AlphaBox 1.7): velocity scales the envelope's depth (Vel Env, Vel Pitch; amount a guess)
    put("velvcf", 0.0f);
    put("velenv", v[VcfEnvMode] >= 2 ? 70.0f : 0.0f);
    put("velpitch", v[DcoEnvMode] >= 2 ? 70.0f : 0.0f);
    put("vcamode", (v[VcaEnvMode] == 1 || v[VcaEnvMode] == 3) ? 1.0f : 0.0f);
    put("velvca", v[VcaEnvMode] >= 2 ? 60.0f : 0.0f);
    put("volume", 30.0f + unit(v[VcaLevel]) * 60.0f);

    // envelope: times 0-127 = 1 ms to 10 s, levels 0-127 = 0-100 %
    auto ms = [&](int x) { return 1.0f * std::pow(10.0f, unit(x) * 4.0f); };
    put("t1", ms(v[T1])); put("l1", unit(v[L1]) * 100.0f);
    put("t2", ms(v[T2])); put("l2", unit(v[L2]) * 100.0f);
    put("t3", ms(v[T3])); put("l3", unit(v[L3]) * 100.0f);
    put("t4", ms(v[T4]));
    put("envkey", unit(v[EnvKey]) * 100.0f);

    // LFO (triangle) and chorus
    put("lforate", rateCurve(v[LfoRate], 0.1f, 7.6f));
    put("lfodelay", unit(v[LfoDelay]) * 3.0f);
    put("lfowave", 0.0f);
    put("chorus", v[Chorus] ? 1.0f : 0.0f);
    put("chorusrate", rateCurve(v[ChorusRate], 0.1f, 6.64f));
    put("chorusdepth", 60.0f);

    // aftertouch depths (conversion 3, AlphaBox 1.6): 0-127 (bulk dumps: 0-15 x 8) to 0-100 %
    put("aftvib", unit(v[DcoAfter]) * 100.0f);
    put("aftvcf", unit(v[VcfAfter]) * 100.0f);
    put("aftvca", unit(v[VcaAfter]) * 100.0f);
    return o;
}

// One bank file in the SDK's bank format: "<slot>\t<name>\t<id>=<value> ...".
inline bool writeBank(const std::string& path, const std::string& title, const std::vector<Tone>& tones)
{
    std::FILE* f = std::fopen(path.c_str(), "wb");
    if (!f) return false;
    bool ok = std::fprintf(f, "# AlphaBox bank \"%s\", converted from Alpha Juno / MKS-50 SysEx (conversion 4)\n", title.c_str()) > 0;
    for (size_t s = 0; s < tones.size() && s < 128; ++s)
    {
        ok = ok && std::fprintf(f, "%03d\t%s\t", (int)s + 1, tones[s].name.c_str()) > 0;
        bool first = true;
        for (const auto& kv : toAlphaBox(tones[s]))
        {
            ok = ok && std::fprintf(f, "%s%s=%.6g", first ? "" : " ", kv.first, (double)kv.second) > 0;
            first = false;
        }
        ok = ok && std::fputc('\n', f) != EOF;
    }
    return (std::fclose(f) == 0) && ok;
}

// True when `path` is a bank this file wrote from a .syx with an older conversion (1.1, 1.2-1.5, 1.6) and nobody has saved over it since
// (a SAVE on the BANKS page rewrites the file with the framework's own first line). Such a bank is converted again.
inline bool olderConversion(const std::string& path)
{
    std::FILE* f = std::fopen(path.c_str(), "rb");
    if (!f) return false;
    char line[512] = { 0 };
    const bool got = std::fgets(line, sizeof(line), f) != nullptr;
    std::fclose(f);
    if (!got) return false;
    const std::string l(line);
    return l.rfind("# AlphaBox bank \"", 0) == 0 && l.find("converted from Alpha Juno / MKS-50 SysEx") != std::string::npos
        && l.find("(conversion 4)") == std::string::npos;
}

// Converts every *.syx in `dir` into "<name>.txt" beside it, unless that bank file already exists (so a bank the user has
// edited and saved is never overwritten). Returns how many banks were written.
inline int convertFolder(const std::string& dir)
{
    namespace fs = std::filesystem;
    std::error_code ec;
    if (!fs::is_directory(dir, ec)) return 0;
    int made = 0;
    for (fs::directory_iterator it(dir, ec), end; !ec && it != end; it.increment(ec))
    {
        const fs::path& p = it->path();
        std::string ext = p.extension().string();
        for (char& c : ext) c = (char)std::tolower((unsigned char)c);
        if (ext != ".syx" || !it->is_regular_file(ec)) continue;
        fs::path txt = p; txt.replace_extension(".txt");
        if (fs::exists(txt, ec) && !olderConversion(txt.string())) continue;
        std::vector<uint8_t> bytes;
        {
            std::FILE* f = std::fopen(p.string().c_str(), "rb");
            if (!f) continue;
            uint8_t buf[4096]; size_t n;
            while ((n = std::fread(buf, 1, sizeof(buf), f)) > 0 && bytes.size() < 1u << 20) bytes.insert(bytes.end(), buf, buf + n);
            std::fclose(f);
        }
        std::vector<Tone> tones;
        if (parse(bytes, tones) && writeBank(txt.string(), p.stem().string(), tones)) ++made;
    }
    return made;
}

} // namespace syx

#endif
