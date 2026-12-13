// Licensed GNU LGPL v2.1 or later: http://www.gnu.org/licenses/lgpl-2.1.html

#pragma once

#include "retunebench.hh"

namespace RetuneOptimizer
{
using std::vector;
using Retune::Label;
using Retune::is_vowel;

struct Params
{
  double strength = 2;       // listening tests: 9 maps bad notes fully onto the note
  double response_ms = 200;
  double prior_ramp_ms = 25; // onset look-ahead
  double onset_gain = 0.5;   // 0: no extra pull at vowel onsets, 1: full (sounds artificial)
};

/* Briefly favor note acquisition at vowel onsets, then restore the normal
 * response to preserve sustained vibrato. A short look-ahead avoids a jump at
 * the label boundary. The existing response time also sets the recovery time. */
inline double
onset_activity (const vector<Label>& labels, double time_ms, const Params& params)
{
  if (params.response_ms <= 0)
    return 0;
  double activity = 0;
  for (size_t i = 0; i < labels.size(); i++)
    if (is_vowel (labels[i].label) && (i == 0 || !is_vowel (labels[i - 1].label)))
      {
        const double age = time_ms - labels[i].start * 1000;
        const double ramp = std::max (1.0, params.prior_ramp_ms);
        const double value = age < 0 ? 1 + age / ramp : 1 - age / params.response_ms;
        activity = std::max (activity, value);
      }
  return activity;
}

/* Use one activity per continuous voiced consonant run, so a connected dip
 * does not switch modes between labels or as it crosses the tolerance region.
 * Accurate consonants retain their pitch movement; large excursions get the
 * full rounded-arc treatment. Smoothstep gives zero slope at both thresholds. */
inline double
consonant_activity (double rms_cents)
{
  const double x = std::max (0.0, std::min (1.0, (rms_cents - 50) / 150));
  return x * x * (3 - 2 * x);
}

// Smooth odd compression with unit slope at the note and a 300-cent limit.
inline double
compressed_pitch (double cents)
{
  return 300 * cents / (300 + std::abs (cents));
}

// For a deep consonant, blend the soft curve with its secant from zero to
// the run peak. Both curves agree at the peak, but the secant gives the
// interior of the dip room to move even when the soft curve is nearly flat.
inline vector<double>
compressed_contour (const vector<double>& pitch, const vector<double>& motion)
{
  vector<double> contour (pitch.size(), 0);
  for (size_t first = 0; !motion.empty() && first < pitch.size();)
    {
      if (motion[first] >= 1)
        {
          first++;
          continue;
        }
      double peak = 0;
      size_t end = first;
      while (end < pitch.size() && motion[end] < 1)
        peak = std::max (peak, std::abs (pitch[end++]));
      const double gain = 300 / (300 + peak);
      for (size_t i = first; i < end; i++)
        contour[i] = 0.5 * (compressed_pitch (pitch[i]) + gain * pitch[i]);
      first = end;
    }
  return contour;
}

/* Let q be pitch clipped to [-300, 300], m = q-pitch, y = pitch+c.
 * Minimize sum_i strength * weight[i] * y[i]^2 + (c[i]-m[i])^2
 *          + sum_i beta[i] * (Dy[i] - scale[i]^2 * keep[i] * Dq[i] - deep[i] * Dcontour[i])^2,
 * subject to -300 <= y[i] <= 300 cents relative to the intended note.
 * beta uses response_ms scaled by the mean response_scale on each edge.
 * keep and deep are the shared amounts of preserved and compressed motion
 * on both sides of the edge (no compressed slope across a phone-class change):
 *   vowels: keep=1, smooth the optional correction, retaining vibrato;
 *   consonants: keep=1-activity, gradually follow the softly compressed sung movement.
 *
 * A feasible active-set solver: solve the tridiagonal system on free frames,
 * move to the first bound encountered, then release bounds whose gradient
 * points inward. Strict convexity gives a unique solution. Excluding the
 * mandatory correction m from the effort cost lets deep dips approach the
 * note without dragging their large corrections into the following vowel. */
inline bool
optimize_pitch (const vector<double>& pitch, const vector<double>& weight,
                double step_ms, const Params& params, vector<double>& correction,
                const vector<double>& response_scale = {},
                const vector<double>& preserve_motion = {})
{
  const size_t n = pitch.size();
  if (weight.size() != n || (!response_scale.empty() && response_scale.size() != n) ||
      (!preserve_motion.empty() && preserve_motion.size() != n) ||
      !std::isfinite (step_ms) || step_ms <= 0 ||
      !std::isfinite (params.strength) || params.strength < 0 ||
      !std::isfinite (params.response_ms) || params.response_ms < 0)
    return false;
  const double beta = std::pow (params.response_ms / step_ms, 2);
  if (!std::isfinite (beta))
    return false;
  vector<double> edge (n + 1, 0); // edge[i] joins i-1 and i
  for (size_t i = 0; i < n; i++)
    {
      if (!response_scale.empty() && (!std::isfinite (response_scale[i]) || response_scale[i] < 0))
        return false;
      if (i > 0)
        {
          const double scale = response_scale.empty() ? 1 : (response_scale[i - 1] + response_scale[i]) / 2;
          edge[i] = beta * scale * scale;
          if (!std::isfinite (edge[i]))
            return false;
        }
    }
  vector<double> diagonal (n), rhs (n), pivot (n), solution (n);
  vector<int> active (n, 0); // -1: lower bound, +1: upper bound
  correction.assign (n, 0);
  for (size_t i = 0; i < n; i++)
    {
      if (!std::isfinite (pitch[i]) || !std::isfinite (weight[i]) || weight[i] < 0 ||
          (!preserve_motion.empty() && (!std::isfinite (preserve_motion[i]) ||
                                       preserve_motion[i] < 0 || preserve_motion[i] > 1)))
        return false;
      // Start feasible even when the input lies outside the output range.
      correction[i] = std::max (-300.0, std::min (300.0, pitch[i])) - pitch[i];
      const double tuning = params.strength * weight[i];
      diagonal[i] = 1 + tuning + edge[i] + edge[i + 1];
      rhs[i] = correction[i] - tuning * pitch[i];
      if (!std::isfinite (diagonal[i]) || !std::isfinite (rhs[i]))
        return false;
    }
  const auto contour = compressed_contour (pitch, preserve_motion);
  // Move the fixed reference slope to the RHS. The Hessian stays
  // tridiagonal regardless of whether an edge preserves or smooths motion.
  for (size_t i = 1; i < n; i++)
    {
      const double keep = preserve_motion.empty() ? 1 : std::min (preserve_motion[i - 1], preserve_motion[i]);
      const double dp = pitch[i] - pitch[i - 1];
      const double dq = dp + correction[i] - correction[i - 1];
      const double deep = preserve_motion.empty() ? 0 : 1 - std::max (preserve_motion[i - 1], preserve_motion[i]);
      const double ds = contour[i] - contour[i - 1];
      // During note acquisition, follow less of the clipped input slope.
      // Otherwise crossing the corridor edge abruptly restores the full
      // sung slope and can put a reversal into a steadily rising vowel.
      const double scale = response_scale.empty() ? 1 : (response_scale[i - 1] + response_scale[i]) / 2;
      const double offset = edge[i] * (scale * scale * keep * dq + deep * ds - dp);
      rhs[i] += offset;
      rhs[i - 1] -= offset;
    }
  for (double value : rhs)
    if (!std::isfinite (value))
      return false;
  if (!n)
    return true;
  for (size_t iteration = 0; iteration < 10 * n + 100; iteration++)
    {
      // Thomas elimination, with active frames separating the free blocks.
      for (size_t i = 0; i < n; i++)
        {
          pivot[i] = active[i] ? 1 : diagonal[i];
          solution[i] = active[i] ? correction[i] : rhs[i];
          if (!active[i])
            {
              if (i > 0 && active[i - 1])
                solution[i] += edge[i] * correction[i - 1];
              if (i + 1 < n && active[i + 1])
                solution[i] += edge[i + 1] * correction[i + 1];
              if (i > 0 && !active[i - 1])
                {
                  pivot[i] -= edge[i] * edge[i] / pivot[i - 1];
                  solution[i] += edge[i] * solution[i - 1] / pivot[i - 1];
                }
            }
        }
      for (size_t i = n; i-- > 0;)
        {
          if (!active[i] && i + 1 < n && !active[i + 1])
            solution[i] += edge[i + 1] * solution[i + 1];
          if (!std::isfinite (pivot[i]) || pivot[i] <= 0)
            return false;
          solution[i] /= pivot[i];
          if (!std::isfinite (solution[i]))
            return false;
        }
      double step = 1;
      size_t hit = n;
      int bound = 0;
      for (size_t i = 0; i < n; i++)
        if (!active[i] && std::abs (pitch[i] + solution[i]) > 300)
          {
            const int side = pitch[i] + solution[i] > 0 ? 1 : -1;
            const double fraction = (side * 300 - pitch[i] - correction[i]) / (solution[i] - correction[i]);
            if (fraction < step)
              {
                step = fraction;
                hit = i;
                bound = side;
              }
          }
      for (size_t i = 0; i < n; i++)
        correction[i] += step * (solution[i] - correction[i]);
      if (hit != n)
        {
          correction[hit] = bound * 300 - pitch[hit];
          active[hit] = bound;
          continue;
        }
      // At a lower bound g >= 0; at an upper bound g <= 0 (KKT).
      size_t release = n;
      double worst = 1e-7;
      for (size_t i = 0; i < n; i++)
        if (active[i])
          {
            double gradient = diagonal[i] * correction[i] - rhs[i];
            if (i > 0)
              gradient -= edge[i] * correction[i - 1];
            if (i + 1 < n)
              gradient -= edge[i + 1] * correction[i + 1];
            if (active[i] * gradient > worst)
              {
                worst = active[i] * gradient;
                release = i;
              }
          }
      if (release == n)
        return true;
      active[release] = 0;
    }
  return false; // do not silently use an unconverged correction
}

// The bench supplies voiced segments and labels sampled at frame centers.
inline RetuneBench::SegmentResult
retune (const RetuneBench::Segment& seg, const Params& params = Params())
{
  const size_t n = seg.pitch.size();
  vector<Label> labels;
  for (size_t i = 0; i < n; i++)
    if (i == 0 || seg.label[i] != seg.label[i - 1])
      labels.push_back ({ i * seg.step_ms / 1000, seg.label[i] });

  vector<double> importance (n), response (n), motion (n), correction;
  for (size_t i = 0; i < n; i++)
    {
      const double onset = params.onset_gain * onset_activity (labels, i * seg.step_ms, params);
      response[i] = 1 - 0.9 * onset;
      if (seg.vowel[i])
        {
          importance[i] = 1 + 2 * onset;
          motion[i] = 1;
        }
    }
  for (size_t first = 0; first < n;)
    {
      if (seg.vowel[first])
        {
          first++;
          continue;
        }
      size_t end = first;
      double sum_sq = 0;
      while (end < n && !seg.vowel[end])
        {
          sum_sq += seg.pitch[end] * seg.pitch[end];
          end++;
        }
      const double activity = consonant_activity (sqrt (sum_sq / (end - first)));
      std::fill (importance.begin() + first, importance.begin() + end, 0.1 * activity);
      std::fill (motion.begin() + first, motion.begin() + end, 1 - activity);
      first = end;
    }
  if (!optimize_pitch (seg.pitch, importance, seg.step_ms, params, correction, response, motion))
    return {};
  RetuneBench::SegmentResult result;
  for (size_t i = 0; i < n; i++)
    result.output.push_back (seg.pitch[i] + correction[i]);
  return result;
}
}
