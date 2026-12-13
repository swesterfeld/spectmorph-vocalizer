// Deterministic optimizer checks, independent of pitch detection and audio input.
#include "../src/retuneoptimizer.hh"
#include <cassert>
#include <random>

using namespace RetuneOptimizer;

static vector<double>
solve (const vector<double>& pitch, const vector<double>& weight, const Params& params,
       const vector<double>& scale = {}, const vector<double>& motion = {})
{
  vector<double> c;
  assert (optimize_pitch (pitch, weight, 5, params, c, scale, motion));
  const double beta = std::pow (params.response_ms / 5, 2);
  auto edge_beta = [&] (size_t i) {
    const double factor = scale.empty() ? 1 : (scale[i - 1] + scale[i]) / 2;
    return beta * factor * factor;
  };
  auto optional = [&] (size_t i) {
    const double mandatory = std::max (-300.0, std::min (300.0, pitch[i])) - pitch[i];
    return c[i] - mandatory;
  };
  const auto contour = compressed_contour (pitch, motion);
  auto smooth_gradient = [&] (size_t i) {
    const double keep = motion.empty() ? 1 : std::min (motion[i - 1], motion[i]);
    const double dq = std::max (-300.0, std::min (300.0, pitch[i])) -
                      std::max (-300.0, std::min (300.0, pitch[i - 1]));
    const double deep = motion.empty() ? 0 : 1 - std::max (motion[i - 1], motion[i]);
    const double follow = scale.empty() ? 1 : (scale[i - 1] + scale[i]) / 2;
    return edge_beta (i) * (pitch[i] + c[i] - pitch[i - 1] - c[i - 1] - follow * follow * keep * dq
                            - deep * (contour[i] - contour[i - 1]));
  };
  for (size_t i = 0; i < c.size(); i++)
    {
      assert (std::isfinite (c[i]) && std::abs (pitch[i] + c[i]) <= 300 + 1e-8);
      double g = optional (i) + params.strength * weight[i] * (pitch[i] + c[i]);
      if (i > 0) g += smooth_gradient (i);
      if (i + 1 < c.size()) g -= smooth_gradient (i + 1);

      // Feasibility + KKT characterize the unique global minimum.
      if (pitch[i] + c[i] <= -300 + 1e-8) assert (g >= -1e-5);
      else if (pitch[i] + c[i] >= 300 - 1e-8) assert (g <= 1e-5);
      else assert (std::abs (g) < 1e-5);
    }
  return c;
}

int
main()
{
  Params p;
  p.strength = 9; // the expected values below assume this, independent of the default
  assert (solve ({}, {}, p).empty());
  auto c = solve (vector<double> (200, 100), vector<double> (200, 1), p);
  for (double x : c) assert (std::abs (x + 90) < 1e-7);
  assert (std::abs (solve ({100}, {0.1}, p)[0]) < 90);
  assert (std::abs (solve ({1700}, {1}, p)[0] + 1670) < 1e-8);
  assert (std::abs (solve ({-1700}, {1}, p)[0] - 1670) < 1e-8);
  // Dip depth outside the permitted range must not weaken note attraction.
  const double dip_output = -1700 + solve ({-1700}, {0.1}, p)[0];
  const double edge_output = -300 + solve ({-300}, {0.1}, p)[0];
  assert (std::abs (dip_output - edge_output) < 1e-8);
  assert (std::abs (dip_output + 300 / 1.9) < 1e-8);
  p.strength = 0;
  for (double x : solve ({-100, 100, 80}, {1, 0.1, 1}, p)) assert (x == 0);
  assert (solve ({1700}, {1}, p)[0] == -1400);
  assert (solve ({-1700}, {1}, p)[0] == 1400);
  p.strength = 9;
  p.response_ms = 0;
  c = solve ({100, -100, 1700}, {1, 1, 1}, p);
  assert (c[0] == -90 && c[1] == 90 && std::abs (c[2] + 1670) < 1e-8);

  // A slow correction preserves more vibrato than a fast correction.
  vector<double> pitch (1000), weights (1000, 1);
  for (size_t i = 0; i < pitch.size(); i++)
    pitch[i] = 100 + 50 * sin (2 * M_PI * 6 * i * 0.005);
  auto fast = solve (pitch, weights, p);
  p.response_ms = 200;
  auto slow = solve (pitch, weights, p);
  double fast_energy = 0, slow_energy = 0;
  for (size_t i = 200; i < 800; i++)
    {
      fast_energy += std::pow (pitch[i] + fast[i] - 10, 2);
      slow_energy += std::pow (pitch[i] + slow[i] - 10, 2);
    }
  assert (slow_energy > 20 * fast_energy);

  // A deep consonant dip returning to a flat vowel must not carry its
  // mandatory upward correction into the vowel as a large sharp overshoot.
  pitch.assign (240, 0);
  weights.assign (240, 1);
  for (size_t i = 0; i < 120; i++)
    {
      double remaining = i < 40 ? 1 : (120.0 - i) / 80;
      pitch[i] = -1600 * remaining * remaining;
      weights[i] = i < 60 ? 0.1 : 1;
    }
  c = solve (pitch, weights, p);
  for (size_t i = 60; i < pitch.size(); i++)
    assert (pitch[i] + c[i] < 60);

  // Onset adaptation improves the approach without a large sharp rebound.
  const vector<Label> labels = {{0, "v"}, {0.3, "I"}};
  vector<double> onset_weights = weights, scale (pitch.size());
  for (size_t i = 0; i < pitch.size(); i++)
    {
      const double activity = onset_activity (labels, i * 5, p);
      if (i >= 60) onset_weights[i] *= 1 + 2 * activity;
      scale[i] = 1 - 0.9 * activity;
    }
  auto acquired = solve (pitch, onset_weights, p, scale);
  double old_error = 0, new_error = 0;
  for (size_t i = 60; i < 90; i++)
    {
      old_error += std::abs (pitch[i] + c[i]);
      new_error += std::abs (pitch[i] + acquired[i]);
    }
  assert (new_error < old_error);
  for (size_t i = 60; i < pitch.size(); i++)
    assert (pitch[i] + acquired[i] < 60);

  // Once the onset has passed, vibrato attenuation matches the normal tuner.
  pitch.resize (1000); weights.assign (1000, 1); scale.resize (1000);
  onset_weights.resize (1000);
  for (size_t i = 0; i < pitch.size(); i++)
    {
      pitch[i] = 100 + 50 * sin (2 * M_PI * 6 * i * 0.005);
      const double activity = onset_activity ({{0, "I"}}, i * 5, p);
      scale[i] = 1 - 0.9 * activity;
      onset_weights[i] = 1 + 2 * activity;
    }
  auto normal = solve (pitch, weights, p);
  acquired = solve (pitch, onset_weights, p, scale);
  for (size_t i = 200; i < 800; i++)
    assert (std::abs (normal[i] - acquired[i]) < 0.01);

  // A deep, flat-bottomed consonant input becomes a smooth descending and
  // ascending arc, even where clipping alone would leave a shelf.
  pitch.assign (240, 0); weights.assign (240, 1);
  vector<double> motion (240, 1);
  for (size_t i = 80; i < 160; i++)
    {
      pitch[i] = -1200;
      weights[i] = 0.1;
      motion[i] = 0;
    }
  c = solve (pitch, weights, p, {}, motion);
  auto output = [&] (size_t i) { return pitch[i] + c[i]; };
  for (size_t i = 81; i < 120; i++) assert (output (i) < output (i - 1));
  for (size_t i = 121; i < 160; i++) assert (output (i) > output (i - 1));
  assert (output (80) - output (119) > 20);
  assert (std::abs (output (80) - output (79)) < 10);

  // Near-target consonant movement survives, rather than being flattened.
  pitch.resize (200);
  double sum_sq = 0;
  for (size_t i = 0; i < pitch.size(); i++)
    {
      pitch[i] = 20 + 25 * sin (2 * M_PI * i / 40);
      sum_sq += pitch[i] * pitch[i];
    }
  double activity = consonant_activity (sqrt (sum_sq / pitch.size()));
  weights.assign (pitch.size(), 0.1 * activity);
  motion.assign (pitch.size(), 1 - activity);
  c = solve (pitch, weights, p, {}, motion);
  for (double value : c) assert (std::abs (value) < 1e-7);

  // Moderate deviations receive some correction, but less than full treatment.
  pitch.assign (200, 100);
  activity = consonant_activity (100);
  c = solve (pitch, vector<double> (200, 0.1 * activity), p, {},
             vector<double> (200, 1 - activity));
  for (double value : c) assert (value < -1 && value > -30);
  // The deep-dip arc test above uses exactly these full-treatment settings.
  assert (consonant_activity (1200) == 1);

  std::mt19937 rng (42);
  std::uniform_real_distribution<double> pitch_dist (-2000, 2000);
  for (int trial = 0; trial < 300; trial++)
    {
      size_t n = 1 + rng() % 100;
      pitch.resize (n); weights.resize (n);
      for (size_t i = 0; i < n; i++)
        {
          pitch[i] = pitch_dist (rng);
          weights[i] = (rng() % 2) ? 1 : 0.1;
        }
      p.strength = trial % 30;
      p.response_ms = trial % 3 == 0 ? 0 : trial % 500;
      scale.resize (n);
      for (double& value : scale) value = 0.1 + (rng() % 100) / 100.0;
      vector<double> motion (n);
      for (double& value : motion) value = rng() % 2;
      solve (pitch, weights, p, scale, motion);
    }
  vector<double> result;
  p.strength = -1;
  assert (!optimize_pitch ({100}, {1}, 5, p, result));
  p.strength = 9;
  assert (!optimize_pitch ({100}, {1}, 0, p, result));
  assert (!optimize_pitch ({100}, {}, 5, p, result));

  // Label classification: item labels (plain SAMPA) and insertion labels
  // (held phone "X_X" / "X-X" and/or a dynamic "-pp" .. "-ff").
  using Retune::LabelClass;
  using Retune::label_class;
  using Retune::parse_label;
  assert (parse_label ("l_l-mf").phone == "l" && parse_label ("l_l-mf").held);
  assert (parse_label ("6-6-pp").phone == "6" && parse_label ("6-6-pp").held);
  assert (parse_label ("e_e").phone == "e" && parse_label ("e_e").held);
  assert (parse_label ("p-pp").phone == "p" && !parse_label ("p-pp").held);
  assert (parse_label ("a_I").phone == "a_I" && !parse_label ("a_I").held);
  assert (parse_label ("p_}").phone == "p_}" && !parse_label ("p_}").held);
  assert (parse_label ("_").phone == "_" && !parse_label ("_").held);
  for (const char *l : { "a", "a_I", "E_6", "l=", "n=", "N=", "aE", "a_a-mf", "E-E-p", "6-6-pp", "e_e",
                         "l_l-mf", "m_m-pp", "n_n-f", "N_N-mf", "r_r-mf", "v_v-ff", "z_z-p", "Z_Z-mf" })
    assert (is_vowel (l));
  for (const char *l : { "l", "m", "n", "N", "j", "r", "z", ".b", "b-f", "k-mf", "s_s-mf", "S_S-mf", "f_f-mf",
                         "x_x-mf", "C_C-mf", "h_h-mf", "_", "!", "p_}" })
    assert (!is_vowel (l));
  for (const char *l : { "s_s-mf", "S_S-mf", "f_f-mf", "x_x-mf", "C_C-mf", "h_h-mf", "k-pp", "p-ff", "t-mf", "p-p", "p_}", "!" })
    assert (label_class (l) == LabelClass::UNVOICED);
  for (const char *l : { "b-f", "d-mf", "g-pp", "z_z-mf", "v_v-p", "Z_Z-mf", "r_r-mf", ".b", "r" })
    assert (label_class (l) == LabelClass::VOICED_OBSTRUENT);
  for (const char *l : { "l_l-mf", "m_m-f", "n_n-pp", "N_N-mf", "l", "j", "a_a-mf" })
    assert (label_class (l) == LabelClass::SONORANT);
  puts ("retune optimizer checks passed");
}
