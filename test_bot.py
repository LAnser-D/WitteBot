# Лансере Даниил Петрович
# Автоматизированная система поддержки студентов и абитуриентов на основе генеративного искусственного интеллекта в Telegram-боте
import sqlite3
import unittest
from unittest.mock import patch
import json
import numpy as np

from service import answer, ROOT, cards, ROLES
from dialog import route, Sessions
from train import metrics, score


class BotTests(unittest.TestCase):
    def setUp(self):
        self.db = sqlite3.connect(':memory:')
        self.addCleanup(self.db.close)
        self.question = 'Куда загрузить отчёт по практике?'

    def test_catalog(self):
        from datetime import date
        data = cards(day=date(2026, 12, 13))
        self.assertEqual(len({r['код'] for r in data}), 21)
        self.assertTrue(all(r['источник'] and r['роль'] in ROLES for r in data))

    def test_offline(self):
        with patch('service.generate', side_effect=TimeoutError):
            text, _, status = answer(self.question, ROLES[0])
        self.assertEqual(status, 'резерв')
        self.assertIn('двух дней', text)

    def test_changed_number(self):
        with patch('service.generate', return_value='Через 999 дней.'):
            text, _, status = answer(self.question, ROLES[0])
        self.assertNotIn('999', text)
        self.assertEqual(status, 'проверка текста')

    def test_empty(self):
        for text in (' ', 'а'*501):
            self.assertEqual(answer(text, ROLES[1])[1], 'length')

    def test_no_external_call(self):
        with patch('service.generate') as generate:
            for q in ('Паспорт 1234567890', 'мой пароль', 'Погода'):
                answer(q, ROLES[0])
            generate.assert_not_called()

    def test_chat_state(self):
        sessions = Sessions()
        def send(chat_id, text):
            return route(dict(chat=dict(type='private', id=chat_id), text=text),
                            sessions, self.db, False)
        send(1, ROLES[0])
        send(2, ROLES[1])
        send(1, '/reset')
        self.assertIsNone(sessions.get(1))
        self.assertEqual(sessions.get(2).role, ROLES[1])
        self.assertIn('Выберите', send(1, self.question)[0])

    def test_log(self):
        answer(self.question, ROLES[0], 1, False, self.db)
        row = self.db.execute('SELECT * FROM events').fetchone()
        self.assertEqual(len(row), 6)
        self.assertNotIn(self.question, str(row))

    def test_metrics(self):
        raw = np.loadtxt(ROOT / 'features.csv', delimiter=',', skiprows=1)
        test = raw[raw[:, 1].astype(np.int64) % 5 == 0]
        expected = json.loads((ROOT / 'metrics.json').read_text('utf8'))
        for i in (1, 2):
            with np.load(ROOT / f'model{i}.npz') as saved:
                values = score(list(saved.values()), test[:, 3:])
            self.assertEqual(metrics(test[:, 2], values), expected[i-1]['test'])


if __name__ == '__main__':
    unittest.main()
