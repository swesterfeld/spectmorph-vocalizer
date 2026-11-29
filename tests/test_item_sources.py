"""Source loops and graph emission are independent of item-boundary morphing."""
import ast
from contextlib import redirect_stdout
from dataclasses import dataclass
import io
from pathlib import Path
from types import SimpleNamespace
import unittest


class ItemSourceTests(unittest.TestCase):
    def setUp(self):
        path = Path(__file__).resolve().parents[1] / 'phomorphdi.py'
        names = {'dynamic_level', 'insertion_dynamic', 'bracket_indices', 'sources_to_node', 'ItemSource', 'Item', 'is_insertion', 'source_to_pos', 'item_to_pos',
                 'transition_to_output'}
        definitions = [node for node in ast.parse(path.read_text()).body
                       if isinstance(node, (ast.ClassDef, ast.FunctionDef)) and node.name in names]
        self.env = dict(dataclass=dataclass, is_diphthong=lambda lyric: lyric == 'aI',
                        lines_dict={'low': SimpleNamespace(number=0), 'high': SimpleNamespace(number=1)},
                        time_to_pos=lambda segment, time: time)
        exec(compile(ast.Module(body=definitions, type_ignores=[]), str(path), 'exec'), self.env)

    def item(self, pair=False, name='vowel'):
        item = self.env['Item']()
        item.node_name = name
        item.sources = [self.env['ItemSource']('low', 1, 2, 0.5)]
        if pair:
            item.sources.append(self.env['ItemSource']('high', 4, 6, 0.25))
            item.source_morphing = 0.3
        item.type, item.lyric, item.ms = 'M', 'a', 3000
        return item

    def emit(self, item, ms):
        output = io.StringIO()
        with redirect_stdout(output):
            root = self.env['item_to_pos'](item, ms, 0.8)
        return root, [line.split() for line in output.getvalue().splitlines()]

    def test_single_source_keeps_position_and_gain(self):
        self.assertEqual(self.emit(self.item(), 1500),
                         ('vowel_source_0', [['seek', 'vowel_source_0', '0', '1.5', '0.4']]))

    def test_pair_has_independent_loops_and_normalization(self):
        self.assertEqual(self.emit(self.item(True), 1500),
                         ('vowel_pair_0_1', [['seek', 'vowel_source_0', '0', '1.5', '0.4'],
                                    ['seek', 'vowel_source_1', '1', '5.5', '0.2'],
                                    ['morph', 'vowel_pair_0_1', 'vowel_source_0', 'vowel_source_1', '0.3']]))

    def test_pair_transition_to_diphone_builds_nested_graph(self):
        pair = self.item(True)
        diphone = self.item(name='diphone')
        diphone.type, diphone.lyric, diphone.ms = 'D', 'ab', 100
        output = io.StringIO()
        with redirect_stdout(output):
            self.env['transition_to_output'](pair, 3025, diphone, 25, 0.75, 0.8)
        commands = [line.split() for line in output.getvalue().splitlines()]
        self.assertEqual(commands[-3:],
                         [['seek', 'diphone_source_0', '0', '1.25', '0.4'],
                          ['morph', 'transition_vowel_pair_0_1__diphone_source_0', 'vowel_pair_0_1', 'diphone_source_0', '0.75'],
                          ['output', 'transition_vowel_pair_0_1__diphone_source_0']])
        # Source identity survives moving from the sustained interior to a boundary.
        self.assertEqual(commands[0][1], self.emit(pair, 1000)[1][0][1])
        self.assertEqual(self.emit(diphone, 25)[0], 'diphone_source_0')

    def test_updates_preserve_topology(self):
        item = self.item(True)
        _, first = self.emit(item, 1000)
        item.source_morphing = 0.8
        _, second = self.emit(item, 1500)
        self.assertEqual(first[-1][:-1], second[-1][:-1])
        self.assertEqual(second[-1][-1], '0.8')
        self.assertNotEqual(first[0][3], second[0][3])

    def test_negative_boundary_time_loops_each_source(self):
        _, commands = self.emit(self.item(True), -250)
        self.assertEqual(float(commands[0][3]), 1.25)
        self.assertEqual(float(commands[1][3]), 4.25)

    def test_invalid_source_configuration_is_rejected(self):
        item = self.item(True)
        item.source_morphing = 1.1
        with self.assertRaises(ValueError):
            self.emit(item, 0)
        item.sources = []
        with self.assertRaises(ValueError):
            self.emit(item, 0)


if __name__ == '__main__':
    unittest.main()
