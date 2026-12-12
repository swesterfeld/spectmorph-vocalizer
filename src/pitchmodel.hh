// Licensed GNU LGPL v2.1 or later: http://www.gnu.org/licenses/lgpl-2.1.html

/* Pitch model for retuning one voiced segment (all values in cents relative
 * to the intended note, one value per analysis frame).
 *
 *   p  sung pitch
 *   L  shape:  argmin  1/2 |p - L|^2 + lambda |D2 L|_1          (l1 trend filter)
 *   O  offset: argmin  sum w_i huber(L_i - O_i) + mu |D1 O|^2   (w = 1 on vowels)
 *
 *   y = h(O) + g(L - O + beta (p - L))
 *
 *   h(x) = soft_limit (x, T/2, T)   intonation offsets up to T/2 stay, larger
 *                                   ones are pulled towards +-T
 *   g(x) = soft_limit (x, K, C)     dips and glides up to K stay, larger ones
 *                                   are compressed towards +-C
 *   soft_limit: identity up to the knee, then knee + (limit - knee) u / (1 + u),
 *   u = (|x| - knee) / (limit - knee): monotone, smooth at the knee, bounded
 *   beta  residual gain (jitter, vibrato)
 *
 * L is piecewise linear (holds, glides and dips are straight segments without
 * lag). O is where the singer meant the note to be: fitted to the vowels only,
 * robust against onset/offset glides (huber), prefers to stay constant (first
 * differences), interpolated linearly under consonants and continued flat at
 * the segment edges. h and g are monotone, so larger errors always get larger
 * corrections and a monotone glide stays monotone; |y| < T + C.
 *
 * Both fits are solved by iteratively reweighted least squares; each step is
 * a symmetric banded system (first or second differences).
 */

#pragma once

#include <vector>
#include <cmath>
#include <algorithm>

namespace PitchModel
{

using std::vector;

struct Params
{
  double shape_lambda    = 2e4;  // l1 trend filter strength, cents ms^2 (larger: fewer, longer straight segments)
  double offset_ms       = 300;  // time scale on which the intonation offset may change
  double huber_cents     = 30;   // vowel frames further than this from the offset count as glides
  double tolerance_cents = 20;   // T: offsets up to T/2 stay, larger ones are pulled towards T
  double knee_cents      = 100;  // K: shape deviations up to this stay unchanged
  double corridor_cents  = 280;  // C: shape deviations approach at most this (|y| < T + C)
  double residual_gain   = 0.5;  // beta: kept part of fast wobble (jitter, vibrato)
};

/* solve (diag (d) + D^T diag (v) D) x = b, D = first (order 1) or second
 * (order 2) difference; v has one entry per row of D */
inline vector<double>
solve_banded (int order, const vector<double>& d, const vector<double>& v, const vector<double>& b)
{
  const size_t n = d.size();
  vector<double> a0 (d), a1 (n, 0), a2 (n, 0); // a1[i] = A(i,i+1), a2[i] = A(i,i+2)
  static const double c1[2] = { -1, 1 }, c2[3] = { 1, -2, 1 };
  const double *c = order == 1 ? c1 : c2;
  for (size_t k = 0; k + order < n; k++)
    for (int r = 0; r <= order; r++)
      for (int s = r; s <= order; s++)
        {
          const double value = v[k] * c[r] * c[s];
          if (s == r)
            a0[k + r] += value;
          else if (s == r + 1)
            a1[k + r] += value;
          else
            a2[k + r] += value;
        }

  /* LDL^T with unit lower bandwidth 2 */
  vector<double> D (n), l1 (n, 0), l2 (n, 0); // l1[i] = L(i,i-1), l2[i] = L(i,i-2)
  for (size_t i = 0; i < n; i++)
    {
      if (i >= 2)
        l2[i] = a2[i - 2] / D[i - 2];
      if (i >= 1)
        l1[i] = (a1[i - 1] - (i >= 2 ? l2[i] * D[i - 2] * l1[i - 1] : 0)) / D[i - 1];
      D[i] = a0[i] - (i >= 1 ? l1[i] * l1[i] * D[i - 1] : 0) - (i >= 2 ? l2[i] * l2[i] * D[i - 2] : 0);
    }
  vector<double> x (b);
  for (size_t i = 0; i < n; i++)
    x[i] -= (i >= 1 ? l1[i] * x[i - 1] : 0) + (i >= 2 ? l2[i] * x[i - 2] : 0);
  for (size_t i = 0; i < n; i++)
    x[i] /= D[i];
  for (size_t i = n; i-- > 0;)
    x[i] -= (i + 1 < n ? l1[i + 1] * x[i + 1] : 0) + (i + 2 < n ? l2[i + 2] * x[i + 2] : 0);
  return x;
}

/* l1 trend filter: argmin 1/2 |p - L|^2 + lambda |D2 L|_1 */
inline vector<double>
trend_filter (const vector<double>& p, double lambda, int iterations = 60)
{
  const size_t n = p.size();
  if (n < 3 || lambda <= 0)
    return p;
  vector<double> L (p), v (n - 2), one (n, 1);
  for (int it = 0; it < iterations; it++)
    {
      for (size_t k = 0; k + 2 < n; k++)
        v[k] = lambda / std::max (std::abs (L[k] - 2 * L[k + 1] + L[k + 2]), 1e-3);
      L = solve_banded (2, one, v, p);
    }
  return L;
}

/* robust smooth offset: argmin sum w_i huber (L_i - O_i) + mu |D1 O|^2,
 * with a tiny pull towards 0 (the note) where there are no vowels at all */
inline vector<double>
offset_fit (const vector<double>& L, const vector<double>& w, double mu, double delta, int iterations = 30)
{
  const size_t n = L.size();
  vector<double> O (n, 0), d (n), b (n), v (n > 1 ? n - 1 : 0, mu);
  for (int it = 0; it < iterations; it++)
    {
      for (size_t i = 0; i < n; i++)
        {
          const double r = std::abs (L[i] - O[i]);
          const double omega = w[i] * (r <= delta ? 1 : delta / r);
          d[i] = omega + 1e-6;
          b[i] = omega * L[i];
        }
      O = solve_banded (1, d, v, b);
    }
  return O;
}

inline double
soft_limit (double x, double knee, double limit)
{
  const double a = std::abs (x);
  if (a <= knee)
    return x;
  if (limit <= knee)
    return std::copysign (limit, x);
  const double u = (a - knee) / (limit - knee);
  return std::copysign (knee + (limit - knee) * u / (1 + u), x);
}

struct Result
{
  vector<double> shape, offset, output;
};

/* p: sung pitch (cents rel. note), vowel: 1 on vowel frames, step_ms: frame step */
inline Result
retune (const vector<double>& p, const vector<double>& vowel, double step_ms, const Params& params)
{
  Result res;
  /* continuous-time objectives divided by the frame step, so the parameters
   * do not depend on the analysis frame rate */
  const double lambda = params.shape_lambda / (step_ms * step_ms);
  const double mu = std::pow (params.offset_ms / step_ms, 2);
  res.shape = trend_filter (p, lambda);
  res.offset = offset_fit (res.shape, vowel, mu, params.huber_cents);
  res.output.resize (p.size());
  for (size_t i = 0; i < p.size(); i++)
    res.output[i] = soft_limit (res.offset[i], params.tolerance_cents / 2, params.tolerance_cents)
                  + soft_limit (res.shape[i] - res.offset[i] + params.residual_gain * (p[i] - res.shape[i]),
                                params.knee_cents, params.corridor_cents);
  return res;
}

}
