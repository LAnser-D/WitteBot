# Лансере Даниил Петрович
# Автоматизированная система поддержки студентов и абитуриентов на основе генеративного искусственного интеллекта в Telegram-боте
"""Поиск предложения с ответом. Запуск из каталога проекта."""
import csv
import hashlib
import json
import re
from collections import Counter

import numpy as np
from download import ROOT, download

STOP = set("где когда как какой какая какое сколько кто что почему каких каком ли это мне для при под или так могу можно чтобы куда чем нужно мой его если".split())
COLUMNS = ['доля_слов', 'доля_основ', 'жаккар', 'покрытие_текста',
           'доля_триграмм', 'сходство_триграмм', 'длина_вопроса',
           'длина_кандидата', 'общие_пары', 'есть_число', 'общие_числа',
           'совпадение_длинных', 'общих_основ', 'макс_длина']


def tokens(text):
    words = re.findall(r'[а-яa-z0-9]+', text.lower().replace('ё', 'е'))
    return [w for w in words if (len(w) > 2 or w.isdigit()) and w not in STOP]


def grams(words):
    return {w[i:i+3] for w in words for i in range(len(w)-2)}


def features(question, passage):
    a, b = tokens(question), tokens(passage)
    qa, pb = [w[:5] for w in a], [w[:5] for w in b]
    q, p = set(qa), set(pb)
    hit = q & p
    g, h = grams(a), grams(b)
    pairs = set(zip(qa, qa[1:])) & set(zip(pb, pb[1:]))
    return [len(set(a) & set(b))/max(1, len(set(a))),
            len(hit)/max(1, len(q)), len(hit)/max(1, len(q | p)),
            len(hit)/max(1, len(p)), len(g & h)/max(1, len(g)),
            len(g & h)/max(1, len(g | h)), len(a), len(b), len(pairs),
            int(any(w.isdigit() for w in p)), sum(w.isdigit() for w in hit),
            sum(len(w) >= 7 for w in set(a) & set(b)), len(hit),
            max([len(w) for w in set(a) & set(b)] or [0])]


def examples():
    # Метка формируется по позиции ответа. Сам ответ не входит в признаки.
    download()
    seen = set()
    counts = Counter()
    for file in sorted((ROOT / 'raw').glob('*.json')):
        for row in json.loads(file.read_text('utf8')):
            text, q = row['context'], row['question']
            if (q, text) in seen:
                counts['repeat'] += 1
                continue
            seen.add((q, text))
            start = row['answers']['answer_start'][0]
            answer = row['answers']['text'][0]
            if not answer or text[start:start+len(answer)] != answer:
                counts['offset'] += 1
                continue
            bounds = [0] + [m.end() for m in re.finditer(r'(?<=[.!?])\s+(?=[А-ЯA-Z0-9])', text)]
            chunks = [(i, j) for i, j in zip(bounds, bounds[1:]+[len(text)])]
            positives = [(i, j) for i, j in chunks if i <= start and start+len(answer) <= j]
            negatives = [(i, j) for i, j in chunks if answer.lower() not in text[i:j].lower()]
            if not positives or not negatives:
                counts['unsuitable'] += 1
                continue
            # Детерминированный выбор другого предложения из того же абзаца.
            group = int(hashlib.sha256(text.encode()).hexdigest()[:12], 16)
            choices = [negatives[row['id'] % len(negatives)], positives[0]]
            for label, (i, j) in enumerate(choices):
                yield [row['id'], group, label, *features(q, text[i:j])]
    print(counts)


def build(destination=ROOT / 'features.csv'):
    rows = list(examples())
    with destination.open('w', encoding='utf-8-sig', newline='') as f:
        writer = csv.writer(f)
        writer.writerow(['вопрос', 'контекст', 'метка', *COLUMNS])
        writer.writerows(rows)


def forward(x, weights):
    layers = [x]
    for i in range(0, len(weights), 2):
        x = x @ weights[i] + weights[i+1]
        if i+2 < len(weights):
            x = np.maximum(x, 0)
            layers.append(x)
    return layers, 1 / (1 + np.exp(-np.clip(x, -35, 35)))


def score(params, data):
    mean, scale, *weights = params
    return forward((np.asarray(data)-mean)/scale, weights)[1].ravel()


def fit(x, y, hidden, callback=None):
    # Среднее и масштаб оцениваем заново внутри каждого разбиения.
    rng = np.random.default_rng(2026)
    mean, scale = x.mean(0), x.std(0).clip(.01)
    x = (x-mean)/scale
    widths = [x.shape[1], *hidden, 1]
    weights = []
    for a, b in zip(widths, widths[1:]):
        weights.extend([rng.normal(0, np.sqrt(2/a), (a, b)), np.zeros(b)])
    m = [np.zeros_like(w) for w in weights]
    v = [w.copy() for w in m]
    step = 0
    for epoch in range(25):
        order = rng.permutation(len(x))
        for start in range(0, len(y), 64):
            ids = order[start:start+64]
            layers, prob = forward(x[ids], weights)
            grad = (prob-y[ids, None])/len(ids)
            step += 1
            for i in reversed(range(len(layers))):
                dw = layers[i].T @ grad
                db = grad.sum(0)
                if i:
                    grad = (grad @ weights[2*i].T) * (layers[i] > 0)
                for j, g in enumerate((dw, db), start=2*i):
                    m[j] = .9*m[j] + .1*g
                    v[j] = .999*v[j] + .001*g*g
                    rate = .005 * np.sqrt(1-.999**step) / (1-.9**step)
                    weights[j] -= rate*m[j] / (np.sqrt(v[j])+1e-8)
        if callback is not None:
            callback(epoch + 1, [mean, scale, *weights])
    return [mean, scale, *weights]


def metrics(y, p):
    # Пары идут подряд в порядке «чужое, верное». Ничьи учитываем отдельно.
    tn, fp, fn, tp = np.bincount(2*y.astype(int)+(p >= .5), minlength=4).tolist()
    return dict(n=len(y), accuracy=(tp+tn)/len(y), f1=2*tp/max(1, 2*tp+fp+fn),
                rank=float(np.mean(p[1::2] > p[::2])), tn=tn, fp=fp, fn=fn, tp=tp)


def train(directory=ROOT):
    path = directory / 'features.csv'
    if not path.exists():
        build(path)
    data = np.loadtxt(path, delimiter=',', skiprows=1)
    groups, y, x = data[:, 1].astype(np.int64), data[:, 2], data[:, 3:]
    assert np.isfinite(x).all() and np.array_equal(groups[::2], groups[1::2])
    test = groups % 5 == 0
    results = []
    for number, hidden in enumerate(([], [16, 8]), 1):
        cv = []
        for k in range(3):
            val = ~test & (groups % 3 == k)
            tr = ~test & ~val
            params = fit(x[tr], y[tr], hidden)
            cv.append(metrics(y[val], score(params, x[val])))
        params = fit(x[~test], y[~test], hidden)
        np.savez(directory / f'model{number}.npz', *params)
        results.append(dict(hidden=hidden, cv=cv,
                            train=metrics(y[~test], score(params, x[~test])),
                            test=metrics(y[test], score(params, x[test]))))
    (directory / 'metrics.json').write_text(json.dumps(results, indent=2), 'utf8')
    print(len(set(groups)), len(set(groups[test])), results)
    return results


if __name__ == '__main__':
    train()
