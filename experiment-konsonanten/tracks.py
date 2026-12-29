#!/usr/bin/env python3
"""usage: tracks.py <work dir> <syllable> [<version> ...]  - mean level (dB) over time, aligned at the start of the consonant
H1 fundamental, OT partials 2..8, lo noise 100..500 Hz, hi above 5 kHz; notes 77..84; 20 ms window"""
import json, sys
import numpy as np
W, s = sys.argv[1:3]
f = np.fft.rfftfreq (8192, 1 / 48000); w = np.hanning (960)
cons = [c for c in json.load (open (f"{W}/{s}/consonants.json")) if c[2] >= 77]
T = range (-160, 181, 10)
for v in sys.argv[3:] or ("unbehandelt", "behandelt"):
  x = np.load (f"{W}/{s}/{v}.npy")
  r = []
  for a, b, n in cons:
    f0 = 440 * 2 ** ((n - 69) / 12); row = []
    for t in T:
      i = int ((a + t) * 48) - 480
      S = abs (np.fft.rfft (x[i:i + 960] * w, 8192)) ** 2 / (w ** 2).sum()
      h = [S[abs (f - k * f0) < 0.3 * f0].sum() for k in range (1, 9)]
      row.append ([h[0], sum (h[1:]), S[(f > 100) & (f < 500)].sum(), S[f > 5000].sum()])
    r.append (row)
  d = (10 * np.log10 (np.array (r) + 1e-12)).mean (0)
  print (s, v, "consonant ends at", round (np.mean ([b - a for a, b, _ in cons])), "ms")
  for k, name in enumerate (("H1", "OT", "lo", "hi")):
    print ("  " + name, *["%4.0f" % y for y in d[:, k]])
print ("  t ", *["%4d" % t for t in T])
