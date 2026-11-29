"""Insertion timbre follows score pitch without rewiring or restarting sources."""
import ast
from contextlib import redirect_stdout
from dataclasses import dataclass
import io
import json
from math import log2
import os
from pathlib import Path
import random
import subprocess
import sys
import tempfile
from types import SimpleNamespace
import unittest

ROOT = Path(__file__).resolve().parents[1]


class InsertionCurveTests(unittest.TestCase):
    def test_pair_crossings_share_sources_and_keep_loop_positions(self):
        path = ROOT / 'phomorphdi.py'
        names = {'dynamic_level', 'insertion_dynamic', 'bracket_indices', 'sources_to_node', 'Item', 'ItemSource', 'make_insertion', 'insertion_sources',
                 'is_insertion', 'source_to_pos', 'item_to_pos', 'transition_to_output'}
        definitions = [n for n in ast.parse(path.read_text()).body
                       if isinstance(n, (ast.ClassDef, ast.FunctionDef)) and n.name in names]
        segments = {name: SimpleNamespace(note=note, number=i, properties={})
                    for i, (name, note) in enumerate([('low', 48), ('middle', 54), ('high', 60)])}
        env = dict(dataclass=dataclass, random=random.Random(2), lines_dict=segments,
                   volume_factor=lambda *args: 0.5, is_diphthong=lambda _: False,
                   time_to_pos=lambda segment, time: time)
        exec(compile(ast.Module(body=definitions, type_ignores=[]), str(path), 'exec'), env)
        matches = [[name, (1, 'a_a'), (3, '!')] for name in segments]
        # A second middle take must be chosen once, not again on re-entry.
        matches.append(['middle', (5, 'a_a'), (7, '!')])
        item = env['make_insertion']('a', matches, 6000)
        item.node_name = 'vowel'
        diphone = env['Item']()
        diphone.node_name = 'diphone'
        diphone.type, diphone.lyric, diphone.ms = 'D', 'ai', 100
        diphone.sources = [env['ItemSource']('low', 0, 1, 0.5)]
        output = io.StringIO()
        with redirect_stdout(output):
            for note in [45, 51, 53.999, 54, 54.001, 57, 63, 57, 51]:
                env['transition_to_output'](item, 1500, diphone, -25, 0.4, 0.8, note)
        commands = [line.split() for line in output.getvalue().splitlines()]
        edges = {}
        middle_seeks = []
        for c in commands:
            if c[0] == 'morph':
                self.assertEqual(edges.setdefault(c[1], c[2:4]), c[2:4])
            if c[:2] == ['seek', 'vowel_source_1']:
                middle_seeks.append(c)
        self.assertGreater(len(middle_seeks), 3)
        self.assertTrue(all(c == middle_seeks[0] for c in middle_seeks))
        self.assertEqual(edges['vowel_pair_0_1'][1], edges['vowel_pair_1_2'][0])
        for note, expected in [(53.999, ([0, 1], 5.999 / 6)),
                               (54, ([1], 0)), (54.001, ([1, 2], 0.001 / 6))]:
            indices, weight = env['insertion_sources'](item, note)
            self.assertEqual(indices, expected[0])
            self.assertAlmostEqual(weight, expected[1])
        # Repeated seeks do not reselect any takes or consume random choices.
        state = env['random'].getstate()
        with redirect_stdout(io.StringIO()):
            env['item_to_pos'](item, 1500, 0.8, 57)
        self.assertEqual(env['random'].getstate(), state)

    def render_script(self, work, glissando, different_vowel):
        voice = work / 'voice/test'
        voice.mkdir(parents=True, exist_ok=True)
        labels = ('0 0 !\n0.1 0.1 _\n0.2 0.2 a\n0.4 0.4 i\n0.6 0.6 _\n'
                  '0.7 0.7 a\n0.9 0.9 _\n1 1 a_a-mf\n2 2 !\n3 3 i_i-mf\n4 4 !\n')
        for pitch in [48, 54, 60, 66]:
            (voice / f'n{pitch}.sh').write_text(f'VOICE_MIDI_NOTE={pitch}\n')
            (voice / f'n{pitch}.txt').write_text(labels)
            (voice / f'n{pitch}.volume').write_text('0 0.5\n5000 0.5\n')
        # Ascending and descending, with both range endpoints exceeded.
        score = ['meta time_map 0 0 3000 6', '_ 300 0']
        if glissando:
            score += ['meta glissando 1 2', 'meta glissando 2 3', 'meta glissando 3 4']
        for index, note in enumerate([44, 56, 70, 50], 1):
            phone = 'i' if different_vowel and index == 4 else 'a'
            score += [f'meta dynamic {index} 0 80 600 80',
                      f'{phone} 600 {440 * 2 ** ((note - 69) / 12):.9f} {index}']
        score += ['_ 300 5']
        pho = work / 'score.pho'; pho.write_text('\n'.join(score) + '\n')
        debug = work / 'debug.json'
        result = subprocess.run([sys.executable, '-B', str(ROOT / 'phomorphdi.py'), str(pho),
                                 '-s', '1', '--debug', str(debug)], cwd=work,
                                env={**os.environ, 'VOICE': 'test', 'DYNAMIC': ''},
                                capture_output=True, text=True)
        self.assertEqual(result.returncode, 0, result.stderr[-3000:])
        return result.stdout, json.loads(debug.read_text())

    def check_curve(self, glissando, different_vowel):
        with tempfile.TemporaryDirectory() as tmp:
            script, debug = self.render_script(Path(tmp), glissando, different_vowel)
        insertions = {f'item_{i}' for i, item in enumerate(debug['items'])
                      if item['type'] == 'M' and item['label'] != '_'}
        models, nodes, edges = [], {}, {}
        pairs = set()
        frames = 0
        checked = 0
        root = None
        def effective_note(name):
            node = nodes[name]
            if node[0] == 'seek':
                return models[node[1]]
            return effective_note(node[1]) * (1 - node[3]) + effective_note(node[2]) * node[3]
        def insertion_roots(name):
            if any(name.startswith(item + '_') for item in insertions):
                return [name]
            node = nodes[name]
            return [] if node[0] == 'seek' else insertion_roots(node[1]) + insertion_roots(node[2])
        for line in script.splitlines():
            c = line.split()
            if c[0] == 'load':
                models.append(int(Path(c[1].strip('"')).stem[1:]))
            elif c[0] == 'seek':
                nodes[c[1]] = ('seek', int(c[2]))
            elif c[0] == 'morph':
                self.assertIn(c[2], nodes)
                self.assertIn(c[3], nodes)
                self.assertEqual(edges.setdefault(c[1], c[2:4]), c[2:4])
                nodes[c[1]] = ('morph', c[2], c[3], float(c[4]))
                if c[1].startswith('item_'):
                    pairs.add(tuple(sorted([effective_note(c[2]), effective_note(c[3])])))
            elif c[0] == 'output':
                root = c[1]
            elif c[0] == 'process':
                frequency = debug['samples'][frames][debug['columns'].index('freq')]
                expected = min(66, max(48, 69 + 12 * log2(frequency / 440)))
                for name in insertion_roots(root):
                    self.assertAlmostEqual(effective_note(name), expected, places=5)
                    checked += 1
                frames += 1
        self.assertEqual(frames, len(debug['samples']))
        self.assertGreater(checked, 2000)
        self.assertEqual(pairs, {(48, 54), (54, 60), (60, 66)})
        if different_vowel:
            # The pitch crosses a bracket while morphing into a diphone.
            transitions = [name for name in edges if name.startswith('transition_')]
            self.assertGreater(len(transitions), 4)

    def test_melisma_crosses_multiple_recordings_in_both_directions(self):
        self.check_curve(False, False)

    def test_glissando_crosses_multiple_recordings_in_both_directions(self):
        self.check_curve(True, False)

    def test_glissando_bracket_changes_during_item_transitions(self):
        self.check_curve(True, True)


if __name__ == '__main__':
    unittest.main()
