#!/usr/bin/env python3
"""usage: plot.py <work dir> <out.png>  - spectrograms of ma and sa, notes 81..84, untreated and treated"""
import sys
import numpy as np
import matplotlib
matplotlib.use ("Agg")
import matplotlib.pyplot as plt
fig, ax = plt.subplots (2, 2, figsize=(12, 7), sharex=True, sharey=True, constrained_layout=True)
for i, (s, name) in enumerate ((("ma", "ma"), ("za", "sa (stimmhaft)"))):
  for j, k in enumerate (("unbehandelt", "behandelt")):
    x = np.load (f"{sys.argv[1]}/{s}/{k}.npy")[int (4.9 * 48000):int (9.3 * 48000)]
    _, _, _, im = ax[i, j].specgram (x, 2048, 48000, noverlap=1808, scale="dB", vmin=-125, vmax=-45, cmap="magma")
    ax[i, j].set_title (f"{name}, {k}", loc="left")
    ax[i, j].set_ylim (0, 12000)
for a in ax[:, 0]: a.set_ylabel ("Frequenz (Hz)")
for a in ax[1]: a.set_xlabel ("Zeit (s), Noten 81 bis 84")
fig.colorbar (im, ax=ax, label="dB")
fig.savefig (sys.argv[2], dpi=150)
