"""Pitch bracketing for sustained insertions and generated synthesis graphs."""
import ast
from contextlib import redirect_stderr
from dataclasses import dataclass
import io
import os
from pathlib import Path
import random
import subprocess
import sys
import tempfile
from types import SimpleNamespace
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]


class InsertionPitchTests(unittest.TestCase):
    def setUp(self):
        path = ROOT / 'phomorphdi.py'
        names = {'dynamic_level', 'insertion_dynamic', 'bracket_indices', 'sources_to_node', 'ItemSource', 'Item', 'make_insertion', 'lookup_diphone_entry_vv',
                 'strip_syllabic_postfix', 'insertion_sources'}
        definitions = [n for n in ast.parse(path.read_text()).body
                       if isinstance(n, (ast.ClassDef, ast.FunctionDef)) and n.name in names]
        self.env = dict(dataclass=dataclass, random=random.Random(1), os=os, sys=sys,
                        errors=[], args=SimpleNamespace(pho='test.pho'), lines_dict={},
                        volume_factor=lambda segment, start, phone: start / 10,
                        volume_factor_syllabic=lambda segment, start: start / 20)
        exec(compile(ast.Module(body=definitions, type_ignores=[]), str(path), 'exec'), self.env)
        self.entry = SimpleNamespace(bar=2, beat=3)

    def segment(self, name, note, start=1, label='a_a', dynamic=None):
        self.env['lines_dict'][name] = SimpleNamespace(
            note=note, lines=[(start, label), (start + 2, '!')],
            properties={'VOICE_DYNAMIC': dynamic} if dynamic else {})

    def lookup(self, first='a', second='a', note=54, dynamic=''):
        with patch.dict(os.environ, {'DYNAMIC': dynamic}), redirect_stderr(io.StringIO()):
            return self.env['lookup_diphone_entry_vv'](first, second, self.entry, note)

    def insertion(self, note, phone='a'):
        matches = self.lookup(phone, phone, note)
        item = self.env['make_insertion'](phone, matches, 750)
        # Inspect the active subset of the insertion's persistent pitch bank.
        indices, weight = self.env['insertion_sources'](item, note)
        return SimpleNamespace(sources=[item.sources[i] for i in indices],
                               source_morphing=weight, ms=item.ms, lyric=item.lyric, type=item.type)

    def test_nearest_bracketing_pitches_and_semitone_weight(self):
        for name, pitch, start in [('far', 40, 1), ('low', 48, 2), ('high', 60, 4), ('far_high', 72, 8)]:
            self.segment(name, pitch, start)
        item = self.insertion(51)
        self.assertEqual([s.segment for s in item.sources], ['low', 'high'])
        self.assertEqual(item.source_morphing, 0.25)
        self.assertEqual([(s.pos1, s.pos2, s.volume_factor) for s in item.sources],
                         [(2, 4, 0.2), (4, 6, 0.4)])
        self.assertEqual((item.ms, item.lyric, item.type), (750, 'a', 'M'))
        self.assertEqual(self.insertion(54).source_morphing, 0.5)
        self.assertAlmostEqual(self.insertion(54.37).source_morphing, 6.37 / 12)

    def test_exact_and_out_of_range_pitches_use_one_source(self):
        self.segment('low', 48)
        self.segment('high', 60)
        for note, name in [(30, 'low'), (48, 'low'), (48 + 1e-8, 'low'),
                           (60, 'high'), (80, 'high')]:
            with self.subTest(note=note):
                item = self.insertion(note)
                self.assertEqual([s.segment for s in item.sources], [name])
                self.assertEqual(item.source_morphing, 0)

    def test_single_recorded_pitch_and_duplicate_takes(self):
        self.segment('take1', 48)
        self.segment('take2', 48, 3)
        self.assertEqual(len(self.insertion(55).sources), 1)
        self.segment('upper1', 60, 5)
        self.segment('upper2', 60, 7)
        for _ in range(10):
            item = self.insertion(54)
            self.assertIn(item.sources[0].segment, ['take1', 'take2'])
            self.assertIn(item.sources[1].segment, ['upper1', 'upper2'])
            self.assertEqual(item.source_morphing, 0.5)

    def test_dynamic_filter_is_applied_before_bracketing(self):
        self.segment('low', 48, label='a_a-mf')
        self.segment('high', 60)
        self.segment('piano_label', 54, label='a_a-p')
        self.segment('piano_property', 54, dynamic='p')
        self.assertEqual([s.segment for s in self.insertion(54).sources], ['low', 'high'])
        self.assertEqual([m[0] for m in self.lookup(dynamic='p')], ['piano_label', 'piano_property'])

    def test_syllabic_insertion_normalizes_each_source(self):
        self.segment('low', 48, 2, label='m_m')
        self.segment('high', 60, 4, label='m_m-mf')
        item = self.insertion(54, 'm=')
        self.assertEqual([s.volume_factor for s in item.sources], [0.1, 0.2])
        self.assertEqual(item.lyric, 'm=')

    def test_closing_diphthong_stays_at_nearest_recorded_pitch(self):
        self.segment('low', 48, label='a_U')
        self.segment('high', 60, label='a_U')
        self.assertEqual([m[0] for m in self.lookup('a', 'U', 52)], ['low'])
        self.assertEqual([m[0] for m in self.lookup('a', 'U', 54)], ['low', 'high'])

    def test_missing_insertion_keeps_score_location(self):
        self.assertIsNone(self.lookup())
        self.assertEqual(self.env['errors'], ['test.pho: missing diphone a_a, bar 2, beat 3'])

    def test_generated_graph_for_vowel_and_diphthong_sustain(self):
        with tempfile.TemporaryDirectory() as tmp:
            work = Path(tmp)
            voice = work / 'voice/test'
            voice.mkdir(parents=True)
            labels = ('0 0 !\n0.1 0.1 _\n0.2 0.2 a\n0.4 0.4 _\n'
                      '0.5 0.5 U\n0.7 0.7 _\n1 1 a_a-mf\n2 2 !\n'
                      '3 3 a_U\n3.2 3.2 !\n4 4 U_U\n5 5 !\n')
            for name, pitch in [('low', 48), ('high', 60)]:
                (voice / (name + '.sh')).write_text(f'VOICE_MIDI_NOTE={pitch}\n')
                (voice / (name + '.txt')).write_text(labels)
                (voice / (name + '.volume')).write_text('0 0.5\n6000 0.5\n')
            for phone in ['a', 'a_U']:
                for note, paired in [(51, True), (48, False), (70, False)]:
                    with self.subTest(phone=phone, note=note):
                        pho = work / 'test.pho'
                        frequency = 440 * 2 ** ((note - 69) / 12)
                        pho.write_text('meta time_map 0 0 800 1.6\n'
                                       'meta dynamic 1 0 80 600 80\n'
                                       f'_ 100 0\n{phone} 600 {frequency:.6f} 1\n_ 100 2\n')
                        result = subprocess.run([sys.executable, '-B', str(ROOT / 'phomorphdi.py'),
                                                 str(pho), '-s', '1'], cwd=work,
                                                env={**os.environ, 'VOICE': 'test', 'DYNAMIC': ''},
                                                capture_output=True, text=True)
                        self.assertEqual(result.returncode, 0, result.stderr[-3000:])
                        commands = [line.split() for line in result.stdout.splitlines()]
                        internal = [c for c in commands if c[0] == 'morph' and c[1].startswith('item_')]
                        if paired:
                            self.assertTrue(internal)
                            for c in internal:
                                self.assertAlmostEqual(float(c[-1]), 0.25, places=6)
                            roots = {c[1] for c in internal}
                            self.assertTrue(any(c[0] == 'morph' and c[1].startswith('transition_')
                                                and (c[2] in roots or c[3] in roots) for c in commands))
                        else:
                            self.assertFalse(internal)
                        self.assertEqual(sum(int(c[1]) for c in commands if c[0] == 'process'), 750 * 48)


if __name__ == '__main__':
    unittest.main()
