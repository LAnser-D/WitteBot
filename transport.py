# Лансере Даниил Петрович
# Автоматизированная система поддержки студентов и абитуриентов на основе генеративного искусственного интеллекта в Telegram-боте
"""Приём личных обращений через Telegram с ограниченной параллельностью."""
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone
import json
from pathlib import Path
import sqlite3
import time
from urllib.error import HTTPError

from dialog import Sessions, route
from download import ROOT
from journal import connect


class ApiFailure(Exception):
    def __init__(self, code, delay=5):
        self.code = code
        try:
            seconds = int(delay)
        except (TypeError, ValueError, OverflowError):
            seconds = 5
        self.delay = min(max(seconds, 1), 3600)
        super().__init__(f'Ошибка Telegram {code}')


class Client:
    def __init__(self, token, post):
        self.token = token
        self.post = post

    def call(self, method, payload):
        url = 'https://api.telegram.org/bot' + self.token + '/' + method
        try:
            result = self.post(url, payload, timeout=40)
        except HTTPError as exc:
            # Исключение urllib содержит URL с секретом. Не выводим его в журнал.
            try:
                body = json.loads(exc.read(4096))
                delay = body.get('parameters', {}).get('retry_after', 5)
            except (ValueError, OSError, AttributeError):
                delay = 5
            raise ApiFailure(exc.code, delay) from None
        except (OSError, ValueError):
            raise ApiFailure(0) from None
        if not isinstance(result, dict):
            raise ApiFailure(502)
        if not result.get('ok'):
            options = result.get('parameters')
            delay = options.get('retry_after', 5) if isinstance(options, dict) else 5
            raise ApiFailure(result.get('error_code', 502), delay)
        if 'result' not in result:
            raise ApiFailure(502)
        return result['result']

    def receive(self, offset):
        updates = self.call('getUpdates', {
            'offset': offset,
            'timeout': 18,
            'limit': 20,
            'allowed_updates': ['message'],
        })

        if not isinstance(updates, list):
            raise ApiFailure(502)
        for item in updates:
            if not isinstance(item, dict) or type(item.get('update_id')) is not int:
                raise ApiFailure(502)
        return updates

    def send(self, key, text, markup):
        payload = dict(chat_id=key, text=text, reply_markup=markup,
                       link_preview_options={'is_disabled': True})
        from handout import Handout
        method = 'sendMessage'
        if isinstance(text, Handout):
            payload = dict(chat_id=key, document=text, reply_markup=markup)
            method = 'sendDocument'
        # Автоповтор только при явном отказе 429. При сетевом тайм-ауте
        # сообщение могло уже дойти до получателя.
        try:
            self.call(method, payload)
        except ApiFailure as exc:
            if exc.code != 429:
                raise
            time.sleep(exc.delay)
            self.call(method, payload)


class Progress:
    def __init__(self, bot_id, folder=ROOT / '.runtime'):
        folder.mkdir(exist_ok=True)
        self.path = folder / (str(int(bot_id)) + '.json')
        self.last_update = 0
        self.offset = 0
        self.delivered = 0
        self.errors = 0
        self.status = 'подключение'
        if self.path.exists():
            try:
                state = json.loads(self.path.read_text('utf8'))
                self.last_update = float(state.get('last_update', self.path.stat().st_mtime))
                if 0 <= time.time() - self.last_update < 86400:
                    self.offset = max(0, int(state['offset']))
            except (OSError, KeyError, TypeError, ValueError):
                self.offset = 0

    def write(self, status):
        self.status = status
        if self.offset and not self.last_update:
            self.last_update = time.time()
        data = dict(offset=self.offset, status=status, last_update=self.last_update,
                    updated=datetime.now(timezone.utc).isoformat(timespec='seconds'),
                    delivered=self.delivered, errors=self.errors)
        temporary = self.path.with_suffix('.tmp')
        temporary.write_text(json.dumps(data, ensure_ascii=False), 'utf8')
        temporary.replace(self.path)


def grouped(updates, offset):
    # Сохраняем порядок для одного чата, разные чаты можно обрабатывать параллельно.
    chats = {}
    seen = set()
    for record in sorted(updates, key=lambda row: row['update_id']):
        number = record['update_id']
        if number < offset or number in seen:
            continue
        seen.add(number)
        message = record.get('message') or {}
        if not isinstance(message, dict):
            continue
        chat = message.get('chat')
        if not isinstance(chat, dict) or not isinstance(message.get('from', {}), dict):
            continue
        if not isinstance(message.get('text', ''), str):
            continue
        key = chat.get('id')
        if chat.get('type') != 'private' or not isinstance(key, int):
            continue
        if message.get('from', {}).get('is_bot'):
            continue
        chats.setdefault(key, []).append(message)
    return chats


class Poller:
    def __init__(self, client, state, db_factory=connect, use_llm=True):
        self.client = client
        self.state = state
        self.db_factory = db_factory
        self.use_llm = use_llm
        self.sessions = Sessions()

    def respond(self, key, messages):
        # Чтение справок должно оставаться доступным при недоступности статистики.
        try:
            db = self.db_factory()
        except sqlite3.Error:
            db = None
        try:
            return self.deliver(key, messages, db)
        finally:
            if db is not None:
                db.close()

    def deliver(self, key, messages, db):
        sent = 0
        failed = 0
        for message in messages:
            try:
                pair = route(message, self.sessions, db, self.use_llm)
                if pair:
                    self.client.send(key, *pair)
                    sent += 1
            except ApiFailure as exc:
                if exc.code == 403:
                    # Пользователь прекратил диалог. Освобождаем его состояние.
                    self.sessions.reset(key)
                    failed += 1
                    break
                if exc.code == 401:
                    raise
                failed += 1
            except (ValueError, OSError, sqlite3.Error, KeyError, TypeError):
                failed += 1
                try:
                    self.client.send(key, 'Не удалось прочитать справку. Попробуйте позже.',
                                     {'remove_keyboard': True})
                except ApiFailure:
                    pass
        return sent, failed

    def cycle(self, pool):
        self.sessions.prune()
        if self.state.offset and time.time() - self.state.last_update >= 86400:
            self.state.offset = 0
        items = self.client.receive(self.state.offset)
        if not items:
            self.state.write('ожидание')
            return
        chats = grouped(items, self.state.offset)
        tasks = [pool.submit(self.respond, key, values) for key, values in chats.items()]
        for task in tasks:
            sent, failed = task.result()
            self.state.delivered += sent
            self.state.errors += failed
        self.state.offset = max(self.state.offset, max(row['update_id'] for row in items)+1)
        self.state.last_update = time.time()
        self.state.write('получены обновления')

    def run(self):
        backoff = 1
        with ThreadPoolExecutor(max_workers=3) as pool:
            while True:
                try:
                    self.cycle(pool)
                    backoff = 1
                except ApiFailure as exc:
                    self.state.errors += 1
                    self.state.write(f'ошибка связи {exc.code}')
                    if exc.code == 401:
                        raise SystemExit(41) from None
                    if exc.code == 409:
                        raise SystemExit(49) from None
                    time.sleep(exc.delay if exc.code == 429 else backoff)
                    backoff = min(backoff * 2, 60)


def run(token, post):
    if not token.partition(':')[0].isdigit():
        raise SystemExit(41)
    client = Client(token, post)
    progress = Progress(token.partition(':')[0])
    Poller(client, progress).run()
