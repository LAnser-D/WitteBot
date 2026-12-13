# Лансере Даниил Петрович
# Автоматизированная система поддержки студентов и абитуриентов на основе генеративного искусственного интеллекта в Telegram-боте
"""Редакторская проверка карточек и предварительный просмотр изменений."""
from collections import defaultdict
from dataclasses import dataclass
from datetime import date, timedelta
import difflib
from pathlib import Path
import re
from urllib.parse import urlsplit

from catalog import decode, encode, FIELDS, snapshot, valid_on, validate
from service import normalize_query
from train import tokens


@dataclass(frozen=True)
class Finding:
    level: str
    code: str
    message: str
    related: str = ''


def keys(text, role):
    normalized = normalize_query(text, role)
    common = {'практ', 'студе', 'абиту', 'униве'}
    return {word[:5] for word in tokens(normalized)} - common


def dates_in(text):
    # Выделяем явно написанные даты, чтобы найти справки без срока действия.
    years = re.findall(r'\b20[0-9]{2}\b', text)
    formatted = re.findall(r'\b\d{1,2}\.\d{1,2}\.(?:20)?\d{2}\b', text)
    return sorted(set(years+formatted))


def individual(row, today):
    code = row['код']
    source = row['источник']
    title = row['название']
    terms = keys(row['запрос'], row['роль'])
    if not valid_on(row, today):
        if row['с'] and date.fromisoformat(row['с']) > today:
            yield Finding('План', code, 'Начало действия '+row['с'])
        else:
            yield Finding('Срок', code, 'Архивная карточка, срок истёк '+row['по'])
    elif row['по']:
        days = (date.fromisoformat(row['по'])-today).days
        if days <= 30:
            yield Finding('Срок', code, f'Дней до окончания — {days}')
    if not row['по'] and dates_in(row['ответ']):
        yield Finding('Проверка', code, 'В тексте упомянута дата без срока действия.')
    if len(terms) < 3:
        yield Finding('Поиск', code, 'Добавьте не менее трёх различных поисковых основ.')
    if not terms & keys(title, row['роль']):
        yield Finding('Поиск', code, 'Название темы не совпадает с поисковыми словами.')
    if len(title) > 32:
        yield Finding('Кнопка', code, 'На узком экране название может не поместиться.')
    if source.startswith('https:'):
        parsed = urlsplit(source)
        if parsed.query:
            yield Finding('Источник', code, 'Проверьте необходимость параметров ссылки.')
    if re.search(r'вчера|сегодня|завтра|на этой неделе', row['ответ'], re.I):
        yield Finding('Проверка', code, 'Замените относительную дату точным сроком.')
    if len(row['ответ']) > 650:
        yield Finding('Длина', code, 'Разделите длинный ответ на две самостоятельные темы.')


def overlaps(rows, today):
    # Совпадения в разных ролях не конкурируют между собой.
    inverted = defaultdict(set)
    index = {}
    terms = {}
    for item in rows:
        if not valid_on(item, today):
            continue
        code = item['код']
        index[code] = item
        terms[code] = keys(item['запрос'], item['роль'])
        for term in terms[code]:
            inverted[(item['роль'], term)].add(code)
    compared = set()
    for codes in inverted.values():
        for left in sorted(codes):
            for right in sorted(codes):
                if left >= right or (left, right) in compared:
                    continue
                compared.add((left, right))
                shared = terms[left] & terms[right]
                union = terms[left] | terms[right]
                if len(shared) >= 2:
                    label = ', '.join(sorted(shared)[:6])
                    yield Finding('Пересечение', left, 'Общие основы — '+label, right)
                if len(shared)/len(union) >= .6:
                    yield Finding('Поиск', left, 'Словари почти совпадают.', right)
                if index[left]['ответ'] == index[right]['ответ']:
                    yield Finding('Дубликат', left, 'Одинаковые ответы.', right)


def audit(rows, today=None):
    from catalog import active_today
    today = today or active_today()
    rows = validate(rows)
    result = []
    for row in rows:
        result.extend(individual(row, today))
    result.extend(overlaps(rows, today))
    return sorted(result, key=lambda item: (item.level, item.code, item.related))


def keyed(rows):
    return {row['код']: row for row in rows}


def differences(original, replacement):
    before = keyed(original)
    after = keyed(replacement)
    changes = []
    for code in sorted(set(before) | set(after)):
        if code not in after:
            changes.append(('Удаление', code, before[code]['название']))
        elif code not in before:
            changes.append(('Добавление', code, after[code]['название']))
        else:
            changed = [key for key in FIELDS if before[code][key] != after[code][key]]
            if changed:
                changes.append(('Правка', code, ', '.join(changed)))
    return changes


def detail(before, after, code):
    old = keyed(before).get(code, {})
    new = keyed(after).get(code, {})
    text = []
    for field in FIELDS:
        previous = old.get(field, '')
        current = new.get(field, '')
        if previous != current:
            text.append(field.upper())
            if previous:
                text.append('− '+previous)
            if current:
                text.append('+ '+current)
            text.append('')
    return '\n'.join(text)


def plan_import(path, existing, replace=False):
    if path.stat().st_size > 2_000_000:
        raise ValueError('Разделите загрузку на файлы до 2 Мбайт.')
    imported = decode(path.read_bytes())
    before = keyed(existing)
    for row in imported:
        old = before.get(row['код'])
        if old and old['роль'] != row['роль']:
            raise ValueError('Для переноса темы в другую роль задайте новый код — '
                             + row['код'])
    if replace:
        proposed = imported
    else:
        data = keyed(existing)
        data.update(keyed(imported))
        proposed = list(data.values())
    proposed = validate(proposed)
    changes = differences(existing, proposed)
    return proposed, changes


def save_copy(path, rows):
    if path.suffix.lower() != '.csv':
        raise ValueError('Выберите файл с расширением CSV.')
    import catalog
    if path.resolve() == catalog.PATH.resolve():
        raise ValueError('Для сохранения в рабочий справочник используйте редактор.')
    data = encode(rows)
    path.write_bytes(data)
    return len(rows)
