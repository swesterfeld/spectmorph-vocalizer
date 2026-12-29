#!/usr/bin/env python3
"""Four versions of [l] on high notes, made by editing the smscript script of run.py (conv.script).

usage: high-l.py <work dir of run.py> <out dir> [<name>=<percent at 79,81,83>[/<dB for [l]>[/<ms>[/<dip>[/<notes>]]]] ...]
  1 original
  2 level    [l] level moved towards the vowel level by amount (note)
  3 schwa    like 2, and [l] morphed towards sustained [@] (74, mf) by amount (note)
  4 a        like 2, and [l] morphed towards sustained [a] (74, mf) by amount (note)
amount: 0 up to MIDI 69, linear up to 0.5 at 84. The vowel is played at the level of the [l],
so 2, 3 and 4 have the same level and differ in timbre only.

With name=... arguments: version 4 with other morph weights at 79, 81 and 83 (e.g. x=60,75,75/-3/100);
<ms>: also morph the start of the vowel after [l], fading out over this time (in the recording);
<dip>: smooth the transitions into <notes> (default 79,81; 83:3 = other <dip> for 83): morph fades over 200 ms (in the recording) on both sides of [l],
       and the level follows one smooth dip of <dip> dB below the vowel instead of the recorded level;
up to 77 and at 84 everything stays as in version 4.
"""
import math, os, re, subprocess, sys, wave
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
import numpy as np

REPO = Path (__file__).resolve().parent.parent
VOICE = REPO / "voice/claudia"
work, out = Path (sys.argv[1]).resolve(), Path (sys.argv[2])
out.mkdir (exist_ok=True)
LOW, HIGH, MAX = 69, 84, 0.5
RAMP = 0.025   # s, half width of the crossfade at the label boundaries of [l]
LEVEL = 0.5    # vowel level of phomorphdi (volume_factor)
CUT = (13.62, 24.4)  # s, from the end of the [a] on 67
VOWELS = {"schwa": "claudia_insertions_74_029_split", "a": "claudia_insertions_74_016_split"}
VERSIONS = {"1-original": (False, None), "2-pegel": (True, None), "3-morph-schwa": (True, "schwa"), "4-morph-a": (True, "a")}

def base_curve (note):
  return MAX * min (max ((note - LOW) / (HIGH - LOW), 0), 1)
DIPS = {}   # name -> dB
SMOOTH = {} # name -> { note: dB }
CURVES = {} # name -> (notes, morph weights, dB)
if len (sys.argv) > 3:
  VERSIONS = {"4-morph-a": VERSIONS["4-morph-a"]}
  for arg in sys.argv[3:]:
    name, spec = arg.split ("=")
    weights, db, onset, dip = (spec.split ("/") + ["0"] * 3)[:4]
    DIPS[name] = float (dip)
    notes_spec = (spec.split ("/") + ["79,81"])[4] if spec.count ("/") == 4 else "79,81"
    SMOOTH[name] = { int (n.split (":")[0]): float ((n.split (":") + [dip])[1]) for n in notes_spec.split (",") }
    VERSIONS[name] = (True, "a")
    CURVES[name] = ([77, 79, 81, 83, 84], [base_curve (77), *(float (w) / 100 for w in weights.split (",")), MAX], [0, *[float (db)] * 3, 0],
                     [0, *[float (onset) / 1000] * 3, 0])

class Model:
  def __init__ (self, name):
    self.name = name
    v = np.loadtxt (VOICE / (name + ".volume"))
    self.times, self.volume = v[:, 0] / 1000, v[:, 1]
    self.labels = [(float (l.split()[0]), l.split()[2]) for l in (VOICE / (name + ".txt")).open()]
  def index (self, pos):
    return round (pos * (len (self.times) - 1))
  def l_amount (self, t):
    best = 0
    for (start, name), (end, _) in zip (self.labels, self.labels[1:]):
      if name == "l":
        edge = min (t - start, end - t)
        best = max (best, 0.5 - 0.5 * math.cos (math.pi * min (max (0.5 + edge / RAMP / 2, 0), 1)))
    return best
  def near_l (self, t, length): # 1 inside [l], cosine fade to 0 over length seconds on both sides
    d = min ([max (start - t, t - end, 0) for (start, name), (end, _) in zip (self.labels, self.labels[1:]) if name == "l"], default=length)
    return 0.5 + 0.5 * math.cos (math.pi * min (d / length, 1))
  def onset_amount (self, t, length): # 1 at the end of [l], 0 length seconds later
    ends = [end for (_, name), (end, _) in zip (self.labels, self.labels[1:]) if name == "l"]
    return max ([0.5 + 0.5 * math.cos (math.pi * (t - e) / length) for e in ends if length > 0 and 0 <= t - e < length], default=0)

lines = (work / "conv.script").read_text().splitlines()
loads = [l for l in lines if l.startswith ("load")]
body = [l for l in lines if not l.startswith ("load")]
models = [Model (Path (re.fullmatch (r'load "(.*)"', l)[1]).stem) for l in loads]

def seek_l (l): # -> (node, l amount, model, frame index, gain) for seeks in the recorded items
  _, node, m, pos, gain = l.split()
  model = models[int (m)]
  if "_items_" not in model.name:
    return None
  i = model.index (float (pos))
  return node, model.l_amount (model.times[i]), model, i, float (gain)

notes = [69 + 12 * math.log2 (float (l.split()[1]) / 440) for l in body if l.startswith ("freq")] # one per ms

l_nodes = set()
for l in body:
  if l.startswith ("seek"):
    s = seek_l (l)
    if s and s[1] > 0:
      l_nodes.add (s[0])

def make_script (level, vowel, curve, dip, smooth_notes):
  result = [*loads]
  if vowel:
    vm = Model (VOWELS[vowel])
    vn = len (loads)
    result.append (f'load "{VOICE / (vm.name + ".sm")}"')
    t0, t1 = next ((a[0], b[0]) for a, b in zip (vm.labels, vm.labels[1:]) if "_" in a[1] and len (a[1]) > 1)
  smooth = False
  ms, amount, morph, extra_db, onset, volume = 0, 0, 0, 0, 0, (80 / 127) ** 2
  for l in body:
    p = l.split()
    if p[0] == "freq":
      note = 69 + 12 * math.log2 (float (p[1]) / 440)
      morph = amount = base_curve (note)
      # an [l] starts up to 100 ms before its note, during the glide: use the note it belongs to
      ahead = notes[min (int (ms) + 100, len (notes) - 1)]
      if curve and curve[0][0] + 0.5 < ahead < curve[0][-1] - 0.5:
        morph, extra_db, onset = (np.interp (ahead, curve[0], c) for c in curve[1:])
      else:
        extra_db = onset = 0
      # the diphone into [l] starts up to 200 ms before the note
      target = notes[min (int (ms) + 200, len (notes) - 1)]
      dip_here = next ((d for n, d in smooth_notes.items() if abs (target - n) < 0.5), 0)
      smooth = dip > 0 and dip_here > 0
      if smooth:
        morph = np.interp (target, curve[0], curve[1])
    elif p[0] == "process":
      ms += int (p[1]) / 48
    elif p[0] == "seek" and p[1] in l_nodes:
      node, l_amount, model, i, gain = seek_l (l)
      w = amount * l_amount
      played = gain * model.volume[i]
      m = morph * max (l_amount, model.onset_amount (model.times[i], onset))
      if smooth:
        m = morph * model.near_l (model.times[i], 0.2)
        if played > 0:
          # follow the target level near [l], keep the recorded level at the outer ends of the diphones
          full = min (2 * model.near_l (model.times[i], 0.2), 1)
          goal = LEVEL * volume * 10 ** (-dip_here * model.near_l (model.times[i], 0.08) / 20)
          gain *= (goal / played) ** full
          played = gain * model.volume[i]
      elif level and played > 0:
        gain *= (LEVEL * volume / played) ** w * 10 ** (extra_db * l_amount / 20)
        played = gain * model.volume[i]
      result.append (f"seek {node} {p[2]} {p[3]} {gain:.12g}")
      if vowel:
        length = t1 - t0 - 0.02
        t = (ms / 1000) % (2 * length)
        j = int (np.argmin (abs (vm.times - (t0 + 0.01 + min (t, 2 * length - t)))))
        result.append (f"seek {node}_v {vn} {j / (len (vm.times) - 1):.12g} {played / vm.volume[j]:.12g}")
        result.append (f"morph {node}_m {node} {node}_v {m:.6f}")
      continue
    elif vowel and p[0] in ("morph", "output"):
      l = " ".join ([p[0], p[1] + "_m" if p[0] == "output" and p[1] in l_nodes else p[1]]
                    + [x + "_m" if x in l_nodes else x for x in p[2:]])
    result.append (l)
  return "\n".join (result) + "\n"

def render (item):
  name, (level, vowel) = item
  (work / f"high-{name}.script").write_text (make_script (level, vowel, CURVES.get (name), DIPS.get (name, 0), SMOOTH.get (name, {})))
  subprocess.run ([REPO / "src/smscript", f"high-{name}.script", f"high-{name}.wav", f"high-{name}.frames"], check=True, cwd=work,
                  stdout=subprocess.DEVNULL, env=dict (os.environ, LC_ALL="C", LD_LIBRARY_PATH="/usr/local/spectmorph/lib"))
  with wave.open (str (work / f"high-{name}.wav")) as w:
    b = np.frombuffer (w.readframes (w.getnframes()), np.uint8).reshape (-1, 3).astype (np.int32)
  x = b[:, 0] | b[:, 1] << 8 | b[:, 2] << 16
  return name, np.where (x >= 1 << 23, x - (1 << 24), x)[int (CUT[0] * 48000):int (CUT[1] * 48000)] / 2 ** 23

with ThreadPoolExecutor (4) as pool:
  data = dict (pool.map (render, VERSIONS.items()))
gain = 5.0  # same for all versions and runs; peaks vary with the random phases of smscript
for name, x in data.items():
  x = x * gain
  assert abs (x).max() < 1, name + " clips"
  x[:1440] *= np.linspace (0, 1, 1440)
  v = np.round (x * (2 ** 23 - 1)).astype ("<i4")
  with wave.open (str (out / f"high-l-{name}.wav"), "wb") as w:
    w.setnchannels (1); w.setsampwidth (3); w.setframerate (48000)
    w.writeframes (v.view (np.uint8).reshape (-1, 4)[:, :3].tobytes())
print (len (l_nodes), "l nodes, gain %.2f" % gain)
