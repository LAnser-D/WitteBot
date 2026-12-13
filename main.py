# Лансере Даниил Петрович
# Автоматизированная система поддержки студентов и абитуриентов на основе генеративного искусственного интеллекта в Telegram-боте
"""Запуск стенда без токена или Telegram-бота с флагом --telegram."""
import json
import os
import sqlite3
import sys
import threading
from queue import Queue

from service import ROOT, ROLES, answer, telegram


class Demo:
    def __init__(self, window):
        import tkinter as tk
        from tkinter import ttk
        self.window = window
        self.queue = Queue()
        window.title('МУИВ   /   Стенд проверки Telegram-бота')
        window.geometry('860x610')
        window.minsize(840, 590)
        window.configure(bg='#eff3f8')
        tk.Label(window, text='  Витте   /   Помощник по вопросам университета',
                 bg='#152f49', fg='white', font=('Segoe UI', 18, 'bold'),
                 anchor='w', pady=14).pack(fill='x')
        panel = tk.Frame(window, bg='#eff3f8')
        panel.pack(fill='x', padx=24, pady=16)
        self.role = ttk.Combobox(panel, values=ROLES, state='readonly', width=16,
                                 font=('Segoe UI', 12))
        self.role.current(0)
        self.role.pack(side='left')
        self.model = ttk.Combobox(panel, values=['Логистическая регрессия', 'Нейронная сеть'],
                                  state='readonly', width=25, font=('Segoe UI', 12))
        self.model.current(0)
        self.model.pack(side='left', padx=12)
        self.model.bind('<<ComboboxSelected>>', self.metrics)
        self.llm = tk.BooleanVar(value=True)
        tk.Checkbutton(panel, text='Генерация Qwen3', variable=self.llm,
                       bg='#eff3f8', font=('Segoe UI', 11)).pack(side='left')
        self.question = ttk.Entry(window, font=('Segoe UI', 13))
        self.question.pack(fill='x', padx=24, ipady=7)
        self.question.insert(0, 'Куда загрузить отчёт по практике?')
        self.question.bind('<Return>', lambda e: self.submit())
        actions = tk.Frame(window, bg='#eff3f8')
        actions.pack(fill='x', padx=24, pady=12)
        self.buttons = []
        for label, cmd in [('Получить ответ', self.submit),
                           ('Обучить модели поиска', self.retrain),
                           ('Статистика', self.statistics),
                           ('Данные', self.dataset)]:
            button = tk.Button(actions, text=label, command=cmd, bg='#106d68',
                               fg='white', relief='flat', padx=14, pady=6,
                               font=('Segoe UI', 11))
            button.pack(side='left', padx=(0, 12))
            self.buttons.append(button)
        self.result = tk.Text(window, font=('Segoe UI', 12), bg='white',
                              fg='#152f49', wrap='word', relief='flat',
                              padx=18, pady=14, height=9)
        self.result.pack(fill='both', expand=True, padx=24)
        self.info = tk.Label(window, bg='#eff3f8', fg='#152f49',
                             font=('Segoe UI', 11), anchor='w')
        self.info.pack(fill='x', padx=24, pady=14)
        self.busy = False
        self.external = {}
        self.metrics()
        self.show('Не вводите личные данные. Выберите роль и задайте вопрос.')
        self.window.after(100, self.tick)

    def metrics(self, event=None):
        data = json.loads((ROOT / 'metrics.json').read_text('utf8'))
        row = data[self.model.current()]['test']
        label = 'Поиск по фрагментам'
        if self.model.current() in self.external:
            _, row = self.external[self.model.current()]
            label = 'Файл NPZ • тест проекта'
        self.info.config(text=f"{label}    •    Верных решений {row['accuracy']:.2%}"
                         f"    •    F1 {row['f1']:.3f}    •    Проверено пар {row['n']}")

    def show(self, text):
        self.result.config(state='normal')
        self.result.delete('1.0', 'end')
        self.result.insert('end', text)
        self.result.config(state='disabled')

    def launch(self, func):
        if self.busy:
            return
        self.busy = True
        self.show('Выполняется запрос…')
        for button in self.buttons:
            button.config(state='disabled')
        for widget in (self.model, self.role, self.question):
            widget.config(state='disabled')

        def worker():
            try:
                self.queue.put(func())
            except Exception as exc:
                self.queue.put('Ошибка обработки — ' + type(exc).__name__)

        threading.Thread(target=worker, daemon=True).start()

    def tick(self):
        if not self.queue.empty():
            self.show(self.queue.get())
            self.busy = False
            for button in self.buttons:
                button.config(state='normal')
            self.question.config(state='normal')
            for widget in (self.model, self.role):
                widget.config(state='readonly')
            self.metrics()
        self.window.after(100, self.tick)

    def submit(self):
        args = self.question.get(), self.role.get(), self.model.current()+1, self.llm.get()

        def process():
            db = sqlite3.connect(ROOT / 'events.sqlite')
            try:
                # Отдельные эксперименты не попадают в журнал рабочих моделей.
                external = self.external.get(args[2]-1)
                if external:
                    text, code, status = answer(*args, params=external[0])
                else:
                    text, code, status = answer(*args, db=db)
                return 'Режим — ' + status + '\n\n' + text
            finally:
                db.close()

        self.launch(process)

    def retrain(self):
        from train import train

        def process():
            train()
            self.external.clear()
            return 'Обучение завершено. Веса и показатели обновлены.'

        self.launch(process)

    def dataset(self):
        from data_panel import open_panel
        open_panel(self)

    def statistics(self):
        db = sqlite3.connect(ROOT / 'events.sqlite')
        try:
            rows = db.execute('SELECT role,status,COUNT(*) FROM events GROUP BY role,status')
            self.show('\n'.join(f'{role}    {mode}    {n}' for role, mode, n in rows))
        except sqlite3.OperationalError:
            self.show('Пока нет записей.')
        finally:
            db.close()


if __name__ == '__main__':
    if '--telegram' in sys.argv:
        token = os.environ.get('TELEGRAM_BOT_TOKEN')
        if not token:
            sys.exit('Задайте TELEGRAM_BOT_TOKEN в окружении. Не сохраняйте его в проекте.')
        telegram(token)
    else:
        import tkinter as tk
        window = tk.Tk()
        Demo(window)
        window.mainloop()
