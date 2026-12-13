# Лансере Даниил Петрович
# Автоматизированная система поддержки студентов и абитуриентов на основе генеративного искусственного интеллекта в Telegram-боте
"""Получение первых 2000 записей обучающей части SberQuAD."""
import json
import time
from pathlib import Path
from urllib.request import urlopen

ROOT = Path(__file__).resolve().parent
URL = ("https://datasets-server.huggingface.co/rows?"
       "dataset=kuznetsoffandrey%2Fsberquad&config=sberquad&split=train")


def download():
    folder = ROOT / 'raw'
    folder.mkdir(exist_ok=True)
    for offset in range(0, 2000, 100):
        path = folder / f'{offset:04}.json'
        if path.exists():
            continue
        for attempt in range(4):
            try:
                with urlopen(f'{URL}&offset={offset}&length=100', timeout=35) as response:
                    rows = json.load(response)['rows']
                if len(rows) != 100:
                    raise ValueError('Ответ сервера неполный')
                path.write_text(json.dumps([r['row'] for r in rows],
                                           ensure_ascii=False), 'utf8')
                print(offset, flush=True)
                break
            except (OSError, ValueError, KeyError):
                if attempt == 3:
                    raise
                time.sleep(3 * (attempt + 1))


if __name__ == '__main__':
    download()
