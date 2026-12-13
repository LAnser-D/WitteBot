# Лансере Даниил Петрович
# Автоматизированная система поддержки студентов и абитуриентов на основе генеративного искусственного интеллекта в Telegram-боте
"""Независимые проверки импорта справок и воспроизводимости эксперимента."""
from datetime import date
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

import numpy as np

import catalog
import evaluation
import quality


class Imports(unittest.TestCase):
    def setUp(self):
        folder = TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.path = Path(folder.name) / 'import.csv'
        self.rows, _ = catalog.snapshot()
        self.copy = [row.copy() for row in self.rows]

    def test_roundtrip(self):
        count = quality.save_copy(self.path, self.rows)
        self.assertEqual(count, len(self.rows))
        proposed, changes = quality.plan_import(self.path, self.rows)
        self.assertEqual(proposed, self.rows)
        self.assertFalse(changes)

    def test_replace_only_explicitly(self):
        self.copy.pop()
        self.copy[0]['ответ'] = 'Уточнённая справка.'
        quality.save_copy(self.path, self.copy)
        merged, edits = quality.plan_import(self.path, self.rows)
        self.assertEqual(len(merged), len(self.rows))
        self.assertEqual(len(edits), 1)
        exact, edits = quality.plan_import(self.path, self.rows, True)
        self.assertEqual(len(exact), len(self.rows)-1)
        self.assertEqual(len(edits), 2)
        self.assertIn('Удаление', {e[0] for e in edits})
        diff = quality.detail(self.rows, merged, self.copy[0]['код'])
        self.assertIn(self.rows[0]['ответ'], diff)
        self.assertIn(self.copy[0]['ответ'], diff)

    def test_new_record(self):
        extra = self.copy[0].copy()
        extra['код'] = 'second'
        extra['название'] = 'Вторая тема'
        self.copy.append(extra)
        changes = quality.differences(self.rows, self.copy)
        self.assertEqual(changes[0][0], 'Добавление')
        issues = quality.audit(self.copy)
        self.assertTrue(any(f.level == 'Дубликат' for f in issues))

    def test_expiration(self):
        findings = quality.audit(self.rows, date(2027, 6, 20))
        expired = [r.code for r in findings if r.level == 'Срок']
        self.assertIn('hours', expired)
        planned = quality.audit(self.rows, date(2026, 8, 29))
        self.assertIn('hours', [r.code for r in planned if r.level == 'План'])

    def test_protect_original(self):
        with self.assertRaises(ValueError):
            quality.save_copy(catalog.PATH, self.rows)
        with self.assertRaises(ValueError):
            quality.save_copy(self.path.with_suffix('.txt'), self.rows)

    def test_unknown_column(self):
        self.path.write_text('код;текст\nnew;строка', 'utf8')
        with self.assertRaises(ValueError):
            quality.plan_import(self.path, self.rows)


class Experiment(unittest.TestCase):
    def test_split(self):
        full = evaluation.Dataset.load()
        train, test = full.split()
        self.assertFalse(set(train.groups) & set(test.groups))
        self.assertEqual(len(test.y), 538)
        self.assertEqual(len(train.y), 2514)

    def test_order(self):
        sample = evaluation.Dataset.load()
        wrong = sample.matrix.copy()
        wrong[0, 2] = 1
        with self.assertRaises(ValueError):
            evaluation.Dataset(wrong).validate()

    def test_probabilities(self):
        y = np.array([0, 1, 0, 1])
        p = np.array([0., 1., .5, .1])
        result = evaluation.confusion(y, p, .5)
        self.assertEqual(result['accuracy'], .5)
        calibration = evaluation.calibration(y, p)
        self.assertEqual(sum(item['n'] for item in calibration['bins']), 4)
        self.assertTrue(0 <= calibration['ece'] <= 1)

    def test_invalid_threshold(self):
        with self.assertRaises(ValueError):
            evaluation.confusion(np.array([0]), np.array([.8]), 1.25)

    def test_models(self):
        for i in (1, 2):
            model = evaluation.load_model(i)
            self.assertEqual(model[0].shape, (14,))
            self.assertGreater(model[1].min(), 0)
        with self.assertRaises(ValueError):
            evaluation.load_model(3)

    def test_intervals(self):
        _, sample = evaluation.Dataset.load().split()
        perfect = sample.y.astype(float)
        self.assertEqual(evaluation.grouped_interval(sample, perfect, 20), [1., 1.])
        self.assertEqual(evaluation.grouped_interval(sample, 1-perfect, 20), [0., 0.])


if __name__ == '__main__':
    unittest.main()
