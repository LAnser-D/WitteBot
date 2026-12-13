# Лансере Даниил Петрович
# Автоматизированная система поддержки студентов и абитуриентов на основе генеративного искусственного интеллекта в Telegram-боте
"""Повторяемый контроль маршрутов без вызова генератора и записи в журнал."""
import csv
import json

from service import ROOT, answer


def measure(filename='routing_cases.csv'):
    rows = []
    with (ROOT / filename).open(encoding='utf8') as source:
        for case in csv.DictReader(source, delimiter=';'):
            outputs = [answer(case['вопрос'], case['роль'], n, False) for n in (1, 2)]
            rows.append(dict(case, прогнозы=[item[1] for item in outputs]))
    return rows


def report(rows):
    for group in dict.fromkeys(row['набор'] for row in rows):
        subset = [row for row in rows if row['набор'] == group]
        totals = [sum(r['прогнозы'][i] == r['цель'] for r in subset) for i in (0, 1)]
        print(group, len(subset), totals)
        for row in subset:
            if any(c != row['цель'] for c in row['прогнозы']):
                print(row['вопрос'], row['цель'], row['прогнозы'])


if __name__ == '__main__':
    data = measure() + measure('new_cases.csv')
    report(data)
    output = ROOT / 'exports'
    output.mkdir(exist_ok=True)
    (output / 'routing.json').write_text(json.dumps(data, ensure_ascii=False, indent=2), 'utf8')
