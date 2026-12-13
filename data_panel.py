# Лансере Даниил Петрович
# Автоматизированная система поддержки студентов и абитуриентов на основе генеративного искусственного интеллекта в Telegram-боте
"""Изолированные эксперименты с таблицами признаков без замены рабочих весов."""
import csv
import tempfile
from pathlib import Path
from tkinter import Toplevel, ttk, filedialog

import numpy as np

from download import URL
from evaluation import Dataset
from train import ROOT, build, train, COLUMNS


def validate(path):
    with path.open(encoding='utf-8-sig') as source:
        if next(csv.reader(source), []) != ['вопрос', 'контекст', 'метка', *COLUMNS]:
            raise ValueError('Ожидается заголовок из features.csv.')
    data = Dataset.load(path)
    sample, test = data.split()
    if len(set(sample.groups % 3)) != 3:
        raise ValueError('Нужны три непустых блока внутренней проверки.')
    if np.unique(data.matrix[::2, 0]).size != len(data.matrix)//2:
        raise ValueError('Повторяется номер вопроса.')
    return f'Строк — {len(data.y)}, обучение — {len(sample.y)}, тест — {len(test.y)}.'


def experiment(parent, source=None, fit=False):
    folder = Path(tempfile.mkdtemp(prefix='Witte-', dir=parent))
    path = folder / 'features.csv'
    try:
        if source:
            path.write_bytes(Path(source).read_bytes())
        else:
            build(path)
        report = validate(path)
        if fit:
            results = train(folder)
            report += '\n' + '\n'.join(
                f"Модель {n} • accuracy {row['test']['accuracy']:.2%} • F1 {row['test']['f1']:.3f}"
                for n, row in enumerate(results, 1))
        return f'{report}\nСохранено в папке {folder}\nРабочие модели бота не изменены.'
    except ValueError as err:
        return f'Данные отклонены. {err}'


def import_model(path, number):
    from evaluation import load_model
    from train import score, metrics
    params = load_model(number, path)
    _, test = Dataset.load().split()
    with np.errstate(over='raise', invalid='raise', divide='raise'):
        predictions = score(params, test.x)
    if not np.isfinite(predictions).all():
        raise ValueError('Пробный расчёт не дал конечные оценки.')
    return params, metrics(test.y, predictions)


def open_panel(demo):
    win = Toplevel(demo.window)
    win.title('Стенд • набор данных')
    win.transient(demo.window)
    win.grab_set()
    frame = ttk.Frame(win, padding=20)
    frame.pack(fill='both', expand=True)
    ttk.Label(frame, text='Данные и обучение', font=('Segoe UI', 14, 'bold')).pack(anchor='w')
    ttk.Label(frame, wraplength=500, text=(
        'Источник SberQuAD • 2 000 вопросов. Загрузка обращается к серверу только '
        'за отсутствующими страницами. Для своего эксперимента откройте CSV с заголовком '
        'как в features.csv. Результат сохраняется в новой папке отдельно от проекта.'
        '\n\n'+URL)).pack(anchor='w', pady=12)

    def run(action):
        source = ROOT / 'features.csv'
        if action in ('check', 'fit'):
            selected = filedialog.askopenfilename(parent=win, filetypes=[('Признаки', '*.csv')])
            if not selected:
                return
            source = Path(selected)
        if action == 'check':
            win.destroy()
            demo.launch(lambda: validate(source))
            return
        destination = filedialog.askdirectory(parent=win, mustexist=True)
        if destination:
            win.destroy()
            demo.launch(lambda: experiment(destination, None if action == 'fetch' else source,
                                           action == 'fit'))

    def weights(reset=False):
        from tkinter import messagebox
        from zipfile import BadZipFile
        index = demo.model.current()
        if reset:
            demo.external.pop(index, None)
            message = 'Для выбранной модели используются штатные веса.'
        else:
            name = filedialog.askopenfilename(parent=win, filetypes=[('Модель WitteBot', '*.npz')])
            if not name:
                return
            try:
                data = import_model(Path(name), index+1)
            except (ValueError, OSError, EOFError, ArithmeticError, BadZipFile, TypeError):
                messagebox.showerror('Загрузка модели', 'Проверьте формат файла и выбор '
                                     'архитектуры в главном окне. Веса не изменены.', parent=win)
                return
            demo.external[index] = data
            message = (f'Загружен файл {Path(name).name}. Задайте вопрос. '
                       'Метрики внизу рассчитаны на тесте проекта. Для сторонних весов '
                       'независимость этого теста не гарантируется.')
        win.destroy()
        demo.metrics()
        demo.show(message)

    for action, label in [('check', 'Открыть и проверить CSV'),
                          ('copy', 'Сохранить копию таблицы проекта'),
                          ('fetch', 'Загрузить SberQuAD и сохранить признаки'),
                          ('fit', 'Обучить две модели по выбранному CSV')]:
        ttk.Button(frame, text=label, command=lambda item=action: run(item)).pack(fill='x', pady=3)

    ttk.Separator(frame).pack(fill='x', pady=7)
    ttk.Label(frame, text='Выбрано в главном окне — '+demo.model.get()).pack(anchor='w')
    ttk.Button(frame, text='Загрузить веса из NPZ и проверить', command=weights).pack(fill='x', pady=3)
    ttk.Button(frame, text='Вернуть штатные веса', command=lambda: weights(True)).pack(fill='x')
