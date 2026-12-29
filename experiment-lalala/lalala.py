#!/usr/bin/env python3
"""lalala.musicxml: C major scale (naturals), MIDI 52..84, one "la:" per note, 60 bpm quarters."""
NAMES = {0: "C", 2: "D", 4: "E", 5: "F", 7: "G", 9: "A", 11: "B"}
notes = [n for n in range (52, 85) if n % 12 in NAMES]
out = ['<?xml version="1.0" encoding="UTF-8"?>', '<score-partwise version="4.0"><part-list><score-part id="P1">'
       '<part-name>Voice</part-name></score-part></part-list><part id="P1">']
for m in range (0, len (notes), 4):
  out.append (f'<measure number="{m // 4 + 1}">')
  if m == 0:
    out.append ('<attributes><divisions>1</divisions><key><fifths>0</fifths></key><time><beats>4</beats><beat-type>4</beat-type></time>'
                '<clef><sign>G</sign><line>2</line></clef></attributes><direction><sound tempo="60"/></direction>')
  for n in notes[m:m + 4]:
    out.append (f'<note><pitch><step>{NAMES[n % 12]}</step><octave>{n // 12 - 1}</octave></pitch><duration>1</duration>'
                '<voice>1</voice><type>quarter</type><lyric number="1"><syllabic>single</syllabic><text>la:</text></lyric></note>')
  out.append ('</measure>')
out.append ('<measure number="99"><note><rest/><duration>4</duration><voice>1</voice><type>whole</type></note></measure></part></score-partwise>')
open ("lalala.musicxml", "w").write ("\n".join (out) + "\n")
print (len (notes), notes)
