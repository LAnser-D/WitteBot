# Лансере Даниил Петрович
# Автоматизированная система поддержки студентов и абитуриентов на основе генеративного искусственного интеллекта в Telegram-боте
"""Проверка источников, импорт справочника и разбор спорных вопросов."""
from pathlib import Path
import tkinter as tk
from tkinter import filedialog, messagebox, ttk

import catalog
import quality
from service import rank, normalize_query, answer
from train import COLUMNS, features


def table(parent, columns, rows):
    box = ttk.Frame(parent)
    box.pack(fill='both', expand=True, pady=8)
    grid = ttk.Treeview(box, columns=list(columns), show='headings',
                        selectmode='browse', height=rows)
    for key, width in columns.items():
        grid.column(key, width=width, minwidth=56)
        grid.heading(key, text=key)
    scroll = ttk.Scrollbar(box, orient='vertical', command=grid.yview)
    scroll.pack(side='right', fill='y')
    grid.configure(yscrollcommand=scroll.set)
    grid.pack(fill='both', expand=True)
    return grid


def display(text, content):
    text.configure(state='normal')
    text.delete('1.0', 'end')
    text.insert('end', content)
    text.configure(state='disabled')


class Review(ttk.Frame):
    def __init__(self, parent, editor):
        super().__init__(parent, padding=12)
        self.editor = editor
        self.rows = []
        self.proposed = []
        self.version = ''
        self.changes = []
        self.findings = []
        self.notice = tk.StringVar()
        box = ttk.Frame(self)
        box.pack(fill='x')
        self.replace = tk.BooleanVar(value=False)
        for label, command in [('Проверить', self.scan), ('Выгрузить CSV', self.export),
                               ('Открыть CSV', self.load)]:
            ttk.Button(box, text=label, command=command).pack(side='left', padx=(0, 6))
        ttk.Checkbutton(box, text='Заменить все при загрузке', variable=self.replace,
                        command=self.scan).pack(side='left', padx=8)
        self.apply = ttk.Button(box, text='Применить изменения', command=self.commit)
        self.apply.pack(side='right')
        ttk.Label(self, textvariable=self.notice, foreground='#174f69').pack(anchor='w', pady=6)
        self.table = table(self, {'Тип': 140, 'Код': 120, 'Описание': 502, 'Связано': 116}, 10)
        self.table.bind('<<TreeviewSelect>>', self.show)
        self.details = tk.Text(self, height=12, wrap='word', font=('Segoe UI', 10),
                               relief='flat', padx=10, pady=10)
        self.details.pack(fill='both', expand=True)
        self.scan()

    def prepare(self):
        self.rows, self.version = catalog.snapshot()
        self.table.delete(*self.table.get_children())
        self.changes.clear()
        self.findings.clear()
        self.proposed = []
        self.apply.config(state='disabled')
        display(self.details, '')

    def scan(self):
        try:
            self.prepare()
            self.findings = quality.audit(self.rows)
        except (ValueError, OSError) as exc:
            messagebox.showerror('Ошибка проверки', str(exc), parent=self)
            return
        for i, finding in enumerate(self.findings):
            self.table.insert('', 'end', iid=str(i), values=(
                finding.level, finding.code, finding.message, finding.related))
        self.notice.set(f'Проверено карточек — {len(self.rows)}. Замечаний — {len(self.findings)}.')
        display(self.details, 'Замечания помогают сверить поисковые слова и сроки. '
                'Актуальность правил нужно подтвердить по источнику вручную.')

    def show(self, _):
        selection = self.table.selection()
        if not selection:
            return
        index = int(selection[0])
        if self.changes:
            code = self.changes[index][1]
            content = quality.detail(self.rows, self.proposed, code)
        else:
            issue = self.findings[index]
            cards = quality.keyed(self.rows)
            parts = []
            for key in (issue.code, issue.related):
                if key:
                    row = cards[key]
                    parts.extend([row['название'], row['запрос'], row['ответ'],
                                  row['источник'], ''])
            content = '\n'.join(parts)
        display(self.details, content)

    def export(self):
        choice = filedialog.asksaveasfilename(parent=self, initialfile='Карточки.csv',
                                              defaultextension='.csv')
        if not choice:
            return
        try:
            rows, _ = catalog.snapshot()
            count = quality.save_copy(Path(choice), rows)
        except (OSError, ValueError) as exc:
            messagebox.showerror('Ошибка экспорта', str(exc), parent=self)
            return
        self.notice.set(f'Выгружено карточек — {count}.')

    def load(self):
        choice = filedialog.askopenfilename(parent=self, filetypes=[('Справочник', '*.csv')])
        if not choice:
            return
        try:
            self.prepare()
            self.proposed, self.changes = quality.plan_import(
                Path(choice), self.rows, self.replace.get())
        except (ValueError, OSError) as exc:
            self.notice.set('Импорт отменён. Рабочие данные сохранены.')
            messagebox.showerror('Ошибка загрузки', str(exc), parent=self)
            return
        for i, change in enumerate(self.changes):
            self.table.insert('', 'end', iid=str(i), values=(*change, ''))
        count = len(self.changes)
        self.notice.set(f'Предложено изменений — {count}. Проверьте их до применения.')
        if count:
            self.apply.config(state='normal')
            self.table.selection_set('0')

    def commit(self):
        if not self.changes or not self.editor.discard():
            return
        count = sum(1 for change in self.changes if change[0] == 'Удаление')
        if not messagebox.askyesno('Применить новую версию',
                                   f'Изменений — {len(self.changes)}, удалений — {count}. Продолжить?',
                                   parent=self):
            return
        try:
            catalog.save(self.proposed, self.version)
        except (ValueError, OSError) as exc:
            messagebox.showerror('Изменения не внесены', str(exc), parent=self)
            return
        self.editor.original = {}
        self.editor.reload()
        self.scan()


class SearchLab(ttk.Frame):
    def __init__(self, parent):
        super().__init__(parent, padding=14)
        self.entries = []
        self.hint = tk.StringVar()
        top = ttk.Frame(self)
        top.pack(fill='x')
        self.role = ttk.Combobox(top, values=catalog.ROLES, width=16, state='readonly')
        self.role.current(0)
        self.role.pack(side='left')
        self.text = ttk.Entry(top, font=('Segoe UI', 12))
        self.text.insert(0, 'Не успел вовремя сдать отчёт')
        self.text.pack(side='left', expand=True, fill='x', padx=8)
        self.text.bind('<Return>', lambda _: self.search())
        ttk.Button(top, text='Сравнить', command=self.search).pack(side='right')
        ttk.Label(self, textvariable=self.hint, foreground='#214962', wraplength=890).pack(
            anchor='w', pady=8)
        self.list = table(self, {'Кандидат': 240, 'Совпадения': 100, 'Регрессия': 110,
                                 'Сеть': 100, 'Позиция 1 / 2': 125}, 6)
        self.list.bind('<<TreeviewSelect>>', self.detail)
        bottom = ttk.Panedwindow(self, orient='horizontal')
        bottom.pack(fill='both', expand=True)
        left = ttk.Frame(bottom)
        right = ttk.Frame(bottom)
        bottom.add(left, weight=2)
        bottom.add(right, weight=3)
        self.features = table(left, {'Признак': 215, 'Число': 100}, 12)
        self.info = tk.Text(right, width=39, height=12, wrap='word',
                            relief='flat', font=('Segoe UI', 11), padx=12, pady=8)
        self.info.pack(fill='both', expand=True, pady=8)
        display(self.info, 'Сравнение выполняется локально без записи вопроса и вызова Qwen3. '
                'Больше совпадений даёт более высокую позицию. Оценка модели разрешает равенство.')

    def search(self):
        self.entries.clear()
        for panel in (self.list, self.features):
            panel.delete(*panel.get_children())
        display(self.info, '')
        role = self.role.get()
        question = self.text.get().strip()
        try:
            result, code, _ = answer(question, role, 1, False)
            if code in ('private', 'length'):
                self.hint.set(result)
                return
            first = rank(question, role, 1)
            second = rank(question, role, 2)
        except (OSError, ValueError) as exc:
            messagebox.showerror('Поиск недоступен', str(exc), parent=self)
            return
        if not first:
            self.hint.set('Кандидатов нет. Проверьте роль и словарь карточек.')
            return
        query = normalize_query(question, role)
        self.hint.set('Учитываемые слова — ' + query[:170])
        network = {item[2]['код']: (i+1, item[1]) for i, item in enumerate(second)}
        for i, (hits, value, row) in enumerate(first):
            number, other = network[row['код']]
            vector = features(query, row['запрос'])
            self.entries.append((row, vector))
            self.list.insert('', 'end', iid=str(i), values=(
                row['название'], hits, f'{value:.4f}', f'{other:.4f}', f'{i+1} / {number}'))
        self.list.selection_set('0')

    def detail(self, _):
        chosen = self.list.selection()
        if not chosen:
            return
        row, vector = self.entries[int(chosen[0])]
        self.features.delete(*self.features.get_children())
        for name, value in zip(COLUMNS, vector):
            self.features.insert('', 'end', values=(name.replace('_', ' '), f'{value:.4f}'))
        display(self.info, '\n\n'.join([row['название'], row['запрос'], row['ответ'],
                                        row['источник']]))
