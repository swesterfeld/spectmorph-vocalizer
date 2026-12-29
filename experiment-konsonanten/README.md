# Experiment: stimmhafte Konsonanten ab MIDI 77 (2026-12-29)

Frage (Sven): Wie behandelt man stimmhafte Konsonanten in großer Höhe, damit sie nicht stören? Eine Opernsängerin
soll nicht simuliert werden. Der Plan zur Übernahme steht in [PLAN-HOHE-KONSONANTEN.md](../PLAN-HOHE-KONSONANTEN.md).

Kennzeichnung: **[gehört]** Urteil von Stefan/Sven, **[gemessen]** nur Messwert, **[vermutet]** nicht belegt.

## Stand

| Laut | Fassung | Status |
|---|---|---|
| n | Runde 3, Stärke 2 (`run3.py`, `v3-2`) | **festgelegt** [gehört], nichts mehr ändern |
| z (stimmhaftes s) | Runde 4, Stufe 2 (`run4.py`, `v4-2`) | **festgelegt** [gehört] |
| v (w) | Runde 4, Stufe 2 (`run4.py`, `v4-2`) | **festgelegt** [gehört] |
| m | Runde 4, Stufe 1 (`run4.py`, `v4-1`) | **ungelöst**, bewusst so stehen gelassen. Platzhalter, von Claude gewählt, nicht von Stefan oder Sven |
| l | siehe [experiment-lalala](../experiment-lalala/README.md) | anderes Verfahren, eigener Stand |

Parameter (Bedeutung im nächsten Abschnitt; `RULES` in den Skripten):

| | morph | edge | dip | limit | hiss | cut | dark | Dauer |
|---|---|---|---|---|---|---|---|---|
| n | 0 | 0 | 10 dB | -10 dB | 0 | - | 0 | +40 ms |
| z | 0.8 | 0.6 | 8 dB | 6 dB | 0.5 | -2.5 dB | 0 | - |
| v | 0.8 | 0.6 | 12 dB | 6 dB | 0.5 | -0.5 dB | 0 | - |
| m (Platzhalter) | 0 | 0 | 11 dB | -14 dB | 0 | - | 8 dB | +40 ms |

## Verfahren

`patch-smscript.py` erzeugt aus `src/smscript.cc` (Stand cc2fce3) `smscript-vokoid.cc` mit zusätzlichen Befehlen. Sie
wirken auf den fertigen Ausgabeblock und brauchen einen `seek`-Knoten mit einem gehaltenen Vokal als Referenz (`ref`).

    vokoid ref <morph> <level> <dip dB> <limit dB> <hiss>
    vokoid-noise <gewicht> <cap dB> <hiss dB>
    vokoid-dark <dB>
    vokoid-nasal <Hz> <dB> <Bandbreite>          nur Runde 5, verworfen

- **morph:** Teiltöne zum Vokal morphen, das Rauschen des Konsonanten bleibt.
- **level, dip:** Der Grundton wird mit Gewicht `level` auf „Grundton des Vokals minus dip“ geführt.
- **limit:** Obertöne höchstens `limit` dB stärker (relativ zum Grundton) als im Vokal; negativ heißt schwächer.
- **hiss:** Anteil der vom Morph entfernten Teiltonenergie über 3 kHz, der ins Rauschen wandert.
- **vokoid-noise:** Rauschen unter 3 kHz höchstens so stark wie im Vokal (plus cap), darüber Gain `hiss dB`.
- **dark:** Obertöne zusätzlich absenken (labiale Ränder des m).

Die Zeitkurven berechnen `run3.py`/`run4.py` in `treated()`, ein Satz Befehle je Block von 1 ms. `s`, `e` sind
Anfang und Ende des Konsonanten im Lied: die Labelgrenzen in den beiden Diphonen, umgerechnet auf Liedzeit.
`cos(d, L)` = 1 bei d <= 0, fällt als halber Kosinus auf 0 bei d = L. `dist` = Abstand zum Konsonanten, innen 0.

- `amount` = 0 bis MIDI 72, linear auf 1 bei 77. Maßgeblich ist die Note 150 ms nach `e`.
- `near = cos(dist, 100)`, `level = amount * min(2*near, 1)`
- z, v:
  - `morph = amount * near * (edge + (morph-edge) * cos(dist, 25))`
  - Senke: Kosinus von `s-90` bis zur Mitte und von der Mitte bis `e+70`
  - `hiss = 0.5 * amount * cos(dist, 15)`
  - Hiss-Gain: `amount * (cut - 12 * (1 - cos(|t-Mitte|, halbe Länge + 20))) * cos(dist, 50)`
- n, m (kein Morph), mit `a = s+12`, `z = e+12`:
  - Senke fällt über 45 ms bis `a+10`, steigt ab `z-10` über 35 ms
  - `closed = cos(max(a+6-t, t-(z-6)), 12)`, `limit = 1*(1-closed) + limit*closed`: Obertöne schalten schnell
  - m zusätzlich `dark`: 60 ms vor `a` einblenden, 70 ms nach `z` ausblenden
  - Der Konsonant ist 40 ms länger, der Vokal davor 40 ms kürzer. Das passiert in der `.pho`-Datei vor `phomorphdi.py`
- Tiefes Rauschen: für alle vier `vokoid-noise <level> 0 ...`

Referenzvokal: gehaltenes a, i, u (`-mf`) auf 74: `claudia_insertions_74_016` / `_019` / `_028`, im Pingpong,
Gain fest auf 0.5 / Pegel am Vokalanfang * (80/127)^2.

## Verlauf der Runden

1. `run.py`: Morph, Senke, Obertonbegrenzung, Zischen komplett in Rauschen.
   [gehört] Starke Stufe am Anfang aller vier Konsonanten, m kaum erkennbar, n am besten, z fast ohne Stimme, v mit mechanischem Anfangsgeräusch.
2. `run2.py`: Rauschstoß an den Rändern entfernt, Senke beginnt 90 ms früher, halbe Umwandlung des Zischens.
   [gehört] Stufe weg. Vom m ist A am besten, klingt aber wie la/ja; ein oraler Verschluss muss hörbar sein. n zu schwach. z und v brauchen etwas mehr hohes Rauschen.
3. `run3.py`: m, n mit schnell geschalteten Obertönen, ohne Morph, 40 ms länger; Zischen +4 dB.
   [gehört] Stärke 2 besser bei m und n, m könnte auch n sein. Stimmanteil bei z senken, bei v noch stärker.
4. `run4.py`: m mit dunklen labialen Rändern, Stimmanteil von z und v in zwei Stufen gesenkt.
   [gehört] z und v: Stufe 2. m fast zu vokalisch. n sei schlechter als in Runde 3, siehe unten.
5. `run5.py`: m mit Näselformant, A 2,3 kHz dezent, B 2,3 kHz deutlich, C 1,2 kHz.
   [gehört] Kaum ein Unterschied in der Qualität; in `konsonanten-v5-m-a` klingt das m durchgehend wie n. Verworfen.
   Danach Stefan/Sven: „wir lassen das jetzt ungelöst stehen“. Eventuell folgt neues Material von Claudia.

## Befunde

- [gemessen] Unbehandelt sackt der Grundton im Konsonanten um 16 bis 37 dB ab, und die Obertöne sind relativ zum Grundton 6 bis 24 dB stärker als im Vokal (`out/messung.txt`).
- [gemessen] Über 3 kHz steckt bei z rund drei Viertel der Energie in Teiltönen statt im Rauschen, bei v noch mehr. Hochtransponiert wird das Zischen dadurch tonal (`hiss.py`).
- [gemessen] An den Rändern der Konsonanten springt das Rauschen unter 3 kHz für 10 bis 20 ms um 15 bis 30 dB, auch unbehandelt. [vermutet] Reste der auf 440 Hz aufgenommenen Stimme.
- [gemessen] Nach dem Transponieren unterscheiden sich m und n fast nur in Teilton 2 und 3 kurz nach der Lösung, um 4 bis 7 dB (`partials.py`).
- [gemessen] Im m aus Runde 3 liegen die Obertöne im Verschluss 15 bis 40 dB unter dem Grundton, also fast ein Sinus (`nasal.py`).

**Risiko beim n:** Das n aus Runde 4 hatte dieselbe Synthese-Eingabe wie das aus Runde 3, wurde aber als schlechter gehört.
Neu gewürfelt waren nur Phasen und Rauschen, die Abweichungen sind meist 1 bis 2 dB und kurz [gemessen]. Außerdem stand es
neben einem dunkleren m, und in den Paaren war der Vokal davor kürzer geschnitten. Die Ursache ist offen. Bis Runde 4 gab es
keinen festen Seed, die gehörte Fassung lässt sich also nicht bitgenau wiederholen. `VOKOID_SEED` gibt es erst seit Runde 5.

## Nicht untersucht

- Töne zwischen 72 und 77: Die Rampe ist nur eine Annahme. Gesungen wurden 74 als Auftakt (nach einer Pause, daher unbehandelt) und 77 bis 84.
- Konsonanten nach einer Pause oder am Wortende, Konsonantengruppen, verschiedene Vokale links und rechts, andere Vokale als a, i, u.
- Andere Laute: j, r, N, Z, b, d, g.
- Andere Tempi, Dynamik außer mf, Glissando, Melisma, echte Lieder. Andere Stimmen als Claudia.
- Bei v vor i und u gibt es nur ein bis vier Aufnahmen je Übergang.

## Nachrechnen

    make                                       # braucht installiertes SpectMorph (hier 1.0.0-beta2, /usr/local/spectmorph)
    for r in run run2 run3 run4 run5; do ./$r.py WORK OUT; done      # in dieser Reihenfolge, gleiches WORK

Nötig sind `src/mxmlparse` und in `voice/claudia` die Dateien `claudia_*_split.{sm,volume,retune,txt}`. Diese liegen nicht in Git.
Zum Rechnen reichen sie aus, die FLACs braucht man nur, um sie mit `mkplan` neu zu erzeugen.
Geprüft am 2026-12-29: In einem leeren WORK neu gerechnet, ergaben alle Fassungen dieselben Prüfsummen wie in `referenz/skripte.sha1`.

Messen: `measure.py WORK`, `tracks.py WORK na-long v3-2`, `partials.py`, `nasal.py`, `compare.py`, `hiss.py`; Aufruf steht jeweils oben im Skript.

In `referenz/`:

- `claudia-labels-2026-12-29.tar.xz`: alle 1162 Labeldateien der Stimme (Stand der Experimente). Mit anderen Labels wählt `phomorphdi.py -s 1` andere Aufnahmen.
- `dateien.sha1`: Prüfsummen aller benutzten Aufnahmen, Modelle und Labels.
- `aufnahmen.txt`: welche Aufnahme für welchen Übergang benutzt wurde.
- `skripte.sha1`: Prüfsummen der Synthese-Eingaben der Fassungen oben. Stimmen sie, ist richtig nachgerechnet.
- `messwerte.txt`: Pegelverläufe (`tracks.py`) der Fassungen oben, als Sollwerte für die Übernahme.

Nicht in Git: Audio und die Dateien in `frozen/` außer dem README. Die gehörten Fassungen sind in den FLACs, die im Projekt
„spectmorph vocalizer“ auf claude.ai hängen (`X` = a, i, u):

| Laut | Datei | ab |
|---|---|---|
| n | `konsonanten-v3-X-alt-neu.flac` | 0:51 (dieselbe Aufnahme auch in `konsonanten-v5-m-X.flac` ab 0:40) |
| z | `konsonanten-v4-X.flac` | 1:11 |
| v | `konsonanten-v4-X.flac` | 1:42 |
| m (Platzhalter) | `konsonanten-v4-X.flac` | 0:10 |
