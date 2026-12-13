// Licensed GNU LGPL v2.1 or later: http://www.gnu.org/licenses/lgpl-2.1.html

/* Common frame for comparing retuning algorithms (see RETUNE-REQUIREMENTS.md).
 *
 * The work is split in three fixed parts and one exchangeable part:
 *
 *  1. front_end():  pYIN with the label voicing prior -> per frame pitch,
 *                   voicing and label (slow; can be cached in a .pitch file)
 *  2. segments:     a frame takes part if it is voiced and within max_dev_st
 *                   of the note; each run of such frames is one Segment
 *  3. ALGORITHM:    Segment (sung pitch in cents, labels) -> output pitch in
 *                   cents, see retunealgos.hh
 *  4. to_frames() / store_envelopes(): retune factors (.retune file) and the
 *                   envelope on the sung pitch (mkplan only)
 *
 * An algorithm only sees one segment at a time and only returns the output
 * pitch, so the voicing decision, the file formats and the evaluation are the
 * same for all algorithms.
 */

#pragma once

#include "retune.hh"

#include <functional>

namespace RetuneBench
{

using namespace SpectMorph;
using std::vector;
using std::string;

/* ---------- 1. front end ---------- */

struct PitchFrame
{
  double time_ms = 0;
  double f0 = 0;                // pYIN Hz (refined to the nearest YIN candidate), 0 if unvoiced
  double yin_f0 = 0;            // most probable YIN candidate before Viterbi
  double voiced_prob = 0;       // YIN local voicing probability
  bool   viterbi_voiced = false;
  double harmonic_contrast = 0; // dB, diagnostic only
  string label = "_";           // SAMPA label at the frame center
};

struct PitchTrack
{
  double fundamental = 0;       // Hz, the note
  double step_ms = 0;           // analysis frame step
  vector<PitchFrame> frames;    // one per frame of the encoded .sm
};

inline bool
front_end (const SpectMorph::Audio& audio, const vector<float>& samples, const vector<Retune::Label>& labels,
           const Retune::Params& voicing, PitchTrack& track)
{
  const double mix_freq = audio.mix_freq;
  const int frame_size = sm_round_positive (audio.frame_size_ms * mix_freq / 1000);
  const double frame_step = audio.frame_step_ms * mix_freq / 1000;
  const size_t n_frames = audio.contents.size();

  track.fundamental = audio.fundamental_freq;
  track.step_ms = audio.frame_step_ms;
  track.frames.assign (n_frames, PitchFrame());

  vector<int64_t> centers (n_frames);
  for (size_t i = 0; i < n_frames; i++)
    {
      const int64_t start = sm_round_positive (i * frame_step) - audio.zero_values_at_start;
      centers[i] = start + frame_size / 2;
      track.frames[i].time_ms = centers[i] * 1000 / mix_freq;
    }

  constexpr size_t win = 1500;
  PYinProto::PYin::Params pp;
  pp.mix_freq = mix_freq;
  pp.min_freq = mix_freq / (win - 2);
  pp.max_freq = mix_freq / 2;
  pp.window_size = win;
  pp.expected_f0 = audio.fundamental_freq;
  PYinProto::PYin pyin (pp);
  pyin.set_voiced_prior (Retune::label_voicing_prior (labels, centers, mix_freq, voicing));
  vector<PYinProto::PYin::Frame> pframes;
  if (!pyin.analyze (samples, centers, pframes))
    return false;

  for (size_t i = 0; i < n_frames; i++)
    {
      auto& out = track.frames[i];
      const double t = centers[i] / mix_freq;
      for (const auto& l : labels)
        if (l.start <= t)
          out.label = l.label;

      const auto& observation = pyin.observations()[i];
      /* Viterbi output is quantized to 10 cent bins: use the closest YIN candidate */
      if (pframes[i].voiced && pframes[i].freq > 0)
        {
          out.f0 = pframes[i].freq;
          double best_cents = 30;
          for (const auto& c : observation.candidates)
            {
              const double cents = std::abs (1200 * log2 (c.freq / pframes[i].freq));
              if (cents < best_cents)
                {
                  best_cents = cents;
                  out.f0 = c.freq;
                }
            }
        }
      double best_prob = 0;
      for (const auto& c : observation.candidates)
        if (c.probability > best_prob)
          {
            best_prob = c.probability;
            out.yin_f0 = c.freq;
          }
      out.voiced_prob = pframes[i].voiced_probability;
      out.viterbi_voiced = pframes[i].voiced;
      out.harmonic_contrast = observation.harmonic_contrast;
    }
  return true;
}

/* .pitch cache file: the front end result of one item */
inline bool
save_pitch (const string& filename, const PitchTrack& track)
{
  FILE *f = fopen (filename.c_str(), "w");
  if (!f)
    return false;
  fprintf (f, "%s\n", string_printf ("# fundamental_hz %.6f", track.fundamental).c_str());
  fprintf (f, "%s\n", string_printf ("# step_ms %.9f", track.step_ms).c_str());
  fprintf (f, "# time_ms f0_hz yin_f0_hz voiced_prob viterbi_voiced harmonic_contrast_db label\n");
  for (const auto& fr : track.frames)
    fprintf (f, "%s %s\n", string_printf ("%.6f %.9f %.9f %.6f %d %.3f", fr.time_ms, fr.f0, fr.yin_f0, fr.voiced_prob,
                                          int (fr.viterbi_voiced), fr.harmonic_contrast).c_str(), fr.label.c_str()); // avoid i18n
  return fclose (f) == 0;
}

inline bool
load_pitch (const string& filename, PitchTrack& track)
{
  std::ifstream in (filename);
  if (!in)
    return false;
  track = PitchTrack();
  string line;
  while (std::getline (in, line))
    {
      std::istringstream ls (line);
      ls.imbue (std::locale::classic());
      if (line.rfind ("# fundamental_hz ", 0) == 0)
        {
          string a, b;
          ls >> a >> b >> track.fundamental;
          continue;
        }
      if (line.rfind ("# step_ms ", 0) == 0)
        {
          string a, b;
          ls >> a >> b >> track.step_ms;
          continue;
        }
      if (line.empty() || line[0] == '#')
        continue;
      PitchFrame fr;
      int voiced = 0;
      if (ls >> fr.time_ms >> fr.f0 >> fr.yin_f0 >> fr.voiced_prob >> voiced >> fr.harmonic_contrast >> fr.label)
        {
          fr.viterbi_voiced = voiced;
          track.frames.push_back (fr);
        }
    }
  return track.fundamental > 0 && track.step_ms > 0 && !track.frames.empty();
}

/* ---------- 2. segments and 3. algorithm interface ---------- */

struct Segment
{
  double step_ms = 0;           // frame step
  double start_ms = 0;          // time of the first frame
  vector<double> pitch;         // sung pitch, cents relative to the note
  vector<string> label;         // SAMPA label per frame (labels may be 10-30 ms off)
  vector<bool>   vowel;         // Retune::is_vowel (label): vowels, diphthongs, syllabic consonants, held voiced phones
};

struct SegmentResult
{
  vector<double> output;        // retuned pitch, cents relative to the note (same size as pitch)
  vector<double> offset;        // optional: estimated sung note level in cents (diagnostic, may be empty)
};

using Algorithm = std::function<SegmentResult (const Segment&)>;

struct Params
{
  double max_dev_st = 20;       // pitch further from the note is treated as a tracking error (left untouched)
  Retune::Params voicing;       // label voicing prior for pYIN (prior_* values)
};

inline bool
active (const PitchFrame& fr, double fundamental, const Params& params)
{
  return fr.f0 > 0 && std::abs (12 * log2 (fr.f0 / fundamental)) <= params.max_dev_st;
}

/* run the algorithm on every segment, return the .retune frames */
inline bool
to_frames (const PitchTrack& track, const Algorithm& algorithm, const Params& params, vector<Retune::Frame>& out)
{
  const size_t n = track.frames.size();
  out.assign (n, Retune::Frame());
  for (size_t i = 0; i < n; i++)
    {
      const auto& fr = track.frames[i];
      out[i].time_ms = fr.time_ms;
      out[i].f0 = fr.f0;
      out[i].yin_f0 = fr.yin_f0;
      out[i].voiced_prob = fr.voiced_prob;
      out[i].viterbi_voiced = fr.viterbi_voiced;
      out[i].harmonic_contrast = fr.harmonic_contrast;
    }
  for (size_t a = 0; a < n;)
    {
      if (!active (track.frames[a], track.fundamental, params))
        {
          a++;
          continue;
        }
      size_t b = a;
      while (b < n && active (track.frames[b], track.fundamental, params))
        b++;
      Segment seg;
      seg.step_ms = track.step_ms;
      seg.start_ms = track.frames[a].time_ms;
      for (size_t i = a; i < b; i++)
        {
          seg.pitch.push_back (1200 * log2 (track.frames[i].f0 / track.fundamental));
          seg.label.push_back (track.frames[i].label);
          seg.vowel.push_back (Retune::is_vowel (track.frames[i].label));
        }
      const SegmentResult res = algorithm (seg);
      if (res.output.size() != seg.pitch.size() || (!res.offset.empty() && res.offset.size() != seg.pitch.size()))
        {
          fprintf (stderr, "retune: algorithm returned %zd values for a segment of %zd frames\n", res.output.size(), seg.pitch.size());
          return false;
        }
      for (size_t i = a; i < b; i++)
        {
          const double y = res.output[i - a];
          if (!std::isfinite (y))
            {
              fprintf (stderr, "retune: algorithm returned a non-finite pitch at %.1f ms\n", track.frames[i].time_ms);
              return false;
            }
          out[i].weight = 1;
          out[i].factor = exp2 ((y - seg.pitch[i - a]) / 1200);
          if (!res.offset.empty())
            out[i].baseline = track.fundamental * exp2 (res.offset[i - a] / 1200);
        }
      a = b;
    }
  return true;
}

/* ---------- 4. envelope on the sung pitch (mkplan) ---------- */

/* frames with a retune factor get env/env_f0 from the sung pitch, so that
 * smscript can apply the factor without moving the formants */
inline void
store_envelopes (SpectMorph::Audio& audio, const vector<float>& samples, vector<Retune::Frame>& frames)
{
  const double frame_step = audio.frame_step_ms * audio.mix_freq / 1000;
  Retune::EnvelopeEstimator env_est (samples, audio);
  for (size_t i = 0; i < frames.size(); i++)
    if (frames[i].weight > 0 && frames[i].f0 > 0)
      {
        const int64_t start = sm_round_positive (i * frame_step) - audio.zero_values_at_start;
        auto& block = audio.contents[i];
        block.env = env_est.envelope (start, frames[i].f0);
        block.env_f0 = frames[i].f0 / audio.fundamental_freq;
        frames[i].new_env = true;
      }
}

}
