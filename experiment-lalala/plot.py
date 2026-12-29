#!/usr/bin/env python3
"""Plot the three envelopes for [l] and [a] of "la", and write the trimmed WAVs.   usage: plot.py <work dir of run.py> <out dir> [<.sm> <.flac> <ms in l> <ms in a>]"""
import os, subprocess, sys, wave
from pathlib import Path
import numpy as np
import matplotlib
matplotlib.use ("Agg")
import matplotlib.pyplot as plt

HERE = Path (__file__).resolve().parent
work = Path (sys.argv[1])
SM = HERE.parent / "voice/claudia/claudia_items_69_566_split.sm"
FLAC = "/home/stefan/src/spectmorph-vocalizer/voice/claudia-test/claudia_items_69_566_split.flac"
out_dir = Path (sys.argv[2])
out_dir.mkdir (exist_ok=True)
TIMES = (2090, 2500)
if len (sys.argv) > 3:
  SM, FLAC, TIMES = Path (sys.argv[3]), sys.argv[4], (float (sys.argv[5]), float (sys.argv[6]))
COLORS = {"conv": "#2a78d6", "te": "#eb6834", "ct": "#1baf7a"}

def dump (ms):
  out = subprocess.run ([HERE / "env-convert", SM, FLAC, "dump", str (ms)], check=True, capture_output=True, text=True,
                        env=dict (os.environ, LC_ALL="C", LD_LIBRARY_PATH="/usr/local/spectmorph/lib")).stdout.splitlines()
  rows = lambda key: np.array ([[float (x) for x in l.split()[1:]] for l in out if l.startswith (key)])
  head = out[0].split()
  return float (head[2]), float (head[4]), rows ("H"), rows ("S")

plt.rcParams.update ({"font.size": 10, "axes.edgecolor": "#c3c2b7", "text.color": "#0b0b0b", "axes.labelcolor": "#52514e",
                      "xtick.color": "#52514e", "ytick.color": "#52514e", "axes.spines.top": False, "axes.spines.right": False})
fig, axes = plt.subplots (2, 2, figsize=(15, 9.5), width_ratios=[1, 1.5], sharey="row", facecolor="#fcfcfb")
for row, (phone, ms) in enumerate (zip ("LA", TIMES)):
  t, f0, h, s = dump (ms)
  # between harmonics smscript interpolates the conventional envelope linearly in amplitude, starting from 0 at 0 Hz
  f = np.arange (1, 12000, 4)
  amp = np.interp (f, np.r_[0, h[:, 0]], np.r_[0, 10 ** (h[:, 1] / 20)])
  for col, ax in enumerate (axes[row]):
    ax.set_facecolor ("#fcfcfb")
    ax.grid (color="#e1e0d9", lw=0.7)
    ax.plot (s[:, 0], s[:, 1], color="#b9b8b0", lw=1, label="Spektrum der Aufnahme")
    ax.plot (f, 20 * np.log10 (amp), color=COLORS["conv"], lw=2, label="Herkömmlich (SpectMorph: Maximum je Harmonische)")
    ax.plot (h[:, 0], h[:, 1], "o", color=COLORS["conv"], ms=7, mec="#fcfcfb", mew=1.5)
    ax.plot (s[:, 0], s[:, 2], color=COLORS["te"], lw=2, label="True-Envelope (unter f0 aufgefüllt)")
    ax.plot (s[:, 0], s[:, 3], color=COLORS["ct"], lw=2, label="CheapTrick")
    if col == 0:
      ax.plot (s[:, 0], s[:, 4], color=COLORS["te"], lw=1.3, ls=(0, (4, 3)), label="True-Envelope roh (ohne Auffüllen)")
    ax.set_xlim (0, (2000, 10000)[col])
    ax.set_ylim (-125 if row == 0 else -110, 0)
    ax.set_xlabel ("Frequenz (Hz)")
    ax.set_title (f"{phone} in „la“, " + ("Ausschnitt bis 2 kHz" if col == 0 else "bis 10 kHz") + f"  (f0 = {f0:.0f} Hz, t = {t / 1000:.2f} s)", loc="left", fontsize=11)
  axes[row][0].set_ylabel ("Amplitude (dB)")
fig.legend (*axes[0][0].get_legend_handles_labels(), loc="upper center", ncol=3, frameon=False, bbox_to_anchor=(0.5, 0.955))
fig.suptitle (f"Spektrale Hüllkurven im Vergleich, {SM.stem}", y=0.985, fontsize=13)
fig.tight_layout (rect=(0, 0, 1, 0.89))
fig.savefig (out_dir / "envelopes-l-a.png", dpi=160)

# same cut (rests) and same gain for all WAVs
NAMES = {"conv": "1-herkoemmlich", "te": "2-true-envelope", "ct": "3-cheaptrick", "te-raw": "4-true-envelope-roh"}
def read (m):
  with wave.open (str (work / f"{m}.wav")) as w:
    b = np.frombuffer (w.readframes (w.getnframes()), np.uint8).reshape (-1, 3).astype (np.int32)
  x = b[:, 0] | b[:, 1] << 8 | b[:, 2] << 16
  return np.where (x >= 1 << 23, x - (1 << 24), x)[int (3.7 * 48000):int (24.4 * 48000)] / 2 ** 23
data = {m: read (m) for m in NAMES}
gain = 0.85 / max (abs (x).max() for x in data.values())
for m, x in data.items():
  v = np.round (x * gain * (2 ** 23 - 1)).astype ("<i4")
  with wave.open (str (out_dir / f"lalala-{NAMES[m]}.wav"), "wb") as w:
    w.setnchannels (1); w.setsampwidth (3); w.setframerate (48000)
    w.writeframes (v.view (np.uint8).reshape (-1, 4)[:, :3].tobytes())
  print (NAMES[m], "%.2f s, peak %.2f, rms %.4f" % (len (x) / 48000, abs (x * gain).max(), (x * gain).std()))
