# Лансере Даниил Петрович
# Автоматизированная система поддержки студентов и абитуриентов на основе генеративного искусственного интеллекта в Telegram-боте
"""Локальное управление учебным ботом без записи токена на диск."""
import json
import os
from pathlib import Path
from queue import Queue
import re
import subprocess
import sys
import threading
import tkinter as tk
from tkinter import ttk
from urllib.error import HTTPError
from urllib.request import Request, urlopen
import webbrowser

ROOT = Path(__file__).resolve().parent


def verify(token):
    if not re.fullmatch(r'\d{5,16}:[\w-]{25,80}', token, flags=re.ASCII):
        return False, 'Вставьте только токен, целиком, без пояснений BotFather.'
    base = 'https://api.telegram.org/bot' + token + '/'
    try:
        def read(method):
            with urlopen(Request(base + method, data=b''), timeout=15) as response:
                result = json.load(response)
            return result['result']

        profile = read('getMe')
        if not profile['is_bot']:
            return False, 'Telegram не подтвердил учётную запись бота.'
        if read('getWebhookInfo')['url']:
            return False, 'У бота подключён вебхук. Выберите нового тестового бота.'
        return True, profile['username']
    except HTTPError as exc:
        if exc.code in (401, 404):
            return False, 'Telegram отклонил ключ. Проверьте токен в BotFather.'
        return False, f'Ошибка Telegram {exc.code}. Повторите позже.'
    except (OSError, ValueError, KeyError, TypeError):
        return False, 'Нет ответа Telegram. Проверьте соединение и повторите.'


class Control:
    def __init__(self, win):
        self.win = win
        self.events = Queue()
        self.process = None
        self.secret = ''
        self.user = ''
        self.connecting = False
        win.title('WitteBot • Telegram • Вставка ключа')
        win.resizable(False, False)
        win.configure(bg='white')
        win.protocol('WM_DELETE_WINDOW', self.close)
        tk.Label(win, text='  WitteBot     /     Telegram', anchor='w', bg='#17364e',
                 fg='white', font=('Segoe UI', 17, 'bold'), pady=14).pack(fill='x')
        frame = tk.Frame(win, bg='white', padx=24, pady=18)
        frame.pack()
        tk.Label(frame, text='Токен нового бота из BotFather', bg='white',
                 font=('Segoe UI', 12, 'bold')).pack(anchor='w')
        self.field = ttk.Entry(frame, width=48, show='●', font=('Segoe UI', 12))
        self.field.pack(fill='x', pady=10, ipady=6)
        self.field.bind('<Return>', lambda e: self.start())
        self.field.focus_set()
        self.field.bind('<Control-KeyPress>', self.shortcut)
        self.field.bind('<Shift-Insert>', self.paste)
        self.field.bind('<Button-3>', self.paste)
        self.paste_button = ttk.Button(frame, text='Вставить из буфера', command=self.paste)
        self.paste_button.pack(anchor='w', pady=(0, 10))
        tk.Label(frame, text='Ключ хранится только в памяти до закрытия окна.\n'
                 'После запуска бот отвечает на входящие личные сообщения.\n'
                 'Используйте новый учебный бот без чужой переписки.',
                 justify='left', bg='white', fg='#41586a', font=('Segoe UI', 10)).pack(anchor='w')
        buttons = tk.Frame(frame, bg='white')
        buttons.pack(fill='x', pady=18)
        self.start_button = tk.Button(buttons, text='Проверить и запустить',
                                      command=self.start, bg='#096860', fg='white',
                                      relief='flat', padx=14, pady=8, font=('Segoe UI', 10))
        self.start_button.pack(side='left')
        self.open_button = ttk.Button(buttons, text='Открыть чат', command=self.open,
                                      state='disabled')
        self.open_button.pack(side='left', padx=10)
        self.stop_button = ttk.Button(buttons, text='Остановить', state='disabled',
                                      command=self.stop)
        self.stop_button.pack(side='left')
        self.label = tk.Label(frame, text='Ожидаю токен.', bg='white', justify='left',
                              wraplength=480, fg='#164566', font=('Segoe UI', 11))
        self.label.pack(anchor='w')
        win.after(250, self.tick)

    def shortcut(self, event):
        if event.keycode == 86:
            return self.paste()
        if event.keycode == 65:
            self.field.selection_range(0, 'end')
            return 'break'

    def paste(self, event=None):
        # Только по явному нажатию в окне. Не печатаем содержимое буфера.
        if self.process or self.connecting:
            return 'break'
        try:
            value = self.win.clipboard_get()
        except tk.TclError:
            self.label.config(text='Скопируйте токен в BotFather и нажмите кнопку снова.')
            return 'break'
        found = re.findall(r'(?<!\d)\d{5,16}:[\w-]{25,80}(?![\w-])', value, re.ASCII)
        if len(found) != 1:
            self.label.config(text='Не найден один полный ключ. Нажмите Copy в BotFather.')
            return 'break'
        self.field.delete(0, 'end')
        self.field.insert(0, found[0])
        self.field.focus_set()
        self.label.config(text='Ключ вставлен. Нажмите «Проверить и запустить».')
        return 'break'

    def start(self):
        if self.connecting or self.process:
            return
        token = self.field.get().strip() or self.secret
        self.connecting = True
        self.field.delete(0, 'end')
        self.paste_button.configure(state='disabled')
        self.field.configure(state='disabled')
        self.start_button.config(state='disabled')
        self.label.config(text='Проверяю подключение к Telegram…')

        def worker():
            self.events.put((*verify(token), token))

        threading.Thread(target=worker, daemon=True).start()

    def open(self):
        if self.user:
            webbrowser.open('https://t.me/' + self.user)

    def tick(self):
        while not self.events.empty():
            ok, text, token = self.events.get()
            self.connecting = False
            if ok:
                self.secret = token
                self.user = text
                env = dict(os.environ, TELEGRAM_BOT_TOKEN=token)
                # В командной строке процесса токен отсутствует.
                self.process = subprocess.Popen(
                    [sys.executable, str(ROOT / 'main.py'), '--telegram'],
                    cwd=ROOT, env=env, creationflags=subprocess.CREATE_NO_WINDOW,
                    stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
                self.open_button.config(state='normal')
                self.stop_button.config(state='normal')
                self.label.config(text=f'@{text} • ключ подтверждён. Откройте чат и нажмите «Старт».')
            else:
                self.secret = ''
                self.label.config(text=text)
                self.reset()
        if self.process and self.process.poll() is not None:
            code = self.process.returncode
            self.label.config(text={41: 'Токен перестал действовать.',
                                    49: 'Уже работает другая копия бота.'}.get(
                                        code, 'Бот завершил работу. Проверьте зависимости.'))
            self.reset()
        self.win.after(300, self.tick)

    def reset(self):
        self.process = None
        self.paste_button.configure(state='normal')
        self.field.configure(state='normal')
        self.open_button.config(state='disabled')
        self.stop_button.config(state='disabled')
        self.start_button.config(state='normal', text='Запустить снова' if self.secret
                                 else 'Проверить и запустить')

    def stop(self):
        if self.process:
            self.process.terminate()
            self.process.wait(timeout=5)
        self.reset()
        self.label.config(text='Бот остановлен. Для удаления ключа из памяти закройте окно.')

    def close(self):
        self.stop()
        self.secret = ''
        self.win.destroy()


if __name__ == '__main__':
    window = tk.Tk()
    Control(window)
    window.attributes('-topmost', True)
    window.after(1600, lambda: window.attributes('-topmost', False))
    window.mainloop()
