// Licensed GNU LGPL v2.1 or later: http://www.gnu.org/licenses/lgpl-2.1.html
//
// Replace the spectral envelopes in an .sm file, computed from the original
// recording on the f0 that is already stored per frame (env_f0):
//
//   conv   SpectMorph rule: maximum of the spectrum within +-f0/2 of each harmonic
//   te     True Envelope (Imai/Abe, Roebel/Rodet): iterative cepstral smoothing,
//          order fs/(2 f0), until no spectral bin exceeds the envelope by > 2 dB;
//          the spectrum below the first partial is filled with its level
//   te-raw the same without filling: the envelope collapses below f0 and
//          overshoots between the first two partials
//   ct     CheapTrick (Morise 2015, as in WORLD): 3 T0 window, power smoothing
//          2/3 f0, liftering with spectral recovery q1 = -0.15
//
// te and ct are stored with <oversample> points per harmonic.
//
// usage: env-convert <in.sm> <in.flac> convert <method> <oversample> <out.sm>
//        env-convert <in.sm> <in.flac> check
//        env-convert <in.sm> <in.flac> dump <time_ms>
#include "../src/retune.hh"

using namespace SpectMorph;
using std::vector;
using std::string;

static vector<double> // power/real spectrum bins 0..N/2 -> forward real FFT, returns re/im pairs
rfft (const vector<double>& in)
{
  const size_t N = in.size();
  float *fin = FFT::new_array_float (N), *fout = FFT::new_array_float (N);
  for (size_t i = 0; i < N; i++)
    fin[i] = in[i];
  FFT::fftar_float (N, fin, fout);
  vector<double> out (N + 2);
  for (size_t i = 2; i < N; i++)
    out[i] = fout[i];
  out[0] = fout[0];
  out[N] = fout[1];
  FFT::free_array_float (fin);
  FFT::free_array_float (fout);
  return out;
}

static vector<double> // real symmetric data given as bins 0..N/2 -> transform bins 0..N/2
symfft (const vector<double>& half)
{
  const size_t H = half.size() - 1, N = 2 * H;
  vector<double> full (N);
  for (size_t i = 0; i <= H; i++)
    full[i] = full[(N - i) % N] = half[i];
  auto spec = rfft (full);
  vector<double> out (H + 1);
  for (size_t i = 0; i <= H; i++)
    out[i] = spec[2 * i];
  return out;
}

static double
interp (const vector<double>& v, double p)
{
  p = std::clamp (p, 0.0, double (v.size() - 1));
  const size_t i = std::min<size_t> (p, v.size() - 2);
  return v[i] + (v[i + 1] - v[i]) * (p - i);
}

struct EnvCurve // amplitude (dB) on bins 0..N/2
{
  vector<double> db;
  double bin_hz = 0;
  double at (double freq) const { return interp (db, freq / bin_hz); }
};

struct Analyzer
{
  const vector<float>& samples;
  double fs;
  int frame_size, block_size = 1, zeropad;

  Analyzer (const vector<float>& samples, const Audio& audio) :
    samples (samples), fs (audio.mix_freq), zeropad (audio.zeropad)
  {
    frame_size = sm_round_positive (audio.frame_size_ms * fs / 1000);
    while (block_size < frame_size)
      block_size *= 2;
  }
  double sample (int64_t p) const { return p >= 0 && p < int64_t (samples.size()) ? samples[p] : 0; }

  EnvCurve spectrum (int64_t start) const // encoder framing
  {
    const size_t N = block_size * zeropad;
    vector<double> x (N);
    double sum = 0;
    for (int i = 0; i < frame_size; i++)
      {
        const double w = window_cos (2.0 * i / (frame_size - 1) - 1.0);
        sum += w;
        x[i] = sample (start + i) * w;
      }
    auto X = rfft (x);
    EnvCurve c;
    c.bin_hz = fs / N;
    for (size_t i = 0; i <= N / 2; i++)
      c.db.push_back (20 * log10 (std::max (std::hypot (X[2 * i], X[2 * i + 1]) * 2 / sum, 1e-8)));
    return c;
  }
  EnvCurve true_envelope (int64_t start, double f0, bool fill_low, int *iterations = nullptr) const
  {
    EnvCurve s = spectrum (start);
    if (fill_low) // there is no partial below f0: continue the first one down to 0 Hz
      {
        size_t peak = 0;
        for (size_t i = f0 * 0.5 / s.bin_hz; i < f0 * 1.5 / s.bin_hz; i++)
          if (s.db[i] > s.db[peak] || !peak)
            peak = i;
        std::fill (s.db.begin(), s.db.begin() + peak, s.db[peak]);
      }
    const size_t H = s.db.size() - 1;
    const int order = std::min<int> (fs / (2 * f0), H);
    vector<double> a = s.db, v;
    int it = 0;
    while (true)
      {
        auto cep = symfft (a);
        for (size_t i = 0; i <= H; i++)
          cep[i] = int (i) <= order ? cep[i] / (2 * H) : 0;
        v = symfft (cep);
        double over = 0;
        for (size_t i = 0; i <= H; i++)
          over = std::max (over, s.db[i] - v[i]);
        if (over < 2 || ++it >= 500)
          break;
        for (size_t i = 0; i <= H; i++)
          a[i] = std::max (s.db[i], v[i]);
      }
    if (iterations)
      *iterations = it;
    return { v, s.bin_hz };
  }
  EnvCurve cheaptrick (int64_t start, double f0) const
  {
    f0 = std::max (f0, 71.0);
    const size_t N = 2048 * (fs > 50000 ? 2 : 1), H = N / 2;
    const int half = sm_round_positive (1.5 * fs / f0);
    const int64_t center = start + frame_size / 2;
    vector<double> w, x (N);
    double energy = 0, wsum = 0, xsum = 0;
    for (int i = -half; i <= half; i++)
      {
        w.push_back (0.5 * cos (M_PI * i / 1.5 / fs * f0) + 0.5);
        energy += w.back() * w.back();
      }
    for (auto& value : w)
      value /= sqrt (energy);
    for (int i = -half; i <= half; i++)
      {
        x[i + half] = sample (center + i) * w[i + half];
        xsum += x[i + half];
        wsum += w[i + half];
      }
    for (size_t i = 0; i < w.size(); i++)
      x[i] -= w[i] * xsum / wsum;
    auto X = rfft (x);
    vector<double> p (H + 1);
    for (size_t i = 0; i <= H; i++)
      p[i] = X[2 * i] * X[2 * i] + X[2 * i + 1] * X[2 * i + 1];
    const double bin = fs / N;
    // DC correction: mirror the power around f0/2 onto the bins below f0
    const auto p0 = p;
    for (size_t i = 0; i * bin < f0; i++)
      p[i] += interp (p0, (f0 - i * bin) / bin);
    // moving average, total width 2/3 f0, spectrum mirrored at both ends
    const int64_t M = 2 * H;
    vector<double> cum (3 * M + 1);
    for (int64_t i = 0; i < 3 * M; i++)
      {
        const int64_t k = i % M;
        cum[i + 1] = cum[i] + p[k <= int64_t (H) ? k : M - k];
      }
    const double width = 2 * f0 / 3 / bin;
    vector<double> logp (H + 1);
    for (size_t i = 0; i <= H; i++)
      {
        const double c = M + i + 0.5;
        logp[i] = log (std::max ((interp (cum, c + width / 2) - interp (cum, c - width / 2)) / width, 1e-18));
      }
    auto cep = symfft (logp);
    const double q1 = -0.15;
    for (size_t i = 0; i <= H; i++)
      {
        const double q = i / fs, t = M_PI * f0 * q;
        const double smooth = i ? sin (t) / t : 1;
        cep[i] *= smooth * ((1 - 2 * q1) + 2 * q1 * cos (2 * t)) / N;
      }
    auto env = symfft (cep); // natural log power
    EnvCurve c;
    c.bin_hz = bin;
    for (auto e : env) // density -> amplitude of a harmonic: A = 2 sqrt (P f0 / fs)
      c.db.push_back (10 * log10 (4 * f0 / fs) + e * 10 / M_LN10);
    return c;
  }
};

int
main (int argc, char **argv)
{
  Main main (&argc, &argv);
  const string mode = argc > 3 ? argv[3] : "";
  if (!((mode == "convert" && argc == 7) || (mode == "check" && argc == 4) || (mode == "dump" && argc == 5)))
    {
      fprintf (stderr, "usage: see source\n");
      return 1;
    }
  Audio audio;
  WavData wav;
  if (audio.load (argv[1]) || !wav.load_mono (argv[2]) || wav.mix_freq() != audio.mix_freq)
    {
      fprintf (stderr, "load failed: %s %s\n", argv[1], argv[2]);
      return 1;
    }
  const vector<float>& samples = wav.samples();
  Analyzer an (samples, audio);
  Retune::EnvelopeEstimator conv (samples, audio);
  const double step = audio.frame_step_ms * audio.mix_freq / 1000;
  auto start_of = [&] (size_t i) { return int64_t (sm_round_positive (i * step)) - audio.zero_values_at_start; };

  if (mode == "check") // is this the recording the .sm was made from?
    {
      vector<double> diff;
      for (size_t i = 0; i < audio.contents.size(); i++)
        {
          const auto& block = audio.contents[i];
          auto env = conv.envelope (start_of (i), block.env_f0 * audio.fundamental_freq);
          for (size_t h = 1; h < std::min<size_t> (20, std::min (env.size(), block.env.size())); h++)
            if (block.env_f (h) > 1e-4)
              diff.push_back (std::abs (20 * log10 (sm_idb2factor (env[h]) / block.env_f (h))));
        }
      std::sort (diff.begin(), diff.end());
      printf ("%s: frame %.2f ms, step %.2f ms, |diff| median %.3f dB, 99%% %.3f dB\n", argv[1], audio.frame_size_ms, audio.frame_step_ms,
              diff[diff.size() / 2], diff[diff.size() * 99 / 100]);
    }
  else if (mode == "convert")
    {
      const string method = argv[4];
      const int K = atoi (argv[5]);
      int max_it = 0;
      for (size_t i = 0; i < audio.contents.size(); i++)
        {
          auto& block = audio.contents[i];
          const double f0 = block.env_f0 * audio.fundamental_freq;
          int it = 0;
          const EnvCurve c = method != "ct" ? an.true_envelope (start_of (i), f0, method == "te", &it) : an.cheaptrick (start_of (i), f0);
          max_it = std::max (max_it, it);
          block.env.clear();
          for (int j = 0; j * f0 / K <= audio.mix_freq / 2; j++)
            block.env.push_back (sm_factor2idb (pow (10, c.at (j * f0 / K) / 20)));
        }
      if (audio.save (argv[6]))
        return 1;
      printf ("%s: %zd frames, max iterations %d\n", argv[6], audio.contents.size(), max_it);
    }
  else
    {
      const double t = atof (argv[4]);
      size_t best = 0;
      auto time_of = [&] (size_t i) { return (start_of (i) + an.frame_size / 2) * 1000 / audio.mix_freq; };
      for (size_t i = 0; i < audio.contents.size(); i++)
        if (std::abs (time_of (i) - t) < std::abs (time_of (best) - t))
          best = i;
      const auto& block = audio.contents[best];
      const double f0 = block.env_f0 * audio.fundamental_freq;
      int it;
      const EnvCurve s = an.spectrum (start_of (best)), te = an.true_envelope (start_of (best), f0, true, &it),
                     te_raw = an.true_envelope (start_of (best), f0, false), ct = an.cheaptrick (start_of (best), f0);
      printf ("# time_ms %.3f f0 %.4f frame_ms %.3f te_iterations %d\n", time_of (best), f0, audio.frame_size_ms, it);
      for (size_t h = 1; h < block.env.size(); h++)
        printf ("H %.4f %.4f\n", h * f0, 20 * log10 (block.env_f (h)));
      for (size_t i = 0; i < s.db.size(); i++)
        printf ("S %.4f %.4f %.4f %.4f %.4f\n", i * s.bin_hz, s.db[i], te.at (i * s.bin_hz), ct.at (i * s.bin_hz), te_raw.at (i * s.bin_hz));
    }
}
