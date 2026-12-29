#!/usr/bin/env python3
"""Voiced consonants on high notes: untreated and treated as vocoids.

usage: run2.py <work dir of run.py> <out dir>   second version after listening: old treated version, then new one(s)
Sings one syllable per second on 74, then 77..84 in semitones, for every consonant x vowel, with the normal pipeline
(mxmlparse, xml-to-pho, phomorphdi). Both versions use the same phomorphdi script, i.e. the same recordings and timing;
the treated one adds "vokoid" commands (see patch-smscript.py) around each consonant.
"""
import json, math, os, re, subprocess, sys, wave
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
import numpy as np

HERE = Path (__file__).resolve().parent
REPO = HERE.parent
VOICE = REPO / "voice/claudia"
work, out = Path (sys.argv[1]).resolve(), Path (sys.argv[2]).resolve()
work.mkdir (parents=True, exist_ok=True); out.mkdir (parents=True, exist_ok=True)
NOTES = [74, *range (77, 85)]
SPELL = {"m": "ma", "n": "na", "z": "sa", "v": "wa"}  # file names; [z] = stimmhaftes s, [v] = w
VOWELS = {"a": "claudia_insertions_74_016_split", "i": "claudia_insertions_74_019_split", "u": "claudia_insertions_74_028_split"}
FULL, NONE = 77, 72        # treatment: none up to 72, linear, full from 77
MORPH_FADE, DIP_FADE, HISS_FADE = 100, 40, 15  # ms (in the song) on both sides of the consonant
GAIN = 5.0
START = 3700  # ms, the song starts with 4 s of rest
# morph: towards the vowel (inside the consonant), edge: same in the vowels next to it; dip: fundamental (dB); limit: overtones/fundamental
# above the vowel (dB); hiss: fraction converted from partials to noise; cut: hiss gain (dB); hold: flat bottom of the dip
def rule (morph, edge, dip, limit, hiss=0, cut=0, hold=False):
  return dict (morph=morph, edge=edge, dip=dip, limit=limit, hiss=hiss, cut=cut, hold=hold)
RULES = {"m": {"neu-A": rule (0.25, 0.1, 12, 0, hold=True), "neu-B": rule (0.2, 0.1, 9, 7, hold=True)},
         "n": {"neu": rule (0.4, 0.2, 8, 0, hold=True)},
         "z": {"neu": rule (0.8, 0.6, 3, 6, 0.5, -8)}, "v": {"neu": rule (0.8, 0.6, 4, 6, 0.5, -6)}}
ATTACK, RELEASE = 90, 70   # ms, the dip starts/ends in the vowels
env = dict (os.environ, LC_ALL="C", VOICE="cla", LD_LIBRARY_PATH="/usr/local/spectmorph/lib")

(work / "voice/cla").mkdir (parents=True, exist_ok=True)
for f in [*VOICE.glob ("claudia_*_split.*"), *VOICE.glob ("insertions_*.sh"), VOICE / "items.sh"]:
  if not (work / "voice/cla" / f.name).exists():
    (work / "voice/cla" / f.name).symlink_to (f)

def musicxml (syllable):
  names = [("C", 0), ("C", 1), ("D", 0), ("D", 1), ("E", 0), ("F", 0), ("F", 1), ("G", 0), ("G", 1), ("A", 0), ("A", 1), ("B", 0)]
  x = ['<?xml version="1.0" encoding="UTF-8"?><score-partwise version="4.0"><part-list><score-part id="P1"><part-name>Voice</part-name>'
       '</score-part></part-list><part id="P1">']
  for m in range (0, len (NOTES), 4):
    x.append (f'<measure number="{m // 4 + 1}">')
    if m == 0:
      x.append ('<attributes><divisions>1</divisions><key><fifths>0</fifths></key><time><beats>4</beats><beat-type>4</beat-type></time>'
                '<clef><sign>G</sign><line>2</line></clef></attributes><direction><sound tempo="60"/></direction>')
    for n in NOTES[m:m + 4]:
      step, alter = names[n % 12]
      x.append (f'<note><pitch><step>{step}</step><alter>{alter}</alter><octave>{n // 12 - 1}</octave></pitch><duration>1</duration>'
                f'<voice>1</voice><type>quarter</type><lyric number="1"><syllabic>single</syllabic><text>{syllable}</text></lyric></note>')
    x.append ('</measure>')
  x.append ('<measure number="99"><note><rest/><duration>4</duration><voice>1</voice><type>whole</type></note></measure></part></score-partwise>')
  return "\n".join (x)

def cosine (d, length):
  return 0.5 + 0.5 * math.cos (math.pi * min (max (d, 0) / length, 1))

def render (job):
  c, v = job
  d = work / (c + v)
  d.mkdir (exist_ok=True)
  if not (d / "voice").exists():
    (d / "voice").symlink_to (work / "voice")
  def run (cmd, stdout=subprocess.DEVNULL):
    subprocess.run ([str (x) for x in cmd], check=True, cwd=d, stdout=stdout, env=env, stderr=(d / "err.txt").open ("w"))
  script = d / "raw.script"
  if not script.exists():
    (d / "x.musicxml").write_text (musicxml (c + v + ":"))
    run ([REPO / "src/mxmlparse", "x.musicxml", "mx.txt"])
    run ([sys.executable, REPO / "xml-to-pho.py", "xml", "mx.txt", "notes.txt"], (d / "x.pho").open ("w"))
    run ([sys.executable, REPO / "phomorphdi.py", "x.pho", "-s", 1, "--items", "items.txt", "--trace", "trace.txt",
          "--input-pho", "ip.txt", "--debug", "debug.json"], (d / "tmp.script").open ("w"))
    (d / "tmp.script").rename (script)
  lines = script.read_text().splitlines()
  loads = [Path (l.split ('"')[1]).stem for l in lines if l.startswith ("load")]
  used = sorted ({ int (l.split()[2]) for l in lines if l.startswith ("seek") })
  number = { old: new for new, old in enumerate (used) }
  segment, body = {}, []
  for l in lines:
    p = l.split()
    if p[0] == "seek":
      segment[re.match (r"item_\d+", p[1])[0]] = loads[int (p[2])]
      l = " ".join ([p[0], p[1], str (number[int (p[2])]), *p[3:]])
    if p[0] != "load":
      body.append (l)
  items = [l.split() for l in (d / "items.txt").open()]
  trace = [l.split() for l in (d / "trace.txt").open()]
  consonants, start = [], None
  picked = []
  for i, (it, tr) in enumerate (zip (items, trace)):
    lyric = it[2][1:]
    if len (lyric) == 2 and c in lyric:
      t0, t1, p1, p2 = float (it[0]), float (it[1]), float (tr[0]), float (tr[1])
      seg = segment[f"item_{i}"]
      labels = [(float (l.split()[0]), l.split()[2].rstrip (":")) for l in (VOICE / (seg + ".txt")).open()]
      b = next (t for (_, a), (t, n) in zip (labels, labels[1:]) if a == lyric[0] and n == lyric[1] and p1 < t < p2)
      ms = 1000 * (t0 + (b - p1) / (p2 - p1) * (t1 - t0))
      picked.append (f"{lyric}:{seg[14:-6]}")
      if lyric[1] == c:
        start = ms if lyric[0] != "_" else None
      elif start is not None:
        consonants.append ([start, ms])
  hz = [float (l.split()[1]) for l in body if l.startswith ("freq")]
  note = lambda ms: 69 + 12 * math.log2 (hz[min (int (ms), len (hz) - 1)] / 440)
  consonants = [(s, e, round (note (e + 150))) for s, e in consonants]
  (d / "consonants.json").write_text (json.dumps ([(s - START, e - START, n) for s, e, n in consonants]))

  ref = VOWELS[v]
  vol = np.loadtxt (VOICE / (ref + ".volume"))
  labels = [l.split() for l in (VOICE / (ref + ".txt")).open()]
  t0, t1 = next ((float (a[0]), float (b[0])) for a, b in zip (labels, labels[1:]) if a[2] == f"{v}_{v}-mf")
  index = lambda t: int (np.argmin (abs (vol[:, 0] / 1000 - t)))
  level = 0.5 / vol[index (t0), 1] * (80 / 127) ** 2
  def treated (r):
    res, ms = [], 0
    for l in body:
      if l.startswith ("process"):
        dist, pitch, s, e = min ((max (s - ms, ms - e, 0), n, s, e) for s, e, n in consonants)
        amount = min (max ((pitch - NONE) / (FULL - NONE), 0), 1)
        near = cosine (dist, MORPH_FADE)
        length = t1 - t0 - 0.04
        t = (ms / 1000) % (2 * length)
        res.append (f"seek ref {len (used)} {index (t0 + 0.02 + min (t, 2 * length - t)) / (len (vol) - 1):.9g} {level:.9g}")
        # one smooth curve from the vowel to the bottom: middle of the consonant, with hold a third from each edge
        bottom = ((2 * s + e) / 3, (s + 2 * e) / 3) if r["hold"] else ((s + e) / 2,) * 2
        k = cosine (bottom[0] - ms, bottom[0] - s + ATTACK) if ms < bottom[0] else cosine (ms - bottom[1], e + RELEASE - bottom[1])
        inside = cosine (dist, 25)
        m = near * (r["edge"] + (r["morph"] - r["edge"]) * inside)
        res.append (f"vokoid ref {amount * m:.6f} {amount * min (2 * near, 1):.6f} {r['dip'] * k:.6f} {r['limit']:.3f} {r['hiss'] * amount * cosine (dist, HISS_FADE):.6f}")
        # hiss: 12 dB quieter at the edges than in the middle
        cut = (r["cut"] - 12 * (1 - cosine (abs (ms - (s + e) / 2), (e - s) / 2 + 20))) * cosine (dist, 50) if r["cut"] else 0
        res.append (f"vokoid-noise {amount * min (2 * near, 1):.6f} 0 {amount * cut:.6f}")
        ms += 1
      res.append (l)
    return res
  result = {}
  for name, b in [("unbehandelt", body)] + [(n, treated (r)) for n, r in RULES[c].items()]:
    if name == "unbehandelt" and (d / f"{name}.npy").exists():
      result[name] = np.load (d / f"{name}.npy")
      continue
    (d / f"{name}.script").write_text ("\n".join ([f'load "{VOICE / s}.sm"' for s in [*(loads[u] for u in used), ref]] + b) + "\n")
    run ([HERE / "smscript-vokoid", f"{name}.script", f"{name}.wav", f"{name}.frames"])
    with wave.open (str (d / f"{name}.wav")) as w:
      x = np.frombuffer (w.readframes (w.getnframes()), np.uint8).reshape (-1, 3).astype (np.int32)
    x = x[:, 0] | x[:, 1] << 8 | x[:, 2] << 16
    x = np.where (x >= 1 << 23, x - (1 << 24), x) / 2 ** 23
    result[name] = x[START * 48:START * 48 + int (48000 * (len (NOTES) + 0.6))] * GAIN
    assert abs (result[name]).max() < 1, f"{c}{v} {name} clips"
    np.save (d / f"{name}.npy", result[name])
  if (d / "behandelt.npy").exists():
    result["behandelt"] = np.load (d / "behandelt.npy")  # first version (run.py)
  return c, v, result, picked

def save (name, x):
  y = np.round (x * (2 ** 23 - 1)).astype ("<i4").view (np.uint8).reshape (-1, 4)[:, :3].tobytes()
  with wave.open (str (work / "o.wav"), "wb") as w:
    w.setnchannels (1); w.setsampwidth (3); w.setframerate (48000); w.writeframes (y)
  subprocess.run (["flac", "-s", "-f", "-o", str (out / (name + ".flac")), str (work / "o.wav")], check=True)

jobs = [(c, v) for v in VOWELS for c in SPELL]
only = os.environ.get ("ONLY")
if only:
  jobs = [j for j in jobs if j[0] + j[1] in only.split (",")]
with ThreadPoolExecutor (8) as pool:
  results = { (c, v): (r, p) for c, v, r, p in pool.map (render, jobs) }
gap = np.zeros (24000)
for v in VOWELS:
  parts = []
  for c in SPELL:
    if (c, v) in results:
      r, picked = results[c, v]
      print (SPELL[c][0] + v, *picked)
      if c != "l":
        parts += [x for n in ("behandelt", *RULES[c]) for x in (r[n], gap)] + [gap]
  if parts:
    save (f"konsonanten-v2-{v}-alt-neu", np.concatenate (parts))
