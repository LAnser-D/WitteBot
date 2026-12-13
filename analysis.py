# Лансере Даниил Петрович
# Автоматизированная система поддержки студентов и абитуриентов на основе генеративного искусственного интеллекта в Telegram-боте
"""Кривые обучения и сравнение наборов признаков на валидации."""
from train import ROOT, fit, score, metrics, np, json


def experiment():
    rows = np.loadtxt(ROOT / 'features.csv', delimiter=',', skiprows=1)
    rows = rows[rows[:, 1].astype(np.int64) % 5 != 0]
    group = rows[:, 1].astype(np.int64)
    y = rows[:, 2]
    results = {}
    for width, layers in [(4, []), (14, []), (14, [16, 8])]:
        x = rows[:, 3:3+width]
        histories = []
        for k in range(3):
            mask = group % 3 == k
            history = []

            def capture(epoch, weights):
                # Ошибку на контрольном тесте в ходе обучения не вычисляем.
                values = {'epoch': epoch}
                for name, selection in [('train', ~mask), ('validation', mask)]:
                    p = score(weights, x[selection]).clip(1e-10, 1-1e-10)
                    labels = y[selection]
                    loss = -np.mean(labels*np.log(p)+(1-labels)*np.log(1-p))
                    values[name] = metrics(labels, p)['accuracy']
                    values[name+'_loss'] = float(loss)
                history.append(values)

            fit(x[~mask], y[~mask], layers, capture)
            histories.append(history)
        key = 'network' if layers else 'linear'+str(width)
        results[key] = [{field: float(np.mean([h[i][field] for h in histories]))
                         for field in histories[0][i]} for i in range(25)]
        print(key, results[key][0], results[key][-1])
    (ROOT / 'curves.json').write_text(json.dumps(results, indent=2), 'utf8')
    return results


if __name__ == '__main__':
    experiment()
