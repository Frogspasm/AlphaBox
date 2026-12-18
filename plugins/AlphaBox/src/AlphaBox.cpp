// AlphaBox - a 6-voice polyphonic synth for the MPC, by Frogspasm.
// Inspired by the layout of a mid-80s one-DCO-per-voice poly (the Roland Alpha Juno-1); no code, samples or
// ROM data from any Roland product. The values are this plugin's own, not the hardware's 0-127 scales.
//
// Signal flow, per voice, one sample at a time:
//
//   MIDI note -> voice allocator (6 voices, oldest released voice is stolen first) -> pitch, with portamento
//   DCO (src/dco.h): saw + pulse + sub oscillator, each one of the Alpha Juno's variants (Saw 1-5, Pulse 1-3, Sub 0-5),
//        all locked to one phase, then the DC taken off; + noise  (mixer). Pulse 3 and Saw 3 follow the pulse width,
//        set by hand and moved by the LFO, the PWM's own LFO or the envelope.
//        -> 4-pole resonant low-pass ladder with soft saturation (cutoff moved by the envelope, the LFO,
//           the keyboard and velocity)
//        -> VCA (the envelope, or a plain gate) x velocity
//   The 4-stage envelope (T1 to L1, T2 to L2, T3 to L3, hold L3 while the key is down, T4 back to zero)
//   drives the filter, the VCA and, if wanted, the DCO pitch.
//   One LFO for all voices (triangle, square, saw, random); each voice fades it in after LFO Delay.
//
//   Sum of the voices -> high-pass filter (HPF 0 = bass boost, 1 = flat, 2 and 3 = two low cuts)
//   -> stereo chorus (one delay line, two taps moving in opposite directions) -> Volume -> left / right
//
// Parameters (their order is permanent; add new ones at the end):
//   Volume        output level. Parameter 0: the MPC nudges it on every load, so it only sets the level.
//   Range         32' 16' 8' 4' (octave of the DCO, as on the Alpha Juno)
//   Tune          +-50 cents
//   Saw, Pulse, Sub, Noise   the source mixer
//   Pulse Width   0 % is a square; higher values make the pulse narrower
//   PWM Depth     how far the LFO, the PWM's own LFO (PWM Rate) or the envelope narrows the pulse
//   PWM Source    LFO / ENV
//   Sub Type      (1.0-1.1, no longer on screen) 1 oct square, 2 oct square, 1 oct 25 % pulse; used only while Sub Wave is 0
//   LFO Pitch     vibrato depth, on a curve: 25 % = 0.2 semitone, 50 % = 1.5, 100 % = 12
//   Env Pitch     how far the envelope bends the pitch: -12 to +12 semitones
//   Bend Range    pitch-bend range in semitones
//   Portamento    glide time from the previous note; 0 is off
//   Cutoff        20 Hz to 18 kHz (the value shows the frequency at C4)
//   Resonance     up to self-oscillation near 100 %
//   Env Amount    -100..100 %: the envelope's push on the cutoff, up to +-6 octaves (negative inverts it)
//   LFO Filter    the LFO's push on the cutoff, up to +-3 octaves
//   Key Follow    how much the cutoff follows the keyboard (100 % = one octave per octave)
//   HPF           Boost / Flat / HP 1 / HP 2
//   Vel Filter    how much velocity opens the filter
//   VCA Mode      ENV (the envelope) / GATE (on while the key is held)
//   Vel Amp       how much velocity changes the level
//   T1 Attack, L1, T2, L2, T3, L3 Sustain, T4 Release    the 4-stage envelope
//   Env Key       higher notes run the envelope faster (up to twice as fast per two octaves)
//   LFO Rate, LFO Delay, LFO Wave
//   Mod Wheel     how much vibrato the mod wheel (CC 1) adds at full
//   Chorus        on / off;  Chorus Rate, Chorus Depth
//   PWM Rate      (1.1) LFO: the PWM follows the LFO. Higher: the PWM has its own triangle LFO, 0.1 to 25 Hz
//   Then the BANKS page's parameters (framework/mpc_banks.h): built-in programs, factory and user banks, SAVE.
//   Then (1.2) Saw Wave 1-5, Pulse Wave 1-3, Sub Wave 0-5: the Alpha Juno's waveform variants, described in src/dco.h.
//   Pulse Width and PWM act only on Pulse Wave 3 and Saw Wave 3, as on the Alpha Juno.
//   Then (1.3) Screen Draw: Overlay (the plugin draws its pages in the web version's style, src/alpha_screen.h) or
//   Skin (the MPC draws the skin). Not part of programs or banks. With no screen to draw on (the desktop software,
//   the host simulator) the plugin turns it back to Skin by itself. 1.5.1: the switch is gone from the pages and
//   the parameter is no longer saved; it is only the automatic fallback.
//   Then (1.5) Prog Prev, Prog Next: the LCD arrows on the drawn pages, momentary and not saved; they load the
//   previous / next program of the loaded bank (mpc::Banks::stepLoaded).
//   Then (1.6) Aft Vibrato, Aft Filter, Aft Level: how far aftertouch (channel or poly pressure) adds vibrato
//   (as LFO Pitch does), opens the cutoff (up to +3 octaves) and raises the level (up to +6 dB), as the Alpha
//   Juno-2's DCO / VCF / VCA aftertouch depths. Key Mode: Poly (6 voices), Mono (one voice, newest key wins, the
//   envelope restarts on every key) or Legato (as Mono, but a key played while another is held only moves the
//   pitch, gliding by Portamento). Released keys fall back to the newest key still held.
//   Then (1.7) Vel Pitch, Vel Env: the Alpha Juno's "dynamics" for the DCO and VCF envelopes. Velocity scales how far
//   the envelope moves the pitch (Env Pitch) and the cutoff (Env Amount): at 100 % a note at velocity 0 gets none of
//   it and one at 127 all of it. (Vel Amp is the VCA's dynamics; Vel Filter moves the cutoff itself.)
//
// SysEx: every .syx file (Alpha Juno-1/2 or MKS-50 tones, single APR tones or 64-tone bulk dumps) in the user's bank folder
// (<drive>/Plugin Banks/AlphaBox) is turned into a bank of the same name when the plugin loads (src/syx_import.h).
//
// MIDI: notes with velocity, pitch bend, mod wheel (CC 1), sustain pedal (CC 64), CC 71 resonance,
// CC 74 cutoff, channel and poly aftertouch (1.6), all notes off.

#include "mpc_plugin.h"
#include "dsp/math.h"
#include "dsp/voice.h"
#include "dsp/delay_line.h"
#include "mpc_banks.h"
#include "syx_import.h"
#include "dco.h"
#include "alpha_screen.h"

#include <atomic>
#include <chrono>
#include <cmath>
#include <cstdint>
#include <cstdio>
#include <memory>
#include <string>
#include <vector>

namespace {

enum Param
{
    kVolume = 0, kRange, kTune, kSaw, kPulse, kSub, kNoise, kPw, kPwmDepth, kPwmSrc, kSubType,
    kLfoPitch, kEnvPitch, kBendRange, kPorta,
    kCutoff, kRes, kEnvAmt, kLfoVcf, kKeyFollow, kHpf, kVelVcf, kVcaMode, kVelVca,
    kT1, kL1, kT2, kL2, kT3, kL3, kT4, kEnvKey,
    kLfoRate, kLfoDelay, kLfoWave, kModWheel,
    kChorus, kChorusRate, kChorusDepth,
    kPwmRate,                              // 1.1
    kNumParams
};

constexpr int   kNumVoices = 6;
constexpr int   kCtrlEvery = 8;            // samples between pitch / cutoff updates per voice
constexpr float kTwoPi = 6.28318530717959f;
constexpr float kCutLo = 20.0f, kCutOct = 9.8f;   // cutoff 0..100 % = 20 Hz .. ~18 kHz

inline float cutoffHz(float pos01) { return kCutLo * std::pow(2.0f, pos01 * kCutOct); }

// 2^p within about 0.1 %: for pitch and cutoff, where that is far below what can be heard.
inline float fastPow2(float p)
{
    const float fl = std::floor(p);
    const float f  = p - fl;
    const float m  = 1.0f + f * (0.6931472f + f * (0.2402265f + f * (0.0555041f + f * (0.0096181f + f * 0.0013333f))));
    return std::ldexp(m, (int)fl);
}
inline float fastExpNeg(float x) { return fastPow2(-x * 1.44269504f); }   // e^-x

struct Rng
{
    uint32_t s = 0x1234567u;
    float next() { s ^= s << 13; s ^= s >> 17; s ^= s << 5; return (float)(s >> 8) * (1.0f / 8388608.0f) - 1.0f; }   // -1..1
};

// The 4-stage envelope. Each segment heads for a point a little past its target, so the curve bends like a
// charging capacitor, and stops exactly on the target after the segment's time.
struct Env4
{
    float fs = 44100.0f;
    float level = 0.0f, aim = 0.0f, target = 0.0f, coef = 1.0f;
    int   stage = 0;                       // 0 idle, 1..3 segments T1..T3, 4 sustain, 5 release
    float t[4] = { 0.01f, 0.3f, 0.3f, 0.3f }, l[3] = { 1.0f, 0.6f, 0.6f };

    void segment(int st, float tgt, float seconds)
    {
        stage = st; target = tgt;
        aim = level + (tgt - level) * 1.2f;
        // reach 1/1.2 of the way to aim (= the target) after `seconds`: x = ln 6
        coef = 1.0f - std::exp(-1.7918f / (std::fmax(seconds, 0.0005f) * fs));
    }
    void on()  { segment(1, l[0], t[0]); }
    void off() { if (stage != 0) segment(5, 0.0f, t[3]); }
    void kill() { stage = 0; level = 0.0f; }
    float next()
    {
        if (stage == 0 || stage == 4) return level;
        const bool up = aim > level;
        level += coef * (aim - level);
        if (up ? level >= target : level <= target)
        {
            level = target;
            if      (stage == 1) segment(2, l[1], t[1]);
            else if (stage == 2) segment(3, l[2], t[2]);
            else if (stage == 3) stage = 4;
            else { stage = 0; level = 0.0f; }
        }
        return level;
    }
};

struct Voice
{
    Env4  env;
    int   note = -1;
    float vel = 1.0f;
    float pitch = 60.0f, target = 60.0f;
    dco::State osc;
    float dcm = 0.0f;                      // the DCO's average, taken off as the coupling capacitors do
    float dt = 0.001f, g = 0.1f, duty = 0.5f;
    float y[4] = { 0.0f, 0.0f, 0.0f, 0.0f };
    float lfoAge = 0.0f;                   // seconds since note-on, for LFO Delay
    float press = 0.0f, pressS = 0.0f;     // 1.6: this key's poly aftertouch 0..1, and the smoothed pressure in use
    float atGain = 1.0f;                   // 1.6: Aft Level's gain, set at control rate
    bool  gate = false;
    int   ctrl = 0;
    void clear() { env.kill(); note = -1; osc.reset(); dcm = 0.0f; y[0] = y[1] = y[2] = y[3] = 0.0f; gate = false; ctrl = 0;
                   press = pressS = 0.0f; atGain = 1.0f; }
};

} // namespace

// The screen overlay (1.3): pages 0-3 (DCO, VCF-VCA, ENV, LFO-FX) carry 4 markers each (4 px cells, plugin byte 0x2B)
// in the band at the bottom (y 622); ui.json shows them only while Screen Draw is on Overlay.
constexpr uint8_t kOvlByte = 0x2B;
constexpr int kOvlPages = 4;
constexpr int kMarkerX[4] = {160, 480, 800, 1120}, kMarkerY = 622;

std::vector<ovl::PageSpec> overlayPages()
{
    std::vector<ovl::PageSpec> v;
    for (int p = 0; p < kOvlPages; ++p)
    {
        ovl::PageSpec s;
        s.page = p; s.cell = 4; s.nMarkers = 4;
        for (int i = 0; i < 4; ++i) { s.mx[i] = kMarkerX[i]; s.my[i] = kMarkerY; }
        // The whole width, down to just below the page's last row (less picture to copy on the short pages).
        s.area = ovl::Rect{0, 0, 1280, std::min(kMarkerY - 2, alayout::kPages[p].end)};
        v.push_back(s);
    }
    return v;
}

int64_t nowMs()
{
    return std::chrono::duration_cast<std::chrono::milliseconds>(std::chrono::steady_clock::now().time_since_epoch()).count();
}

class AlphaBox : public mpc::Plugin, private ascreen::Source
{
public:
    AlphaBox()
        : mpc::Plugin(makeInfo()),
          overlay_("AlphaBox", kOvlByte, overlayPages(), 1280, 628,
                   [this](ovl::Canvas& cv, int page) { if (screen_) screen_->draw(cv, page); else cv.fill(0); },
                   [this] {
                       ovl::Settings s;
                       s.active = kScreenDraw_ >= 0 && getInt(kScreenDraw_) == 1;
                       s.fps = 30;
                       s.seeThrough = true;   // what the MPC draws over the page (the Screen Draw switch, Q-Link outlines) shows through
                       s.statsEvery = 60;
                       return s;
                   },
                   [this](const std::string&) {   // no screen to draw on, or the overlay was stopped: back to the skin
                       if (kScreenDraw_ < 0) return;
                       set(kScreenDraw_, 0.0f);
                       notifyHostParameterChanged(kScreenDraw_);
                   })
    {
        add(mpc::floatParam ("volume",    "Volume",       0.0f, 100.0f, 75.0f, "%", 0), 75.0f);
        add(mpc::choiceParam("range",     "Range",        { "32'", "16'", "8'", "4'" }, 2), 2.0f);
        add(mpc::floatParam ("tune",      "Tune",         -50.0f, 50.0f, 0.0f, "ct", 0), 0.0f);
        add(mpc::floatParam ("saw",       "Saw",          0.0f, 100.0f, 100.0f, "%", 0), 100.0f);
        add(mpc::floatParam ("pulse",     "Pulse",        0.0f, 100.0f, 0.0f, "%", 0), 0.0f);
        add(mpc::floatParam ("sub",       "Sub",          0.0f, 100.0f, 0.0f, "%", 0), 0.0f);
        add(mpc::floatParam ("noise",     "Noise",        0.0f, 100.0f, 0.0f, "%", 0), 0.0f);
        add(mpc::floatParam ("pw",        "Pulse Width",  0.0f, 100.0f, 0.0f, "%", 0), 0.0f);
        add(mpc::floatParam ("pwmdepth",  "PWM Depth",    0.0f, 100.0f, 0.0f, "%", 0), 0.0f);
        add(mpc::choiceParam("pwmsrc",    "PWM Source",   { "LFO", "ENV" }, 0), 0.0f);
        add(mpc::choiceParam("subtype",   "Sub Type",     { "1 Oct", "2 Oct", "Pulse" }, 0), 0.0f);
        add(mpc::floatParam ("lfopitch",  "LFO Pitch",    0.0f, 100.0f, 0.0f, "%", 0), 0.0f);
        add(mpc::floatParam ("envpitch",  "Env Pitch",    -12.0f, 12.0f, 0.0f, "st", 1), 0.0f);
        add(mpc::intParam   ("bendrange", "Bend Range",   0, 12, 2, "st"), 2.0f);
        add(mpc::floatParam ("porta",     "Portamento",   0.0f, 2.0f, 0.0f, "s", 2), 0.0f);
        add(mpc::floatParam ("cutoff",    "Cutoff",       0.0f, 100.0f, 70.0f, "%", 0), 70.0f);
        add(mpc::floatParam ("res",       "Resonance",    0.0f, 100.0f, 20.0f, "%", 0), 20.0f);
        add(mpc::floatParam ("envamt",    "Env Amount",   -100.0f, 100.0f, 30.0f, "%", 0), 30.0f);
        add(mpc::floatParam ("lfovcf",    "LFO Filter",   0.0f, 100.0f, 0.0f, "%", 0), 0.0f);
        add(mpc::floatParam ("keyfollow", "Key Follow",   0.0f, 100.0f, 50.0f, "%", 0), 50.0f);
        add(mpc::choiceParam("hpf",       "HPF",          { "Boost", "Flat", "HP 1", "HP 2" }, 1), 1.0f);
        add(mpc::floatParam ("velvcf",    "Vel Filter",   0.0f, 100.0f, 20.0f, "%", 0), 20.0f);
        add(mpc::choiceParam("vcamode",   "VCA Mode",     { "ENV", "GATE" }, 0), 0.0f);
        add(mpc::floatParam ("velvca",    "Vel Amp",      0.0f, 100.0f, 40.0f, "%", 0), 40.0f);
        add(mpc::logParam   ("t1",        "T1 Attack",    1.0f, 10000.0f, 5.0f, "ms", 0), 5.0f);
        add(mpc::floatParam ("l1",        "L1",           0.0f, 100.0f, 100.0f, "%", 0), 100.0f);
        add(mpc::logParam   ("t2",        "T2",           1.0f, 10000.0f, 300.0f, "ms", 0), 300.0f);
        add(mpc::floatParam ("l2",        "L2",           0.0f, 100.0f, 70.0f, "%", 0), 70.0f);
        add(mpc::logParam   ("t3",        "T3",           1.0f, 10000.0f, 600.0f, "ms", 0), 600.0f);
        add(mpc::floatParam ("l3",        "L3 Sustain",   0.0f, 100.0f, 60.0f, "%", 0), 60.0f);
        add(mpc::logParam   ("t4",        "T4 Release",   1.0f, 10000.0f, 300.0f, "ms", 0), 300.0f);
        add(mpc::floatParam ("envkey",    "Env Key",      0.0f, 100.0f, 0.0f, "%", 0), 0.0f);
        add(mpc::logParam   ("lforate",   "LFO Rate",     0.05f, 30.0f, 5.0f, "Hz", 2), 5.0f);
        add(mpc::floatParam ("lfodelay",  "LFO Delay",    0.0f, 5.0f, 0.0f, "s", 2), 0.0f);
        add(mpc::choiceParam("lfowave",   "LFO Wave",     { "Tri", "Square", "Saw", "Random" }, 0), 0.0f);
        add(mpc::floatParam ("modwheel",  "Mod Wheel",    0.0f, 100.0f, 50.0f, "%", 0), 50.0f);
        add(mpc::boolParam  ("chorus",    "Chorus",       true), 1.0f);
        add(mpc::logParam   ("chorusrate", "Chorus Rate", 0.1f, 10.0f, 0.6f, "Hz", 2), 0.6f);
        add(mpc::floatParam ("chorusdepth", "Chorus Depth", 0.0f, 100.0f, 60.0f, "%", 0), 60.0f);
        add(mpc::floatParam ("pwmrate",   "PWM Rate",     0.0f, 100.0f, 0.0f, "%", 0), 0.0f);   // 0 = the LFO; else its own

        // The BANKS page: the built-in programs, factory banks in Content/Banks, and the user's banks. Any .syx file (Alpha
        // Juno-1/2 or MKS-50 tones) in the user's bank folder becomes a bank of the same name the first time the plugin loads.
        banks_.addParams(*this);

        // 1.2: the Alpha Juno's waveform variants (see src/dco.h). They come after the BANKS page's parameters because
        // parameters can only ever be added at the end.
        kSawWave_   = addParam(mpc::choiceParam("sawwave",   "Saw Wave",   { "1 Saw", "2 Comb", "3 PWM", "4 Comb3", "5 Comb13" }, 0));
        kPulseWave_ = addParam(mpc::choiceParam("pulsewave", "Pulse Wave", { "1 Square", "2 Comb3", "3 PWM" }, 2));
        kSubWave_   = addParam(mpc::choiceParam("subwave",   "Sub Wave",   { "0 -1 Sq", "1 -1 Comb", "2 -1 25%", "3 -1 Comb1",
                                                                             "4 -2 Sq", "5 -2 Pulse" }, 0));

        // 1.3: how the pages are drawn (after the built-in programs, so loading one leaves it alone; out of banks too).
        // 1.5.1: no switch on the pages any more, and not saved (stateless): every load starts on Overlay, and only the
        // overlay itself turns it to Skin (no screen to draw on), so the skin is left as the fallback.
        {
            mpc::Param sd = mpc::choiceParam("screendraw", "Screen Draw", { "Skin", "Overlay" }, 1);
            sd.stateless = true;
            sd.automatable = false;   // not a control any more: no Q-Link or automation, and no host-side state
            kScreenDraw_ = addParam(sd);
        }
        banks_.exclude(kScreenDraw_);
        // 1.5: the LCD's arrows (drawn pages only): the previous / next program of the loaded bank. Momentary buttons,
        // not saved and not in programs or banks (stateless); mpc::Banks puts them back to Off.
        for (int k = 0; k < 2; ++k)
        {
            mpc::Param b = mpc::boolParam(k ? "prognext" : "progprev", k ? "Prog Next" : "Prog Prev", false);
            b.stateless = true;
            kProgStep_[k] = addParam(b);
        }
        // 1.6: aftertouch depths (the Alpha Juno-2's DCO / VCF / VCA aftertouch) and Key Mode.
        kAftVib_  = addParam(mpc::floatParam ("aftvib",  "Aft Vibrato", 0.0f, 100.0f, 0.0f, "%", 0));
        kAftVcf_  = addParam(mpc::floatParam ("aftvcf",  "Aft Filter",  0.0f, 100.0f, 0.0f, "%", 0));
        kAftVca_  = addParam(mpc::floatParam ("aftvca",  "Aft Level",   0.0f, 100.0f, 0.0f, "%", 0));
        kKeyMode_ = addParam(mpc::choiceParam("keymode", "Key Mode",    { "Poly", "Mono", "Legato" }, 0));
        // 1.7: the envelopes' "dynamics" (velocity scales the envelope's depth) for pitch and cutoff.
        kVelPitch_ = addParam(mpc::floatParam("velpitch", "Vel Pitch",  0.0f, 100.0f, 0.0f, "%", 0));
        kVelEnv_   = addParam(mpc::floatParam("velenv",   "Vel Env",    0.0f, 100.0f, 0.0f, "%", 0));

        // Built-in programs: changes from the Init values above. 1.6: made after every parameter, so a program also sets
        // the aftertouch depths and Key Mode (a program never sets a stateless parameter: framework setProgram).
        preset("Init",        {});
        preset("Poly Brass",  { {kSaw, 100}, {kCutoff, 38}, {kRes, 15}, {kEnvAmt, 55}, {kKeyFollow, 60}, {kVelVcf, 40},
                                {kT1, 60}, {kL1, 100}, {kT2, 250}, {kL2, 75}, {kT3, 900}, {kL3, 65}, {kT4, 250},
                                {kLfoPitch, 19}, {kLfoDelay, 0.6f}, {kChorusDepth, 45}, {kAftVcf_, 35}, {kAftVib_, 25}, {kVelEnv_, 50} });
        preset("Chorus Pad",  { {kSaw, 70}, {kPulse, 60}, {kPw, 30}, {kPwmDepth, 55}, {kLfoRate, 0.7f},
                                {kCutoff, 55}, {kRes, 25}, {kEnvAmt, 20}, {kHpf, 2},
                                {kT1, 900}, {kL1, 90}, {kT2, 1500}, {kL2, 100}, {kT3, 2000}, {kL3, 85}, {kT4, 1800},
                                {kChorusRate, 0.4f}, {kChorusDepth, 85} });
        preset("Hoover",      { {kRange, 1}, {kSaw, 100}, {kPulse, 80}, {kSub, 60}, {kPw, 35}, {kPwmDepth, 75}, {kLfoRate, 6.5f},
                                {kSawWave_, 2},
                                {kEnvPitch, -5}, {kPorta, 0.08f}, {kCutoff, 82}, {kRes, 10}, {kEnvAmt, 10},
                                {kT1, 2}, {kL1, 0}, {kT2, 180}, {kL2, 100}, {kT3, 500}, {kL3, 100}, {kT4, 350},
                                {kVelVca, 10}, {kChorusRate, 4.5f}, {kChorusDepth, 100} });
        preset("Sub Bass",    { {kRange, 1}, {kSaw, 50}, {kSub, 100}, {kCutoff, 30}, {kRes, 30}, {kEnvAmt, 40}, {kHpf, 0},
                                {kT1, 1}, {kL1, 100}, {kT2, 200}, {kL2, 50}, {kT3, 400}, {kL3, 40}, {kT4, 120},
                                {kChorus, 0}, {kKeyMode_, 2}, {kPorta, 0.05f}, {kAftVcf_, 30} });
        preset("PWM Strings", { {kSaw, 0}, {kPulse, 100}, {kPw, 20}, {kPwmDepth, 70}, {kLfoRate, 4.2f}, {kSub, 25},
                                {kCutoff, 62}, {kRes, 10}, {kEnvAmt, 15}, {kHpf, 3},
                                {kT1, 400}, {kL1, 100}, {kT2, 800}, {kL2, 90}, {kT3, 1000}, {kL3, 90}, {kT4, 900},
                                {kLfoPitch, 17}, {kLfoDelay, 0.8f}, {kChorusDepth, 70}, {kAftVib_, 40}, {kAftVca_, 30} });
        preset("Pluck Keys",  { {kSaw, 80}, {kPulse, 50}, {kPw, 60}, {kCutoff, 35}, {kRes, 35}, {kEnvAmt, 60}, {kKeyFollow, 80},
                                {kVelVcf, 30}, {kVelVca, 60}, {kAftVcf_, 25}, {kVelEnv_, 60},
                                {kT1, 1}, {kL1, 100}, {kT2, 120}, {kL2, 35}, {kT3, 900}, {kL3, 0}, {kT4, 400}, {kEnvKey, 50} });
        preset("Reso Sweep",  { {kSaw, 100}, {kNoise, 15}, {kCutoff, 20}, {kRes, 80}, {kEnvAmt, 70}, {kLfoVcf, 15}, {kLfoRate, 0.25f},
                                {kT1, 2500}, {kL1, 100}, {kT2, 2500}, {kL2, 40}, {kT3, 2000}, {kL3, 30}, {kT4, 1500},
                                {kChorusDepth, 50} });

        screen_ = std::make_unique<ascreen::Screen>(*this, static_cast<ascreen::Source&>(*this), screenPages());
        quietUntil_ = nowMs() + 3000;

        banks_.addBuiltinBank("AlphaBox");
        syx::convertFolder(userBankFolder());
        banks_.start();
    }

    ~AlphaBox() override { overlay_.stop(); banks_.stop(); }

    void saveExtraState(std::vector<uint8_t>& out) override
    {
        releaseArrows();   // 1.5: a momentary button is Off in a saved state, even if its press is still queued
        banks_.appendState(out);
        // 1.5: never empty, so loadExtraState always runs (the framework skips it for no extra state) and puts the
        // LCD arrows back to Off. mpc::Banks reads only its own "MPCBANKS1" line and ignores this one.
        static const char kMark[] = "ALPHABOX1\n";
        out.insert(out.end(), kMark, kMark + sizeof(kMark) - 1);
    }
    void loadExtraState(const uint8_t* d, size_t n) override
    {
        banks_.readState(d, n);   // drops any step still queued, so the LCD arrows go back to Off here
        releaseArrows();
    }

    // The LCD arrows back to Off (mpc::Banks does it after a step; this is for a state saved or loaded meanwhile).
    void releaseArrows()
    {
        for (int k = 0; k < 2; ++k) if (kProgStep_[k] >= 0 && getNormalised(kProgStep_[k]) != 0.0f) set(kProgStep_[k], 0.0f);
    }

    void prepare(double sampleRate, int maxBlockSize) override
    {
        (void)maxBlockSize;
        quietUntil_ = nowMs() + 3000;   // the host restores the project now: not a control being changed
        overlay_.start();
        fs_ = (float)sampleRate;
        for (Voice& v : voices_) v.env.fs = fs_;
        chorus_.prepare((int)(0.012f * fs_) + 4);          // 12 ms is more than the chorus ever reaches
        volCoef_ = mpc::dsp::onePoleCoeff(10.0f, sampleRate);
        chMixCoef_ = mpc::dsp::onePoleCoeff(20.0f, sampleRate);
        wetLpCoef_ = 1.0f - std::exp(-kTwoPi * 7000.0f / fs_);   // the bucket-brigade delay's dull top end
        reset();
    }

    void reset() override
    {
        alloc_.reset();
        for (Voice& v : voices_) v.clear();
        chorus_.reset();
        lfoPh_ = chPh_ = pwmPh_ = 0.0f; lfoHold_ = 0.0f; lastPitch_ = -1.0f; modCc_ = 0.0f; resCc_ = -1.0f; cutCc_ = -1.0f;
        chanPress_ = 0.0f; nHeld_ = 0; monoSustain_ = false; keyMode_ = getInt(kKeyMode_);
        hpLp_ = 0.0f; wetL_ = wetR_ = 0.0f;
        vol_ = get(kVolume) * 0.01f;
        chMix_ = getBool(kChorus) ? 1.0f : 0.0f;
    }

    void process(mpc::ProcessContext& ctx) override
    {
        const int n = ctx.numFrames;
        if (ctx.numOutputs < 1 || ctx.outputs == nullptr) return;
        float* outL = ctx.outputs[0];
        float* outR = ctx.numOutputs > 1 ? ctx.outputs[1] : nullptr;

        // ---- parameters, once per block ----
        alloc_.setBendRange((float)getInt(kBendRange));
        const float rangeOct = (float)(getInt(kRange) - 2);   // 32' 16' 8' 4'
        const float tuneOct  = get(kTune) / 1200.0f;
        const float wSaw = get(kSaw) * 0.01f, wPulse = get(kPulse) * 0.01f;
        const float wSub = get(kSub) * 0.01f * 0.8f, wNoise = get(kNoise) * 0.01f * 0.5f;
        const float pw = get(kPw) * 0.01f, pwmDepth = get(kPwmDepth) * 0.01f;
        const bool  pwmEnv = getInt(kPwmSrc) == 1;
        makeShape(shape_, wSaw, wPulse, wSub);
        const dco::Shape& shape = shape_;
        const float dcCoef = kTwoPi * 4.0f / fs_;                            // the coupling capacitors: about 4 Hz
        const float modAmt = modCc_ * get(kModWheel) * 0.01f;
        const float vibBase = get(kLfoPitch) * 0.01f + modAmt;              // + Aft Vibrato x pressure, per voice
        const float velPitch = get(kVelPitch_) * 0.01f, velEnv = get(kVelEnv_) * 0.01f;   // 1.7: dynamics
        const float aftVib = get(kAftVib_) * 0.01f, aftVcfOct = get(kAftVcf_) * 0.01f * 3.0f, aftVca = get(kAftVca_) * 0.01f;
        const float pressCoef = 1.0f - std::exp(-(float)kCtrlEvery / (fs_ * 0.015f));   // pressure smoothed over ~15 ms
        const float envPitchSemi = get(kEnvPitch);
        const float porta = get(kPorta);
        const float glideCoef = porta > 0.001f ? 1.0f - std::exp(-1.0f * kCtrlEvery / (fs_ * porta * 0.33f)) : 1.0f;
        const float cutPos = cutCc_ >= 0.0f ? cutCc_ : get(kCutoff) * 0.01f;
        const float cutBaseOct = std::log2(kCutLo) + cutPos * kCutOct;
        const float res = resCc_ >= 0.0f ? resCc_ : get(kRes) * 0.01f;
        const float k = 4.1f * res;                                          // ladder feedback; ~4 self-oscillates
        const float resComp = 1.0f + 0.45f * k;                              // keep the level up as resonance rises
        const float envOct = get(kEnvAmt) * 0.01f * 6.0f, lfoOct = get(kLfoVcf) * 0.01f * 3.0f;
        const float keyF = get(kKeyFollow) * 0.01f;
        const float velVcf = get(kVelVcf) * 0.01f, velVca = get(kVelVca) * 0.01f;
        const bool  gateMode = getInt(kVcaMode) == 1;
        const float lfoInc = get(kLfoRate) / fs_;
        const int   lfoWave = getInt(kLfoWave);
        const float lfoDelay = get(kLfoDelay);
        const float bendSemi = alloc_.bendSemitones();
        const float volTarget = get(kVolume) * 0.01f;
        const int   hpf = getInt(kHpf);
        static const float hpfHz[4] = { 120.0f, 1.0f, 250.0f, 700.0f };
        const float hpCoef = 1.0f - std::exp(-kTwoPi * hpfHz[hpf] / fs_);
        const float chTarget = getBool(kChorus) ? 1.0f : 0.0f;
        const float chInc = get(kChorusRate) / fs_;
        const float chBase = 0.0040f * fs_, chSwing = 0.0028f * fs_ * get(kChorusDepth) * 0.01f;
        const float ctrlDt = (float)kCtrlEvery / fs_;
        const float pwmRateP = get(kPwmRate);
        const float pwmInc = pwmRateP > 0.0f ? 0.1f * std::pow(2.0f, pwmRateP * 0.08f) / fs_ : 0.0f;   // 0.1 to 25.6 Hz

        // 1.6: a new Key Mode lets go of every key first (the allocator and the mono key list start again).
        const int keyMode = getInt(kKeyMode_);
        if (keyMode != keyMode_)
        {
            for (int vi = 0; vi < kNumVoices; ++vi) if (voices_[vi].gate) releaseVoice(vi);
            alloc_.reset(); nHeld_ = 0;
            keyMode_ = keyMode;
        }

        int ev = 0;
        for (int i = 0; i < n; ++i)
        {
            while (ev < ctx.numMidiEvents && ctx.midi[ev].sampleOffset <= i) handleMidi(ctx.midi[ev++]);

            // ---- the LFO, shared by all voices ----
            const float ph0 = lfoPh_;
            lfoPh_ += lfoInc; if (lfoPh_ >= 1.0f) lfoPh_ -= 1.0f;
            if (lfoPh_ < ph0) lfoHold_ = rng_.next();
            float lfo;
            if      (lfoWave == 1) lfo = lfoPh_ < 0.5f ? 1.0f : -1.0f;
            else if (lfoWave == 2) lfo = 1.0f - 2.0f * lfoPh_;
            else if (lfoWave == 3) lfo = lfoHold_;
            else lfo = 4.0f * std::fabs(lfoPh_ - 0.5f) - 1.0f;

            pwmPh_ += pwmInc; if (pwmPh_ >= 1.0f) pwmPh_ -= 1.0f;
            const float pwmLfo01 = 2.0f * std::fabs(pwmPh_ - 0.5f);           // the PWM's own triangle, 0..1
            float mix = 0.0f;
            for (int vi = 0; vi < kNumVoices; ++vi)
            {
                Voice& v = voices_[vi];
                if (v.env.stage == 0 && !v.gate) continue;
                const float env = v.env.next();
                if (v.env.stage == 0) { alloc_.voiceFinished(vi); v.clear(); continue; }

                if (v.ctrl <= 0)
                {
                    v.ctrl = kCtrlEvery;
                    v.pitch += (v.target - v.pitch) * glideCoef;
                    v.lfoAge += ctrlDt;
                    float fade = 1.0f;
                    if (lfoDelay > 0.0f) fade = mpc::dsp::clamp((v.lfoAge - lfoDelay * 0.5f) / (lfoDelay * 0.5f), 0.0f, 1.0f);
                    const float lfoV = lfo * fade;
                    v.pressS += (std::fmax(v.press, chanPress_) - v.pressS) * pressCoef;
                    const float vibX = mpc::dsp::clamp(vibBase + aftVib * v.pressS, 0.0f, 1.0f);
                    const float vibSemi = 12.0f * vibX * vibX * vibX;        // semitones at the LFO's peak: 50 % = 1.5, 100 % = 12
                    v.atGain = 1.0f + aftVca * v.pressS;                     // up to +6 dB
                    const float semis = v.pitch - 69.0f + vibSemi * lfoV + envPitchSemi * (1.0f - velPitch * (1.0f - v.vel)) * env + bendSemi;
                    v.dt = std::fmin(440.0f * fastPow2(semis / 12.0f + rangeOct + tuneOct) / fs_, 0.45f);
                    const float oct = cutBaseOct + keyF * (v.pitch - 60.0f) / 12.0f + envOct * (1.0f - velEnv * (1.0f - v.vel)) * env + lfoOct * lfoV
                                    + velVcf * 3.0f * (v.vel - 0.6f) + aftVcfOct * v.pressS;
                    const float hz = mpc::dsp::clamp(fastPow2(oct), 15.0f, fs_ * 0.42f);
                    v.g = 1.0f - fastExpNeg(kTwoPi * hz / fs_);
                    // PWM: the source (LFO 0..1 or the envelope) narrows the pulse from Pulse Width.
                    const float pwmMod = pwmEnv ? env : (pwmInc > 0.0f ? pwmLfo01 : 0.5f * (lfoV + 1.0f));
                    v.duty = 0.5f - 0.46f * mpc::dsp::clamp(pw + pwmDepth * pwmMod * (1.0f - pw), 0.0f, 1.0f);
                }
                --v.ctrl;

                // ---- DCO ----
                const float w = dco::step(shape, v.osc, v.dt, v.duty);       // 0..1 waves, as the chip makes them
                v.dcm = mpc::dsp::flushDenormal(v.dcm + dcCoef * (w - v.dcm));
                float src = 2.0f * (w - v.dcm);                              // the same level as 1.0's -1..1 waves
                if (wNoise > 0.0f) src += wNoise * rng_.next();

                // ---- 4-pole ladder with soft saturation ----
                const float g = v.g;
                const float u = mpc::dsp::fastTanh(src * 0.5f - k * v.y[3]);
                v.y[0] += g * (u - v.y[0]);
                v.y[1] += g * (mpc::dsp::fastTanh(v.y[0]) - v.y[1]);
                v.y[2] += g * (v.y[1] - v.y[2]);
                v.y[3] += g * (v.y[2] - v.y[3]);

                // ---- VCA ----
                const float amp = (gateMode ? (v.gate ? 1.0f : env) : env) * (1.0f - velVca * (1.0f - v.vel)) * v.atGain;
                mix += v.y[3] * resComp * amp;
            }

            // ---- HPF on the voice sum ----
            hpLp_ = mpc::dsp::flushDenormal(hpLp_ + hpCoef * (mix - hpLp_));
            float x;
            if      (hpf == 0) x = mix + 0.7f * hpLp_;      // bass boost
            else if (hpf == 1) x = mix;
            else               x = mix - hpLp_;
            x *= 0.45f;                                     // six voices' headroom

            // ---- stereo chorus ----
            x = mpc::dsp::flushDenormal(x);
            chorus_.write(x);
            chPh_ += chInc; if (chPh_ >= 1.0f) chPh_ -= 1.0f;
            const float tri = 4.0f * std::fabs(chPh_ - 0.5f) - 1.0f;
            wetL_ = mpc::dsp::flushDenormal(wetL_ + wetLpCoef_ * (chorus_.readLinear(chBase + chSwing * tri) - wetL_));
            wetR_ = mpc::dsp::flushDenormal(wetR_ + wetLpCoef_ * (chorus_.readLinear(chBase - chSwing * tri) - wetR_));
            chMix_ += chMixCoef_ * (chTarget - chMix_);
            const float dryG = 1.0f - 0.3f * chMix_, wetG = 0.7f * chMix_;
            float l = x * dryG + wetL_ * wetG;
            float r = x * dryG + wetR_ * wetG;

            vol_ += volCoef_ * (volTarget - vol_);
            l = mpc::dsp::softClip(l * vol_ * 2.0f);
            r = mpc::dsp::softClip(r * vol_ * 2.0f);
            if (outR != nullptr) { outL[i] = l; outR[i] = r; }
            else outL[i] = 0.5f * (l + r);
        }
        while (ev < ctx.numMidiEvents) handleMidi(ctx.midi[ev++]);
    }

    // Moving the Cutoff or Resonance control takes over again from CC 74 / CC 71.
    void parameterChanged(int index, float plain) override
    {
        if (banks_.parameterChanged(index, plain)) return;
        for (int k = 0; k < 2; ++k)
            if (index == kProgStep_[k])
            {
                if (plain >= 0.5f)
                {
                    banks_.stepLoaded(k ? 1 : -1, index, currentProgram());
                    arrowAt_[k].store(nowMs(), std::memory_order_relaxed);
                }
                return;
            }
        noteTouch(index);
        if (index == kCutoff) cutCc_ = -1.0f;
        else if (index == kRes) resCc_ = -1.0f;
    }

    bool formatValue(int index, float v, std::string& out) override
    {
        if (banks_.formatValue(index, out)) return true;
        char b[24];
        if (index == kPwmRate)
        {
            if (v < 0.5f) { out = "LFO"; return true; }
            std::snprintf(b, sizeof(b), "%.2f Hz", 0.1f * std::pow(2.0f, v * 0.08f));
            out = b; return true;
        }
        if (index == kCutoff)
        {
            const float hz = cutoffHz(v * 0.01f);
            if (hz >= 1000.0f) std::snprintf(b, sizeof(b), "%.1f kHz", hz / 1000.0f); else std::snprintf(b, sizeof(b), "%.0f Hz", hz);
            out = b; return true;
        }
        if (index == kPorta && v < 0.005f) { out = "Off"; return true; }
        if (index == kLfoDelay && v < 0.005f) { out = "Off"; return true; }
        if ((index == kEnvAmt || index == kEnvPitch) && v > 0.0f)
        {
            std::snprintf(b, sizeof(b), index == kEnvAmt ? "+%.0f %%" : "+%.1f st", v);
            out = b; return true;
        }
        return false;
    }

private:
    static mpc::PluginInfo makeInfo()
    {
        mpc::PluginInfo info;
        info.name         = "AlphaBox";
        info.vendor       = "Frogspasm";   // must match plugin.json "manufacturer"
        info.uniqueId     = MPC_FOURCC(kUid[0], kUid[1], kUid[2], kUid[3]);   // must match plugin.json "uid"
        info.version      = 1800;           // 1.8.0
        info.isInstrument = true;
        info.numInputs    = 0;
        info.numOutputs   = 2;
        info.tailSamples  = 0;
        return info;
    }

    static constexpr char kUid[5] = "FMOg";

    // Where mpc::Banks keeps the user's banks: <drive>/Plugin Banks/AlphaBox beside "VST2 Plugins", else <plugin>/User Banks.
    static std::string userBankFolder()
    {
        namespace fs = std::filesystem;
        const std::string folder = mpc::pluginFolder();
        const fs::path parent = folder.empty() ? fs::path() : fs::path(folder).parent_path();
        if (!parent.empty() && parent.filename().string() == "VST2 Plugins")
            return parent.parent_path().generic_string() + "/Plugin Banks/AlphaBox";
        return (folder.empty() ? std::string(".") : folder) + "/User Banks";
    }

    int add(const mpc::Param& p, float def) { (void)def; return addParam(p); }
    void preset(const char* name, std::initializer_list<std::pair<int, float>> changes)
    {
        std::vector<float> v;                       // every parameter's default, then the changes
        for (int i = 0; i < numParams(); ++i) v.push_back(param(i).def);
        for (const std::pair<int, float>& c : changes) if (c.first >= 0 && c.first < (int)v.size()) v[(size_t)c.first] = c.second;
        addProgram(name, v);
    }

    void startVoice(int vi, int note, int vel)
    {
        if (vi < 0 || vi >= kNumVoices) return;
        Voice& v = voices_[vi];
        // the envelope's times, scaled by Env Key (higher notes are faster)
        const float keyScale = std::pow(2.0f, -get(kEnvKey) * 0.01f * (float)(note - 60) / 24.0f);
        v.env.t[0] = get(kT1) * 0.001f * keyScale; v.env.t[1] = get(kT2) * 0.001f * keyScale;
        v.env.t[2] = get(kT3) * 0.001f * keyScale; v.env.t[3] = get(kT4) * 0.001f * keyScale;
        v.env.l[0] = get(kL1) * 0.01f; v.env.l[1] = get(kL2) * 0.01f; v.env.l[2] = get(kL3) * 0.01f;
        const bool wasSilent = v.env.stage == 0;
        v.note = note;
        v.vel = (float)vel / 127.0f;
        v.target = (float)note;
        if (get(kPorta) <= 0.001f) v.pitch = (float)note;
        else if (!(keyMode_ != 0 && !wasSilent)) v.pitch = lastPitch_ >= 0.0f ? lastPitch_ : (float)note;
        // (Mono / Legato with the voice still sounding: glide on from where the pitch is now)
        v.press = 0.0f;
        lastPitch_ = (float)note;
        if (wasSilent)
        {
            v.osc.reset(); v.y[0] = v.y[1] = v.y[2] = v.y[3] = 0.0f; v.lfoAge = 0.0f;
            // start the DC blocker on the wave's average, so a note does not begin with a thump
            dco::Shape sh;
            makeShape(sh, get(kSaw) * 0.01f, get(kPulse) * 0.01f, get(kSub) * 0.01f * 0.8f);
            v.duty = 0.5f - 0.46f * mpc::dsp::clamp(get(kPw) * 0.01f, 0.0f, 1.0f);
            v.dcm = sh.mean(v.duty);
        }
        else v.lfoAge = 0.0f;
        v.gate = true;
        v.ctrl = 0;
        v.env.on();
    }
    // The waveform choice. Sub Wave 0 with an old project's Sub Type of "2 Oct" or "Pulse" keeps that project's sound.
    void makeShape(dco::Shape& sh, float wSaw, float wPulse, float wSub) const
    {
        sh.saw = 1 + getInt(kSawWave_); sh.pulse = 1 + getInt(kPulseWave_); sh.sub = getInt(kSubWave_);
        if (sh.sub == 0) { const int old = getInt(kSubType); sh.sub = old == 1 ? 4 : (old == 2 ? 2 : 0); }
        sh.wSaw = wSaw; sh.wPulse = wPulse; sh.wSub = wSub;
        sh.prepare();
    }
    void releaseVoice(int vi)
    {
        if (vi < 0 || vi >= kNumVoices) return;
        Voice& v = voices_[vi];
        v.gate = false;
        v.env.t[3] = get(kT4) * 0.001f * std::pow(2.0f, -get(kEnvKey) * 0.01f * (float)(v.note - 60) / 24.0f);
        v.env.off();
    }
    // 1.6: Mono and Legato. Voice 0 plays the newest key held; the keys held are kept newest last (no allocation).
    void monoNoteOn(int note, int vel)
    {
        removeHeld(note);
        if (nHeld_ == kMaxHeld) { for (int i = 1; i < kMaxHeld; ++i) held_[i - 1] = held_[i]; --nHeld_; }
        held_[nHeld_++] = note;
        Voice& v = voices_[0];
        if (keyMode_ == 2 && v.gate && nHeld_ > 1) moveMono(note);   // legato: the pitch moves, the envelope runs on
        else startVoice(0, note, vel);
    }
    void monoNoteOff(int note)
    {
        if (!removeHeld(note)) return;
        Voice& v = voices_[0];
        if (!v.gate || note != v.note) return;          // an older key let go: the sounding one plays on
        if (nHeld_ > 0)
        {
            const int back = held_[nHeld_ - 1];         // back to the newest key still held
            if (keyMode_ == 2) moveMono(back);
            else startVoice(0, back, (int)(v.vel * 127.0f + 0.5f));
        }
        else if (!monoSustain_) releaseVoice(0);
    }
    void moveMono(int note)
    {
        Voice& v = voices_[0];
        v.note = note; v.target = (float)note; v.press = 0.0f;
        if (get(kPorta) <= 0.001f) v.pitch = (float)note;
        lastPitch_ = (float)note;
        v.ctrl = 0;
    }
    bool removeHeld(int note)
    {
        for (int i = 0; i < nHeld_; ++i)
            if (held_[i] == note) { for (int j = i + 1; j < nHeld_; ++j) held_[j - 1] = held_[j]; --nHeld_; return true; }
        return false;
    }

    void handleMidi(const mpc::MidiEvent& e)
    {
        if (e.isNoteOn())
        {
            const int note = e.note();
            if (note < 0 || note > 127) return;
            if (keyMode_ != 0) { monoNoteOn(note, e.velocity()); return; }
            const int vi = alloc_.noteOn(note, e.velocity());
            startVoice(vi, note, e.velocity());
        }
        else if (e.isNoteOff())
        {
            if (keyMode_ != 0) monoNoteOff(e.note());
            else releaseVoice(alloc_.noteOff(e.note()));
        }
        else if (e.isAllNotesOff())
        {
            alloc_.allNotesOff([this](int v) { releaseVoice(v); });
            if (keyMode_ != 0) { nHeld_ = 0; if (voices_[0].gate) releaseVoice(0); }
        }
        else if (e.isAftertouch()) chanPress_ = (float)e.data[1] / 127.0f;                  // channel pressure
        else if (e.status() == 0xA0)                                                       // poly pressure: its key's voice
        {
            for (Voice& v : voices_) if (v.gate && v.note == e.data[1]) v.press = (float)e.data[2] / 127.0f;
        }
        else if (e.isPitchBend()) alloc_.setPitchBend(e.pitchBend());
        else if (e.isController())
        {
            const float v = (float)e.controllerValue() / 127.0f;
            if      (e.controller() == 1)  modCc_ = v;
            else if (e.controller() == 64)
            {
                const bool down = e.controllerValue() >= 64;
                alloc_.setSustain(down, [this](int vi) { releaseVoice(vi); });
                monoSustain_ = down;
                if (!down && keyMode_ != 0 && nHeld_ == 0 && voices_[0].gate) releaseVoice(0);
            }
            else if (e.controller() == 71) resCc_ = v;
            else if (e.controller() == 74) cutCc_ = v;
        }
    }

    // ---- the screen overlay (1.3) ----
    // The pages as the overlay draws them: the same places as ui.json, the same headings as art.py. Where each
    // control goes on screen is in alpha_layout.h (screen_layout.py).
    std::vector<ascreen::Page> screenPages() const
    {
        using ascreen::Ctl; using ascreen::W;
        auto K = [](int p) { return Ctl{W::Knob, p}; };
        auto F = [](int p) { return Ctl{W::Fader, p}; };
        auto S = [](int p) { return Ctl{W::Switch, p}; };
        auto M = [](int p) { return Ctl{W::Menu, p}; };
        std::vector<ascreen::Page> v(4);
        v[0].rows = 4;
        v[0].row[0] = {"Mixer",       {F(kSaw), F(kPulse), F(kSub), F(kNoise)}};
        v[0].row[1] = {"Waveforms",   {M(kSawWave_), M(kPulseWave_), M(kSubWave_), S(kRange)}};
        v[0].row[2] = {"Pulse width", {K(kPw), K(kPwmDepth), S(kPwmSrc), K(kTune)}};
        v[0].row[3] = {"Pitch",       {K(kLfoPitch), K(kEnvPitch), K(kPorta), K(kBendRange)}};
        v[1].rows = 3;
        v[1].row[0] = {"Low-pass filter",            {K(kCutoff), K(kRes), K(kEnvAmt), K(kLfoVcf)}};
        v[1].row[1] = {"Tracking, high-pass and amp", {K(kKeyFollow), S(kHpf), S(kVcaMode), K(kVolume)}};
        v[1].row[2] = {"Velocity (dynamics)",        {K(kVelPitch_), K(kVelEnv_), K(kVelVcf), K(kVelVca)}};
        v[2].rows = 2;
        v[2].row[0] = {"Times",  {F(kT1), F(kT2), F(kT3), F(kT4)}};
        v[2].row[1] = {"Levels", {F(kL1), F(kL2), F(kL3), K(kEnvKey)}};
        v[3].rows = 3;
        v[3].row[0] = {"LFO",            {K(kLfoRate), K(kLfoDelay), S(kLfoWave), K(kModWheel)}};
        v[3].row[1] = {"Chorus and PWM", {S(kChorus), K(kChorusRate), K(kChorusDepth), K(kPwmRate)}};
        v[3].row[2] = {"Aftertouch and keys", {K(kAftVib_), K(kAftVcf_), K(kAftVca_), S(kKeyMode_)}};
        return v;
    }

    // A value as the overlay shows it: the plugin's own text, with the unit.
    std::string valueText(int i) override
    {
        std::string s;
        const float v = get(i);
        if (formatValue(i, v, s)) return s;
        const mpc::Param& p = param(i);
        s = p.display(v);
        if (!p.unit.empty() && (p.kind == mpc::Param::Kind::Float || p.kind == mpc::Param::Kind::Int)) s += " " + p.unit;
        return s;
    }

    // The LCD: the touched control's name and value for 2.2 s, else the program (number and name) and its bank.
    void lcd(std::string& left, std::string& right) override
    {
        const int a = activeParam();
        if (a >= 0) { left = ascreen::upper(param(a).name); right = ascreen::upper(valueText(a)); return; }
        std::string bank, name;
        int slot = 0;
        const int got = banks_.loadedProgram(bank, slot, name);
        if (got == 1) { lcdBank_ = bank; lcdName_ = name; lcdSlot_ = slot; }
        else if (got == 0) { lcdBank_ = "AlphaBox"; lcdName_ = programName(currentProgram()); lcdSlot_ = currentProgram() + 1; }
        char num[8];
        std::snprintf(num, sizeof(num), "%02d", lcdSlot_);
        left = std::string(num) + " " + ascreen::upper(lcdName_);
        right = ascreen::upper(lcdBank_.substr(0, 16));
    }

    // 1.5: an LCD arrow lights for a moment after a tap.
    int lcdArrowLit() override
    {
        const int64_t now = nowMs();
        for (int k = 0; k < 2; ++k)
            if (now - arrowAt_[k].load(std::memory_order_relaxed) < 180) return k;
        return -1;
    }

    int activeParam() override
    {
        const int i = touched_.load(std::memory_order_relaxed);
        return (i >= 0 && nowMs() - touchedAt_.load(std::memory_order_relaxed) < 2200) ? i : -1;
    }

    // A control was changed (any thread; no locks, no allocation). Many at once is a program load: shown as none.
    void noteTouch(int index)
    {
        const bool sound = index < kNumParams || index == kSawWave_ || index == kPulseWave_ || index == kSubWave_
                        || index == kAftVib_ || index == kAftVcf_ || index == kAftVca_ || index == kKeyMode_
                        || index == kVelPitch_ || index == kVelEnv_;
        if (!sound || index == kScreenDraw_) return;
        const int64_t now = nowMs();
        if (now < quietUntil_.load(std::memory_order_relaxed)) return;
        const int last = touched_.load(std::memory_order_relaxed);
        if (last >= 0 && last != index && now - touchedAt_.load(std::memory_order_relaxed) < 40)
        {
            touched_.store(-1, std::memory_order_relaxed);
            quietUntil_.store(now + 300, std::memory_order_relaxed);
            return;
        }
        touchedAt_.store(now, std::memory_order_relaxed);
        touched_.store(index, std::memory_order_relaxed);
    }

    int kSawWave_ = -1, kPulseWave_ = -1, kSubWave_ = -1;
    dco::Shape shape_;
    float fs_ = 44100.0f;
    mpc::dsp::VoiceAllocator<kNumVoices> alloc_;
    Voice voices_[kNumVoices];
    Rng   rng_;
    mpc::dsp::DelayLine chorus_;
    float lfoPh_ = 0.0f, lfoHold_ = 0.0f, chPh_ = 0.0f, pwmPh_ = 0.0f;
    mpc::Banks banks_;
    float lastPitch_ = -1.0f, modCc_ = 0.0f, resCc_ = -1.0f, cutCc_ = -1.0f;
    float hpLp_ = 0.0f, wetL_ = 0.0f, wetR_ = 0.0f, wetLpCoef_ = 0.5f;
    float chMix_ = 1.0f, chMixCoef_ = 0.01f;
    float vol_ = 0.75f, volCoef_ = 0.01f;
    int kScreenDraw_ = -1;
    int kAftVib_ = -1, kAftVcf_ = -1, kAftVca_ = -1, kKeyMode_ = -1;   // 1.6
    int kVelPitch_ = -1, kVelEnv_ = -1;                                 // 1.7
    static constexpr int kMaxHeld = 16;
    int   held_[kMaxHeld] = {}, nHeld_ = 0;    // Mono / Legato: the keys held, newest last
    int   keyMode_ = 0;                        // the Key Mode the notes are being played in (0 Poly, 1 Mono, 2 Legato)
    bool  monoSustain_ = false;
    float chanPress_ = 0.0f;                   // channel aftertouch 0..1
    int kProgStep_[2] = {-1, -1};                 // 1.5: Prog Prev, Prog Next
    std::atomic<int64_t> arrowAt_[2] = {{0}, {0}};
    std::atomic<int> touched_{-1};
    std::atomic<int64_t> touchedAt_{0}, quietUntil_{0};
    std::string lcdBank_ = "AlphaBox", lcdName_ = "Init";   // the overlay thread's own
    int lcdSlot_ = 1;
    std::unique_ptr<ascreen::Screen> screen_;
    ovl::Overlay overlay_;                       // last: its worker uses everything above
};

// This macro creates the exported VSTPluginMain entry point. Keep it last.
MPC_PLUGIN_ENTRY(AlphaBox)
