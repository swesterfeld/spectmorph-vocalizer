#!/usr/bin/env python3
"""usage: measure.py <work dir> [syllables]  - consonant centre relative to the vowel of the same note, mean over 77..84 (dB)
H1 = fundamental, OT = partials 2..8 relative to the fundamental, N = level above 5 kHz (absolute, same scale everywhere).
step = largest change of H1 within 10 ms around the consonant."""
import json, sys
from pathlib import Path
import numpy as np
work = Path (sys.argv[1])
def spec (x, t, ms=30):
  n = int (48 * ms); a = int (t * 48) - n // 2
  s = x[max (a, 0):a + n] * np.hanning (n)
  return abs (np.fft.rfft (s, 16384)) ** 2 / (np.hanning (n) ** 2).sum()
f = np.fft.rfftfreq (16384, 1 / 48000)
db = lambda p: 10 * np.log10 (p + 1e-12)
def values (x, t, f0):
  S = spec (x, t)
  h = [S[abs (f - k * f0) < 0.3 * f0].sum() for k in range (1, 9)]
  return db (h[0]), db (sum (h[1:])) - db (h[0]), db (S[f > 5000].sum())
rows = sys.argv[2].split (",") if len (sys.argv) > 2 else [c + v for v in "aiu" for c in "mnzvl"]
print ("            H1: dip  sd  step | OT: cons  vowel  excess max | N>5k: cons vowel")
for s in rows:
  cons = json.loads ((work / s / "consonants.json").read_text())
  for name in ("unbehandelt", "behandelt"):
    x = np.load (work / s / f"{name}.npy")
    r = []
    for a, b, n in cons:
      if n < 77: continue
      f0 = 440 * 2 ** ((n - 69) / 12)
      c = values (x, (a + b) / 2, f0); v = np.mean ([values (x, b + t, f0) for t in range (250, 600, 50)], axis=0)
      track = [values (x, t, f0)[0] for t in np.arange (a - 60, b + 100, 5)]
      r.append ([v[0] - c[0], max (abs (np.array (track[2:]) - track[:-2])), c[1], v[1], c[1] - v[1], c[2], v[2]])
    r = np.array (r); m = r.mean (0)
    print (f"{s} {name:12s} {m[0]:5.1f} {r[:,0].std():4.1f} {m[1]:4.1f} | {m[2]:6.1f} {m[3]:6.1f} {m[4]:6.1f} {r[:,4].max():5.1f} | {m[5]:6.1f} {m[6]:6.1f}")
  if s == rows[0] or "-v" in sys.argv: print ("   consonant ms:", [round (b - a) for a, b, _ in cons])
