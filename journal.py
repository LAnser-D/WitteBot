# Лансере Даниил Петрович
# Автоматизированная система поддержки студентов и абитуриентов на основе генеративного искусственного интеллекта в Telegram-боте
"""Агрегаты без записи текста вопроса или идентификатора собеседника."""
import csv
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
import sqlite3

from download import ROOT

DATABASE = ROOT / 'events.sqlite'
HEADER = ('Дата (UTC)', 'Роль', 'Модель', 'Тема', 'Режим', 'Количество')


def connect(path=DATABASE):
    db = sqlite3.connect(path, timeout=8)
    db.execute('PRAGMA busy_timeout=8000')
    ensure(db)
    return db


def ensure(db):
    with db:
        db.execute("""CREATE TABLE IF NOT EXISTS events(
            id INTEGER PRIMARY KEY, created TEXT DEFAULT CURRENT_TIMESTAMP,
            role TEXT, model INTEGER, topic TEXT, status TEXT)""")
        db.execute('CREATE INDEX IF NOT EXISTS by_day ON events(created)')
        db.execute('CREATE INDEX IF NOT EXISTS by_topic ON events(role,topic)')
        db.execute("""CREATE TABLE IF NOT EXISTS votes(
            id INTEGER PRIMARY KEY, created TEXT DEFAULT CURRENT_TIMESTAMP,
            role TEXT, topic TEXT, helpful INTEGER CHECK(helpful IN (0,1)))""")


def event(db, role, model, topic, mode):
    if db is None:
        return
    ensure(db)
    with db:
        db.execute('INSERT INTO events(role,model,topic,status) VALUES(?,?,?,?)',
                   (role, model, topic, mode))


def vote(db, role, topic, helpful):
    ensure(db)
    with db:
        db.execute('INSERT INTO votes(role,topic,helpful) VALUES(?,?,?)',
                   (role, topic, int(helpful)))


def since(days, today=None):
    if days is None:
        return '0001-01-01'
    if not isinstance(days, int) or days < 1:
        raise ValueError('Период должен содержать хотя бы один день.')
    today = today or datetime.now(timezone.utc).date()
    return (today - timedelta(days=days-1)).isoformat()


def report(db, days=None, role=None):
    ensure(db)
    start = since(days)
    where = ' WHERE created >= ?'
    values = [start]
    if role:
        where += ' AND role = ?'
        values.append(role)
    rows = db.execute(
        'SELECT date(created),role,model,topic,status,COUNT(*) FROM events'
        + where + ' GROUP BY 1,2,3,4,5 ORDER BY 1 DESC,2,3,4,5', values).fetchall()
    votes = db.execute(
        'SELECT topic, SUM(helpful),COUNT(*) FROM votes'
        + where + ' GROUP BY topic ORDER BY topic', values).fetchall()
    by_mode = {}
    by_topic = {}
    daily = {}
    for day, audience, model, topic, mode, total in rows:
        by_mode[mode] = by_mode.get(mode, 0) + total
        by_topic[topic] = by_topic.get(topic, 0) + total
        daily[day] = daily.get(day, 0) + total
    return dict(rows=rows, modes=by_mode, topics=by_topic, daily=daily,
                count=sum(by_mode.values()), votes=votes,
                useful=sum(item[1] for item in votes),
                ratings=sum(item[2] for item in votes))


def export_csv(path, data):
    def safe(value):
        if isinstance(value, str) and value.lstrip().startswith(('=', '+', '-', '@')):
            return "'" + value
        return value
    with Path(path).open('w', encoding='utf-8-sig', newline='') as f:
        writer = csv.writer(f, delimiter=';')
        writer.writerow(HEADER)
        for row in data['rows']:
            writer.writerow([safe(value) for value in row])
    return len(data['rows'])


def summary(data):
    if not data['count']:
        return 'За выбранный период обращений нет.'
    counts = data['modes']
    total = data['count']
    generated = counts.get('генерация', 0)
    reserved = counts.get('резерв', 0)
    ambiguous = counts.get('уточнение', 0)
    lines = [f'Всего обращений — {total}',
             f'Генерация — {generated} ({generated/total:.1%})',
             f'Резервный режим — {reserved}',
             f'Запрошено уточнение — {ambiguous}']
    if data['ratings']:
        lines.append(f"Положительных оценок — {data['useful']} из {data['ratings']}")
    return '\n'.join(lines)


def top_topics(data, labels, limit=8):
    counts = data['topics']
    order = sorted(counts, key=lambda code: (-counts[code], code))
    return [(labels.get(code, code), counts[code]) for code in order[:limit]]
