# Лансере Даниил Петрович
# Автоматизированная система поддержки студентов и абитуриентов на основе генеративного искусственного интеллекта в Telegram-боте
"""Испытания оконного справочника, группировки и диалога без обращения в сеть."""
from concurrent.futures import ThreadPoolExecutor
from datetime import date
import json
from pathlib import Path
import sqlite3
import tempfile
import unittest
from unittest.mock import Mock, patch

import catalog
import dialog
import journal
import transport
import service


class Files(unittest.TestCase):
    def setUp(self):
        self.folder = tempfile.TemporaryDirectory()
        self.addCleanup(self.folder.cleanup)
        self.path = Path(self.folder.name) / 'knowledge.csv'
        self.path.write_bytes(catalog.PATH.read_bytes())
        self.rows, self.version = catalog.snapshot(self.path)

    def test_schema_and_period(self):
        self.assertEqual(catalog.decode(catalog.encode(self.rows)), self.rows)
        row = next(row for row in self.rows if row['код'] == 'hours')
        self.assertFalse(catalog.valid_on(row, date(2026, 8, 31)))
        self.assertTrue(catalog.valid_on(row, date(2026, 9, 1)))
        self.assertTrue(catalog.valid_on(row, date(2027, 6, 19)))
        self.assertFalse(catalog.valid_on(row, date(2027, 6, 20)))

    def test_format(self):
        for value in ['10.11.2026', '2026-02-30', '20261010', '2026']:
            with self.subTest(value=value):
                with self.assertRaises(ValueError):
                    catalog.parse_date(value)

    def test_invalid_record(self):
        for field, value in [('код', 'unknown'), ('роль', 'Автор'), ('источник', 'http://site.ru'),
                             ('ответ', ''), ('название', 'Студент'), ('код', '2bad'),
                             ('запрос', '=2+3'), ('источник', 'https://www.muiv.ru.evil.invalid/')]:
            with self.subTest(field=field):
                row = self.rows[0].copy()
                row[field] = value
                with self.assertRaises(ValueError):
                    catalog.clean(row)

    def test_duplicate(self):
        with self.assertRaises(ValueError):
            catalog.validate(self.rows + [self.rows[0]])

    def test_restore(self):
        initial = self.path.read_bytes()
        self.rows[0]['ответ'] = 'Новая версия.'
        version = catalog.save(self.rows, self.version, self.path)
        self.assertNotEqual(self.version, version)
        copies = catalog.versions(self.path)
        self.assertEqual(len(copies), 1)
        with self.assertRaises(catalog.Conflict):
            catalog.save(self.rows, self.version, self.path)
        catalog.restore(copies[0], version, self.path)
        self.assertEqual(self.path.read_bytes(), initial)
        self.assertEqual(len(catalog.versions(self.path)), 2)

    def test_no_partial_write(self):
        initial = self.path.read_bytes()
        self.rows[0]['источник'] = ''
        with self.assertRaises(ValueError):
            catalog.save(self.rows, self.version, self.path)
        self.assertEqual(initial, self.path.read_bytes())

    def test_lock(self):
        with catalog.editing(self.path):
            with self.assertRaises(catalog.Conflict):
                catalog.save(self.rows, self.version, self.path)
        self.assertFalse(self.path.with_suffix('.lock').exists())

    def test_state(self):
        state = transport.Progress(123, self.path.parent)
        state.offset = 140
        state.write('проверка')
        self.assertEqual(transport.Progress(123, self.path.parent).offset, 140)
        self.assertEqual(transport.Progress(124, self.path.parent).offset, 0)
        state.path.write_text('broken', 'utf8')
        self.assertEqual(transport.Progress(123, self.path.parent).offset, 0)


def incoming(text, key=1):
    return dict(chat=dict(id=key, type='private'), text=text)


class Dialogue(unittest.TestCase):
    def setUp(self):
        self.db = journal.connect(':memory:')
        self.addCleanup(self.db.close)
        self.now = 0
        self.sessions = dialog.Sessions(clock=lambda: self.now)

    def ask(self, text, key=1):
        result, self.markup = dialog.route(incoming(text, key), self.sessions, self.db, False)
        return result

    def labels(self):
        return [item['text'] for row in self.markup['keyboard'] for item in row]

    def test_start(self):
        self.assertIn('Выберите', self.ask('/start'))
        self.assertEqual(self.labels(), list(catalog.ROLES))
        self.ask('Студент')
        self.assertIn('Сдача отчёта', self.labels())
        self.assertNotIn('Магистратура', self.labels())
        self.ask(dialog.NEXT)
        self.assertIn(dialog.PREV, self.labels())
        self.ask(dialog.PREV)
        self.assertIn('Сдача отчёта', self.labels())
        self.assertIn('Источник', self.ask('Сдача отчёта'))

    def test_each_button(self):
        for audience in catalog.ROLES:
            self.ask(audience)
            for row in catalog.cards(audience):
                reply = self.ask(row['название'])
                self.assertIn(row['ответ'], reply)
                self.assertIn(row['источник'], reply)

    def test_scope(self):
        self.ask('Абитуриент')
        self.ask('Перевод из другого вуза')
        self.ask(dialog.SAVE)
        self.assertIn('Перевод', self.ask('/saved'))
        self.assertNotIn('Перевод', self.ask('/saved', 2))
        self.ask('Студент')
        self.assertNotIn('Перевод', self.ask('/saved'))

    def test_recent(self):
        self.ask('Студент')
        for row in catalog.cards('Студент')[:6]:
            self.ask(row['название'])
        self.assertEqual(len(self.sessions.get(1).recent), 5)
        self.ask(dialog.SAVE)
        self.ask(dialog.CLEAR)
        self.assertFalse(self.sessions.get(1).recent)
        self.assertFalse(self.sessions.get(1).saved)

    def test_expiry(self):
        self.ask('Студент')
        self.now += 1801
        self.assertIn('Выберите', self.ask('/topics'))
        self.assertFalse(self.sessions.items)

    def test_feedback(self):
        self.ask('Студент')
        self.ask('Сдача отчёта')
        self.ask(dialog.UP)
        self.ask(dialog.DOWN)
        data = journal.report(self.db)
        self.assertEqual(data['ratings'], 1)
        self.assertEqual(data['useful'], 1)

    def test_privacy(self):
        self.ask('Абитуриент')
        self.ask('Паспорт 0123456789')
        self.assertNotIn('0123456789', str(journal.report(self.db)))
        self.assertIn('идентификаторы', self.ask('/privacy'))
        self.assertEqual(self.sessions.get(1).last, '')

    def test_rate(self):
        self.ask('Студент')
        for _ in range(12):
            self.ask('Сдача отчёта')
        self.assertIn('минуту', self.ask('Сдача отчёта'))
        self.now += 61
        self.assertIn('Источник', self.ask('Сдача отчёта'))

    def test_report(self):
        self.ask('Студент')
        self.ask('Сдача отчёта')
        self.ask('Абитуриент')
        self.ask('Магистратура')
        data = journal.report(self.db, 7, 'Студент')
        self.assertEqual(data['count'], 1)
        with tempfile.TemporaryDirectory() as work:
            target = Path(work) / 'result.csv'
            journal.export_csv(target, data)
            rows = target.read_text('utf-8-sig').splitlines()
            self.assertEqual(len(rows), 2)
            self.assertIn('submit', rows[1])

    @patch('catalog.active_today', return_value=date(2026, 12, 13))
    def test_period_in_generated_text(self, _):
        with patch('service.generate', return_value='В субботу выходной.'):
            text, _, mode = service.answer('Часы работы комиссии', 'Абитуриент')
        self.assertEqual(mode, 'генерация')
        self.assertIn('19.06.2027', text)


class Delivery(unittest.TestCase):
    def test_no_group_or_bot(self):
        for message in [{'chat': {'type': 'group', 'id': 1}}, {},
                        {'chat': {'type': 'private', 'id': 2}, 'from': {'is_bot': True}}]:
            self.assertIsNone(dialog.route(message, None, None))

    def test_parallel(self):
        client = Mock()
        client.receive.return_value = [
            {'update_id': i, 'message': incoming(text, chat)}
            for i, text, chat in [(1, '/start', 10), (2, 'Студент', 10),
                                  (3, 'Абитуриент', 20), (4, 'Сдача отчёта', 10),
                                  (4, 'Сдача отчёта', 10), (5, 'Магистратура', 20)]]
        with tempfile.TemporaryDirectory() as tmp, ThreadPoolExecutor(3) as pool:
            state = transport.Progress(1, Path(tmp))
            poll = transport.Poller(client, state, lambda: journal.connect(':memory:'), False)
            poll.cycle(pool)
            poll.cycle(pool)
            self.assertEqual(state.delivered, 5)
            self.assertEqual(state.offset, 6)
            self.assertEqual(client.send.call_count, 5)
            replies = [args.args[1] for args in client.send.call_args_list if args.args[0] == 10]
            self.assertIn('двух дней', replies[-1])

    def test_safe_error(self):
        mock = Mock(side_effect=TimeoutError('секрет'))
        client = transport.Client('ключ', mock)
        with self.assertRaises(transport.ApiFailure) as caught:
            client.receive(0)
        self.assertNotIn('секрет', str(caught.exception))
        self.assertNotIn('ключ', str(caught.exception))

    def test_backoff(self):
        mock = Mock(side_effect=[{'ok': False, 'error_code': 429,
                                  'parameters': {'retry_after': 3}}, {'ok': True, 'result': {}}])
        client = transport.Client('ключ', mock)
        with patch('transport.time.sleep') as sleep:
            client.send(1, 'справка', {})
            sleep.assert_called_once_with(3)
        self.assertEqual(mock.call_count, 2)


if __name__ == '__main__':
    unittest.main()
