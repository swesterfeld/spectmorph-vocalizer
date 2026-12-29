# Experiment: Lalala-Tonleiter (2026-12-29)

C-Dur-Töne von MIDI 52 bis 84 auf „la“. Zwei Teile: Vergleich von Hüllkurvenschätzungen, danach ein natürlicheres L in der Höhe.
Kennzeichnung wie in [experiment-konsonanten](../experiment-konsonanten/README.md): **[gehört]**, **[gemessen]**, **[vermutet]**.
Der Plan zur Übernahme steht in [PLAN-HOHE-KONSONANTEN.md](../PLAN-HOHE-KONSONANTEN.md).

## Teil 1: Hüllkurven

Herkömmlich (Maximum je Harmonische, wie `mkplan`), True-Envelope (unter f0 aufgefüllt, dazu roh) und CheapTrick, bei sonst
gleichem Skript. **Es gibt kein Hörurteil und keine Entscheidung, nichts davon ist zur Übernahme vorgesehen.**

- [gemessen] An den Harmonischen liegen alle nah beieinander, Unterschiede entstehen dazwischen und unter f0.
- [gemessen] Material auf 69, Note 52: Grundton im L mit CheapTrick 6 dB, mit True-Envelope 11 dB stärker als herkömmlich.
- [gemessen] Material auf 57, Note 52: nur noch 0,5 und 3,6 dB.
- [gemessen] Rohes True-Envelope bricht unter f0 ein und schwingt zwischen den ersten Teiltönen um gut 10 dB über.
- True-Envelope und CheapTrick sind in `env-convert.cc` selbst implementiert und nicht gegen WORLD geprüft.

## Teil 2: L ab MIDI 79

`high-l.py` ändert das fertige Skript: Das L wird zum gehaltenen „a“ (74, `claudia_insertions_74_016`) gemorpht, dazu Pegelkurven.
Material auf 69, herkömmliche Hüllkurve. Die Werte sind je Ton von Hand eingestellt.

| Version | Inhalt | Urteil |
|---|---|---|
| 1 bis 4 | original, Pegel, Morph zu @, Morph zu a (0 % bei 69 bis 50 % bei 84) | [gehört] Morph zu a ist beim C (84) am besten; bei G, A, H (79, 81, 83) ist das L noch zu stark |
| 5 | 80 % Morph bei 79, 81, 83 | nicht gewählt |
| 6 | wie 5, Vokalanfang 120 ms mitgemorpht | [gehört] am besten, aber F→G und G→A noch nicht optimal |
| 7 | wie 6, L 3 dB leiser | nicht gewählt |
| 8 | wie 6, für 79 und 81 glatte Senke 3 dB und Morph über 200 ms auf beiden Seiten | nicht gewählt |
| **9** | wie 8 mit 5 dB | **[gehört] als Basis gewählt**, A→H soll noch glatter werden |
| 10 | wie 9, dazu 83 mit 3 dB (gemessen rund 5 dB unter dem Vokal) | **noch kein Urteil** |

H→C (84) ist in keiner Version geglättet. Bei 77 beträgt der Morph rund 27 %, bei 84 50 %, jeweils ohne Glättung.

- [gemessen] Ab 81 sind die Obertöne im L 14 bis 23 dB stärker als im A. [vermutet] Der Grundton fällt in das Tal über dem ersten Formanten, die Energienormierung hebt dann alles an.
- [gemessen] In Version 6 blieb das Ende des Vokals vor dem L hell, und der Pegel hatte bei G und A mehrere Einbrüche statt einer Senke.

## Nachrechnen

    make
    ./lalala.py                                                          # erzeugt lalala.musicxml
    ./run.py WORK && ./plot.py WORK OUT                                  # Material auf 69
    ./prep57.py V57 ../src/mkplan -5                                     # Material auf 57 ausschneiden und analysieren
    ./run.py WORK57 V57 only                                             # oder: mix
    S=V57/claudia_items_57_027_split; ./plot.py WORK57 from57-only $S.sm $S.flac 1785 2240

    ./high-l.py WORK high-l                                              # Versionen 1 bis 4
    ./high-l.py WORK high-l-v2 5-morph80=80,80,80 6-morph80-ansatz=80,80,80/0/120 7-morph80-ansatz-leiser=80,80,80/-3/120
    ./high-l.py WORK high-l-v3 6-morph80-ansatz=80,80,80/0/120 8-glatt=80,80,80/0/120/3 9-glatt-dip5=80,80,80/0/120/5
    ./high-l.py WORK high-l-v4 9-glatt-dip5=80,80,80/0/120/5 10-glatt-dip5-h=80,80,80/0/120/5/79,81,83:3
    ./plot-high-l.py high-l
    ./measure-high-l.py WORK 6-morph80-ansatz 9-glatt-dip5               # Sollwerte: referenz/messwerte-l.txt

`run.py` und `prep57.py` brauchen die FLACs. Die Pfade sind fest eingetragen und zeigen auf Stefans anderen Checkout:
`~/src/spectmorph-vocalizer/voice/claudia-test` (69), `~/src/spectmorph-vocalizer/experiment-1a` (Insertions, `claudia57.flac`,
`Claudia-items-001-315-57.txt`). Nichts davon ist in Git. Die Labels zu 57 sind laut Stefan vorläufig.
Prüfsummen: `claudia57.flac` 3cf0d2a272a5d01c14057385562e281007030f9d, Labels 04c56c924b05e5c2a2760d1f709f58d40adac74d;
alles andere in `../experiment-konsonanten/referenz/` (`dateien.sha1`, `skripte.sha1`, Labels).
Die WAVs hängen im Projekt „spectmorph vocalizer“ auf claude.ai.
