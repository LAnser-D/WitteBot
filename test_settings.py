# Лансере Даниил Петрович
# Автоматизированная система поддержки студентов и абитуриентов на основе генеративного искусственного интеллекта в Telegram-боте
"""Параметры диалога и изоляция пользователей."""
import unittest
from unittest.mock import patch

from dialog import Sessions, route


class Preferences(unittest.TestCase):
    def setUp(self):
        self.sessions = Sessions()
        self.ask('/student')

    def ask(self, text, key=1):
        msg = {'chat': {'type': 'private', 'id': key}, 'text': text}
        return route(msg, self.sessions, None)

    def test_switches(self):
        self.assertIn('Лансере', self.ask('/help')[0])
        for cmd in ['/model 2', '/feedback off', '/track off', '/columns 1', '/generation off']:
            self.assertIn('Настройки', self.ask(cmd)[0])
        with patch('service.answer', return_value=('Ответ', 'submit', 'карточка')) as mock:
            _, keyboard = self.ask('Как сдать отчёт?')
            mock.assert_called_once_with('Как сдать отчёт?', 'Студент', 2, False, None)
        self.assertNotIn('Полезно', str(keyboard))
        self.assertFalse(self.sessions.get(1).recent)

    def test_history(self):
        self.ask('/topic submit')
        self.ask('/track off')
        self.assertFalse(self.sessions.get(1).recent)
        self.ask('/track on')
        self.ask('/topic submit')
        self.assertEqual(list(self.sessions.get(1).recent), ['submit'])

    def test_page(self):
        self.ask('/columns 1')
        text, menu = self.ask('/page 2')
        self.assertIn('страница 2', text)
        self.assertEqual(len(menu['keyboard'][0]), 1)
        for bad in ['0', '-1', '10', '²', '1'*4500]:
            self.assertIn('Укажите', self.ask('/page '+bad)[0])

    def test_preferences_local(self):
        self.ask('/model 2')
        self.ask('/student', 2)
        self.assertEqual(self.sessions.get(2).model, 1)
        self.ask('/model 3')
        self.assertEqual(self.sessions.get(1).model, 2)
        self.ask('/reset')
        self.ask('/student')
        self.assertEqual(self.sessions.get(1).model, 1)
