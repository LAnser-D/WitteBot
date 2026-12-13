# Лансере Даниил Петрович
# Автоматизированная система поддержки студентов и абитуриентов на основе генеративного искусственного интеллекта в Telegram-боте
"""Проверка пяти замечаний, отказов и устойчивости к расширению справочника."""
import unittest
from unittest.mock import patch

import journal
import service
import routing_audit


class RoutingTests(unittest.TestCase):
    def test_regressions(self):
        rows = routing_audit.measure() + routing_audit.measure('new_cases.csv')
        self.assertEqual(len(rows), 60)
        for row in rows:
            with self.subTest(question=row['вопрос']):
                self.assertEqual(row['прогнозы'], [row['цель']] * 2)

    def test_refusal_has_no_unrelated_source(self):
        db = journal.connect(':memory:')
        self.addCleanup(db.close)
        with patch('service.generate', return_value='НЕТ ДАННЫХ'):
            text, code, mode = service.answer('Как сдать отчёт?', 'Студент', db=db)
        self.assertEqual((code, mode), ('unknown', 'уточнение'))
        self.assertNotIn('Источник', text)
        self.assertEqual(journal.report(db)['topics'], {'unknown': 1})

    def test_scope_tracks_new_cards(self):
        extra = dict(service.cards('Студент')[0])
        extra.update(код='library', запрос='библиотека расписание книги')
        with patch('service.cards', return_value=[extra]):
            matches = service.rank('Расписание библиотеки', 'Студент', 1)
        self.assertEqual(matches[0][2]['код'], 'library')

    def test_unavailable_facility(self):
        with patch('service.generate') as generate:
            text, code, _ = service.answer('Расписание бассейна', 'Студент')
            self.assertEqual(code, 'unknown')
            self.assertNotIn('Источник', text)
            generate.assert_not_called()


if __name__ == '__main__':
    unittest.main()
