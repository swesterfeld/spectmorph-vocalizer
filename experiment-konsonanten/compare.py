#!/usr/bin/env python3
"""usage: compare.py <a.npy> <b.npy> <consonants.json>  - difference of two renderings, per consonant: H1, partials 2..8, noise > 5 kHz (dB, b - a)"""
import json, sys
import numpy as np
x, y = np.load (sys.argv[1]), np.load (sys.argv[2])
f = np.fft.rfftfreq (8192, 1 / 48000); w = np.hanning (960)
print ("samples", len (x), len (y), "rms dB %.2f %.2f" % tuple (20 * np.log10 (np.std (q)) for q in (x, y)), "largest sample difference %.3f, peak %.3f" % (abs (x - y).max(), abs (x).max()))
def lv (q, t, f0):
  s = abs (np.fft.rfft (q[int (t * 48) - 480:][:960] * w, 8192)) ** 2
  h = [s[abs (f - k * f0) < 0.3 * f0].sum() for k in range (1, 9)]
  return 10 * np.log10 ([h[0], sum (h[1:]), s[f > 5000].sum()])
for a, b, n in json.load (open (sys.argv[3])):
  f0 = 440 * 2 ** ((n - 69) / 12)
  d = np.array ([lv (y, t, f0) - lv (x, t, f0) for t in np.arange (a - 60, b + 80, 10)])
  print (n, "mean diff", np.round (d.mean (0), 1), "largest", np.round (abs (d).max (0), 1))
