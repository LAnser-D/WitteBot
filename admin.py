# Лансере Даниил Петрович
# Автоматизированная система поддержки студентов и абитуриентов на основе генеративного искусственного интеллекта в Telegram-боте
"""Локальный редактор справочника и просмотр агрегированной статистики."""
from datetime import date
from pathlib import Path
import tkinter as tk
from tkinter import filedialog, messagebox, ttk

import catalog
import journal
from download import ROOT

LABELS = {
    'код': 'Постоянный код',
    'роль': 'Аудитория',
    'название': 'Название кнопки',
    'запрос': 'Поисковые фразы',
    'ответ': 'Текст справки',
    'источник': 'Источник',
    'с': 'Действует с',
    'по': 'Действует по',
}


def tree(parent, columns, height=12):
    holder = ttk.Frame(parent)
    holder.pack(fill='both', expand=True, pady=6)
    widget = ttk.Treeview(holder, show='headings', height=height, selectmode='browse',
                          columns=[name for name, width in columns])
    for name, width in columns:
        widget.heading(name, text=name)
        widget.column(name, width=width, minwidth=45, anchor='w')
    scrollbar = ttk.Scrollbar(holder, orient='vertical', command=widget.yview)
    widget.configure(yscrollcommand=scrollbar.set)
    scrollbar.pack(side='right', fill='y')
    widget.pack(side='left', fill='both', expand=True)
    return widget


def combo(parent, options, width, callback):
    field = ttk.Combobox(parent, values=options, state='readonly', width=width)
    field.current(0)
    field.pack(side='left', padx=(0, 8))
    field.bind('<<ComboboxSelected>>', lambda event: callback())
    return field


def action(parent, text, callback):
    button = ttk.Button(parent, text=text, command=callback)
    button.pack(side='left', padx=(0, 6))
    return button


def fill(widget, value):
    if isinstance(widget, tk.Text):
        widget.delete('1.0', 'end')
        widget.insert('1.0', value)
    elif isinstance(widget, ttk.Combobox):
        widget.set(value)
    else:
        widget.delete(0, 'end')
        widget.insert(0, value)


def read(widget):
    if isinstance(widget, tk.Text):
        return widget.get('1.0', 'end-1c').strip()
    return widget.get().strip()


class Editor(ttk.Frame):
    def __init__(self, parent):
        super().__init__(parent, padding=12)
        self.version = ''
        self.rows = []
        self.active = None
        self.fields = {}
        self.original = {}
        self.message = tk.StringVar()
        self.query = tk.StringVar()
        bar = ttk.Frame(self)
        bar.pack(fill='x')
        ttk.Label(bar, text='Найти').pack(side='left', padx=(0, 6))
        ttk.Entry(bar, width=25, textvariable=self.query).pack(side='left', padx=(0, 8))
        self.role = combo(bar, ('Все роли', *catalog.ROLES), 15, self.refresh)
        self.state_filter = combo(bar, ('Все сроки', 'Активные', 'Вне срока'), 14, self.refresh)
        action(bar, 'Перечитать', self.reload)
        action(bar, 'Версии', self.backups)
        action(bar, 'Новая тема', self.create)
        body = ttk.Panedwindow(self, orient='horizontal')
        body.pack(fill='both', expand=True, pady=8)
        left = ttk.Frame(body)
        right = ttk.Frame(body, padding=(16, 0, 0, 0))
        body.add(left, weight=2)
        body.add(right, weight=3)
        self.list = tree(left, [('Тема', 206), ('Роль', 100), ('Статус', 90)])
        self.list.tag_configure('inactive', foreground='#9b4416')
        self.list.bind('<<TreeviewSelect>>', self.selection)
        right.columnconfigure(1, weight=1)
        for i, (key, title) in enumerate(LABELS.items()):
            ttk.Label(right, text=title).grid(row=i, column=0, sticky='nw', pady=7, padx=(0, 8))
            if key == 'роль':
                item = ttk.Combobox(right, values=catalog.ROLES, state='readonly')
            elif key in ('ответ', 'запрос', 'источник'):
                item = tk.Text(right, width=38, height=6 if key == 'ответ' else 3,
                               wrap='word', font=('Segoe UI', 10), relief='solid',
                               borderwidth=1, padx=6, pady=5, undo=True)
                if key == 'ответ':
                    right.rowconfigure(i, weight=1)
            else:
                item = ttk.Entry(right)
            item.grid(row=i, column=1, sticky='nsew', pady=4)
            self.fields[key] = item
        ttk.Label(right, text='Сроки необязательны. Формат даты — ГГГГ-ММ-ДД.',
                  foreground='#445969').grid(row=8, columnspan=2, sticky='w', pady=6)
        buttons = ttk.Frame(right)
        buttons.grid(row=9, columnspan=2, sticky='w', pady=4)
        action(buttons, 'Сохранить', self.save)
        action(buttons, 'Как увидит студент', self.preview)
        action(buttons, 'Удалить', self.delete)
        ttk.Label(self, textvariable=self.message, foreground='#195f56').pack(anchor='w')
        self.query.trace_add('write', lambda *_: self.refresh())
        self.reload()

    def collect(self):
        return {key: read(field) for key, field in self.fields.items()}

    def discard(self):
        if not self.original or self.original == self.collect():
            return True
        return messagebox.askyesno('Есть изменения', 'Оставить изменения без сохранения?',
                                   parent=self)

    def reload(self):
        if not self.discard():
            return
        try:
            self.rows, self.version = catalog.snapshot()
        except (OSError, ValueError) as exc:
            messagebox.showerror('Ошибка загрузки', str(exc), parent=self)
            return
        self.active = None
        self.original = {}
        self.refresh()
        visible = self.list.get_children()
        if visible:
            self.list.selection_set(visible[0])
            self.load(visible[0])
        else:
            self.load(None)

    def refresh(self):
        search = self.query.get().strip().casefold()
        role = self.role.get()
        state = self.state_filter.current()
        self.list.delete(*self.list.get_children())
        for row in self.rows:
            if self.role.current() and role != row['роль']:
                continue
            if search and search not in ' '.join(row.values()).casefold():
                continue
            active = catalog.valid_on(row)
            if state == 1 and not active:
                continue
            if state == 2 and active:
                continue
            label = 'Активна' if active else 'Вне срока'
            self.list.insert('', 'end', iid=row['код'],
                             values=(row['название'], row['роль'], label),
                             tags=() if active else ('inactive',))
        if self.active and self.list.exists(self.active):
            self.list.selection_set(self.active)
            self.list.see(self.active)
        count = len(self.list.get_children())
        self.message.set(f'Показано тем {count} из {len(self.rows)}')

    def selection(self, _):
        keys = self.list.selection()
        if not keys or keys[0] == self.active:
            return
        if not self.discard():
            if self.active and self.list.exists(self.active):
                self.list.selection_set(self.active)
            else:
                self.list.selection_remove(*keys)
            return
        self.load(keys[0])

    def load(self, key):
        self.active = key
        row = next((r for r in self.rows if r['код'] == key), {'роль': catalog.ROLES[0]})
        self.fields['код'].configure(state='normal')
        for field, widget in self.fields.items():
            fill(widget, row.get(field, ''))
        if key:
            self.fields['код'].configure(state='readonly')
        self.original = self.collect()

    def create(self):
        if self.discard():
            self.list.selection_remove(*self.list.selection())
            self.load(None)
            self.fields['код'].focus_set()

    def commit(self, rows, key):
        try:
            self.version = catalog.save(rows, self.version)
        except (OSError, ValueError) as exc:
            messagebox.showerror('Не удалось сохранить', str(exc), parent=self)
            return
        self.rows = rows
        self.load(key)
        self.refresh()
        self.message.set('Сохранено. Бот перечитает справочник при следующем запросе.')

    def save(self):
        try:
            row = catalog.clean(self.collect())
        except ValueError as exc:
            messagebox.showerror('Проверьте карточку', str(exc), parent=self)
            return
        if self.active and any(r['код'] == self.active and r['роль'] != row['роль']
                               for r in self.rows):
            messagebox.showerror('Смена роли', 'Создайте новую тему с отдельным кодом.', parent=self)
            return
        if self.active is None:
            rows = self.rows + [row]
        else:
            rows = [row if r['код'] == self.active else r for r in self.rows]
        self.commit(rows, row['код'])

    def preview(self):
        try:
            row = catalog.clean(self.collect())
        except ValueError as exc:
            messagebox.showerror('Проверьте карточку', str(exc), parent=self)
            return
        from service import render
        message = render('', row, 1, False, None)[0]
        if not catalog.valid_on(row):
            message = 'Сейчас справка недоступна.\n\n' + message
        messagebox.showinfo(row['название'], message, parent=self)

    def delete(self):
        if not self.active:
            return
        if not messagebox.askyesno('Удалить тему', 'Убрать выбранную тему из справочника?',
                                   parent=self):
            return
        rows = [row for row in self.rows if row['код'] != self.active]
        if rows:
            self.commit(rows, rows[0]['код'])

    def backups(self):
        choices = catalog.versions()
        if not choices:
            messagebox.showinfo('Версии', 'Копия создаётся при первом изменении.', parent=self)
            return
        top = tk.Toplevel(self)
        top.title('Предыдущие версии')
        box = tk.Listbox(top, width=48, height=10)
        box.pack(padx=14, pady=12)
        for file in choices:
            box.insert('end', file.stem + ' UTC')
        box.selection_set(0)

        def apply():
            selection = box.curselection()
            if not selection or not self.discard():
                return
            if not messagebox.askyesno('Вернуть версию', 'Заменить справочник выбранной копией?',
                                       parent=top):
                return
            try:
                catalog.restore(choices[selection[0]], self.version)
            except (ValueError, OSError) as exc:
                messagebox.showerror('Ошибка восстановления', str(exc), parent=top)
                return
            top.destroy()
            self.original = {}
            self.reload()

        ttk.Button(top, text='Восстановить', command=apply).pack(pady=8)


class Dashboard(ttk.Frame):
    def __init__(self, parent):
        super().__init__(parent, padding=14)
        self.data = {}
        panel = ttk.Frame(self)
        panel.pack(fill='x')
        self.period = combo(panel, ['За всё время', 'Сегодня', '7 дней', '30 дней'], 18, self.refresh)
        self.role = combo(panel, ['Все роли', *catalog.ROLES], 17, self.refresh)
        action(panel, 'Обновить', self.refresh)
        action(panel, 'Экспорт CSV', self.export)
        stats = ttk.Frame(self)
        stats.pack(fill='x', pady=14)
        self.summary = ttk.Label(stats, width=34, font=('Segoe UI', 11))
        self.summary.pack(side='left')
        self.graph = tk.Canvas(stats, bg='white', height=225, highlightthickness=0)
        self.graph.pack(side='left', expand=True, fill='x')
        self.graph.bind('<Configure>', lambda _: self.plot())
        self.list = tree(self, [('Дата UTC', 112), ('Роль', 118), ('Модель', 82),
                               ('Тема', 245), ('Режим', 150), ('Количество', 104)])
        self.refresh()

    def refresh(self):
        days = [None, 1, 7, 30][self.period.current()]
        role = self.role.get() if self.role.current() else None
        db = journal.connect()
        try:
            self.data = journal.report(db, days, role)
        finally:
            db.close()
        self.labels = {row['код']: row['название'] for row in catalog.snapshot()[0]}
        self.labels.update(unknown='Вне справочника', private='Ограничение ввода')
        self.summary.configure(text=journal.summary(self.data))
        self.list.delete(*self.list.get_children())
        for day, role, model, code, mode, count in self.data['rows']:
            self.list.insert('', 'end', values=(day, role, model,
                                                self.labels.get(code, code), mode, count))
        self.plot()

    def plot(self):
        graph = self.graph
        graph.delete('all')
        top = journal.top_topics(self.data, self.labels, 7)
        if not top:
            graph.create_text(18, 32, anchor='w', text='Нет данных для построения диаграммы.')
            return
        width = max(40, graph.winfo_width()-268)
        for index, (name, count) in enumerate(top):
            y = 21+index*30
            graph.create_text(12, y, anchor='w', text=name[:27], font=('Segoe UI', 10))
            end = 215+width*count/top[0][1]
            graph.create_rectangle(215, y-7, end, y+7, fill='#137368', outline='')
            graph.create_text(end+6, y, anchor='w', text=count)

    def export(self):
        path = filedialog.asksaveasfilename(parent=self, defaultextension='.csv',
                                            initialfile='Сводка обращений.csv')
        if path:
            try:
                count = journal.export_csv(path, self.data)
                messagebox.showinfo('Экспорт', f'Выгружено строк — {count}', parent=self)
            except OSError as exc:
                messagebox.showerror('Ошибка записи', str(exc), parent=self)


def open_panel(window):
    window.title('WitteBot • Управление справочником')
    window.geometry('1050x730')
    window.minsize(920, 650)
    tk.Label(window, text='   WitteBot     /     Управление справочником',
             bg='#17364e', fg='white', font=('Segoe UI', 16, 'bold'),
             anchor='w', pady=13).pack(fill='x')
    tabs = ttk.Notebook(window)
    tabs.pack(fill='both', expand=True, padx=12, pady=12)
    editor = Editor(tabs)
    stats = Dashboard(tabs)
    from review_panel import Review, SearchLab
    review = Review(tabs, editor)
    lab = SearchLab(tabs)
    tabs.add(editor, text='  Карточки  ')
    tabs.add(stats, text='  Обращения и оценки  ')
    tabs.add(review, text='  Контроль и импорт  ')
    tabs.add(lab, text='  Разбор поиска  ')
    from model_panel import ModelPanel
    tabs.add(ModelPanel(tabs), text='  Модели и ошибки  ')
    tabs.bind('<<NotebookTabChanged>>', lambda _: stats.refresh() if tabs.index('current') == 1 else None)
    window.protocol('WM_DELETE_WINDOW', lambda: window.destroy() if editor.discard() else None)
    return editor


if __name__ == '__main__':
    window = tk.Tk()
    open_panel(window)
    window.mainloop()
