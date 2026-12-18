# AlphaBox

A 6-voice polyphonic synth for Akai MPC standalone hardware, by Frogspasm. It is inspired by the architecture of a
classic mid-80s polysynth, the Roland Alpha Juno: one DCO per voice with saw, pulse, sub and noise, a resonant
4-pole low-pass, a high-pass, one 4-stage envelope, one LFO and a stereo chorus.

AlphaBox is not affiliated with or endorsed by Roland. It contains no code, samples, ROMs or presets from any Roland
product. "Alpha Juno" is named only to describe what it is modelled on and which SysEx files it can read.

![AlphaBox's DCO page (rendered on a PC by the plugin's own drawing code)](docs/screenshots/alphabox-dco.png)

## What it does

- **Sound:** the Alpha Juno's oscillator waveform variants (5 saw, 3 pulse, 6 sub), PWM from the LFO or the envelope,
  envelope and LFO to pitch and cutoff, key follow, velocity to filter, amp and the envelopes ("dynamics"),
  portamento, pitch bend.
- **Playing:** Poly, Mono and Legato key modes; channel and poly aftertouch to vibrato, filter and level; mod wheel to
  vibrato; sustain pedal.
- **Sounds:** 8 built-in programs (bank "AlphaBox") and a 64-program factory bank, FROGSPASM: leads, basses, pads,
  strings, brass, organs, keys, plucks, bells, effects and drums, all written for AlphaBox. Save your own sounds on
  the BANKS page.
- **Alpha Juno SysEx:** `.syx` files (Alpha Juno-1, Alpha Juno-2 and MKS-50 tones, single or 64-tone bulk dumps) put in
  `Plugin Banks/AlphaBox/` on the drive become banks the next time AlphaBox loads.
- **Screen:** four pages (DCO, VCF-VCA, ENV, LFO-FX) and a BANKS page, with the Q-Links following the rows.

## Install

You need an MPC running **MPC OS 3.10.1 or later**, with **Preferences > Enhancements (Beta) > Enable Enhancements**
and **External Plugin Support** switched on.

- **Open MPC:** install it from the Open MPC catalog or its Plugin Manager.
- **By hand:** download `AlphaBox-<version>-mpc-sdk.zip` from [Releases](../../releases), unzip it and copy the
  folder `Frogspasm - VST - AlphaBox` into a folder named `VST2 Plugins` at the top of an MPC drive. Then restart
  the MPC (save your project first). AlphaBox is listed under External Plugins.

AlphaBox is an instrument, so it does not run on the MPC Sample.

### Good to know before you install

- **It writes outside its own folder.** Banks you save, and banks converted from `.syx` files, go in
  `Plugin Banks/AlphaBox/` at the top of the drive it is installed on (beside `VST2 Plugins`). Nothing else is written.
- **The screen uses an undocumented display layer.** To draw its pages with its own fonts and look, AlphaBox draws on
  a free hardware overlay plane of the MPC's display, which Akai does not document or support. It
  changes no system files and stops when the plugin is removed. If the overlay can't start, AlphaBox falls back to an
  ordinary MPC skin by itself. The BANKS page is always the ordinary skin.
- **Tested on:** an MPC One (Gen 2) on MPC OS 3.11. Other models are untested; builds for 32-bit and 64-bit MPCs are included.
- **CPU:** about 0.3 % (one note) to 0.8 % (six voices) of one desktop core in the SDK's host simulator. Expect
  several times that on an MPC; not yet measured on the device.

## Repository layout

This repository is a trimmed copy of the MPC Plugin SDK (MIT, inMusic Brands; see `LICENSE-SDK`) holding only AlphaBox:

| Path | |
|---|---|
| `plugins/AlphaBox/` | The plugin: `src/` (C++), `ui.json` (pages), `plugin.json`, `Content/` (factory bank, licences), its own [README](plugins/AlphaBox/README.md) with every parameter |
| `plugins/AlphaBox/make_bank.py` | Writes the FROGSPASM factory bank |
| `plugins/AlphaBox/art.py`, `screen_layout.py`, `make_fonts.py` | Page backgrounds, the drawn pages' layout, the fonts |
| `framework/`, `tools/`, `schemas/`, `templates/`, `ui-kit/`, `ui-library/` | The SDK parts the build uses |

## Build from source

Python 3.9 or later; the build downloads its own compiler (zig) on first run.

```
python tools/build.py plugins/AlphaBox
```

The plugin folder is written to `plugins/AlphaBox/build/Frogspasm - VST - AlphaBox/`. To test it on the computer:
`.sdk-tools/host_sim plugins/AlphaBox/build/native/alphabox.<dll|so|dylib> test`.

## Making a release (Open MPC)

With a checkout of [open-mpc/mpc-vst-plugins](https://github.com/open-mpc/mpc-vst-plugins) in `$MPC_VST`:

```
python tools/build.py plugins/AlphaBox
python $MPC_VST/tools/sdk_release.py "plugins/AlphaBox/build/Frogspasm - VST - AlphaBox" --version X.Y.Z --id alphabox --repo Frogspasm/AlphaBox --license MIT -o dist
cd dist
python $MPC_VST/tools/sdk_zip.py AlphaBox-X.Y.Z-mpc-sdk.zip AlphaBox-X.Y.Z-mpc-armv7.zip AlphaBox-X.Y.Z-mpc-aarch64.zip
python $MPC_VST/tools/catalog_check.py AlphaBox-X.Y.Z-mpc-armv7.zip --catalog
```

Attach the three zips to a GitHub release tagged `vX.Y.Z`. Keep the plugin's `uid` (`FMOg`), the `.so` names and the
catalog id `alphabox` the same forever, and only add parameters at the end: saved projects depend on them.

## Licence

MIT (`LICENSE`). The SDK parts are MIT, Copyright inMusic Brands (`LICENSE-SDK`). The fonts drawn into the plugin,
Barlow / Barlow Condensed and VT323, are under the SIL Open Font License 1.1 (`plugins/AlphaBox/fonts/`). All
licence texts travel with the plugin in `Content/Licences/`. Every patch in the factory bank is original.
