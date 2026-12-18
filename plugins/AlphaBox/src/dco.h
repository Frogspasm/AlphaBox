// dco.h - AlphaBox's oscillator (1.2): the Alpha Juno's set of waveforms, built the way its DCO chip is described as building
// them. One phase drives a ramp and square waves at the pitch, one octave up and three octaves up, plus the sub-oscillator
// squares one and two octaves down (counted off the main phase, so everything stays locked together). The variants are
// made by "chopping": a wave is switched to zero while another square is low. Each wave runs from 0 to 1, as the chip's
// outputs do; the voice takes the DC off afterwards, as the coupling capacitors in front of the filter do.
//
// Sources for the shapes (no code or data from them): the MKS-50 owner's manual (PW/PWM acts only on Pulse 3 and Saw 3;
// the sub is one or two octaves down) and a scope reading of the waveform chart printed on the Alpha Juno's panel
// (KVR Audio forum, "Roland Alpha Juno-2 pwm sawtooth", 2014). Shapes marked GUESS are not described in either and follow
// the same chopper pattern.
//
//   Saw 1  the ramp                               Pulse 1  square
//   Saw 2  ramp chopped by the square at +1 oct   Pulse 2  square chopped by the square at +3 oct     GUESS
//   Saw 3  ramp chopped by a pulse at +1 oct      Pulse 3  pulse, width from PW/PWM
//          whose width follows PW/PWM (the "hoover" saw)
//   Saw 4  ramp chopped by the square at +3 oct
//   Saw 5  ramp chopped by both
//   Sub 0  square, 1 oct down                     Sub 3  1 oct down, chopped by the square at +1 oct
//   Sub 1  1 oct down, chopped at +3 oct  GUESS   Sub 4  square, 2 oct down
//   Sub 2  1 oct down, chopped by the square      Sub 5  2 oct down, chopped by the square at pitch  GUESS
//          at pitch (a 25 % pulse)
//
// Aliasing: every jump in the summed wave gets a two-sample polyBLEP correction. The jump's position is known exactly (the
// edges sit on a fixed grid of the period, or at the pulse width), and its height is measured from the wave itself on
// either side of the edge, so any combination of waves is corrected with one piece of code. The output is one sample late.
#pragma once

#include <cmath>
#include <cstdint>

namespace dco {

struct Shape
{
    int   saw = 1, pulse = 3, sub = 0;          // Saw 1-5, Pulse 1-3, Sub 0-5, numbered as on the Alpha Juno
    float wSaw = 1.0f, wPulse = 0.0f, wSub = 0.0f;
    float grid = 0.5f;                          // the fixed edges sit at multiples of this (a fraction of the period)
    bool  duty0 = false, duty1 = false;         // Pulse 3 (edge at the width) / Saw 3 (edges at half the width, +1 oct)

    void prepare()
    {
        const bool x3 = (wSaw > 0.0f && (saw == 4 || saw == 5)) || (wPulse > 0.0f && pulse == 2) || (wSub > 0.0f && sub == 1);
        const bool x1 = (wSaw > 0.0f && (saw == 2 || saw == 5)) || (wSub > 0.0f && sub == 3);
        grid  = x3 ? 0.0625f : (x1 ? 0.25f : 0.5f);
        duty0 = wPulse > 0.0f && pulse == 3;
        duty1 = wSaw > 0.0f && saw == 3;
    }

    // The summed wave at phase t (0..1) of period number c. duty: the pulse's high part, 0.5 = square.
    float value(float t, uint32_t c, float duty) const
    {
        float f2 = t * 2.0f; if (f2 >= 1.0f) f2 -= 1.0f;
        float f8 = t * 8.0f; f8 -= (float)(int)f8;
        const bool sq0 = t < 0.5f, sq1 = f2 < 0.5f, sq3 = f8 < 0.5f;
        float out = 0.0f;
        if (wSaw > 0.0f)
        {
            bool on = true;
            switch (saw)
            {
                case 2: on = sq1; break;
                case 3: on = f2 < duty; break;
                case 4: on = sq3; break;
                case 5: on = sq1 && sq3; break;
                default: break;
            }
            if (on) out += wSaw * t;
        }
        if (wPulse > 0.0f)
        {
            const bool on = pulse == 1 ? sq0 : (pulse == 2 ? (sq0 && sq3) : t < duty);
            if (on) out += wPulse;
        }
        if (wSub > 0.0f)
        {
            const bool d1 = (c & 1u) == 0u, d2 = (c & 3u) < 2u;      // squares 1 and 2 octaves down
            bool on;
            switch (sub)
            {
                case 1: on = d1 && sq3; break;
                case 2: on = d1 && sq0; break;
                case 3: on = d1 && sq1; break;
                case 4: on = d2; break;
                case 5: on = d2 && sq0; break;
                default: on = d1; break;
            }
            if (on) out += wSub;
        }
        return out;
    }

    // The average of the wave over the sub's longest cycle (4 periods), for starting the voice's DC blocker in place.
    float mean(float duty) const
    {
        float s = 0.0f;
        for (int i = 0; i < 128; ++i) s += value(((float)(i & 31) + 0.5f) / 32.0f, (uint32_t)(i >> 5), duty);
        return s / 128.0f;
    }
};

struct State
{
    float    ph = 0.0f;       // main phase, 0..1
    uint32_t cnt = 0;         // periods counted, for the sub-oscillator
    float    held = 0.0f;     // the previous sample, waiting for its share of the next edge's correction
    void reset() { ph = 0.0f; cnt = 0; held = 0.0f; }
};

// One sample: advance by dt (cycles per sample, below 0.5) and return the band-limited wave, one sample late.
inline float step(const Shape& s, State& st, float dt, float duty)
{
    const float t0 = st.ph, t1 = t0 + dt;
    uint32_t c1 = st.cnt;
    float tn = t1;
    if (tn >= 1.0f) { tn -= 1.0f; ++c1; }
    float cur = s.value(tn, c1, duty), held = st.held;

    // A jump at phase e (t0 < e <= t1; e >= 1 is in the next period): spread it over this sample and the one before.
    auto edge = [&](float e) {
        float ea = e - 1e-5f, eb = e + 1e-5f;
        uint32_t ca = st.cnt, cb = st.cnt;
        if (ea >= 1.0f) { ea -= 1.0f; ++ca; }
        if (eb >= 1.0f) { eb -= 1.0f; ++cb; }
        const float h = s.value(eb, cb, duty) - s.value(ea, ca, duty);
        if (h == 0.0f) return;
        const float d = (t1 - e) / dt;                 // how long ago the edge was, 0..1 samples
        cur  += h * (d - 0.5f * d * d - 0.5f);
        held += h * (0.5f * d * d);
    };
    const float g = s.grid;
    for (int k = (int)(t0 / g) + 1, k1 = (int)(t1 / g); k <= k1; ++k) edge((float)k * g);
    // edges at the pulse width; skipped where they fall on the grid, which has already counted them
    auto widthEdge = [&](float p) {
        const float r = p / g;
        if (std::fabs(r - std::floor(r + 0.5f)) * g < 2e-5f) return;
        if (p > t0 && p <= t1) edge(p);
        else if (p + 1.0f > t0 && p + 1.0f <= t1) edge(p + 1.0f);
    };
    if (s.duty0) widthEdge(duty);
    if (s.duty1) { widthEdge(0.5f * duty); widthEdge(0.5f + 0.5f * duty); }

    st.ph = tn; st.cnt = c1; st.held = cur;
    return held;
}

} // namespace dco
