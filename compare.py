# Лансере Даниил Петрович
# Автоматизированная система поддержки студентов и абитуриентов на основе генеративного искусственного интеллекта в Telegram-боте
"""Проверка ширины слоёв без доступа к контрольным контекстам."""
from train import ROOT, np, metrics, score, fit, json


def compare():
    raw = np.loadtxt(ROOT / 'features.csv', delimiter=',', skiprows=1)
    raw = raw[raw[:, 1].astype(np.int64) % 5 != 0]
    groups = raw[:, 1].astype(np.int64)
    x, y = raw[:, 3:], raw[:, 2]
    rows = []
    for widths in ([], [8], [16, 8], [32, 16]):
        results = []
        for k in range(3):
            valid = groups % 3 == k
            weights = fit(x[~valid], y[~valid], widths)
            results.append(metrics(y[valid], score(weights, x[valid])))
        rows.append(dict(widths=widths, accuracy=float(np.mean(
            [r['accuracy'] for r in results])), folds=results))
    (ROOT / 'comparison.json').write_text(json.dumps(rows, indent=2), 'utf8')
    print([(r['widths'], r['accuracy']) for r in rows])


if __name__ == '__main__':
    compare()
