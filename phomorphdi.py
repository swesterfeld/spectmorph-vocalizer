#!/usr/bin/env python3

# TODO
#  - detect first note
#  - note end
#  - perfect timing
#  - morph should properly overlap, triphones should extend a bit in the morph range

import sys
import os
import random
import argparse
import json
from math import cos, log2, pi
from dataclasses import dataclass
from utils import time_to_volume, time_to_pos, list_voice_segments, voice_segment_properties, segment_end_time

# Set up parser
parser = argparse.ArgumentParser (description = "phomorphdi")
parser.add_argument ("pho", help = "Input .ph file")
parser.add_argument("-s", type=int, help="Optional seed")
parser.add_argument("--items", type=str, help="Item file")
parser.add_argument("--trace", type=str, help="Trace file")
parser.add_argument("--input-pho", type=str, help="Input pho file")
parser.add_argument("--debug", type=str, help="Write self-contained plot data (JSON)")
args = parser.parse_args()

debug_items = []
debug_samples = []

if args.s is not None:
  print (f"seeding RNG with {args.s}", file=sys.stderr)
  random.seed(args.s)

if args.items is not None:
  item_file = open (args.items, "w")
else:
  item_file = sys.stderr

if args.trace is not None:
  trace_file = open (args.trace, "w")
else:
  trace_file = sys.stderr

if args.input_pho is not None:
  input_pho_file = open (args.input_pho, "w")
else:
  input_pho_file = sys.stderr

def is_non_released (x):
  return x in [ "p_}", "t_}", "k_}" ]

def load_labels (segment):
  lines_raw = []
  ignore_labels = []
  properties = voice_segment_properties (segment)

  with open ("voice/" + os.getenv ("VOICE") + "/" + segment + ".txt", "r") as file:
    for line in file:
      line = line.split()
      lines_raw.append ((float (line[0]), line[2].rstrip(":")))

  lines = []
  i = 0
  while i < len (lines_raw):
    F = lines_raw[i]
    if F[1][0] == '.' and i + 1 < len (lines_raw) and is_non_released (lines_raw[i + 1][1]):
      lines.append ((F[0], "!"))
      i += 1
      F = lines_raw[i]
      lines.append ((F[0], F[1]))
    elif F[1][0] == '.' and i + 1 < len (lines_raw):
      S = lines_raw[i + 1]
      i += 1
      lines.append ((F[0], S[1][0], S[0]))
    else:
      lines.append ((F[0], F[1]))
    i += 1
  if lines and lines[-1][1] == "_":
    # A final rest has no following annotation to supply its end. Close it at
    # the last analysis frame so lookup can include the final phone/rest pair.
    # Labels can extend slightly past that frame; never create a reversed span.
    lines.append ((max (lines[-1][0], segment_end_time (segment)), "!"))
  return properties, lines

lines_dict = dict()

@dataclass
class Segment:
  note: int
  lines: list[str]
  properties: dict
  number: int = -1

for segment in list_voice_segments():
  properties, lines = load_labels (segment)
  note = int (properties["VOICE_MIDI_NOTE"])
  lines_dict[segment] = Segment (note = note, lines = lines, properties = properties)

if not lines_dict:
  raise ValueError ("No enabled voice segments")

lines = None

def volume_factor_syllabic (segment, time_stamp):
  target_volume = 0.25
  return target_volume / time_to_volume (segment, time_stamp)

def volume_factor (segment, time_stamp, text):
  assert (is_v (text) and len (text) == 1)
  if text in [ "@", "6" ]:
    target_volume = 0.35
  else:
    target_volume = 0.5

  return target_volume / time_to_volume (segment, time_stamp)

def freq_to_note (freq):
  return 69 + 12 * log2 (freq/440)

class PhoEntry:
  def __init__ (self):
    self.syl_entries = []
    self.freq_span_index: int = -1

# TODO: could merge
dynamic_dict = {}
accent_dict = {}
sfz_dict = {}
glissando_links = []
tempo_points = []

def load_pho (filename):
  pho = []
  with open (filename, "r") as file:
    line_number = 1
    bar = 1
    beat = 1
    for line in file:
      def parse_line (line):
        nonlocal line_number
        nonlocal bar, beat
        x = line.split()
        if len (x) > 0:
          if x[0] == "meta":
            if x[1] == "bar_beat":
              bar = int (x[2])
              beat = int (x[3])
            elif x[1] == "dynamic":
              index = int (x[2])
              values = list (map (float, x[3:]))
              assert (len (values) % 2) == 0
              points = list (zip (values[0::2], values[1::2]))
              dynamic_dict[index] = points
            elif x[1] == "accent":
              index = int (x[2])
              accent_dict[index] = True
            elif x[1] in {"sfz", "sffz"}:
              index = int (x[2])
              sfz_dict[index] = 7.5 if x[1] == "sffz" else 5
            elif x[1] == "glissando":
              glissando_links.append ((int (x[2]), int (x[3])))
            elif x[1] == "time_map":
              values = list (map (float, x[2:]))
              tempo_points.extend (zip (values[::2], values[1::2]))
          elif x[0][0] != ';':
            pho_entry = PhoEntry()
            pho_entry.bar = bar
            pho_entry.beat = beat
            pho_entry.line_number = line_number
            if x[0] == "_":
              pho_entry.freq = None
            else:
              pho_entry.freq = float (x[2])
            x.append (pho_entry)
            pho.append (x)
        line_number += 1
      parse_line (line)
  # ensure last diphone ends in a break
  if (pho[-1][0] != "_"):
    parse_line ("_ 50 %d" % (int (pho[-1][-2]) + 1))
  return pho

pho = load_pho (args.pho)

# collapse multiple pause (_) lines into one - this is necessary because
# mbrola does not support long pauses
out = []
last = None
for i in range (len (pho)):
  if last and last[0] == '_' and pho[i][0] == '_':
    out[-1][1] = str (float (out[-1][1]) + float (pho[i][1]))
  else:
    out.append (pho[i])
  last = pho[i]
pho = out


def is_v (v):
  for vv in [ 'a', 'i', 'I', 'e', 'o', 'O', 'u', 'U', 'y', 'Y', '6', '2', '9', '@', 'E', 'm=', 'n=', 'N=', 'l=' ]:
    if v == vv or v == vv + ':':
      return True
  return v == '_'

def diphthong_split (d):
  Vs = d.split ('_')
  if len (Vs) == 2 and all ((is_v (v) and v != '_') for v in Vs):
    return Vs
  return None

def is_diphthong (d):
  return diphthong_split (d) is not None

def vowel_insertion (pho):
  # for long vowels, we use steady state vowel recordings, so that
  #
  # 500 a ...
  # =>
  # 100 a ...
  # 300 a_a ...
  # 100 a ...
  #
  # FIXME: should loop in the synthesis / diphone part, not stretch
  vi_pho = []
  for p in pho:
    if is_v (p[0]) and p[0] != "_" and float (p[1]) > 300:
      vi_pho.append ([p[0], str (100)] + p[2:])
      vi_pho.append ([p[0], str (float (p[1]) - 200)] + p[2:])
      vi_pho.append ([p[0], str (100)] + p[2:])
    else:
      vi_pho.append (p)
  return vi_pho

#pho = vowel_insertion (pho)

def validate_durations (pho):
  l = 1
  for p in pho:
    if float (p[1]) <= 0:
      raise RuntimeError ("pho file contains negative duration %s, line %d" % (p, l))
    l += 1

validate_durations (pho)

errors = []
synlist = []

def phone_class (p):
  if p in [ 'a', 'i', 'I', 'e', 'o', 'O', 'u', 'U', 'y', 'Y', '6', '2', '9', '@', 'E' ]:
    return "v"
  if p in  [ "?", "t", "p", "k", "d", "b", "g" ]:
    return "p"
  if p in [ 'n', 'm', 'l', 's', 'Z', 'S', 'f', 'v', 'r', 'h', 'N', 'z', 'j', 'C', 'x' ]:
    return "c"
  if is_non_released (p):
    return "n"
  if p in [ "_" ]:
    return "_"
  raise RuntimeError ("unknown phone class: %s" % p)

# if we have a vowel in our diphone, use it for volume normalization:
#   _n | al | _ => use a
#   _a | Su | _ => use u
#
# otherwise: use closest vowel
#   _a | st | ro => use a
#   _S | tr | u_ => use u
#   _i | St | u_ => use i (prefer vowel before)
def find_volume_normalization (segment, lines, j):
  best_dist = 10
  best_match = None
  # search for a vowel at or before index j
  for i in range (10):
    candidate = j - i
    if candidate >= 0:
      if lines[candidate][1] in [ "_", "!" ]: # stop searching if we hit rest or !
        break
      if is_v (lines[candidate][1]):
        best_dist = i
        best_match = candidate
        break
  # search for a vowel at or after index j + 1
  for i in range (10):
    if i < best_dist:
      candidate = j + 1 + i
      if candidate + 1 < len (lines):
        if lines[candidate][1] in [ "_", "!" ]: # stop searching if we hit rest or !
          break
        if is_v (lines[candidate][1]):
          best_match = candidate
          break
  if not best_match:
    for i in range (-10, 10):
      if i == 0 or i == 1:
        print (" * ", lines[j + i], file=sys.stderr)
      else:
        print ("   ", lines[j + i], file=sys.stderr)
    raise RuntimeError ("search for volume normalization for diphone failed")
  time_stamp = (lines[best_match][0] + lines[best_match + 1][0]) / 2
  if lines[best_match][1].endswith ("="):
    return volume_factor_syllabic (segment, time_stamp)
  return volume_factor (segment, time_stamp, lines[best_match][1])

def lookup_diphone_entry (P1, P2, pho_entry):
  global errors
  possible_matches = []
  explicit_matches = []
  for segment in lines_dict:
    lines = lines_dict[segment].lines
    for j in range (len (lines) - 2):
      x = lines[j:j+3]
      if (is_v (P1) and is_v (P2) and P1 != "_" and P2 != "_"
          and x[0][1] == P1 and x[1][1] == P1 + P2 and x[2][1] == P2
          and j + 3 < len (lines)):
        vnorm = find_volume_normalization (segment, lines, j)
        # Keep the usual two-phone layout. The first phone carries the
        # explicit transition bounds as two additional tuple fields.
        first = (x[0][0], P1, x[1][0], x[2][0])
        explicit_matches.append ([segment, vnorm, first, x[2], lines[j + 3]])
      if strip_syllabic_postfix (x[0][1]) == P1 and strip_syllabic_postfix (x[1][1]) == P2:
        vnorm = find_volume_normalization (segment, lines, j)
        possible_matches.append ([segment, vnorm] + x)
  if explicit_matches:
    return explicit_matches
  if len (possible_matches) == 0:
    #print ("line %d: missing diphone %s" % (pho[i][-1], P1 + P2))
    errors += [ "%s: missing diphone %s, bar %d, beat %d" % (args.pho, P1 + " " + P2, pho_entry.bar, pho_entry.beat) ]
    return None
  return possible_matches

def diphone_bounds (P1, P2, m):
  if len (m[0]) == 4:
    return m[0][2], m[0][3]
  # Limit sustained vowels and syllabic consonants near the transition.
  if phone_class (P1) == "p":
    pos1 = m[0][2]
  elif phone_class (P1) == "v" or m[0][1].endswith ("="):
    pos1 = max ((m[0][0] + m[1][0]) / 2, m[1][0] - 0.150)
  elif phone_class (P1) == "n":
    pos1 = m[0][0]
  else:
    pos1 = (m[0][0] + m[1][0]) / 2
  if phone_class (P2) == "p":
    pos2 = (m[1][0] + m[1][2]) / 2
  elif phone_class (P2) == "v" or m[1][1].endswith ("="):
    pos2 = min ((m[1][0] + m[2][0]) / 2, m[1][0] + 0.150)
  elif phone_class (P2) == "_":
    pos2 = min ((m[1][0] + m[2][0]) / 2, m[1][0] + 0.025)
  else:
    pos2 = (m[1][0] + m[2][0]) / 2
  return pos1, pos2

def strip_syllabic_postfix (P):
  return P.rstrip ("=")

def dynamic_level (name):
  # Same MIDI-like scale as the score dynamics in src/mxmlparse.cc.
  return {"pppp": 15, "ppp": 20, "pp": 30, "p": 45, "mp": 60,
          "mf": 80, "f": 100, "ff": 120, "fff": 140, "ffff": 150}.get (name)

def insertion_dynamic (label):
  if "-" in label:
    return label.rsplit ("-", 1)[1]
  return "mf"

def lookup_diphone_entry_vv (P1, P2, pho_entry, note):
  P1 = strip_syllabic_postfix (P1)
  P2 = strip_syllabic_postfix (P2)
  global errors
  possible_matches = []
  for segment in lines_dict:
    lines = lines_dict[segment].lines
    for j in range (len (lines) - 1):
      x = lines[j:j+3]
      base = P1 + '_' + P2
      label = x[0][1]
      if P1 == P2 and (label == base or label.startswith (base + "-")):
        dynamic = insertion_dynamic (label)
        if dynamic_level (dynamic) is not None:
          possible_matches.append ([segment] + x)
      elif P1 != P2 and label in (base, base + '-mf'):
        possible_matches.append ([segment] + x)
  # Sustained insertions need both surrounding pitches. Closing diphthong
  # recordings keep their existing nearest-note selection.
  if P1 != P2 and possible_matches:
    distance = min (abs (note - lines_dict[p[0]].note) for p in possible_matches)
    possible_matches = [p for p in possible_matches
                        if abs (note - lines_dict[p[0]].note) == distance]
  if len (possible_matches) == 0:
    # print ("missing diphone %s" % (P1 + P2))
    errors += [ "%s: missing diphone %s, bar %d, beat %d" % (args.pho, P1 + "_" + P2, pho_entry.bar, pho_entry.beat) ]
    return None
  return possible_matches

items = []
sfz_plosive_onsets = set()
sfz_attack_starts = {}
sfz_nucleus_starts = {}
volume_closure_times: dict[int, float] = {}
# TODO: should we use this (or similar) for sfz and melisma as well (safe jump in inaudible region)

@dataclass
class ItemSource:
  segment: str = ""
  pos1: float = 0
  pos2: float = 0
  volume_factor: float = 1

class Item:
  def __init__ (self):
    self.sources = [ItemSource()]
    # Fraction of the second source, independent of adjacent-item morphing.
    self.source_morphing = 0.0
    self.source_pitches = []
    self.source_layers = {}

def make_insertion (phone, matches, duration_ms):
  by_dynamic_pitch = {}
  for match in matches:
    segment = lines_dict[match[0]]
    level = dynamic_level (insertion_dynamic (match[1][1]))
    by_dynamic_pitch.setdefault ((level, segment.note), []).append (match)
  item = Item()
  item.sources = []
  for (level, pitch), takes in sorted (by_dynamic_pitch.items()):
    match = random.choice (takes)
    segment, start, end = match[0], match[1][0], match[2][0]
    if phone.endswith ("="):
      normalization = volume_factor_syllabic (segment, start)
    else:
      normalization = volume_factor (segment, start, phone)
    item.source_layers.setdefault (level, []).append (len (item.sources))
    item.source_pitches.append (pitch)
    item.sources.append (ItemSource (segment, start, end, normalization))
  item.type = "M"
  item.ms = duration_ms
  item.lyric = phone
  return item

def bracket_indices (values, target):
  nearest = min (range (len (values)), key=lambda index: abs (values[index] - target))
  # .pho frequencies are rounded; avoid a spurious pair at a recorded pitch.
  if abs (values[nearest] - target) < 1e-6:
    target = values[nearest]
  lower = max ((i for i, value in enumerate (values) if value <= target), default=0)
  upper = min ((i for i, value in enumerate (values) if value >= target), default=len (values) - 1)
  if lower == upper:
    return [lower], 0.0
  return [lower, upper], (target - values[lower]) / (values[upper] - values[lower])

def insertion_sources (item, note, level=None):
  if level is None:
    level = min (item.source_layers, key=lambda value: abs (value - 80))
  candidates = item.source_layers[level]
  indices, weight = bracket_indices ([item.source_pitches[i] for i in candidates], note)
  return [candidates[i] for i in indices], weight

@dataclass
class FrequencySpan:
  duration_ms: float
  frequency_hz: float

@dataclass
class PitchBoundary:
  time_ms: float
  plosive: bool
  ramp_ms: float | None = None

@dataclass
class FrequencyTransition:
  start_ms: float
  end_ms: float
  from_hz: float
  to_hz: float

pitch_boundaries: dict[int, PitchBoundary] = {}

def collect_nucleus_positions (pho):
  nuclei = {}
  elapsed = 0
  for p in pho:
    syllable = int (p[-2])
    if p[0] != "_" and (is_v (p[0]) or is_diphthong (p[0])):
      nuclei.setdefault (syllable, (elapsed, p[-1].freq))
    elapsed += float (p[1])
  return nuclei

# Capture endpoints before repeated vowels are merged into one synthesis item.
glissando_nuclei = collect_nucleus_positions (pho)
diphthong_glide_ends = {}

# prepare for melisma:
#  - merge repeated vowels into one
#  - build a list to be able to find the frequency for a given time
def prepare_melisma (pho):
  out = []
  out_f: list[FrequencySpan] = []
  last = None
  last_f = 130.81
  total_ms = 0
  for i in range (len (pho)):
    pho_entry = pho[i][-1]
    if pho_entry.freq:
      last_f = pho_entry.freq
    if pho[i][0] == "_" and i + 1 < len (pho):
      # for rests, we have no frequency, but we want the end of the last note
      # have the old frequency, and the start of the new note have the new
      # frequency, so we put the frequency jump into the middle of the rest,
      # which usually should be inaudible
      out_f.append (FrequencySpan (duration_ms=float (pho[i][1]) / 2, frequency_hz=last_f))
      next_f = pho[i + 1][-1].freq
      out_f.append (FrequencySpan (duration_ms=float (pho[i][1]) / 2, frequency_hz=next_f))
    else:
      pho_entry.freq_span_index = len (out_f)
      out_f.append (FrequencySpan (duration_ms=float (pho[i][1]), frequency_hz=last_f))

    V_last = V_current = None
    if last and is_v (last[0]):
      V_last = last[0]
      V_last = V_last[0].rstrip (":")
    if last and is_diphthong (last[0]):
      V_last = last[0]

    if is_v (pho[i][0]):
      V_current = pho[i][0]
      V_current = V_current[0].rstrip (":")
    if is_diphthong (pho[i][0]):
      V_current = pho[i][0]

    if last and V_last and V_current and V_last == V_current:
      out[-1][1] = str (float (out[-1][1]) + float (pho[i][1]))
      out[-1][-1].last_diph_frac_time = float (pho[i][1]) / float (out[-1][1])
      out[-1][-1].syl_entries.append ((int (pho[i][-2]), total_ms))
    else:
      pho[i][-1].last_diph_frac_time = 1
      out.append (pho[i])
    total_ms += float (pho[i][1])
    last = pho[i]
  return out, out_f

pho, m_freqs = prepare_melisma (pho)

def find_syllable_nuclei (pho):
  seen_nuclei = set()
  nuclei = {}
  for i, p in enumerate (pho):
    syllable = int (p[-2])
    if p[0] == "_" or syllable in seen_nuclei:
      continue
    if is_v (p[0]) or is_diphthong (p[0]):
      nuclei[i] = syllable
      seen_nuclei.add (syllable)
  return nuclei

syllable_nuclei = find_syllable_nuclei (pho)

def print_input_pho (pho):
  t = 0
  for i in range (len (pho)):
    print ("%f\t%f\tP%s" % (t, t, pho[i][0]), file=input_pho_file)
    t += float (pho[i][1]) / 1000

print_input_pho (pho)

for i in range (len (pho)):
  pho[i][-1].v_time = 0
  if pho[i][0] == "_" and i == len (pho) - 1:
    # Only the incoming diphone consumes half of this rest's boundary time;
    # there is no outgoing diphone at the end of the score.
    duration = float (pho[i][1])
    boundary_time = min (duration, 100) if i > 0 else 0
    pho[i][-1].v_time = duration - boundary_time / 2
    pho[i][1] = str (boundary_time)
    continue
  # FIXME: "_" is not really a vowel insertion, but not using insertions here
  # blurs attack/release next to the "_"
  if is_v (pho[i][0]):
    print ("XM", pho[i][0], pho[i][1], file=sys.stderr)
    if float (pho[i][1]) > 200:
      if i == 0:
        pho[i][-1].v_time = float (pho[i][1]) - 50
      else:
        pho[i][-1].v_time = float (pho[i][1]) - 100
      pho[i][1] = "100"
  if is_diphthong (pho[i][0]):
    print ("XM", pho[i][0], pho[i][1], pho[i][-1].last_diph_frac_time, file=sys.stderr)
    if (float (pho[i][1]) > 200):
      pho[i][-1].v_time = float (pho[i][1]) - 100
      pho[i][1] = "100"
    else:
      pho[i][-1].v_time = float (pho[i][1]) / 2
      pho[i][1] = str (pho[i][-1].v_time)
  #if i + 1 < len (pho):
  #  print ("XD", pho[i][0] + pho[i + 1][0], pho[i][1], pho[i + 1][1], file=sys.stderr)

def is_hiatus (left, right):
  return all (is_v (p[0]) and p[0] != "_" and not p[0].rstrip (":").endswith ("=")
              for p in (left, right))

def allocate_hiatus_time (pho, target_durations=None):
  # Prefer annotated recording durations, with 200 ms as the fallback.
  # Take equal amounts from adjacent sustains to preserve boundary centers
  # and total duration. Shorter transitions return time to the sustains.
  target_durations = target_durations or {}
  extensions = {}
  for i in range (len (pho) - 1):
    left, right = pho[i], pho[i + 1]
    if not is_hiatus (left, right):
      continue
    base_ms = (float (left[1]) + float (right[1])) / 2
    extra_ms = min ((target_durations.get (i, 200) - base_ms) / 2,
                    left[-1].v_time / 2, right[-1].v_time / 2)
    left[-1].v_time -= extra_ms
    right[-1].v_time -= extra_ms
    extensions[i] = 2 * extra_ms
  return extensions

# Select once so duration allocation and synthesis use the same recording.
hiatus_matches = {}
hiatus_durations = {}
for i in range (len (pho) - 1):
  if is_hiatus (pho[i], pho[i + 1]):
    matches = lookup_diphone_entry (pho[i][0].rstrip (":"), pho[i + 1][0].rstrip (":"), pho[i][-1])
    if matches:
      match = random.choice (matches)
      hiatus_matches[i] = match
      if len (match[2]) == 4:
        hiatus_durations[i] = (match[2][3] - match[2][2]) * 1000

hiatus_extensions = allocate_hiatus_time (pho, hiatus_durations)

#for i in range (len (pho)):
#  pho[i][1] = str (float (pho[i][1]) - pho[i][-1].v_time)
#  print (">", pho[i][0], pho[i][1], file=sys.stderr)

def get_total_ms (items):
  total_ms = 0
  for item in items:
    total_ms += item.ms
  return total_ms

print ("============================================", file=sys.stderr)
for i in range (len (pho)):
  if pho[i][0] == "_":
    item = Item()
    # Rests are muted, but still need a model that was actually loaded.
    item.sources[0].segment = "voice" if "voice" in lines_dict else next (iter (lines_dict))
    item.sources[0].pos1 = 0
    item.sources[0].pos2 = 0.001
    item.type = "M"
    item.sources[0].volume_factor = 0
    item.ms = pho[i][-1].v_time
    item.lyric = "_"
    items.append (item)
  elif is_v (pho[i][0]) and pho[i][-1].v_time > 0:
    pho_entry = pho[i][-1]
    P1 = pho[i][0]
    note = freq_to_note (pho_entry.freq)
    print ("M", pho[i][0], round (freq_to_note (pho_entry.freq), 3), file=sys.stderr)
    possible_matchesv = lookup_diphone_entry_vv (P1, P1, pho[i][-1], note)
    if possible_matchesv:
      items.append (make_insertion (P1, possible_matchesv, pho_entry.v_time))
  elif is_diphthong (pho[i][0]):
    pho_entry = pho[i][-1]
    Vs = diphthong_split (pho[i][0])
    print ("M", Vs, file=sys.stderr)
    note = freq_to_note (pho_entry.freq)
    possible_matches_v = lookup_diphone_entry_vv (Vs[0], Vs[0], pho[i][-1], note)
    possible_matches_d = lookup_diphone_entry_vv (Vs[0], Vs[1], pho[i][-1], note)
    if possible_matches_v and possible_matches_d:
      # FIXME: which is better here: a relative length for the last diphone segment
      # (like pho_entry last_diph_frac_time) or some kind of absolute time?
      time2 = min (pho[i][-1].v_time * pho[i][-1].last_diph_frac_time, 200)
      time1 = pho[i][-1].v_time - time2

      items.append (make_insertion (Vs[0], possible_matches_v, time1))

      # take the longest diphthong recording available to maximize quality
      md = max (possible_matches_d, key = lambda x: x[2][0] - x[1][0])
      mseg = md[0]
      md = md[1:]

      item = Item()
      item.sources[0].segment = mseg
      item.sources[0].pos1 = md[0][0]
      item.sources[0].pos2 = md[1][0]
      item.sources[0].volume_factor = volume_factor (mseg, md[0][0], Vs[0]) # FIXME: could ramp for different volumes for Vs
      item.type = "M"
      item.ms = time2
      item.lyric = pho[i][0]
      diphthong_glide_ends[int (pho[i][-2])] = get_total_ms (items)
      items.append (item)
  if i + 1 < len (pho):
    P1 = pho[i][0]
    if is_diphthong (P1):
      P1 = diphthong_split (P1)[1]
    if is_v (P1):
      P1 = P1[0][0]

    P2 = pho[i + 1][0]
    if is_diphthong (P2):
      P2 = diphthong_split (P2)[0]
    if is_v (P2):
      P2 = P2[0][0]
    if is_non_released (P2):
      P2 = P2[0][0]

    print ("D", P1 + P2, file=sys.stderr)
    pho_entry = pho[i][-1]
    next_pho_entry = pho[i + 1][-1]

    possible_matches = [hiatus_matches[i]] if i in hiatus_matches else lookup_diphone_entry (P1, P2, pho[i][-1])
    if possible_matches:
      m = random.choice (possible_matches)
      mseg = m[0]
      vnorm = m[1]
      m = m[2:]
      item = Item()
      item.sources[0].segment = mseg
      item.lyric = P1 + P2
      item.type = "D"
      item.ms = (float (pho[i][1]) + float (pho[i + 1][1])) / 2
      item.ms += hiatus_extensions.get (i, 0)
      pos1, pos2 = diphone_bounds (P1, P2, m)
      item.sources[0].pos1 = pos1
      item.sources[0].pos2 = pos2
      item.sources[0].volume_factor = vnorm
      if P1 != "_" and P2 != "_":
        # At this boundary the next diphone begins, including the burst
        # for plosives. Keep rest changes at their original silent midpoint.
        pitch_boundaries[next_pho_entry.freq_span_index] = PitchBoundary (
          time_ms=get_total_ms (items) + item.ms,
          plosive=phone_class (P2) == "p",
          ramp_ms=item.ms if i in hiatus_extensions else None)
      if i + 1 in syllable_nuclei:
        # The vowel segment starts after the incoming consonant-vowel
        # diphone, not at the recording marker inside that diphone.
        sfz_nucleus_starts[syllable_nuclei[i + 1]] = get_total_ms (items) + item.ms
      if pho[i][-2] != pho[i + 1][-2]:
        syl_entry_is_present = any (x[0] == int (pho[i + 1][-2]) for x in pho_entry.syl_entries)
        if not syl_entry_is_present:
          pho_entry.syl_entries.append ((int (pho[i + 1][-2]), item.ms + get_total_ms (items)))
          # Plosives start at full volume after the incoming diphone.
          # Other onsets start their attack halfway through it.
          if phone_class (P2) == "p":
            sfz_plosive_onsets.add (int (pho[i + 1][-2]))
            # The incoming diphone ends inside the closure, before the
            # next segment's burst. Switch volume midway through its
            # recorded closure portion, where the change is inaudible.
            closure_frac = max (0, min (1, (m[1][0] - pos1) / (pos2 - pos1)))
            volume_closure_times[int (pho[i + 1][-2])] = get_total_ms (items) + item.ms * (closure_frac + 1) / 2
          else:
            sfz_attack_starts[int (pho[i + 1][-2])] = get_total_ms (items) + item.ms / 2

      items.append (item)

if errors:
  for e in sorted (set (errors)):
    print (e, file=sys.stderr)
  sys.exit (1)

time_stretch = 1
total_ms = 0
for item in items:
  if item.ms > 0:
    compression = (item.sources[0].pos2 - item.sources[0].pos1) * 1000 / item.ms
  else:
    compression = 1
  print ("ITEM: %-5s %-5s %7.2f %7.2f %7.2f" % (item.type, item.lyric, item.ms, compression, item.sources[0].volume_factor), file=sys.stderr)
  if item.ms > 0:
    item.node_name = "item_%d" % len (synlist)
    synlist.append (item)
    if args.debug:
      debug_items.append ({"start_ms": total_ms * time_stretch,
                           "end_ms": (total_ms + item.ms) * time_stretch,
                           "label": item.lyric, "type": item.type})
    print ("%f\t%f\t%s" % (item.sources[0].pos1, item.sources[0].pos2, "trace_" + item.lyric), file=trace_file)
    print ("%f\t%f\t%s" % (total_ms / 1000 * time_stretch, (total_ms + item.ms) / 1000 * time_stretch, "I" + item.lyric), file=item_file)
  total_ms += item.ms
print ("TOTAL_MS:", total_ms, file=sys.stderr)

@dataclass
class VolumePoint:
  time_ms: float
  midi_volume: float
  step_time_ms: float | None = None

def smooth_volume_jumps (points: list[VolumePoint]) -> list[VolumePoint]:
  result: list[VolumePoint] = []
  i = 0
  while i < len (points):
    before = points[i]
    after = before
    i += 1
    while i < len (points) and abs (points[i].time_ms - before.time_ms) < 1e-7:
      after = points[i]
      i += 1
    if before.midi_volume != after.midi_volume and after.step_time_ms is not None:
      step_ms = max (result[-1].time_ms if result else 0, after.step_time_ms)
      result.append (VolumePoint (time_ms=step_ms, midi_volume=before.midi_volume))
      result.append (VolumePoint (time_ms=step_ms, midi_volume=after.midi_volume))
    elif before.midi_volume != after.midi_volume:
      # Preserve the preceding curve up to the attack. Never extend a
      # ramp past the preceding control point (or before time zero).
      previous = result[-1] if result else VolumePoint (time_ms=0, midi_volume=before.midi_volume)
      start_ms = max (previous.time_ms, before.time_ms - 100)
      if start_ms < before.time_ms:
        frac = (start_ms - previous.time_ms) / (before.time_ms - previous.time_ms)
        start_volume = previous.midi_volume + frac * (before.midi_volume - previous.midi_volume)
        if not result or start_ms > previous.time_ms:
          result.append (VolumePoint (time_ms=start_ms, midi_volume=start_volume))
    result.append (VolumePoint (time_ms=before.time_ms, midi_volume=after.midi_volume))
  return result

def build_volume_envelope() -> list[VolumePoint]:
  syl_list = []
  for p in pho:
    syl_list += p[-1].syl_entries

  volume_envelope: list[VolumePoint] = []
  for i in range (len (syl_list) - 1):
    if syl_list[i][0] + 1 == syl_list[i + 1][0] and syl_list[i][0] in dynamic_dict:
      for syl_pt in dynamic_dict[syl_list[i][0]]:
        frac = syl_pt[0] / 100
        volume_envelope.append (VolumePoint (
          time_ms=syl_list[i][1] * (1 - frac) + syl_list[i + 1][1] * frac,
          midi_volume=syl_pt[1],
          step_time_ms=volume_closure_times.get (syl_list[i][0]) if frac == 0 else None))

  return smooth_volume_jumps (volume_envelope)

volume_envelope = build_volume_envelope()

@dataclass
class SfzEnvelope:
  start_ms: float
  end_ms: float
  peak_ms: float
  decay_start_ms: float
  peak_factor: float = 5

def build_sfz_envelope() -> list[SfzEnvelope]:
  syl_list = []
  for p in pho:
    syl_list += p[-1].syl_entries

  sfz_envelope: list[SfzEnvelope] = []
  for i in range (len (syl_list) - 1):
    if syl_list[i][0] + 1 == syl_list[i + 1][0] and syl_list[i][0] in sfz_dict:
      peak_ms = syl_list[i][1]
      start_ms = peak_ms
      if syl_list[i][0] not in sfz_plosive_onsets:
        # Keep the peak at the end of the first onset segment, but start
        # halfway through its incoming diphone when one is available.
        segment_end_ms = 0
        for item in synlist:
          segment_end_ms += item.ms
          if segment_end_ms > start_ms:
            peak_ms = min (segment_end_ms, syl_list[i + 1][1])
            break
        start_ms = sfz_attack_starts.get (syl_list[i][0], start_ms)
      end_ms = syl_list[i + 1][1]
      decay_start_ms = min (end_ms, sfz_nucleus_starts.get (syl_list[i][0], peak_ms))
      peak_ms = min (peak_ms, decay_start_ms)
      if sfz_envelope:
        previous = sfz_envelope[-1]
        previous_decay_end_ms = min (previous.end_ms, previous.decay_start_ms + 500)
        # The previous envelope takes precedence during its decay. Start
        # the next attack at base volume when that decay has finished,
        # rather than exposing an already partly elapsed attack.
        start_ms = max (start_ms, previous_decay_end_ms)
      sfz_envelope.append (SfzEnvelope (start_ms=start_ms,
                                       end_ms=end_ms,
                                       peak_ms=peak_ms,
                                       decay_start_ms=decay_start_ms,
                                       peak_factor=sfz_dict[syl_list[i][0]]))

  return sfz_envelope

sfz_envelope = build_sfz_envelope()

@dataclass
class AccentEnvelope:
  start_ms: float
  peak_ms: float
  end_ms: float
  silent_start: bool

def build_accent_envelope():
  syl_list = []
  for p in pho:
    syl_list += p[-1].syl_entries

  # Only the interior of a rest insertion is silent: its edges can still
  # contain sound from the 50 ms synthesis crossfades.
  silent_rests = []
  elapsed = 0
  for item_index, item in enumerate (synlist):
    if item.lyric == "_" and item.ms > 100:
      onset_limit = elapsed + item.ms
      if item_index + 1 < len (synlist):
        following = synlist[item_index + 1]
        if following.type == "D" and following.lyric.startswith ("_"):
          onset_limit += following.ms
      silent_rests.append ((elapsed + 50, elapsed + item.ms - 50, onset_limit))
    elapsed += item.ms

  accent_envelope = []
  for i in range (len (syl_list) - 1):
    if syl_list[i][0] + 1 == syl_list[i + 1][0] and syl_list[i][0] in accent_dict:
      syllable, onset_ms = syl_list[i]
      # Merged melisma vowels retain their syllable boundary in syl_entries,
      # even though they no longer have a separate incoming diphone.
      peak_ms = sfz_nucleus_starts.get (syllable, onset_ms)
      end_ms = min (peak_ms + 500, syl_list[i + 1][1])
      if end_ms <= peak_ms:
        continue
      start_ms = max (0, min (peak_ms - 50, sfz_attack_starts.get (syllable, onset_ms)))
      silent_start = False
      closure_ms = volume_closure_times.get (syllable)
      if closure_ms is not None and closure_ms <= peak_ms:
        start_ms = closure_ms
        silent_start = True
      else:
        for rest_start, rest_end, onset_limit in silent_rests:
          if rest_start <= onset_ms <= onset_limit:
            start_ms = (rest_start + rest_end) / 2
            silent_start = True
            break
      accent_envelope.append (AccentEnvelope (start_ms=start_ms, peak_ms=peak_ms,
                                             end_ms=end_ms, silent_start=silent_start))

  return accent_envelope

accent_envelope = build_accent_envelope()

def find_accent (ms):
  gain = 0
  for ae in accent_envelope:
    if ae.start_ms <= ms < ae.peak_ms:
      if ae.silent_start:
        value = 12
      else:
        frac = (ms - ae.start_ms) / (ae.peak_ms - ae.start_ms)
        value = 6 * (1 - cos (pi * frac))
      gain = max (gain, value)
    elif ae.peak_ms <= ms < ae.end_ms:
      frac = (ms - ae.peak_ms) / (ae.end_ms - ae.peak_ms)
      gain = max (gain, 6 * (1 + cos (pi * frac)))
  # Taking the maximum preserves continuity where a new attack overlaps
  # the previous decay, while still reaching full gain at every nucleus.
  return gain

def find_sfz_factor (ms: float, midi_volume: float) -> float:
  def ramp (start: float, stop: float, frac: float) -> float:
    return start * (1 - frac) + stop * frac
  for sfz in sfz_envelope:
    sfz_factor = sfz.peak_factor
    attack_ms = sfz.peak_ms - sfz.start_ms
    decay_ms = min (500, sfz.end_ms - sfz.decay_start_ms)
    if attack_ms > 0 and sfz.start_ms <= ms < sfz.peak_ms:
      frac = (ms - sfz.start_ms) / attack_ms
      return ramp (1, sfz_factor, frac)
    if sfz.peak_ms <= ms < sfz.decay_start_ms:
      return sfz_factor
    if decay_ms > 0 and sfz.decay_start_ms <= ms <= sfz.decay_start_ms + decay_ms:
      frac = (ms - sfz.decay_start_ms) / decay_ms
      # Cosine decay has a flat slope at both the peak and base volume.
      return 1 + (sfz_factor - 1) * (cos (pi * frac) + 1) / 2
  return 1

def find_volume_midi (ms: float) -> float:
  for i in range (len (volume_envelope) - 1):
    start = volume_envelope[i]
    end = volume_envelope[i + 1]

    if start.time_ms <= ms < end.time_ms:
      if start.time_ms == end.time_ms:
        return end.midi_volume
      else:
        frac = (ms - start.time_ms) / (end.time_ms - start.time_ms)
        return start.midi_volume + frac * (end.midi_volume - start.midi_volume)
  if ms < volume_envelope[0].time_ms:
    return volume_envelope[0].midi_volume
  else:
    return volume_envelope[-1].midi_volume

@dataclass
class Glissando:
  start_ms: float
  end_ms: float
  target_ms: float
  from_hz: float
  to_hz: float

def build_glissandos (links, nuclei, synthesis_nuclei, closing_times):
  glissandos = []
  for source, target in links:
    if source not in nuclei or target not in nuclei:
      raise ValueError ("glissando endpoint has no nucleus: %d -> %d" % (source, target))
    start_ms, from_hz = nuclei[source]
    target_ms, to_hz = nuclei[target]
    start_ms = synthesis_nuclei.get (source, start_ms)
    target_ms = synthesis_nuclei.get (target, target_ms)
    closing_ms = closing_times.get (source, target_ms)
    end_ms = min (target_ms, closing_ms) if closing_ms > start_ms else target_ms
    if end_ms <= start_ms:
      raise ValueError ("glissando has no time to change pitch: %d -> %d" % (source, target))
    glissandos.append (Glissando (start_ms, end_ms, target_ms, from_hz, to_hz))
  return glissandos

glissandos = build_glissandos (glissando_links, glissando_nuclei, sfz_nucleus_starts, diphthong_glide_ends)

def find_glissando_freq (ms):
  for glide in glissandos:
    if glide.start_ms <= ms <= glide.target_ms:
      start_beat = musical_time (glide.start_ms)
      end_beat = musical_time (glide.end_ms)
      frac = min (1, (musical_time (ms) - start_beat) / (end_beat - start_beat))
      # Equal distances in semitones, rather than equal distances in Hz.
      return glide.from_hz * (glide.to_hz / glide.from_hz) ** frac
  return None

def musical_time (ms):
  for (t0, b0), (t1, b1) in zip (tempo_points, tempo_points[1:]):
    if ms <= t1 and t1 > t0:
      return b0 + (b1 - b0) * (ms - t0) / (t1 - t0)
  t0, b0 = tempo_points[-2]
  t1, b1 = tempo_points[-1]
  return b1 + (b1 - b0) * (ms - t1) / (t1 - t0)

def build_frequency_transitions() -> list[FrequencyTransition]:
  transitions: list[FrequencyTransition] = []
  elapsed = 0
  previous_hz = m_freqs[0].frequency_hz
  for index, span in enumerate (m_freqs):
    if span.frequency_hz != previous_hz:
      boundary = pitch_boundaries.get (index, PitchBoundary (time_ms=elapsed, plosive=False))
      # Hiatus ramps fill the vowel transition. Other boundaries retain
      # short ramps, limited by the preceding span; plosives change instantly.
      ramp_ms = 0 if boundary.plosive else min (40, m_freqs[index - 1].duration_ms / 2)
      if boundary.ramp_ms is not None:
        ramp_ms = boundary.ramp_ms
      transitions.append (FrequencyTransition (
        start_ms=boundary.time_ms - ramp_ms,
        end_ms=boundary.time_ms,
        from_hz=previous_hz,
        to_hz=span.frequency_hz))
    previous_hz = span.frequency_hz
    elapsed += span.duration_ms
  return transitions

frequency_transitions = build_frequency_transitions()

def find_freq (ms: float) -> float:
  glissando_hz = find_glissando_freq (ms)
  if glissando_hz is not None:
    return glissando_hz
  frequency_hz = m_freqs[0].frequency_hz
  for transition in frequency_transitions:
    if ms < transition.start_ms:
      return frequency_hz
    if ms < transition.end_ms:
      frac = (ms - transition.start_ms) / (transition.end_ms - transition.start_ms)
      return transition.from_hz + frac * (transition.to_hz - transition.from_hz)
    frequency_hz = transition.to_hz
  return frequency_hz

def find_synlist_pos (ms):
  elapsed = 0
  for i in range (len (synlist)):
    item = synlist[i]
    duration = item.ms
    if ms < elapsed + duration:
      if i > 0:
        last_item = synlist[i - 1]
      else:
        last_item = None
      if i < len (synlist) - 1:
        next_item = synlist[i + 1]
      else:
        next_item = None
      return ms - elapsed, item, last_item, next_item
    elapsed += duration
  return None, None, None, None

segment_number = 0
for segment in lines_dict:
  print ("load \"voice/" + os.getenv ("VOICE") + "/" + segment + ".sm\"")
  lines_dict[segment].number = segment_number
  segment_number += 1

def fade_time (x):
  if x in [ 'g', 'b', 'd', 't', 'p', 'k', '?' ]:
    return 0
  if x in [ 'n', 'm', 'l', 's', 'Z', 'S', 'f', 'v', 'r', 'h', 'N', 'z', 'j', 'C', 'x' ]:
    return 25
  if is_v (x):
    return 50
  raise RuntimeError ("missing fade time %s" % x)

def is_insertion (item):
  if item.type == "M" and not is_diphthong (item.lyric):
    return True
  return False

def source_to_pos (node_name, source, item, pos_ms, volume_factor):
  if is_insertion (item) and item.lyric != "_":
    # TODO: could start at random point in time
    # ping pong loop for the insertion
    loop_len_ms = int ((source.pos2 - source.pos1) * 1000)
    assert (loop_len_ms > 0)
    ping_pong_len_ms = loop_len_ms * 2
    ping_pong_pos_ms = int (pos_ms) % ping_pong_len_ms
    if ping_pong_pos_ms < loop_len_ms:
      # ping part of the ping-pong loop (forward)
      ct = source.pos1 + ping_pong_pos_ms / 1000
    else:
      # pong part of the ping-pong loop (backward)
      ct = source.pos2 - (ping_pong_pos_ms - loop_len_ms) / 1000
  else:
    frac = pos_ms / item.ms
    ct = source.pos1 * (1 - frac) + source.pos2 * frac
  print ("seek", node_name, lines_dict[source.segment].number, time_to_pos (source.segment, ct), source.volume_factor * volume_factor)

def sources_to_node (item, pos_ms, volume_factor, indices, weight):
  if not 0 <= weight <= 1:
    raise ValueError ("source morphing must be between 0 and 1")
  source_names = []
  for index in indices:
    name = "%s_source_%d" % (item.node_name, index)
    source_to_pos (name, item.sources[index], item, pos_ms, volume_factor)
    source_names.append (name)
  if len (source_names) == 1:
    return source_names[0]
  name = "%s_pair_%d_%d" % (item.node_name, *indices)
  print ("morph", name, *source_names, weight)
  return name

def item_to_pos (item, pos_ms, volume_factor, note=None, dynamic=80):
  if item.source_layers:
    if note is None:
      raise ValueError ("pitched insertions require the current note")
    levels = sorted (item.source_layers)
    selected, dynamic_weight = bracket_indices (levels, dynamic)
    nodes = []
    for index in selected:
      indices, weight = insertion_sources (item, note, levels[index])
      nodes.append (sources_to_node (item, pos_ms, volume_factor, indices, weight))
    if len (nodes) == 1:
      return nodes[0]
    # Pitch grids can differ between layers. Name the dynamic blend for its
    # actual pitch nodes so every graph edge stays immutable.
    name = "%s_dynamic_%s__%s" % (item.node_name, *nodes)
    print ("morph", name, *nodes, dynamic_weight)
    return name
  if len (item.sources) not in (1, 2):
    raise ValueError ("synthesis items require one or two sources")
  return sources_to_node (item, pos_ms, volume_factor, list (range (len (item.sources))), item.source_morphing)

def transition_to_output (left, left_ms, right, right_ms, weight, volume_factor, note=None, dynamic=80):
  left_node = item_to_pos (left, left_ms, volume_factor, note, dynamic)
  right_node = item_to_pos (right, right_ms, volume_factor, note, dynamic)
  # Pair changes also need a distinct transition node, not rewired edges.
  name = "transition_%s__%s" % (left_node, right_node)
  print ("morph", name, left_node, right_node, weight)
  print ("output", name)


def use_direct_pitch (ms, next_ms):
  if find_glissando_freq (ms) is not None or find_glissando_freq (next_ms) is not None:
    return True
  # Include blocks crossing either endpoint, which can lie between samples.
  # The renderer must follow this timed ramp without its extra 80 ms smoother.
  return any (boundary.ramp_ms is not None and boundary.ramp_ms > 0
              and ms <= boundary.time_ms
              and next_ms >= boundary.time_ms - boundary.ramp_ms
              for boundary in pitch_boundaries.values())

ms = 0
while True:
  pos_ms, item, last_item, next_item = find_synlist_pos (ms)
  if pos_ms is None:
    break

  high_shelf_gain = find_accent (ms)
  print ("high-shelf-gain ", high_shelf_gain)

  freq = find_freq (ms)
  note = freq_to_note (freq)
  next_ms = ms + 1 / time_stretch
  if use_direct_pitch (ms, next_ms):
    # Interpolate over this 1 ms block; the normal 80 ms smoother would lag
    # behind every sample and miss the destination nucleus.
    print ("freq-glissando", find_freq (next_ms))
  else:
    print ("freq", freq)

  volume_midi = find_volume_midi (ms)
  sfz_factor = find_sfz_factor (ms, volume_midi)
  volume_factor = (volume_midi / 127) * (volume_midi / 127) * sfz_factor
  if args.debug:
    debug_samples.append ([ms * time_stretch, volume_factor, sfz_factor, volume_midi, freq, high_shelf_gain])

  done = False
  if is_insertion (item):
    fade_in = 50
    fade_out = 50
  else:
    # TODO:
    # - is vowel handling reasonable?
    # - diphthong should not use lyric[1]
    fade_in = min (fade_time (item.lyric[0]), item.ms / 2)
    fade_out = min (fade_time (item.lyric[1]), item.ms / 2)

  if last_item and pos_ms < fade_in:
    # morph from last item into this item
    morphing = 0.5 + pos_ms / fade_in / 2
    transition_to_output (last_item, last_item.ms + pos_ms, item, pos_ms, morphing, volume_factor, note, volume_midi)
    done = True
  if next_item and item.ms - pos_ms < fade_out:
    # morph from this item into next item
    morphing = 0.5 - (item.ms - pos_ms) / fade_out / 2
    transition_to_output (item, pos_ms, next_item, pos_ms - item.ms, morphing, volume_factor, note, volume_midi)
    done = True

  if not done:
    node_name = item_to_pos (item, pos_ms, volume_factor, note, volume_midi)
    print ("output", node_name)

  frac = pos_ms / item.ms
  ct = item.sources[0].pos1 * (1 - frac) + item.sources[0].pos2 * frac
  print ("label \"%s:%.3f\"" % (item.lyric, ct))
  print ("process 48")

  ms += 1 / time_stretch

if args.debug:
  with open (args.debug, "w") as debug_file:
    json.dump ({"version": 1, "items": debug_items,
                "columns": ["time_ms", "volume", "sfz", "volume_midi", "freq", "high_shelf_gain"],
                "curves": {"volume": {"label": "Volume factor", "unit": "factor"},
                           "sfz": {"label": "SFZ factor", "unit": "factor"},
                           "volume_midi": {"label": "MIDI volume", "unit": "MIDI"},
                           "freq": {"label": "Frequency", "unit": "Hz"},
                           "high_shelf_gain": {"label": "High-shelf gain (accents)", "unit": "dB"}},
                "samples": debug_samples}, debug_file)
    debug_file.write ("\n")
