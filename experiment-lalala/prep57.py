#!/usr/bin/env python3
"""Cut the utterances needed for "lalala" out of claudia57.flac and run mkplan on them.

usage: prep57.py <out dir> <mkplan binary> <lowest interval>
"""
import os, subprocess, sys
from pathlib import Path
from concurrent.futures import ThreadPoolExecutor

SRC = Path ("/home/stefan/src/spectmorph-vocalizer/experiment-1a")
REPO = Path (__file__).resolve().parent.parent
out, mkplan, lowest = Path (sys.argv[1]).resolve(), sys.argv[2], sys.argv[3]
out.mkdir (parents=True, exist_ok=True)
labels = [(float (l.split()[0]), l.split()[2]) for l in (SRC / "Claudia-items-001-315-57.txt").open()]
names = [l[1] for l in labels]
env = dict (os.environ, LC_ALL="C", LD_LIBRARY_PATH="/usr/local/spectmorph/lib")

utterances = {}
for i in range (1, len (labels) - 1):
  if (names[i], names[i + 1]) in {("l", "a"), ("a", "l"), ("_", "l"), ("a", "_")}:
    first, last = i, i + 1
    while names[first - 1] != "!":
      first -= 1
    while names[last] != "!":
      last += 1
    utterances[first] = last

def make (job):
  number, (first, last) = job
  base = out / f"claudia_items_57_{number:03d}_split"
  # keep some context on both sides: the "!" regions are not used for synthesis
  start = max (round ((labels[first][0] - 0.1) * 48000), 0)
  end = round ((labels[last][0] + 0.1) * 48000)
  subprocess.run (["flac", "-s", "-d", "-c", f"--skip={start}", f"--until={end}", str (SRC / "claudia57.flac")], check=True,
                  stdout=(out / f"{number}.wav").open ("wb"))
  subprocess.run (["flac", "-s", "-f", "-o", f"{base}.flac", str (out / f"{number}.wav")], check=True)
  (out / f"{number}.wav").unlink()
  rows = [(0, "!")] + [(t - start / 48000, n) for t, n in labels[first:last + 1]]
  Path (f"{base}.txt").write_text ("".join (f"{t:.6f}\t{t:.6f}\t{n}\n" for t, n in rows))
  p = subprocess.run ([mkplan, str (REPO / "template.smplan"), f"{base}.flac", f"{base}.sm", f"{base}.volume", "57", lowest],
                      check=True, env=env, capture_output=True, text=True)
  return "\n".join (l for l in p.stderr.splitlines() if "warning" in l)

with ThreadPoolExecutor (5) as pool:
  for w in pool.map (make, enumerate (utterances.items(), 1)):
    if w:
      print (w)
print (len (utterances), "utterances")
