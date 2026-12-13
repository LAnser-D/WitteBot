# Лансере Даниил Петрович
# Автоматизированная система поддержки студентов и абитуриентов на основе генеративного искусственного интеллекта в Telegram-боте
"""Контроль документа без подключений к Telegram."""
from io import BytesIO
import unittest
from unittest.mock import Mock
import xml.etree.ElementTree as ET
from zipfile import ZipFile

import dialog
from handout import Handout, multipart
from transport import Client


class Export(unittest.TestCase):
    def setUp(self):
        self.state = dialog.Sessions()
        self.ask('/student')

    def ask(self, command):
        return dialog.route(dict(chat=dict(type='private', id=47), text=command),
                            self.state, None, False)

    def test_document(self):
        self.ask('/topic submit')
        self.ask(dialog.SAVE)
        self.ask('/topic job')
        doc, keyboard = self.ask('/export saved')
        self.assertIsInstance(doc, Handout)
        with ZipFile(BytesIO(doc.data)) as z:
            for name in z.namelist():
                ET.fromstring(z.read(name))
            xml = z.read('word/document.xml').decode()
        self.assertIn('Сдача отчёта', xml)
        self.assertIn('Источник', xml)
        self.assertNotIn('Практика на работе', xml)
        mock = Mock(return_value=dict(ok=True, result=True))
        Client('test', mock).send(47, doc, keyboard)
        url, payload = mock.call_args.args
        self.assertTrue(url.endswith('/sendDocument'))
        data, kind = multipart(payload)
        self.assertIn('multipart/form-data', kind)
        self.assertIn(doc.data, data)

    def test_role_isolation(self):
        self.ask('/topic submit')
        self.ask(dialog.SAVE)
        self.ask('/applicant')
        for arg in ('last', 'saved'):
            self.assertIn('Нет справок', self.ask('/export '+arg)[0])

    def test_no_arbitrary_name(self):
        self.assertIn('Используйте', self.ask('/export abc.txt')[0])
