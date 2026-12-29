#!/usr/bin/env python3
"""usage: measure-high-l.py <work dir of high-l.py> <version> ...   e.g. 6-morph80-ansatz 9-glatt-dip5
Around the start of each high note (0 ms = nominal vowel start, [l] is just before): level (rms, dB) and partials 2..6 relative to the fundamental (dB); 20 ms window"""
import sys, wave
import numpy as np
NOTES = [n for n in range (52, 85) if n % 12 in (0, 2, 4, 5, 7, 9, 11)]
work, versions = sys.argv[1], sys.argv[2:]
T = range (-160, 161, 20)
hz = [float (l.split()[1]) for l in open (f"{work}/high-{versions[0]}.script") if l.startswith ("freq")]  # one per ms
f = np.arange ((1 << 16) + 1) * 48000 / (1 << 17); w = np.hanning (960)
print ("                              t  ", *["%5d" % t for t in T])
for v in versions:
  with wave.open (f"{work}/high-{v}.wav") as wav:
    b = np.frombuffer (wav.readframes (wav.getnframes()), np.uint8).reshape (-1, 3).astype (np.int32)
  x = b[:, 0] | b[:, 1] << 8 | b[:, 2] << 16
  x = np.where (x >= 1 << 23, x - (1 << 24), x) / 2 ** 23
  for n in (77, 79, 81, 83, 84):
    rms, ot = [], []
    for t in T:
      c = 4000 + 1000 * NOTES.index (n) + t
      s = x[(c - 10) * 48:(c + 10) * 48]
      S = abs (np.fft.rfft (s * w, 1 << 17)); g = hz[c]
      m = (f > 0.8 * g) & (f < 1.2 * g); f0 = f[m][S[m].argmax()]  # the pitch glides (80 ms) behind the script
      h = [S[(f > (k - .4) * f0) & (f < (k + .4) * f0)].max() ** 2 for k in range (1, 7)]
      rms.append (20 * np.log10 (s.std())); ot.append (10 * np.log10 (sum (h[1:]) / h[0]))
    print ("%-22s %d level  " % (v, n), *["%5.1f" % y for y in rms])
    print ("%-22s %d overt. " % (v, n), *["%5.1f" % y for y in ot])
