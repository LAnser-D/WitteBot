# Лансере Даниил Петрович
# Автоматизированная система поддержки студентов и абитуриентов на основе генеративного искусственного интеллекта в Telegram-боте
"""Единый справочник для диалога, редактора и испытаний."""
from contextlib import contextmanager
import csv
from datetime import date, datetime, timezone
import hashlib
import io
from pathlib import Path
import re
import tempfile
import unicodedata
from urllib.parse import urlsplit

from download import ROOT

PATH = ROOT / 'knowledge.csv'
ROLES = ('Студент', 'Абитуриент')
FIELDS = ('код', 'роль', 'запрос', 'ответ', 'источник', 'название', 'с', 'по')
LIMITS = (32, 15, 400, 1200, 360, 50, 10, 10)
RESERVED = {'unknown', 'menu', 'private', 'length', 'error', 'expired'}


class Conflict(ValueError):
    pass


def parse_date(value):
    if not value:
        return None
    try:
        parsed = date.fromisoformat(value)
    except ValueError as exc:
        raise ValueError('Введите дату в виде ГГГГ-ММ-ДД.') from exc
    if parsed.isoformat() != value:
        raise ValueError('Дата должна содержать два дефиса.')
    return parsed


def valid_on(row, day=None):
    day = day or active_today()
    start = parse_date(row.get('с'))
    end = parse_date(row.get('по'))
    if start and start > day:
        return False
    if end and day > end:
        return False
    return True


def period(row):
    parts = []
    for field in ('с', 'по'):
        value = parse_date(row.get(field))
        if value:
            parts.append(field+' '+value.strftime('%d.%m.%Y'))
    return ' '.join(parts)


def clean(raw):
    item = {}
    for key, limit in zip(FIELDS, LIMITS):
        value = raw.get(key, '')
        if not isinstance(value, str):
            raise ValueError(f'Отсутствует значение поля «{key}».')
        value = unicodedata.normalize('NFC', ' '.join(value.split()))
        if any(unicodedata.category(ch) in ('Cc', 'Cf') for ch in value):
            raise ValueError(f'Поле «{key}» содержит невидимые управляющие знаки.')
        if not value and key not in ('с', 'по'):
            raise ValueError(f'Заполните поле «{key}».')
        if len(value) > limit:
            raise ValueError(f'Поле «{key}» длиннее {limit} символов.')
        if value.startswith(('=', '+', '-', '@', '/')):
            raise ValueError(f'Недопустимое начало поля «{key}».')
        item[key] = value
    code = item['код']
    if code in RESERVED or not re.fullmatch('[a-z][a-z0-9_]{1,31}', code):
        raise ValueError('Код темы — от 2 до 32 строчных латинских букв, цифр и знаков _.')
    if item['роль'] not in ROLES:
        raise ValueError('Выберите роль из списка.')
    reserved_titles = {'Сменить роль', 'Все темы', 'Недавние', 'В избранное',
                       'Избранное', 'Убрать из избранного', 'Полезно', 'Не помогло',
                       'Очистить историю', 'Далее →', '← Назад', *ROLES}
    if item['название'].casefold() in {word.casefold() for word in reserved_titles}:
        raise ValueError('Название совпадает с кнопкой меню.')
    link = item['источник']
    if '://' in link or link.startswith('www.'):
        url = urlsplit(link)
        if url.scheme != 'https' or url.netloc not in ('www.muiv.ru', 'muiv.ru', 'online.muiv.ru'):
            raise ValueError('Для ссылки используйте HTTPS на официальном сайте МУИВ.')
        if ' ' in link:
            raise ValueError('Пробелы в ссылке недопустимы.')
    elif re.search(r'(?:\b[\w-]+\.(?:ru|com|org|рф|me|net)\b|^mailto:|^tg:)', link, re.I):
        raise ValueError('Укажите полную ссылку HTTPS на страницу университета.')
    elif len(link) < 10:
        raise ValueError('Укажите полное название документа или ссылку.')
    if re.search(r'https?://|www\.|(?<![@\w.-])[\w-]+\.(?:ru|com|org|рф|me|net)\b', item['ответ'], re.I):
        raise ValueError('Ссылку указывайте в поле источника.')
    start = parse_date(item['с'])
    end = parse_date(item['по'])
    if start and end and end < start:
        raise ValueError('Дата окончания раньше даты начала.')
    return item


def validate(rows):
    records = []
    codes = set()
    titles = set()
    for i, row in enumerate(rows, 2):
        try:
            item = clean(row)
        except ValueError as exc:
            raise ValueError(f'Строка {i}. {exc}') from exc
        title = item['роль'], item['название'].casefold()
        if item['код'] in codes:
            raise ValueError('Повторяется код '+item['код'])
        if title in titles:
            raise ValueError('Повторяется название '+item['название'])
        records.append(item)
        codes.add(item['код'])
        titles.add(title)
    if {row['роль'] for row in records} != set(ROLES):
        raise ValueError('Необходимо сохранить темы для обеих аудиторий.')
    return records


def decode(content):
    text = content.decode('utf-8-sig')
    reader = csv.DictReader(io.StringIO(text), delimiter=';', strict=True)
    if tuple(reader.fieldnames or ()) != FIELDS:
        raise ValueError('Неверный порядок столбцов справочника.')
    try:
        rows = list(reader)
    except csv.Error as exc:
        raise ValueError(f'Неверная запись CSV в строке {reader.line_num}.') from exc
    if any(None in row for row in rows):
        raise ValueError('Слишком много столбцов. Проверьте разделители.')
    return validate(rows)


def encode(rows):
    buffer = io.StringIO()
    writer = csv.DictWriter(buffer, fieldnames=FIELDS, delimiter=';', lineterminator='\n')
    writer.writeheader()
    writer.writerows(validate(rows))
    return buffer.getvalue().encode('utf8')


def snapshot(path=PATH):
    content = path.read_bytes()
    return decode(content), hashlib.sha256(content).hexdigest()


def active_today():
    # Справочник московского кампуса действует по московскому времени.
    from datetime import timedelta
    return datetime.now(timezone(timedelta(hours=3))).date()


def cards(role=None, day=None, path=PATH):
    rows, _ = snapshot(path)
    return [row for row in rows if (not role or row['роль'] == role) and valid_on(row, day)]


@contextmanager
def editing(path):
    lock = path.with_suffix('.lock')
    try:
        handle = lock.open('x')
    except FileExistsError as exc:
        raise Conflict('Справочник занят. Повторите сохранение позже.') from exc
    try:
        yield
    finally:
        handle.close()
        lock.unlink(missing_ok=True)


def save(rows, version, path=PATH):
    # Проверяем версию уже под блокировкой и атомарно заменяем рабочий файл.
    return replace_checked(encode(rows), version, path)


def replace_checked(content, version, path):
    decode(content)
    with editing(path):
        old = path.read_bytes()
        if hashlib.sha256(old).hexdigest() != version:
            raise Conflict('Другая копия редактора изменила данные. Обновите список.')
        if old == content:
            return version
        store = path.parent / 'backups'
        store.mkdir(exist_ok=True)
        stamp = datetime.now(timezone.utc).strftime('%Y%m%d_%H%M%S_%f')
        backup = store / (stamp + '.csv')
        backup.write_bytes(old)
        with tempfile.NamedTemporaryFile(dir=path.parent, delete=False) as stream:
            temp = Path(stream.name)
        try:
            temp.write_bytes(content)
            decode(temp.read_bytes())
            temp.replace(path)
        finally:
            temp.unlink(missing_ok=True)
    return hashlib.sha256(content).hexdigest()


def versions(path=PATH):
    return sorted((path.parent / 'backups').glob('*.csv'), reverse=True)


def restore(choice, version, path=PATH):
    if choice not in versions(path):
        raise ValueError('Копия не найдена.')
    return replace_checked(choice.read_bytes(), version, path)
