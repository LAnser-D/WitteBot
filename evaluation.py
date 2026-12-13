# Лансере Даниил Петрович
# Автоматизированная система поддержки студентов и абитуриентов на основе генеративного искусственного интеллекта в Telegram-боте
"""Проверка ранжирования, устойчивости порога и предметной маршрутизации."""
from collections import Counter
import csv
from dataclasses import dataclass
import json
import math
from pathlib import Path
from statistics import NormalDist

import numpy as np
from catalog import ROLES
from service import answer, rank
from train import ROOT, COLUMNS, score


@dataclass(frozen=True)
class Dataset:
    matrix: np.ndarray

    @classmethod
    def load(cls, path=ROOT / 'features.csv'):
        with path.open(encoding='utf-8-sig') as stream:
            header = next(csv.reader(stream))
        if header[3:] != COLUMNS:
            raise ValueError('Названия или порядок признаков не совпадают с моделью.')
        matrix = np.loadtxt(path, delimiter=',', skiprows=1, ndmin=2)
        sample = cls(matrix)
        sample.validate()
        return sample

    @property
    def x(self):
        return self.matrix[:, 3:]

    @property
    def y(self):
        return self.matrix[:, 2].astype(int)

    @property
    def groups(self):
        return self.matrix[:, 1].astype(np.int64)

    def validate(self):
        rows, columns = self.matrix.shape
        if rows == 0 or rows % 2:
            raise ValueError('Не все вопросы представлены парами.')
        if columns != len(COLUMNS)+3:
            raise ValueError('Неполный вектор признаков.')
        if not np.isfinite(self.matrix).all():
            raise ValueError('Есть пропущенные или бесконечные числа.')
        even = self.matrix[::2, :]
        odd = self.matrix[1::2, :]
        if not np.array_equal(even[:, :2], odd[:, :2]):
            raise ValueError('У пары отличаются идентификаторы.')
        if not ((even[:, 2] == 0).all() and (odd[:, 2] == 1).all()):
            raise ValueError('Порядок пары должен быть 0, 1.')
        if not np.equal(self.matrix[:, :2] % 1, 0).all():
            raise ValueError('Дробный идентификатор примера.')

    def split(self):
        test = self.groups % 5 == 0
        if not test.any() or test.all():
            raise ValueError('Пустая часть выборки.')
        return Dataset(self.matrix[~test]), Dataset(self.matrix[test])

    def overview(self):
        distinct = len(set(self.groups))
        return {'строки': len(self.y), 'группы': distinct,
                'вопросы': len(self.y)//2, 'признаки': self.x.shape[1]}


def ratio(a, b):
    return float(a / b) if b else 0.0


def confusion(y, probability, threshold):
    if not 0 <= threshold <= 1:
        raise ValueError('Порог должен быть в диапазоне от 0 до 1.')
    positive = probability >= threshold
    tp = int(np.sum((y == 1) & positive))
    fp = int(np.sum((y == 0) & positive))
    tn = int(np.sum((y == 0) & ~positive))
    fn = int(np.sum((y == 1) & ~positive))
    precision = ratio(tp, tp+fp)
    recall = ratio(tp, tp+fn)
    return dict(threshold=threshold, tp=tp, fp=fp, tn=tn, fn=fn,
                accuracy=ratio(tp+tn, len(y)), precision=precision,
                recall=recall, f1=ratio(2*tp, 2*tp+fp+fn))


def calibration(y, p, bins=10):
    # Значение 1 относим к последнему интервалу.
    if bins < 2:
        raise ValueError('Нужно не менее двух интервалов.')
    bucket = np.minimum((p*bins).astype(int), bins-1)
    records = []
    error = 0.0
    for index in range(bins):
        selected = bucket == index
        n = int(selected.sum())
        if not n:
            continue
        frequency = float(y[selected].mean())
        confidence = float(p[selected].mean())
        error += n * abs(frequency-confidence)
        records.append(dict(low=index/bins, high=(index+1)/bins,
                            n=n, frequency=frequency, confidence=confidence))
    return {'bins': records, 'ece': ratio(error, len(y)),
            'brier': float(np.mean((y-p)**2))}


def grouped_interval(sample, p, repetitions=2000):
    # При повторной выборке переносим целые контексты со всеми их вопросами.
    groups, inverse = np.unique(sample.groups, return_inverse=True)
    sizes = np.bincount(inverse)
    correct = (sample.y == (p >= .5)).astype(int)
    totals = np.bincount(inverse, weights=correct)
    rng = np.random.default_rng(2026)
    draws = rng.integers(0, len(groups), size=(repetitions, len(groups)))
    values = totals[draws].sum(axis=1) / sizes[draws].sum(axis=1)
    lower, upper = np.quantile(values, [.025, .975])
    return [float(lower), float(upper)]


def ranking(sample, probabilities):
    differences = probabilities[1::2] - probabilities[::2]
    wrong = []
    for index in np.argsort(differences):
        if differences[index] > 0:
            break
        row = index*2
        wrong.append({'вопрос': int(sample.matrix[row, 0]),
                      'контекст': int(sample.groups[row]),
                      'отрицательный': float(probabilities[row]),
                      'положительный': float(probabilities[row+1])})
    return dict(count=len(differences), wins=int(np.sum(differences > 0)),
                ties=int(np.sum(differences == 0)), errors=wrong)


def load_model(number, path=None):
    if number not in (1, 2):
        raise ValueError('Неизвестный классификатор.')
    shapes = [(14,), (14,)]
    sizes = [14, 1] if number == 1 else [14, 16, 8, 1]
    for before, after in zip(sizes, sizes[1:]):
        shapes.extend([(before, after), (after,)])
    from zipfile import ZipFile
    path = path or ROOT / f'model{number}.npz'
    if path.stat().st_size > 1_000_000:
        raise ValueError('Размер превышает лимит для моделей WitteBot.')
    with ZipFile(path) as archive:
        names = [f'arr_{i}.npy' for i in range(len(shapes))]
        if archive.namelist() != names or any(i.file_size > 100_000 for i in archive.infolist()):
            raise ValueError('Файл не соответствует выбранной архитектуре.')
    with np.load(path, allow_pickle=False) as file:
        params = list(file.values())
    if any(w.dtype.kind != 'f' for w in params) or [w.shape for w in params] != shapes:
        raise ValueError('Размеры параметров не соответствуют архитектуре.')
    if not all(np.isfinite(w).all() for w in params) or (params[1] <= 0).any():
        raise ValueError('Неверные параметры нормализации или веса.')
    return params


def evaluate_model(number, sample, expected):
    params = load_model(number)
    probabilities = score(params, sample.x)
    if not np.isfinite(probabilities).all():
        raise ValueError('Нечисловые ответы классификатора.')
    basic = confusion(sample.y, probabilities, .5)
    for name in ('tp', 'fp', 'tn', 'fn'):
        if basic[name] != expected[name]:
            raise ValueError(f'Расхождение с сохранёнными метриками — {name}.')
    result = {'базовый порог': basic,
              'интервал': grouped_interval(sample, probabilities),
              'калибровка': calibration(sample.y, probabilities),
              'пары': ranking(sample, probabilities),
              'пороги': [confusion(sample.y, probabilities, t/10) for t in range(1, 10)]}
    return result, probabilities


def agreement(sample, p, q):
    first = (p >= .5) == sample.y
    second = (q >= .5) == sample.y
    return {'обе верны': int((first & second).sum()),
            'только регрессия': int((first & ~second).sum()),
            'только сеть': int((~first & second).sum()),
            'обе ошиблись': int((~first & ~second).sum())}


def check_queries(path):
    # Сценарии предметной области служат только для проверки готового поиска.
    with path.open(encoding='utf-8-sig') as f:
        scenarios = list(csv.DictReader(f, delimiter=';'))
    rows = []
    for case in scenarios:
        role = case['роль']
        if role not in ROLES:
            raise ValueError('Проверьте роль в сценарии.')
        q = case['вопрос']
        expected = case['ожидается']
        for number in (1, 2):
            _, actual, mode = answer(q, role, number, False)
            found = rank(q, role, number)
            candidates = [r[2]['код'] for r in found]
            rows.append(dict(case=case['номер'], model=number,
                             expected=expected, actual=actual,
                             correct=expected == actual, mode=mode,
                             candidates=candidates[:3]))
    return rows


def export_tables(directory, results):
    directory.mkdir(exist_ok=True)
    with (directory / 'thresholds.csv').open('w', encoding='utf-8-sig', newline='') as f:
        writer = csv.writer(f, delimiter=';')
        writer.writerow(['Модель', 'Порог', 'Верных решений', 'Точность',
                         'Полнота', 'F1', 'Ложные выдачи', 'Пропуски'])
        for number, model in enumerate(results['модели'], 1):
            for row in model['пороги']:
                writer.writerow([number, row['threshold'], row['accuracy'],
                                 row['precision'], row['recall'], row['f1'], row['fp'], row['fn']])
    with (directory / 'ranking_errors.csv').open('w', encoding='utf-8-sig', newline='') as f:
        writer = csv.writer(f, delimiter=';')
        writer.writerow(['Модель', 'Вопрос', 'Контекст', 'Оценка неверного', 'Оценка верного'])
        for number, model in enumerate(results['модели'], 1):
            for row in model['пары']['errors']:
                writer.writerow([number, *row.values()])


def run():
    full = Dataset.load()
    train, test = full.split()
    if set(train.groups) & set(test.groups):
        raise ValueError('Обнаружено пересечение контекстов.')
    expected = json.loads((ROOT / 'metrics.json').read_text('utf8'))
    first, p = evaluate_model(1, test, expected[0]['test'])
    second, q = evaluate_model(2, test, expected[1]['test'])
    cases = check_queries(ROOT / 'extended.csv')
    result = {'обучение': train.overview(), 'тест': test.overview(),
              'модели': [first, second], 'сопоставление': agreement(test, p, q),
              'сценарии': cases}
    (ROOT / 'evaluation.json').write_text(json.dumps(result, ensure_ascii=False, indent=2), 'utf8')
    export_tables(ROOT / 'exports', result)
    print(result['сопоставление'])
    for i, model in enumerate([first, second], 1):
        items = [item for item in cases if item['model'] == i]
        print(i, model['интервал'], 'Верно', sum(item['correct'] for item in items),
              'из', len(items))
        print('Ошибки', [(item['case'], item['actual']) for item in items if not item['correct']])
    return result


if __name__ == '__main__':
    run()
