# Retuning singing recordings: requirements

Goal: an automatic, natural-sounding pitch correction for the voice
recordings used by the singing synthesis. Each recording has one target
note. This document is meant for anyone (human or agent) who builds or
compares a retuning algorithm. It lists what the result must do, why, with
examples from the data, and how to measure it over all items.

## 1. Data and setup

| singer | files | note | items to use |
|---|---|---|---|
| Sven | `~/src/spectmorph-vocalizer/voice/sven-test/sven_items_50_<nnn>_split.{flac,txt,sm,volume}` | 50 (D3, 146.8 Hz) | all 891 |
| Claudia | `~/src/spectmorph-vocalizer/voice/claudia-test/claudia_items_69_<nnn>_split.*` | 69 (A4, 440 Hz) | 001–450 only (no labels above 450 yet) |

- `.txt` holds SAMPA labels: `start end label` in seconds.
- The bench and the metrics use the items only. The insertion files
  (`sven_insertions_{40,50,55}_*`) use two more label forms, which
  `Retune::parse_label` reduces to a phone: a held phone with a dynamic
  (`l_l-mf`, `a_a-p`, `s_s-mf`, also `6-6-pp`, `e_e`) and a plosive
  release with a dynamic (`b-f`, `k-pp`). The class comes from the phone.
  Held voiced phones (`l_l m_m n_n N_N r_r v_v z_z Z_Z`) count as notes,
  like vowels and `l= n= m=`.
- Treat `~/src/spectmorph-vocalizer` as read only. Work in your own checkout.
  The current prototypes are in `~/src/claude/spectmorph-vocalizer`, branch
  `retune` (`src/pyin.hh`, `src/retune.hh`, `src/retuneoptimizer.hh`).
- Labels `!` mark material outside the item (start and end padding); it is
  not part of the evaluation.
- Never run `update-voice.sh`: it syncs to a server.

**Output format.** One `.retune` file per item, one line per analysis frame
of the `.sm`: `time_ms retune_factor weight pyin_f0_hz …`, with a header
`# fundamental_hz <f>`. The output pitch is `pyin_f0 · retune_factor`.
`smscript` applies the factor at synthesis.

### Test bench

All algorithms share the same pYIN front end, segmentation, file formats and
evaluation. An algorithm is only the part in between (`src/retunebench.hh`):

1. **Front end** (fixed): pYIN with the label voicing prior gives pitch,
   voicing and label per frame. This is the slow part, so it is cached once
   per item in a `.pitch` file.
2. **Segments** (fixed): a frame takes part if it is voiced and within
   20 semitones of the note. Each run of such frames is one `Segment`.
3. **Algorithm** (yours): `SegmentResult f (const Segment&)`. The segment has
   the sung pitch in cents relative to the note, the label per frame, a
   vowel flag per frame and the frame step. The result is the output pitch
   in cents for the same frames, plus optionally the estimated sung note
   level (diagnostic only).
4. **Output** (fixed): retune factors in `.retune`; in `mkplan` also the
   envelope on the sung pitch.

To add an algorithm, put it in its own header and register it under a name
in `src/retunealgos.hh`. Registered so far:
- `none`: sung pitch unchanged (reference).
- `flatten`: every frame exactly on the note (reference, sounds dead).
- `optimizer`: `src/retuneoptimizer.hh` with its defaults (mode "normal").
- `modern`: the optimizer with `strength` 50 and `response_ms` 400, for
  microtonal music: vowels within about 1–3 c of the note, most of the
  natural wobble kept (Sven 3.8 → 2.9 c, Claudia 5.7 → 4.3 c).
  It removes onset scoops almost completely (4% kept); in listening tests
  that sounds OK in this mode (Sven 645 /E/ after the /g/), so no onset
  window is needed.

`mkplan` uses `optimizer` by default (mode "normal");
`RETUNE_ALGORITHM=<name>` selects another registered algorithm, for
instance `modern`. The old heuristic in `src/retune.hh` was removed after
both modes were judged good with a whole voice (it is in the git history up
to commit 97a7422); the tables in section 4 keep its numbers for reference.

Do not change the front end, the segmentation or `retune-eval.py` as part
of an algorithm. If one of them is wrong, report it separately.

**Commands** (in the top directory):

```bash
./retune-bench.sh pitch            # once: front end for all items, a few minutes
./retune-bench.sh run optimizer    # retune all items and print M1–M13, seconds
./retune-bench.sh render optimizer # listening set as wavs, plus "none" for A/B
```

- Results go to `$BENCH`, default `~/src/claude/retune-bench`: `pitch/`
  holds the cache, `out/<algorithm>/` the `.retune` files and `listen/` the
  wavs.
- `src/retune-dump list` shows the registered algorithms.
- `RETUNE_ALGORITHM=<name> src/mkplan …` uses an algorithm in the real
  encoding path.
- `plot-retune.py <file.retune>` plots one item.

## 2. Non-negotiable constraints

- **C1 Clean model.** A small mathematical model with a few interpretable
  parameters, not a pile of heuristics, per-phone tables and special cases.
  If a failure would need another special case, change the model instead.
  The result must be reviewable. Parameters should have a meaning in cents
  or ms and must not depend on the frame rate.
- **C2 Same rule for both singers.** No per-singer tables. The singers
  behave very differently (Sven dips 4–6 semitones in almost every voiced
  fricative; Claudia's dips are usually small and sometimes extremely deep),
  and the same model has to handle both.
- **C3 Retuning stays in the vocalizer.** Label-aware logic does not go into
  the SpectMorph library.
- **C4 Formant-correct.** The envelope is stored with the sung (pYIN) pitch,
  and the retune factor is applied separately at synthesis (`env_f0 · r`,
  `set_ratio (ratio · r)`), so the envelope is interpolated only once. A new
  algorithm only has to produce the factor per frame.
- **C5 Deterministic, and about as fast as now** (dominated by pYIN).

## 3. Requirements

### A. What gets retuned (voicing)

**R1 Unvoiced sounds are never retuned.** Some unvoiced fricatives look
periodic to YIN.
- Sven 030: the final /x/ from 5.469 s was tracked as voiced.
- Sven 858 at 1.1 s: the /x/ has a clean 88 Hz harmonic series (uvular flutter)
  and must still stay unretuned. Also Sven 463, Sven 824, Sven 863.
- /S/ and /x/ were voiced mid-phone at fake pitches of +3160 c and +1850 c
  when the label prior was too weak.

Labels provide a voicing prior inside pYIN's Viterbi decode (about 0.001
for unvoiced labels). M13 is a label-based diagnostic. Its denominator is
all frames more than 50 ms inside the evaluator's unvoiced labels. It reports
the percentage with an absolute correction greater than 0.5 cents, alongside
the percentage pYIN marked voiced. A flagged frame can contain real periodic
sound, as in Claudia 099's quiet closure tail or Claudia 098's partly voiced
/h/. Inspect the recording when interpreting a flag.

**R2 Voiced consonants are tracked from their real onset**, including low
onsets that rise into a vowel.
- Sven 353: /z/ voiced from 1.117 s at 88 Hz.
- Sven 208: /v/ from 0.375 s at 104 Hz (sound starts at 0.328 s, nice to have).

Voiced obstruents get a neutral prior (they may be devoiced, e.g. German
final devoicing). Sonorants and vowels get a voiced prior.

**R3 Real deep dips count as pitch, octave errors do not.**
- Claudia 400: the /z/ at 1.55–1.79 s really falls to 165 Hz, −1700 c
  (17 semitones), and is continuous into the /i/. It must be tracked and
  brought into the corridor.
- More such dips: Claudia 018 /v/ (−1786 c, 1.80 s), Claudia 354 /z/,
  Claudia 299 /z/, Claudia 017 /v/ (−1651 c, 1.92 s), Claudia 152 /v/ (−1648 c, 0.37 s, word-initial).
- Frames further than about 20 semitones from the note are treated as
  tracking errors and left alone, without a step next to them.

**R4 Label boundaries are only approximate (10–30 ms).** Never cut or step
at a label boundary.
- Claudia 017: voicing starts at 1794 ms inside the /t/ label, while the
  /v/ label starts at 1816 ms. Those frames belong to the /v/. An earlier
  version left them untouched and then jumped 470 c in 20 ms.
- Sven 208: the /v/ label starts about 30 ms before the sound.

### B. Vowels and note level

**R5 Notes that are already in tune stay as sung.** Vowels whose mid level
is within about 10 c of the note should be changed by at most a few cents.
Within 10 c: Sven 42% and Claudia 48% of the vowels; within 20 c: Sven 73%
and Claudia 80%.

**R6 Out-of-tune notes are improved, but stay alive.** Larger level errors
get larger corrections (monotone), but a bad note is **not** mapped fully
onto the note. It keeps part of its offset and its natural motion, so it
does not sound dead. (Decided by the user.)
- Sven 743 /O/ at 0.61 s: sung −103 c, a whole semitone flat.
- Sven 514 /O/ 0.89 s (−80), Sven 848 /E/ 0.60 s (−67), Sven 715, Sven 696.
- Claudia 377 /6/ 4.12 s (−59), Claudia 381, Claudia 274.
- Claudia 335 /6/ at 2.17 s: +142 c. Check first whether this is really
  sung or a tracking error.

Counterexample: the heuristic and the optimizer with `strength` 9 left a
median of 1–4 c of a ≥ 30 c error, which is close to fully mapped.
Settled by listening (section 5): the optimizer with `strength` 2 leaves a
median of 13 c of such an error.

**R7 The level is estimated from the settled vowel, not from its glides.**
A vowel that starts low and glides up must not drag the level down, and the
result must not lag.

**R8 Vowel onsets and ends move in one direction, without steps or
overshoot.** A scoop into a note, or a fall at its end, may stay as a
compressed glide. It must not turn into up-down-up, a jump or an overshoot.
- **Sven 645, /E/ at ~1.8 s after the /g/:** the singer holds about −320 c
  for 60 ms, then glides to the note. One version made this go up, down and
  up again. The user heard it as unnatural.
- **Claudia 017, /v/ → /I/ at ~2.0 s:** the vowel starts at −500 c. A
  lagging average left the onset low and then overshot to +80 c.
- **Sven 383, /E/ at 1307 ms:** the vowel starts at −451 c. Versions added
  a 200 c step here.
- **Claudia 343, end of the phrase at 5166 ms:** the singer falls off the
  note. One version produced +123 c, then −124 c (a 228 c step).

**R9 The natural wobble is kept, not removed.** The singers sang without
vibrato; what remains is a small natural wobble (sung RMS: Sven 3.8 c,
Claudia 5.7 c). Removing it sounds artificial and dead (listening test,
section 5), also in the exact mode "modern". It must not be amplified.
Artificial vibrato ("vib", "molto vib") is added in synthesis, not here.

### C. Voiced consonants

**R10 Consonants are not flattened onto the note.** Frame-by-frame
flattening sounds artificial and "dead": no singer can do that. The user
reported this for the `l=` in Sven 030 at 3.25–4.0 s, and for consonants in
general.

**R11 Dips keep their shape, compressed.** Small motion (up to about
100 c) stays as sung. Large dips are compressed smoothly and monotonically:
the deepest point stays deepest, and the result is not a flat plateau with
corners.
- Sven 007: /z/ −670 c and /v/ −414 c. The earlier result of −243 and −196,
  with the shape kept, was the intended direction.
- Sven 645: /g/ at 1.79 s, −953 c.
- Sven 639 /j/ (−994), Sven 309 /v/ (−990), Sven 402 /v/, Sven 353 /z/,
  Sven 696 /d/.
- **Counterexample, Claudia 017 /v/:** in one version it became a flat
  line at −300 c for 150 ms. Near-flat shelves inside the corridor also
  fail when the singer is still moving. Compare the pitch excursion on the
  descending and returning limbs of the dip. M8 measures correlation and M9
  measures time near the limit; neither measures how much movement survives.

**R12 Consonants follow the sung note level, not the target note.** A
consonant sung at the same pitch as its flat vowel moves together with that
vowel.
- **Sven 645:** the whole /E/ is about −320 c flat, and the /g/ before it is
  at the same pitch. Measuring the /g/ against the target note, one version
  compressed it to −200 while the vowel went to 0, leaving a 160–180 c step.

**R13 One consistent treatment across phone classes.** Neighbouring
voiced consonants that dip the same way are treated the same way.
- **Sven 007 at 3.8 s, /n z/:** at one point the /n/ was corrected and the
  /z/ was not. Syllabic consonants (`l= n= m= N=`) behave like vowels.

### D. Safety for synthesis

**R14 Corridor.** Every pitched frame of the output stays within ±300 c of
the note. The reason is the morph: partials pair only within ±0.5 harmonic,
so a pitch difference of d cents breaks pairing above harmonic
k ≈ 0.5 / (1 − 2^(−d/1200)). That is about 9 at 100 c, 3 at 300 c and only
the fundamental at 600 c. The corridor must be soft: identity up to a knee,
then a smooth approach to the limit, as in R11.

**R15 Retuning never adds jumps.** The output must not step more than the
sung pitch does: at most 60 c per frame more than the sung step. This
includes borders between retuned and untouched frames, label boundaries and
the edges of voiced runs. Example: the Claudia 017 jump in R4.

**R16 (future, not measured yet) Joins between recordings.** At diphone
joins (the middle of continuant consonants with a 25 ms crossfade, vowels
with 50 ms), two different recordings are morphed. Kept per-recording
consonant motion makes them disagree by 25–75 c there (measured on Sven). A shared contour
across morph inputs is a later step. For now, an algorithm only has to
store enough per frame (sung f0, note level, retune factor) to allow it.

## 4. Evaluation over all items

Run `retune-eval.py` on Sven 891 items and Claudia 001–450. A frame counts
if pYIN has a pitch within ±2000 c. Proposed targets are below; the current
values of the three implementations are given for orientation.

**Sven (891 items)**

| # | metric (in `retune-eval.py`) | requirement | target | heuristic (removed) | optimizer (`~/src/spectmorph-vocalizer`) | model (`pitchmodel.hh`, removed) |
|---|---|---|---|---|---|---|
| M1 | pitched frames outside ±300 c | R14 | 0 | 0 | 762 | 0 |
| M2 | steps > 60 c/frame added by retuning | R15, R4, R8 | 0 (≤ 5) | 38 | 257 | 0 |
| M3 | correction of in-tune vowels (mid offset ≤ 10 c), median / p90 | R5 | ≤ 1 / ≤ 3 c | 5.0 / 9.2 | 4.5 / 8.5 | 0.5 / 1.7 |
| M4 | off vowels (≥ 30 c): offset left afterwards, median | R6 | clearly > 0 and < 30 c (not fully mapped; T is the knob) | 1 | 4 | 21 |
| M5 | vibrato RMS in vowel middles (sung 3.8) | R9 | close to sung, not above it | 3.5 | 3.4 | 2.2 |
| M6 | overshoot after a low vowel onset (< −150 c), median / p90 | R8 | ≤ 10 / ≤ 25 c | 8 / 21 | 11 / 24 | −8 / 39 |
| M7 | first/last 30 ms of vowels, abs. pitch p90 / p99 | R8 | report; trades against glide naturalness | 124 / 159 | 62 / 158 | 157 / 211 |
| M8 | obstruent dip shape: correlation output vs sung, p10 | R11 | ≥ 0.85 | 0.90 | −0.54 | 0.91 |
| M9 | obstruent dips more than half pinned at > 270 c | R11 | ≤ 1% | 0.0% | 0.0% | 0.0% |
| M10 | obstruent dip peak after retuning, median / p90 (sung 469 / 759) | R11 | dips kept but inside the corridor | 199 / 237 | 114 / 152 | 224 / 253 |
| M11 | sonorant range kept, median (sung ~150) | R10 | clearly > 0, not flattened | 78 | 83 | 124 |
| M12 | turning points (25 c hysteresis), change vs sung | R11 | fewer than sung | −52% | −29% | −43% |
| M13 | retuned frames in unvoiced labels > 50 ms from a boundary (pYIN calls 0.32% of them voiced) | R1 | diagnostic | 0.27% | 0.31% | 0.32% |

**Claudia (items 001–450)**

| # | metric (in `retune-eval.py`) | requirement | target | heuristic (removed) | optimizer (`~/src/spectmorph-vocalizer`) | model (`pitchmodel.hh`, removed) |
|---|---|---|---|---|---|---|
| M1 | pitched frames outside ±300 c | R14 | 0 | 0 | 54 | 0 |
| M2 | steps > 60 c/frame added by retuning | R15, R4, R8 | 0 (≤ 5) | 4 | 5 | 0 |
| M3 | correction of in-tune vowels (mid offset ≤ 10 c), median / p90 | R5 | ≤ 1 / ≤ 3 c | 4.8 / 9.1 | 4.1 / 8.3 | 0.5 / 1.5 |
| M4 | off vowels (≥ 30 c): offset left afterwards, median | R6 | clearly > 0 and < 30 c (not fully mapped; T is the knob) | 1 | 4 | 20 |
| M5 | vibrato RMS in vowel middles (sung 5.7) | R9 | close to sung, not above it | 3.7 | 5.0 | 3.2 |
| M6 | overshoot after a low vowel onset (< −150 c), median / p90 | R8 | ≤ 10 / ≤ 25 c | 8 / 29 | 14 / 26 | 5 / 50 |
| M7 | first/last 30 ms of vowels, abs. pitch p90 / p99 | R8 | report; trades against glide naturalness | 82 / 150 | 38 / 100 | 83 / 203 |
| M8 | obstruent dip shape: correlation output vs sung, p10 | R11 | ≥ 0.85 | 0.54 | 0.77 | 0.87 |
| M9 | obstruent dips more than half pinned at > 270 c | R11 | ≤ 1% | 0.9% | 0.0% | 1.2% |
| M10 | obstruent dip peak after retuning, median / p90 (sung 91 / 1075) | R11 | dips kept but inside the corridor | 64 / 246 | 73 / 136 | 82 / 249 |
| M11 | sonorant range kept, median (sung ~110) | R10 | clearly > 0, not flattened | 63 | 99 | 84 |
| M12 | turning points (25 c hysteresis), change vs sung | R11 | fewer than sung | −39% | −13% | −48% |
| M13 | retuned frames in unvoiced labels > 50 ms from a boundary (pYIN calls 4.12% of them voiced) | R1 | diagnostic | 0.07% | 3.23% | **3.88%** |

Numbers are not enough; R8, R10 and R11 are ultimately listening criteria.

**Listening set** (render each with `_noretune` for A/B):
- Sven 645, Sven 007, Sven 030, Sven 383, Sven 743, Sven 353, Sven 309
- Claudia 017, Claudia 400, Claudia 343, Claudia 335, Claudia 152

Report per algorithm: the parameters, M1–M13 for both singers, and plots of
Sven 645 and Claudia 017.

## 5. Settled design decisions so far

- pYIN plus labels. Labels enter only as the voicing prior and as "this
  frame is a vowel" (the vowels define the sung note level).
- The `.sm` keeps the sung pitch and its envelope. Retuning is a separate
  factor per frame.
- Monotone, saturating maps with a knee are preferred over hard clamps and
  linear scaling: small deviations stay, large ones are limited smoothly.
- An earlier candidate was the model in `src/pitchmodel.hh` (removed after
  the optimizer was chosen; in the git history up to commit 3ccbeb6): an ℓ1
  trend filter for the shape, a robust smooth offset from the vowels, then
  y = h(O) + g(L − O + β(p − L)). Its open weak spots are M6 (onset
  overshoot tail) and M13: it retunes every voiced frame, also where pYIN
  carries voicing into unvoiced labels. For Claudia that is about a third
  of the frames in the closures `.k .p .t`.
- **Listening test, vowel onsets (Dec 2026):** snapping a vowel to the note
  right after a consonant (Sven 645 /E/ after the /g/) sounds artificial;
  so does a bad note mapped fully onto the note. The optimizer
  (`src/retuneoptimizer.hh`) originally kept 5% of a scoop of 80 c or more
  in the first 60 ms of a vowel; the model keeps 85% and overshoots up to
  122 c. The optimizer with `onset_gain` 0.5 and `strength` 2 (now its
  defaults, previously 1 and 9) keeps about a third, with few added
  up-down movements, and was judged better. Switching the onset pull off
  completely is not the answer: it adds an up-down movement to 193 Sven
  onsets. Open weak spots of the optimizer: R5 (in-tune vowels are moved
  by a median of 3–4 c, see below).
- **Listening test, R5 (Dec 2026):** the optimizer's correction is
  smoothed over about 200 ms, so after an off section it carries into the
  following in-tune part and passes the note on the other side (Sven 547
  /a/ at 2.46 s after a slow scoop: sung −2 c, output +24 c for about
  100 ms; Claudia 214 /a/ at 0.65 s after a sharp start: sung 0 c, output
  −11 c for about 80 ms). Both sounded OK. Steady in-tune vowels are only
  moved by a few cents. R5 is not a problem at this size.
- **Listening test, whole voice (Dec 2026):** `optimizer` (mode "normal")
  and `modern` were heard with a whole voice; both results are good.
- **Listening test, mode "modern" (Dec 2026):** `modern` (see section 1)
  sounds OK; its parameters may need adjusting once a whole voice can be
  heard. A variant with `response_ms` 60 that also removed the natural
  wobble (Sven 0.9 c, Claudia 0.8 c left) sounded artificial and dead and
  was dropped. So the natural wobble stays in every mode (R9).
- **Listening test, notes pushed sharp before a fall-off (Dec 2026):** the
  optimizer raises the last frames of a phrase-final vowel before the
  singer falls off the note (Sven 224 /6/ at 4.04 s: sung +14 c, output
  +56 c; Claudia 394 `n=` at 4.3 s: sung peak +79 c, output +122 c). The
  worst cases are 40–55 c for 55–135 ms, and both examples sounded OK.
  Not a problem at this size.

## 6. Open questions for the user

1. **R6:** how much offset should a bad note keep? Settled: the optimizer
   with `strength` 2 (median 13 c of a ≥ 30 c error) sounds right.
2. **M7:** how much onset scoop or end fall is acceptable before it sounds
   loose? Keeping about a third of the onset scoop sounds better than
   keeping none (see section 5); the upper limit is still open.
3. **Mode switching:** /z v/ (and /f S/) may later leave harmonic
   resynthesis. Does the corridor or compression then need to differ per
   class, or does one rule still fit?
