#!/usr/bin/env python3
"""usage: partials.py <work dir> <vowel> <dir suffix:version of m> <same for n>
Partials 1..6 (dB) relative to the steady vowel of the same note, before the closure and after the release, mean over 77..84; m, n, m - n"""
import json, sys
import numpy as np
W, v = sys.argv[1:3]
f = np.fft.rfftfreq (8192, 1 / 48000); w = np.hanning (960)
T = [("a", t) for t in (-80, -60, -40, -20, 0)] + [("b", t) for t in (15, 25, 35, 45, 60, 80, 100, 130)]
def measure (c, spec):
  suffix, version = spec.split (":")
  d = f"{W}/{c}{v}{suffix}/"; x = np.load (d + version + ".npy"); r = []
  def partials (t, f0):
    S = abs (np.fft.rfft (x[int (t * 48) - 480:][:960] * w, 8192)) ** 2 / (w ** 2).sum()
    return 10 * np.log10 (np.array ([S[abs (f - k * f0) < 0.3 * f0].sum() for k in range (1, 7)]) + 1e-12)
  for a, b, n in json.load (open (d + "consonants.json")):
    if n >= 77:
      f0 = 440 * 2 ** ((n - 69) / 12)
      ref = np.mean ([partials (b + t, f0) for t in range (250, 600, 50)], axis=0)
      r.append ([partials ((a if s == "a" else b) + t, f0) - ref for s, t in T])
  return np.mean (r, axis=0), np.std (r, axis=0)
(m, ms), (n, ns) = measure ("m", sys.argv[3]), measure ("n", sys.argv[4])
print (v, "time       ", *["%s%+4d" % (s, t) for s, t in T])
for name, q in (("m", m), ("n", n), ("m-n", m - n)):
  for k in range (6):
    print ("%-4s partial %d" % (name, k + 1), *["%5.0f" % y for y in q[:, k]])
