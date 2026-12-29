# Plan: Behandlung hoher stimmhafter Konsonanten übernehmen

Stand 2026-12-29, bezogen auf Commit cc2fce3. Für den Agenten oder Menschen, der die Ergebnisse der Experimente in die
normale Pipeline (`xml-to-pho.py`, `phomorphdi.py`, `src/smscript.cc`) einbaut. Verfahren, Zahlen und Verlauf stehen in
[experiment-konsonanten/README.md](experiment-konsonanten/README.md) und [experiment-lalala/README.md](experiment-lalala/README.md);
bitte zuerst lesen. **[gehört]**, **[gemessen]** und **[vermutet]** sind dort erklärt.

## Was übernommen wird

| Laut | Vorgabe | Übernahme |
|---|---|---|
| n, z, v | festgelegt [gehört] | genau diese Parameter, nicht nachbessern |
| l | Version 9 als Basis gewählt [gehört], Version 10 ohne Urteil | Schritt 6, vorher Hörvergleich |
| m | ungelöst | nur als abschaltbarer Platzhalter, Schritt 5 |
| Hüllkurven (True-Envelope, CheapTrick) | keine Entscheidung | nicht übernehmen |
| Näselformant (`vokoid-nasal`) | verworfen [gehört] | nicht übernehmen |

Regeln für die Arbeit:

- Klang beurteilen Stefan (Programmierer) und Sven (Komponist, Phonetiker). Messwerte ersetzen ihr Urteil nicht.
- Parameter von n, z und v nur ändern, wenn einer der beiden das möchte.
- Unterhalb der Schwelle darf sich nichts ändern: gleiche Eingabe und gleicher Seed müssen dasselbe Skript ergeben.

## Schritte

### 0. Ausgangslage herstellen
- `voice/claudia` mit `claudia_*_split.{sm,volume,retune,txt}` bereitstellen (nicht in Git). Mit `experiment-konsonanten/referenz/dateien.sha1` prüfen;
  die `.flac`-Zeilen darin sind nur nötig, wenn Modelle neu erzeugt werden.
- Experimente nachrechnen (Anleitung in den READMEs) und mit `referenz/skripte.sha1` vergleichen.
- **Fertig, wenn** die Prüfsummen stimmen. Am 2026-12-29 stimmten alle 15; `run.py` bis `run5.py` und die Lalala-Läufe dauerten zusammen etwa 3 Minuten.
- Weichen Labels oder Modelle ab, geht es trotzdem weiter, dann aber neu gegen `unbehandelt` messen, denn die Sollwerte gelten nur für dieselben Aufnahmen.

### 1. `smscript`: Befehle einbauen
- `vokoid`, `vokoid-noise` und `vokoid-dark` aus `experiment-konsonanten/patch-smscript.py` nach `src/smscript.cc` übernehmen, ohne `vokoid-nasal` und `VOKOID_DUMP`.
- Fester Seed als Option übernehmen (im Experiment `VOKOID_SEED`), nötig für Tests und Hörvergleiche.
- Die Befehle gelten bis zum nächsten gleichen Befehl. Am Ende eines behandelten Bereichs also ausdrücklich zurücksetzen.
- Tests in `tests/test_smscript.cc`: ohne Befehle unveränderter Block, Grundton trifft Vokal minus dip, Obertongrenze, Rauschen über/unter 3 kHz. Befehle im README unter „Synthesis graph“ beschreiben.
- **Fertig, wenn** `make -C src check` läuft und das neue `smscript` für die Skripte aus Schritt 0 mit gleichem Seed dasselbe WAV liefert wie `smscript-vokoid`.

### 2. `phomorphdi.py`: Steuerkurven erzeugen
- Die Rechnung aus `treated()` in `run4.py` übernehmen, Parameter als Tabelle je Laut.
- Konsonantengrenzen nicht wie im Experiment aus `items.txt`/`trace.txt` zurückrechnen: Die Labelgrenze `m[1][0]` ist beim Erzeugen des Diphons bekannt, dort in Liedzeit merken.
- Das Experiment nimmt an, was in echten Liedern nicht gilt. Zu verallgemeinern:
  - **Referenzvokal:** fest a/i/u auf 74. Künftig der Nachbarvokal, über `make_insertion`. Verschiedene Vokale links und rechts brauchen eine Überblendung; `vokoid` kennt nur einen Knoten, ein vorgeschalteter `morph`-Knoten ist im Experiment-Code nicht erlaubt („needs a seek node“).
  - **Referenzpegel:** fest mf. Künftig dem `volume_factor` des Blocks folgen, sonst sind die Konsonanten bei p zu laut und bei f zu leise.
  - **Zeit:** alle Längen sind feste ms bei 60 bpm. Bei kurzen Noten können sich Bereiche zweier Konsonanten überlappen; das Experiment nimmt den nächstgelegenen.
  - **Tonhöhe:** `amount` richtet sich nach der Note nach dem Konsonanten. Bei Sprüngen von tief nach hoch und umgekehrt prüfen.
- Nicht untersuchte Fälle (nach Pause, Wortende, Konsonantengruppen, silbische Konsonanten) zunächst unbehandelt lassen.
- **Fertig, wenn** alle Lieder in `testxml/` ohne Noten über MIDI 72 ein byte-gleiches Skript ergeben und `make check` läuft.

### 3. n und m um 40 ms verlängern
- Im Experiment geschah das für alle Noten in der `.pho`-Datei (Konsonant +40 ms, Vokal davor -40 ms). In der Pipeline mit `amount` gewichten, damit tiefe Noten gleich bleiben.
- Bei kurzen Vokalen begrenzen, damit `validate_durations` nicht anschlägt.
- Offen ist der Ort: `xml-to-pho.py` (Dauern entstehen dort) oder `phomorphdi.py`. Empfehlung: `phomorphdi.py`, weil die Regeltabelle dort liegt.

### 4. n, z, v abnehmen
- Lied des Experiments (74, 77 bis 84 mit a, i, u) durch die neue Pipeline rechnen und mit `tracks.py` messen. Dafür die Ausgabe wie in `run4.py` als `.npy` schneiden und mit `GAIN` verstärken.
- **Messziel** gegen `referenz/messwerte.txt`: H1, OT und hi im Mittel auf 0,2 dB, einzeln auf 1 dB; das Rauschen unter 500 Hz (lo) streut bis 4 dB. So groß war die Streuung beim Nachrechnen ohne festen Seed.
  Weil Schritt 2 Referenzvokal und Pegel verallgemeinert, kann es mehr sein; dann die Ursache benennen, nicht die Parameter verbiegen.
- **Hörtest n:** die Neufassung mit etwa drei Seeds gegen die gehörte Aufnahme (Fundstellen im README des Experiments). Grund: Ein neu gerechnetes n mit gleicher Eingabe klang schon einmal schlechter. Klingen die Seeds verschieden gut, ist die Zufallsphase das Problem und gehört eigens gelöst.
- **Hörtest Übergangsbereich:** 72 bis 77 chromatisch. Diese Rampe hat noch niemand gehört.
- **Hörtest Lied:** mindestens ein echtes Lied mit hohen Noten, verschiedenen Vokalen und Dynamik.
- **Fertig, wenn** Stefan oder Sven zugestimmt hat.

### 5. m
- Platzhalter (Runde 4, Stufe 1) in die Tabelle aufnehmen, als ungelöst kommentieren und einzeln abschaltbar machen.
- Vor der Release Stefan fragen: Platzhalter oder unbehandelt? Unbehandelt bleibt der Rauschstoß an den Rändern. Der Platzhalter wurde von Claude gewählt.
- Nicht weiter an Parametern drehen. Fünf Runden haben das m nicht gelöst, der nächste Versuch braucht neue Aufnahmen, siehe unten.

### 6. l
- Version 9 arbeitet anders als `vokoid`: Sie morpht im Graphen samt Rauschen und regelt den Gesamtpegel statt des Grundtons. Die Werte sind je Ton von Hand gesetzt, 80, 82 und alles über 84 fehlen.
- Zuerst Version 10 und ein geglättetes H→C (84) anhören lassen; beides ist offen.
- Dann zwei Wege vergleichen lassen:
  1. Version 9 mit einer stetigen Tonhöhenkurve in `phomorphdi.py` nachbauen.
  2. `vokoid` auch für l, Startwerte morph 0.8, dip 5, limit 3, vor i morph 0.6 (Regel „l“ in `run.py`). Gerechnet und gemessen, aber nie angehört.
- Empfehlung: Weg 2, falls er nicht schlechter klingt, denn dann gibt es nur ein Verfahren. Sollwerte für Version 9: `experiment-lalala/referenz/messwerte-l.txt`.
- **Fertig, wenn** Stefan eine Fassung gewählt hat.

### 7. Release
- README ergänzen, Experimentordner können bleiben.
- Die Stimme muss mit: Die 1162 `claudia_*_split`-Modelle sind weder in Git noch mit Hash in `items.sh`/`insertions_*.sh` eingetragen. `gen-wavs.sh` lädt sie nicht herunter (siehe `TODO`, „voice upload / download“).

## Später, nicht Teil der Übernahme

- **Neues Material von Claudia für das m** (Stefan/Sven überlegen noch). Vorschlag von Claude: 77, 79, 81, 84 und 74 als Anschluss; ama, ana, ala, asa, awa, auch mit i und u, je drei- bis viermal; „mana“/„nama“; lang gehaltenes m und n; natürlich gesungen, einige überdeutliche Takes.
  Zuerst mit `partials.py` messen, was m und n in echter hoher Lage trennt. Sind sie dort auch für Hörer kaum zu unterscheiden, liegt es an der Tonhöhe und nicht an der Synthese.
- **Ursachen statt Symptome** [vermutet]: Rauschstoß an Konsonantenrändern und Zischen in Teiltönen entstehen schon bei der Analyse. Eine Korrektur in `mkplan` oder im SpectMorph-Encoder könnte `vokoid-noise` und `hiss` überflüssig machen, ändert aber den abgenommenen Klang.
- Weitere stimmhafte Laute: j, r, N, Z, b, d, g.
