// Licensed GNU LGPL v2.1 or later: http://www.gnu.org/licenses/lgpl-2.1.html

// Shared parts of retuning (see retunebench.hh and RETUNE-REQUIREMENTS.md):
// labels, the label voicing prior for pYIN, the envelope on the sung pitch
// and the .retune file format.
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
  /* Viterbi voicing prior from the labels */
  double prior_vowel = 0.9;            // vowels, diphthongs, syllabic consonants
  double prior_sonorant = 0.8;         // nasals, laterals, j
  double prior_voiced_obstruent = 0.5; // neutral: often (partly) devoiced
  double prior_unvoiced = 0.001;       // strong: fricative noise can look very periodic to YIN
  double prior_ramp_ms = 25;           // crossfade to the neighbour label (label timing tolerance)
};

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

/* Label syntax. Items use plain SAMPA: "a", "l=", "a_I", ".b", "p_}".
 * Insertions add a held phone and/or a dynamic marking:
 *   "l_l-mf", "a_a-p", "e_e", "6-6-pp"   phone held as a note ("X_X" or "X-X")
 *   "b-f", "k-pp"                        plosive release with a dynamic
 * parse_label() returns the phone (dynamic removed) and whether it is held. */
struct PhoneLabel
{
  string phone;
  bool   held = false;
};

inline PhoneLabel
parse_label (const string& label)
{
  PhoneLabel result;
  string s = label;
  const size_t dash = s.rfind ('-');
  if (dash != string::npos && dash > 0)
    {
      const string dyn = s.substr (dash + 1);
      if (dyn == "pp" || dyn == "p" || dyn == "mp" || dyn == "mf" || dyn == "f" || dyn == "ff")
        s.resize (dash);
    }
  for (char sep : { '_', '-' })
    {
      const size_t pos = s.find (sep);
      if (pos != string::npos && pos > 0 && s.substr (0, pos) == s.substr (pos + 1))
        {
          result.phone = s.substr (0, pos);
          result.held = true;
          return result;
        }
    }
  result.phone = s;
  return result;
}

inline LabelClass
phone_class (const string& phone)
{
  static const char *unvoiced[] = {
    "_", "!", "?", ".?", ".p", ".t", ".k", "p", "t", "k", "p_}", "t_}", "k_}",
    "f", "s", "S", "x", "C", "h"
  };
  static const char *voiced_obstruent[] = {
    ".b", ".d", ".g", "b", "d", "g", "z", "v", "Z", "r"
  };
  for (auto l : unvoiced)
    if (phone == l)
      return LabelClass::UNVOICED;
  for (auto l : voiced_obstruent)
    if (phone == l)
      return LabelClass::VOICED_OBSTRUENT;
  return LabelClass::SONORANT; // vowels, diphthongs, nasals, laterals, syllabic consonants, j
}

inline LabelClass
label_class (const string& label)
{
  return phone_class (parse_label (label).phone);
}

/* syllable nuclei: vowels, diphthongs and syllabic consonants (SAMPA, l= n= m=),
 * plus voiced phones held as a note in insertions (l_l, m_m, z_z, ...);
 * they define the sung note level */
inline bool
is_vowel (const string& label)
{
  const PhoneLabel p = parse_label (label);
  const string& phone = p.phone;
  if (phone.empty())
    return false;
  if (phone.size() >= 2 && phone.back() == '=')
    return true;
  if (string ("aeiouEIOUYy29@6").find (phone[0]) != string::npos)
    return true;
  return p.held && phone_class (phone) != LabelClass::UNVOICED;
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
