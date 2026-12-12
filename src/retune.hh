// Licensed GNU LGPL v2.1 or later: http://www.gnu.org/licenses/lgpl-2.1.html

// Label-aware retuning prototype.
//
// The encoded Audio keeps the pitch that was actually sung: in frames that are
// retuned, env_f0 is replaced by the pYIN f0 and env is re-sampled from the
// original spectrum on that harmonic grid. The correction itself is stored
// separately as one factor r per frame (.retune file); smscript applies it at
// synthesis time by scaling env_f0 and the formant correction ratio, so the
// stored envelope is interpolated only once (together with transposition).

#pragma once

#include "pyin.hh"
#include "spectmorph.hh"

#include <string>
#include <fstream>
#include <sstream>

namespace Retune
{

using namespace SpectMorph;
using std::vector;
using std::string;

enum class LabelClass { SONORANT, VOICED_OBSTRUENT, UNVOICED };
inline LabelClass label_class (const string& label);

struct Params
{
  double smooth_ms   = 100;  // moving average of the pitch deviation (keeps vibrato)
  double amount      = 1;    // 1: fully correct the smoothed deviation
  double ramp_ms     = 20;   // inward crossfade at the edges of retuned regions
  double edge_ms     = 30;   // label tolerance next to boundaries of voiced labels
  double max_dev_st  = 20;   // larger deviations stay untouched (deep /z/ /v/ dips reach about 17 st)
  double flatten_ramp_ms = 30; // flatten mode: vowel side crossfade from smoothed to per frame correction
  bool   flatten_consonants = false; // true: consonants exactly on the note (old behaviour, for A/B)
  double baseline_search_ms = 150;   // how far to look for the vowels around a consonant run
  double consonant_sigma_ms = 10;    // gaussian smoothing of the consonant target pitch

  /* safe corridor around the note for the final retuned pitch (morph partial matching) */
  double corridor_cents = 300;       // retuned pitch stays within +- this (0: off)
  double corridor_knee_cents = 100;  // below this the retuned pitch is not changed

  /* vowel edges: onset/offset glides must not drag the vowel average along */
  double vowel_median_ms = 300;      // local median of the vowel pitch (robust level)
  double vowel_core_cents = 120;     // frames closer than this to the median form the vowel average
  double vowel_hold_ms = 150;        // near vowel edges the level is held at its settled value
  double vowel_knee_cents = 60;      // residual (vibrato) up to this stays unchanged ...
  double vowel_limit_cents = 60;     // ... larger residuals (glides) are log compressed

  /* Viterbi voicing prior from the labels (replaces the harmonic contrast veto) */
  bool   label_voicing_prior = true;
  double prior_vowel = 0.9;            // vowels, diphthongs, syllabic consonants
  double prior_sonorant = 0.8;         // nasals, laterals, j
  double prior_voiced_obstruent = 0.5; // neutral: often (partly) devoiced
  double prior_unvoiced = 0.001;        // strong: fricative noise can look very periodic to YIN
  double prior_ramp_ms = 25;           // crossfade to the neighbour label (label timing tolerance)
};

/* Soft limit (cents) for the pitch excursion of a voiced consonant frame
 * relative to the line between the surrounding vowels; derived from the
 * excursion statistics over all items (median dip per class). */
inline double
excursion_limit_cents (const string& label)
{
  if (label == "r")
    return 100;
  if (label == "z" || label == "v" || label == "Z" || label == "j")
    return 120;
  if (label == ".b" || label == ".d" || label == ".g" || label == "b" || label == "d" || label == "g")
    return 180;
  if (label_class (label) == LabelClass::UNVOICED) /* voiced edge frames */
    return 180;
  return 60; /* nasals, laterals, other sonorants */
}

/* Soft limit of the final retuned pitch (cents relative to the note): identity
 * up to the knee, then a tanh approach to the corridor edge; monotone and
 * smooth, so dips keep their shape but never leave +- corridor. */
inline double
corridor_cents (double y, double knee, double corridor)
{
  const double a = std::abs (y);
  if (corridor <= 0 || a <= knee)
    return y;
  const double span = corridor - knee;
  return std::copysign (knee + span * std::tanh ((a - knee) / span), y);
}

/* Vowel residual (pitch minus the slow vowel level, cents): vibrato passes
 * unchanged, onset and offset glides are log compressed like consonant dips. */
inline double
vowel_residual_cents (double r, double knee, double limit)
{
  const double a = std::abs (r);
  if (a <= knee)
    return r;
  return std::copysign (knee + limit * std::log1p ((a - knee) / limit), r);
}

/* log compression: small movement passes almost unchanged, large dips keep their shape */
inline double
compress_cents (double e, double limit)
{
  return std::copysign (limit * std::log1p (std::abs (e) / limit), e);
}

struct Frame
{
  double time_ms = 0;
  double f0 = 0;          // pYIN Hz, 0 if unvoiced
  double yin_f0 = 0;      // most probable YIN candidate (before Viterbi), 0 if none
  double voiced_prob = 0; // YIN local voicing probability
  bool   viterbi_voiced = false;
  double harmonic_contrast = 0; // dB, input to the Viterbi voicing veto
  double weight = 0;      // 0..1 retune weight
  double factor = 1;      // r
  bool   new_env = false; // env/env_f0 replaced from pYIN f0
  double baseline = 0;    // Hz, vowel line under a consonant run (0 if none)
};

inline LabelClass
label_class (const string& label)
{
  static const char *unvoiced[] = {
    "_", "!", "?", ".?", ".p", ".t", ".k", "p", "t", "k", "p_}", "t_}", "k_}",
    "f", "s", "S", "x", "C", "h"
  };
  static const char *voiced_obstruent[] = {
    ".b", ".d", ".g", "b", "d", "g", "z", "v", "Z", "r"
  };
  for (auto l : unvoiced)
    if (label == l)
      return LabelClass::UNVOICED;
  for (auto l : voiced_obstruent)
    if (label == l)
      return LabelClass::VOICED_OBSTRUENT;
  return LabelClass::SONORANT; // vowels, diphthongs, nasals, laterals, syllabic consonants, j
}

/* syllable nuclei: vowels, diphthongs and syllabic consonants (SAMPA, l= n= m=)
 * get smoothed retune (vibrato kept), everything else voiced is flattened per frame */
inline bool
is_vowel (const string& label)
{
  if (label.empty())
    return false;
  if (label.size() >= 2 && label.back() == '=')
    return true;
  return string ("aeiouEIOUYy29@6").find (label[0]) != string::npos;
}

struct Label
{
  double start = 0;
  string label;
};

inline bool
load_labels (const string& filename, vector<Label>& labels)
{
  std::ifstream in (filename);
  if (!in)
    return false;
  string line;
  while (std::getline (in, line))
    {
      std::istringstream ls (line);
      double start, end;
      string label;
      if (ls >> start >> end >> label)
        labels.push_back ({ start, label });
    }
  return !labels.empty();
}

/* Same envelope rule as Encoder::estimate_spectral_envelope, on the encoder's
 * framing (window, zeropadding), but on the harmonic grid of the given f0. */
class EnvelopeEstimator
{
  const vector<float>& samples;
  double mix_freq;
  int frame_size, block_size, zeropad;
  vector<float> window;
  double window_scale = 0;
  float *fft_in = nullptr, *fft_out = nullptr;
public:
  EnvelopeEstimator (const vector<float>& samples, const SpectMorph::Audio& audio) :
    samples (samples),
    mix_freq (audio.mix_freq),
    zeropad (audio.zeropad)
  {
    frame_size = sm_round_positive (audio.frame_size_ms * mix_freq / 1000);
    block_size = 1;
    while (block_size < frame_size)
      block_size *= 2;
    window.resize (frame_size);
    double window_weight = 0;
    for (int i = 0; i < frame_size; i++)
      {
        window[i] = SpectMorph::window_cos (2.0 * i / (frame_size - 1) - 1.0);
        window_weight += window[i];
      }
    window_scale = 2.0 / window_weight;
    fft_in = SpectMorph::FFT::new_array_float (block_size * zeropad);
    fft_out = SpectMorph::FFT::new_array_float (block_size * zeropad);
  }
  ~EnvelopeEstimator()
  {
    SpectMorph::FFT::free_array_float (fft_in);
    SpectMorph::FFT::free_array_float (fft_out);
  }
  // start: first sample of the frame in the original input (may be negative)
  vector<uint16_t>
  envelope (int64_t start, double f0_hz)
  {
    const size_t N = block_size * zeropad;
    std::fill (fft_in, fft_in + N, 0.f);
    for (int i = 0; i < frame_size; i++)
      {
        int64_t pos = start + i;
        if (pos >= 0 && pos < int64_t (samples.size()))
          fft_in[i] = samples[pos] * window[i];
      }
    SpectMorph::FFT::fftar_float (N, fft_in, fft_out);
    vector<float> senv;
    for (size_t i = 0; i < N; i += 2)
      {
        double re = fft_out[i];
        double im = i ? fft_out[i + 1] : 0; // fft_out[1] is the nyquist bin
        double mag = sqrt (re * re + im * im) * window_scale;
        double bin_freq = i * mix_freq / 2 / N;
        int rifreq = sm_round_positive (bin_freq / f0_hz);
        if (rifreq >= int (senv.size()))
          senv.resize (rifreq + 1);
        if (mag > senv[rifreq])
          senv[rifreq] = mag;
      }
    vector<uint16_t> env;
    for (auto e : senv)
      env.push_back (SpectMorph::sm_factor2idb (e));
    return env;
  }
};

inline double
label_prior (const string& label, const Params& params)
{
  if (is_vowel (label))
    return params.prior_vowel;
  switch (label_class (label))
    {
    case LabelClass::UNVOICED:         return params.prior_unvoiced;
    case LabelClass::VOICED_OBSTRUENT: return params.prior_voiced_obstruent;
    default:                           return params.prior_sonorant;
    }
}

/* per frame voicing prior: prior of the frame's label, crossfaded to the
 * neighbour label within prior_ramp_ms of a boundary (50/50 at the boundary) */
inline vector<double>
label_voicing_prior (const vector<Label>& labels, const vector<int64_t>& centers, double mix_freq, const Params& params)
{
  vector<double> prior (centers.size(), 0.5);
  if (labels.empty())
    return prior;
  const double ramp = params.prior_ramp_ms / 1000;
  for (size_t i = 0; i < centers.size(); i++)
    {
      const double t = centers[i] / mix_freq;
      size_t k = 0;
      while (k + 1 < labels.size() && labels[k + 1].start <= t)
        k++;
      double p = label_prior (labels[k].label, params);
      const double d_left = t - labels[k].start;
      const double d_right = k + 1 < labels.size() ? labels[k + 1].start - t : 1e9;
      if (k > 0 && d_left < ramp && d_left <= d_right)
        {
          const double w = 0.5 * (1 - std::max (0.0, d_left) / ramp);
          p = (1 - w) * p + w * label_prior (labels[k - 1].label, params);
        }
      else if (k + 1 < labels.size() && d_right < ramp)
        {
          const double w = 0.5 * (1 - d_right / ramp);
          p = (1 - w) * p + w * label_prior (labels[k + 1].label, params);
        }
      prior[i] = p;
    }
  return prior;
}

/* Analyzes the original samples with pYIN, decides per frame what to retune
 * (pYIN voicing gated by labels), replaces env/env_f0 of retuned frames in
 * audio and returns the per frame retune factors. */
inline bool
analyze (SpectMorph::Audio& audio, const vector<float>& samples, const vector<Label>& labels,
         const Params& params, vector<Frame>& out)
{
  const double mix_freq = audio.mix_freq;
  const double fundamental = audio.fundamental_freq;
  const int frame_size = sm_round_positive (audio.frame_size_ms * mix_freq / 1000);
  const double frame_step = audio.frame_step_ms * mix_freq / 1000;
  const size_t n_frames = audio.contents.size();

  /* frame i covers [i * step - zero_values_at_start, + frame_size) of the input */
  vector<int64_t> starts (n_frames), centers (n_frames);
  out.assign (n_frames, Frame());
  for (size_t i = 0; i < n_frames; i++)
    {
      starts[i] = sm_round_positive (i * frame_step) - audio.zero_values_at_start;
      centers[i] = starts[i] + frame_size / 2;
      out[i].time_ms = centers[i] * 1000 / mix_freq;
    }

  constexpr size_t win = 1500;
  PYinProto::PYin::Params pp;
  pp.mix_freq = mix_freq;
  pp.min_freq = mix_freq / (win - 2);
  pp.max_freq = mix_freq / 2;
  pp.window_size = win;
  pp.expected_f0 = fundamental;
  PYinProto::PYin pyin (pp);
  if (params.label_voicing_prior)
    pyin.set_voiced_prior (label_voicing_prior (labels, centers, mix_freq, params));
  vector<PYinProto::PYin::Frame> pframes;
  if (!pyin.analyze (samples, centers, pframes))
    return false;

  /* label class per frame, and distance to the nearest boundary of a voiced
   * label (sonorant or voiced obstruent): voicing often starts a little before
   * the labelled /v/ or /z/, or ends a little after a vowel */
  auto is_voiced_class = [] (const string& label) { return label_class (label) != LabelClass::UNVOICED; };
  vector<double> voiced_edges;
  for (size_t k = 1; k < labels.size(); k++)
    if (is_voiced_class (labels[k - 1].label) || is_voiced_class (labels[k].label))
      voiced_edges.push_back (labels[k].start);

  /* allowed: frame gets retuned (label gate); trusted: pitch is reliable enough
   * for the safety corridor, also where the label gate keeps the frame untouched */
  vector<bool> allowed (n_frames), vowel (n_frames), trusted (n_frames);
  vector<string> frame_label (n_frames);
  for (size_t i = 0; i < n_frames; i++)
    {
      const double t = centers[i] / mix_freq;
      string label = "_";
      for (const auto& l : labels)
        if (l.start <= t)
          label = l.label;
      const LabelClass cls = label_class (label);
      frame_label[i] = label;
      double edge_dist = 1e9;
      for (double e : voiced_edges)
        edge_dist = std::min (edge_dist, std::abs (t - e));

      /* Viterbi output is quantized to 10 cent bins: use the closest
       * (parabolically interpolated) YIN candidate instead */
      double f0 = 0;
      if (pframes[i].voiced && pframes[i].freq > 0)
        {
          f0 = pframes[i].freq;
          double best_cents = 30;
          for (const auto& c : pyin.observations()[i].candidates)
            {
              double cents = std::abs (1200 * log2 (c.freq / pframes[i].freq));
              if (cents < best_cents)
                {
                  best_cents = cents;
                  f0 = c.freq;
                }
            }
        }
      out[i].f0 = f0;
      const auto& observation = pyin.observations()[i];
      double best_prob = 0;
      for (const auto& c : observation.candidates)
        if (c.probability > best_prob)
          {
            best_prob = c.probability;
            out[i].yin_f0 = c.freq;
          }
      out[i].voiced_prob = pframes[i].voiced_probability;
      out[i].viterbi_voiced = pframes[i].voiced;
      out[i].harmonic_contrast = observation.harmonic_contrast;
      bool ok = f0 > 0;
      if (ok && std::abs (12 * log2 (f0 / fundamental)) > params.max_dev_st)
        ok = false;
      trusted[i] = ok;
      if (cls == LabelClass::UNVOICED && edge_dist * 1000 > params.edge_ms)
        ok = false;
      allowed[i] = ok;
      vowel[i] = ok && is_vowel (label);
    }

  /* inward ramps: weight grows with the distance to the nearest disallowed frame */
  const double ramp_frames = std::max (1.0, params.ramp_ms / audio.frame_step_ms);
  vector<int> dist (n_frames, 0);
  int d = 0;
  for (size_t i = 0; i < n_frames; i++)
    dist[i] = d = allowed[i] ? d + 1 : 0;
  d = 0;
  for (size_t i = n_frames; i-- > 0;)
    {
      d = allowed[i] ? d + 1 : 0;
      dist[i] = std::min (dist[i], d);
    }
  for (size_t i = 0; i < n_frames; i++)
    out[i].weight = std::min (1.0, dist[i] / ramp_frames);

  /* Correction (log deviation from the nominal note):
   *  - vowels: the slow pitch level (moving average over the vowel frames
   *    near the local median, so onset/offset glides don't drag it along) is
   *    corrected, vibrato stays and glides are log compressed around it
   *  - voiced consonants: the pitch follows a line between the retuned
   *    surrounding vowels plus the log compressed own excursion from that
   *    line, so natural dips stay but get smaller (flatten mode: exactly
   *    on the note, with a crossfade on the vowel side) */
  vector<double> deviation (n_frames, 0);
  for (size_t i = 0; i < n_frames; i++)
    if (trusted[i])
      deviation[i] = log (out[i].f0 / fundamental);

  const int smooth_frames = params.smooth_ms / audio.frame_step_ms / 2;
  const double flatten_frames = std::max (1.0, params.flatten_ramp_ms / audio.frame_step_ms);
  vector<double> consonant_dist (n_frames, 1e9);
  if (params.flatten_consonants)
    for (size_t i = 0; i < n_frames; i++)
      if (allowed[i] && !vowel[i])
        for (int j = std::max (0, int (i - flatten_frames)); j <= std::min (int (n_frames) - 1, int (i + flatten_frames)); j++)
          consonant_dist[j] = std::min (consonant_dist[j], std::abs (double (j) - double (i)));

  /* robust slow vowel level (log): moving average over "core" vowel frames,
   * i.e. frames close to the local median; glide frames are excluded */
  vector<double> vowel_level (n_frames, 0);
  if (!params.flatten_consonants)
    {
      const int median_frames = params.vowel_median_ms / audio.frame_step_ms / 2;
      const double core = params.vowel_core_cents * M_LN2 / 1200;
      vector<double> local_median (n_frames, 0);
      vector<bool> core_frame (n_frames, false);
      vector<double> window;
      for (size_t i = 0; i < n_frames; i++)
        {
          if (!vowel[i])
            continue;
          window.clear();
          for (int j = std::max (0, int (i) - median_frames); j <= std::min (int (n_frames) - 1, int (i) + median_frames); j++)
            if (vowel[j])
              window.push_back (deviation[j]);
          std::nth_element (window.begin(), window.begin() + window.size() / 2, window.end());
          local_median[i] = window[window.size() / 2];
          core_frame[i] = std::abs (deviation[i] - local_median[i]) < core;
        }
      for (size_t i = 0; i < n_frames; i++)
        {
          if (!vowel[i])
            continue;
          double sum = 0;
          int count = 0;
          for (int j = int (i) - smooth_frames; j <= int (i) + smooth_frames; j++)
            if (j >= 0 && j < int (n_frames) && vowel[j] && core_frame[j])
              {
                sum += deviation[j];
                count++;
              }
          vowel_level[i] = count ? sum / count : local_median[i];
        }
      /* The level a vowel is retuned against is the one it settles on: an onset
       * that holds a lower pitch for a moment before gliding up would otherwise
       * first be taken as the level (output on the note) and then become a dip
       * (output goes down and up again). So hold the level over the first and
       * last vowel_hold_ms of each vowel run; short runs use their middle. */
      const int hold = params.vowel_hold_ms / audio.frame_step_ms;
      size_t a = 0;
      while (a < n_frames)
        {
          if (!vowel[a])
            {
              a++;
              continue;
            }
          size_t b = a;
          while (b + 1 < n_frames && vowel[b + 1])
            b++;
          if (int (b - a) > 2 * hold)
            {
              for (size_t i = a; i < a + hold; i++)
                vowel_level[i] = vowel_level[a + hold];
              for (size_t i = b - hold + 1; i <= b; i++)
                vowel_level[i] = vowel_level[b - hold];
            }
          else
            {
              const double mid = vowel_level[(a + b) / 2];
              for (size_t i = a; i <= b; i++)
                vowel_level[i] = mid;
            }
          a = b + 1;
        }
    }

  vector<double> correction (n_frames, 0);
  for (size_t i = 0; i < n_frames; i++)
    {
      if (!allowed[i])
        continue;
      correction[i] = deviation[i];
      if (vowel[i] && !params.flatten_consonants)
        {
          const double r_cents = 1200 / M_LN2 * (deviation[i] - vowel_level[i]);
          const double target = vowel_residual_cents (r_cents, params.vowel_knee_cents, params.vowel_limit_cents) * M_LN2 / 1200;
          correction[i] = deviation[i] - target;
        }
      else if (vowel[i])
        {
          double sum = 0;
          int count = 0;
          for (int j = int (i) - smooth_frames; j <= int (i) + smooth_frames; j++)
            if (j >= 0 && j < int (n_frames) && vowel[j])
              {
                sum += deviation[j];
                count++;
              }
          const double flatten = std::max (0.0, 1 - consonant_dist[i] / flatten_frames);
          correction[i] = flatten * deviation[i] + (1 - flatten) * sum / count;
        }
    }

  if (!params.flatten_consonants)
    {
      /* settled retuned vowel pitch (log, relative to the note) as baseline anchors:
       * the smoothed vowel deviation minus its correction, so 0 (the note) for
       * amount = 1; not the frame pitch itself, which may still be in an onset
       * glide or anywhere in the vibrato cycle */
      auto vowel_out = [&] (size_t j) { return (1 - params.amount * out[j].weight) * vowel_level[j]; };
      const int search = params.baseline_search_ms / audio.frame_step_ms;
      const double sigma = std::max (1e-3, params.consonant_sigma_ms / audio.frame_step_ms);
      const int radius = std::ceil (3 * sigma);
      size_t i = 0;
      while (i < n_frames)
        {
          if (!allowed[i] || vowel[i])
            {
              i++;
              continue;
            }
          size_t a = i, b = i;
          while (b + 1 < n_frames && allowed[b + 1] && !vowel[b + 1])
            b++;
          int left = -1, right = -1;
          for (int j = int (a) - 1; j >= 0 && j >= int (a) - search && left < 0; j--)
            if (vowel[j])
              left = j;
          for (int j = b + 1; j < int (n_frames) && j <= int (b) + search && right < 0; j++)
            if (vowel[j])
              right = j;
          vector<double> target (b - a + 1);
          for (size_t k = a; k <= b; k++)
            {
              /* the excursion is measured against the line through the sung vowel
               * levels (a consonant sung at the same pitch as a flat vowel is no
               * dip), and placed onto the line through the retuned vowel levels */
              auto line = [&] (auto level) {
                if (left >= 0 && right >= 0)
                  {
                    const double x = double (int (k) - left) / (right - left);
                    return level (left) * (1 - x) + level (right) * x;
                  }
                if (left >= 0)
                  return level (left);
                if (right >= 0)
                  return level (right);
                return 0.0;
              };
              const double sung_base = line ([&] (size_t j) { return vowel_level[j]; });
              const double base = line (vowel_out);
              out[k].baseline = fundamental * exp (base);
              const double e_cents = 1200 / M_LN2 * (deviation[k] - sung_base);
              const double c_cents = compress_cents (e_cents, excursion_limit_cents (frame_label[k]));
              target[k - a] = base + c_cents * M_LN2 / 1200;
            }
          /* light gaussian smoothing inside the run against pYIN frame jitter */
          for (size_t k = a; k <= b; k++)
            {
              double sum = 0, wsum = 0;
              for (int j = std::max (int (a), int (k) - radius); j <= std::min (int (b), int (k) + radius); j++)
                {
                  const double u = (j - int (k)) / sigma;
                  const double w = exp (-0.5 * u * u);
                  sum += w * target[j - a];
                  wsum += w;
                }
              correction[k] = deviation[k] - sum / wsum;
            }
          i = b + 1;
        }
    }
  /* Safety corridor for every trusted frame, also those the label gate keeps
   * untouched (weight 0): it is a pointwise function of the (continuous)
   * weighted pitch, so it adds no jumps. Only next to frames above max_dev_st
   * (suspected octave errors, kept as they are) the corridor ramps in. */
  vector<int> cdist (n_frames, 0);
  auto barrier = [&] (size_t j) { return !trusted[j] && out[j].f0 > 0; };
  d = ramp_frames;
  for (size_t i = 0; i < n_frames; i++)
    cdist[i] = d = barrier (i) ? 0 : d + 1;
  d = ramp_frames;
  for (size_t i = n_frames; i-- > 0;)
    {
      d = barrier (i) ? 0 : d + 1;
      cdist[i] = std::min (cdist[i], d);
    }
  const double knee = params.corridor_knee_cents * M_LN2 / 1200;
  const double corridor = params.corridor_cents * M_LN2 / 1200;
  for (size_t i = 0; i < n_frames; i++)
    if (trusted[i])
      {
        const double y = deviation[i] - params.amount * out[i].weight * correction[i]; // retuned pitch (log, rel. note)
        const double strength = std::min (1.0, cdist[i] / ramp_frames);
        const double y_safe = y + strength * (corridor_cents (y, knee, corridor) - y);
        out[i].factor = exp (y_safe - deviation[i]);
      }

  /* store the sung pitch and its envelope for frames with a retune factor */
  EnvelopeEstimator env_est (samples, audio);
  for (size_t i = 0; i < n_frames; i++)
    {
      if (!trusted[i])
        continue;
      auto& block = audio.contents[i];
      block.env = env_est.envelope (starts[i], out[i].f0);
      block.env_f0 = out[i].f0 / fundamental;
      out[i].new_env = true;
    }
  return true;
}

inline bool
save (const string& filename, const vector<Frame>& frames, double fundamental)
{
  FILE *f = fopen (filename.c_str(), "w");
  if (!f)
    return false;
  fprintf (f, "%s\n", SpectMorph::string_printf ("# fundamental_hz %.6f", fundamental).c_str());
  fprintf (f, "# time_ms retune_factor weight pyin_f0_hz yin_f0_hz voiced_prob viterbi_voiced harmonic_contrast_db baseline_hz\n");
  for (const auto& frame : frames)
    fprintf (f, "%s\n", SpectMorph::string_printf ("%f %.9f %.6f %.4f %.4f %.6f %d %.3f %.4f", frame.time_ms, frame.factor, frame.weight, frame.f0,
                                                          frame.yin_f0, frame.voiced_prob, int (frame.viterbi_voiced), frame.harmonic_contrast,
                                                          frame.baseline).c_str()); // avoid i18n
  return fclose (f) == 0;
}

}
