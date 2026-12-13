# Лансере Даниил Петрович
# Автоматизированная система поддержки студентов и абитуриентов на основе генеративного искусственного интеллекта в Telegram-боте
"""Интерактивное сравнение классификаторов на отложенных контекстах."""
import json
import tkinter as tk
from tkinter import ttk, filedialog, messagebox
import csv

import numpy as np

from evaluation import Dataset, calibration, confusion, load_model, ranking
from train import ROOT, score

NAMES = ['Логистическая регрессия', 'Сеть 16 × 8']
COLORS = ['#18639a', '#b54f18']
DARK = '#17364e'
GRID = '#d2dde3'


class Experiment:
    """Загружает контрольные строки один раз, затем меняет только порог."""
    def __init__(self):
        full = Dataset.load()
        _, self.sample = full.split()
        self.probabilities = []
        self.pairs = []
        self.buckets = []
        for number in (1, 2):
            params = load_model(number)
            predictions = score(params, self.sample.x)
            self.probabilities.append(predictions)
            self.pairs.append(ranking(self.sample, predictions))
            self.buckets.append(calibration(self.sample.y, predictions))
        self.curves = json.loads((ROOT / 'curves.json').read_text('utf8'))
        for name in ('network', 'linear14'):
            if not self.curves.get(name):
                raise ValueError('Для графика необходимы результаты analysis.py.')

    def at(self, threshold):
        return [confusion(self.sample.y, p, threshold) for p in self.probabilities]

    def mistakes(self, index, threshold, kind):
        y = self.sample.y
        values = self.probabilities[index]
        selected = values >= threshold
        if kind == 'Ложная выдача':
            mask = selected & (y == 0)
        elif kind == 'Пропуск':
            mask = ~selected & (y == 1)
        else:
            mask = selected != y
        indexes = np.where(mask)[0]
        # Выше показываем наиболее уверенные ошибки модели.
        indexes = sorted(indexes, key=lambda i: abs(float(values[i])-threshold), reverse=True)
        for i in indexes:
            question, group = self.sample.matrix[i, :2]
            yield (int(question), int(group), int(y[i]), int(selected[i]),
                   round(float(values[i]), 5), round(float(self.probabilities[1-index][i]), 5))

    def explain_pair(self, question, group):
        from train import COLUMNS
        matrix = self.sample.matrix
        matched = np.where((matrix[:, 0] == question) & (matrix[:, 1] == group))[0]
        if len(matched) != 2:
            raise ValueError('Не удалось однозначно определить пару.')
        neg, pos = matched
        params = load_model(1)
        mean, scale, weights, bias = params
        x0 = self.sample.x[neg]
        x1 = self.sample.x[pos]
        # Разность логитов линейной модели равна сумме вкладов признаков.
        # Смещение и среднее при вычитании сокращаются.
        difference = ((x1-x0)/scale)*weights.ravel()
        order = np.argsort(-np.abs(difference))
        rows = []
        for i in order:
            rows.append((COLUMNS[i].replace('_', ' '), float(x0[i]),
                         float(x1[i]), float(difference[i])))
        answers = []
        for name, probabilities in zip(NAMES, self.probabilities):
            first = float(probabilities[neg])
            second = float(probabilities[pos])
            answers.append((name, first, second))
        return rows, answers, float(difference.sum())

    def series(self, mode, index):
        if mode == 'Порог и качество':
            points = []
            for step in range(1, 100):
                threshold = step / 100
                pair = self.at(threshold)
                points.append((threshold, pair[0]['f1'], pair[1]['f1']))
            return 'Порог', 'F1', NAMES, points
        if mode == 'Калибровка':
            points = []
            for item in self.buckets[index]['bins']:
                x = item['confidence']
                points.append((x, item['frequency'], x))
            return 'Средняя оценка', 'Доля ответов с меткой 1', ['Наблюдения', 'Идеальное совпадение'], points
        key = ('linear14', 'network')[index]
        loss = mode == 'Потеря по эпохам'
        suffix = '_loss' if loss else ''
        points = [(row['epoch'], row['train'+suffix], row['validation'+suffix])
                  for row in self.curves[key]]
        label = 'Перекрёстная энтропия' if loss else 'Доля верных решений'
        return 'Эпоха', label, ['Обучение', 'Валидация'], points


class Chart(tk.Canvas):
    def __init__(self, parent):
        super().__init__(parent, bg='white', highlightthickness=0, height=250, width=475)
        self.current = None
        self.threshold = .5
        self.positions = []
        self.bind('<Configure>', self.redraw)
        self.bind('<Motion>', self.tooltip)
        self.bind('<Leave>', lambda _: self.delete('tip'))

    def set_series(self, data):
        self.current = data
        self.redraw()

    def redraw(self, _=None):
        self.delete('all')
        self.positions.clear()
        w, h = self.winfo_width(), self.winfo_height()
        if not self.current or w < 200 or h < 140:
            return
        xname, yname, names, data = self.current
        left, right = 58, w-22
        top, bottom = 52, h-41
        x0, x1 = data[0][0], data[-1][0]
        values = [v for row in data for v in row[1:]]
        low = max(0, min(values)-.02)
        high = max(values)+.02
        if xname != 'Эпоха':
            low, high = 0, 1
            x0, x1 = 0, 1
        if high <= low or x1 <= x0:
            return

        def xcoord(value):
            return left+(right-left)*(value-x0)/(x1-x0)

        def ycoord(value):
            return bottom-(bottom-top)*(value-low)/(high-low)

        self.create_text(left, 12, text=yname, fill=DARK, anchor='w',
                         font=('Segoe UI', 10, 'bold'))
        self.create_text(right, h-10, text=xname, fill=DARK, anchor='e')
        for step in range(5):
            tick = low + (high-low)*step/4
            y = ycoord(tick)
            self.create_line(left, y, right, y, fill=GRID)
            self.create_text(left-6, y, text=f'{tick:.2f}', anchor='e', fill=DARK)
        for step in range(5):
            tick = x0 + (x1-x0)*step/4
            label = f'{tick:.0f}' if xname == 'Эпоха' else f'{tick:.2f}'
            self.create_text(xcoord(tick), bottom+13, text=label, fill=DARK)
        for i, color in enumerate(COLORS):
            start = left + i*(right-left)*.55
            self.create_line(start, 33, start+15, 33, fill=color, width=3)
            self.create_text(start+20, 33, text=names[i], fill=color, anchor='w')
            line = []
            for row in data:
                x, y = xcoord(row[0]), ycoord(row[i+1])
                line.extend([x, y])
                if len(data) < 30:
                    self.create_oval(x-2, y-2, x+2, y+2, fill=color, outline='')
            if len(line) >= 4:
                self.create_line(*line, width=2, fill=color)
        self.positions = [(xcoord(row[0]), row) for row in data]
        self.marker()

    def marker(self):
        self.delete('marker')
        if self.current and self.current[0] == 'Порог':
            x = 58+(self.winfo_width()-80)*self.threshold
            self.create_line(x, 52, x, self.winfo_height()-41,
                             dash=(4, 2), fill=DARK, tags='marker')

    def tooltip(self, event):
        self.delete('tip')
        if not self.positions:
            return
        x, row = min(self.positions, key=lambda item: abs(item[0]-event.x))
        left = max(5, min(x+9, self.winfo_width()-210))
        y = max(55, min(event.y, self.winfo_height()-65))
        self.create_rectangle(left, y, left+202, y+48, fill=DARK, outline='', tags='tip')
        self.create_text(left+8, y+13, anchor='w', fill='white', tags='tip',
                         text=f'{self.current[0]} — {row[0]:.2f}')
        self.create_text(left+8, y+33, anchor='w', fill='white', tags='tip',
                         text=f'Первая {row[1]:.4f}    Вторая {row[2]:.4f}')


class ModelPanel(ttk.Frame):
    def __init__(self, parent):
        super().__init__(parent, padding=12)
        self.data = None
        self.rows = []
        head = ttk.Frame(self)
        head.pack(fill='x')
        self.model = self.drop(head, NAMES, 26)
        self.mode = self.drop(head, ['Порог и качество', 'Калибровка',
                                     'Точность по эпохам', 'Потеря по эпохам'], 22)
        ttk.Button(head, text='Обновить', command=self.reload).pack(side='left')
        ttk.Button(head, text='Экспорт ошибок', command=self.export).pack(side='right')
        self.message = tk.StringVar()
        ttk.Label(self, textvariable=self.message, foreground=DARK).pack(anchor='w', pady=8)
        upper = ttk.Frame(self)
        upper.pack(fill='both', expand=True)
        self.chart = Chart(upper)
        self.chart.pack(side='left', fill='both', expand=True)
        self.numbers = tk.Label(upper, width=35, anchor='nw', justify='left', fg=DARK,
                                bg='#e8f1f4', font=('Segoe UI', 10), padx=14, pady=12)
        self.numbers.pack(side='right', fill='y', padx=(10, 0))
        controls = ttk.Frame(self)
        controls.pack(fill='x', pady=8)
        self.caption = ttk.Label(controls, width=15)
        self.caption.pack(side='left')
        self.value = tk.DoubleVar(value=50)
        self.slider = ttk.Scale(controls, from_=1, to=99, variable=self.value,
                                command=self.refresh)
        self.slider.pack(side='left', fill='x', expand=True, padx=(0, 12))
        ttk.Button(controls, text='Вернуть 0,50', command=self.reset).pack(side='left', padx=5)
        self.filter = self.drop(controls, ['Все ошибки', 'Пропуск', 'Ложная выдача'], 18)
        from review_panel import table
        self.errors = table(self, {'Вопрос': 100, 'Контекст': 165, 'Метка': 84, 'Прогноз': 84,
                                   'Оценка модели': 150, 'Оценка второй': 150}, 7)
        ttk.Label(self, text='Порог меняет только локальный анализ. Веса и рабочий бот не изменяются.',
                  foreground='#42626b').pack(anchor='w')
        self.errors.bind('<Double-1>', self.inspect_pair)
        self.errors.bind('<Return>', self.inspect_pair)
        self.reload()

    def drop(self, frame, items, width):
        box = ttk.Combobox(frame, values=items, width=width, state='readonly')
        box.current(0)
        box.pack(side='left', padx=(0, 7))
        box.bind('<<ComboboxSelected>>', lambda _: self.select())
        return box

    def reload(self):
        try:
            current = Experiment()
        except (OSError, ValueError, KeyError, IndexError) as exc:
            self.message.set('Расчёты недоступны. Проверьте файлы моделей и метрик.')
            self.data = None
            return
        self.data = current
        self.select()

    def select(self):
        if not self.data:
            return
        index = self.model.current()
        series = self.data.series(self.mode.get(), index)
        self.chart.set_series(series)
        self.refresh()

    def reset(self):
        self.value.set(50)
        self.refresh()

    def refresh(self, _=None):
        if self.data is None:
            return
        threshold = round(self.value.get())/100
        self.caption.config(text=f'Порог {threshold:.2f}')
        self.chart.threshold = threshold
        self.chart.marker()
        index = self.model.current()
        metrics = self.data.at(threshold)[index]
        pairs = self.data.pairs[index]
        calibration_data = self.data.buckets[index]
        fields = [f"Верных решений   {metrics['accuracy']:.2%}",
                  f"Точность   {metrics['precision']:.3f}",
                  f"Полнота   {metrics['recall']:.3f}",
                  f"F1   {metrics['f1']:.3f}", '',
                  f"Ложных выдач   {metrics['fp']}",
                  f"Пропущено   {metrics['fn']}", '',
                  f"Верных пар   {pairs['wins']} из {pairs['count']}",
                  f"Ошибка Брайера   {calibration_data['brier']:.4f}"]
        self.numbers.configure(text='\n'.join(fields))
        self.rows = list(self.data.mistakes(index, threshold, self.filter.get()))
        self.errors.delete(*self.errors.get_children())
        for row in self.rows:
            self.errors.insert('', 'end', values=row)
        self.message.set(f'Контрольных строк — {len(self.data.sample.y)}. '
                         f'Ошибок по фильтру — {len(self.rows)}. Наведите мышь на график.')

    def inspect_pair(self, event=None):
        selection = self.errors.selection()
        if not selection or self.data is None:
            return
        index = self.errors.index(selection[0])
        question, group = self.rows[index][:2]
        try:
            rows, answers, total = self.data.explain_pair(question, group)
        except ValueError as exc:
            messagebox.showerror('Не удалось открыть пример', str(exc), parent=self)
            return
        dialog = tk.Toplevel(self)
        dialog.title(f'Сравнение фрагментов вопроса {question}')
        dialog.geometry('750x565')
        area = ttk.Frame(dialog, padding=12)
        area.pack(fill='both', expand=True)
        lines = []
        for name, first, second in answers:
            lines.append(f'{name}    без ответа {first:.4f}    с ответом {second:.4f}')
        ttk.Label(area, text='\n'.join(lines), foreground=DARK,
                  font=('Segoe UI', 11)).pack(anchor='w')
        from review_panel import table
        grid = table(area, {'Признак': 225, 'Без ответа': 118,
                            'С ответом': 118, 'Вклад в разность': 152}, 14)
        for name, first, second, change in rows:
            grid.insert('', 'end', values=(name, f'{first:.4f}', f'{second:.4f}', f'{change:+.4f}'))
        sign = 'выше' if total > 0 else 'ниже или наравне'
        note = (f'Сумма вкладов в разность логитов регрессии — {total:+.4f}. '
                f'Верный фрагмент расположен {sign}.\n'
                'Вклады относятся только к регрессии. Положительный знак поддерживает верный фрагмент.')
        ttk.Label(area, text=note, wraplength=700, foreground=DARK).pack(anchor='w', pady=5)
        ttk.Button(area, text='Закрыть', command=dialog.destroy).pack(anchor='e')

    def export(self):
        if not self.data:
            return
        dest = filedialog.asksaveasfilename(parent=self, defaultextension='.csv',
                                            initialfile='Ошибки модели.csv')
        if not dest:
            return
        try:
            with open(dest, 'w', encoding='utf-8-sig', newline='') as f:
                writer = csv.writer(f, delimiter=';')
                writer.writerow(['Модель', 'Порог', *self.errors['columns']])
                for row in self.rows:
                    writer.writerow([self.model.get(), round(self.value.get())/100, *row])
        except OSError as exc:
            messagebox.showerror('Не удалось сохранить таблицу', str(exc), parent=self)
            return
        self.message.set(f'Сохранено ошибок — {len(self.rows)}.')
