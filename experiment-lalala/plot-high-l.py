#!/usr/bin/env python3
"""Overtone level of [l] and [a] over pitch, from the WAVs of high-l.py.   usage: plot-high-l.py <dir>"""
import sys, wave
import numpy as np
import matplotlib
matplotlib.use ("Agg")
import matplotlib.pyplot as plt
D = sys.argv[1]
NOTES = [69, 71, 72, 74, 76, 77, 79, 81, 83, 84]
def read (f):
  with wave.open (f) as w:
    b = np.frombuffer (w.readframes (w.getnframes()), np.uint8).reshape (-1, 3).astype (np.int32)
  x = b[:, 0] | b[:, 1] << 8 | b[:, 2] << 16
  return np.where (x >= 1 << 23, x - (1 << 24), x) / 2 ** 23
def overtones (x, a, b, f0): # power of partials 2..6 relative to partial 1, dB
  s = x[int (a * 48000):int (b * 48000)]
  S = abs (np.fft.rfft (s * np.hanning (len (s)), 1 << 17))
  f = np.arange (len (S)) * 48000 / (1 << 17)
  h = [S[abs (f - k * f0) < 0.4 * f0].max() ** 2 for k in range (1, 7)]
  return 10 * np.log10 (sum (h[1:]) / h[0])
start = lambda i: 14 + i - 13.62
X = {n: read (f"{D}/high-l-{n}.wav") for n in ("1-original", "3-morph-schwa", "4-morph-a")}
f0 = lambda n: 440 * 2 ** ((n - 69) / 12)
ell = {k: [overtones (x, start (i) - .03, start (i) + .03, f0 (n)) for i, n in enumerate (NOTES)] for k, x in X.items()}
a = [overtones (X["1-original"], start (i) + .3, start (i) + .7, f0 (n)) for i, n in enumerate (NOTES)]
plt.rcParams.update ({"font.size": 11, "axes.edgecolor": "#c3c2b7", "axes.labelcolor": "#52514e", "xtick.color": "#52514e",
                      "ytick.color": "#52514e", "axes.spines.top": False, "axes.spines.right": False})
fig, ax = plt.subplots (figsize=(10.5, 6), facecolor="#fcfcfb")
ax.set_facecolor ("#fcfcfb")
ax.grid (color="#e1e0d9", lw=0.7)
ax.plot (NOTES, a, "s--", color="#77766f", lw=2, ms=7, label="gehaltenes A")
for (k, name, c) in (("1-original", "L wie bisher", "#2a78d6"), ("3-morph-schwa", "L mit Morph zu @", "#eb6834"), ("4-morph-a", "L mit Morph zu a", "#1baf7a")):
  ax.plot (NOTES, ell[k], "o-", color=c, lw=2, ms=8, mec="#fcfcfb", label=name)
ax.set_xticks (NOTES)
ax.set_xlabel ("MIDI-Note")
ax.set_ylabel ("Teiltöne 2 bis 6 gegenüber dem Grundton (dB)")
ax.set_title ("In der Höhe hat das L viel stärkere Obertöne als das A", loc="left")
ax.legend (frameon=False)
fig.tight_layout()
fig.savefig (f"{D}/high-l-overtones.png", dpi=150)
for k, v in {**ell, "a": a}.items():
  print (k, np.round (v, 1))
