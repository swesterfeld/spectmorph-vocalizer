#!/usr/bin/env python3
"""usage: nasal.py <work dir> <vowel>  - per note in the middle of the closure: overtones 2..8 relative to the fundamental, strongest overtone (dB, partial, Hz)"""
import json, sys
import numpy as np
W, v = sys.argv[1:]; f = np.fft.rfftfreq (8192, 1 / 48000); w = np.hanning (1440)
for c, versions in (("m", ("v3-2", "v5-A", "v5-B", "v5-C")), ("n", ("v3-2",))):
  d = f"{W}/{c}{v}-long/"
  for k in versions:
    x = np.load (d + k + ".npy"); out = []
    for a, b, n in json.load (open (d + "consonants.json")):
      if n < 77: continue
      f0 = 440 * 2 ** ((n - 69) / 12); t = (a + b) / 2 + 12
      s = abs (np.fft.rfft (x[int (t * 48) - 720:][:1440] * w, 8192)) ** 2
      h = np.array ([s[abs (f - j * f0) < 0.3 * f0].sum() for j in range (1, 9)]); j = 1 + h[1:].argmax()
      out.append ("%4.0f(%d:%4.0f)" % (10 * np.log10 (h[1:].sum() / h[0]), j + 1, (j + 1) * f0))
    print (c + v, k, *out)
