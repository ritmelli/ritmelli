# Voice effects

Each voice effect is one file here, `<id>.toml`, and its id is the name of the file. The filter on the microphone runs
the chain of the effect: the app writes each stage for the rate of the microphone.

```toml
order = 4
group = "ambiente"
compensation_db = 2.7
name = {pt = "Eco", en = "Echo"}
desc = {pt = "Repete o final das suas frases.", en = "Repeats the end of your sentences."}
stage = [{kind = "delay", seconds = 0.28, feedback = 0.45, mix = 0.4}]
look = {icon = "spiral"}
```

- `order`: the place of the effect in the list, an integer. No two effects share one.
- `group`: the id of its group: `radio`, `ambiente` or `personagem`.
- `compensation_db`: the gain after the chain, in dB, so that the effect neither drops nor blows up the voice. Then the
  filter levels the voice to the loudness it had before the effect, by 20 dB at most.
- `name`: the name on the screen, in `pt` and `en`.
- `desc`: what the effect does, in one sentence, in `pt` and `en`.
- `stage`: the chain, one table per stage in the order the voice goes through them, with its `kind` and its numbers.
- `extra`: optional, a second chain, written as `stage` is. The noise of the `radio` stage, its hiss, crackles and beep,
  goes through it and joins the voice after the leveler. An effect with `extra` has a `radio` stage in `stage`.
- `look`: optional, what the list of effects hands to the screen to show the effect. It holds one key, and no other:
  `icon`, the name of its line drawing in the icon set of the screen, such as `spiral`. With no look, or a name with no
  drawing in the set, the screen draws the music note.

| `kind` | Numbers |
|---|---|
| `peak`, `low_shelf`, `high_shelf` | `hz`, `gain_db`, `q` |
| `lowpass` | `hz`, first order: 6 dB an octave |
| `gain` | `db` |
| `compressor` | `threshold_db`, `ratio`, `attack_ms`, `release_ms` |
| `limiter` | `threshold_db`, `release_ms` |
| `distortion` | `drive_db` |
| `bitcrush` | `bits` |
| `delay` | `seconds`, `feedback`, `mix` |
| `chorus` | `rate_hz`, `depth`, `delay_ms`, `feedback`, `mix` |
| `phaser` | `rate_hz`, `depth`, `hz`, `feedback`, `mix` |
| `butterworth_lowpass`, `butterworth_highpass` | `hz`, `order` |
| `butterworth_band` | `low_hz`, `high_hz`, `order` |
| `sm58` | `taps` of the curve that makes the microphone of the Quest sound like an SM58 |
| `pitch` | `semitones`, and `window` and `crossfade` in samples at 48000 Hz |
| `ring_mod` | `hz`, `mix` |
| `noise_gate` | `floor_db` |
| `decimator` | `hz`, the rate it holds the samples at |
| `agc` | `target_db`, `gate_db`, `ceiling_db` |
| `multiband` | `cut_1_hz` to `cut_3_hz`, then for each band `n` from 1 to 4, low to high: `band_<n>_threshold_db`, `band_<n>_ratio`, `band_<n>_attack_ms`, `band_<n>_release_ms`, `band_<n>_gain_db` |
| `fdn` | `size_ms`, `low_seconds`, `mid_seconds`, `high_seconds`, `low_hz`, `high_hz`, `diffusion_ms`, `steps` (1 to 6), `pre_delay_ms`, `modulation_ms`, `early`, `wet`, `dry` |
| `radio` | none |
| `half_band_distortion` | `drive_db`, `doublings`, `taps` |

The kinds from `peak` to `phaser` do what a plugin of pedalboard did in v0.7.0, such as `PeakFilter` for `peak`, and
each of their numbers is rounded to a 32-bit float, as pedalboard kept it. The others do what a stage of `fx.py` did in
v0.7.0, with their numbers as written. A peak, a shelf or a lowpass at 0.49 of the rate or above leaves the chain. A
Butterworth highpass or a multiband cut there does not fit. A band ends there, and does not fit when it starts there. A
chain of more than 32 stages does not fit in the filter.

A new effect is one file here, in a PR of `Kind: voice-effect`, with no test: `effects_test.py`, one folder up, loads
each effect and writes its preset.
