import json
from pathlib import Path
import matplotlib
matplotlib.use('Agg')
import matplotlib.pyplot as plt

r = json.loads(
    Path('unified_results/results.json').read_text(encoding='utf-8')
)['results']

c = {
    (x['mode'], x['window']): x
    for x in r if x['seed'] == 42 and x['mode'] != 'individual'
}

out = Path('output/figures')
out.mkdir(parents=True, exist_ok=True)

plt.rcParams.update({
    'font.family': 'DejaVu Sans',
    'font.size': 11,
    'axes.spines.top': False,
    'axes.spines.right': False
})

fig, ax = plt.subplots(figsize=(7.4, 2.9), layout='constrained')
keys = [('amount', 60), ('structural', 60), ('temporal', 60)]
bars = ax.bar(
    ['Порог суммы', 'Структурный\n60 с', 'Временной\n60 с'],
    [c[k]['f1'] for k in keys],
    color=['#9aaabd', '#627d99', '#155a70']
)
ax.bar_label(bars, fmt='%.3f', padding=3)
ax.set_ylim(0, 1)
ax.set_ylabel('F1')
fig.savefig(out / 'quality.png', dpi=220)
fig.savefig(out / 'quality.svg')
plt.close(fig)

fig, ax = plt.subplots(figsize=(7.4, 2.9), layout='constrained')
windows = [3, 60, 180, 600]

for key, label, color in [
    ('precision', 'Precision', '#155a70'),
    ('recall', 'Recall', '#bc6b35'),
    ('f1', 'F1', '#58826b')
]:
    ax.plot(
        windows,
        [c['temporal', w][key] for w in windows],
        marker='o',
        label=label,
        color=color
    )

ax.set_xscale('log')
ax.set_xticks(windows, labels=windows)
ax.set_ylim(-.03, 1.08)
ax.set_xlabel('Окно, с (логарифмическая шкала)')
ax.legend(loc='lower center', ncol=3)
fig.savefig(out / 'window.png', dpi=220)
fig.savefig(out / 'window.svg')
plt.close(fig)