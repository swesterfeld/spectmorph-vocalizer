#!/usr/bin/env python3
"""Plot the pYIN analysis and retune factors that mkplan writes to <segment>.retune."""

import argparse
import math
from pathlib import Path
import subprocess
import sys


HELP = """examples:
  %(prog)s voice/sven-test/sven_items_50_030_split.retune
  %(prog)s voice/sven-test/sven_items_50_030_split.retune --output /tmp/030.svg
  %(prog)s voice/sven-test/sven_items_50_030_split.retune --gnuplot-script /tmp/030.gp

left axis (cents relative to the segment note):
  YIN pitch      most probable YIN candidate per frame, before Viterbi (points)
  Viterbi pitch  decoded pitch where Viterbi says voiced
  retune         correction applied by smscript, 1200 * log2 (retune factor)
  retuned pitch  Viterbi pitch * retune factor
  consonant baseline  line between the retuned vowels under voiced consonants

right axis (0..1):
  YIN voicing    local voicing probability from YIN
  Viterbi voiced Viterbi voicing decision (0/1)
  retune weight  label gate and crossfade (0 = untouched)

Labels are read from the .txt file next to the .retune file, if present.
Plotting requires gnuplot with a GUI terminal (for example gnuplot-qt).
"""


def quote(text):
    """Quote a gnuplot string, including SAMPA labels and paths."""
    return '"' + str(text).replace('\\', '\\\\').replace('"', '\\"').replace('\n', '\\n').replace('\r', '') + '"'


def load_retune(path):
    fundamental = None
    rows = []
    for line in path.read_text().splitlines():
        fields = line.split()
        if not fields:
            continue
        if fields[0] == '#':
            if len(fields) == 3 and fields[1] == 'fundamental_hz':
                fundamental = float(fields[2])
            continue
        if len(fields) < 8:
            raise ValueError(f'{path}: expected 8 columns, regenerate it with the current mkplan')
        rows.append([float(field) for field in fields[:9]] + [0.0] * (9 - min(9, len(fields))))
    if fundamental is None:
        raise ValueError(f'{path}: missing "# fundamental_hz" header, regenerate it with the current mkplan')
    if not rows:
        raise ValueError(f'{path}: no frames')
    return fundamental, rows


def load_labels(path):
    labels = []
    if path.is_file():
        for line in path.read_text().splitlines():
            fields = line.split()
            if len(fields) >= 3:
                labels.append((float(fields[0]) * 1000, fields[2]))
    return labels


def cents(freq, fundamental):
    if freq <= 0:
        return 'NaN'  # gnuplot: undefined value, breaks lines
    return f'{1200 * math.log2(freq / fundamental):.3f}'


def make_plot(fundamental, rows, labels, title, output=None):
    lines = []
    # widen the cents axis beyond +/- 1200 if the decoded pitch goes further (deep consonant dips)
    decoded = [abs(1200 * math.log2(row[3] / fundamental)) for row in rows if row[3] > 0]
    limit = max([1200] + [math.ceil(value / 300) * 300 for value in decoded])
    if output:
        terminal = 'pngcairo' if str(output).endswith('.png') else 'svg'
        lines += [f'set terminal {terminal} size 1600,700 noenhanced',
                  'set output ' + quote(output)]
    lines += ['set title ' + quote(f'{title}   (note {fundamental:.2f} Hz)') + ' noenhanced',
              'set xlabel "Time (ms)"',
              'set ylabel "cents relative to note"',
              'set y2label "probability / decision / weight"',
              f'set yrange [{-limit}:{limit}]',
              'set y2range [-0.05:1.6]',  # keep 0..1 curves in the lower part
              'set ytics nomirror', 'set y2tics 0,0.25,1',
              'set grid',
              'set key below horizontal noenhanced']
    end_ms = rows[-1][0]
    for index, (start, label) in enumerate(labels):
        stop = labels[index + 1][0] if index + 1 < len(labels) else end_ms
        lines += [f'set arrow from {start},graph 0 to {start},graph 1 nohead lc rgb "#bbbbbb"',
                  f'set label {quote(label)} at {(start + stop) / 2},graph 0.97 center noenhanced']
    lines += [f'set xrange [{rows[0][0]}:{end_ms}]']
    lines += ['$frames << EOD']
    for time_ms, factor, weight, f0, yin_f0, voiced_prob, viterbi_voiced, _hc, baseline in rows:
        retune_cents = 1200 * math.log2(factor)
        retuned = f0 * factor if f0 > 0 else 0
        lines.append(f'{time_ms} {cents(yin_f0, fundamental)} {cents(f0, fundamental)} {retune_cents:.3f} '
                     f'{cents(retuned, fundamental)} {voiced_prob} {int(viterbi_voiced)} {weight} {cents(baseline, fundamental)}')
    lines += ['EOD',
              'plot 0 axes x1y1 with lines lc rgb "#888888" dt 2 notitle, \\',
              '  $frames using 1:2 axes x1y1 with points pt 7 ps 0.4 lc rgb "#999999" title "YIN pitch", \\',
              '  $frames using 1:3 axes x1y1 with lines lw 2 lc rgb "#1f77b4" title "Viterbi pitch", \\',
              '  $frames using 1:5 axes x1y1 with lines lw 2 lc rgb "#2ca02c" title "retuned pitch", \\',
              '  $frames using 1:9 axes x1y1 with lines lw 1 dt 3 lc rgb "#17becf" title "consonant baseline", \\',
              '  $frames using 1:4 axes x1y1 with lines lw 2 lc rgb "#d62728" title "retune (cents)", \\',
              '  $frames using 1:6 axes x1y2 with lines lw 1 lc rgb "#ff7f0e" title "YIN voicing", \\',
              '  $frames using 1:7 axes x1y2 with steps lw 2 lc rgb "#000000" title "Viterbi voiced", \\',
              '  $frames using 1:8 axes x1y2 with lines lw 1 dt 2 lc rgb "#9467bd" title "retune weight"']
    if not output:
        # Keep gnuplot alive: a persisted window alone cannot replot for zoom.
        lines += ['set mouse', 'pause mouse close']
    return '\n'.join(lines) + '\n'


def main():
    parser = argparse.ArgumentParser(
        description=__doc__,
        epilog=HELP,
        formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument('retune', type=Path, help='<segment>.retune written by mkplan')
    parser.add_argument('--labels', type=Path, help='label file (default: <segment>.txt next to the .retune file)')
    parser.add_argument('--output', type=Path, help='Save an SVG (or PNG for *.png) instead of opening a window')
    parser.add_argument('--gnuplot-script', type=Path, help='Write a standalone .gp file instead of running gnuplot')
    args = parser.parse_args()
    try:
        fundamental, rows = load_retune(args.retune)
        labels = load_labels(args.labels or args.retune.with_suffix('.txt'))
        script = make_plot(fundamental, rows, labels, args.retune.stem, args.output)
        if args.gnuplot_script:
            args.gnuplot_script.write_text(script)
        else:
            subprocess.run(['gnuplot'], input=script, text=True, check=True)
    except FileNotFoundError as error:
        if error.filename == 'gnuplot':
            print('gnuplot is missing; install gnuplot (with a GUI terminal for interactive plots).', file=sys.stderr)
        else:
            print(error, file=sys.stderr)
        return 1
    except (OSError, ValueError, IndexError, subprocess.CalledProcessError) as error:
        print(f'Cannot plot retune data: {error}', file=sys.stderr)
        return 1
    return 0


if __name__ == '__main__':
    sys.exit(main())
