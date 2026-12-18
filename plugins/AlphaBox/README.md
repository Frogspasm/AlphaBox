# AlphaBox

A 6-voice polyphonic synth for the Akai MPC by Frogspasm, inspired by the Roland Alpha Juno-1's architecture:
one DCO per voice, a resonant low-pass and a high-pass filter, a 4-stage envelope, one LFO and a chorus.
It contains no code, samples or data from any Roland product, and its values are not the hardware's 0-127 scales.

## Signal flow

Per voice: DCO (saw + pulse + sub, each one of the Alpha Juno's waveform variants, + noise mixer) -> 4-pole resonant ladder low-pass -> VCA (envelope or gate, x velocity).
Voices are summed -> HPF (Boost / Flat / HP 1 / HP 2) -> stereo chorus -> Volume.

## Parameters

| # | Name | Range | What it does |
|---|---|---|---|
| 0 | Volume | 0-100 % | Output level |
| 1 | Range | 32' 16' 8' 4' | DCO octave (1.1: was 16'-2') |
| 2 | Tune | +-50 ct | Fine tune |
| 3-6 | Saw, Pulse, Sub, Noise | 0-100 % | Source mixer |
| 7 | Pulse Width | 0-100 % | 0 % = square, higher = narrower. Acts only on Pulse Wave 3 and Saw Wave 3 (1.2) |
| 8 | PWM Depth | 0-100 % | How far the PWM source narrows the pulse |
| 9 | PWM Source | LFO / ENV | What moves the pulse width |
| 10 | Sub Type | 1 Oct / 2 Oct / Pulse | 1.0-1.1 only, no longer on screen. Kept so old projects sound the same: it is used while Sub Wave is 0 |
| 11 | LFO Pitch | 0-100 % | Vibrato on a curve: 25 % = 0.2 st, 50 % = 1.5 st, 100 % = 12 st (1.1) |
| 12 | Env Pitch | +-12 st | Envelope to pitch |
| 13 | Bend Range | 0-12 st | Pitch-bend range |
| 14 | Portamento | Off-2 s | Glide from the last played note |
| 15 | Cutoff | 20 Hz-18 kHz | Low-pass cutoff (shown at C4) |
| 16 | Resonance | 0-100 % | Self-oscillates near the top |
| 17 | Env Amount | +-100 % | Envelope to cutoff, up to +-6 octaves; negative inverts |
| 18 | LFO Filter | 0-100 % | LFO to cutoff, up to +-3 octaves |
| 19 | Key Follow | 0-100 % | Cutoff tracking (100 % = 1 oct/oct) |
| 20 | HPF | Boost / Flat / HP 1 / HP 2 | Bass shelf at ~120 Hz, off, 6 dB/oct cut at ~250 Hz or ~700 Hz |
| 21 | Vel Filter | 0-100 % | Velocity to cutoff |
| 22 | VCA Mode | ENV / GATE | GATE holds full level while the key is down, then uses T4 |
| 23 | Vel Amp | 0-100 % | Velocity to level |
| 24-30 | T1 Attack, L1, T2, L2, T3, L3 Sustain, T4 Release | 1 ms-10 s / 0-100 % | 4-stage envelope: T1 to L1, T2 to L2, T3 to L3, hold, T4 to zero |
| 31 | Env Key | 0-100 % | Higher notes run the envelope faster |
| 32 | LFO Rate | 0.05-30 Hz | |
| 33 | LFO Delay | Off-5 s | Per-voice fade-in of the LFO after each note |
| 34 | LFO Wave | Tri / Square / Saw / Random | |
| 35 | Mod Wheel | 0-100 % | Extra vibrato from CC 1 at full |
| 36 | Chorus | Off / On | Stereo chorus |
| 37 | Chorus Rate | 0.1-10 Hz | |
| 38 | Chorus Depth | 0-100 % | |
| 39 | PWM Rate | LFO, 0.1-25 Hz | 1.1. LFO: PWM follows the LFO. Higher: PWM has its own triangle LFO, as on the Alpha Juno |

After these come the BANKS page's parameters (`framework/mpc_banks.h`), then (1.2):

| Name | Choices | What it does |
|---|---|---|
| Saw Wave | 1 Saw, 2 Comb, 3 PWM, 4 Comb3, 5 Comb13 | The Alpha Juno's five saws: plain; chopped by a square 1 octave up; chopped by a pulse 1 octave up whose width follows Pulse Width / PWM (the "hoover" saw); chopped by a square 3 octaves up; chopped by both squares |
| Pulse Wave | 1 Square, 2 Comb3, 3 PWM | Square; square chopped by a square 3 octaves up (**guess**); pulse with Pulse Width / PWM |
| Sub Wave | 0-5 | 0 square 1 oct down; 1 the same chopped 3 octaves up (**guess**); 2 chopped by the square at pitch (a 25 % pulse); 3 chopped by the square 1 octave up; 4 square 2 oct down; 5 that chopped by the square at pitch (**guess**) |

The waves are numbered as on the Alpha Juno, all run off one phase (so they stay locked together, as the hardware's do), and are made from 0 to 1 with the DC taken off afterwards, as the chip's outputs are. Sources: the MKS-50 owner's manual and a scope reading of the waveform chart on the Alpha Juno's panel, posted on the KVR Audio forum. The three marked **guess** are not described in either, so they follow the same chopping pattern. Every jump is anti-aliased (two-sample polyBLEP); the code is in `src/dco.h`.

## Aftertouch and Key Mode (1.6)

On the LFO-FX page, row "Aftertouch and keys" (parameters appended after Prog Next):

| Name | Range | What it does |
|---|---|---|
| Aft Vibrato | 0-100 % | Pressure adds vibrato, on the same curve as LFO Pitch (the Alpha Juno-2's DCO aftertouch) |
| Aft Filter | 0-100 % | Pressure opens the cutoff, up to +3 octaves (VCF aftertouch) |
| Aft Level | 0-100 % | Pressure raises the level, up to +6 dB (VCA aftertouch) |
| Key Mode | Poly / Mono / Legato | Poly: 6 voices. Mono: one voice, the newest key wins and the envelope restarts on every key. Legato: as Mono, but a key played while another is held only moves the pitch (gliding by Portamento) and the envelope runs on. Letting go of a key goes back to the newest key still held |

Pressure is channel aftertouch or poly aftertouch (each key's own, from the MPC's pads), whichever is higher for a
voice, smoothed over about 15 ms. The depths' scales (+3 octaves, +6 dB) are **guesses**: the Alpha Juno's are not
published. Programs and banks hold all four; .syx tones fill in the three aftertouch depths (Key Mode is a
performance setting, not part of a tone, so converted banks are Poly). Built-in programs: Sub Bass is Legato with a
short glide; Poly Brass, PWM Strings and Pluck Keys respond to pressure.

## Velocity: the Alpha Juno's "dynamics" (1.7)

On the VCF-VCA page, row "Velocity (dynamics)". Its rows are now Low-pass filter; Key Follow, HPF, VCA Mode and
Volume; and the four velocity controls (Vel Filter and Vel Amp moved here; the Q-Links follow the rows).

| Name | Range | What it does |
|---|---|---|
| Vel Pitch | 0-100 % | New. Velocity scales how far the envelope bends the pitch (Env Pitch): at 100 % a note at velocity 0 gets none of it, one at 127 all of it (the DCO envelope's "with dynamics") |
| Vel Env | 0-100 % | New. The same for the envelope's push on the cutoff (Env Amount): the VCF envelope's "with dynamics" |
| Vel Filter | 0-100 % | Velocity moves the cutoff itself, envelope or not |
| Vel Amp | 0-100 % | Velocity to level: the VCA's "with dynamics" |

.syx tones whose DCO or VCF envelope is "with dynamics" get Vel Pitch or Vel Env at 70 % (a **guess** at the
hardware's amount) and no longer Vel Filter (conversion 4: older converted banks are converted again).

## Screen Draw (1.3)

Screen Draw picks how the pages DCO, VCF-VCA, ENV and LFO-FX look. Since 1.5.1 it has no switch on the pages and is
not saved: every load starts on Overlay, and the skin is only the automatic fallback.

- **Overlay** (the default): the plugin draws them itself, as real pixels laid over the MPC's screen, in the web
  version's style: its fonts (Barlow Condensed, Barlow, and VT323 for the green LCD), its knobs, faders, choice buttons
  and list boxes, and the LCD across the top, which shows the program number, name and bank, or the control being
  changed and its value. The skin's own controls are hidden; clear copies of them take the touches, so everything
  is touched, dragged and Q-Linked as before. Pop-ups (a list, a value editor) and the BANKS page hide the drawing.
- **Skin**: the 1.2.1 skin, drawn by the MPC, used only when the overlay cannot draw.

With no screen to draw on (the MPC desktop
software, the host simulator) the plugin turns it back to Skin by itself. The drawing uses the screen overlay of
`plugins/AcidScope` (`src/screen_overlay.h`, unchanged) and `src/alpha_screen.h`; the glyphs in `src/alpha_fonts.h`
are made by `make_fonts.py` from `fonts/`. A page picture is redrawn only where a value changed (a few ms on a desktop
core for a whole page, well under one for a control); each frame copies it to the screen at 30 frames a second.
Screen Draw is not part of programs, banks or the project, and it is not automatable.

Layout (1.4): the rows are not tied to the skin's 4 x 4 slot grid. `screen_layout.py` gives each row the height its
controls need, as the web page does (faders tall, list fields short), shares the page's spare height out (the ENV
page's faders are 226 px tall, the DCO mixer's 107 px), and from that one layout writes `src/alpha_layout.h` (what the
plugin draws), the clear twins' `touch` boxes, each skin control's `dy` and each page's `qlinkBounds` in `ui.json`;
`art.py` draws the skin's headings at the same rows. After changing the layout run
`python plugins/AlphaBox/screen_layout.py`, then `art.py`, then build.

Program arrows (1.5): the LCD is 40 px tall, with an arrow on each side. They step to the previous and next program
of the bank that is loaded (wrapping round, skipping empty slots), from any of the four pages, without going to
BANKS. With nothing loaded from a bank, they step through the built-in programs from the one the MPC's preset menu
picked. They are two momentary parameters, Prog Prev and Prog Next (stateless: not saved, not in programs or
banks), tapped through clear buttons the skin shows only in Overlay mode (`drawnButtons` in `ui.json`, written by
`screen_layout.py`); `mpc::Banks::stepLoaded()` does the stepping and puts them back to Off. In Skin mode there is
no LCD and so no arrows: use the BANKS page.

MIDI: notes and velocity, pitch bend, CC 1 mod wheel, CC 64 sustain, CC 71 resonance, CC 74 cutoff (moving the
on-screen control takes over again), channel and poly aftertouch (1.6), all notes off.

## Programs

Init, Poly Brass, Chorus Pad, Hoover, Sub Bass, PWM Strings, Pluck Keys, Reso Sweep.

## Banks and .SYX files (1.1, updated in 1.2)

The **BANKS** page lists the built-in programs (bank "AlphaBox"), factory banks and your own banks; tap one to load it, and SAVE / SAVE NEW to keep your sounds.

To use Alpha Juno-1, Alpha Juno-2 or MKS-50 sounds:

1. Copy your `.syx` files to the drive the plugin is on, into `Plugin Banks/AlphaBox/` (a `Plugin Banks` folder beside `VST2 Plugins` at the root of the drive; create it if it is not there).
2. Load AlphaBox (or reload it). Each `.syx` becomes a bank of the same name on the BANKS page, with the tones' own names.

Read: 64-tone bulk dumps (16 messages of 266 bytes, the usual bank file) and single tones (APR messages, any number in one file). MKS-50 patch and chord dumps hold performance settings, not sounds, and are skipped. A `.syx` is converted once, into `<name>.txt` beside it; delete that `.txt` to convert the file again. A bank you have saved over is never overwritten. 1.2 converts banks made by 1.1 again, with the new waveforms and the HPF fix, 1.6 and 1.7 convert older banks again for the aftertouch depths and the dynamics, unless you have saved over them.

The tone format was checked on 27 real banks (1,728 tones): every name and value decodes. The **sound** is an approximation, because AlphaBox is not an Alpha Juno model:

- Taken over directly: the waveforms (Saw 1-5, Pulse 1-3, Sub 0-5; 1.2), HPF 0-3 (0 = bass boost, 1 = flat; 1.1 put these one step too high), cutoff, resonance, env and LFO amounts to the filter and pitch (env modes "inverted" flip the sign), key follow, the four envelope times and three levels, env key follow, LFO rate and delay, chorus on/off and rate, PW/PWM depth and rate, range, sub and noise levels, bender range, VCA gate mode.
- Guessed: the scales of times and rates (0-127 to ms and Hz), the three waveforms marked guess above, the HPF frequencies, "dynamics" modes = velocity to filter or level, VCA level = Volume.
- Aftertouch depths (1.6): DCO, VCF and VCA aftertouch become Aft Vibrato, Aft Filter and Aft Level.
- "With dynamics" (1.7): the DCO and VCF envelopes' set Vel Pitch / Vel Env to 70 %, the VCA's Vel Amp to 60 %.
- Chorus depth is fixed at 60 %.

AlphaBox ships no banks converted from .syx files found online.

### Factory bank FROGSPASM (1.8)

One read-only factory bank, `Content/Banks/FROGSPASM.txt`, 64 programs on four pages of the BANKS page. Slot 1 is the
owner's own patch; slots 2-64 were written for AlphaBox (none copied from an Alpha Juno bank) by `make_bank.py`, which
also sets their volumes so the bank plays at an even loudness. They use the 1.6 / 1.7 additions: aftertouch on leads,
pads and brass, Key Mode Mono / Legato on leads and basses, and Vel Env / Vel Pitch on basses, plucks and drums.

| Slots | |
|---|---|
| 1-16 | Leads: the owner's hoover, saw, square, pulse and comb leads, a rave hoover, resonant, flute, brass, octave trill, wah, sine, bend and random-filter leads |
| 17-32 | Basses: punch, sub, squelch, plucked, comb, rubber, wobble, two-octave, fingered, slap, growl, glide, 16', backwards and organ basses |
| 33-48 | Pads, strings, brass and organ: warm, string machine, slow strings, choir, brass section, soft brass, resonant sweep, glass, drone, PWM, shimmer, combo and percussive organ, rising, vowel and space pads |
| 49-64 | Keys, plucks, bells, effects and drums: electric piano, clav, harpsichord, plucks, mallet, bell, music box, stabs, laser, tom, snare, storm drone, siren and bleeps |

To change the bank, edit `make_bank.py` and run it (`python plugins/AlphaBox/make_bank.py`); slot 1 is kept as saved.

The phone/browser version reads the same files with a Load .SYX button and the same conversion.

## What it is and isn't

- Works: everything in the table above, 6 voices with stealing (oldest released voice first, then oldest held one).
- Not modelled: the alpha dial, chord memory, Poly 1 / Poly 2 voice assignment (AlphaBox has one poly mode), and the exact filter and envelope
  curves. Nothing has been measured from real hardware: the waveforms follow published descriptions, and the HPF
  frequencies, filter response, envelope and LFO timing, levels and chorus are guesses.
- The LFO is shared by all voices (as on the hardware); LFO Delay fades it in separately for each voice.
- CPU: about 0.3 % (one note) to 0.8 % (six voices) of one desktop core in the simulator; expect several times that
  on the MPC. Not yet measured on hardware.

## Changes

- 1.7.2: the BANKS page's text about 30 % larger (names and tiles 29 px, captions 28 px).
- 1.8.0: the factory banks converted from .syx collections are gone; one factory bank, FROGSPASM, with the owner's patch and 63 new ones written for AlphaBox (`make_bank.py`).
- 1.7.1: the BANKS page in the other pages' colours: white names on dark buttons with grey edges, the selected bank
  and program solid cyan with dark text, Titillium Web SemiBold at the other pages' sizes (bankOptions textStyle,
  textSizes, litRows). The MPC draws this page, so its fonts are the MPC's own; Barlow is only on the drawn pages.
- 1.7.0: Vel Pitch and Vel Env (appended): velocity scales the envelope's depth on pitch and cutoff, the Alpha
  Juno's "dynamics". VCF-VCA page rearranged: Key Follow, HPF, VCA Mode, Volume in one row, the four velocity
  controls in another. .syx conversion 4. Poly Brass and Pluck Keys use Vel Env.
- 1.6.0: aftertouch (Aft Vibrato, Aft Filter, Aft Level; channel or poly pressure) and Key Mode (Poly, Mono,
  Legato), appended, on a new LFO-FX row. .syx import carries the aftertouch depths (conversion 3: older converted
  banks are converted again). Built-in programs now set every parameter added up to 1.6 (the framework's setProgram
  skips stateless parameters, so Screen Draw is left alone).
- 1.5.1: the SCREEN switch (VCF-VCA page) is gone. Screen Draw is no longer saved or automatable: the pages are
  always drawn, and the skin shows only when the overlay cannot draw (the desktop software, or a firmware change).
- 1.5.0: the LCD on the drawn pages is taller (40 px, from 26, with a larger VT323) and has an arrow either side
  that loads the previous or next program of the loaded bank from any page. Two new parameters at the end, Prog
  Prev and Prog Next (momentary, not saved). The first row moves down 14 px for it; the DCO page's Pitch knobs are
  62 px (from 65). Sound is unchanged.
- 1.4.0: the drawn pages leave the slot grid: each row is as tall as its controls need, like the web version, so the
  faders are much taller (107 px on DCO, 226 px on ENV, from 66), knobs grow to 116 px where there is room, Range is
  one line of four buttons and the choice buttons stack as on the web. The skin's controls, headings and Q-Link
  outlines move to the same rows, so Skin mode matches the outlines too. Sound and parameters are unchanged. Not
  yet tried on an MPC.
- 1.3.0: Screen Draw (new, appended; default Overlay): the pages are drawn by the plugin in the web version's style,
  with its fonts and an LCD showing the program, bank and the control being changed (see above). Skin keeps the 1.2.1
  look. Sound and the other parameters are unchanged. Not yet tried on an MPC.
- 1.2.1: the touch screen now looks like the phone/browser version: its charcoal panel and cyan accent, its section headings (Mixer, Waveforms, Pulse width, Pitch...), flat knobs (elements `AlphaBox_Knob`, `AlphaBox_Fader`, `AlphaBox_Switch` in `ui-library/`), upright faders, and boxed selectors for Saw / Pulse / Sub Wave (double-tap for the list). Each row is one Q-Link bank (`qlinkBanks: rows`), so on a 4-knob MPC the knobs follow the sections. The BANKS page uses the same colours. Page backgrounds are drawn by `art.py` into `assets/`. Sound and parameters are unchanged.
- 1.2.0: the Alpha Juno's waveform variants (Saw Wave, Pulse Wave, Sub Wave, appended), in a new oscillator that keeps every wave phase-locked; Pulse Width / PWM now act only on Pulse 3 and Saw 3, as on the hardware; .syx import maps the waveforms one to one and fixes the HPF (it was one position too high); banks made by 1.1 are converted again. The Hoover program uses Saw 3. Old projects keep their sound (the new waves default to the 1.1 behaviour, and Sub Type still works while Sub Wave is 0). The DCO page now has the three wave choices in place of Sub Type, Volume and Mod Wheel (both still on other pages).
- 1.1.0: BANKS page; .syx import; PWM Rate (new, appended); Range is now 32' 16' 8' 4' and LFO Pitch reaches 12 semitones on a curve. Projects saved with 1.0 will play an octave lower on Range and with less vibrato.
- 1.0.0: first version.

## Licence

MIT, like the SDK. All DSP and the SysEx reader (`src/syx_import.h`, written from the format description and checked against real dumps) are original to this plugin (PolyBLEP oscillators in `src/dco.h`, a one-pole ladder, one-pole filters,
a linear-interpolated delay line from the SDK's `framework/dsp`).

Fonts, drawn into `src/alpha_fonts.h` as glyph pictures: Barlow Condensed and Barlow (Copyright 2017 The Barlow Project
Authors) and VT323 (Copyright 2011 The VT323 Project Authors), both under the SIL Open Font License 1.1; the licence
texts are in `fonts/` and are copied into the plugin folder (`Content/Licences/`).
