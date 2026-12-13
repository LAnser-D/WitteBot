# Лансере Даниил Петрович
# Автоматизированная система поддержки студентов и абитуриентов на основе генеративного искусственного интеллекта в Telegram-боте
"""Сеансы диалога, меню тем, повторное чтение справок и обратная связь."""
from collections import OrderedDict, deque
from dataclasses import dataclass, field
import time
import threading
from functools import wraps

from catalog import ROLES, cards
from journal import vote

HELP = ('Выберите «Студент» или «Абитуриент». Это учебный помощник МУИВ.\n'
        'Не отправляйте номера документов, телефоны и пароли.')
HOME = 'Сменить роль'
TOPICS = 'Все темы'
HISTORY = 'Недавние'
SAVE = 'В избранное'
SAVED = 'Избранное'
REMOVE = 'Убрать из избранного'
UP = 'Полезно'
DOWN = 'Не помогло'
CLEAR = 'Очистить историю'
NEXT = 'Далее →'
PREV = '← Назад'
PAGE_SIZE = 6
TTL = 30 * 60
INSTRUCTIONS = (
    'Выберите тему кнопкой или напишите один вопрос.\n'
    'Проект ВКР • Лансере Даниил Петрович • @WitteHelpDP_bot\n'
    '/settings — настройки текущего сеанса\n'
    '/export last или /export saved — памятка DOCX\n'
    '/model 1 или 2 — регрессия или сеть\n'
    '/generation on/off — генерация, /page 2 — страница тем\n'
    '/columns 1 или 2 — число столбцов тем\n'
    '/track on/off — недавние темы, /feedback on/off — кнопки оценки\n'
    '/topic submit — открыть справку по коду\n'
    '/student и /applicant — выбор роли\n'
    '/find отчёт — поиск темы по словам\n'
    '/topics — список тем\n'
    '/full — полный ответ, /source — основание\n'
    '/history — последние справки\n'
    '/saved — избранное\n'
    '/dates — периоды действия справок\n'
    '/direct — выдача карточек, /ai — включить генерацию\n'
    '/profile — текущая роль и сеанс\n'
    '/privacy — какие данные сохраняются\n'
    '/forget — удалить недавние темы, /unsave — очистить избранное\n'
    '/reset — очистить сеанс и сменить роль')
PRIVACY = (
    'В журнал входят время, роль, код темы, режим ответа и номер модели. '
    'Оценки учитываются отдельно. Тексты вопросов и идентификаторы чатов '
    'в журнал не записываются. Последние темы и избранное хранятся в памяти '
    'до сброса или 30 минут бездействия. Переписка остаётся в Telegram. '
    'Не отправляйте личные данные.')


@dataclass
class Session:
    role: str
    changed: float
    recent: deque = field(default_factory=lambda: deque(maxlen=5))
    saved: list = field(default_factory=list)
    last: str = ''
    rated: bool = False
    generate: bool = True
    model: int = 1
    columns: int = 2
    track: bool = True
    feedback: bool = True
    page: int = 0
    mode: str = 'topics'
    responses: deque = field(default_factory=deque)

    def refresh(self, available):
        codes = {row['код'] for row in available}
        self.saved[:] = [code for code in self.saved if code in codes]
        self.recent = deque((code for code in self.recent if code in codes), maxlen=5)
        if self.last and self.last not in codes:
            self.last = ''
            self.mode = 'topics'
            self.rated = False

    def remember(self, topic):
        if topic in self.recent:
            self.recent.remove(topic)
        if self.track:
            self.recent.appendleft(topic)
        self.last = topic
        self.rated = False
        self.mode = 'answer'

    def allow(self, instant):
        while self.responses and instant - self.responses[0] >= 60:
            self.responses.popleft()
        if len(self.responses) >= 12:
            return False
        self.responses.append(instant)
        return True


def synchronized(method):
    @wraps(method)
    def guarded(self, *args, **kwargs):
        with self.lock:
            return method(self, *args, **kwargs)
    return guarded


class Sessions:
    def __init__(self, ttl=TTL, limit=300, clock=time.monotonic):
        self.lock = threading.RLock()
        self.ttl = ttl
        self.limit = limit
        self.clock = clock
        self.items = OrderedDict()

    @synchronized
    def prune(self):
        now = self.clock()
        while self.items:
            first = next(iter(self.items.values()))
            if now - first.changed < self.ttl:
                break
            self.items.popitem(last=False)

    @synchronized
    def get(self, key):
        self.prune()
        current = self.items.get(key)
        if current:
            current.changed = self.clock()
            self.items.move_to_end(key)
        return current

    @synchronized
    def select(self, key, role):
        if role not in ROLES:
            raise ValueError('Неизвестная роль')
        self.prune()
        self.reset(key)
        if len(self.items) >= self.limit:
            self.items.popitem(last=False)
        self.items[key] = Session(role, self.clock())
        return self.items[key]

    @synchronized
    def reset(self, key):
        self.items.pop(key, None)


def buttons(rows):
    return {'keyboard': [[{'text': text} for text in line] for line in rows if line],
            'resize_keyboard': True, 'is_persistent': True}


FLAGS = {'generation': 'generate', 'track': 'track', 'feedback': 'feedback'}


def switch(name, session):
    value = 'off' if getattr(session, FLAGS[name]) else 'on'
    return f'/{name} {value}'


def configure(current, command, arg, available, use_llm):
    if command == '/page':
        total = max(1, (len(available)+PAGE_SIZE-1)//PAGE_SIZE)
        if not arg.isascii() or not arg.isdigit() or len(arg) > 5 or not 1 <= int(arg) <= total:
            return f'Укажите страницу от 1 до {total}.'
        current.mode = 'topics'
        current.page = int(arg)-1
        return f'Темы • страница {current.page+1} из {total}'
    current.mode = 'settings'
    key = command[1:]
    if key in FLAGS:
        if arg not in ('on', 'off'):
            return f'Введите {command} on или {command} off.'
        setattr(current, FLAGS[key], arg == 'on')
        if not current.track:
            current.recent.clear()
    elif key in ('columns', 'model'):
        if arg not in ('1', '2'):
            return f'Введите {command} 1 или {command} 2.'
        setattr(current, key, int(arg))
    model = 'регрессия' if current.model == 1 else 'нейросеть'
    def state(value):
        return 'вкл.' if value else 'выкл.'

    notice = '' if use_llm else '\nНа стенде генерация отключена.'
    return (f'Настройки сеанса\nПоиск — {model}\nСтолбцы тем — {current.columns}\n'
            f'Генерация — {state(current.generate)}\nНедавние — {state(current.track)}\n'
            f'Кнопки оценки — {state(current.feedback)}{notice}\n'
            'Кнопки внизу меняют настройку. При отключении истории список очищается.')


def menu(session, available):
    if not session:
        return buttons([ROLES])
    by_code = {item['код']: item['название'] for item in available}
    rows = []
    if session.mode == 'settings':
        return buttons([[f'/model {3-session.model}', f'/columns {3-session.columns}'],
                        [switch(name, session) for name in ('generation', 'track')],
                        [switch('feedback', session)], [TOPICS, HOME]])
    if session.mode == 'answer' and session.last in by_code:
        if session.feedback and not session.rated:
            rows.append([UP, DOWN])
        rows.append([REMOVE if session.last in session.saved else SAVE, TOPICS])
    elif session.mode in ('recent', 'saved'):
        codes = session.recent if session.mode == 'recent' else session.saved
        rows.extend([[by_code[c]] for c in codes if c in by_code])
        rows.append([TOPICS, CLEAR])
    else:
        pages = max(1, (len(available)+PAGE_SIZE-1)//PAGE_SIZE)
        session.page = max(0, min(pages-1, session.page))
        start = session.page * PAGE_SIZE
        names = [item['название'] for item in available[start:start+PAGE_SIZE]]
        width = session.columns
        rows.extend(names[i:i+width] for i in range(0, len(names), width))
        nav = []
        if session.page:
            nav.append(PREV)
        if session.page + 1 < pages:
            nav.append(NEXT)
        if nav:
            rows.append(nav)
    rows.append([HISTORY, SAVED])
    rows.append([HOME, '/help'])
    return buttons(rows)


def choose(session, text, db, by_code):
    if text in ('/source', '/full'):
        row = by_code.get(session.last)
        if not row:
            return 'Сначала выберите справку из списка тем.'
        from catalog import period
        lines = [row['название'], '/topic ' + row['код']]
        if text == '/full':
            lines.append(row['ответ'])
        if period(row):
            lines.append('Период действия — ' + period(row))
        lines.append('Источник — ' + row['источник'])
        return '\n\n'.join(lines)
    if text in ('/topics', TOPICS, NEXT, PREV):
        session.mode = 'topics'
        if text == NEXT:
            session.page += 1
        elif text == PREV:
            session.page -= 1
        else:
            session.page = 0
        return 'Выберите тему на клавиатуре или введите вопрос.'
    if text in ('/history', HISTORY, '/saved', SAVED):
        recent = text in ('/history', HISTORY)
        session.mode = 'recent' if recent else 'saved'
        codes = session.recent if recent else session.saved
        labels = [by_code[c]['название'] for c in codes if c in by_code]
        if not labels:
            return 'Здесь пока нет справок. Выберите тему.'
        title = 'Последние темы' if recent else 'Избранное'
        return title + '\n' + '\n'.join(labels)
    if text in ('/forget', '/unsave'):
        if text == '/forget':
            session.recent.clear()
            session.last = ''
            session.mode = 'topics'
            return 'Недавние темы очищены. Избранное сохранено.'
        session.saved.clear()
        return 'Избранное очищено. Недавние темы сохранены.'
    if text == CLEAR:
        session.recent.clear()
        session.saved.clear()
        session.last = ''
        session.mode = 'topics'
        return 'История тем и избранное в текущем сеансе очищены.'
    if text in (SAVE, REMOVE, UP, DOWN):
        if session.last not in by_code:
            return 'Сначала откройте актуальную справку.'
        if text in (UP, DOWN):
            if session.rated:
                return 'Оценка уже учтена.'
            if db is None:
                return 'Оценки временно недоступны. Попробуйте позже.'
            vote(db, session.role, session.last, text == UP)
            session.rated = True
            if text == DOWN:
                return 'Спасибо. Попробуйте выбрать другую тему или уточнить вопрос.'
            return 'Спасибо за оценку!'
        if text == SAVE:
            if session.last not in session.saved:
                if len(session.saved) >= 8:
                    return 'В избранном уже восемь тем. Уберите одну из них.'
                session.saved.append(session.last)
            return 'Справка добавлена в избранное на время сеанса.'
        if session.last in session.saved:
            session.saved.remove(session.last)
        return 'Справка убрана из избранного.'
    return None


def route(message, sessions, db, use_llm=True):
    from service import answer, render
    chat = message.get('chat') or {}
    key = chat.get('id')
    if chat.get('type') != 'private' or not isinstance(key, int):
        return None
    if message.get('from', {}).get('is_bot'):
        return None
    text = (message.get('text') or '').strip()
    command = (text.split() or [''])[0].split('@')[0].lower()
    if command in ('/start', '/reset') or text == HOME:
        sessions.reset(key)
        return HELP, menu(None, [])
    current = sessions.get(key)
    if command in ('/student', '/applicant'):
        text = ROLES[0 if command == '/student' else 1]
    if not text.startswith('/'):
        text = next((role for role in ROLES if role.casefold() == text.casefold()), text)
    if text in ROLES:
        if current and current.role == text:
            current.mode = 'topics'
            current.page = 0
            return 'Вы уже выбрали эту аудиторию. Выберите тему.', menu(current, cards(text))
        current = sessions.select(key, text)
        hint = ('Попробуйте «Куда загрузить отчёт?»' if text == ROLES[0]
                else 'Попробуйте «Как перевестись из другого вуза?»')
        return text + '\n' + hint + '\nИли выберите тему.', menu(current, cards(text))
    available = cards(current.role) if current else []
    if current:
        current.refresh(available)
    if command in ('/help', '/privacy'):
        return (PRIVACY if command == '/privacy' else INSTRUCTIONS), menu(current, available)
    if current and command in ('/direct', '/ai'):
        current.generate = command == '/ai'
        response = ('Ответы по карточкам с генерацией Qwen3 при доступности модели.'
                    if current.generate and use_llm else 'Только справочные карточки без генерации.')
        return response, menu(current, available)
    if command == '/profile':
        if not current:
            return HELP, menu(None, [])
        info = (f'Аудитория — {current.role}\nТем доступно — {len(available)}\n'
                f'В избранном — {len(current.saved)}\n'
                'Сеанс сбрасывается через 30 минут бездействия или по /reset.')
        return info, menu(current, available)
    if not current:
        return HELP, menu(None, [])
    if not text:
        return 'Пожалуйста, задайте вопрос текстом.', menu(current, available)
    by_code = {item['код']: item for item in available}
    # Приводим команды с адресом бота к одному формату.
    if text.startswith('/') and len(text.split()) == 1:
        text = command
    if command in ('/settings', '/model', '/columns', '/generation', '/track', '/feedback', '/page'):
        arg = ' '.join(text.split()[1:]).lower()
        answer_text = configure(current, command, arg, available, use_llm)
        return answer_text, menu(current, available)
    if command == '/export':
        from handout import create
        arg = text.partition(' ')[2].strip().lower() or 'last'
        if arg not in ('last', 'saved'):
            return 'Используйте /export last или /export saved.', menu(current, available)
        keys = current.saved if arg == 'saved' else [current.last]
        rows = [by_code[k] for k in keys if k in by_code]
        if not rows:
            return 'Нет справок для выгрузки. Выберите тему.', menu(current, available)
        if not current.allow(sessions.clock()):
            return 'Повторите через минуту.', menu(current, available)
        return create(rows), menu(current, available)
    result = choose(current, text, db, by_code)
    if result is not None:
        return result, menu(current, available)
    if command == '/dates':
        from catalog import period
        dated = [(row['название'], period(row)) for row in available if period(row)]
        if not dated:
            return 'Для этой роли нет справок с календарным периодом.', menu(current, available)
        page = dated[:6]
        body = '\n'.join(name+' — '+limit for name, limit in page)
        options = [[name] for name, _ in page] + [[TOPICS, HOME]]
        return 'Сейчас действуют\n' + body, buttons(options)
    if command == '/find':
        from service import tokens
        query = text.partition(' ')[2].strip().casefold()
        terms = {word[:5] for word in tokens(query)}
        if not terms or len(query) > 80:
            return 'После /find укажите короткую тему, например /find отчёт.', menu(current, available)
        results = []
        for row in available:
            words = tokens(row['название']+' '+row['запрос'])
            hits = terms & {word[:5] for word in words}
            if hits:
                results.append((len(hits), row['название']))
        results.sort(key=lambda item: (-item[0], item[1]))
        if not results:
            return 'Подходящих тем нет. Откройте /topics.', menu(current, available)
        options = [[title] for _, title in results[:6]]
        options.append([TOPICS, HOME])
        return 'Выберите подходящую справку.', buttons(options)
    if command == '/topic':
        code = text.partition(' ')[2].strip().lower()
        if code not in by_code:
            current.mode = 'topics'
            return 'Выберите активную тему своей роли.', menu(current, available)
        text = by_code[code]['название']
    if text.startswith('/'):
        return INSTRUCTIONS, menu(current, available)
    if not current.allow(sessions.clock()):
        return 'Много вопросов подряд. Повторите через минуту.', menu(current, available)
    selected = next((r for r in available if r['название'].casefold() == text.casefold()), None)
    if selected:
        # Прямой выбор темы всегда возвращает полный утверждённый текст.
        result, code, mode = render(text, selected, current.model, False, db)
    else:
        result, code, mode = answer(text, current.role, current.model, use_llm and current.generate, db)
    if mode in ('резерв', 'проверка текста'):
        reason = ('Генератор недоступен.' if mode == 'резерв'
                  else 'Сформулированный ответ не прошёл проверку.')
        result = reason + ' Показываю исходную справку.\n\n' + result
    if code in by_code and mode != 'уточнение':
        current.remember(code)
    else:
        current.mode = 'topics'
        current.last = ''
    return result, menu(current, available)
