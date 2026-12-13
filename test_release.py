"""Проверки сценариев WitteBot без доступа к личным перепискам."""
import unittest
from unittest.mock import patch, Mock
import tempfile
from pathlib import Path
import json

import catalog
import dialog
import journal
import service
import transport


class Release(unittest.TestCase):
    def setUp(self):
        self.db = journal.connect(':memory:')
        self.addCleanup(self.db.close)
        self.sessions = dialog.Sessions()
        self.ask('Студент')

    def ask(self, text):
        message = {'chat': {'type': 'private', 'id': 7}, 'text': text}
        response, keyboard = dialog.route(message, self.sessions, self.db, False)
        self.buttons = [b['text'] for row in keyboard['keyboard'] for b in row]
        return response

    def test_roles(self):
        self.assertIn('Абитуриент', self.ask('/applicant'))
        self.assertIn('Студент', self.ask('/student'))
        self.assertIn('Абитуриент', self.ask('абитуриент'))

    def test_profile(self):
        self.assertIn('Студент', self.ask('/profile'))
        self.ask('/reset')
        self.assertIn('Выберите', self.ask('/profile'))

    def test_evidence(self):
        self.ask('Сдача отчёта')
        self.assertIn('Регламент', self.ask('/source'))
        self.assertIn('двух дней', self.ask('/full'))
        self.assertEqual(journal.report(self.db)['count'], 1)

    def test_forget(self):
        self.ask('Сдача отчёта')
        self.ask(dialog.SAVE)
        self.ask('/forget')
        self.assertIn('Сдача отчёта', self.ask('/saved'))
        self.ask('/unsave')
        self.assertNotIn('Сдача отчёта', self.ask('/saved'))

    def test_address(self):
        self.ask('сдача отчёта')
        self.assertIn('Регламент', self.ask('/SOURCE@WitteBot'))
        self.assertIn('Сдача отчёта', self.ask('/history@WitteBot'))

    def test_topic(self):
        self.assertIn('Выберите', self.ask('/topic contact'))
        self.assertIn('двух дней', self.ask('/topic submit'))
        self.assertIn('/topic submit', self.ask('/source'))

    def test_sensitive(self):
        with patch('service.generate') as generate:
            for text in ['мой пар\u200bоль для отчёта', 'отчёт １２３４５６', 'код из смс']:
                self.assertEqual(service.answer(text, 'Студент')[1], 'private')
            generate.assert_not_called()

    def test_link(self):
        with patch('service.generate') as generate:
            result = service.answer('Отчёт https://example.org', 'Студент')
            self.assertIn('без внешних', result[0])
            generate.assert_not_called()

    def test_ollama(self):
        for obj in [{'done_reason': 'length'}, {'message': {'content': '[]'}}]:
            with patch('service.post', return_value=obj):
                result = service.answer('Сдать отчёт', 'Студент')
                self.assertEqual(result[2], 'резерв')

    def test_quantity(self):
        self.assertTrue(service.changes_quantities('09:15', '09:30 и 18:15'))
        with patch('service.generate', return_value='Загрузите через пять дней.'):
            text, _, mode = service.answer('Сдать отчёт', 'Студент')
            self.assertIn('двух дней', text)
            self.assertEqual(mode, 'проверка текста')

    def test_external(self):
        for text in ['Обратитесь к @admin.', 'Откройте example.org.', 'Пишите мне в t.me/test.']:
            with patch('service.generate', return_value=text):
                self.assertEqual(service.answer('Сдать отчёт', 'Студент')[2], 'проверка текста')

    def test_conditions(self):
        self.assertFalse(service.keeps_conditions('contract', 'Договор оформлять всегда.'))
        self.assertFalse(service.keeps_conditions('job', 'Работать можно везде.'))
        self.assertTrue(service.keeps_conditions('submit', 'За срок двух дней в кабинете практики.'))

    def test_reserved(self):
        for name in ['студент', 'ВСЕ ТЕМЫ', 'ИзБранНое']:
            with self.assertRaises(ValueError):
                catalog.clean(dict(catalog.cards()[0], название=name))

    def test_hidden(self):
        with self.assertRaises(ValueError):
            catalog.clean(dict(catalog.cards()[0], название='Имя\u200bтемы'))

    def test_bare_link(self):
        for key in ['ответ', 'источник']:
            with self.assertRaises(ValueError):
                catalog.clean(dict(catalog.cards()[0], **{key:'Смотрите example.org'}))

    def test_csv_bad(self):
        content = ';'.join(catalog.FIELDS)+'\n"оборванная строка'
        with self.assertRaisesRegex(ValueError, 'CSV'):
            catalog.decode(content.encode())

    def test_moscow(self):
        from datetime import date
        with patch('catalog.active_today', return_value=date(2027, 6, 20)):
            self.assertNotIn('hours', {r['код'] for r in catalog.cards()})

    def test_move(self):
        import quality
        rows = catalog.cards()
        changed = [dict(r) for r in rows]
        changed[0]['роль'] = 'Студент'
        with tempfile.TemporaryDirectory() as d:
            path = Path(d)/'cards.csv'
            path.write_bytes(catalog.encode(changed))
            with self.assertRaisesRegex(ValueError, 'новый код'):
                quality.plan_import(path, rows)

    def test_retry(self):
        client = transport.Client('test', Mock(return_value={'ok':False, 'parameters':None}))
        with self.assertRaises(transport.ApiFailure) as caught:
            client.receive(0)
        self.assertEqual(caught.exception.delay,5)
        self.assertEqual(transport.ApiFailure(429, 'bad').delay,5)

    def test_updates(self):
        for payload in [None, {}, [False], [{'update_id':'5'}]]:
            client = transport.Client('test', Mock(return_value={'ok':True,'result':payload}))
            with self.assertRaises(transport.ApiFailure):
                client.receive(0)

    def test_malformed(self):
        bad = [{'update_id':i,'message':m} for i,m in enumerate([1,{'chat':3},{'from':None}])]
        valid = {'update_id':8,'message':{'chat':{'id':7,'type':'private'},'text':'/start'}}
        self.assertEqual(transport.grouped(bad+[valid],0),{7:[valid['message']]})

    def test_offline_db(self):
        import sqlite3
        client=Mock()
        poll=transport.Poller(client,Mock(),Mock(side_effect=sqlite3.OperationalError()),False)
        items=[dict(chat={'id':7,'type':'private'},text=text) for text in ['Студент','Сдача отчёта']]
        self.assertEqual(poll.respond(7,items),(2,0))
        self.assertIn('Источник',client.send.call_args.args[1])

    def test_blocked(self):
        client=Mock()
        client.send.side_effect=transport.ApiFailure(403)
        poll=transport.Poller(client,Mock(),lambda:journal.connect(':memory:'),False)
        msg=dict(chat={'id':7,'type':'private'},text='Студент')
        self.assertEqual(poll.respond(7,[msg,msg]),(0,1))
        self.assertIsNone(poll.sessions.get(7))

    def test_age(self):
        with tempfile.TemporaryDirectory() as d:
            p = transport.Progress(7,Path(d))
            p.offset = 42
            p.last_update = 1
            p.write('ожидание')
            self.assertEqual(transport.Progress(7,Path(d)).offset,0)

    def test_mode(self):
        self.ask('/direct')
        msg = {'chat':{'id':7, 'type':'private'},'text':'Куда сдать отчёт?'}
        with patch('service.generate',return_value='НЕТ ДАННЫХ') as generator:
            dialog.route(msg,self.sessions,self.db,True)
            generator.assert_not_called()
            self.ask('/ai')
            dialog.route(msg,self.sessions,self.db,True)
            generator.assert_called_once()

    def test_stale(self):
        self.ask('Сдача отчёта')
        self.ask(dialog.SAVE)
        with patch('dialog.cards', return_value=[]):
            self.assertIn('В избранном — 0',self.ask('/profile'))
        self.assertFalse(self.sessions.get(7).recent)

    def test_same_role(self):
        self.ask('Сдача отчёта')
        self.ask(dialog.SAVE)
        self.ask('Студент')
        self.assertIn('Сдача отчёта',self.ask('/saved'))

    def test_find(self):
        self.ask('/find отчёт')
        self.assertIn('Сдача отчёта', self.buttons)
        self.assertIn('Проверка отчёта', self.buttons)
        self.assertNotIn('Магистратура', self.buttons)
        self.assertIn('Подходящих тем нет',self.ask('/find магистратура'))

    def test_dates(self):
        from datetime import date
        with patch('catalog.active_today',return_value=date(2026,12,13)):
            self.ask('/applicant')
            self.assertIn('19.06.2027',self.ask('/dates'))
            self.assertIn('Часы работы комиссии',self.buttons)

    def test_fallback_notice(self):
        with patch('service.generate',side_effect=TimeoutError):
            msg = {'chat':{'id':7,'type':'private'},'text':'Куда сдать отчёт?'}
            text,_ = dialog.route(msg,self.sessions,self.db,True)
            self.assertIn('Генератор недоступен',text)
            self.assertIn('двух дней',text)

    def test_expired_hours(self):
        from datetime import date
        self.ask('Абитуриент')
        with patch('catalog.active_today',return_value=date(2027, 6, 20)):
            result = self.ask('Работает ли приёмная комиссия в субботу?')
            self.assertIn('сверить', result)
            self.assertNotIn('09:30',result)

    def test_all_pages(self):
        import diagnose
        self.assertIn(str(len(catalog.cards())),diagnose.check_buttons())

    def test_acceptance(self):
        import diagnose
        self.assertIn('модель 2 — 50 из 50',diagnose.check_routing())
