# Лансере Даниил Петрович
# Автоматизированная система поддержки студентов и абитуриентов на основе генеративного искусственного интеллекта в Telegram-боте
"""Самопроверка проекта. Секреты, исходные сообщения и адреса чатов не выводятся."""
import argparse
import json
from pathlib import Path
import sqlite3
import sys
import tempfile
from urllib.request import urlopen

from download import ROOT


def check_environment():
    if sys.version_info < (3, 11):
        raise RuntimeError('Требуется Python 3.11 или новее.')
    import tkinter
    import numpy as np
    info = [f'Python {sys.version.split()[0]}', f'NumPy {np.__version__}',
            f'Tk {tkinter.TkVersion}', f'SQLite {sqlite3.sqlite_version}']
    return ', '.join(info)


def check_catalog():
    from catalog import snapshot, valid_on, ROLES
    rows, version = snapshot()
    counts = []
    for role in ROLES:
        active = [row for row in rows if row['роль'] == role and valid_on(row)]
        if not active:
            raise ValueError(f'Нет действующих тем для роли «{role}».')
        counts.append(f'{role} — {len(active)}')
    return ', '.join(counts) + ', версия ' + version[:10]


def check_models():
    from evaluation import Dataset, evaluate_model
    full = Dataset.load()
    train, test = full.split()
    expected = json.loads((ROOT / 'metrics.json').read_text('utf8'))
    result = []
    for number in (1, 2):
        metrics, _ = evaluate_model(number, test, expected[number-1]['test'])
        score = metrics['базовый порог']['accuracy']
        result.append(f'Модель {number} — {score:.2%}')
    return ', '.join(result)


def check_disk():
    from journal import connect, event, report
    with tempfile.TemporaryDirectory(dir=ROOT) as folder:
        file = Path(folder) / 'probe.sqlite'
        db = connect(file)
        try:
            event(db, 'Студент', 1, 'test', 'карточка')
            if report(db)['count'] != 1:
                raise RuntimeError('Не удалось записать событие.')
            integrity = db.execute('PRAGMA integrity_check').fetchone()[0]
            if integrity != 'ok':
                raise RuntimeError('Тестовая база не прошла проверку.')
        finally:
            db.close()
    return 'Запись в рабочую папку и чтение SQLite доступны.'


def check_dialog():
    from dialog import Sessions, route
    from journal import connect
    db = connect(':memory:')
    state = Sessions()
    try:
        for role in ['Студент', 'Абитуриент']:
            message = {'chat': {'type': 'private', 'id': 1}, 'text': role}
            prompt, menu = route(message, state, db, False)
            label = menu['keyboard'][0][0]['text']
            message['text'] = label
            response, _ = route(message, state, db, False)
            if 'Источник' not in response:
                raise RuntimeError('Ответ не содержит источник.')
    finally:
        db.close()
    return 'Обе аудитории могут открыть справку.'


def check_buttons():
    from catalog import ROLES, cards
    from dialog import Sessions, route, NEXT
    from journal import connect
    db = connect(':memory:')
    total = 0
    try:
        for role in ROLES:
            state = Sessions()
            message = {'chat': {'id': 1, 'type': 'private'}, 'text': role}
            _, page = route(message, state, db, False)
            available = {row['название']: row for row in cards(role)}
            visible = set()
            while True:
                keys = {button['text'] for row in page['keyboard'] for button in row}
                new = keys & available.keys() - visible
                if not new:
                    raise RuntimeError('Пустая или зацикленная страница меню.')
                visible.update(new)
                if NEXT not in keys:
                    break
                message['text'] = NEXT
                _, page = route(message, state, db, False)
            if visible != set(available):
                raise RuntimeError('Не все карточки доступны на клавиатуре.')
            for label, card in available.items():
                # Начинаем новый сеанс для каждой кнопки, чтобы не трогать лимит пользователя.
                state.select(1, role)
                message['text'] = label
                text, _ = route(message, state, db, False)
                if card['ответ'] not in text or card['источник'] not in text:
                    raise RuntimeError('Кнопка не соответствует справке — '+label)
                total += 1
    finally:
        db.close()
    return f'Доступно и проверено справок — {total}.'


def check_routing():
    from check import CASES
    from catalog import cards, ROLES
    from evaluation import check_queries
    from service import answer
    extra = check_queries(ROOT / 'extended.csv')
    active = {row['код'] for row in cards()}
    totals = []
    for number in (1, 2):
        results = [(item['expected'], item['actual'])
                   for item in extra if item['model'] == number]
        for audience, question, expected in CASES:
            _, actual, _ = answer(question, ROLES[audience], number, False)
            results.append((expected, actual))
        bad = []
        for i, (expected, actual) in enumerate(results, 1):
            if expected == 'hours' and expected not in active:
                expected = 'unknown'
            if actual != expected:
                bad.append(str(i))
        if bad:
            raise RuntimeError(f'Модель {number}. Несовпадения в сценариях ' + ', '.join(bad))
        totals.append(f'модель {number} — {len(results)} из {len(results)}')
    return ', '.join(totals)


def check_ollama():
    with urlopen('http://127.0.0.1:11434/api/tags', timeout=4) as response:
        result = json.load(response)
    available = [row['name'] for row in result['models']]
    if 'qwen3:4b' not in available:
        raise RuntimeError('Модель qwen3:4b не найдена.')
    return 'Сервер доступен, модель qwen3:4b установлена.'


def inspect(online=False):
    actions = [('Среда', check_environment), ('Справочник', check_catalog),
               ('Веса и метрики', check_models), ('Запись данных', check_disk),
               ('Локальный диалог', check_dialog), ('Все страницы меню', check_buttons),
               ('Маршрутизация', check_routing)]
    if online:
        actions.append(('Локальная Ollama', check_ollama))
    failed = []
    for label, action in actions:
        try:
            details = action()
        except (RuntimeError, ValueError, ImportError) as exc:
            print(f'{label} — {exc}')
            failed.append(label)
        except (KeyError, OSError, sqlite3.Error, TypeError, IndexError) as exc:
            print(f'{label} — {type(exc).__name__}. Проверьте настройки и файлы.')
            failed.append(label)
        else:
            print(f'{label}. {details}')
    if failed:
        print('Не пройдены проверки — ' + ', '.join(failed))
        return 1
    print('Все выбранные проверки пройдены.')
    return 0


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--ollama', action='store_true',
                        help='Проверить наличие Qwen3 в локальной Ollama.')
    args = parser.parse_args()
    sys.exit(inspect(args.ollama))
