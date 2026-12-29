#!/usr/bin/env python3
"""Render lalala.musicxml three times with the normal pipeline (mxmlparse, xml-to-pho, phomorphdi, smscript).

All renderings use the same phomorphdi script, i.e. identical recordings, timing, gains and morphs. Only
env (the spectral envelope) in the .sm files differs:
  conv  .sm files as they are (made by mkplan)
  te    True Envelope, spectrum below f0 filled; te-raw: without filling
  ct    CheapTrick
te and ct are computed from the original FLACs, see env-convert.cc.

usage: run.py <work dir> [<items dir> <only|mix>]
  default  items at 69, sustained [a] from the recorded insertions (55..74)
  mix      items at 57 (prep57.py), sustained [a] as in the default
  only     items at 57, sustained [a] looped from a steady [a] at 57 as well
"""
import os, re, subprocess, sys
from pathlib import Path
from concurrent.futures import ThreadPoolExecutor

HERE = Path (__file__).resolve().parent
REPO = HERE.parent
VOICE = REPO / "voice/claudia"
FLAC_DIRS = [Path ("/home/stefan/src/spectmorph-vocalizer/voice/claudia-test"), Path ("/home/stefan/src/spectmorph-vocalizer/experiment-1a")]
OVERSAMPLE = 8  # envelope points per harmonic for te / ct
SEED = 1
work = Path (sys.argv[1]).resolve()
env = dict (os.environ, LC_ALL="C", VOICE="cla", LD_LIBRARY_PATH="/usr/local/spectmorph/lib")

def run (cmd, stdout=None, **kw):
  subprocess.run ([str (c) for c in cmd], check=True, cwd=work, stdout=stdout, env=dict (env, **kw), stderr=open (work / "err.txt", "a"))

voice = work / "voice/cla"
voice.mkdir (parents=True, exist_ok=True)
items57 = Path (sys.argv[2]).resolve() if len (sys.argv) > 2 else None
mode = sys.argv[3] if items57 else "default"
STEADY_A = ("claudia_items_57_019_split", 3.09, 4.10)  # 7 cents, 0.2 dB standard deviation
def link (source, name=None):
  target = voice / (name or source.name)
  if not target.exists():
    target.symlink_to (source)
if mode == "default":
  files = [*VOICE.glob ("claudia_items_*_split.*"), VOICE / "items.sh"]
else:
  files = list (items57.glob ("claudia_items_57_*_split.*"))
  (voice / "items_57.sh").write_text ("VOICE_MIDI_NOTE=57\nVOICE_SEGMENT_GLOB='claudia_items_57_*_split.sm'\n")
if mode == "only":
  name = "claudia_insertions_57_001_split"
  for ext in (".sm", ".flac", ".volume", ".retune"):
    link (items57 / (STEADY_A[0] + ext), name + ext)
  (voice / (name + ".txt")).write_text ("0 0 !\n%f %f a_a-mf\n%f %f !\n" % (STEADY_A[1], STEADY_A[1], STEADY_A[2], STEADY_A[2]))
  (voice / "insertions_57.sh").write_text ("VOICE_MIDI_NOTE=57\nVOICE_SEGMENT_GLOB='claudia_insertions_57_*_split.sm'\n")
else:
  files += [*VOICE.glob ("claudia_insertions_*_split.*"), *VOICE.glob ("insertions_*.sh")]
for f in files:
  link (f)

run ([REPO / "src/mxmlparse", HERE / "lalala.musicxml", "mx.txt"], subprocess.DEVNULL)
run ([sys.executable, REPO / "xml-to-pho.py", "xml", "mx.txt", "notes.txt"], open (work / "lalala.pho", "w"))
run ([sys.executable, REPO / "phomorphdi.py", "lalala.pho", "-s", SEED, "--items", "items.txt", "--trace", "trace.txt",
      "--input-pho", "ip.txt", "--debug", "debug.json"], open (work / "lalala.script", "w"))

# keep only the models that are really used
lines = (work / "lalala.script").read_text().splitlines()
models = [re.fullmatch (r'load "(.*)"', l)[1] for l in lines if l.startswith ("load")]
used = sorted ({ int (l.split()[2]) for l in lines if l.startswith ("seek") })
number = { old: new for new, old in enumerate (used) }
body = []
for l in lines:
  if l.startswith ("seek"):
    p = l.split()
    p[2] = str (number[int (p[2])])
    l = " ".join (p)
  if not l.startswith ("load"):
    body.append (l)
names = [Path (models[u]).stem for u in used]
print ("models used:", *names, sep="\n  ")

def flac (name):
  return next (d / (name + ".flac") for d in [voice, *FLAC_DIRS] if (d / (name + ".flac")).exists())

for name in names:
  run ([HERE / "env-convert", voice / (name + ".sm"), flac (name), "check"])

def convert (job):
  method, name = job
  (work / method).mkdir (exist_ok=True)
  run ([HERE / "env-convert", voice / (name + ".sm"), flac (name), "convert", method, OVERSAMPLE, work / method / (name + ".sm")])
  retune = work / method / (name + ".retune")
  if not retune.exists():
    retune.symlink_to ((voice / retune.name).resolve())
with ThreadPoolExecutor (8) as pool:
  list (pool.map (convert, [(m, n) for m in ("te", "te-raw", "ct") for n in names]))

for method in ("conv", "te", "te-raw", "ct"):
  base = voice if method == "conv" else work / method
  (work / f"{method}.script").write_text ("\n".join ([f'load "{base / (n + ".sm")}"' for n in names] + body) + "\n")
  run ([HERE / "smscript-oversample", f"{method}.script", f"{method}.wav", f"{method}.frames"], subprocess.DEVNULL,
       ENV_OVERSAMPLE="1" if method == "conv" else str (OVERSAMPLE))
