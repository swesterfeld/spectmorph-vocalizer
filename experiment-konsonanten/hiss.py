#!/usr/bin/env python3
"""usage: hiss.py <work dir>  - energy above 3 kHz in partials relative to noise bands at the consonant centres (needs VOKOID_DUMP=1 run)"""
import json, sys
import numpy as np
for s in [c + v for c in "zvmn" for v in "aiu"]:
  d = f"{sys.argv[1]}/{s}/"
  r = np.array ([[float (x) for x in l.split()[1:]] for l in open (d + "err.txt") if l.startswith ("HISS")])
  k = [np.argmin (abs (r[:, 0] - 3700 - (a + b) / 2)) for a, b, n in json.load (open (d + "consonants.json")) if n >= 77]
  print (s, "partials/noise > 3 kHz: median %.1f dB" % np.median (10 * np.log10 (r[k, 1] / r[k, 2])))
