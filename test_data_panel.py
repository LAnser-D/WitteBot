# Лансере Даниил Петрович
# Автоматизированная система поддержки студентов и абитуриентов на основе генеративного искусственного интеллекта в Telegram-боте
"""Проверка операций с данными в отдельном каталоге."""
import tempfile
from pathlib import Path
import unittest

from data_panel import ROOT, experiment, validate


class Datasets(unittest.TestCase):
    def setUp(self):
        work = tempfile.TemporaryDirectory()
        self.addCleanup(work.cleanup)
        self.folder = Path(work.name)

    def test_copy(self):
        source = ROOT / 'features.csv'
        self.assertIn('3052', experiment(self.folder, source))
        saved = next(self.folder.glob('Witte-*/features.csv'))
        self.assertEqual(source.read_bytes(), saved.read_bytes())

    def test_empty_source(self):
        source = self.folder / 'empty.csv'
        source.touch()
        with self.assertRaises(ValueError):
            validate(source)

    def test_header(self):
        source = self.folder / 'bad.csv'
        source.write_bytes((ROOT / 'features.csv').read_bytes().replace(
            'метка'.encode(), b'wrong', 1))
        self.assertIn('отклонены', experiment(self.folder, source, True))
        self.assertFalse(list(self.folder.rglob('*.npz')))
