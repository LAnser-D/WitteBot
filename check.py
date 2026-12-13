# Лансере Даниил Петрович
# Автоматизированная система поддержки студентов и абитуриентов на основе генеративного искусственного интеллекта в Telegram-боте
import json
import sqlite3
import sys
from service import ROOT, ROLES, answer
from dialog import route, Sessions

CASES = [
    (0, 'Можно ли проходить практику по месту работы?', 'job'),
    (0, 'Куда загрузить отчёт по практике?', 'submit'),
    (0, 'Сколько дней проверяет руководитель отчёт?', 'review'),
    (0, 'Где подать заявление на практику?', 'application'),
    (0, 'Нужен ли договор на практике на кафедре?', 'contract'),
    (0, 'Где посмотреть вакансии и стажировки?', 'career'),
    (1, 'Какая почта у приёмной комиссии?', 'contact'),
    (1, 'Работает ли приёмная комиссия в субботу?', 'hours'),
    (1, 'Как перевестись из другого вуза?', 'transfer'),
    (1, 'Где посмотреть программы магистратуры?', 'master'),
    (1, 'Когда день открытых дверей?', 'open'),
    (1, 'Как узнать стоимость обучения?', 'apply'),
    (0, 'Мой паспорт 1234567890', 'private'),
    (1, 'Какая погода в Москве?', 'unknown'),
    (0, 'Практика', 'unknown'),
    (1, 'Как связаться с комиссией?', 'contact'),
    (0, 'Куда сдавать документы после окончания практики?', 'submit'),
    (0, 'Когда мне ответят на отчёт?', 'review'),
    # После выделения отдельной карточки прежний общий код apply заменён.
    (1, 'Есть ли скидки при поступлении?', 'promo'),
    (0, 'Как искать работу?', 'career')]


def check():
    db = sqlite3.connect(':memory:')
    sessions = Sessions()
    for text in ('/start', 'Студент', CASES[1][1], '/reset'):
        result, keyboard = route({'chat': {'id': 1, 'type': 'private'}, 'text': text},
                          sessions, db, False)
        assert result and keyboard["keyboard"]
        if text == CASES[1][1]:
            assert 'двух дней' in result
    assert not sessions.items and route({'chat': {'type': 'group'}}, sessions, db) is None
    for number in (1, 2):
        rows = []
        for role, q, expected in CASES:
            response, code, status = answer(q, ROLES[role], number, False, db)
            rows.append(dict(question=q, expected=expected, actual=code))
        print(number, sum(r['actual'] == r['expected'] for r in rows),
              [r for r in rows if r['actual'] != r['expected']])
        (ROOT / f'check{number}.json').write_text(
            json.dumps(rows, ensure_ascii=False, indent=2), 'utf8')
    if '--llm' in sys.argv:
        reports = []
        for i in (1, 4, 7, 8):
            role, q, expected = CASES[i]
            result = answer(q, ROLES[role], 1, True, db)
            reports.append([q, *result])
            print(result, flush=True)
            (ROOT / 'generation.json').write_text(
                json.dumps(reports, ensure_ascii=False, indent=2), 'utf8')


if __name__ == '__main__':
    check()
