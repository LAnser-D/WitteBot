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

    def test_import_both_models(self):
        from data_panel import import_model
        import service
        for n, correct in [(1, 488), (2, 490)]:
            params, result = import_model(ROOT / f'model{n}.npz', n)
            self.assertEqual(result['tp'] + result['tn'], correct)
            text, code, _ = service.answer('Куда загрузить отчёт?', 'Студент', n,
                                           False, params=params)
            self.assertEqual(code, 'submit')

    def test_wrong_network(self):
        from data_panel import import_model
        with self.assertRaises(ValueError):
            import_model(ROOT / 'model1.npz', 2)

    def test_invalid_scale(self):
        from data_panel import import_model
        import numpy as np
        path = self.folder / 'invalid.npz'
        np.savez(path, np.zeros(14), np.zeros(14), np.ones((14, 1)), np.zeros(1))
        with self.assertRaises(ValueError):
            import_model(path, 1)
