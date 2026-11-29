About:
======
SpectMorph-Vocalizer performs musicxml to wav conversion with a synthetic 
singing voice. It is currently in an experimental pre-alpha state.

Tempo changes
=============
Numeric MusicXML metronome marks define the written tempo (including dotted
beat units). `rit.`, `ritardando`, `rall.`, `rallentando`, `accel.` and
`accelerando` lead linearly in beats from the current tempo over their marked
range. The ramp ends at its numbered dash stop (MuseScore) or the end of its
regularly spaced, monotonic sound-tempo samples (Dorico). A numeric metronome
mark at that endpoint supplies the target BPM; otherwise the target is 125%
of the starting BPM for accelerando or 75% for ritardando. Tempo equivalences
(such as quarter = half) use the exported `sound tempo` at the same position
as an explicit tempo change. An equivalence following a ramp also supplies
that ramp's target BPM, without extending its inferred range. That tempo is held
until the next instruction. `a tempo` restores its exported playback tempo,
or the tempo before the ramp when no playback value is provided. It is not
used as the ramp's target. If neither range is available, the next numeric
mark determines the endpoint; without either, exported tempos are kept.
Direction text is split on whitespace; the first known tempo word is used,
ignoring case and allowing an optional trailing period. Unknown words (such
as `poco`, `molto` and `meno`) are ignored. Exported `sound tempo` samples
within the range are adjusted; if no samples exist, sixteenth-note steps
are generated.

Microtonal pitch
===============
MusicXML direction text such as `+23ct` or `-17.5ct` adjusts the note at that
musical position by the given number of cents. The adjustment is added to the
ordinary and quarter-tone accidentals.  It applies only to the actual note, not
to following notes.

Debug curves
============
Rendering creates `debug/<piece>.json`; plot it with:

```sh
./gen-wavs.sh testxml/sfz-schla.musicxml
./plot-debug.py debug/sfz-schla.json
```

See `./plot-debug.py --help` for curves, zoom controls and export options.

Hiatus transition labels
========================

Voice labels can mark a vowel transition explicitly with the concatenated
vowel names, for example `e`, `eo`, `o` or `i`, `ia`, `a`. The transition
starts at the `eo`/`ia` marker and ends at the following vowel's start.

Sung-item forced alignment
=========================
`singing_align.py` is an experimental Python aligner for SAMPA transcriptions
of isolated sung items, with duration priors and Audacity label export.
See [ALIGNMENT.md](ALIGNMENT.md) for setup, input conventions and testing.

Local voice groups
==================
To load the split recordings in `voice/sven-test/`, use this configuration
in `voice/sven-test/voice.sh`:

```sh
VOICE_MIDI_NOTE=50
VOICE_SEGMENT_GLOB='*_split.sm'
```

The wildcard is relative to the voice directory. Each matching `.sm` file
loads with its matching `.txt` labels and `.volume` data, in filename order.
All matches inherit the settings in the `.sh` file; separate `.sh` files for
each recording are unnecessary. A wildcard configuration replaces the usual
segment named after that configuration (so this example does not also load
`voice.sm`). Run with `./gen-wavs.sh -v sven-test your-score.musicxml`.

These are pre-built local files: wildcard groups bypass hash-based downloads
and do not require FLAC files for synthesis. Missing matches or sidecars are
reported as errors. `VOICE_DISABLED=1` disables the whole group. Other `.sh`
configurations can define additional groups or individual segments, but must
not select the same segment twice. Configurations without `VOICE_SEGMENT_GLOB`
continue to load the segment with the same basename as the `.sh` file.

Synthesis graph
===============
`smscript` evaluates a graph of named sources and binary spectral morphs.
It has no fixed source count and no knowledge of notes, dynamics or items:

```text
seek lower 0 0.25 0.5
seek upper 1 0.60 0.4
morph insertion lower upper 0.3
seek diphone 2 0.10 0.5
morph transition insertion diphone 0.75
output transition
process 48
```

The commands are:

- `seek <name> <model-index> <position> <gain>` creates or updates a source.
  Model indices refer to preceding `load` commands; positions are normalized
  to the model's length. Each source retains its own formant-correction state.
- `morph <name> <left> <right> <weight>` creates a morph or updates its weight.
  Weight 0 selects the left input, 1 selects the right. Other weights use
  DB_LINEAR spectral morphing after source normalization and pitch correction.
- `output <name>` selects the source or morph consumed by subsequent `process`
  commands. An output must be selected before processing.

Inputs must already exist when a morph is created. Node types and morph inputs
are immutable; subsequent commands update source data and morph weights.
These rules guarantee a DAG. Nodes persist for the script's lifetime, so names
can be reused for updates and shared by multiple parents. Each callback evaluates
only the selected output's dependencies, once per node in dependency order.
Cached spectral blocks are discarded between callbacks. Invalid references,
rewiring and weights outside 0..1 are rejected with a script error.

`phomorphdi.py` gives each sustained insertion one `ItemSource` per eligible
recorded pitch and dynamic level, each with its own segment, loop bounds and
normalization. It chooses one take per pitch/level when creating the item,
using the existing seed option. The same take and source node are reused throughout the item, including
when a descending pitch returns to a previously used recording.

At each processing block, sustained vowel and syllabic-consonant insertions,
including the sustained part of a diphthong, select the closest recorded pitches
below and above the current score pitch. The upper source's weight is
`(note - lower) / (upper - lower)` in semitones. This follows the existing
melisma and glissando pitch curves, including their timing and tempo changes.
Exact pitches use one recording (allowing for rounding in .pho frequencies),
and pitches outside the available range use the nearest endpoint.

Each adjacent pitch pair has its own morph node. Both pairs meeting at a
recorded pitch share that pitch's source, preserving its loop position and
formant-correction state. Transition nodes are named for their actual input
nodes, so changing pitch brackets during an item transition preserves immutable
graph edges. Both sides of a transition use the current score pitch.

Dynamic levels come from insertion-label suffixes such as `a_a-pp`, `a_a-mf`
and `a_a-f`. An explicit suffix takes precedence over `VOICE_DYNAMIC` in
legacy segment metadata; labels without either are treated as `mf`.
The optional `DYNAMIC` override restricts candidates to that named level.

At each processing block, the insertion brackets the score's current dynamic
using only its available layers. It interpolates pitch independently within
each layer, then morphs between the resulting pitch nodes. The dynamic weight
is linear on the same scale as score dynamics: `pppp=15`, `ppp=20`, `pp=30`,
`p=45`, `mp=60`, `mf=80`, `f=100`, `ff=120`, `fff=140`, `ffff=150`.
For example, if only `pp`, `mf` and `f` exist, `p` uses 70% `pp` and 30% `mf`.
Exact levels use one layer; values outside the available range clamp to its
endpoints. A voice with one layer retains pitch interpolation at that layer.

Crescendos and diminuendos follow the existing score dynamic curve, including
while pitch changes or items overlap. Dynamic layers may have different pitch
grids and ranges; each layer brackets/clamps pitch using its own recordings.
Normalization and the existing amplitude/accent envelopes still apply, so
dynamic morphing adds timbre variation without replacing volume control.
Closing diphthong recordings still use nearest-pitch selection and choose
the longest matching take; their dynamic selection is unchanged.

Old slot-based scripts must be regenerated. Build and test with:

```sh
make -C src smscript
make check
make -C src check
```

The C++ graph checks use synthetic spectral blocks and require the SpectMorph
build dependencies; the Python source-loop checks need no voice audio models.
