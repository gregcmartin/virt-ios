import sys
from pathlib import Path
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]/'scripts'))
from keyboard import chords


class Keyboard(unittest.TestCase):
    def test_us(self):
        self.assertEqual(chords('aB@!._-'), [['a'],['shift','b'],['shift','2'],['shift','1'],
                                             ['dot'],['shift','minus'],['minus']])
        self.assertEqual(chords('\r\t\b '), [['ret'],['tab'],['backspace'],['spc']])
        self.assertEqual(len(chords(''.join(map(chr,range(32,127))))),95)

    def test_unsupported(self):
        for value in ('','x'*129,'☃','\0'):
            with self.assertRaises(ValueError):
                chords(value)
