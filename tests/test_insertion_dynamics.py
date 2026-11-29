"""Sparse dynamic layers, independent pitch grids, and evolving synthesis DAGs."""
import ast
from contextlib import redirect_stdout
from dataclasses import dataclass
import io
import json
from math import log2
import os
from pathlib import Path
import random
import re
import subprocess
import sys
import tempfile
from types import SimpleNamespace
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]


class InsertionDynamicTests(unittest.TestCase):
    def setUp(self):
        names = {'dynamic_level', 'insertion_dynamic', 'bracket_indices', 'sources_to_node',
                 'Item', 'ItemSource', 'make_insertion', 'insertion_sources', 'is_insertion',
                 'source_to_pos', 'item_to_pos', 'transition_to_output',
                 'lookup_diphone_entry_vv', 'strip_syllabic_postfix'}
        path = ROOT / 'phomorphdi.py'
        definitions = [n for n in ast.parse(path.read_text()).body
                       if isinstance(n, (ast.ClassDef, ast.FunctionDef)) and n.name in names]
        self.env = dict(dataclass=dataclass, os=os, random=random.Random(1), lines_dict={},
                        errors=[], args=SimpleNamespace(pho='test.pho'),
                        volume_factor=lambda *args: 0.5, is_diphthong=lambda _: False,
                        time_to_pos=lambda segment, time: time)
        exec(compile(ast.Module(body=definitions, type_ignores=[]), str(path), 'exec'), self.env)

    def make_item(self, layers):
        matches = []
        for dynamic, pitches in layers.items():
            for pitch in pitches:
                name = f'{dynamic}_{pitch}'
                self.env['lines_dict'][name] = SimpleNamespace(note=pitch, properties={}, number=len(matches))
                matches.append([name, (1, f'a_a-{dynamic}'), (3, '!')])
        item = self.env['make_insertion']('a', matches, 2000)
        item.node_name = 'vowel'
        return item

    def emit(self, item, note, dynamic):
        output = io.StringIO()
        with redirect_stdout(output):
            root = self.env['item_to_pos'](item, 1500, 0.8, note, dynamic)
        return root, [line.split() for line in output.getvalue().splitlines()]

    def test_dynamic_scale_matches_score_parser(self):
        source = (ROOT / 'src/mxmlparse.cc').read_text()
        for name, value in re.findall(r'\{"([pmf]+)",\s*(\d+)\}', source):
            self.assertEqual(self.env['dynamic_level'](name), int(value))

    def test_sven_and_claudia_missing_levels_and_endpoints(self):
        for levels in [('pp', 'p', 'mf', 'f', 'ff'), ('pp', 'mf', 'f')]:
            item = self.make_item({level: [54] for level in levels})
            available = sorted(item.source_layers)
            for target in [0, 30, 45, 60, 80, 90, 100, 110, 120, 150]:
                with self.subTest(levels=levels, target=target):
                    root, commands = self.emit(item, 54, target)
                    seeks = [c for c in commands if c[0] == 'seek']
                    morphs = [c for c in commands if c[0] == 'morph']
                    source_levels = []
                    for c in seeks:
                        index = int(c[1].rsplit('_', 1)[1])
                        source_levels.append(next(level for level, indices in item.source_layers.items()
                                                  if index in indices))
                    low = max((v for v in available if v <= target), default=available[0])
                    high = min((v for v in available if v >= target), default=available[-1])
                    self.assertEqual(source_levels, [low] if low == high else [low, high])
                    if low == high:
                        self.assertFalse(morphs)
                        self.assertEqual(root, seeks[0][1])
                    else:
                        self.assertEqual(len(morphs), 1)
                        self.assertAlmostEqual(float(morphs[0][-1]), (target-low)/(high-low))

    def test_pitch_is_interpolated_before_dynamic_with_sparse_grids(self):
        item = self.make_item({'pp': [48, 60], 'mf': [50, 66]})
        root, commands = self.emit(item, 54, 45)
        self.assertEqual(len([c for c in commands if c[0] == 'seek']), 4)
        morphs = [c for c in commands if c[0] == 'morph']
        self.assertEqual([float(c[-1]) for c in morphs], [0.5, 0.25, 0.3])
        self.assertEqual(morphs[-1][2:4], [morphs[0][1], morphs[1][1]])
        self.assertEqual(root, morphs[-1][1])
        # Clamp pitch separately in each layer, without borrowing other levels.
        _, commands = self.emit(item, 49, 45)
        self.assertEqual(len([c for c in commands if c[0] == 'seek']), 3)
        single = self.make_item({'mf': [48, 60]})
        self.assertEqual(self.emit(single, 54, 0), self.emit(single, 54, 150))

    def test_label_precedence_legacy_fallback_and_unknown_suffix(self):
        segment = SimpleNamespace(note=54, number=0, properties={'VOICE_DYNAMIC': 'p'},
                                  lines=[(0, 'a_a-pp'), (1, '!'), (2, 'a_a-mf'), (3, '!'),
                                         (4, 'a_a'), (5, '!'), (6, 'a_a-bogus'), (7, '!')])
        self.env['lines_dict']['voice'] = segment
        with patch.dict(os.environ, {'DYNAMIC': ''}):
            matches = self.env['lookup_diphone_entry_vv']('a', 'a', None, 54)
        item = self.env['make_insertion']('a', matches, 1000)
        self.assertEqual(sorted(item.source_layers), [30, 45, 80])
        with patch.dict(os.environ, {'DYNAMIC': 'pp'}):
            matches = self.env['lookup_diphone_entry_vv']('a', 'a', None, 54)
        self.assertEqual([m[1][1] for m in matches], ['a_a-pp'])
        self.assertEqual(self.env['insertion_dynamic']('a_a', {}), 'mf')

    def test_crescendo_diminuendo_and_glissando_keep_graph_edges_immutable(self):
        with tempfile.TemporaryDirectory() as tmp:
            work = Path(tmp)
            voice = work/'voice/test'; voice.mkdir(parents=True)
            layers = {'pp': [48, 60], 'mf': [54], 'f': [48, 66]}
            # The volume sidecar maps seconds to position/10, allowing each
            # emitted seek to be associated with its annotated dynamic layer.
            intervals = {}
            for pitch in [48, 54, 60, 66]:
                name = f'n{pitch}'
                (voice/f'{name}.sh').write_text(f'VOICE_MIDI_NOTE={pitch}\n')
                labels = ['0 0 !', '.1 .1 _', '.2 .2 a', '.4 .4 i', '.6 .6 _', '.7 .7 a', '.9 .9 _']
                for index, (dynamic, pitches) in enumerate(layers.items()):
                    if pitch in pitches:
                        start = 1 + index * 2
                        labels += [f'{start} {start} a_a-{dynamic}', f'{start+.4} {start+.4} !',
                                   f'{start+.5} {start+.5} i_i-{dynamic}', f'{start+.9} {start+.9} !']
                        intervals[(name, dynamic)] = (start, start+.9)
                (voice/f'{name}.txt').write_text('\n'.join(labels)+'\n')
                (voice/f'{name}.volume').write_text(''.join(f'{t} 0.5\n' for t in range(0,10001,10)))
            score = ['meta time_map 0 0 2400 4.8', 'meta glissando 1 2', 'meta glissando 2 3', '_ 300 0']
            for i, (note, start, end) in enumerate([(48,15,90),(64,90,120),(48,120,15)],1):
                phone = 'i' if i == 3 else 'a'
                score += [f'meta dynamic {i} 0 {start} 600 {end}', f'{phone} 600 {440*2**((note-69)/12)} {i}']
            score += ['_ 300 4']
            pho=work/'test.pho'; pho.write_text('\n'.join(score)+'\n')
            debug=work/'debug.json'
            result=subprocess.run([sys.executable,'-B',str(ROOT/'phomorphdi.py'),str(pho),'-s','1','--debug',str(debug)],
                                  cwd=work, env={**os.environ,'VOICE':'test','DYNAMIC':''},capture_output=True,text=True)
            self.assertEqual(result.returncode,0,result.stderr[-3000:])
            data=json.loads(debug.read_text())
        nodes, edges, models = {}, {}, []
        root=None; frame=0; checked=0; three_sources=False
        insertions={f'item_{i}' for i,item in enumerate(data['items']) if item['type']=='M' and item['label']!='_'}
        def leaves(name, weight=1):
            node=nodes[name]
            if node[0]=='seek': return [(node[1],node[2],weight)]
            return leaves(node[1],weight*(1-node[3]))+leaves(node[2],weight*node[3])
        def roots(name):
            if any(name.startswith(item+'_') for item in insertions): return [name]
            node=nodes[name]
            return [] if node[0]=='seek' else roots(node[1])+roots(node[2])
        for line in result.stdout.splitlines():
            c=line.split()
            if c[0]=='load': models.append(Path(c[1].strip('"')).stem)
            elif c[0]=='seek': nodes[c[1]]=('seek',models[int(c[2])],float(c[3])*10)
            elif c[0]=='morph':
                self.assertIn(c[2],nodes); self.assertIn(c[3],nodes)
                self.assertEqual(edges.setdefault(c[1],c[2:4]),c[2:4])
                nodes[c[1]]=('morph',c[2],c[3],float(c[4]))
            elif c[0]=='output': root=c[1]
            elif c[0]=='process':
                sample=data['samples'][frame]
                target=sample[data['columns'].index('volume_midi')]
                pitch=69+12*log2(sample[data['columns'].index('freq')]/440)
                for name in roots(root):
                    active=leaves(name); three_sources |= len(active)==3
                    contributions={}
                    for model, time, weight in active:
                        dynamic=next(d for (m,d),(lo,hi) in intervals.items() if m==model and lo-.01<=time<=hi+.01)
                        contributions.setdefault(dynamic,[]).append((int(model[1:]),weight))
                    actual=sum(self.env['dynamic_level'](d)*sum(w for _,w in values) for d,values in contributions.items())
                    self.assertAlmostEqual(actual,min(100,max(30,target)),places=5)
                    for dynamic, values in contributions.items():
                        total=sum(w for _,w in values)
                        self.assertAlmostEqual(sum(p*w for p,w in values)/total,
                                               min(max(layers[dynamic]),max(min(layers[dynamic]),pitch)),places=5)
                    checked+=1
                frame+=1
        self.assertGreater(checked,1500)
        self.assertTrue(three_sources)
        self.assertEqual(frame,len(data['samples']))


if __name__ == '__main__':
    unittest.main()
